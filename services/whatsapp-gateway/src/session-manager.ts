import { chmod, lstat, mkdir, readdir } from 'node:fs/promises';
import { dirname, join, relative, resolve, sep } from 'node:path';

function inside(parent: string, child: string): boolean {
  const rel = relative(parent, child);
  return rel === '' || (!rel.startsWith(`..${sep}`) && rel !== '..' && !rel.startsWith(sep));
}

// Walk up from a directory to find the repository marker. Docker images only
// copy the service sources, so no marker exists there: the containment check
// must be skipped instead of treating '/' as the repository root and rejecting
// every session path.
export async function findRepositoryRoot(start: string): Promise<string | null> {
  let current = resolve(start);
  for (;;) {
    const parent = dirname(current);
    // The filesystem root is never treated as a repository root. Some hosts
    // (notably Render) expose a /.git marker; treating it as the repository
    // would make every absolute session path look "inside the repository".
    if (parent === current) return null;
    try {
      const marker = await lstat(join(current, '.git'));
      if (marker.isDirectory() || marker.isFile()) return current;
    } catch {
      // No marker here; keep walking up.
    }
    current = parent;
  }
}

export async function prepareSessionDirectory(path: string, cwd = process.cwd()): Promise<void> {
  const sessionPath = resolve(path);
  const repositoryRoot = await findRepositoryRoot(cwd);
  if (repositoryRoot && inside(repositoryRoot, sessionPath)) {
    throw new Error('WhatsApp session path must be outside the repository');
  }
  await mkdir(sessionPath, { recursive: true, mode: 0o700 });
  const directory = await lstat(sessionPath);
  if (directory.isSymbolicLink() || !directory.isDirectory()) throw new Error('Unsafe WhatsApp session directory');
  await chmod(sessionPath, 0o700);
  for (const name of await readdir(sessionPath)) {
    const file = resolve(sessionPath, name);
    const info = await lstat(file);
    if (info.isSymbolicLink() || !info.isFile()) throw new Error('Unexpected item in WhatsApp session directory');
    await chmod(file, 0o600);
  }
}
