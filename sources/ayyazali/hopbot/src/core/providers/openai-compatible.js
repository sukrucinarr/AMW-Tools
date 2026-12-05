// Talks to OpenAI-style chat completion APIs (OpenAI itself, OpenRouter) while
// looking like the Anthropic SDK's `beta.messages.stream()` to the agent loop:
// requests are written in the Anthropic shape and translated here, and replies
// come back as Anthropic-shaped stream events and a final message with text and
// tool_use blocks. So the loop, the tools, approvals, memory and summaries work
// the same for every model.
//
// What doesn't carry over: Anthropic's server-side tools (web search and fetch),
// the computer-use toolset, context editing and thinking blocks. The model is
// told which of its tools are missing; it can still use the shell (curl) for
// the web.
import Anthropic from '@anthropic-ai/sdk';

// Anthropic defines these tools' inputs itself; other models need the schemas spelled out.
const BUILT_IN_SCHEMAS = {
  bash: {
    description: 'Run a command in a persistent bash shell. The working folder and environment carry over between calls. Set restart to true to start a fresh shell.',
    parameters: {
      type: 'object',
      properties: {
        command: { type: 'string', description: 'The command to run.' },
        restart: { type: 'boolean', description: 'Restart the shell instead of running a command.' },
      },
    },
  },
  str_replace_based_edit_tool: {
    description: 'View, create and edit text files. view shows a file with line numbers (or a folder listing); create writes a new file; str_replace replaces one exact, unique occurrence of old_str; insert adds insert_text after line insert_line (0 for the top).',
    parameters: {
      type: 'object',
      properties: {
        command: { type: 'string', enum: ['view', 'create', 'str_replace', 'insert'] },
        path: { type: 'string', description: 'Absolute path of the file or folder.' },
        file_text: { type: 'string', description: 'For create: the whole file.' },
        old_str: { type: 'string', description: 'For str_replace: the exact text to replace.' },
        new_str: { type: 'string', description: 'For str_replace: the replacement.' },
        insert_line: { type: 'integer', description: 'For insert: the line to insert after.' },
        insert_text: { type: 'string', description: 'For insert: the text to insert.' },
        view_range: { type: 'array', items: { type: 'integer' }, description: 'For view: [first line, last line], -1 for the end.' },
      },
      required: ['command', 'path'],
    },
  },
  memory: {
    description: 'Your memory folder, /memories, kept across conversations. Check it at the start of a task and save what you learn. Commands: view, create, str_replace, insert, delete, rename.',
    parameters: {
      type: 'object',
      properties: {
        command: { type: 'string', enum: ['view', 'create', 'str_replace', 'insert', 'delete', 'rename'] },
        path: { type: 'string', description: 'A path under /memories.' },
        file_text: { type: 'string' },
        old_str: { type: 'string' },
        new_str: { type: 'string' },
        insert_line: { type: 'integer' },
        insert_text: { type: 'string' },
        view_range: { type: 'array', items: { type: 'integer' } },
        old_path: { type: 'string', description: 'For rename.' },
        new_path: { type: 'string', description: 'For rename.' },
      },
      required: ['command'],
    },
  },
};

const STOP_REASONS = { stop: 'end_turn', tool_calls: 'tool_use', function_call: 'tool_use', length: 'max_tokens', content_filter: 'refusal' };
const EFFORT = { low: 'low', medium: 'medium', high: 'high', xhigh: 'high', max: 'high' };

/** Reasoning models take `reasoning_effort` on OpenAI; others reject it. */
const openAIReasons = (model) => /^(o\d|gpt-5)/.test(model);

/** Tool call ids must be safe to send back to any provider, Anthropic included. */
const safeId = (id, n) => (String(id ?? '').replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 64) || `call_${Date.now().toString(36)}_${n}`);

function textOf(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.filter((b) => b.type === 'text').map((b) => b.text).join('\n');
}

