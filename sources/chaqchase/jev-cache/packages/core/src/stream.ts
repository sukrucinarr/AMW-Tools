import type { ChatResponse } from './types.js';
import { admissible, validUsage } from './canonical.js';

/** Incremental SSE parser; accepts arbitrarily split UTF-8 and CRLF frames. */
export class SSEParser {
  private decoder = new TextDecoder('utf-8', { fatal: true });
  private buffer = '';
  private data: string[] = [];
  private frameBytes = 0;
  constructor(
    private onData: (data: string) => void,
    private maxFrameBytes = 1_048_576,
  ) {}

  push(bytes: Uint8Array) {
    this.consume(this.decoder.decode(bytes, { stream: true }));
  }

  finish() {
    this.consume(this.decoder.decode());
    if (this.buffer || this.data.length) throw new Error('incomplete-sse-frame');
  }

  private consume(text: string) {
    this.buffer += text;
    let match: RegExpExecArray | null;
    while ((match = /\r\n|\r(?=.)|\n/.exec(this.buffer))) {
      const line = this.buffer.slice(0, match.index);
      this.buffer = this.buffer.slice(match.index + match[0].length);
      this.frameBytes += line.length;
      if (this.frameBytes > this.maxFrameBytes) throw new Error('sse-frame-too-large');
      if (!line) {
        if (this.data.length) this.onData(this.data.join('\n'));
        this.data = [];
        this.frameBytes = 0;
      } else if (line.startsWith('data:')) this.data.push(line.slice(5).replace(/^ /, ''));
    }
    if (this.buffer.length + this.frameBytes > this.maxFrameBytes)
      throw new Error('sse-frame-too-large');
  }
}

export class StreamCollector {
  private parser: SSEParser;
  private invalid = false;
  private done = false;
  private terminal = false;
  private size = 0;
  private response?: ChatResponse;
  constructor(private limit: number) {
    this.parser = new SSEParser((data) => this.event(data), limit);
  }

  push(bytes: Uint8Array) {
    this.size += bytes.byteLength;
    if (this.size > this.limit) this.invalid = true;
    if (!this.invalid)
      try {
        this.parser.push(bytes);
      } catch {
        this.invalid = true;
      }
  }

  finish(): ChatResponse | undefined {
    try {
      this.parser.finish();
    } catch {
      this.invalid = true;
    }

    return !this.invalid && this.done && this.terminal && admissible(this.response, this.limit)
      ? this.response
      : undefined;
  }

  private event(data: string) {
    if (this.done) {
      this.invalid = true;

      return;
    }
    if (data === '[DONE]') {
      this.done = true;

      return;
    }
    const chunk = JSON.parse(data);
    if (
      chunk.error ||
      chunk.object !== 'chat.completion.chunk' ||
      typeof chunk.id !== 'string' ||
      typeof chunk.model !== 'string' ||
      typeof chunk.created !== 'number' ||
      !Array.isArray(chunk.choices)
    ) {
      this.invalid = true;

      return;
    }
    if (!this.response)
      this.response = {
        id: chunk.id,
        model: chunk.model,
        created: chunk.created,
        object: 'chat.completion',
        choices: [
          {
            index: 0,
            message: { role: 'assistant', content: '' },
            finish_reason: null,
          },
        ],
      };
    if (this.response.id !== chunk.id || this.response.model !== chunk.model) {
      this.invalid = true;

      return;
    }
    if (chunk.usage) this.response.usage = validUsage(chunk.usage);
    if (chunk.choices.length === 0) {
      if (!chunk.usage || !this.terminal) this.invalid = true;

      return;
    }
    if (chunk.choices.length !== 1 || this.terminal) {
      this.invalid = true;

      return;
    }
    const c = chunk.choices[0],
      delta = c.delta;
    if (
      c.index !== 0 ||
      !delta ||
      Object.keys(delta).some((k) => !['role', 'content', 'refusal'].includes(k)) ||
      delta.refusal ||
      c.logprobs ||
      (delta.role && delta.role !== 'assistant') ||
      (delta.content != null && typeof delta.content !== 'string')
    ) {
      this.invalid = true;

      return;
    }
    this.response.choices[0].message.content += delta.content ?? '';
    if (c.finish_reason != null) {
      this.terminal = true;
      this.response.choices[0].finish_reason = c.finish_reason;
    }
  }
}

export function* replayStream(response: ChatResponse, includeUsage = false): Generator<string> {
  const base = {
    id: response.id,
    object: 'chat.completion.chunk',
    created: response.created,
    model: response.model,
  };
  const event = (delta: object, finish_reason: string | null = null) =>
    'data: ' +
    JSON.stringify({
      ...base,
      choices: [
        {
          index: 0,
          delta,
          finish_reason,
        },
      ],
      ...(includeUsage ? { usage: null } : {}),
    }) +
    '\n\n';
  yield event({ role: 'assistant', content: '' });
  const chars = Array.from(response.choices[0].message.content ?? '');
  for (let i = 0; i < chars.length; i += 96)
    yield event({ content: chars.slice(i, i + 96).join('') });
  yield event({}, response.choices[0].finish_reason);
  if (includeUsage)
    yield 'data: ' +
      JSON.stringify({
        ...base,
        choices: [],
        usage: response.usage ?? {
          prompt_tokens: 0,
          completion_tokens: 0,
          total_tokens: 0,
        },
      }) +
      '\n\n';
  yield 'data: [DONE]\n\n';
}
