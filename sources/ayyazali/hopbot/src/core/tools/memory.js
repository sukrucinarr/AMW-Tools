// Implements Claude's memory tool (memory_20250818) for one agent. Claude sees
// paths under /memories; they map onto <userData>/agents/<id>/memories and every
// path is checked so nothing outside that folder can be read or written.
import fs from 'node:fs/promises';
import path from 'node:path';
import { resolveInside } from './editor.js';

export const MEMORY_TOOL = { type: 'memory_20250818', name: 'memory' };
const VIEW_LIMIT = 16_000;
const MAX_FILE_CHARS = 100_000;

export class MemoryPathError extends Error {}

/** Maps a /memories path to a real path inside root, or throws. */
export async function memoryPath(root, virtualPath) {
  if (typeof virtualPath !== 'string') throw new MemoryPathError('path is required');
  let decoded;
  try {
    decoded = decodeURIComponent(virtualPath);
  } catch {
    throw new MemoryPathError(`invalid path ${virtualPath}`);
  }
  if (decoded !== '/memories' && !decoded.startsWith('/memories/')) {
    throw new MemoryPathError(`paths must start with /memories (got ${virtualPath})`);
  }
  const rest = decoded.slice('/memories'.length).replace(/^\/+/, '');
  if (rest.split(/[\\/]/).some((part) => part === '..')) throw new MemoryPathError(`path ${virtualPath} leaves /memories`);
  try {
    return await resolveInside(root, rest || '.');
  } catch (error) {
    throw new MemoryPathError(error.message);
  }
}

function human(bytes) {
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}K`;
  return `${(bytes / 1024 / 1024).toFixed(1)}M`;
}

async function exists(p) {
  try {
    return await fs.stat(p);
  } catch {
    return null;
  }
}

async function listing(root, dir, virtualDir) {
  const lines = [];
  async function size(p) {
    const stat = await fs.stat(p);
    if (!stat.isDirectory()) return stat.size;
    let total = 0;
    for (const e of await fs.readdir(p)) total += await size(path.join(p, e));
    return total;
  }
  lines.push(`${human(await size(dir))}\t${virtualDir}`);
  async function walk(current, virtual, depth) {
    const entries = (await fs.readdir(current, { withFileTypes: true }))
      .filter((e) => !e.name.startsWith('.') && e.name !== 'node_modules')
      .sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      const full = path.join(current, entry.name);
      const v = `${virtual}/${entry.name}`;
      lines.push(`${human(await size(full))}\t${v}`);
      if (entry.isDirectory() && depth < 2) await walk(full, v, depth + 1);
    }
  }
  await walk(dir, virtualDir.replace(/\/$/, ''), 1);
  return `Here're the files and directories up to 2 levels deep in ${virtualDir}, excluding hidden items and node_modules:\n${lines.join('\n')}`;
}

const numbered = (text, start = 1) =>
  text
    .split('\n')
    .map((line, i) => `${String(start + i).padStart(6)}\t${line}`)
    .join('\n');

/**
 * Runs one memory command. Returns the result text; throws an Error whose
 * message is the error text to return to Claude (with is_error).
 */
