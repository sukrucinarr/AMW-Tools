import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { AgentError, AgentStore, COLORS, SHAPES, skillSlug } from '../src/core/agents.js';
import { AGENT_TOOLS, runAgentTool, validateAgentToolInput } from '../src/core/tools/agent-tools.js';
import { ToolExecutor, TOOLS_VERSION, approvalFor, toolDefinitions } from '../src/core/tools/index.js';
import { buildProfile, buildSystemPrompt, profileHash, updateNote } from '../src/core/system-prompt.js';
import { chatPreview } from '../src/core/chat-index.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-agents-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
let n = 0;
const freshStore = () => new AgentStore(path.join(tmp, `ud-${n++}`), { modelIds: ['claude-opus-5-5', 'claude-sonnet-5-5'] });

// --- store -----------------------------------------------------------------------

test('a primary agent is seeded once and survives reloads', () => {
  const dir = path.join(tmp, 'seed');
  const first = new AgentStore(dir).ensurePrimary();
  assert.equal(first.name, 'HopBot');
  assert.equal(first.primary, true);
  assert.equal(first.pinned, true);
  const again = new AgentStore(dir);
  assert.equal(again.ensurePrimary().id, first.id);
  assert.equal(again.list().length, 1);
  assert.throws(() => again.delete(first.id), AgentError);
});

