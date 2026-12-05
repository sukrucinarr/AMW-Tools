# How HopBot works

The details behind the [README](../README.md): agents, tools, models, servers,
screens, approvals, the code layout and the tests.

## Agents

Create agents from the sidebar's **+** button, or ask: "create a new agent called
Collosom that drafts my social posts". Ask an agent to "message @Collosom …" and
the message goes to Collosom's conversation, Collosom does the work, and the reply
comes back.

| Part | How it works |
|---|---|
| Conversation | One continuous thread per agent. When it gets long (about 150k tokens of context, less on models with smaller windows), older messages are summarized automatically and the thread carries on. Before summarizing, the agent can save what it still needs to its memory. |
| Instructions, skills, docs | Edit them any time in the agent's details. Agents can also save and delete their own skills. Changes reach the agent as a note in its conversation on its next message. |
| Memory | A memory folder per agent in `agents/<id>/memories/`: private to that agent, kept across summaries, viewable and deletable in its details. |
| Workspace | Each agent has its own folder inside the workspace folder (default `~/HopBot`); the main agent works in the folder itself. The file tool can't leave it. |
| Files | Files an agent sends you show in the chat and in its **Library**, with a viewer for PDFs, images and pages, and Save. Attach images and PDFs to your messages. |
| Model and effort | Per agent, or the defaults from Settings (see Models). |
| Computer use | Per agent: your own screen on your Mac, or the agent's own screen on a server. |

## Agent tools

Besides the shell, the file editor, memory and the agent tools (create, update,
list and message agents, save and delete skills), every agent has:

| Tool | What it does |
|---|---|
| `web_search`, `web_fetch` | Anthropic's server-side web tools (Claude models): search and read pages within the same request. Long searches can end with `pause_turn`; the loop sends the turn back to resume. |
| `create_routine`, `update_routine`, `list_routines`, `delete_routine` | Routines: tasks the agent runs by itself every N minutes or hours (at least 5 minutes), daily, on weekdays or weekly at a time, once at a set time, or when a webhook is called. |
| `start_task`, `check_task`, `message_task`, `stop_task` | Background tasks: work handed to another agent or to a fresh copy of the same agent, returning a task id right away. The result comes back to the starter's thread and wakes it. At most 5 running per agent. |
| `send_to_user` | Posts a message (and files) in the agent's conversation, with a desktop notification. |
| `ask_user` | Asks a question with answer buttons and/or a text box, and continues with the answer. |
| `list_connector_tools`, `use_connector` | Uses apps you connected (MCP): 54 in the catalog, from Gmail and Slack to Notion, Linear and Stripe, signed in with OAuth or a key. |
| `search_history`, `read_history` | Looks back through the agent's whole conversation, including parts that were summarized. |

- **Routines** live in `routines.json` (mode 0600) and run from a scheduler inside
  the runtime, so they work the same on a Mac and on a server, in the host's local
  time. A due routine gives the agent a turn with the routine's prompt; if the
  agent is busy, that run is skipped. A run missed while HopBot was off happens
  once when it starts.
- **Webhooks** (servers): `POST /routines/<id>/run` with
  `Authorization: Bearer <routine key>`. The key is made per routine and kept out
  of the agent's view. A body of up to 16 KB reaches the agent as data. Answers
  202, 401, 409 (off or busy) or 413.
- **Background tasks** are kept in `tasks.json`, with each copy's thread in
  `chats/tasks/<task id>.json`. The report is appended to the starter's thread,
  which then gets a turn.
- Nothing is edited in place: everything injected (routine runs, task results,
  agent messages) is appended, with notes as system messages.

## Models

