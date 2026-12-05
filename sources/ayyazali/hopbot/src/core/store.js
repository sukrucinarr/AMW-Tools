// Settings, agents and threads, stored as JSON in a data folder. No Electron
// imports: the desktop app and hopbot-server both use this. Where the API key
// lives is up to the host (the Keychain on a Mac, a 0600 file on a server), so it
// is passed in as a `secrets` adapter.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { DEFAULT_MODEL, MODELS } from './agent.js';
import { PROVIDERS, PROVIDER_IDS, isModelId } from './providers/index.js';
import { AgentStore } from './agents.js';
import { chatPreview, chatSummary } from './chat-index.js';
import { writeJsonAtomic } from './json-file.js';

export const DEFAULT_SETTINGS = {
  model: DEFAULT_MODEL,
  effort: 'high',
  workspace: path.join(os.homedir(), 'HopBot'),
  // Only sensitive actions ask: risky commands, risky computer actions, changes in connected apps.
  approvals: { shell: 'risky', write: 'auto', computer: 'risky', agent: 'auto', routine: 'auto', connector: 'risky' },
  // Models from other providers picked in the menus, for their names and context sizes: [{ id, label, context? }].
  extraModels: [],
  // The custom endpoint: a server that speaks OpenAI's chat API (Ollama, LM Studio…).
  customBaseURL: '',
  customContext: 32768,
};

/** The workspace folder from a data folder's saved settings, without loading a Store. */
export function readWorkspace(dir) {
  try {
    return JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')).workspace ?? DEFAULT_SETTINGS.workspace;
  } catch {
    return DEFAULT_SETTINGS.workspace;
  }
}

const TASK_THREAD_DAYS = 30;
const MAX_POSTS = 200;

const ID_RE = /^[a-f0-9-]{36}$/;

export { writeJsonAtomic };

/** Keeps the API keys (one per provider) in a 0600 JSON file. Used by hopbot-server and tests. */
export class FileSecrets {
  constructor(file) {
    this.file = file;
  }

  #read() {
    try {
      return JSON.parse(fs.readFileSync(this.file, 'utf8'));
    } catch {
      return {};
    }
  }

  get(provider = 'anthropic') {
    const env = PROVIDERS[provider]?.env;
    if (env && process.env[env]) return process.env[env];
    return this.#read()[`${provider}ApiKey`] || null;
  }

  set(key, provider = 'anthropic') {
    if (!PROVIDERS[provider]) throw new Error(`unknown provider ${provider}`);
    const next = { ...this.#read(), [`${provider}ApiKey`]: key || undefined };
    if (!PROVIDER_IDS.some((p) => next[`${p}ApiKey`])) {
      fs.rmSync(this.file, { force: true });
      return;
    }
    writeJsonAtomic(this.file, next, 0o600);
    fs.chmodSync(this.file, 0o600);
  }

  source(provider = 'anthropic') {
    const env = PROVIDERS[provider]?.env;
    if (env && process.env[env]) return 'environment';
    return this.#read()[`${provider}ApiKey`] ? 'saved' : null;
  }
}

export class Store {
  /**
   * @param {string} dir  data folder
   * @param {{ secrets: { get(): string|null, set(key: string|null): void, source(): string|null } }} options
   */
  /**
   * @param {object} [options.approvalDefaults]  host-specific approval defaults, e.g. a
   *   server doesn't ask before computer actions on its own screen (see runtime.js)
   */
  constructor(dir, { secrets, approvalDefaults = {} } = {}) {
    this.dir = dir;
    this.approvalDefaults = { ...DEFAULT_SETTINGS.approvals, ...approvalDefaults };
    this.threadsDir = path.join(dir, 'chats');
    // Background tasks run in their own threads, and posts they make for the
    // user are kept next to the agent's thread rather than inside it (the
    // agent loop may be writing that file at the same time).
    this.taskThreadsDir = path.join(this.threadsDir, 'tasks');
    this.postsDir = path.join(this.threadsDir, 'posts');
    fs.mkdirSync(this.taskThreadsDir, { recursive: true });
    fs.mkdirSync(this.postsDir, { recursive: true });
    this.settingsFile = path.join(dir, 'settings.json');
    this.secrets = secrets ?? new FileSecrets(path.join(dir, 'secrets.json'));
    this.settings = this.#loadSettings();
    this.agents = new AgentStore(dir, { isModel: (id) => isModelId(id, MODELS.map((m) => m.id)) });
    this.primaryAgentId = this.agents.ensurePrimary().id;
    this.#migrateToThreads();
    this.index = this.#buildIndex();
    this.#pruneTaskThreads();
  }

