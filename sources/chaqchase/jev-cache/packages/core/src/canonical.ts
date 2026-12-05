import { createHash, randomUUID } from 'node:crypto';
import type { ChatRequest, ChatResponse, Scope, Usage } from './types.js';

export function canonical(value: unknown): string {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value !== null && typeof value === 'object')
    return (
      '{' +
      Object.entries(value)
        .filter(([, v]) => v !== undefined)
        .sort(([a], [b]) => a.localeCompare(b, 'en'))
        .map(([k, v]) => JSON.stringify(k) + ':' + canonical(v))
        .join(',') +
      '}'
    );

  return JSON.stringify(value);
}

export const hash = (value: unknown): string =>
  createHash('sha256').update(canonical(value)).digest('hex');

export const namespaceFor = (scope: Scope): string =>
  hash({ application: scope.application, user: scope.shared ? '__shared__' : scope.user });

export function normalized(request: ChatRequest): ChatRequest {
  const { stream: _s, stream_options: _o, ...rest } = request;

  return rest as ChatRequest;
}

export function partitionFor(
  request: ChatRequest,
  scope: Scope,
  policyVersion: string,
  generation: number,
  embeddingModel: string,
): string {
  const { messages, ...parameters } = normalized(request);

  return hash({
    scope: { ...scope, user: scope.shared ? '__shared__' : scope.user },
    parameters,
    instructions: messages.filter((m) => m.role === 'system' || m.role === 'developer'),
    policyVersion,
    generation,
    embeddingModel,
  });
}

const supported = new Set([
  'model',
  'messages',
  'stream',
  'stream_options',
  'temperature',
  'top_p',
  'max_tokens',
  'max_completion_tokens',
  'frequency_penalty',
  'presence_penalty',
  'stop',
  'seed',
  'n',
  'response_format',
  'reasoning_effort',
]);

export function eligibility(request: ChatRequest): {
  cacheable: boolean;
  semantic: boolean;
  reason?: string;
} {
  const bypass = (reason: string) => ({
    cacheable: false,
    semantic: false,
    reason,
  });
  if (Object.keys(request).some((k) => !supported.has(k))) return bypass('unsupported-parameter');
  if (request.n !== undefined && request.n !== 1) return bypass('multiple-choices');
  if (
    !request.messages.length ||
    request.messages.some(
      (m) =>
        !['system', 'developer', 'user', 'assistant'].includes(m.role) ||
        typeof m.content !== 'string' ||
        Object.keys(m).some((k) => !['role', 'content', 'name'].includes(k)),
    )
  )
    return bypass('unsupported-message');
  if (
    request.stream_options &&
    Object.keys(request.stream_options).some((k) => k !== 'include_usage')
  )
    return bypass('unsupported-stream-option');
  const format = request.response_format as { type?: string } | undefined;

  return { cacheable: true, semantic: !format || format.type === 'text' };
}

export function validUsage(usage: unknown): Usage | undefined {
  const u = usage as Usage | undefined;

  return u &&
    ['prompt_tokens', 'completion_tokens', 'total_tokens'].every(
      (k) =>
        Number.isSafeInteger((u as unknown as Record<string, number>)[k]) &&
        (u as unknown as Record<string, number>)[k] >= 0,
    )
    ? {
        prompt_tokens: u.prompt_tokens,
        completion_tokens: u.completion_tokens,
        total_tokens: u.total_tokens,
      }
    : undefined;
}

export function admissible(response: unknown, limit: number): response is ChatResponse {
  if (
    !response ||
    typeof response !== 'object' ||
    Buffer.byteLength(JSON.stringify(response)) > limit
  )
    return false;
  const r = response as ChatResponse;
  const c = r.choices?.[0];

  return (
    typeof r.id === 'string' &&
    typeof r.model === 'string' &&
    r.object === 'chat.completion' &&
    typeof r.created === 'number' &&
    r.choices?.length === 1 &&
    c.index === 0 &&
    c.finish_reason === 'stop' &&
    c.message?.role === 'assistant' &&
    typeof c.message.content === 'string' &&
    !c.message.refusal &&
    Object.keys(c.message).every((k) => ['role', 'content', 'refusal'].includes(k)) &&
    !c.logprobs
  );
}

export function replayResponse(response: ChatResponse): ChatResponse {
  return {
    ...structuredClone(response),
    id: 'chatcmpl-jev-' + randomUUID(),
    created: Math.floor(Date.now() / 1000),
    usage: {
      prompt_tokens: 0,
      completion_tokens: 0,
      total_tokens: 0,
    },
  };
}

export function cosine(a: number[], b: number[]): number {
  if (a.length !== b.length || !a.length) return -1;
  let dot = 0,
    aa = 0,
    bb = 0;
  for (let i = 0; i < a.length; i++) {
    dot += a[i] * b[i];
    aa += a[i] * a[i];
    bb += b[i] * b[i];
  }

  return aa && bb ? dot / Math.sqrt(aa * bb) : -1;
}

/** Conservative reject-only guard: differing numeric literals may affect the answer. */
export function numericSignature(request: ChatRequest): string {
  return JSON.stringify(
    request.messages.flatMap((message) =>
      typeof message.content === 'string'
        ? [
            ...message.content.matchAll(/[+−-]?\p{N}+(?:[.,:/-]\p{N}+)*(?:%|[eE][+−-]?\p{N}+)?/gu),
          ].map((match) => match[0])
        : [],
    ),
  );
}
