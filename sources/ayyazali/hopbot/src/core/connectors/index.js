// Connectors ("Connect apps"): MCP servers that give agents tools for the user's
// apps (Notion, Linear, Gmail, Stripe…). They run inside the runtime, on This Mac
// or on hopbot-server, through the official MCP client SDK:
// - remote servers over streamable HTTP (or SSE), signed in with OAuth (PKCE,
//   dynamic client registration or a client the user supplies) or an API key;
// - local servers started as a command (stdio), with secrets passed as env vars.
// Every agent on the computer can use the connected apps; agents reach them
// through two tools (list_connector_tools, use_connector), so adding an app never
// changes an agent's tool list. Tokens and keys live in `secrets` (the Keychain on
// a Mac, a 0600 file on a server), never in connectors.json.
//
// OAuth redirects go to a loopback address on the user's Mac (OAUTH_REDIRECT):
// the desktop app catches the code there and hands it to the runtime that
// started the sign-in, even when that runtime is on a server.
//
// Catalog apps sign in with dynamic client registration unless they say otherwise:
// `needsClient` apps have no registration, so they need an OAuth client the user
// registered with the vendor (the UI keeps them in a developer section), and
// `mayNeedClient` apps advertise registration but may refuse clients they haven't
// approved. When a vendor refuses the registration, connect() says so with
// `needsClient` and the vendor's error, and the UI asks for the user's own client.
import crypto from 'node:crypto';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { SSEClientTransport } from '@modelcontextprotocol/sdk/client/sse.js';
import { StdioClientTransport, getDefaultEnvironment } from '@modelcontextprotocol/sdk/client/stdio.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { UnauthorizedError } from '@modelcontextprotocol/sdk/client/auth.js';
import { writeJsonAtomic } from '../json-file.js';

const require = createRequire(import.meta.url);
export const CATALOG = require('./catalog.json');

export const OAUTH_PORT = 47621;
export const OAUTH_REDIRECT = `http://127.0.0.1:${OAUTH_PORT}/callback`;
const MAX_RESULT_CHARS = 60_000;
const CALL_TIMEOUT_MS = 120_000;
const AUTH_TTL_MS = 15 * 60 * 1000;

// Tool names that only read, for servers that don't annotate their tools: these run
// without asking under the "only risky ones" policy. Case matters: the verb must be
// a whole word (get_issue, getIssue, GetIssue), so message_send or checkout_create
// don't count, and a write word anywhere in the name still asks (get_or_create_user).
const READ_ONLY_NAME = /^(?:(?:get|list|search|find|read|fetch|query|lookup|describe|view|show|retrieve|count|whoami)(?:[_.-][a-z0-9]|[A-Z0-9]|$)|(?:Get|List|Search|Find|Read|Fetch|Query|Lookup|Describe|View|Show|Retrieve|Count)(?:[A-Z0-9_]|$))/;
const WRITE_WORD = /(?:^|[_.-]|(?<=[a-z0-9])(?=[A-Z]))(?:create|add|update|edit|set|delete|remove|send|post|put|patch|write|upload|move|archive|merge|close|cancel|pay|charge|refund|transfer|publish|invite|share|reply|forward|approve|submit|execute|run)(?=[_.-]|[A-Z0-9]|$)/i;

/** Whether a tool's name alone says it only reads. */
export function readOnlyByName(name) {
  const text = String(name ?? '');
  return READ_ONLY_NAME.test(text) && !WRITE_WORD.test(text);
}

export class ConnectorError extends Error {}

/**
 * What went wrong, for the user. OAuth errors from the vendor keep their code
 * ("invalid_client: Client not approved"); a sign-in server that answered with a
 * web page instead of an OAuth error shows its status and title, not the HTML.
 */
