import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { CATALOG, Connectors } from '../src/core/connectors/index.js';
import { approvalFor } from '../src/core/tools/index.js';
import { freshDir, lastToolResult, makeRuntime, primaryId, send, text, toolCall } from './helpers.js';

const server = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'notes-mcp-server.mjs');
const notesSpec = { name: 'Notes', description: 'My notes', command: process.execPath, args: [server], env: { NOTES_TOKEN: 'secret-123' } };

test('the catalog has every app with an official server and no duplicate ids', () => {
  assert.ok(CATALOG.length >= 50);
  assert.equal(new Set(CATALOG.map((e) => e.id)).size, CATALOG.length);
  const icons = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'renderer', 'app-icons');
  for (const entry of CATALOG) {
    assert.ok(entry.remote || entry.local, entry.id);
    if (entry.remote) assert.match(entry.remote.url, /^https:\/\//, entry.id);
    // Every app shows its logo: a PNG in the renderer's app-icons folder.
    assert.match(entry.icon, /^[a-z0-9-]+$/, entry.id);
    assert.deepEqual([...fs.readFileSync(path.join(icons, `${entry.icon}.png`)).subarray(1, 4)], [...Buffer.from('PNG')], entry.id);
  }
});

test('a local MCP server connects, lists its tools and runs them; secrets stay out of connectors.json', async () => {
  const dir = freshDir('connectors');
  fs.mkdirSync(dir, { recursive: true });
  const connectors = new Connectors(dir);
  try {
    const { connector } = await connectors.add(notesSpec);
    assert.equal(connector.status, 'connected');
    assert.equal(connector.tools, 3);
    assert.ok(!fs.readFileSync(path.join(dir, 'connectors.json'), 'utf8').includes('secret-123'), 'env secrets are kept in the secrets store');
    assert.equal((fs.statSync(path.join(dir, 'connector-secrets.json')).mode & 0o777), 0o600);

    const listing = await connectors.describeTools({});
    assert.match(listing, /## Notes \(app: "notes"\)/);
    assert.match(listing, /list_notes \(read-only\)/);
    assert.deepEqual(await connectors.call('notes', 'create_note', { text: 'Call mom' }), [{ type: 'text', text: 'Created note 2: Call mom (authorized)' }]);
    assert.equal((await connectors.call('Notes', 'list_notes', {}))[0].text, 'Buy milk\nCall mom');
    await assert.rejects(connectors.call('notes', 'fail', {}), /Quota exceeded/);
    await assert.rejects(connectors.call('notes', 'nope', {}), /no tool called "nope"/);
    await assert.rejects(connectors.call('trello', 'x', {}), /No connected app called "trello"/);

    assert.equal(connectors.toolInfo('notes', 'list_notes').readOnly, true);
    assert.equal(connectors.toolInfo('notes', 'create_note').readOnly, false);

    await connectors.remove('notes');
    assert.deepEqual(connectors.list(), []);
    assert.equal(connectors.secrets.get('notes'), null);
  } finally {
    await connectors.dispose();
  }
});

test('adding validates input: https only, API keys and OAuth clients when an app needs them', async () => {
  const connectors = new Connectors(freshDir('connectors'));
  fs.mkdirSync(path.dirname(connectors.file), { recursive: true });
  await assert.rejects(connectors.add({ name: 'Plain', url: 'http://example.com/mcp', auth: 'none' }), /https/);
  await assert.rejects(connectors.add({ name: 'Keyed', url: 'https://example.com/mcp', auth: 'api_key' }), /API key is required/);
  await assert.rejects(connectors.add({ catalogId: 'gmail' }), /own OAuth client ID/);
  const local = CATALOG.find((e) => e.local?.env?.some((v) => v.secret) && !e.remote);
  if (local) await assert.rejects(connectors.add({ catalogId: local.id }), /is required/);
  // A per-store address asks for the store's domain, and only a domain.
  await assert.rejects(connectors.add({ catalogId: 'shopify-storefront' }), /needs your shop: a domain/);
  await assert.rejects(connectors.add({ catalogId: 'shopify-storefront', urlParams: { shop: 'evil.example/x?' } }), /needs your shop: a domain/);
  assert.deepEqual(connectors.list(), []);
});

test('apps that need a vendor-registered OAuth client are marked to stay behind "Use your own OAuth client"', async () => {
  // Connect Apps lists `needsClient` apps only under its developer option.
  assert.deepEqual(CATALOG.filter((e) => e.needsClient).map((e) => e.id).sort(), ['canva', 'gmail', 'google-calendar', 'google-docs', 'google-slides', 'hubspot', 'microsoft-365', 'shopify-customer-account', 'slack', 'x']);
  // These advertise registration, so Add tries it first.
  assert.deepEqual(CATALOG.filter((e) => e.mayNeedClient).map((e) => e.id).sort(), ['apollo', 'figma', 'ramp', 'square', 'vercel']);
  // Everything shown by default signs in by itself: dynamic client registration, an API key, nothing, or a local command.
  for (const entry of CATALOG) {
    if (entry.remote) assert.ok(['oauth', 'api_key', 'none'].includes(entry.remote.auth), entry.id);
    else assert.ok(entry.local?.command, entry.id);
  }
  const connectors = new Connectors(freshDir('connectors'));
  fs.mkdirSync(path.dirname(connectors.file), { recursive: true });
  for (const entry of CATALOG.filter((e) => e.needsClient)) {
    await assert.rejects(connectors.add({ catalogId: entry.id, urlParams: { shopDomain: 'example.com' } }), /own OAuth client ID/, entry.id);
  }
  assert.deepEqual(connectors.list(), []);
});

test('agents use connected apps through two tools; changes ask first under "only risky ones"', async () => {
  const asked = [];
  const { runtime } = makeRuntime((params) => {
    const result = lastToolResult(params);
    const ask = params.messages.at(-1).content?.find?.((b) => b.type === 'text')?.text;
    if (result) return text(`done: ${typeof result.content === 'string' ? result.content : result.content.map((b) => b.text).join('')}`);
    if (ask === 'list') return toolCall('c1', 'list_connector_tools', {});
    if (ask === 'read') return toolCall('c2', 'use_connector', { app: 'notes', tool: 'list_notes', arguments: {} });
    return toolCall('c3', 'use_connector', { app: 'notes', tool: 'create_note', arguments: { text: 'Ship it' } });
  }, { approvals: { connector: 'risky' } });
  runtime.on('event', ({ channel, payload }) => {
    if (channel === 'approval:request') {
      asked.push(payload);
      runtime.call('approvals.respond', [payload.id, 'deny']);
    }
  });
  try {
    await runtime.call('connectors.add', [notesSpec]);
    const id = primaryId(runtime);
    let thread = await send(runtime, id, 'list');
    assert.match(thread.messages.at(-1).content[0].text, /list_notes/);
    assert.match(JSON.stringify(thread.segments.at(-1).system), /connected_apps|Notes/, 'the profile names the connected app');
    thread = await send(runtime, id, 'read');
    assert.match(thread.messages.at(-1).content[0].text, /done: Buy milk/);
    assert.equal(asked.length, 0, 'reading needs no approval');
    thread = await send(runtime, id, 'write');
    assert.equal(asked.length, 1);
    assert.equal(asked[0].kind, 'connector');
    assert.equal(asked[0].title, 'Use Notes: create_note');
    assert.match(asked[0].risk, /changes things in Notes/);
    assert.match(thread.messages.at(-1).content[0].text, /denied/);
  } finally {
    runtime.dispose();
  }
});

test('approvalFor treats unknown connector tools by name', () => {
  const read = approvalFor({ name: 'use_connector', input: { app: 'x', tool: 'search_issues' } }, { connectorInfo: () => ({ item: { name: 'X' }, readOnly: true }) });
  assert.equal(read.risk, null);
  const write = approvalFor({ name: 'use_connector', input: { app: 'x', tool: 'send_email' } }, { connectorInfo: () => null });
  assert.match(write.risk, /changes things/);
});

// --- OAuth: a fake authorization server and an MCP server that requires its tokens ---

/**
 * @param {{ register?: 'ok' | 'refuse' | 'html' | 'none' | 'drop' }} options  how client registration goes:
 *   accepted, refused with an OAuth error or a web page, not offered at all, or the connection drops
 */
async function oauthMcpServer({ register = 'ok' } = {}) {
  const http = await import('node:http');
  const { McpServer } = await import('@modelcontextprotocol/sdk/server/mcp.js');
  const { StreamableHTTPServerTransport } = await import('@modelcontextprotocol/sdk/server/streamableHttp.js');
  const codes = new Map();
  const seen = { registered: null, registerCalls: 0, token: null, challenge: null };
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host}`);
    const base = `http://${req.headers.host}`;
    const json = (status, body) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
    const body = async () => { let data = ''; for await (const c of req) data += c; return data; };
    if (url.pathname === '/.well-known/oauth-protected-resource/mcp' || url.pathname === '/.well-known/oauth-protected-resource') return json(200, { resource: `${base}/mcp`, authorization_servers: [base] });
    if (url.pathname === '/.well-known/oauth-authorization-server') {
      return json(200, { issuer: base, authorization_endpoint: `${base}/authorize`, token_endpoint: `${base}/token`, ...(register === 'none' ? {} : { registration_endpoint: `${base}/register` }), response_types_supported: ['code'], code_challenge_methods_supported: ['S256'], grant_types_supported: ['authorization_code', 'refresh_token'], token_endpoint_auth_methods_supported: ['none'] });
    }
    if (url.pathname === '/register') {
      seen.registerCalls += 1;
      if (register === 'refuse') return json(400, { error: 'invalid_client_metadata', error_description: 'Only approved clients may register' });
      if (register === 'html') {
        res.writeHead(403, { 'content-type': 'text/html' });
        return res.end('<!doctype html><html><head><title>Forbidden</title><style>h1{color:red}</style></head><body><h1>Not for you</h1></body></html>');
      }
      if (register === 'drop') return req.socket.destroy();
      seen.registered = JSON.parse(await body());
      return json(201, { ...seen.registered, client_id: 'client-abc' });
    }
    if (url.pathname === '/authorize') {
      seen.challenge = url.searchParams.get('code_challenge');
      const code = `code-${codes.size + 1}`;
      codes.set(code, true);
      res.writeHead(302, { location: `${url.searchParams.get('redirect_uri')}?code=${code}&state=${url.searchParams.get('state')}` });
      return res.end();
    }
    if (url.pathname === '/token') {
      const form = new URLSearchParams(await body());
      if (!codes.has(form.get('code')) || !form.get('code_verifier')) return json(400, { error: 'invalid_grant' });
      seen.token = 'token-xyz';
      return json(200, { access_token: 'token-xyz', token_type: 'Bearer', expires_in: 3600 });
    }
    if (url.pathname === '/mcp') {
      if (req.headers.authorization !== 'Bearer token-xyz') {
        res.writeHead(401, { 'www-authenticate': `Bearer resource_metadata="${base}/.well-known/oauth-protected-resource/mcp"` });
        return res.end();
      }
      const mcp = new McpServer({ name: 'secure', version: '1.0.0' });
      mcp.registerTool('whoami', { description: 'Who is signed in.', inputSchema: {}, annotations: { readOnlyHint: true } }, async () => ({ content: [{ type: 'text', text: 'signed in as Ayyaz' }] }));
      const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
      res.on('close', () => { transport.close(); mcp.close(); });
      await mcp.connect(transport);
      return transport.handleRequest(req, res, JSON.parse((await body()) || 'null') ?? undefined);
    }
    res.writeHead(404);
    res.end();
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { url: `http://127.0.0.1:${server.address().port}/mcp`, seen, close: () => server.close() };
}

