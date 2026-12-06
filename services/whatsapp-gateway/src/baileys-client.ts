import makeWASocket, { DisconnectReason, useMultiFileAuthState, type WASocket } from '@whiskeysockets/baileys';
import { pino } from 'pino';
import qrcode from 'qrcode-terminal';
import { writeFile, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { requireEnabled, type GatewayConfig } from './config.js';
import { handleIncoming } from './message-handler.js';
import { createSessionBackup, type SessionBackup } from './session-backup.js';
import { prepareSessionDirectory } from './session-manager.js';

const logger = pino({ level: 'silent' });

export type GatewayState = 'starting' | 'connecting' | 'connected' | 'disconnected' | 'error';

type PairingCredentials = {
  registered?: boolean;
  account?: unknown;
  me?: { id?: unknown; name?: unknown; lid?: unknown } | null;
  pairingCode?: string;
};

// A pairing-code request writes a provisional identity (`me`, name "~") before
// the phone validates the code. Baileys treats any `me` as a registered
// account, so an interrupted pairing would otherwise fail with "logged out"
// on every restart. A completed QR pairing is different: Baileys leaves
// `registered` false but stores the signed `account` identity together with
// the real `me`. Only the provisional form may be cleared; clearing a real
// QR-paired session would force a re-pairing on every restart (and let the
// Postgres backup restore-then-overwrite loop destroy good credentials).
export function clearStalePairingIdentity(creds: PairingCredentials): boolean {
  if (creds.registered) return false;
  const me = creds.me ?? undefined;
  if (creds.account && me && me.name !== '~') {
    // Real QR-paired session: keep `me`/`account`, drop only a stale code.
    if (!creds.pairingCode) return false;
    delete creds.pairingCode;
    return true;
  }
  if (!creds.me && !creds.pairingCode) return false;
  delete creds.me;
  delete creds.pairingCode;
  return true;
}

// Baileys livre les messages reçus pendant une déconnexion via les events
// `append` (synchronisation d'historique), pas `notify`. Seuls les messages
// très récents sont rejoués ; le backend déduplique par external_message_id,
// donc un rejeu ne peut jamais créer de double opération.
export function isRecentAppendMessage(
  message: { messageTimestamp?: unknown },
  nowMs: number = Date.now(),
  windowMs: number = 5 * 60_000,
): boolean {
  const raw = message.messageTimestamp;
  const tsSeconds = typeof raw === 'number' ? raw : Number(String(raw ?? 0));
  if (!Number.isFinite(tsSeconds) || tsSeconds <= 0) return false;
  const ageMs = nowMs - tsSeconds * 1000;
  return ageMs >= -60_000 && ageMs <= windowMs;
}

export type BaileysHooks = {
  onLinkedChange?: (linked: boolean) => void;
  onStateChange?: (state: GatewayState) => void;
  onQrChange?: (qr: string | null) => void;
  // Lets the HTTP layer send proactive texts on the live socket. Called with
  // the new socket on each (re)connect and null when that socket closes.
  onSocketReady?: (socket: WASocket | null) => void;
};

export async function startBaileys(config: GatewayConfig, hooks: BaileysHooks = {}): Promise<() => Promise<void>> {
  requireEnabled(config);
  process.umask(0o077);
  await prepareSessionDirectory(config.sessionPath);
  let sessionBackup: SessionBackup | undefined;
  if (config.sessionDatabaseUrl) {
    const candidate = createSessionBackup({
      connectionString: config.sessionDatabaseUrl,
      sessionPath: config.sessionPath,
      sessionId: config.sessionId,
    });
    try {
      const restored = await candidate.restore();
      console.info(`SESSION_BACKUP restored ${restored} file(s) from Postgres`);
      sessionBackup = candidate;
    } catch (error) {
      // Do not silently start from an empty directory while a remote backup
      // exists: pairing again would overwrite the recoverable session.
      console.error(
        'SESSION_BACKUP restore failed; backups disabled for this run:',
        error instanceof Error ? error.message : 'unknown error',
      );
      await candidate.stop().catch(() => {});
    }
  }
  const { state, saveCreds } = await useMultiFileAuthState(config.sessionPath);
  if (clearStalePairingIdentity(state.creds)) await saveCreds();
  if (!state.creds.registered && !config.pairingPhone && (!config.qrDisplayEnabled || !process.stdout.isTTY)) {
    throw new Error('No linked session; enable WHATSAPP_QR_DISPLAY_ENABLED in a TTY or set WHATSAPP_PAIRING_PHONE');
  }

  let socket: WASocket | undefined;
  let reconnectTimer: NodeJS.Timeout | undefined;
  let stopping = false;
  let reconnectDelay = 1_000;
  let pairingRequested = false;
  let pairingRequestInFlight = false;
  let pairingRefreshTimer: NodeJS.Timeout | undefined;
  // WhatsApp invalidates a pairing code after roughly a minute. Refresh it on a
  // timer (QR rotations stop once a pairing code has been requested) so a user
  // who missed the first code does not have to restart the gateway.
  const pairingCodeTtlMs = 55_000;
  const pairingCodeMaxRefreshes = 12;
  let pairingRefreshCount = 0;
  const debugFiles = process.env.WHATSAPP_DEBUG_FILES === 'true';
  // Répertoire de diagnostic configurable : jamais de chemin d'environnement
  // de développement codé en dur dans un service déployé.
  const debugDir = process.env.WHATSAPP_DEBUG_DIR || join(tmpdir(), 'bizsense-wa');
  const statusFile = process.env.WHATSAPP_STATUS_FILE || join(debugDir, 'gateway-status.txt');
  const writeStatus = async (line: string) => {
    if (!debugFiles) return;
    try { await mkdir(dirname(statusFile), { recursive: true }); await writeFile(statusFile, line, { encoding: 'utf8', mode: 0o600, flag: 'a' }); } catch {}
  };

  const clearPairingRefresh = () => {
    if (pairingRefreshTimer) clearTimeout(pairingRefreshTimer);
    pairingRefreshTimer = undefined;
  };

  const stopPairingRefresh = () => {
    clearPairingRefresh();
    pairingRequested = false;
    pairingRequestInFlight = false;
    pairingRefreshCount = 0;
  };

  const requestPairingCode = (active: WASocket, isClosed: () => boolean) => {
    if (stopping || isClosed() || !config.pairingPhone || pairingRequestInFlight) return;
    if (pairingRefreshCount >= pairingCodeMaxRefreshes) {
      pairingRequested = false;
      clearPairingRefresh();
      console.error('PAIRING_CODE_LIMIT_REACHED restart the gateway to request a new code.');
      return;
    }
    pairingRefreshCount += 1;
    pairingRequestInFlight = true;
    pairingRequested = true;
    void (async () => {
      try {
        const code = await active.requestPairingCode(config.pairingPhone!);
        console.info(`PAIRING_CODE ${code}`);
        if (debugFiles) {
          await mkdir(debugDir, { recursive: true });
          await writeFile(join(debugDir, 'pairing-code.txt'), `${code}\n`, { encoding: 'utf8', mode: 0o600 });
          await writeStatus(`PAIRING_CODE ${new Date().toISOString()} code=${code}\n`);
        }
        clearPairingRefresh();
        if (!stopping && !isClosed() && pairingRequested) {
          pairingRefreshTimer = setTimeout(() => {
            if (pairingRequested) requestPairingCode(active, isClosed);
          }, pairingCodeTtlMs);
        }
      } catch (err) {
        pairingRequested = false;
        console.error(`PAIRING_ERROR ${String(err)}`);
        if (debugFiles) await writeStatus(`PAIRING_ERROR ${new Date().toISOString()} ${String(err)}\n`);
        clearPairingRefresh();
        if (!stopping && !isClosed()) {
          pairingRefreshTimer = setTimeout(() => requestPairingCode(active, isClosed), 5_000);
        }
      } finally {
        pairingRequestInFlight = false;
      }
    })();
  };

  const scheduleReconnect = () => {
    if (stopping) return;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => void connect(), reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 2, 30_000);
  };

  const connect = async () => {
    if (stopping) return;
    hooks.onStateChange?.('connecting');
    try {
      socket = makeWASocket({ auth: state, logger, printQRInTerminal: false, markOnlineOnConnect: false });
      const active = socket;
      hooks.onSocketReady?.(active);
      let closed = false;
      active.ev.on('creds.update', () => {
        void saveCreds()
          .then(() => sessionBackup?.flush())
          .catch((error: unknown) => {
            console.error(
              'SESSION_BACKUP creds save failed:',
              error instanceof Error ? error.message : 'unknown error',
            );
          });
      });
      active.ev.on('messages.upsert', ({ messages, type }) => {
        for (const message of messages) {
          if (type === 'notify') {
            void handleIncoming(active, config, message);
          } else if (type === 'append' && isRecentAppendMessage(message)) {
            void handleIncoming(active, config, message);
          }
        }
      });
      active.ev.on('connection.update', async ({ connection, lastDisconnect, qr, isNewLogin }) => {
        const closeStatus = (lastDisconnect?.error as { output?: { statusCode?: number } } | undefined)?.output?.statusCode ?? '-';
        await writeStatus(`EVENT ${new Date().toISOString()} connection=${connection ?? '-'} qr=${qr ? 'yes' : 'no'} newLogin=${isNewLogin ?? '-'} closeStatus=${closeStatus}\n`);
        if (qr) {
          hooks.onQrChange?.(qr);
          if (config.qrDisplayEnabled && process.stdout.isTTY) qrcode.generate(qr, { small: true });
          else if (!config.pairingPhone) console.error('WhatsApp login requires QR, but QR display is disabled.');
          if (debugFiles) {
            try {
              await mkdir(debugDir, { recursive: true });
              qrcode.generate(qr, { small: true }, async (output: string) => {
                try { await writeFile(join(debugDir, 'qr.txt'), output, { encoding: 'utf8', mode: 0o600 }); } catch {}
                try { await writeFile(join(debugDir, 'qr-payload.txt'), qr, { encoding: 'utf8', mode: 0o600 }); } catch {}
              });
            } catch {}
            await writeStatus(`QR_READY ${new Date().toISOString()}\n`);
          }
        }
        // Pairing code alternative (no QR scan needed): type an 8-digit code in WhatsApp.
        if (qr && config.pairingPhone && !pairingRequested && !pairingRefreshTimer) {
          requestPairingCode(active, () => closed);
        }
        if (connection === 'open') {
          stopPairingRefresh();
          reconnectDelay = 1_000;
          hooks.onQrChange?.(null);
          hooks.onLinkedChange?.(true);
          hooks.onStateChange?.('connected');
          console.info(`CONNECTED me=${active.user?.id ?? ''}`);
          void sessionBackup?.flush();
          await writeStatus(`CONNECTED ${new Date().toISOString()} me=${active.user?.id ?? ''}\n`);
        }
        if (connection === 'close') {
          closed = true;
          if (socket === active) hooks.onSocketReady?.(null);
          stopPairingRefresh();
          hooks.onQrChange?.(null);
          hooks.onLinkedChange?.(false);
          hooks.onStateChange?.('disconnected');
          if (stopping) return;
          const status = (lastDisconnect?.error as { output?: { statusCode?: number } } | undefined)?.output?.statusCode;
          if (status === DisconnectReason.loggedOut) {
            console.error('WhatsApp session logged out; clearing stored session.');
            await sessionBackup?.clear().catch((error: unknown) => {
              console.error(
                'SESSION_BACKUP clear failed:',
                error instanceof Error ? error.message : 'unknown error',
              );
            });
            return;
          }
          scheduleReconnect();
        }
      });
    } catch (err) {
      console.error('WhatsApp connection attempt failed', err instanceof Error ? err.name : 'unknown');
      hooks.onStateChange?.('disconnected');
      scheduleReconnect();
    }
  };

  sessionBackup?.start();
  await connect();
  return async () => {
    stopping = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    stopPairingRefresh();
    hooks.onStateChange?.('disconnected');
    try { socket?.end(undefined); } catch {}
    await sessionBackup?.stop();
  };
}
