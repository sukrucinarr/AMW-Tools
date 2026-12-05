# Configuration and API

Deploy behind a TLS reverse proxy. Production Redis must use `noeviction` to protect invalidation metadata; Compose keeps Redis on the internal network with AOF persistence.

Copy `config.example.json` to `jev-cache.config.json`. Unknown configuration keys and invalid values fail validation. Application IDs and credentials must be unique; operator and application credentials must differ. Provider URLs cannot contain embedded credentials, query strings, or fragments.

## Configuration

| Setting                                   | Default                            | Purpose                                                          |
| ----------------------------------------- | ---------------------------------- | ---------------------------------------------------------------- |
| `host`, `port`                            | `127.0.0.1`, `8787`                | Listener; Compose example uses `0.0.0.0` inside the container    |
| `operatorKeyEnv`                          | `JEV_OPERATOR_KEY`                 | Operator bearer credential environment variable                  |
| `store.type`                              | `redis`                            | `redis` or `memory`                                              |
| `store.urlEnv`                            | `REDIS_URL`                        | Redis connection string environment variable                     |
| `store.prefix`                            | `jev`                              | Key/index namespace; change when changing embedding dimensions   |
| `store.maxEntries`                        | `1000`                             | In-memory cache entry bound                                      |
| `store.maxDecisions`                      | `1000`                             | Retained decision window, up to 10,000                           |
| `embedding.model`, `embedding.dimensions` | Required                           | Explicit embedding configuration                                 |
| `embedding.baseURL`                       | `https://api.openai.com/v1`        | OpenAI-compatible embedding endpoint                             |
| `embedding.apiKeyEnv`                     | `OPENAI_API_KEY`                   | Embedding provider credential                                    |
| `embedding.inputPricePerMillion`          | Unset                              | Optional configured USD input price                              |
| `jev.model`                               | `jev-1.13.0`                       | Pinned verifier model; unexpected response versions are rejected |
| `jev.baseURL`, `jev.apiKeyEnv`            | TypeSafe `/v1`, `TYPESAFE_API_KEY` | Verifier endpoint and credential                                 |
| `jev.inputPricePerMillion`                | Unset                              | Optional configured USD input price; output is not priced        |
| `prices`                                  | `{}`                               | Model-name map of `{ "input": USD/MTok, "output": USD/MTok }`    |

Each application specifies `id`, `keyEnv`, `upstream.models`, and optional `upstream.baseURL`, `upstream.apiKeyEnv`, `upstream.timeoutMs` (120 seconds). The model list is an allowlist. `sharedCache` defaults to false; `dataVersion` defaults to `1`.

Each application's `policy` defaults to:

```json
{
  "mode": "shadow",
  "version": "1",
  "ttlMs": 300000,
  "threshold": 0.99,
  "topK": 3,
  "lookupTimeoutMs": 1500,
  "maxSemanticBytes": 24000,
  "maxResponseBytes": 1048576,
  "retainPayloads": false
}
```

The semantic budget bounds the complete verifier data, without dropping message text. Oversized conversations can still exact-match. Oversized candidates are omitted, never truncated. Request bodies are limited to 2 MiB; cache response capture is bounded separately. The proxy forwards responses beyond the capture limit without caching them.

Changing generation parameters, model, system/developer instructions, policy version, endpoint, application, user, or data version creates incompatible partitions. Array order and text are preserved. `stream` and `stream_options` are transport settings; they do not split otherwise equivalent cached requests.

Change both the embedding model and `store.prefix` when changing the vector space/dimensions. Changing a provider behind a moving model alias also requires a policy-version bump or invalidation; JevCache cannot detect an upstream vendor silently changing model weights.

## Request headers

| Header                                  | Meaning                                                    |
| --------------------------------------- | ---------------------------------------------------------- |
| `Authorization: Bearer …`               | Application key, mapped to a configured application        |
| `x-jev-cache-user`                      | Trusted backend-provided user identity; max 256 characters |
| `x-jev-cache-data-version`              | Override application data version; max 256 characters      |
| `x-jev-cache-bypass: true`              | Skip all cache reads/writes                                |
| `Cache-Control: no-store` or `no-cache` | Skip all cache reads/writes                                |

