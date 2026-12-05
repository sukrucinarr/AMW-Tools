# Lineardr

A native [Herdr app](https://herdr.dev/mods/) panel for managing [Linear](https://linear.app/) issues, built with **gpui-kit**, **Effect TS**, and Linear's GraphQL API. Work with your issues without leaving Herdr.

![Herdr](https://img.shields.io/badge/Herdr-app-blue) ![Effect](https://img.shields.io/badge/Effect-TS-purple)

![Lineardr panel showing fictional sample issues](preview.png)

*Native panel capture with fictional issue content substituted for privacy. For a from-scratch agent brief, see [RECIPE.md](RECIPE.md).*

## What it does

- Browse assigned issues; search by title or ID and filter by workflow state. The panel refreshes every minute while open.
- Read an issue's Markdown description, status, priority, assignee, labels and comments.
- Create issues, edit titles/descriptions/status/assignees/priorities, and post comments.
- Click **Agent** beside an issue to open Herdr's existing `linear-agent` dialog. Choose a repository, branch, instructions, skill, agent and model; the agent/worktree starts **only when you click Start agent**. Requires the separate `linear-agent` mod (see below).

**Limitations:** The list contains issues *assigned to your account*, not every issue in the workspace. This is not yet a full Linear client: project/cycle views, label editing, attachments, relations, inbox, OAuth and offline access are not implemented. The mod uses personal API keys; **there is currently no in-app credential form**.

## Technology and architecture

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Source | **TypeScript** (strict type checking) | UI, GraphQL integration, repository selection, panel tabs, shim, tests and build tooling. |
| Effects and parsing | **Effect TS 3**, Effect Schema, Redacted | Typed integration failures, network effects, parsed API responses and redacted credentials. |
| Native UI | **Herdr app**, `gpui-kit` / `gpui-base` | GPU-rendered issue list, detail/edit forms, inputs and right-side panel. No DOM or webview. |
| Data | **Linear GraphQL API** | Assigned issues, teams, comments and mutations over HTTPS; personal API key authentication. |
| Build and verification | **esbuild**, `tsx`, TypeScript, Node's test runner, `herdr-app check` | Bundle TS into Herdr-compatible JS, typecheck, test and verify rendering. |

```mermaid
flowchart LR
  subgraph "TypeScript source"
    UI["src/main.ts<br/>Herdr views & actions"]
    API["src/linear.ts<br/>Effect + Schema GraphQL adapter"]
    TARGET["src/agent-target.ts<br/>Repository choices"]
    TABS["src/tabs.ts<br/>Optional right-panel tabs"]
    SHIM["src/utf8-shim.ts<br/>Herdr runtime compatibility"]
  end
  UI --> API --> LINEAR["Linear GraphQL API"]
  UI --> TARGET
  UI --> AGENT["Existing linear-agent mod<br/>optional"]
  BUILD["scripts/build.ts + esbuild"] -->|bundles| MOD["mods/lineardr/main.js<br/>generated"]
  BUILD -->|bundles| TABMOD["examples/lineardr-tabs/main.js<br/>generated"]
  SHIM --> BUILD
  UI --> BUILD
  API --> BUILD
  TARGET --> BUILD
  TABS --> BUILD
  MOD --> HERDR["Herdr app"]
  TABMOD --> HERDR
```

**Why are there `.js` files?** Herdr requires `mods/<name>/main.js` to run a mod. The mod artifact and the optional example's `main.js` are **generated output**, not the code to edit. All maintained source, tests and build scripts are TypeScript; edit `src/*.ts` and run `npm run build`. `.gitattributes` marks both generated files for GitHub Linguist so they do not inflate the repository's JavaScript language percentage. This does not change the fact that Herdr executes JavaScript at runtime. Generated artifacts stay in Git so installing the mod does not require Node.

## Quick start (prebuilt mod; no Node.js needed)

You need the Herdr **desktop app**, `herdr-app` on your PATH, Git, and a personal Linear API key. The mod runs in Herdr's native JavaScript runtime; npm is only needed if you want to rebuild from TypeScript.

```sh
git clone https://github.com/benbugraer/lineardr.git
cd lineardr
mkdir -p ~/.config/herdr-app/mods/lineardr
cp mods/lineardr/main.js mods/lineardr/mod.json ~/.config/herdr-app/mods/lineardr/
herdr-app check ~/.config/herdr-app/mods/lineardr
herdr-app do mod.open --name lineardr
```

The last command toggles the standalone overlay; repeat it to close it. **Do not overwrite a mod folder of the same name that belongs to somebody else.** The bundled `main.js` is the built artifact. Herdr may generate its own `.d.ts` and `jsconfig.json` files in the installed folder.

### Configure your own Linear key

1. Sign in to Linear and visit [Settings → Security & access](https://linear.app/settings/account/security). Create a **personal API key** for the workspace you want to manage.
2. If you already have `~/.config/herdr-app/linear.json` for Herdr's other Linear panel and it contains `apiKey`, Lineardr reads it automatically; no new key file is needed. A dedicated `lineardr.json` takes precedence.
3. Otherwise, create a private config file **outside this Git repo**:

   ```sh
   mkdir -p ~/.config/herdr-app
   install -m 600 /dev/null ~/.config/herdr-app/lineardr.json
   ${EDITOR:-vi} ~/.config/herdr-app/lineardr.json
   ```

   Enter valid JSON in the editor and substitute **your own** key:

   ```json
   { "apiKey": "YOUR_PERSONAL_LINEAR_API_KEY" }
   ```

4. Check permissions with `ls -l ~/.config/herdr-app/lineardr.json` (`-rw-------`), reopen the panel (or press **Refresh**), and try the issue list. **Never put a real key into a shell command, commit, screenshot or issue report.** Revoke/rotate keys from Linear's Security & access page.

Credentials stay in a local Herdr config file; Lineardr does not save them in shared mod state. Herdr mods are trusted code with filesystem/network access—inspect code before installing. Linear permissions and rate limits apply. API keys are sent to `https://api.linear.app/graphql` in the `Authorization` header, per [Linear's API documentation](https://linear.app/developers/graphql). OAuth is not supported yet.

### Optional: integrate with the right-hand panel

The optional `examples/dev-lineardr.json` is a **copy of this project's Herdr `dev` layout**, not a universal layout for every Herdr installation. The Community package is **only** `mods/lineardr/`; optional integration lives in `examples/` so no `layouts/` folder is published. It expects the other panels from that layout (`files`, `changes`, `reviewer`, `issues`, `git-graph`, etc.) and Herdr's `dev-tabs` icons. If you do not have those, use the standalone mod above or adapt a copy of **your own** layout instead. Do not modify shipped layouts or shipped mods: Herdr replaces them on update.

To install this optional layout without changing your existing `dev` layout:

```sh
mkdir -p ~/.config/herdr-app/mods/lineardr-tabs
cp examples/lineardr-tabs/main.js examples/lineardr-tabs/mod.json ~/.config/herdr-app/mods/lineardr-tabs/
cp examples/dev-lineardr.json ~/.config/herdr-app/layouts/dev-lineardr.json
herdr-app check ~/.config/herdr-app/mods/lineardr-tabs
herdr-app do layout.switch --name dev-lineardr
```

Click **Lineardr** in the top bar. If the panel is hidden, show it with:

```sh
herdr-app do layout.select --stack panel-body --child linear
herdr-app do layout.show --id panel
```

For `Ctrl+Shift+Y` and other panel shortcuts, **merge** the `layout:dev-lineardr` section in [`examples/keys.dev-lineardr.json`](examples/keys.dev-lineardr.json) into your own `~/.config/herdr-app/keys.json`; do not replace the file. Switch back with `herdr-app do layout.switch --name dev`. The `lineardr-tabs` mod is a copy of the tab UI for this optional layout; the original `dev-tabs` mod is untouched. A panel width of at least 600 px is recommended.

### Agent button: repository safety

The **Agent** button uses Herdr's **separate** `linear-agent` mod. It must already be installed to use that action; issue browsing/edits work without it. This repository does **not** ship or install `linear-agent`. The dialog creates/reuses a Git worktree and starts a coding agent after your confirmation; the agent may change files, push commits and open a PR. **Verify its repository and branch before clicking Start agent.** Clicking Agent alone does not launch anything.

The default repository is the current Herdr space/focused pane. Other open Herdr spaces are offered as choices. To make a team always start in a specific *local* Git checkout, add a team-key mapping to your private `lineardr.json` (or existing `linear.json`):

```json
{
  "apiKey": "YOUR_PERSONAL_LINEAR_API_KEY",
  "repos": { "ENG": "~/dev/my-repo" },
  "repoChoices": ["~/dev/other-repo"]
}
```

If using an existing `linear.json` for the key, do not create a second file just for the mapping unless you also put your key in it: `lineardr.json` takes precedence for credentials. A mapped path points to the **local** machine; without a mapping, a remote Herdr space retains its machine. There is no automatic relationship between a Linear team and your source repository.

## Development

Requires Node.js 22+, npm, the Herdr app, and its current type declarations at `~/.config/herdr-app/`:

```sh
npm ci
npm run typecheck   # Copy current Herdr declarations to ignored .types/ and check TS
npm test            # Run TypeScript adapter/config/layout tests with tsx
npm run check       # Build and check both Herdr mods
```

`npm run check` builds and checks **both** mods. `npm run build` bundles Effect and the TypeScript source into the tracked `mods/lineardr/main.js` and compiles `src/tabs.ts` into `examples/lineardr-tabs/main.js`. Native Herdr modules remain external. The build banner from `src/utf8-shim.ts` provides Web Encoding primitives absent from Herdr's embedded JS runtime. Commit both rebuilt `main.js` files with source changes so users can install without npm. Tests use a fake fetch transport; they do not create issues or start agents. Herdr's installed `herdr.d.ts`/`gpui-kit.d.ts` are the API authority, so rebuild/check against your version after upgrades.

## Troubleshooting

- **No key:** Check the file name, JSON syntax and `apiKey` property. Reopen Lineardr after editing the file.
- **401 / invalid key:** Revoke or replace your personal API key in Linear; don't paste it into an issue.
- **No assigned issues:** Only issues assigned to the authenticated account appear; confirm which Linear user owns the key.
- **Wrong repository in Agent dialog:** Do **not** start the agent. Pick another open space or set a `repos` mapping as above.
- **Mod error:** Run `herdr-app check ~/.config/herdr-app/mods/lineardr` and `herdr-app status`. Report the error without tokens or private issue descriptions.

## References

- [Herdr mod guide](https://herdr.dev/mods/) and your installed `~/.config/herdr-app/AGENTS.md`
- [Linear GraphQL API](https://linear.app/developers/graphql)
- [Effect documentation](https://effect.website/docs/)
