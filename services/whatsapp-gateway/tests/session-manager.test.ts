import assert from 'node:assert/strict';
import { mkdtemp, mkdir, stat, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { prepareSessionDirectory } from '../src/session-manager.js';

test('secures a new external session directory and existing credentials', async () => {
  const root = await mkdtemp(join(tmpdir(), 'bizsense-wa-session-'));
  const session = join(root, 'session');
  await mkdir(session);
  await writeFile(join(session, 'creds.json'), '{}', { mode: 0o644 });
  await prepareSessionDirectory(session);
  assert.equal((await stat(session)).mode & 0o777, 0o700);
  assert.equal((await stat(join(session, 'creds.json'))).mode & 0o777, 0o600);
});

test('rejects repository paths and symlinked session directories', async () => {
  await assert.rejects(prepareSessionDirectory(process.cwd()), /outside the repository/);
  const root = await mkdtemp(join(tmpdir(), 'bizsense-wa-link-'));
  const target = join(root, 'target');
  const link = join(root, 'link');
  await mkdir(target);
  await symlink(target, link);
  await assert.rejects(prepareSessionDirectory(link), /Unsafe WhatsApp session directory/);
});
