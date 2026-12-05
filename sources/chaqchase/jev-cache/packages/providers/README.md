# @chaqchase/jev-cache-providers

Provider adapters that connect JevCache to TypeSafe Jev and OpenAI-compatible embeddings.

## Install

```sh
pnpm add @chaqchase/jev-cache-providers
```

## Exports

- `JevDecisionProvider` — batches response-applicability questions for cached candidates
- `OpenAIEmbeddingProvider` — requests one float embedding with validated dimensions
- `compactJevState` — factors identical conversation prefixes without dropping text
- `shareAnswerText` — replaces repeated long answer text with exact references

```ts
import { JevDecisionProvider, OpenAIEmbeddingProvider } from '@chaqchase/jev-cache-providers';

const embedding = new OpenAIEmbeddingProvider({
  apiKey: process.env.OPENAI_API_KEY!,
  model: 'text-embedding-3-small',
  dimensions: 1536,
});

const verifier = new JevDecisionProvider({
  apiKey: process.env.TYPESAFE_API_KEY!,
  model: 'jev-1.13.0',
  shareAnswerText: true,
});
```

Credentials are read by the host application and are never returned by these adapters. Requests accept an `AbortSignal`; non-success responses, malformed payloads, model mismatches, and invalid vectors fail closed so the cache can fall through to upstream generation.

Apache-2.0.
