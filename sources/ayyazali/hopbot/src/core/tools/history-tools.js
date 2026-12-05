// search_history and read_history: let an agent look back through its whole
// conversation as stored on disk, including the parts that were replaced by a
// summary or whose tool output was cleared to save context. Nothing is lost when
// a thread is summarized; these tools are how the agent gets the details back.

export const HISTORY_LIMITS = { query: 500, results: 30, read: 20, chars: 40_000, snippet: 160, field: 4000 };

export const HISTORY_TOOLS = [
  {
    name: 'search_history',
    description:
      "Search your whole conversation with the user, including the older parts that were replaced by a summary and tool output that was cleared to save space. Use it when you need an exact detail from earlier (a file path, a number, what the user said, a command's output) that isn't in the summary or your memory. Matches every word of the query, newest first; each result has a message number to open with read_history.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: 'Words to look for, e.g. "invoice template path" or "staging password reset". Case doesn\'t matter.' },
        limit: { type: 'integer', description: `How many matches to return, newest first. Default 10, at most ${HISTORY_LIMITS.results}.` },
      },
      required: ['query'],
      additionalProperties: false,
    },
  },
  {
    name: 'read_history',
    description: `Read part of your conversation by message number (from search_history results), including messages from before a summary. Returns up to ${HISTORY_LIMITS.read} messages with tool calls and their output.`,
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        from: { type: 'integer', description: 'First message number to read.' },
        to: { type: 'integer', description: 'Last message number to read (inclusive). Defaults to a few messages after from.' },
      },
      required: ['from'],
      additionalProperties: false,
    },
  },
];

export const HISTORY_TOOL_NAMES = new Set(HISTORY_TOOLS.map((t) => t.name));

export const HISTORY_INPUT_LIMITS = {
  query: { maxLength: HISTORY_LIMITS.query },
};

const clip = (text, n) => (text.length > n ? `${text.slice(0, n)}… [${text.length - n} more characters]` : text);

function resultText(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return content ? JSON.stringify(content) : '';
  return content.map((b) => (b.type === 'text' ? b.text : b.type === 'image' ? '[image]' : '')).filter(Boolean).join('\n');
}

/** One stored message as plain text lines, the way search and read show it. `skip` holds tool_use ids to leave out. */
export function messageText(message, { field = HISTORY_LIMITS.field, skip = null } = {}) {
  if (typeof message.content === 'string') return message.content;
  const parts = [];
  for (const block of message.content ?? []) {
    if (skip?.has(block.id ?? block.tool_use_id)) continue;
    switch (block.type) {
      case 'text':
        if (block.text) parts.push(block.text);
        break;
      case 'image':
        parts.push('[image]');
        break;
      case 'tool_use':
      case 'server_tool_use':
        parts.push(`[called ${block.name}] ${clip(JSON.stringify(block.input ?? {}), field)}`);
        break;
      case 'tool_result':
        parts.push(`[${block.is_error ? 'error' : 'result'}] ${clip(resultText(block.content), field)}`);
        break;
      case 'web_search_tool_result':
        if (Array.isArray(block.content)) parts.push(`[search results] ${block.content.map((r) => `${r.title ?? ''} ${r.url ?? ''}`.trim()).join('; ')}`);
        break;
      case 'web_fetch_tool_result':
        if (block.content?.url) parts.push(`[read page] ${block.content.url}`);
        break;
      default:
        break; // thinking and other blocks aren't part of the searchable record
    }
  }
  return parts.join('\n');
}

const SPEAKER = { user: 'user', assistant: 'you', system: 'system note' };

function speaker(message) {
  if (message.role === 'user' && Array.isArray(message.content) && message.content.every((b) => b.type === 'tool_result')) return 'tool output';
  return SPEAKER[message.role] ?? message.role;
}

/** When the turn containing message `index` started, from the thread's turn times. */
function dateOf(thread, index) {
  let when = null;
  for (const t of thread.turnTimes ?? []) {
    if (t.start > index) break;
    when = t.startedAt;
  }
  return when ? `${new Date(when).toISOString().slice(0, 16).replace('T', ' ')} UTC` : null;
}

function header(thread, index, message) {
  const date = dateOf(thread, index);
  return `#${index} · ${speaker(message)}${date ? ` · ${date}` : ''}`;
}

export function searchHistory(thread, input) {
  const words = String(input.query ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) throw new Error('query is empty');
  const limit = Math.min(HISTORY_LIMITS.results, Math.max(1, Math.floor(input.limit ?? 10)));
  const messages = thread.messages ?? [];
  // Earlier searches would match themselves; leave history lookups out.
  const skip = new Set();
  for (const m of messages) {
    if (m.role === 'assistant' && Array.isArray(m.content)) for (const b of m.content) if (b.type === 'tool_use' && HISTORY_TOOL_NAMES.has(b.name)) skip.add(b.id);
  }
  const hits = [];
  for (let i = messages.length - 1; i >= 0 && hits.length < limit; i--) {
    const text = messageText(messages[i], { field: Infinity, skip });
    if (!text.trim()) continue;
    const lower = text.toLowerCase();
    if (!words.every((w) => lower.includes(w))) continue;
    const at = lower.indexOf(words[0]);
    const start = Math.max(0, at - HISTORY_LIMITS.snippet);
    const end = Math.min(text.length, at + words[0].length + HISTORY_LIMITS.snippet);
    const snippet = `${start > 0 ? '…' : ''}${text.slice(start, end).replace(/\s+/g, ' ').trim()}${end < text.length ? '…' : ''}`;
    hits.push(`${header(thread, i, messages[i])}\n${snippet}`);
  }
  if (!hits.length) return `No messages contain all of: ${words.join(', ')}. Try fewer or different words.`;
  return `${hits.length} match${hits.length === 1 ? '' : 'es'} (newest first; the conversation has ${messages.length} messages):\n\n${hits.join('\n\n')}`;
}

export function readHistory(thread, input) {
  const messages = thread.messages ?? [];
  if (!messages.length) return 'The conversation is empty.';
  const from = Math.max(0, Math.min(messages.length - 1, Math.floor(input.from ?? 0)));
  const to = Math.min(messages.length - 1, from + HISTORY_LIMITS.read - 1, Math.floor(input.to ?? from + 5));
  const out = [];
  let used = 0;
  let last = from - 1;
  for (let i = from; i <= to; i++) {
    const body = messageText(messages[i]);
    if (!body.trim()) {
      last = i;
      continue;
    }
    const entry = `${header(thread, i, messages[i])}\n${body}`;
    if (used + entry.length > HISTORY_LIMITS.chars && out.length) break;
    out.push(entry);
    used += entry.length;
    last = i;
  }
  const more = last < messages.length - 1 ? `\n\n(Messages ${last + 1}-${messages.length - 1} follow; read on with from: ${last + 1}.)` : '';
  return `${out.join('\n\n') || `Messages ${from}-${last} have no text.`}${more}`;
}