test('OAuth: sign-in URL, then the code from the loopback redirect finishes connecting', async () => {
  const fake = await oauthMcpServer();
  const dir = freshDir('connectors');
  fs.mkdirSync(dir, { recursive: true });
  const connectors = new Connectors(dir);
  try {
    const first = await connectors.add({ name: 'Secure', url: fake.url, auth: 'oauth' });
    assert.equal(first.connector.status, 'needs_auth');
    assert.ok(first.authUrl, 'a sign-in URL to open');
    assert.deepEqual(fake.seen.registered.redirect_uris, ['http://127.0.0.1:47621/callback'], 'registered with the loopback redirect');
    assert.equal(new URL(first.authUrl).searchParams.get('code_challenge_method'), 'S256', 'PKCE');

    // The browser follows the authorization URL and lands on the loopback callback.
    const redirect = new URL((await fetch(first.authUrl, { redirect: 'manual' })).headers.get('location'));
    assert.equal(`${redirect.origin}${redirect.pathname}`, 'http://127.0.0.1:47621/callback');
    await assert.rejects(connectors.finishAuth('wrong-state', redirect.searchParams.get('code')), /expired/);
    // A wrong state is rejected; start again for a fresh state.
    const again = await connectors.connect('secure');
    const retry = new URL((await fetch(again.authUrl, { redirect: 'manual' })).headers.get('location'));
    await connectors.finishAuth(retry.searchParams.get('state'), retry.searchParams.get('code'));
    assert.equal(connectors.list()[0].status, 'connected');
    assert.equal((await connectors.call('secure', 'whoami', {}))[0].text, 'signed in as Ayyaz');
    assert.equal(connectors.secrets.get('secure').tokens.access_token, 'token-xyz');
    assert.ok(!fs.readFileSync(path.join(dir, 'connectors.json'), 'utf8').includes('token-xyz'));
  } finally {
    await connectors.dispose();
    fake.close();
  }
});