function imagePart(block) {
  if (block.source?.type === 'base64') return { type: 'image_url', image_url: { url: `data:${block.source.media_type};base64,${block.source.data}` } };
  if (block.source?.type === 'url') return { type: 'image_url', image_url: { url: block.source.url } };
  return null;
}

function documentPart(block) {
  if (block.source?.type === 'base64' && block.source.media_type === 'application/pdf') {
    return { type: 'file', file: { filename: block.title ?? 'document.pdf', file_data: `data:application/pdf;base64,${block.source.data}` } };
  }
  if (block.source?.type === 'text') return { type: 'text', text: block.source.data };
  return null;
}

/**
 * One Anthropic message as one or more chat messages. `files: false` leaves out
 * PDFs (local servers don't take them; the attachments note says where they are saved).
 */
export function convertMessage(message, { files = true } = {}) {
  if (message.role === 'system') return [{ role: 'system', content: textOf(message.content) }];
  const blocks = typeof message.content === 'string' ? [{ type: 'text', text: message.content }] : message.content ?? [];

  if (message.role === 'assistant') {
    const text = blocks.filter((b) => b.type === 'text').map((b) => b.text).join('\n');
    const calls = blocks.filter((b) => b.type === 'tool_use').map((b) => ({ id: b.id, type: 'function', function: { name: b.name, arguments: JSON.stringify(b.input ?? {}) } }));
    // Thinking and server-side tool blocks (from a Claude model earlier in the thread) don't carry over.
    if (!text && !calls.length) return [{ role: 'assistant', content: '' }];
    return [{ role: 'assistant', content: text || null, ...(calls.length ? { tool_calls: calls } : {}) }];
  }

  // A user message: tool results go first, each as a "tool" message, then
  // everything else (text, images, files, and images that came back from tools).
  const out = [];
  const parts = [];
  const toolImages = [];
  for (const b of blocks) {
    if (b.type === 'tool_result') {
      const content = typeof b.content === 'string' ? b.content : Array.isArray(b.content) ? b.content : [];
      const text = typeof content === 'string' ? content : content.filter((c) => c.type === 'text').map((c) => c.text).join('\n');
      const images = Array.isArray(content) ? content.filter((c) => c.type === 'image').map(imagePart).filter(Boolean) : [];
      out.push({ role: 'tool', tool_call_id: b.tool_use_id, content: `${b.is_error ? 'Error: ' : ''}${text || (images.length ? '(image attached below)' : '(no output)')}` });
      toolImages.push(...images);
    } else if (b.type === 'text') parts.push({ type: 'text', text: b.text });
    else if (b.type === 'image') {
      const p = imagePart(b);
      if (p) parts.push(p);
    } else if (b.type === 'document' && (files || b.source?.type === 'text')) {
      const p = documentPart(b);
      if (p) parts.push(p);
    }
  }
  if (toolImages.length) parts.unshift({ type: 'text', text: 'Images returned by the tool calls above:' }, ...toolImages);
  if (parts.length) out.push({ role: 'user', content: parts.every((p) => p.type === 'text') ? parts.map((p) => p.text).join('\n') : parts });
  return out;
}

/** Anthropic tool definitions as chat-completion functions, plus what had to be left out. */
export function convertTools(tools = []) {
  const out = [];
  const missing = new Set();
  for (const t of tools) {
    if (t.type && /^computer/.test(t.type)) missing.add('computer');
    else if (t.type && /^web_(search|fetch)/.test(t.type)) missing.add('web');
    else if (t.type && BUILT_IN_SCHEMAS[t.name]) out.push({ type: 'function', function: { name: t.name, ...BUILT_IN_SCHEMAS[t.name] } });
    else if (t.input_schema) out.push({ type: 'function', function: { name: t.name, description: t.description ?? '', parameters: t.input_schema } });
    else if (t.type) missing.add(t.name ?? t.type);
  }
  return { tools: out, missing };
}

