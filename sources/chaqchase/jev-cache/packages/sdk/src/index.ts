import { SSEParser, type ChatRequest, type ChatResponse } from '@chaqchase/jev-cache-core';

export interface CacheMetadata {
  status: string | null;
  decisionId: string | null;
  score: number | null;
}

export interface ChatChunk {
  id: string;
  object: 'chat.completion.chunk';
  created: number;
  model: string;
  choices: {
    index: number;
    delta: { role?: string; content?: string; [key: string]: unknown };
    finish_reason: string | null;
  }[];
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number } | null;
}

export class JevCacheClient {
  constructor(
    private options: {
      baseURL: string;
      apiKey: string;
      userScope?: string;
      dataVersion?: string;
      fetch?: typeof fetch;
    },
  ) {}

  private async request(body: ChatRequest, signal?: AbortSignal) {
    const response = await (this.options.fetch ?? fetch)(
      this.options.baseURL.replace(/\/$/, '') + '/chat/completions',
      {
        method: 'POST',
        signal,
        headers: {
          'content-type': 'application/json',
          authorization: `Bearer ${this.options.apiKey}`,
          ...(this.options.userScope ? { 'x-jev-cache-user': this.options.userScope } : {}),
          ...(this.options.dataVersion
            ? { 'x-jev-cache-data-version': this.options.dataVersion }
            : {}),
        },
        body: JSON.stringify(body),
      },
    );
    if (!response.ok)
      throw new Error(`JevCache HTTP ${response.status}: ${(await response.text()).slice(0, 500)}`);

    return response;
  }

  private metadata(response: Response): CacheMetadata {
    return {
      status: response.headers.get('x-jev-cache'),
      decisionId: response.headers.get('x-jev-cache-decision-id'),
      score: response.headers.has('x-jev-cache-score')
        ? Number(response.headers.get('x-jev-cache-score'))
        : null,
    };
  }

  async complete(
    request: ChatRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<{ response: ChatResponse; cache: CacheMetadata }> {
    const response = await this.request(
      {
        ...request,
        stream: false,
        stream_options: undefined,
      },
      options.signal,
    );

    return { response: (await response.json()) as ChatResponse, cache: this.metadata(response) };
  }

  async stream(
    request: ChatRequest,
    options: { signal?: AbortSignal } = {},
  ): Promise<{ chunks: AsyncIterable<ChatChunk>; cache: CacheMetadata }> {
    const response = await this.request({ ...request, stream: true }, options.signal);
    if (!response.body) throw new Error('Missing response stream');
    const reader = response.body.getReader();
    async function* chunks() {
      const queue: ChatChunk[] = [];
      let done = false;
      const parser = new SSEParser((data) => {
        if (data === '[DONE]') {
          done = true;

          return;
        }
        if (done) throw new Error('Unexpected event after DONE');
        queue.push(JSON.parse(data));
      });
      try {
        while (true) {
          const next = await reader.read();
          if (next.done) {
            parser.finish();
            if (!done) throw new Error('Incomplete response stream');
            break;
          }
          parser.push(next.value);
          while (queue.length) yield queue.shift()!;
        }
      } finally {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
      }
    }

    return { chunks: chunks(), cache: this.metadata(response) };
  }
}

export { JevCache } from '@chaqchase/jev-cache-core';

export type {
  ChatRequest,
  ChatResponse,
  Scope,
  Policy,
  CacheStore,
  DecisionProvider,
  EmbeddingProvider,
} from '@chaqchase/jev-cache-core';