export async function runMemory(root, input = {}) {
  await fs.mkdir(root, { recursive: true });
  const { command } = input;
  switch (command) {
    case 'view': {
      const target = await memoryPath(root, input.path);
      const stat = await exists(target);
      if (!stat) throw new Error(`The path ${input.path} does not exist. Please provide a valid path.`);
      if (stat.isDirectory()) return listing(root, target, input.path);
      const text = await fs.readFile(target, 'utf8');
      const lines = text.split('\n');
      if (Array.isArray(input.view_range)) {
        let [start, end] = input.view_range;
        if (end === -1) end = lines.length;
        if (!(start >= 1 && start <= lines.length && end >= start)) throw new Error(`Invalid view_range ${JSON.stringify(input.view_range)}`);
        return `Here's the content of ${input.path} with line numbers:\n${numbered(lines.slice(start - 1, end).join('\n'), start)}`;
      }
      let shown = numbered(text);
      if (shown.length > VIEW_LIMIT) shown = `${shown.slice(0, VIEW_LIMIT)}\n[truncated; view more with view_range]`;
      return `Here's the content of ${input.path} with line numbers:\n${shown}`;
    }
    case 'create': {
      const target = await memoryPath(root, input.path);
      if (target === (await fs.realpath(root))) throw new Error('Error: /memories itself is a directory');
      if (typeof input.file_text !== 'string') throw new Error('Error: file_text is required');
      if (input.file_text.length > MAX_FILE_CHARS) throw new Error(`Error: memory files must be at most ${MAX_FILE_CHARS} characters`);
      await fs.mkdir(path.dirname(target), { recursive: true });
      await fs.writeFile(target, input.file_text, 'utf8');
      return `File created successfully at: ${input.path}`;
    }
    case 'str_replace': {
      const target = await memoryPath(root, input.path);
      const stat = await exists(target);
      if (!stat || stat.isDirectory()) throw new Error(`Error: The path ${input.path} does not exist. Please provide a valid path.`);
      const text = await fs.readFile(target, 'utf8');
      const oldStr = String(input.old_str ?? '');
      const hits = [];
      let at = text.indexOf(oldStr);
      while (oldStr && at !== -1) {
        hits.push(text.slice(0, at).split('\n').length);
        at = text.indexOf(oldStr, at + 1);
      }
      if (hits.length === 0) throw new Error(`No replacement was performed, old_str \`${oldStr}\` did not appear verbatim in ${input.path}.`);
      if (hits.length > 1) throw new Error(`No replacement was performed. Multiple occurrences of old_str \`${oldStr}\` in lines: ${hits.join(', ')}. Please ensure it is unique`);
      const updated = text.replace(oldStr, () => input.new_str ?? '');
      if (updated.length > MAX_FILE_CHARS) throw new Error(`Error: memory files must be at most ${MAX_FILE_CHARS} characters`);
      await fs.writeFile(target, updated, 'utf8');
      const line = hits[0];
      const snippet = updated.split('\n').slice(Math.max(0, line - 3), line + 3).join('\n');
      return `The memory file has been edited.\n${numbered(snippet, Math.max(1, line - 2))}`;
    }
    case 'insert': {
      const target = await memoryPath(root, input.path);
      const stat = await exists(target);
      if (!stat || stat.isDirectory()) throw new Error(`Error: The path ${input.path} does not exist`);
      const lines = (await fs.readFile(target, 'utf8')).split('\n');
      const n = input.insert_line;
      if (!Number.isInteger(n) || n < 0 || n > lines.length) {
        throw new Error(`Error: Invalid \`insert_line\` parameter: ${n}. It should be within the range of lines of the file: [0, ${lines.length}]`);
      }
      lines.splice(n, 0, String(input.insert_text ?? '').replace(/\n$/, ''));
      await fs.writeFile(target, lines.join('\n'), 'utf8');
      return `The file ${input.path} has been edited.`;
    }
    case 'delete': {
      const target = await memoryPath(root, input.path);
      if (target === (await fs.realpath(root))) throw new Error('Error: the /memories directory itself cannot be deleted');
      if (!(await exists(target))) throw new Error(`Error: The path ${input.path} does not exist`);
      await fs.rm(target, { recursive: true, force: true });
      return `Successfully deleted ${input.path}`;
    }
    case 'rename': {
      const from = await memoryPath(root, input.old_path);
      const to = await memoryPath(root, input.new_path);
      const realRoot = await fs.realpath(root);
      if (from === realRoot || to === realRoot) throw new Error('Error: the /memories directory itself cannot be renamed');
      if (!(await exists(from))) throw new Error(`Error: The path ${input.old_path} does not exist`);
      if (await exists(to)) throw new Error(`Error: The destination ${input.new_path} already exists`);
      await fs.mkdir(path.dirname(to), { recursive: true });
      await fs.rename(from, to);
      return `Successfully renamed ${input.old_path} to ${input.new_path}`;
    }
    default:
      throw new Error(`Error: unknown command ${command}`);
  }
}
