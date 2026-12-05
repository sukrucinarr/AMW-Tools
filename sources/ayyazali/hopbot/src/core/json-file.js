// Atomic JSON writes: write a temp file, then rename it over the target, so a
// crash never leaves a half-written file.
import fs from 'node:fs';

export function writeJsonAtomic(file, value, mode) {
  const tmp = `${file}.${process.pid}.${Math.random().toString(36).slice(2)}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value), mode ? { mode } : undefined);
  fs.renameSync(tmp, file);
}