  #loadSettings() {
    try {
      const saved = JSON.parse(fs.readFileSync(this.settingsFile, 'utf8'));
      const approvals = { ...this.approvalDefaults, ...saved.approvals };
      // Settings saved before servers had their own default kept "ask" for computer
      // actions only because it was the global default; apply the host default once.
      if (!saved.approvalDefaultsApplied && this.approvalDefaults.computer !== DEFAULT_SETTINGS.approvals.computer) {
        approvals.computer = this.approvalDefaults.computer;
      }
      // Commands and edits used to ask every time by default; move them to the new
      // defaults (commands: only risky ones; edits, confined to the workspace: don't ask) once.
      if (!saved.riskyDefaultsApplied) {
        for (const kind of ['shell', 'write']) if (approvals[kind] === 'ask') approvals[kind] = this.approvalDefaults[kind];
      }
      // Computer actions, agents and routines asked every time by default too: they now
      // ask only when sensitive (or never), and nothing asks on a server. Applied once,
      // to the kinds still on the old "ask" default.
      if (!saved.quietDefaultsApplied) {
        const server = Object.values(this.approvalDefaults).every((policy) => policy === 'auto');
        for (const kind of Object.keys(this.approvalDefaults)) {
          if (server || approvals[kind] === 'ask') approvals[kind] = this.approvalDefaults[kind];
        }
      }
      return {
        model: saved.model ?? DEFAULT_SETTINGS.model,
        effort: saved.effort ?? DEFAULT_SETTINGS.effort,
        workspace: saved.workspace ?? DEFAULT_SETTINGS.workspace,
        extraModels: Array.isArray(saved.extraModels) ? saved.extraModels : [],
        customBaseURL: typeof saved.customBaseURL === 'string' ? saved.customBaseURL : DEFAULT_SETTINGS.customBaseURL,
        customContext: Number.isInteger(saved.customContext) ? saved.customContext : DEFAULT_SETTINGS.customContext,
        approvals,
        approvalDefaultsApplied: true,
        riskyDefaultsApplied: true,
        quietDefaultsApplied: true,
      };
    } catch {
      return { ...structuredClone(DEFAULT_SETTINGS), approvals: { ...this.approvalDefaults }, approvalDefaultsApplied: true, riskyDefaultsApplied: true, quietDefaultsApplied: true };
    }
  }

  getSettings() {
    return this.settings;
  }

  updateSettings(patch) {
    const next = { ...this.settings, ...patch };
    if (patch.approvals) next.approvals = { ...this.settings.approvals, ...patch.approvals };
    this.settings = next;
    writeJsonAtomic(this.settingsFile, next);
    return next;
  }

  /** Model and effort for a thread: the agent's overrides, else the global settings. */
  settingsForChat(chat) {
    let agent = null;
    try {
      agent = this.agents.get(chat.agentId);
    } catch {
      // the agent was deleted; fall back to the defaults
    }
    return { model: agent?.model ?? this.settings.model, effort: agent?.effort ?? this.settings.effort };
  }

  // --- API key ---------------------------------------------------------------

  getApiKey(provider = 'anthropic') {
    return this.secrets.get(provider);
  }

  setApiKey(key, provider = 'anthropic') {
    this.secrets.set(key || null, provider);
  }

  apiKeySource(provider = 'anthropic') {
    return this.secrets.source(provider);
  }

  /** { anthropic, openai, openrouter }: where each key comes from ('saved', 'environment' or null). */
  apiKeySources() {
    return Object.fromEntries(PROVIDER_IDS.map((p) => [p, this.secrets.source(p) ?? null]));
  }

  // --- threads: one per agent, stored as chats/<agentId>.json -----------------

  #threadFile(agentId) {
    if (!ID_RE.test(agentId)) throw new Error('invalid agent id');
    return path.join(this.threadsDir, `${agentId}.json`);
  }

  /**
   * Older versions kept many chats per agent. Keep each agent's most recent chat
   * as its thread and move the rest to chats/archive/ (kept, not deleted).
   */
  #migrateToThreads() {
    const byAgent = new Map();
    for (const file of fs.readdirSync(this.threadsDir)) {
      if (!file.endsWith('.json')) continue;
      const full = path.join(this.threadsDir, file);
      let chat;
      try {
        chat = JSON.parse(fs.readFileSync(full, 'utf8'));
      } catch {
        continue;
      }
      if (chat.agentId && file === `${chat.agentId}.json`) continue; // already a thread
      const agentId = chat.agentId && this.agents.agents.has(chat.agentId) ? chat.agentId : this.primaryAgentId;
      if (!byAgent.has(agentId)) byAgent.set(agentId, []);
      byAgent.get(agentId).push({ full, chat });
    }
    for (const [agentId, chats] of byAgent) {
      chats.sort((a, b) => (b.chat.updatedAt ?? 0) - (a.chat.updatedAt ?? 0));
      const target = this.#threadFile(agentId);
      const hasThread = fs.existsSync(target);
      chats.forEach(({ full, chat }, i) => {
        if (i === 0 && !hasThread) {
          writeJsonAtomic(target, { ...chat, id: agentId, agentId });
          fs.rmSync(full, { force: true });
        } else {
          const archive = path.join(this.threadsDir, 'archive');
          fs.mkdirSync(archive, { recursive: true });
          fs.renameSync(full, path.join(archive, path.basename(full)));
        }
      });
    }
  }

  #buildIndex() {
    const index = new Map();
    for (const file of fs.readdirSync(this.threadsDir)) {
      if (!file.endsWith('.json')) continue;
      try {
        const chat = JSON.parse(fs.readFileSync(path.join(this.threadsDir, file), 'utf8'));
        if (this.agents.agents.has(chat.agentId)) index.set(chat.agentId, chatSummary(chat));
      } catch {
        // skip unreadable files
      }
    }
    return index;
  }

  /** The agent's thread, or a fresh unsaved one if it has none yet. */
  getThread(agentId) {
    const agent = this.agents.get(agentId);
    try {
      return JSON.parse(fs.readFileSync(this.#threadFile(agentId), 'utf8'));
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      return {
        id: agentId,
        agentId,
        title: agent.name,
        createdAt: Date.now(),
        updatedAt: Date.now(),
        workspace: null,
        segments: [],
        profileHash: null,
        lastDate: null,
        contextTokens: 0,
        unread: false,
        preview: '',
        messages: [],
      };
    }
  }

  saveThread(thread) {
    if (thread.taskId) {
      thread.updatedAt = Date.now();
      writeJsonAtomic(this.#taskThreadFile(thread.taskId), thread);
      return;
    }
    thread.updatedAt = Date.now();
    thread.preview = chatPreview(thread.messages);
    // The agent loop holds its own copy of the thread; don't let it undo a mark-as-read.
    if (this.index.has(thread.agentId)) thread.unread = this.index.get(thread.agentId).unread;
    writeJsonAtomic(this.#threadFile(thread.agentId), thread);
    this.index.set(thread.agentId, chatSummary(thread));
  }

  setUnread(agentId, unread) {
    const summary = this.index.get(agentId);
    if (!summary || Boolean(summary.unread) === Boolean(unread)) return;
    const thread = this.getThread(agentId);
    thread.unread = Boolean(unread);
    writeJsonAtomic(this.#threadFile(agentId), thread);
    this.index.set(agentId, chatSummary(thread));
  }

  listThreads() {
    return [...this.index.values()].sort((a, b) => b.updatedAt - a.updatedAt);
  }

  /** Deletes an agent, its thread, its posts and its background task threads. */
  deleteAgent(agentId) {
    this.agents.delete(agentId);
    fs.rmSync(this.#threadFile(agentId), { force: true });
    fs.rmSync(path.join(this.postsDir, `${agentId}.json`), { force: true });
    for (const file of fs.readdirSync(this.taskThreadsDir)) {
      try {
        const thread = JSON.parse(fs.readFileSync(path.join(this.taskThreadsDir, file), 'utf8'));
        if (thread.agentId === agentId) fs.rmSync(path.join(this.taskThreadsDir, file), { force: true });
      } catch {
        // unreadable; leave it for the age-based cleanup
      }
    }
    this.index.delete(agentId);
  }

  // --- background task threads: chats/tasks/<taskId>.json ----------------------

  #taskThreadFile(taskId) {
    if (!ID_RE.test(taskId)) throw new Error('invalid task id');
    return path.join(this.taskThreadsDir, `${taskId}.json`);
  }

  /** A background copy's thread: the saved one, or a fresh one for a new task. */
  getTaskThread(taskId, agentId, title = '') {
    try {
      return JSON.parse(fs.readFileSync(this.#taskThreadFile(taskId), 'utf8'));
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      return {
        id: taskId,
        taskId,
        agentId,
        title,
        createdAt: Date.now(),
        updatedAt: Date.now(),
        workspace: null,
        segments: [],
        profileHash: null,
        lastDate: null,
        contextTokens: 0,
        messages: [],
      };
    }
  }

  #pruneTaskThreads() {
    const cutoff = Date.now() - TASK_THREAD_DAYS * 24 * 3600_000;
    for (const file of fs.readdirSync(this.taskThreadsDir)) {
      const full = path.join(this.taskThreadsDir, file);
      try {
        if (fs.statSync(full).mtimeMs < cutoff) fs.rmSync(full, { force: true });
      } catch {
        // already gone
      }
    }
  }

  // --- posts: messages for the user from an agent's background copies ---------

  listPosts(agentId) {
    try {
      const posts = JSON.parse(fs.readFileSync(path.join(this.postsDir, `${this.#checkId(agentId)}.json`), 'utf8'));
      return Array.isArray(posts) ? posts : [];
    } catch {
      return [];
    }
  }

  /** Adds a post, shown in the agent's conversation after its `index`-th message. */
  addPost(agentId, post) {
    const posts = [...this.listPosts(agentId), post].slice(-MAX_POSTS);
    writeJsonAtomic(path.join(this.postsDir, `${this.#checkId(agentId)}.json`), posts);
    return post;
  }

  #checkId(id) {
    if (!ID_RE.test(id)) throw new Error('invalid agent id');
    return id;
  }
}
