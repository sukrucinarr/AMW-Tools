# Contributing

Use Node 22 and the pinned pnpm version. Install dependencies, then run `pnpm lint`, `pnpm build`, and `pnpm test`. Run Redis and browser checks before changing storage, streaming, or dashboard behavior. CI never receives live provider credentials.

Run `pnpm format` to apply spacing and formatting rules. `pnpm format:check` verifies blank lines between declarations, class-member spacing, expanded objects, and Prettier formatting; CI runs this check.

Use conventional commits: `feat:`, `fix:`, `docs:`, `test:`, and `chore:`. Keep behavior changes and their validation together.

The cache engine depends on interfaces exported by `@chaqchase/jev-cache-core`; provider and storage adapters must not be required by the engine itself. Provider failures must decline semantic reuse. Test meaningful changes to identity, lifecycle, and streaming against the real proxy and Redis adapter.

Hard reuse examples are especially useful. Add cached request + answer, incoming request, an explicit reuse label, and the reason. Use fabricated or consented data, and keep tuning examples separate from held-out examples. Never paste credentials or private traffic into issues or fixtures.

The project's code is Apache-2.0. Do not commit `.env`, real configuration credentials, local evaluation traffic, or private payload captures.