export function errorText(error) {
  const message = String(error?.message ?? error ?? '').trim();
  const raw = /^HTTP (\d+): Invalid OAuth error response: [\s\S]*?Raw body: ([\s\S]*)$/.exec(message);
  if (raw) {
    const body = raw[2].trim();
    const detail = body.startsWith('<') ? /<title[^>]*>([^<]*)</i.exec(body)?.[1]?.trim() : body;
    return `HTTP ${raw[1]}${detail ? `: ${detail}` : ''}`.slice(0, 300);
  }
  const code = typeof error?.errorCode === 'string' && error.errorCode !== 'server_error' ? error.errorCode : '';
  return (code && message ? `${code}: ${message}` : code || message || 'unknown error').slice(0, 300);
}

/** A 0600 JSON file of per-connector secrets, for servers (the Mac app passes a Keychain-backed one). */
export class FileConnectorSecrets {
  constructor(file) {
    this.file = file;
  }

  #all() {
    try {
      return JSON.parse(fs.readFileSync(this.file, 'utf8'));
    } catch {
      return {};
    }
  }

  get(id) {
    return this.#all()[id] ?? null;
  }

  set(id, value) {
    const all = this.#all();
    if (value) all[id] = value;
    else delete all[id];
    writeJsonAtomic(this.file, all, 0o600);
    fs.chmodSync(this.file, 0o600);
  }
}

const slug = (name) => String(name).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'app';

/** The OAuth side of one remote connector, as the MCP SDK's transport expects it. */
class OAuthProvider {
  constructor(connectors, id) {
    this.connectors = connectors;
    this.id = id;
  }

  get #secret() {
    return this.connectors.secrets.get(this.id) ?? {};
  }

  #save(patch) {
    this.connectors.secrets.set(this.id, { ...this.#secret, ...patch });
  }

  get redirectUrl() {
    return OAUTH_REDIRECT;
  }

  get clientMetadata() {
    return {
      client_name: 'HopBot',
      redirect_uris: [OAUTH_REDIRECT],
      grant_types: ['authorization_code', 'refresh_token'],
      response_types: ['code'],
      token_endpoint_auth_method: this.#secret.client?.client_secret ? 'client_secret_post' : 'none',
    };
  }

  state() {
    const state = crypto.randomBytes(16).toString('hex');
    this.connectors.pendingAuth.set(state, { id: this.id, at: Date.now() });
    return state;
  }

  clientInformation() {
    const client = this.#secret.client;
    // With no client yet the SDK registers one next; if that fails, the vendor refused it.
    this.registering = !client;
    return client;
  }

  saveClientInformation(client) {
    this.registering = false;
    this.#save({ client });
  }

  tokens() {
    return this.#secret.tokens;
  }

  saveTokens(tokens) {
    this.#save({ tokens });
  }

  redirectToAuthorization(url) {
    this.connectors.authUrls.set(this.id, url.toString());
  }

  saveCodeVerifier(codeVerifier) {
    this.#save({ codeVerifier });
  }

  codeVerifier() {
    const verifier = this.#secret.codeVerifier;
    if (!verifier) throw new Error('No sign-in is in progress for this app.');
    return verifier;
  }

  invalidateCredentials(scope) {
    const { client, tokens, codeVerifier, ...rest } = this.#secret;
    const keep = { all: {}, client: { tokens }, tokens: { client }, verifier: { client, tokens } }[scope] ?? { client, tokens };
    this.connectors.secrets.set(this.id, { ...rest, ...keep });
  }
}

export class Connectors extends EventEmitter {
  /**
   * @param {string} dir  the runtime's data folder (connectors.json lives here)
   * @param {{ get(id), set(id, value) }} secrets  per-connector tokens, keys and env secrets
   */
  constructor(dir, secrets) {
    super();
    this.file = path.join(dir, 'connectors.json');
    this.secrets = secrets ?? new FileConnectorSecrets(path.join(dir, 'connector-secrets.json'));
    this.items = this.#load();
    this.live = new Map(); // id -> { client, transport, tools, status, error }
    this.pendingAuth = new Map(); // OAuth state -> { id, at }
    this.authUrls = new Map(); // id -> the authorization URL to open
    this.connecting = new Map(); // id -> the connect() in progress, shared by concurrent callers
  }