Pick a **Provider** (Anthropic, OpenAI, OpenRouter, or a local or custom server), then a **Model**: in
Settings for the default (with that provider's API key field), or in an agent's
details (Default follows Settings). OpenAI's and OpenRouter's menus list the
models that can use tools (OpenRouter's are grouped by company); "Other model
id…" takes anything else. Ids are stored as `openai:<model>`,
`openrouter:<model>` and `custom:<model>`; Claude's stay plain.

**Local or custom server**: any server that speaks OpenAI's chat API, such as
Ollama (`http://localhost:11434/v1`), LM Studio (`http://localhost:1234/v1`) or
vLLM, set under Settings with its address, an optional key and its context size.
HopBot lists the server's models from `/models`. On a server computer the address
is reached from that server. Conversations are summarized at 70% of the context
size you set, so give agents at least 32k tokens (for Ollama,
`OLLAMA_CONTEXT_LENGTH=32768`) and use a model that supports tool calling. PDFs
aren't sent to these servers; agents find attached files in their workspace.

`src/core/providers/` sends each request to its provider. OpenAI and OpenRouter
speak the chat-completions format, so `openai-compatible.js` translates the
request (system prompt, messages, tool results, images, PDFs) and turns the
streamed reply back into the shape the agent loop expects. The loop, approvals,
memory, tasks, connected apps and summaries work the same for every model.

Claude-only: computer use, the built-in web search and fetch (other models are
told to use curl), context editing and thinking. Threads on models with smaller
context windows are summarized earlier (70% of the window when OpenRouter reports
it, else 90k tokens).

Keys are stored per provider: encrypted with the Keychain on a Mac, in a 0600
file on a server. `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `OPENROUTER_API_KEY`
also work.

## Approvals

| Action | On your computer | On a server |
|---|---|---|
| Shell commands | Asks only for risky ones (installing software, sudo, deleting outside the workspace, pushing code, keys and startup files) | Doesn't ask |
| Creating and editing files | Doesn't ask (confined to the workspace) | Doesn't ask |
| Computer use | Asks only for risky actions (quitting apps, deleting files, force quit, lock, log out, typing a risky command) | Doesn't ask |
| Agents, skills, routines | Doesn't ask | Doesn't ask |
| Connected apps | Asks only before changes; reading doesn't ask | Doesn't ask |

Change any of them under **Settings → Ask before**. The rules for shell commands
are in `src/core/tools/risk.js` (a tokenizer that sees through quotes, nesting and
`cd`), and for computer actions in `src/core/tools/computer-actions.js`. When one
asks, you can allow it once, or allow all actions of that kind for now.

## Computers: agents on a server

Open the computer switcher at the top of the sidebar → **Add a computer…**

- **Install on my server**: enter the address and user, and choose how HopBot
  logs in the first time (a new key it makes, the server's password once, or your
  own SSH key). HopBot shows the server's fingerprint to confirm, installs
  everything and shows each step. It never stores your password, only its own key
  and an access token, and can copy your API keys over.
- **Connect to a running server**: paste the pairing code from a server you
  started with Docker or `install.sh` (see [SELF-HOSTING.md](../SELF-HOSTING.md)).

Each computer has its own agents. Settings → Computers has **Update**, **Logs**
and **Remove**. The server runs `hopbot-server` under `~/.hopbot-server` as a
systemd service, listens on localhost only, and the app reaches it through an SSH
tunnel, so no ports are opened. Linux on x86_64 or ARM64; Node.js is installed
for you.

## Each agent's own screen

Check **Set up a screen for computer use** when you add a server (2 GB of memory
or more, and root or passwordless sudo for the packages). Then every agent with
**Computer use** on gets **its own 1920×1200 desktop**: a window manager, a
taskbar, a file manager, desktop icons and its own Chromium profile. A screen
starts the first time its agent uses the computer (or when you press **Start
screen**) and stops after 15 idle minutes. How many run at once depends on the
server's memory (about 0.8 GB each, up to 8); change it with
`hopbot-server screen max <n>` and `hopbot-server screen idle <minutes>`.

Open an agent's details → **Computer** to watch its screen live:

- **Watching** is the default: scaled to fit and view-only. **Expand** fills the
  window, with a small composer to message the agent.
- When the agent acts, its cursor glides to where it clicked, with its name.
- **Take control** gives you that screen's mouse and keyboard (Mac shortcuts
  become Ctrl shortcuts there, and Cmd+V pastes your Mac's clipboard). Until you
  **Give back**, the agent's clicks and typing are refused with a clear message;
  its screenshots still work.

hopbot-server supervises `Xvfb`, `openbox`, Chromium and `x11vnc` per screen,
listening only on unix sockets in a 0700 folder. The app asks for a single-use
ticket (30 seconds, one mode) over its authenticated connection and opens
`/screen` through the same tunnel. The viewer is noVNC in a sandboxed frame whose
content policy only lets it reach that server; the access token never reaches
it. Agents' screenshots come from ImageMagick and their input from `xdotool`,
always without a shell.

## Code layout

| Piece | Where | Role |
|---|---|---|
| Runtime | `src/core/runtime.js` | Agents, threads, runs, approvals; one method table used locally and over RPC |
| Agent loop | `src/core/agent.js` | Streams the model, runs tools, loops; append-only history in segments, with summaries |
| Providers | `src/core/providers/` | Anthropic, OpenAI and OpenRouter behind one client |
| Prompts | `src/core/system-prompt.js` | A frozen system prompt per segment; profile and date changes as system messages |
| Tools | `src/core/tools/` | Shell, editor, memory, agents, routines, tasks, user, history, connectors, computer |
| Connected apps | `src/core/connectors/` | MCP client, catalog, OAuth with PKCE |
| Storage | `src/core/store.js`, `src/core/agents.js` | JSON files; keys through a host-specific secrets adapter |
| Server | `src/server/` | `hopbot-server` CLI, WebSocket server, per-agent screens |
| Installer | `src/connect/` | SSH (pinned host keys, tunnels), bundle builder, install, update, uninstall |
| Desktop app | `src/main/`, `src/preload/`, `src/renderer/` | Electron windows, tray, computers, sandboxed UI |
| Packaging | `electron-builder.config.cjs`, `build/`, `.github/workflows/` | Mac and Windows installers, signing, updates (see [RELEASING.md](RELEASING.md)) |
| Mac helpers | `native/`, `src/mac/` | Screenshots, mouse and keyboard, dictation |

Renderers run sandboxed with context isolation and a strict content policy;
Markdown from the model is sanitized; every IPC call is sender-checked and every
runtime method is allowlisted.

## Tests

```bash
npm test                      # unit and integration tests, no API key needed
npm run test:remote           # install on a real SSH server (see the script for env vars)
npm run test:e2e              # drive the app's wizard against a real SSH server
npm run test:screen           # install with a screen; check streaming, control and agent input
npm run test:e2e-screen       # drive the app: add a server with a screen, watch it, take control
```

The screen checks need a Linux machine with apt or dnf; `scripts/fake-vps/` is a
Debian container with sshd for that. They swap the model for a fixed script
(`scripts/scripted-agent.mjs`), so an agent really clicks and types without an
API key.

To check the UI without an API key, `--smoke=<file.png>` renders the window,
saves a screenshot and quits (`--smoke-view=settings|wizard|details|routines|computer-tab|computer-stage|new-agent|library|apps|phone`).
Set `HOPBOT_USER_DATA` to use a separate data folder, and `--smoke-delay=<ms>` to
wait longer.
