import makeWASocket, { DisconnectReason, useMultiFileAuthState, type WASocket } from '@whiskeysockets/baileys';
import { pino } from 'pino';
import qrcode from 'qrcode-terminal';
import { writeFile, mkdir } from 'node:fs/promises';
import { dirname } from 'node:path';
import { requireEnabled, type GatewayConfig } from './config.js';
import { handleIncoming } from './message-handler.js';
import { prepareSessionDirectory } from './session-manager.js';

const logger = pino({ level: 'silent' });

export type BaileysHooks = {
  onLinkedChange?: (linked: boolean) => void;
};

export async function startBaileys(config: GatewayConfig, hooks: BaileysHooks = {}): Promise<() => Promise<void>> {
  requireEnabled(config);
  process.umask(0o077);
  await prepareSessionDirectory(config.sessionPath);
  const { state, saveCreds } = await useMultiFileAuthState(config.sessionPath);
  if (!state.creds.registered && !config.pairingPhone && (!config.qrDisplayEnabled || !process.stdout.isTTY)) {
    throw new Error('No linked session; enable WHATSAPP_QR_DISPLAY_ENABLED in a TTY or set WHATSAPP_PAIRING_PHONE');
  }

  let socket: WASocket | undefined;
  let reconnectTimer: NodeJS.Timeout | undefined;
  let stopping = false;
  let reconnectDelay = 1_000;
  let pairingRequested = false;
  const debugFiles = process.env.WHATSAPP_DEBUG_FILES === 'true';
  const statusFile = process.env.WHATSAPP_STATUS_FILE || '/tmp/opencode/bizsense-wa/gateway-status.txt';
  const writeStatus = async (line: string) => {
    if (!debugFiles) return;
    try { await mkdir(dirname(statusFile), { recursive: true }); await writeFile(statusFile, line, { encoding: 'utf8', mode: 0o600, flag: 'a' }); } catch {}
  };

  const connect = async () => {
    if (stopping) return;
    socket = makeWASocket({ auth: state, logger, printQRInTerminal: false, markOnlineOnConnect: false });
    const active = socket;
    active.ev.on('creds.update', saveCreds);
    active.ev.on('messages.upsert', ({ messages, type }) => {
      if (type !== 'notify') return;
      for (const message of messages) void handleIncoming(active, config, message);
    });
    active.ev.on('connection.update', async ({ connection, lastDisconnect, qr, isNewLogin }) => {
      const closeStatus = (lastDisconnect?.error as { output?: { statusCode?: number } } | undefined)?.output?.statusCode ?? '-';
      await writeStatus(`EVENT ${new Date().toISOString()} connection=${connection ?? '-'} qr=${qr ? 'yes' : 'no'} newLogin=${isNewLogin ?? '-'} closeStatus=${closeStatus}\n`);
      if (qr) {
        if (config.qrDisplayEnabled && process.stdout.isTTY) qrcode.generate(qr, { small: true });
        else console.error('WhatsApp login requires QR, but QR display is disabled.');
        if (debugFiles) {
          try {
            qrcode.generate(qr, { small: true }, async (output: string) => {
              try { await writeFile('/tmp/opencode/bizsense-wa/qr.txt', output, { encoding: 'utf8', mode: 0o600 }); } catch {}
              try { await writeFile('/tmp/opencode/bizsense-wa/qr-payload.txt', qr, { encoding: 'utf8', mode: 0o600 }); } catch {}
            });
          } catch {}
          await writeStatus(`QR_READY ${new Date().toISOString()}\n`);
        }
      }
      // Pairing code alternative (no QR scan needed): type an 8-digit code in WhatsApp.
      if (qr && config.pairingPhone && !pairingRequested && socket) {
        pairingRequested = true;
        void (async () => {
          try {
            const code = await socket!.requestPairingCode(config.pairingPhone!);
            console.info(`PAIRING_CODE ${code}`);
            if (debugFiles) {
              await writeFile('/tmp/opencode/bizsense-wa/pairing-code.txt', `${code}\n`, { encoding: 'utf8', mode: 0o600 });
              await writeStatus(`PAIRING_CODE ${new Date().toISOString()} code=${code}\n`);
            }
          } catch (err) {
            pairingRequested = false;
            console.error(`PAIRING_ERROR ${String(err)}`);
            if (debugFiles) await writeStatus(`PAIRING_ERROR ${new Date().toISOString()} ${String(err)}\n`);
          }
        })();
      }
      if (connection === 'open') {
        pairingRequested = false;
        reconnectDelay = 1_000;
        hooks.onLinkedChange?.(true);
        console.info(`CONNECTED me=${socket?.user?.id ?? ''}`);
        await writeStatus(`CONNECTED ${new Date().toISOString()} me=${socket?.user?.id ?? ''}\n`);
      }
      if (connection === 'close') {
        hooks.onLinkedChange?.(false);
      }
      if (connection === 'close' && !stopping) {
        const status = (lastDisconnect?.error as { output?: { statusCode?: number } } | undefined)?.output?.statusCode;
        if (status === DisconnectReason.loggedOut) {
          console.error('WhatsApp session logged out; reconnect manually after session review.');
          return;
        }
        if (reconnectTimer) clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(() => void connect(), reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 2, 30_000);
      }
    });
  };

  await connect();
  return async () => {
    stopping = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    socket?.end(undefined);
  };
}
