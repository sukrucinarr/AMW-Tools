# @chaqchase/jev-cache-core

Cache engine and public types for JevCache. It handles request identity, exact lookup, semantic candidate verification, expiry, invalidation, and Chat Completions stream replay.

Most applications should use the proxy or `@chaqchase/jev-cache-sdk`. Use this package to embed the engine in a Node.js service or implement a custom store or provider.

## Install

```sh
pnpm add @chaqchase/jev-cache-core
```

Node.js 22 or newer is required.

## Engine lifecycle

```ts
import { JevCache } from '@chaqchase/jev-cache-core';

const cache = new JevCache({
  store,
  embedding,
  verifier,
  audit: store,
  policy: { mode: 'shadow' },
});

const { response, cache: decision } = await cache.getOrCompute({
  request,
  scope: {
    application: 'support',
    user: authenticatedUser.id,
    dataVersion: 'knowledge-base-v3',
    upstream: 'https://api.openai.com/v1',
  },
  compute: (signal) => callUpstream(request, signal),
});
```

`getOrCompute` runs lookup, serves a valid hit in `serve` mode, records the result, and admits only complete successful responses. For proxy and streaming integrations, call `lookup`, `cached`, and `complete` separately.

## Public API

- `JevCache` — cache orchestration and response admission
- `CacheStore`, `CandidateRetriever`, `AuditStore` — storage contracts
- `EmbeddingProvider`, `DecisionProvider` — provider contracts
- `ChatRequest`, `ChatResponse`, `Scope`, `Policy` — shared types
- `SSEParser`, `StreamCollector`, `replayStream` — streaming helpers
- canonicalization, partitioning, eligibility, and response-validation helpers

Exact hits do not call embedding or verification providers. Semantic failures fall through to upstream generation. Missing user scope bypasses caching unless `scope.shared` is explicitly enabled.

## Security

Keep application identity and user scope on a trusted server. Update `dataVersion` or bypass caching when permissions or external facts change. Prompt and response text is stored until expiry; audit payloads are retained only when `retainPayloads` is enabled.

Apache-2.0.
