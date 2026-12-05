# @chaqchase/jev-cache-sdk

Typed Node.js client for the JevCache OpenAI-compatible Chat Completions proxy. It supports complete JSON responses, streamed chunks, cancellation, and cache-decision metadata.

## Install

```sh
pnpm add @chaqchase/jev-cache-sdk
```

Node.js 22 or newer is required.

## Complete a request

```ts
import { JevCacheClient } from '@chaqchase/jev-cache-sdk';

const client = new JevCacheClient({
  baseURL: 'http://127.0.0.1:8787/v1',
  apiKey: process.env.JEV_APP_KEY!,
  userScope: authenticatedUser.id,
  dataVersion: 'knowledge-base-v3',
});

const { response, cache } = await client.complete({
  model: 'YOUR_CONFIGURED_MODEL',
  messages: [{ role: 'user', content: 'How do I reset my password?' }],
});

console.log(response.choices[0].message.content, cache.status);
```

## Stream a response

```ts
const { chunks, cache } = await client.stream(request, { signal });

for await (const chunk of chunks) {
  process.stdout.write(chunk.choices[0]?.delta.content ?? '');
}
```

`cache` contains the decision status, decision ID, and verifier score when present. HTTP failures reject with a bounded response excerpt. Malformed or incomplete SSE streams also reject.

Use the SDK from a trusted backend. The application key and `userScope` must not be controlled by browser users.

Apache-2.0.
