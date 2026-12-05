// Implements Claude's text editor tool (text_editor_20250728), confined to the
// chat's workspace folder. Every model-supplied path is untrusted: it is
// resolved, symlinks are followed, and anything outside the workspace is refused.
import fs from 'node:fs/promises';
import path from 'node:path';

const MAX_VIEW_CHARS = 60_000;

export class PathError extends Error {}

async function realpathOrParent(target) {
  // A file being created doesn't exist yet: canonicalize its nearest existing ancestor.
  let current = target;
  const tail = [];
  for (;;) {
    try {
      const real = await fs.realpath(current);
      return path.join(real, ...tail.reverse());
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      const parent = path.dirname(current);
      if (parent === current) throw error;
      tail.push(path.basename(current));
      current = parent;
    }
  }
}

export async function resolveInside(root, requested) {
  if (typeof requested !== 'string' || requested.length === 0) throw new PathError('path is required');
  const realRoot = await fs.realpath(root);
  const lexical = path.resolve(realRoot, requested);
  const real = await realpathOrParent(lexical);
  const relative = path.relative(realRoot, real);
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) {
    throw new PathError(`${requested} is outside the workspace (${realRoot})`);
  }
  return real;
}

function numbered(text, startLine = 1) {
  return text
    .split('\n')
    .map((line, i) => `${String(startLine + i).padStart(6)}\t${line}`)
    .join('\n');
}

async function listDirectory(dir, root, depth = 2) {
  const lines = [];
  async function walk(current, level) {
    const entries = (await fs.readdir(current, { withFileTypes: true }))
      .filter((e) => !e.name.startsWith('.') && e.name !== 'node_modules')
      .sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      const full = path.join(current, entry.name);
      lines.push(`${path.relative(root, full)}${entry.isDirectory() ? '/' : ''}`);
      if (entry.isDirectory() && level < depth) await walk(full, level + 1);
      if (lines.length > 500) return;
    }
  }
  await walk(dir, 1);
  return lines.join('\n') || '(empty directory)';
}

/** Describes what an edit will do, for the approval card. Never touches disk. */
export function describeEdit(input) {
  switch (input.command) {
    case 'create':
      return { title: `Create ${input.path}`, detail: input.file_text ?? '' };
    case 'str_replace':
      return { title: `Edit ${input.path}`, detail: `- ${input.old_str ?? ''}\n+ ${input.new_str ?? ''}` };
    case 'insert':
      return { title: `Insert into ${input.path} after line ${input.insert_line}`, detail: input.insert_text ?? '' };
    default:
      return { title: `${input.command} ${input.path}`, detail: '' };
  }
}

export function isWrite(input) {
  return input?.command !== 'view';
}

export async function runEditor(root, input) {
  const target = await resolveInside(root, input.path);
  switch (input.command) {
    case 'view': {
      const stat = await fs.stat(target);
      if (stat.isDirectory()) return listDirectory(target, await fs.realpath(root));
      const text = await fs.readFile(target, 'utf8');
      const lines = text.split('\n');
      let start = 1;
      let end = lines.length;
      if (Array.isArray(input.view_range)) {
        [start, end] = input.view_range;
        if (end === -1) end = lines.length;
        if (start < 1 || start > lines.length || end < start) throw new Error(`invalid view_range ${JSON.stringify(input.view_range)}`);
      }
      const shown = numbered(lines.slice(start - 1, end).join('\n'), start);
      return shown.length > MAX_VIEW_CHARS ? `${shown.slice(0, MAX_VIEW_CHARS)}\n[truncated; use view_range]` : shown;
    }
    case 'create': {
      if (typeof input.file_text !== 'string') throw new Error('file_text is required');
      await fs.mkdir(path.dirname(target), { recursive: true });
      try {
        await fs.copyFile(target, `${target}.bak`);
      } catch (error) {
        if (error.code !== 'ENOENT') throw error;
      }
      await fs.writeFile(target, input.file_text, 'utf8');
      return `Created ${input.path}`;
    }
    case 'str_replace': {
      if (typeof input.old_str !== 'string') throw new Error('old_str is required');
      const text = await fs.readFile(target, 'utf8');
      const count = text.split(input.old_str).length - 1;
      if (count === 0) throw new Error('old_str was not found in the file');
      if (count > 1) throw new Error(`old_str matches ${count} places; include more context so it is unique`);
      await fs.writeFile(target, text.replace(input.old_str, () => input.new_str ?? ''), 'utf8');
      return `Edited ${input.path}`;
    }
    case 'insert': {
      const text = await fs.readFile(target, 'utf8');
      const lines = text.split('\n');
      const at = input.insert_line;
      if (!Number.isInteger(at) || at < 0 || at > lines.length) throw new Error(`invalid insert_line ${at}`);
      lines.splice(at, 0, ...String(input.insert_text ?? '').split('\n'));
      await fs.writeFile(target, lines.join('\n'), 'utf8');
      return `Inserted text into ${input.path}`;
    }
    default:
      throw new Error(`unsupported command: ${input.command}`);
  }
}