  #load() {
    try {
      const data = JSON.parse(fs.readFileSync(this.file, 'utf8'));
      return Array.isArray(data.connectors) ? data.connectors : [];
    } catch {
      return [];
    }
  }

  #persist() {
    writeJsonAtomic(this.file, { connectors: this.items });
  }

  #changed() {
    this.emit('changed');
  }

  get(id) {
    const item = this.items.find((c) => c.id === id || c.name.toLowerCase() === String(id).toLowerCase() || c.catalogId === id);
    if (!item) throw new ConnectorError(`No connected app called "${id}". Use list_connector_tools to see which apps are connected.`);
    return item;
  }

  /** What the UI shows: each connector with its status and tool count, secrets left out. */
  list() {
    return this.items.map((c) => {
      const live = this.live.get(c.id);
      return {
        id: c.id,
        catalogId: c.catalogId ?? null,
        name: c.name,
        description: c.description ?? '',
        kind: c.command ? 'local' : 'remote',
        url: c.url ?? null,
        command: c.command ? [c.command, ...(c.args ?? [])].join(' ') : null,
        auth: c.auth,
        status: live?.status ?? 'disconnected',
        error: live?.error ?? null,
        needsClient: Boolean(live?.needsClient),
        tools: live?.tools?.length ?? null,
        createdAt: c.createdAt,
      };
    });
  }

  /** Connected apps for the agents' profile: name and what it is for. */
  summaries() {
    return this.items.map((c) => ({ name: c.name, description: c.description ?? '' }));
  }

  /**
   * Adds an app from the catalog (`catalogId`) or a custom server, then connects.
   * Returns { connector, authUrl? }: with authUrl, the user must sign in first.
   * If the app refuses HopBot's client registration, nothing is added and it returns
   * { connector: null, needsClient: true, error }: add it again with clientId.
   * @param {object} spec  { catalogId?, name?, url?, urlParams?, command?, args?, auth?, apiKey?, header?, env?, clientId?, clientSecret?, local? }
   *   urlParams fills the domains in a catalog URL like https://{shop}/api/mcp.
   */
  async add(spec = {}) {
    const entry = spec.catalogId ? CATALOG.find((e) => e.id === spec.catalogId) : null;
    if (spec.catalogId && !entry) throw new ConnectorError('unknown app');
    const useLocal = entry ? Boolean(spec.local ?? !entry.remote) && Boolean(entry.local) : Boolean(spec.command);
    const name = String(spec.name ?? entry?.name ?? '').trim().slice(0, 60);
    if (!name) throw new ConnectorError('name is required');
    let id = slug(name);
    while (this.items.some((c) => c.id === id)) id = `${slug(name)}-${crypto.randomBytes(2).toString('hex')}`;
    const item = { id, catalogId: entry?.id ?? null, name, description: String(spec.description ?? entry?.description ?? '').slice(0, 300), createdAt: Date.now() };
    const secret = {};

    if (useLocal) {
      const local = entry?.local ?? { command: spec.command, args: spec.args ?? [], env: [] };
      if (typeof local.command !== 'string' || !local.command.trim()) throw new ConnectorError('command is required');
      item.command = local.command.trim();
      item.args = (local.args ?? []).map(String);
      item.auth = 'none';
      item.env = {};
      const env = {};
      for (const variable of local.env ?? []) {
        const value = spec.env?.[variable.name] ?? variable.value ?? '';
        if (variable.secret) {
          if (!String(value).trim()) throw new ConnectorError(`${variable.name} is required`);
          env[variable.name] = String(value);
        } else item.env[variable.name] = String(value);
      }
      for (const [key, value] of Object.entries(spec.env ?? {})) {
        if (!(key in env) && !(key in item.env) && /^[A-Z_][A-Z0-9_]*$/.test(key)) env[key] = String(value);
      }
      if (Object.keys(env).length) secret.env = env;
    } else {
      const url = String(spec.url ?? entry?.remote?.url ?? '').replace(/\{(\w+)\}/g, (_, key) => {
        const value = String(spec.urlParams?.[key] ?? '').trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/+$/, '');
        if (!/^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/.test(value)) {
          throw new ConnectorError(`${name} needs your ${key.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()}: a domain like example.com`);
        }
        return value;
      });
      let parsed;
      try {
        parsed = new URL(url);
      } catch {
        throw new ConnectorError('a valid server URL is required');
      }
      const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(parsed.hostname);
      if (parsed.protocol !== 'https:' && !(parsed.protocol === 'http:' && loopback)) throw new ConnectorError('the server URL must use https');
      item.url = parsed.toString();
      item.transport = spec.transport === 'sse' || entry?.remote?.transport === 'sse' ? 'sse' : 'http';
      const auth = spec.auth ?? entry?.remote?.auth ?? 'oauth';
      item.auth = auth === 'oauth_client' ? 'oauth' : ['oauth', 'api_key', 'none'].includes(auth) ? auth : 'oauth';
      if (item.auth === 'api_key') {
        if (!String(spec.apiKey ?? '').trim()) throw new ConnectorError('an API key is required');
        item.header = /^[A-Za-z0-9-]{1,40}$/.test(spec.header ?? '') ? spec.header : 'Authorization';
        secret.apiKey = String(spec.apiKey).trim();
      }
      if (item.auth === 'oauth' && spec.clientId) {
        secret.client = { client_id: String(spec.clientId).trim(), ...(spec.clientSecret ? { client_secret: String(spec.clientSecret).trim() } : {}), redirect_uris: [OAUTH_REDIRECT] };
      } else if (item.auth === 'oauth' && (auth === 'oauth_client' || entry?.needsClient)) {
        throw new ConnectorError(`${name} needs your own OAuth client ID (see its docs), with ${OAUTH_REDIRECT} as the redirect URL.`);
      }
    }

    this.items.push(item);
    this.#persist();
    if (Object.keys(secret).length) this.secrets.set(id, secret);
    this.#changed();
    const result = await this.connect(id);
    if (result.needsClient) {
      await this.remove(id);
      return { connector: null, ...result };
    }
    return { connector: this.list().find((c) => c.id === id), ...result };
  }

  /** The transport for one connector, and its OAuth side when it signs in with OAuth. */
  #transport(item) {
    const secret = this.secrets.get(item.id) ?? {};
    if (item.command) {
      return { transport: new StdioClientTransport({ command: item.command, args: item.args ?? [], env: { ...getDefaultEnvironment(), ...(item.env ?? {}), ...(secret.env ?? {}) }, stderr: 'ignore' }) };
    }
    const url = new URL(item.url);
    const headers = {};
    if (item.auth === 'api_key' && secret.apiKey) headers[item.header ?? 'Authorization'] = (item.header ?? 'Authorization') === 'Authorization' && !/^(Bearer|Basic) /i.test(secret.apiKey) ? `Bearer ${secret.apiKey}` : secret.apiKey;
    const authProvider = item.auth === 'oauth' ? new OAuthProvider(this, item.id) : null;
    const options = { requestInit: { headers }, ...(authProvider ? { authProvider } : {}) };
    return { transport: item.transport === 'sse' ? new SSEClientTransport(url, options) : new StreamableHTTPClientTransport(url, options), authProvider };
  }

  #setLive(id, patch) {
    this.live.set(id, { ...(this.live.get(id) ?? {}), ...patch });
    this.#changed();
  }

  /**
   * Connects (or reconnects) and loads the app's tools. Returns { authUrl } when
   * the user must sign in. Callers that arrive while it's connecting share that
   * attempt instead of tearing down each other's connection.
   */
  connect(id) {
    const item = this.get(id);
    let attempt = this.connecting.get(item.id);
    if (!attempt) {
      attempt = this.#connect(item).finally(() => this.connecting.delete(item.id));
      this.connecting.set(item.id, attempt);
    }
    return attempt;
  }

  async #connect(item) {
    await this.#close(item.id);
    this.#setLive(item.id, { status: 'connecting', error: null });
    const { transport, authProvider } = this.#transport(item);
    const client = new Client({ name: 'HopBot', version: '1.0.0' });
    try {
      await client.connect(transport);
      const tools = [];
      let cursor;
      do {
        const page = await client.listTools(cursor ? { cursor } : undefined);
        tools.push(...page.tools);
        cursor = page.nextCursor;
      } while (cursor && tools.length < 500);
      this.#setLive(item.id, { client, transport, tools, status: 'connected', error: null });
      return {};
    } catch (error) {
      await client.close().catch(() => {});
      if (error instanceof UnauthorizedError || this.authUrls.has(item.id)) {
        const authUrl = this.authUrls.get(item.id) ?? null;
        this.authUrls.delete(item.id);
        this.#setLive(item.id, { client: null, transport, tools: null, status: 'needs_auth', error: null });
        return { authUrl };
      }
      // The vendor's sign-in server answered the registration with an error, or has no
      // registration endpoint: it only takes OAuth clients registered with it.
      const needsClient = Boolean(authProvider?.registering) && (typeof error?.errorCode === 'string' || /dynamic client registration/i.test(error?.message ?? ''));
      const message = needsClient ? `${item.name} didn't accept HopBot's sign-in registration: ${errorText(error)}` : errorText(error);
      this.#setLive(item.id, { client: null, transport: null, tools: null, status: 'error', error: message, needsClient });
      return needsClient ? { error: message, needsClient } : { error: message };
    }
  }

  /** The browser came back to the loopback address with an authorization code. */
  async finishAuth(state, code) {
    const pending = this.pendingAuth.get(state);
    this.pendingAuth.delete(state);
    if (!pending || Date.now() - pending.at > AUTH_TTL_MS) throw new ConnectorError('This sign-in link expired. Try connecting again.');
    const live = this.live.get(pending.id);
    if (!live?.transport?.finishAuth) throw new ConnectorError('No sign-in is in progress for this app.');
    await live.transport.finishAuth(String(code));
    return this.connect(pending.id);
  }

  async #close(id) {
    const live = this.live.get(id);
    if (live?.client) await live.client.close().catch(() => {});
    this.live.delete(id);
  }

  async remove(id) {
    const item = this.get(id);
    await this.#close(item.id);
    this.items = this.items.filter((c) => c.id !== item.id);
    this.#persist();
    this.secrets.set(item.id, null);
    this.#changed();
  }

  async #ready(item) {
    let live = this.live.get(item.id);
    if (live?.status !== 'connected') {
      const result = await this.connect(item.id);
      live = this.live.get(item.id);
      if (live?.status !== 'connected') {
        throw new ConnectorError(result.authUrl || live?.status === 'needs_auth'
          ? `${item.name} needs the user to sign in again: ask them to open Connect apps and reconnect it.`
          : `${item.name} isn't reachable right now: ${live?.error ?? 'unknown error'}`);
      }
    }
    return live;
  }

  /** The text list_connector_tools returns. */
  async describeTools({ app, query } = {}) {
    if (!this.items.length) return 'No apps are connected. The user can connect apps (Notion, Gmail, Linear, Stripe…) from "Connect apps" in HopBot.';
    const items = app ? [this.get(app)] : this.items;
    const words = String(query ?? '').toLowerCase().split(/\s+/).filter(Boolean);
    // Connect every app at once; cold local servers can take seconds each.
    const ready = await Promise.all(items.map((item) => this.#ready(item).then((live) => ({ live }), (error) => ({ error }))));
    const sections = [];
    for (const [i, item] of items.entries()) {
      const { live, error } = ready[i];
      if (error) {
        sections.push(`## ${item.name}\n${error.message}`);
        continue;
      }
      const tools = live.tools.filter((t) => !words.length || words.every((w) => `${t.name} ${t.description ?? ''}`.toLowerCase().includes(w)));
      const detailed = Boolean(app) || tools.length <= 12;
      const lines = tools.map((t) => detailed
        ? `- ${t.name}${this.isReadOnly(item, t) ? ' (read-only)' : ''}: ${(t.description ?? '').trim().slice(0, 600)}\n  input schema: ${JSON.stringify(t.inputSchema ?? {}).slice(0, 2000)}`
        : `- ${t.name}: ${(t.description ?? '').split('\n')[0].slice(0, 160)}`);
      sections.push(`## ${item.name} (app: "${item.id}")\n${lines.join('\n') || 'No matching tools.'}`);
    }
    const hint = app ? '' : '\n\nCall list_connector_tools with app (and optionally query) to see full descriptions and input schemas before using a tool.';
    return `${sections.join('\n\n')}${hint}`;
  }

  /** Tool metadata for approvals, if the app is connected and its tools are loaded. */
  toolInfo(app, tool) {
    try {
      const item = this.get(app);
      const found = this.live.get(item.id)?.tools?.find((t) => t.name === tool);
      return { item, tool: found ?? null, readOnly: found ? this.isReadOnly(item, found) : readOnlyByName(tool) };
    } catch {
      return null;
    }
  }

  isReadOnly(item, tool) {
    if (tool.annotations?.readOnlyHint === true) return true;
    if (tool.annotations?.readOnlyHint === false || tool.annotations?.destructiveHint === true) return false;
    return readOnlyByName(tool.name);
  }

  /** Runs one tool and returns tool_result content (text, and images if the app returns them). */
  async call(app, tool, args = {}, { signal } = {}) {
    const item = this.get(app);
    const live = await this.#ready(item);
    if (!live.tools.some((t) => t.name === tool)) throw new ConnectorError(`${item.name} has no tool called "${tool}". Use list_connector_tools with app "${item.id}" to see its tools.`);
    const result = await live.client.callTool({ name: tool, arguments: args ?? {} }, undefined, { signal, timeout: CALL_TIMEOUT_MS });
    const blocks = [];
    let used = 0;
    for (const part of result.content ?? []) {
      if (part.type === 'text') {
        const text = part.text.slice(0, Math.max(0, MAX_RESULT_CHARS - used));
        used += text.length;
        if (text) blocks.push({ type: 'text', text });
      } else if (part.type === 'image' && /^image\/(png|jpeg|gif|webp)$/.test(part.mimeType) && part.data.length < 5_000_000) {
        blocks.push({ type: 'image', source: { type: 'base64', media_type: part.mimeType, data: part.data } });
      } else if (part.type === 'resource' && part.resource?.text) {
        blocks.push({ type: 'text', text: part.resource.text.slice(0, 20_000) });
      } else if (part.type === 'resource_link') {
        blocks.push({ type: 'text', text: `[resource] ${part.name ?? ''} ${part.uri}` });
      }
    }
    if (!blocks.length && result.structuredContent) blocks.push({ type: 'text', text: JSON.stringify(result.structuredContent).slice(0, MAX_RESULT_CHARS) });
    if (used >= MAX_RESULT_CHARS) blocks.push({ type: 'text', text: '[output cut off: ask the app for less, e.g. with a filter or a smaller page]' });
    if (result.isError) throw new ConnectorError(blocks.filter((b) => b.type === 'text').map((b) => b.text).join('\n') || `${tool} failed`);
    return blocks.length ? blocks : 'Done (no output).';
  }

  async dispose() {
    for (const id of [...this.live.keys()]) await this.#close(id);
  }
}
