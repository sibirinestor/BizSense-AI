import assert from 'node:assert/strict';
import { mkdtemp, mkdir, stat, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { findRepositoryRoot, prepareSessionDirectory } from '../src/session-manager.js';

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

test('never treats the filesystem root as a repository root', async () => {
  // Render can expose a /.git marker. The root must stay a non-repository so
  // an external session path such as /tmp/wa-session is still accepted.
  assert.equal(await findRepositoryRoot('/'), null);
  const session = await mkdtemp(join(tmpdir(), 'bizsense-wa-root-'));
  await prepareSessionDirectory(session, '/');
  assert.equal((await stat(session)).mode & 0o777, 0o700);
});

test('finds the repository root and tolerates container layouts without a marker', async () => {
  assert.equal(await findRepositoryRoot(process.cwd()), resolve(process.cwd(), '../..'));

  // Docker images only copy the service sources: no .git marker exists and
  // every session path must still be accepted.
  const containerRoot = await mkdtemp(join(tmpdir(), 'bizsense-wa-container-'));
  assert.equal(await findRepositoryRoot(containerRoot), null);
  const session = join(containerRoot, 'wa-session');
  await prepareSessionDirectory(session, containerRoot);
  assert.equal((await stat(session)).mode & 0o777, 0o700);
});