function convertToolChoice(choice) {
  switch (choice?.type) {
    case 'none': return 'none';
    case 'any': return 'required';
    case 'tool': return { type: 'function', function: { name: choice.name } };
    default: return 'auto';
  }
}

const MISSING_NOTES = {
  computer: 'Computer use is not available with the model this conversation is using, so you cannot see or control a screen. Say so if the user asks for it.',
  web: 'Built-in web search and web fetch are not available with this model. When you need the web, fetch pages with curl in the shell.',
};

/** The chat-completion request for an Anthropic-shaped `params`. */
export function buildRequest(params, provider) {
  const { tools, missing } = convertTools(params.tools);
  const system = [textOf(params.system), ...[...missing].map((m) => MISSING_NOTES[m]).filter(Boolean)].filter(Boolean).join('\n\n');
  const files = provider !== 'custom';
  const messages = [...(system ? [{ role: 'system', content: system }] : []), ...params.messages.flatMap((m) => convertMessage(m, { files }))];
  const body = { model: params.model, messages, stream: true, stream_options: { include_usage: true } };
  const choice = convertToolChoice(params.tool_choice);
  if (tools.length && choice !== 'none') {
    body.tools = tools;
    body.tool_choice = choice;
  }
  const effort = EFFORT[params.output_config?.effort];
  if (effort && provider === 'openrouter') body.reasoning = { effort };
  if (effort && provider === 'openai' && openAIReasons(params.model)) body.reasoning_effort = effort;
  return body;
}

function apiError(provider, status, body, headers) {
  const error = Anthropic.APIError.generate(status, body?.error ?? body, body?.error?.message ?? body?.message ?? `HTTP ${status}`, headers);
  error.provider = provider;
  return error;
}

/** The lines of a server-sent event stream. */
async function* sseData(body, signal) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, nl).replace(/\r$/, '');
        buffer = buffer.slice(nl + 1);
        if (line.startsWith('data:')) yield line.slice(5).trim();
      }
    }
    if (buffer.startsWith('data:')) yield buffer.slice(5).trim();
  } finally {
    if (signal?.aborted) reader.cancel().catch(() => {});
    reader.releaseLock?.();
  }
}

export class OpenAICompatible {
  /**
   * @param {{ provider: string, label: string, apiKey: string, baseURL: string, headers?: object, fetch?: typeof fetch }} options
   */
  constructor({ provider, label, apiKey, baseURL, headers = {}, fetch: fetchImpl = globalThis.fetch }) {
    Object.assign(this, { provider, label, apiKey, baseURL, headers, fetchImpl });
  }

