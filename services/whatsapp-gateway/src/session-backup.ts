import { createHash } from 'node:crypto';
import { mkdir, readdir, readFile, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import pg from 'pg';
import type { Client, Pool } from 'pg';

// pg is CommonJS: a named runtime import fails under Node ESM. The type-only
// imports above are erased, so the default import is the only runtime binding.
const { Client: ClientCtor, Pool: PoolCtor } = pg;

// Baileys stores every credential as a JSON file in the session directory.
// Only flat, well-formed names are accepted so a corrupted remote row can
// never write outside that directory.
const SESSION_FILE = /^[A-Za-z0-9._-]+\.json$/;
const DEFAULT_INTERVAL_MS = 5_000;
const DEFAULT_SESSION_ID = 'default';

export type SessionBackup = {
  /** Copies the remote session into the local directory before Baileys starts. */
  restore: () => Promise<number>;
  /** Starts periodic uploads of changed local session files. */
  start: () => void;
  /** Uploads changed files now (debounced while a flush is already running). */
  flush: () => Promise<void>;
  /** Deletes the remote and local session after a definitive logout. */
  clear: () => Promise<void>;
  /** Stops the timer, performs a final flush and closes the pool. */
  stop: () => Promise<void>;
};

type SessionFile = {
  name: string;
  content: string;
};

type SessionBackupOptions = {
  connectionString: string;
  sessionPath: string;
  sessionId?: string;
  intervalMs?: number;
};

function digest(content: string): string {
  return createHash('sha256').update(content).digest('hex');
}

// True while Baileys holds only a provisional pairing identity: a pairing code
// was requested (or fresh keys were generated) but the phone has not validated
// it yet. Uploading that creds.json would overwrite a previously backed-up,
// validated session. A QR-validated session has `account` set with a real
// `me`; a code-validated session has `registered === true`.
export function isUnvalidatedCreds(content: string): boolean {
  let creds: {
    registered?: unknown;
    account?: unknown;
    pairingCode?: unknown;
    me?: { name?: unknown } | null;
  };
  try {
    creds = JSON.parse(content) as typeof creds;
  } catch {
    return false;
  }
  if (creds.registered === true) return false;
  if (creds.me?.name === '~') return true;
  if (Boolean(creds.account)) return false;
  return Boolean(creds.pairingCode || creds.me);
}

async function ensureTable(client: Client): Promise<void> {
  await client.query(`
    CREATE TABLE IF NOT EXISTS whatsapp_sessions (
      session_id text NOT NULL,
      file_name text NOT NULL,
      content text NOT NULL,
      updated_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (session_id, file_name)
    )
  `);
}

export function createSessionBackup(options: SessionBackupOptions): SessionBackup {
  const sessionId = options.sessionId?.trim() || DEFAULT_SESSION_ID;
  const intervalMs = Math.max(options.intervalMs ?? DEFAULT_INTERVAL_MS, 1_000);
  const hashes = new Map<string, string>();
  let pool: Pool | undefined;
  let timer: NodeJS.Timeout | undefined;
  let inFlight: Promise<void> | undefined;
  let queued = false;
  let stopped = false;

  const openClient = async (): Promise<Client> => {
    const client = new ClientCtor({ connectionString: options.connectionString });
    await client.connect();
    return client;
  };

  const restore = async (): Promise<number> => {
    const client = await openClient();
    try {
      await ensureTable(client);
      const result = await client.query<{ file_name: string; content: string }>(
        'SELECT file_name, content FROM whatsapp_sessions WHERE session_id = $1',
        [sessionId],
      );
      await mkdir(options.sessionPath, { recursive: true, mode: 0o700 });
      let restored = 0;
      for (const row of result.rows) {
        if (!SESSION_FILE.test(row.file_name)) continue;
        await writeFile(join(options.sessionPath, row.file_name), row.content, { mode: 0o600 });
        hashes.set(row.file_name, digest(row.content));
        restored += 1;
      }
      return restored;
    } finally {
      await client.end().catch(() => {});
    }
  };

  const localFiles = async (): Promise<{ files: SessionFile[]; presentNames: string[] }> => {
    let entries;
    try {
      entries = await readdir(options.sessionPath, { withFileTypes: true });
    } catch {
      return { files: [], presentNames: [] };
    }
    const files: SessionFile[] = [];
    const presentNames: string[] = [];
    for (const entry of entries) {
      if (!entry.isFile() || !SESSION_FILE.test(entry.name)) continue;
      presentNames.push(entry.name);
      let content: string;
      try {
        content = await readFile(join(options.sessionPath, entry.name), 'utf8');
      } catch (error) {
        // Fichier volatil (pré-clés) supprimé entre le listing et la lecture :
        // on l'ignore au lieu de faire échouer tout le flush. Pour creds.json,
        // on ne tolère pas : mieux vaut échouer que pruner la sauvegarde distante.
        const code = (error as NodeJS.ErrnoException)?.code;
        if (code === 'ENOENT' && entry.name !== 'creds.json') continue;
        throw error;
      }
      try {
        JSON.parse(content);
      } catch {
        // A write is in progress; the next tick will pick the complete file.
        continue;
      }
      if (entry.name === 'creds.json' && isUnvalidatedCreds(content)) {
        // Never let a provisional pairing state overwrite a validated backup.
        // The name stays in presentNames so pruning keeps the remote creds.
        continue;
      }
      files.push({ name: entry.name, content });
    }
    return { files, presentNames };
  };

  const doFlush = async (): Promise<void> => {
    if (!pool || stopped) return;
    const { files, presentNames } = await localFiles();
    // An empty local directory must never erase a remote backup: the container
    // may have restarted before restore, or the directory may be unreadable.
    if (!files.length) return;

    const changed = files.filter((file) => hashes.get(file.name) !== digest(file.content));
    if (changed.length) {
      await pool.query(
        `INSERT INTO whatsapp_sessions (session_id, file_name, content, updated_at)
         SELECT $1, f.file_name, f.content, now()
         FROM unnest($2::text[], $3::text[]) AS f(file_name, content)
         ON CONFLICT (session_id, file_name)
         DO UPDATE SET content = EXCLUDED.content, updated_at = now()`,
        [sessionId, changed.map((file) => file.name), changed.map((file) => file.content)],
      );
      for (const file of changed) hashes.set(file.name, digest(file.content));
    }

    await pool.query(
      'DELETE FROM whatsapp_sessions WHERE session_id = $1 AND NOT (file_name = ANY($2::text[]))',
      [sessionId, presentNames],
    );
  };

  const flush = async (): Promise<void> => {
    if (inFlight) {
      queued = true;
      return inFlight;
    }
    inFlight = doFlush()
      .catch((error: unknown) => {
        console.error(
          'SESSION_BACKUP flush failed:',
          error instanceof Error ? error.message : 'unknown error',
        );
      })
      .finally(() => {
        inFlight = undefined;
        if (queued) {
          queued = false;
          void flush();
        }
      });
    return inFlight;
  };

  const start = (): void => {
    if (timer || stopped) return;
    pool = new PoolCtor({ connectionString: options.connectionString, max: 2 });
    timer = setInterval(() => void flush(), intervalMs);
    timer.unref?.();
    void flush();
  };

  const clear = async (): Promise<void> => {
    hashes.clear();
    const client = await openClient();
    try {
      await ensureTable(client);
      await client.query('DELETE FROM whatsapp_sessions WHERE session_id = $1', [sessionId]);
    } finally {
      await client.end().catch(() => {});
    }
    try {
      const entries = await readdir(options.sessionPath, { withFileTypes: true });
      for (const entry of entries) {
        if (entry.isFile() && SESSION_FILE.test(entry.name)) {
          await unlink(join(options.sessionPath, entry.name)).catch(() => {});
        }
      }
    } catch {
      // The directory may already be gone; nothing else to clean locally.
    }
  };

  const stop = async (): Promise<void> => {
    if (timer) clearInterval(timer);
    timer = undefined;
    await flush();
    stopped = true;
    const active = pool;
    pool = undefined;
    if (active) await active.end().catch(() => {});
  };

  return { restore, start, flush, clear, stop };
}