The caller must update data versions or bypass the cache for changing facts, permissions, real-time information, and side effects. Do not assume Jev can infer freshness from a timestamp. A five-minute TTL is a ceiling, not an application-specific correctness guarantee.

## Management API

All `/admin/api/*` endpoints require the separate operator bearer key and return `Cache-Control: no-store`.

| Method | Path                                          | Purpose                                                                                   |
| ------ | --------------------------------------------- | ----------------------------------------------------------------------------------------- |
| GET    | `/admin/api/metrics`                          | Aggregate retained-window usage, costs, outcomes, and timing                              |
| GET    | `/admin/api/decisions?status=…&application=…` | Filter retained decision records                                                          |
| GET    | `/admin/api/config`                           | Effective configuration; environment references only                                      |
| GET    | `/admin/api/entries`                          | Up to 100 live entry summaries                                                            |
| GET    | `/admin/api/entries/:id`                      | Inspect stored request/answer; excludes vectors                                           |
| DELETE | `/admin/api/entries/:id`                      | Delete entry and advance its write revision                                               |
| POST   | `/admin/api/invalidate`                       | `{ "namespace": "HASH" }`: advance namespace generation                                   |
| GET    | `/admin/api/labels`                           | Export saved labels                                                                       |
| POST   | `/admin/api/labels`                           | `{ "decisionId": "…", "candidateId": "…", "label": "reusable\|not-reusable\|uncertain" }` |

Namespace invalidation logically expires existing entries immediately. Old Redis keys expire physically with their TTL. Generation/revision checks and atomic writes stop pre-invalidation responses from repopulating a cache. Entry deletions only affect that exact-key lineage. Preserve generation/revision keys; use the management API instead of deleting individual Redis metadata keys.

`/health/live` reports process liveness. `/health/ready` checks storage; verifier availability is not required. Provider failures degrade to upstream generation. Redis Search support is checked at startup; this is a single Redis instance deployment, not a Redis Cluster adapter.

## Data and accounting

Cache storage necessarily contains request/answer text until expiry. The operator can inspect that data. Audit records omit it unless `retainPayloads` is true; enabling retention stores complete compared conversations and answers within the bounded decision window. Do not enable it for sensitive traffic without choosing an appropriate retention policy.

Labels persist independently of the decision window, so export labeled payloads before the underlying decision is trimmed. AOF uses `appendfsync everysec`; a host failure can lose the most recent second of writes. Protect volumes and Redis access according to your deployment requirements.

Metrics cover the currently retained decision window, not lifetime totals. Avoided/hypothetical token counts use the original cached answer's usage, an estimate for a new semantically matching request. Jev and embedding costs use reported usage and configured prices. Unknown usage stays unavailable; failed network calls may have incurred unreported charges. Prices do not model batch discounts, provider-side prompt-cache discounts, or infrastructure costs.

### Optional semantic cost controls

Applications can set `policy.directCandidateLimit` (0–5), `policy.decisionCacheSize` (0–10,000), and `policy.minSemanticCompletionTokens` (0–1,000,000). All default to zero (disabled). The candidate limit is capped by `topK`. A nonzero minimum output length excludes answers with missing usage from semantic verification; exact caching is retained. The decision cache holds at most twice the configured number of records across its positive-proof and batch-result tables.

See [the evaluated profile](workload-benchmarks.md#evaluated-profile) for behavior, limitations, and measured results. The evaluated 0.5 threshold is not the default or a production recommendation. Roll out policy changes in shadow mode and evaluate independently labeled application traffic.

### Shared text and numeric rejection

Set `jev.shareAnswerText: true` to factor repeated cached-answer spans of at least 1,024 characters into exact string references in verifier payloads. This is disabled by default. All text is retained; literal text is used when references do not reduce serialized length. This representation requires application-specific applicability evaluation.

Set an application's `policy.rejectNumericChanges: true` to reject semantic candidates with a differing ordered sequence of numeric literals. The guard is disabled by default, never grants a hit, and may reject valid requests using equivalent but differently written numbers. It does not replace expiry, isolation, or Jev verification. Both controls are included in the benchmark's `--advanced` profile; configuration for the actual proxy must be set explicitly.