test('Add tries dynamic registration first; if the app refuses, nothing is kept and the user can bring their own client', async () => {
  const fake = await oauthMcpServer({ register: 'refuse' });
  const dir = freshDir('connectors');
  fs.mkdirSync(dir, { recursive: true });
  const connectors = new Connectors(dir);
  try {
    // Figma (pointed at the fake server) may only accept approved clients, but asks for none up front.
    const refused = await connectors.add({ catalogId: 'figma', url: fake.url });
    assert.equal(fake.seen.registerCalls, 1, 'tried to register first');
    assert.equal(refused.connector, null);
    assert.equal(refused.needsClient, true);
    assert.equal(refused.error, "Figma didn't accept HopBot's sign-in registration: invalid_client_metadata: Only approved clients may register");
    assert.deepEqual(connectors.list(), [], 'nothing half-added');
    assert.equal(connectors.secrets.get('figma'), null);

    // The user's own client: no registration, and the sign-in uses it.
    const own = await connectors.add({ catalogId: 'figma', url: fake.url, clientId: 'my-figma-client' });
    assert.equal(fake.seen.registerCalls, 1);
    assert.equal(new URL(own.authUrl).searchParams.get('client_id'), 'my-figma-client');
    const redirect = new URL((await fetch(own.authUrl, { redirect: 'manual' })).headers.get('location'));
    await connectors.finishAuth(redirect.searchParams.get('state'), redirect.searchParams.get('code'));
    assert.equal(connectors.list()[0].status, 'connected');
    assert.equal((await connectors.call('figma', 'whoami', {}))[0].text, 'signed in as Ayyaz');
  } finally {
    await connectors.dispose();
    fake.close();
  }
});

