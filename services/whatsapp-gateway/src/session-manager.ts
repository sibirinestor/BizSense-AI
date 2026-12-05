import { chmod, lstat, mkdir, readdir } from 'node:fs/promises';
import { relative, resolve, sep } from 'node:path';

function inside(parent: string, child: string): boolean {
  const rel = relative(parent, child);
  return rel === '' || (!rel.startsWith(`..${sep}`) && rel !== '..' && !rel.startsWith(sep));
}

export async function prepareSessionDirectory(path: string): Promise<void> {
  const sessionPath = resolve(path);
  const repositoryRoot = resolve(process.cwd(), '../..');
  if (inside(repositoryRoot, sessionPath)) throw new Error('WhatsApp session path must be outside the repository');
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
