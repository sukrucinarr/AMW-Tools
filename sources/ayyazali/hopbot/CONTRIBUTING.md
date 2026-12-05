# Contributing to HopBot

Thanks for helping. Bug reports, fixes, docs and ideas are all welcome.

## Before you start

- For a bug, open an issue with what you did, what you expected and what
  happened, plus your macOS version and whether the agent ran on This Mac or a
  server.
- For a bigger change, open an issue first so we can agree on the approach.
- For security problems, follow [SECURITY.md](SECURITY.md) instead.

## Setting up

Requirements: macOS 12+, Node.js 22.19+, Xcode Command Line Tools (for `swiftc`).

```bash
npm install
npm start      # builds the native helpers and opens the app
npm test       # unit and integration tests, no API key needed
```

[docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) explains the pieces, and how to check
the UI without an API key (`--smoke`).

## Pull requests

- Keep each pull request to one change, with tests for new behavior.
- Run `npm test` and make sure it passes.
- Match the code around you: plain JavaScript modules, comments that explain why,
  no new dependencies without a good reason.
- Write UI text in plain, short sentences.

## License

HopBot is licensed under the [Apache License 2.0](LICENSE). By contributing, you
agree that your contributions are licensed under it too (section 5 of the
license), and that you have the right to contribute them.
