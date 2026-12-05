# JevCache

Reuse LLM answers with exact matching and response-aware semantic verification. Self-hosted, TypeScript, Apache-2.0.

- **Spend fewer tokens:** exact hits make no provider calls; optional cost controls reduce semantic lookup overhead.
- **Verify answer applicability:** Jev evaluates the stored answer against both complete conversations.
- **Keep application boundaries:** user scopes, data versions, expiry, and invalidation control where reuse is allowed.
- **Adopt incrementally:** an OpenAI-compatible streaming proxy, TypeScript SDK, Redis storage, and operator dashboard. Shadow mode records proposed hits while returning fresh answers.

Exact lookup runs first. On a miss, semantic candidates pass through Jev verification; if none qualifies, the request goes upstream. Provider or cache failures fall back to upstream generation.

## Quickstart

Requires Node.js 22 and pnpm 10.20.0.

```sh
nvm install && nvm use
corepack enable && corepack prepare pnpm@10.20.0 --activate
pnpm install
pnpm build
pnpm demo --serve
```

Open [localhost:8787](http://localhost:8787) with operator key `demo-operator-local-only`. The local demo uses simulated providers and recorded answers; it makes no paid calls.

For real providers:

```sh
cp config.example.json jev-cache.config.json
cp .env.example .env
```

Add OpenAI and TypeSafe credentials, generate separate `JEV_APP_KEY` and `JEV_OPERATOR_KEY` values with `openssl rand -hex 32`, and set a URL-safe Redis password. Configure your upstream model and embedding dimensions, then run:

```sh
docker compose up --build -d
```

Compose serves the dashboard at the proxy root and persists Redis with AOF. For local development, use `store.type: memory` and `pnpm dev`. See [configuration and API](docs/configuration.md) for deployment and policy settings.

Published releases are available as `ghcr.io/chaqchase/jev-cache`. The four Node.js packages use the `@chaqchase/jev-cache-*` names in GitHub Packages.

## Client usage

```ts
import OpenAI from 'openai';

const client = new OpenAI({
  baseURL: 'http://localhost:8787/v1',
  apiKey: process.env.JEV_APP_KEY,
  defaultHeaders: {
    'x-jev-cache-user': authenticatedUser.id,
    'x-jev-cache-data-version': 'knowledge-base-v3',
  },
});

const response = await client.chat.completions.create({
  model: 'YOUR_CONFIGURED_MODEL',
  messages: [{ role: 'user', content: 'How can I reset my password?' }],
});
```

Set user scope in your trusted backend from the authenticated identity. Missing scope bypasses caching unless application-wide sharing is explicitly enabled. Update data versions when external state changes; Jev does not establish freshness.

Use `stream: true` for SSE. Complete cached text answers can be reused between JSON and streaming requests. Tool calls, multimodal requests, and unsupported extensions pass through without caching; see the [compatibility matrix](docs/compatibility.md).

The [`@chaqchase/jev-cache-sdk`](packages/sdk) exposes typed cache metadata; [embedded usage](examples/embedded.ts) shows the [`@chaqchase/jev-cache-core`](packages/core) API. Responses also include `x-jev-cache-*` decision headers. Hits preserve answer wording and report zero newly generated upstream tokens, with provider overhead tracked separately.

## Benchmarks

**47.9% fewer total tokens, including verification**, across the included synthetic workloads. JevCache served **51 of 120 requests** with **zero observed incorrect hits**; embedding-only reuse returned 18 incorrect answers.

![Total tokens: no cache 61,158; exact-only 32,640; embedding-only 40,578; JevCache 31,836.](docs/benchmarks/total-token-comparison.png)

| Workload                      | Exact only |  JevCache |
| ----------------------------- | ---------: | --------: |
| Exact-heavy                   |      87.5% | **87.5%** |
| Paraphrases                   |      50.0% | **50.0%** |
| Long answers                  |      50.0% | **51.7%** |
| Unique requests               |       0.0% |      0.0% |
| Freshness and isolation       |       0.0% |      0.0% |
| **Total, weighted by tokens** |  **46.6%** | **47.9%** |

On long answers, JevCache needed six upstream responses versus exact-only's 12. Across all workloads it consumed 2.5% fewer tokens than exact-only, after verification overhead.

![Reuse quality: exact-only 45 correct hits; embedding-only 57 correct and 18 incorrect; JevCache 51 correct and zero incorrect.](docs/benchmarks/reuse-quality.png)

**Settings and scope:** 24 requests per workload, 480 replays across four strategies. The evaluated profile uses opt-in cost controls and an experimental threshold of **0.5**. The default remains **0.99**, which produced **26.4%** total savings with the same controls. Upstream tokens are estimates over authored answers; embedding and Jev usage are measured from live providers. These development workloads do not establish production accuracy or savings, and token reductions are not dollar estimates.

[Full results](bench/results/workloads.json.md) · [default-threshold results](bench/results/workloads-default-threshold.json.md) · [per-workload graph](docs/benchmarks/net-token-savings.png) · [token overhead graph](docs/benchmarks/token-budget.png)

Reproduce with a configured provider account and an explicit paid-call budget:

```sh
pnpm jev-cache bench-workload --advanced --threshold .5 --live \
  --max-requests 400 --requests 24 --config jev-cache.config.json \
  --out bench/results/local-workloads.json
```

Omit `--live` for an offline simulation. See [benchmark methodology](docs/workload-benchmarks.md) for cost controls, correctness checks, and plot generation.

## Operations and development

```sh
pnpm jev-cache doctor
pnpm jev-cache stats
pnpm jev-cache purge --namespace NAMESPACE_HASH
pnpm format:check
pnpm build
pnpm test
```

The dashboard provides metrics, decision inspection, candidate labeling, cache invalidation, and read-only configuration. Start in shadow mode and evaluate labeled application traffic before enabling `policy.mode: serve`. The default threshold is uncalibrated; its score is not a correctness guarantee.

[Evaluation](docs/evaluation.md) · [Configuration and API](docs/configuration.md) · [Contributing](CONTRIBUTING.md) · [Apache-2.0](LICENSE)