test('create validates fields and stores the full agent shape', () => {
  const store = freshStore();
  const agent = store.create({ name: '  collosom ', role: 'Research   helper', shape: 'drop', color: 'teal', instructions: 'Be brief.' });
  assert.equal(agent.name, 'collosom');
  assert.equal(agent.role, 'Research helper');
  assert.deepEqual(agent.avatar, { shape: 'drop', color: 'teal' });
  assert.equal(agent.model, null);
  assert.equal(agent.effort, null);
  assert.equal(agent.pinned, false);
  assert.equal(agent.section, null);
  assert.ok(agent.createdAt > 0);
  for (const sub of ['memories', 'skills', 'docs']) assert.ok(fs.existsSync(path.join(store.root, agent.id, sub)));

  const random = store.create({ name: 'Auto look' });
  assert.ok(SHAPES.includes(random.avatar.shape));
  assert.ok(random.avatar.color in COLORS);

  assert.throws(() => store.create({ name: 'COLLOSOM' }), /already exists/);
  assert.throws(() => store.create({ name: '' }), /can't be empty/);
  assert.throws(() => store.create({ name: 'x'.repeat(53) }), /at most 52/);
  assert.throws(() => store.create({ name: 'y', shape: 'triangle' }), /shape must be one of/);
  assert.throws(() => store.create({ name: 'z', color: '#ff0000' }), /color must be one of/);
  assert.throws(() => store.create({ name: 'w', model: 'gpt-9' }), /unknown model/);
});

test('update changes only the given fields', () => {
  const store = freshStore();
  const agent = store.create({ name: 'Ledger', role: 'Finance', color: 'rose', shape: 'star' });
  const updated = store.update(agent.id, { role: 'Finance YouTube', color: 'green', model: 'claude-sonnet-5-5', effort: 'medium', pinned: true });
  assert.equal(updated.name, 'Ledger');
  assert.equal(updated.role, 'Finance YouTube');
  assert.deepEqual(updated.avatar, { shape: 'star', color: 'green' });
  assert.equal(updated.model, 'claude-sonnet-5-5');
  assert.equal(updated.effort, 'medium');
  assert.equal(updated.pinned, true);
  assert.equal(store.update(agent.id, { model: null }).model, null);
  assert.equal(store.find('ledger').id, agent.id);
  assert.equal(store.find(agent.id).id, agent.id);
});

test('sections: created by name, reused, renamed, collapsed and deleted', () => {
  const store = freshStore();
  const a = store.create({ name: 'Ben', section: 'Second Number Agents' });
  const b = store.create({ name: 'Penn', section: 'second number agents' });
  assert.equal(store.sections().length, 1);
  assert.equal(a.section, b.section);
  const [section] = store.sections();
  store.updateSection(section.id, { name: 'Writers', collapsed: true });
  assert.deepEqual({ name: store.sections()[0].name, collapsed: store.sections()[0].collapsed }, { name: 'Writers', collapsed: true });
  store.deleteSection(section.id);
  assert.equal(store.sections().length, 0);
  assert.equal(store.get(a.id).section, null);
});

test('skills and docs are stored per agent', () => {
  const store = freshStore();
  const agent = store.create({ name: 'Docs bot' });
  store.saveSkill(agent.id, { title: 'Weekly Report!', content: '1. Gather numbers\n2. Write summary' });
  assert.equal(skillSlug('Weekly Report!'), 'weekly-report');
  assert.deepEqual(store.listSkills(agent.id).map((s) => s.title), ['Weekly Report!']);
  store.saveSkill(agent.id, { title: 'Monthly report', content: 'x', slug: 'weekly-report' });
  assert.deepEqual(store.listSkills(agent.id).map((s) => s.slug), ['monthly-report']);

  const src = path.join(tmp, 'notes.md');
  fs.writeFileSync(src, '# Notes\nthe budget is $500');
  store.addDoc(agent.id, src);
  assert.deepEqual(store.readDocs(agent.id), [{ name: 'notes.md', content: '# Notes\nthe budget is $500' }]);
  const bin = path.join(tmp, 'tool.exe');
  fs.writeFileSync(bin, 'MZ');
  assert.throws(() => store.addDoc(agent.id, bin), /only text documents/);
  store.deleteDoc(agent.id, '../../agent.json');
  assert.ok(fs.existsSync(path.join(store.root, agent.id, 'agent.json')), 'deleteDoc cannot escape the docs folder');
});

// --- agent tools ---------------------------------------------------------------------

test('agent tool schemas are strict and well formed', () => {
  for (const tool of AGENT_TOOLS) {
    assert.equal(tool.strict, true);
    assert.equal(tool.input_schema.additionalProperties, false);
    assert.equal(tool.eager_input_streaming, true);
  }
  assert.equal(validateAgentToolInput('create_agent', { name: 'x', extra: 1 }), 'unexpected field "extra"');
  assert.equal(validateAgentToolInput('create_agent', {}), 'missing required field "name"');
  assert.equal(validateAgentToolInput('create_agent', { name: 'x', color: 'plaid' }), '"color" must be one of amber, coral, rose, violet, blue, teal, green, slate');
  assert.equal(validateAgentToolInput('update_agent', { agent: 'x', pinned: 'yes' }), '"pinned" must be true or false');
  assert.equal(validateAgentToolInput('list_agents', {}), null);
});

test('"create a new agent called collosom" path: create_agent makes a real agent', async () => {
  const agents = freshStore();
  agents.ensurePrimary();
  const changes = [];
  const asked = [];
  const executor = new ToolExecutor({
    runShell: async () => ({}),
    restartShell: async () => {},
    computer: null,
    requestApproval: async (req) => {
      asked.push(req);
      return 'once';
    },
    getPolicy: () => ({ shell: 'ask', write: 'ask', computer: 'ask', agent: 'ask' }),
    agents,
    onAgentsChanged: (e) => changes.push(e),
  });
  const chat = { id: 'c1', agentId: agents.primary().id, workspace: tmp, computerUse: false, toolsVersion: TOOLS_VERSION };
  const [created] = await executor.executeAll(chat, [
    { type: 'tool_use', id: 't1', name: 'create_agent', input: { name: 'collosom', role: 'Research helper', section: 'Research' } },
  ]);
  assert.equal(created.is_error, undefined, created.content);
  assert.match(created.content, /Created agent "collosom"/);
  assert.equal(asked[0].kind, 'agent');
  assert.equal(asked[0].title, 'Create agent “collosom”');
  assert.equal(changes[0].type, 'created');
  const agent = agents.find('collosom');
  assert.equal(agent.role, 'Research helper');
  assert.equal(agents.sections()[0].name, 'Research');

  const [listed] = await executor.executeAll(chat, [{ type: 'tool_use', id: 't2', name: 'list_agents', input: {} }]);
  assert.match(listed.content, /collosom/);
  assert.equal(asked.length, 1, 'list_agents needs no approval');

  const [updated] = await executor.executeAll(chat, [{ type: 'tool_use', id: 't3', name: 'update_agent', input: { agent: 'collosom', pinned: true } }]);
  assert.match(updated.content, /Updated/);
  assert.equal(agents.find('collosom').pinned, true);

  const [missing] = await executor.executeAll(chat, [{ type: 'tool_use', id: 't4', name: 'update_agent', input: { agent: 'nobody', role: 'x' } }]);
  assert.equal(missing.is_error, true);
});

test('legacy chats keep their original tool list; current segments get every tool', async () => {
  assert.deepEqual(toolDefinitions({ computerUse: false }).map((t) => t.name), ['bash', 'str_replace_based_edit_tool']);
  const v3 = toolDefinitions({ computerTools: true, toolsVersion: 3 });
  assert.deepEqual(v3.map((t) => t.name ?? t.type), ['bash', 'str_replace_based_edit_tool', 'memory', 'create_agent', 'update_agent', 'message_agent', 'list_agents', 'computer_toolset_20260801']);
  assert.equal('async' in v3.find((t) => t.name === 'message_agent').input_schema.properties, false, 'version 3 segments keep their exact tools');
  const current = toolDefinitions({ computerTools: true, toolsVersion: TOOLS_VERSION });
  assert.deepEqual(current.map((t) => t.name ?? t.type), [
    'bash', 'str_replace_based_edit_tool', 'memory', 'create_agent', 'update_agent', 'message_agent', 'list_agents', 'save_skill', 'delete_skill',
    'create_routine', 'update_routine', 'list_routines', 'delete_routine',
    'start_task', 'check_task', 'message_task', 'stop_task', 'send_to_user', 'ask_user', 'search_history', 'read_history', 'list_connector_tools', 'use_connector',
    'web_search', 'web_fetch', 'computer_toolset_20260801',
  ]);
  assert.equal(current.find((t) => t.name === 'message_agent').input_schema.properties.async.type, 'boolean');
  assert.equal(approvalFor({ name: 'create_agent', input: { name: 'a' } }).kind, 'agent');
  assert.equal(approvalFor({ name: 'memory', input: { command: 'create' } }), null);
  assert.equal(approvalFor({ name: 'message_agent', input: { agent: 'a', message: 'b' } }), null);

  const agents = freshStore();
  const executor = new ToolExecutor({ requestApproval: async () => 'once', getPolicy: () => ({}), agents, runShell: async () => ({}), restartShell: async () => {} });
  const oldChat = { id: 'old', agentId: agents.ensurePrimary().id, workspace: tmp, computerUse: false };
  const [result] = await executor.executeAll(oldChat, [{ type: 'tool_use', id: 'x', name: 'create_agent', input: { name: 'sneaky' } }]);
  assert.equal(result.is_error, true);
  assert.equal(agents.find('sneaky'), null);
});

test('runAgentTool rejects input that fails validation', () => {
  const agents = freshStore();
  assert.throws(() => runAgentTool(agents, 'create_agent', { name: 'a', bogus: true }), /INVALID_INPUT/);
});

// --- system prompt --------------------------------------------------------------------

const host = { platform: 'darwin', release: '24.5.0', arch: 'arm64', username: 'demo', homedir: '/Users/demo' };
const date = new Date('2026-10-20T12:00:00');

test('the profile carries the agent identity, instructions, skills, docs and computer setting', () => {
  const agent = { name: 'Ledger', role: 'Finance YouTube', instructions: 'Post at 9 AM ET.', primary: false, computerUse: false };
  const profile = buildProfile({
    agent,
    skills: [{ title: 'Upload video', content: '# Upload video\n\nUse the same tags.' }],
    docs: [{ name: 'channel.md', content: 'Channel: Mint' }],
    computerTools: true,
  });
  assert.match(profile, /^You are Ledger, an AI agent in HopBot\. Your role: Finance YouTube\./);
  assert.match(profile, /<agent_instructions>[\s\S]*Post at 9 AM ET\.[\s\S]*<\/agent_instructions>/);
  assert.match(profile, /<skill name="Upload video">/);
  assert.match(profile, /<document name="channel.md">\nChannel: Mint\n<\/document>/);
  assert.match(profile, /Computer use is OFF/);
  assert.equal(profileHash(profile), profileHash(buildProfile({ agent, skills: [{ title: 'Upload video', content: '# Upload video\n\nUse the same tags.' }], docs: [{ name: 'channel.md', content: 'Channel: Mint' }], computerTools: true })));
  assert.notEqual(profileHash(profile), profileHash(buildProfile({ agent: { ...agent, computerUse: true }, computerTools: true })));
});

test('the system prompt wraps the profile with environment, tools and memory guidance', () => {
  const profile = buildProfile({ agent: { name: 'HopBot', primary: true } });
  const prompt = buildSystemPrompt({ profile, workspace: '/w', computerTools: true, hostLabel: "the user's Mac", date, host });
  assert.match(prompt, /^You are HopBot, the user's main assistant/);
  assert.match(prompt, /Today is 2026-10-20/);
  assert.match(prompt, /- memory: your own memory folder \(\/memories\)/);
  assert.match(prompt, /call create_agent/);
  assert.match(prompt, /message_agent/);
  assert.match(prompt, /computer tools/);
  assert.equal(prompt, buildSystemPrompt({ profile, workspace: '/w', computerTools: true, hostLabel: "the user's Mac", date, host }), 'deterministic for caching');
  assert.doesNotMatch(buildSystemPrompt({ profile, workspace: '/w', computerTools: false, date, host }), /computer tools/);
});

test('update notes describe only what changed', () => {
  assert.equal(updateNote({ profileChanged: false, dateChanged: false }), null);
  assert.equal(updateNote({ profileChanged: false, dateChanged: true, date }), 'Today is now 2026-10-20.');
  const note = updateNote({ profileChanged: true, profile: 'You are X.', dateChanged: true, date });
  assert.match(note, /<profile_update>[\s\S]*You are X\.[\s\S]*<\/profile_update>\n\nToday is now 2026-10-20\./);
});

test('oversized skills and docs are left out with a note', () => {
  const docs = [{ name: 'big.txt', content: 'x'.repeat(130_000) }, { name: 'small.txt', content: 'ok' }];
  const profile = buildProfile({ agent: { name: 'A' }, docs });
  assert.match(profile, /<document name="small.txt">/);
  assert.doesNotMatch(profile, /big\.txt/);
  assert.match(profile, /1 more document left out/);
});

test('chat previews use the latest text', () => {
  assert.equal(chatPreview([{ role: 'user', content: [{ type: 'text', text: 'hi' }] }, { role: 'assistant', content: [{ type: 'text', text: "**I've paused** the run." }] }]), "I've paused the run.");
  assert.equal(chatPreview([]), '');
});

test('strict tools stay within the API budget of 24 optional parameters', async () => {
  const { STRICT_OPTIONAL_LIMIT, optionalParameterCount } = await import('../src/core/tools/index.js');
  for (let version = 1; version <= TOOLS_VERSION; version++) {
    for (const computerTools of [false, true]) {
      for (const model of ['claude-opus-5-5', 'claude-haiku-5-5']) {
        const tools = toolDefinitions({ toolsVersion: version, computerTools }, { model });
        const budget = tools.filter((t) => t.strict).reduce((sum, t) => sum + optionalParameterCount(t.input_schema), 0);
        assert.ok(budget <= STRICT_OPTIONAL_LIMIT, `version ${version}: ${budget} optional parameters in strict tools`);
      }
    }
  }
});

test('older tool versions keep their exact definitions', () => {
  const v2 = toolDefinitions({ toolsVersion: 2 });
  assert.equal(v2.find((t) => t.name === 'create_agent').strict, true, 'v2 segments must keep strict create_agent');
  const current = toolDefinitions({ toolsVersion: TOOLS_VERSION });
  assert.equal(current.find((t) => t.name === 'create_agent').strict, undefined);
  assert.equal(current.find((t) => t.name === 'message_agent').strict, true);
});

test('chat previews skip system notes', () => {
  assert.equal(chatPreview([{ role: 'assistant', content: [{ type: 'text', text: 'Draft is ready.' }] }, { role: 'user', content: [{ type: 'text', text: 'thanks' }] }, { role: 'system', content: 'Today is now 2026-10-21.' }]), 'thanks');
});

test('SKILL.md files become a title and content', async () => {
  const { parseSkillFile } = await import('../src/core/agents.js');
  assert.deepEqual(parseSkillFile('---\nname: Article writing\ndescription: "Write long-form articles."\n---\n# Article writing\n\n1. Brief\n2. Draft'), { title: 'Article writing', content: 'Write long-form articles.\n\n1. Brief\n2. Draft' });
  assert.deepEqual(parseSkillFile('# Code review\nCheck tests first.'), { title: 'Code review', content: 'Check tests first.' });
  assert.deepEqual(parseSkillFile('Just steps.', 'notes'), { title: 'notes', content: 'Just steps.' });
});
