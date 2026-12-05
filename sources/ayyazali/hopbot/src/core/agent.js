// The agent loop: stream a Claude response, run the tools it asks for (after the
// user approves), send the results back, and repeat until Claude finishes.
// The conversation history is append-only: assistant content is stored exactly
// as returned, because thinking blocks must be passed back unchanged.
//
// A thread's history is split into segments. Requests send only the current
// segment, with the system prompt and tool list that segment started with. When
// the context grows too large (or the tool list changes), the runtime asks for a
// summary (see summarize) and starts a new segment from it.
import Anthropic from '@anthropic-ai/sdk';
import { MissingKeyError, PROVIDERS } from './providers/index.js';
import { SUMMARY_PROMPT } from './system-prompt.js';
import { toolDefinitions } from './tools/index.js';

export const MODELS = [
  { id: 'claude-opus-5-5', label: 'Claude Opus 5.5' },
  { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5' },
  { id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5' },
  { id: 'claude-fable-5-1', label: 'Claude Fable 5.1' },
];
export const DEFAULT_MODEL = 'claude-opus-5-5';

// Models that support the server-side refusal fallback ("default" routing) and
// the "updates" thinking display (progress notes between tool calls).
const FALLBACK_MODELS = new Set(['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-fable-5-1']);
const UPDATES_MODELS = new Set(['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-fable-5-1']);
const MAX_STEPS = 200;

// Context editing: once a request passes CLEAR_AT input tokens, the API replaces
// the output of older tool calls with a placeholder (the most recent KEEP stay),
// so threads are summarized far less often. It happens server-side, so the stored
// history stays complete and append-only (search_history can read it all), and it
// doesn't count as editing the conversation for preserved thinking. Memory,
// questions, agent replies and messages to the user are never cleared.
export const CONTEXT_EDITING = {
  type: 'clear_tool_uses_20250919',
  trigger: { type: 'input_tokens', value: 100_000 },
  keep: { type: 'tool_uses', value: 6 },
  clear_at_least: { type: 'input_tokens', value: 20_000 },
  exclude_tools: ['memory', 'ask_user', 'message_agent', 'send_to_user'],
};
const SUMMARY_STEPS = 8;
const RETRY = Symbol('retry');

/** The segment requests are built from. Chats from before segments existed are one segment. */
export function currentSegment(chat) {
  const segments = chat.segments;
  if (Array.isArray(segments) && segments.length) return segments[segments.length - 1];
  return { start: 0, system: chat.system, toolsVersion: chat.toolsVersion ?? 1, computerTools: Boolean(chat.computerUse) };
}

export function segmentMessages(chat) {
  return chat.messages.slice(currentSegment(chat).start);
}

export function requestParams(chat, { model, effort }) {
  const segment = currentSegment(chat);
  const betas = [];
  const params = {
    model,
    max_tokens: 64000,
    system: segment.system,
    tools: toolDefinitions(segment, { model }),
    messages: segmentMessages(chat),
    output_config: { effort },
    cache_control: { type: 'ephemeral' },
  };
  if (UPDATES_MODELS.has(model)) {
    betas.push('thinking-display-updates-2026-08-18');
    params.thinking = { type: 'adaptive', display: 'updates' };
  } else {
    params.thinking = { type: 'adaptive', display: 'summarized' };
  }
  betas.push('context-management-2025-06-27');
  params.context_management = { edits: [CONTEXT_EDITING] };
  if (FALLBACK_MODELS.has(model)) {
    betas.push('server-side-fallback-2026-07-01');
    params.fallbacks = 'default';
  }
  if (betas.length) params.betas = betas;
  return params;
}

/** Tokens the model saw on its last request: the size of the current context. */
export function contextTokens(usage) {
  if (!usage) return 0;
  return (usage.input_tokens ?? 0) + (usage.cache_read_input_tokens ?? 0) + (usage.cache_creation_input_tokens ?? 0) + (usage.output_tokens ?? 0);
}

export function describeApiError(error) {
  if (error instanceof MissingKeyError) return error.message;
  // Errors from OpenAI or OpenRouter carry the provider (see providers/openai-compatible.js).
  const who = PROVIDERS[error?.provider]?.errorName ?? PROVIDERS[error?.provider]?.label ?? 'Anthropic';
  if (error instanceof Anthropic.AuthenticationError) return `Your ${who} API key was rejected. Check it in Settings.`;
  if (error instanceof Anthropic.PermissionDeniedError) return `Your API key can't use this model or feature: ${error.message}`;
  if (error instanceof Anthropic.NotFoundError) return `Not found: ${error.message}`;
  if (error instanceof Anthropic.RateLimitError) return `Rate limited by ${who}. Wait a moment and try again.`;
  if (error instanceof Anthropic.BadRequestError) return `The API rejected the request: ${error.message}`;
  if (error instanceof Anthropic.InternalServerError) return `${who} had a server error. Try again.`;
  if (error instanceof Anthropic.APIConnectionError) return `Couldn't reach ${who === 'Anthropic' ? 'the Anthropic API' : who}. Check your connection.`;
  if (error instanceof Anthropic.APIError && error.status === 402) return `${who} says the account is out of credits.`;
  if (error instanceof Anthropic.APIError) return `API error ${error.status ?? ''}: ${error.message}`;
  return String(error?.message ?? error);
}

/**
 * If the app quit while tools were running, the history ends with tool_use
 * blocks that never got results, and the API rejects the next request. Answer
 * them so the conversation can continue.
 */
export function interruptedToolResults(messages) {
  const last = messages.at(-1);
  if (last?.role !== 'assistant' || !Array.isArray(last.content)) return [];
  return last.content
    .filter((b) => b.type === 'tool_use')
    .map((b) => ({
      type: 'tool_result',
      tool_use_id: b.id,
      ...(b.toolset_name ? { toolset_name: b.toolset_name } : {}),
      content: 'Not executed: HopBot was closed before this action ran.',
      is_error: true,
    }));
}

/**
 * Asks Claude to summarize the current segment so the thread can continue in a
 * new one. Reuses the segment's exact system prompt, tools and model so the
 * request hits the prompt cache. Before it writes the summary, Claude can save
 * what it still needs to its memory folder: `runMemory(input)` runs those memory
 * calls; every other tool is refused. The exchange isn't stored (the new segment
 * starts from the summary alone); only the memory files change. Returns the text.
 */
export async function summarize(client, chat, { model, effort }, { signal, runMemory = null } = {}) {
  const base = requestParams(chat, { model, effort });
  const messages = [...base.messages, { role: 'user', content: [{ type: 'text', text: SUMMARY_PROMPT }] }];
  for (let step = 0; step < SUMMARY_STEPS; step++) {
    const params = { ...base, max_tokens: 16000, messages, ...(runMemory && step < SUMMARY_STEPS - 1 ? {} : { tool_choice: { type: 'none' } }) };
    const message = await client.beta.messages.stream(params, { signal }).finalMessage();
    if (message.stop_reason === 'refusal') throw new Error('Claude declined to summarize this conversation.');
    const toolUses = message.content.filter((b) => b.type === 'tool_use');
    if (message.stop_reason === 'pause_turn' || toolUses.length) {
      messages.push({ role: 'assistant', content: message.content });
      if (!toolUses.length) continue;
      const results = [];
      for (const block of toolUses) {
        const answer = (content, isError = false) => results.push({ type: 'tool_result', tool_use_id: block.id, ...(block.toolset_name ? { toolset_name: block.toolset_name } : {}), content, ...(isError ? { is_error: true } : {}) });
        if (block.name !== 'memory' || !runMemory) {
          answer('Only the memory tool is available while summarizing. Save what you need, then write the summary.', true);
          continue;
        }
        try {
          answer(String(await runMemory(block.input ?? {})));
        } catch (error) {
          answer(String(error?.message ?? error), true);
        }
      }
      messages.push({ role: 'user', content: results });
      continue;
    }
    const text = message.content
      .filter((b) => b.type === 'text')
      .map((b) => b.text)
      .join('\n')
      .trim();
    if (!text) throw new Error('The summary came back empty.');
    return text;
  }
  throw new Error('The summary never finished.');
}

export class Agent {
  /**
   * @param {object} deps
   * @param {() => Anthropic} deps.createClient
   * @param {import('./tools/index.js').ToolExecutor} deps.executor
   * @param {(event) => void} deps.emit             sends UI events
   * @param {(chat) => {model, effort}} deps.getSettings  model and effort for this chat's agent
   * @param {(chat) => void} deps.save              persists the chat after each step
   * @param {(chat, { signal, client }) => Promise<void>} [deps.compactMidTurn]
   *   called after each round of tool results; summarizes the thread into a new
   *   segment when a long turn has made the context too large
   */
  constructor({ createClient, executor, emit, getSettings, save, compactMidTurn = null }) {
    Object.assign(this, { createClient, executor, emit, getSettings, save, compactMidTurn });
  }

  /**
   * Runs one user turn. `systemNote`, when given, is appended right after the
   * user's message as a role:"system" message (a profile or date change).
   */
  async send(chat, userContent, { signal, systemNote = null, client = null } = {}) {
    const emit = (type, data = {}) => this.emit({ chatId: chat.id, type, ...data });
    const userMessage = { role: 'user', content: [...interruptedToolResults(chat.messages), ...userContent] };
    chat.messages.push(userMessage);
    const noteMessage = systemNote ? { role: 'system', content: systemNote } : null;
    if (noteMessage) chat.messages.push(noteMessage);
    this.save(chat);
    emit('turn-start', { message: { role: 'user', content: userContent }, note: noteMessage, title: chat.title });

    client ??= this.createClient();
    try {
      for (let step = 0; step < MAX_STEPS; step++) {
        const message = await this.#streamWithRetry(client, chat, signal, emit);
        if (!message) return; // stopped or failed; already reported

        chat.contextTokens = contextTokens(message.usage);
        const toolUses = message.content.filter((b) => b.type === 'tool_use');
        switch (message.stop_reason) {
          case 'refusal':
            // Not stored: a refusal can cut a tool_use off without a result.
            emit('refusal', { explanation: message.stop_details?.explanation ?? null });
            return;
          case 'max_tokens':
            if (toolUses.length) {
              emit('error', { message: 'The response hit the output limit in the middle of a tool call. Try asking for smaller steps.' });
              return;
            }
            break;
          default:
            break;
        }

        chat.messages.push({ role: 'assistant', content: message.content });
        this.save(chat);
        emit('assistant-message', { message: { role: 'assistant', content: message.content }, model: message.model });

        // A long server-side tool loop (web search or fetch) paused; sending the
        // conversation again, ending with this assistant message, resumes it.
        if (message.stop_reason === 'pause_turn') continue;
        if (toolUses.length === 0) return;

        const results = await this.executor.executeAll(chat, toolUses, {
          signal,
          onProgress: (block, status, content) => emit('tool-progress', { toolUseId: block.id, status, content, toolsetName: block.toolset_name }),
        });
        chat.messages.push({ role: 'user', content: results });
        this.save(chat);
        emit('tool-results', { message: { role: 'user', content: results } });
        if (signal?.aborted) {
          emit('stopped');
          return;
        }
        // Between tool rounds is the one safe place to summarize mid-turn: no tool call is waiting on a result.
        await this.compactMidTurn?.(chat, { signal, client });
      }
      emit('error', { message: `Stopped after ${MAX_STEPS} steps.` });
    } finally {
      emit('turn-end');
    }
  }

  /**
   * With eager input streaming, a tool input the SDK can't parse rejects the
   * stream before the tool_use block completes, so there is no tool_use id to
   * answer. Re-issue the same request instead, a couple of times at most.
   */
  async #streamWithRetry(client, chat, signal, emit) {
    for (let attempt = 0; ; attempt++) {
      const outcome = await this.#streamOnce(client, chat, signal, emit, { canRetry: attempt < 2 });
      if (outcome !== RETRY) return outcome;
      emit('stream-retry');
    }
  }

  async #streamOnce(client, chat, signal, emit, { canRetry = false } = {}) {
    const settings = this.getSettings(chat);
    const stream = client.beta.messages.stream(requestParams(chat, settings), { signal });
    try {
      for await (const event of stream) {
        if (event.type === 'content_block_start') {
          const block = event.content_block;
          emit('block-start', { index: event.index, block: { type: block.type, id: block.id, name: block.name, toolset_name: block.toolset_name } });
        } else if (event.type === 'content_block_delta') {
          if (event.delta.type === 'text_delta') emit('text-delta', { index: event.index, text: event.delta.text });
          else if (event.delta.type === 'thinking_delta') emit('thinking-delta', { index: event.index, text: event.delta.thinking });
        }
      }
      return await stream.finalMessage();
    } catch (error) {
      if (error instanceof Anthropic.APIUserAbortError || signal?.aborted) {
        emit('stopped');
      } else if (canRetry && !(error instanceof Anthropic.APIError)) {
        return RETRY;
      } else {
        emit('error', { message: describeApiError(error) });
      }
      return null;
    }
  }
}