  /** Like the Anthropic SDK's stream: iterate for events, then await finalMessage(). */
  stream(params, { signal, model = params.model } = {}) {
    let settle;
    const final = new Promise((resolve, reject) => {
      settle = { resolve, reject };
    });
    final.catch(() => {});
    const self = this;
    async function* events() {
      try {
        settle.resolve(yield* self.#run(params, signal, model));
      } catch (error) {
        settle.reject(error);
        throw error;
      }
    }
    const iterator = events();
    let consumed = false;
    return {
      [Symbol.asyncIterator]() {
        consumed = true;
        return iterator;
      },
      async finalMessage() {
        if (!consumed) {
          consumed = true;
          for await (const _ of iterator); // eslint-disable-line no-empty
        }
        return final;
      },
    };
  }

  async *#run(params, signal, model) {
    let response;
    try {
      response = await this.fetchImpl(`${this.baseURL}/chat/completions`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${this.apiKey}`, ...this.headers },
        body: JSON.stringify(buildRequest(params, this.provider)),
        signal,
      });
    } catch (cause) {
      if (signal?.aborted) throw new Anthropic.APIUserAbortError();
      const error = new Anthropic.APIConnectionError({ message: `Couldn't reach ${this.label}.`, cause });
      error.provider = this.provider;
      throw error;
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw apiError(this.provider, response.status, body, response.headers);
    }

    const blocks = []; // by index: { type, text } | { type: 'tool_use', id, name, args }
    const toolIndex = new Map(); // the API's tool call index -> our block index
    let textAt = null;
    let thinkingAt = null;
    let finish = null;
    let usage = null;
    let id = null;
    const open = (block) => {
      blocks.push(block);
      return blocks.length - 1;
    };

    try {
      for await (const data of sseData(response.body, signal)) {
        if (data === '[DONE]') break;
        let chunk;
        try {
          chunk = JSON.parse(data);
        } catch {
          continue;
        }
        if (chunk.error) throw apiError(this.provider, Number(chunk.error.code) || 500, chunk, response.headers);
        id ??= chunk.id;
        if (chunk.usage) usage = chunk.usage;
        const choice = chunk.choices?.[0];
        if (!choice) continue;
        const delta = choice.delta ?? {};
        const reasoning = delta.reasoning ?? delta.reasoning_content;
        if (typeof reasoning === 'string' && reasoning) {
          if (thinkingAt === null) {
            thinkingAt = open({ type: 'thinking', thinking: '' });
            yield { type: 'content_block_start', index: thinkingAt, content_block: { type: 'thinking', thinking: '' } };
          }
          blocks[thinkingAt].thinking += reasoning;
          yield { type: 'content_block_delta', index: thinkingAt, delta: { type: 'thinking_delta', thinking: reasoning } };
        }
        if (typeof delta.content === 'string' && delta.content) {
          if (textAt === null) {
            textAt = open({ type: 'text', text: '' });
            yield { type: 'content_block_start', index: textAt, content_block: { type: 'text', text: '' } };
          }
          blocks[textAt].text += delta.content;
          yield { type: 'content_block_delta', index: textAt, delta: { type: 'text_delta', text: delta.content } };
        }
        for (const call of delta.tool_calls ?? []) {
          const key = call.index ?? toolIndex.size;
          let at = toolIndex.get(key);
          if (at === undefined) {
            at = open({ type: 'tool_use', id: safeId(call.id, key), name: call.function?.name ?? '', args: '' });
            toolIndex.set(key, at);
            yield { type: 'content_block_start', index: at, content_block: { type: 'tool_use', id: blocks[at].id, name: blocks[at].name, input: {} } };
          } else if (call.function?.name && !blocks[at].name) {
            blocks[at].name = call.function.name;
          }
          if (call.function?.arguments) blocks[at].args += call.function.arguments;
        }
        if (choice.finish_reason) finish = choice.finish_reason;
      }
    } catch (error) {
      if (signal?.aborted) throw new Anthropic.APIUserAbortError();
      throw error;
    }
    if (signal?.aborted) throw new Anthropic.APIUserAbortError();

    // Thinking from another provider can't be sent back to Claude later, so it isn't kept.
    const content = [];
    for (const b of blocks) {
      if (b.type === 'text' && b.text) content.push({ type: 'text', text: b.text });
      if (b.type === 'tool_use') {
        let input;
        try {
          input = b.args.trim() ? JSON.parse(b.args) : {};
        } catch {
          // Not an API error, so the loop retries the request.
          throw new Error(`The model sent an unreadable input for ${b.name}.`);
        }
        content.push({ type: 'tool_use', id: b.id, name: b.name, input: input && typeof input === 'object' ? input : {} });
      }
    }
    const hasTools = content.some((b) => b.type === 'tool_use');
    const cached = usage?.prompt_tokens_details?.cached_tokens ?? 0;
    return {
      id: id ?? `msg_${Date.now().toString(36)}`,
      type: 'message',
      role: 'assistant',
      model,
      content,
      stop_reason: hasTools ? 'tool_use' : (STOP_REASONS[finish] ?? 'end_turn'),
      stop_sequence: null,
      usage: { input_tokens: Math.max(0, (usage?.prompt_tokens ?? 0) - cached), cache_read_input_tokens: cached, cache_creation_input_tokens: 0, output_tokens: usage?.completion_tokens ?? 0 },
    };
  }
}