test('apps without registration sign in with the user’s own client and never try to register', async () => {
  const fake = await oauthMcpServer({ register: 'none' });
  const dir = freshDir('connectors');
  fs.mkdirSync(dir, { recursive: true });
  const connectors = new Connectors(dir);
  try {
    const { connector, authUrl } = await connectors.add({ catalogId: 'slack', url: fake.url, clientId: 'my-slack-app', clientSecret: 'shh' });
    assert.equal(connector.status, 'needs_auth');
    assert.equal(new URL(authUrl).searchParams.get('client_id'), 'my-slack-app');
    assert.equal(fake.seen.registerCalls, 0);
    assert.ok(!fs.readFileSync(path.join(dir, 'connectors.json'), 'utf8').includes('shh'), 'the client secret stays in the secrets store');
  } finally {
    await connectors.dispose();
    fake.close();
  }
});

test('a refused registration shows what the vendor said; an outage is not a refusal', async () => {
  const cases = [
    ['html', /^Notion didn't accept HopBot's sign-in registration: HTTP 403: Forbidden$/, true],
    ['none', /^Notion didn't accept HopBot's sign-in registration: .*does not support dynamic client registration/, true],
    ['drop', /fetch failed/, false],
  ];
  for (const [register, message, needsClient] of cases) {
    const fake = await oauthMcpServer({ register });
    const connectors = new Connectors(freshDir('connectors'));
    fs.mkdirSync(path.dirname(connectors.file), { recursive: true });
    try {
      const result = await connectors.add({ catalogId: 'notion', url: fake.url });
      assert.match(result.error, message, register);
      assert.equal(Boolean(result.needsClient), needsClient, register);
      // A refusal leaves nothing behind; after an outage the app stays, to retry later.
      assert.deepEqual(connectors.list().map((c) => [c.id, c.status, c.needsClient]), needsClient ? [] : [['notion', 'error', false]], register);
    } finally {
      await connectors.dispose();
      fake.close();
    }
  }
});

test('apps connecting at the same time share one attempt instead of breaking each other', async () => {
  const dir = freshDir('connectors');
  fs.mkdirSync(dir, { recursive: true });
  const connectors = new Connectors(dir);
  try {
    await connectors.add(notesSpec);
    // Close the connection, like after the server restarted, so the next calls must reconnect.
    await connectors.live.get('notes').client.close();
    connectors.live.delete('notes');
    const [a, b] = await Promise.all([connectors.call('notes', 'list_notes', {}), connectors.call('notes', 'list_notes', {})]);
    assert.equal(a[0].text, 'Buy milk');
    assert.equal(b[0].text, 'Buy milk');
  } finally {
    await connectors.dispose();
  }
});
