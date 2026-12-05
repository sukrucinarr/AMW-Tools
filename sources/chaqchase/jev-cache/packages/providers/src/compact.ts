import type { CacheEntry, ChatRequest } from '@chaqchase/jev-cache-core';

export function compactJevState(input: { request: ChatRequest; candidates: CacheEntry[] }) {
  const requests = [input.request, ...input.candidates.map((c) => c.request)];
  let length = 0;
  while (
    length < input.request.messages.length &&
    requests.every(
      (r) => JSON.stringify(r.messages[length]) === JSON.stringify(input.request.messages[length]),
    )
  )
    length++;
  const suffix = (request: ChatRequest) => ({
    ...request,
    messages: request.messages.slice(length),
  });

  return {
    shared_prefix: input.request.messages.slice(0, length),
    incoming_request: suffix(input.request),
    candidates: input.candidates.map((c) => ({
      request: suffix(c.request),
      response: c.response.choices[0].message,
    })),
  };
}
