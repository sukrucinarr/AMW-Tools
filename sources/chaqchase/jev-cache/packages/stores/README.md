# @chaqchase/jev-cache-stores

Storage adapters for JevCache. Both implementations satisfy `CacheStore` and `AuditStore`.

## Install

```sh
pnpm add @chaqchase/jev-cache-stores
```

## MemoryStore

```ts
import { MemoryStore } from '@chaqchase/jev-cache-stores';

const store = new MemoryStore(1_000, 1_000);
```

`MemoryStore` is bounded and process-local. It is intended for development, tests, and single-process demos.

## RedisStore

```ts
import { RedisStore } from '@chaqchase/jev-cache-stores';

const store = new RedisStore(process.env.REDIS_URL!, 1536, 'jev', 1_000);
await store.connect();

// Close during application shutdown.
await store.close();
```

Redis 8 with Search support is required. The dimension must match the embedding provider. Use a new prefix when changing vector dimensions or embedding spaces.

Entries expire at their original TTL. Namespace invalidation and entry deletion advance version metadata so an in-flight response cannot restore invalidated data. Production Redis must use `noeviction`; protect Redis access and persistent volumes because entries contain request and response text.

Apache-2.0.
