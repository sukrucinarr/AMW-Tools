import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { toolDefinitions, TOOLS_VERSION } from '../src/core/tools/index.js';
import { events, freshDir, lastToolResult, lastUserText, makeRuntime, nextEvent, primaryId, send, text, toolCall, toolResults, turnEnds, until } from './helpers.js';

const TASK_ID = /task ([0-9a-f-]{36})/;
const isCopy = (params) => params.messages[0]?.content?.[0]?.text?.startsWith?.('<background_task') ?? false;

test('start_task runs a copy in the background and wakes the starter with its result', async () => {
  const { runtime, client, dir } = makeRuntime((params) => {
    if (isCopy(params)) return text('Report: three flights under $400.');
    if (lastUserText(params).startsWith('<task_result')) return text('Shared the flights with the user.');
    if (lastToolResult(params)) return text('Started it; I will report back.');
    return toolCall('s1', 'start_task', { task: 'Find flights to Lisbon next month.', title: 'Flight research' });
  });
  const id = primaryId(runtime);
  const log = events(runtime);
  const woken = turnEnds(runtime, id, 2);
  await runtime.call('agent.send', [id, { text: 'research flights in the background' }]);
  await woken;

  const thread = runtime.store.getThread(id);
  const started = toolResults(thread)[0].content;
  assert.match(started, /^Started background task [0-9a-f-]{36} \("Flight research"\) in a copy of you\./);
  const taskId = started.match(TASK_ID)[1];

  const wake = thread.messages.findIndex((m) => m.role === 'user' && m.content[0]?.text?.startsWith('<task_result'));
  assert.ok(wake > 0, 'the result was appended to the thread');
  assert.equal(thread.messages[wake].content[0].text, `<task_result id="${taskId}" title="Flight research" status="done" worker="copy">\nReport: three flights under $400.\n</task_result>`);
  assert.equal(thread.messages[wake + 1].role, 'system');
  assert.match(thread.messages[wake + 1].content, /Background task "Flight research" .* is done\. Its report is in the <task_result> block above.*not from the user/);
  assert.equal(thread.messages.at(-1).role, 'assistant');

  const [task] = await runtime.call('tasks.list', [id]);
  assert.equal(task.status, 'done');
  assert.equal(task.copy, true);
  assert.equal(task.result, 'Report: three flights under $400.');

  // The copy had its own thread, shell and system prompt; it isn't in the sidebar.
  const copyThread = JSON.parse(fs.readFileSync(path.join(dir, 'chats', 'tasks', `${taskId}.json`), 'utf8'));
  assert.match(copyThread.messages[0].content[0].text, /^<background_task id="[^"]+" from="HopBot" title="Flight research">\nFind flights to Lisbon/);
  assert.equal(copyThread.agentId, id);
  assert.equal(client.requests.find(isCopy).system, client.requests[0].system, 'same profile and tools as the agent');
  assert.deepEqual(runtime.shell.disposed, [taskId]);
  assert.equal(runtime.store.listThreads().length, 1);
  assert.ok(log.some((e) => e.channel === 'agent:event' && e.payload.chatId === taskId && e.payload.agentId === id && e.payload.taskId === taskId));
  assert.ok(log.some((e) => e.channel === 'tasks:changed' && e.payload.agentId === id));
});

test('a task can run in another agent, be checked, and take a follow-up message', async () => {
  let taskId = null;
  const { runtime } = makeRuntime((params) => {
    if (params.system.startsWith('You are Ledger')) {
      return text(lastUserText(params).includes('<task_message') ? 'Ledger: updated to $2,500.' : 'Ledger: budget is $2,000.');
    }
    const user = lastUserText(params);
    const result = lastToolResult(params);
    if (result) {
      taskId ??= result.content.match(TASK_ID)?.[1] ?? null;
      return text('ok');
    }
    if (user.startsWith('<task_result')) return text('noted');
    if (user === 'check') return toolCall('c1', 'check_task', { task_id: taskId });
    if (user === 'follow up') return toolCall('f1', 'message_task', { task_id: taskId, message: 'Use $2,500 instead.' });
    return toolCall('s1', 'start_task', { agent: 'Ledger', task: 'Work out the trip budget.', title: 'Budget' });
  });
  const id = primaryId(runtime);
  const ledger = await runtime.call('agents.create', [{ name: 'Ledger', role: 'Finance' }]);
  const woken = turnEnds(runtime, id, 2);
  await runtime.call('agent.send', [id, { text: 'ask ledger for a budget in the background' }]);
  await woken;
  assert.match(toolResults(runtime.store.getThread(id))[0].content, /with Ledger\./);
  const theirs = runtime.store.getThread(ledger.id);
  assert.match(theirs.messages[0].content[0].text, /^<background_task id="[^"]+" from="HopBot" title="Budget">\nWork out the trip budget\.\n<\/background_task>\nThis is a background task from HopBot/);

  const checked = toolResults(await send(runtime, id, 'check')).at(-1).content;
  assert.match(checked, new RegExp(`Task ${taskId} \\("Budget", with Ledger\\): done`));
  assert.match(checked, /Result:\nLedger: budget is \$2,000\./);

  const again = turnEnds(runtime, id, 2);
  await runtime.call('agent.send', [id, { text: 'follow up' }]);
  await again;
  const thread = runtime.store.getThread(id);
  assert.match(toolResults(thread).at(-1).content, /^Sent\./);
  const results = thread.messages.filter((m) => m.role === 'user' && m.content[0]?.text?.startsWith('<task_result'));
  assert.equal(results.length, 2);
  assert.match(results[1].content[0].text, /Ledger: updated to \$2,500\./);
  assert.match(runtime.store.getThread(ledger.id).messages.at(-2).content[0].text, /^<task_message id="[^"]+">\nUse \$2,500 instead\./);
});

test('start_task refuses unknown agents, unknown ids, and tasks inside tasks', async () => {
  const { runtime, dir } = makeRuntime((params) => {
    if (isCopy(params)) {
      if (lastToolResult(params)) return text('Could not delegate; did it myself.');
      return toolCall('n1', 'start_task', { task: 'nested', title: 'Nested' });
    }
    const user = lastUserText(params);
    if (lastToolResult(params) || user.startsWith('<task_result')) return text('ok');
    if (user === 'nobody') return toolCall('u1', 'start_task', { agent: 'Nobody', task: 'x', title: 'x' });
    if (user === 'bad id') return toolCall('b1', 'check_task', { task_id: '00000000-0000-4000-8000-000000000000' });
    if (user === 'no title') return toolCall('v1', 'start_task', { task: 'x' });
    return toolCall('s1', 'start_task', { task: 'Try to delegate.', title: 'Delegator' });
  });
  const id = primaryId(runtime);
  assert.match(toolResults(await send(runtime, id, 'nobody')).at(-1).content, /No agent named or with id "Nobody"/);
  assert.match(toolResults(await send(runtime, id, 'bad id')).at(-1).content, /No background task with id/);
  const invalid = toolResults(await send(runtime, id, 'no title')).at(-1);
  assert.equal(invalid.is_error, true);
  assert.match(invalid.content, /INVALID_INPUT.*missing required field \\"title\\"/);

  const woken = turnEnds(runtime, id, 2);
  await runtime.call('agent.send', [id, { text: 'delegate' }]);
  await woken;
  const taskId = toolResults(runtime.store.getThread(id)).at(-1).content.match(TASK_ID)[1];
  const copy = JSON.parse(fs.readFileSync(path.join(dir, 'chats', 'tasks', `${taskId}.json`), 'utf8'));
  assert.match(toolResults(copy)[0].content, /can't start background tasks of its own/);
});

test('stop_task ends a task quietly; a task the user stops is reported on the next turn', async () => {
  let current = null;
  const { runtime, client } = makeRuntime((params) => {
    if (isCopy(params)) return lastToolResult(params) ? text('stopped work') : toolCall('w1', 'bash', { command: 'sleep 600' });
    const user = lastUserText(params);
    const result = lastToolResult(params);
    if (result) {
      current = result.content.match(TASK_ID)?.[1] ?? current;
      return text('ok');
    }
    if (user === 'stop it') return toolCall('x1', 'stop_task', { task_id: current });
    if (user.startsWith('start')) return toolCall(`s-${user}`, 'start_task', { task: 'A slow job.', title: user });
    return text('next turn');
  }, { approvals: { shell: 'ask' } });
  const id = primaryId(runtime);

  let approval = nextEvent(runtime, (e) => e.channel === 'approval:request');
  await send(runtime, id, 'start one');
  let { payload } = await approval;
  assert.equal(payload.agentId, id);
  assert.equal(payload.taskId, current, 'approvals say which task asked');
  assert.equal(payload.chatId, current);
  const stopped = toolResults(await send(runtime, id, 'stop it')).at(-1).content;
  assert.match(stopped, /^Stopped task/);
  await until(async () => (await runtime.call('tasks.list', [id]))[0].status === 'stopped');
  assert.equal(runtime.inbox.get(id), undefined, 'the starter asked for the stop, so no report');

  approval = nextEvent(runtime, (e) => e.channel === 'approval:request');
  await send(runtime, id, 'start two');
  ({ payload } = await approval);
  const requestsBefore = client.requests.length;
  assert.equal(await runtime.call('tasks.stop', [current]), true);
  await until(() => runtime.inbox.get(id)?.length === 1);
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(runtime.runs.has(id), false, 'a task the user stopped does not wake the agent');
  assert.equal(client.requests.filter((r) => !isCopy(r)).length, client.requests.slice(0, requestsBefore).filter((r) => !isCopy(r)).length);

  await send(runtime, id, 'anything new?');
  const last = client.requests.at(-1);
  const user = [...last.messages].reverse().find((m) => m.role === 'user');
  assert.match(user.content[0].text, /^<task_result id="[^"]+" title="start two" status="stopped" worker="copy">\nThe user stopped this task/);
  assert.equal(user.content[1].text, 'anything new?');
  assert.match(last.messages.at(-1).content, /Background task "start two" .* is stopped/);
});

test('message_agent with async delivers without waiting, and queues for a busy agent', async () => {
  const { runtime } = makeRuntime((params) => {
    if (params.system.startsWith('You are Ledger')) {
      if (lastUserText(params) === 'slow') return lastToolResult(params) ? text('slow done') : toolCall('l1', 'bash', { command: 'sleep 9' });
      return text('Thanks, noted.');
    }
    if (lastToolResult(params)) return text('ok');
    return toolCall(`m-${lastUserText(params)}`, 'message_agent', { agent: 'Ledger', message: `FYI: ${lastUserText(params)}`, async: true });
  }, { approvals: { shell: 'ask' } });
  const id = primaryId(runtime);
  const ledger = await runtime.call('agents.create', [{ name: 'Ledger' }]);

  const ledgerDone = turnEnds(runtime, ledger.id);
  const mine = await send(runtime, id, 'budget changed');
  assert.match(toolResults(mine).at(-1).content, /^Delivered\. Ledger is working on it in its own conversation/);
  await ledgerDone;
  const theirs = runtime.store.getThread(ledger.id);
  assert.match(theirs.messages[0].content[0].text, /^<agent_message from="HopBot">\nFYI: budget changed\n<\/agent_message>\n.*isn't waiting for a reply/);
  assert.equal(theirs.messages.at(-1).content[0].text, 'Thanks, noted.');

  // Ledger is busy waiting for an approval; the message waits for it.
  const approval = nextEvent(runtime, (e) => e.channel === 'approval:request' && e.payload.chatId === ledger.id);
  const slow = send(runtime, ledger.id, 'slow');
  const { payload } = await approval;
  const queued = await send(runtime, id, 'second note');
  assert.match(toolResults(queued).at(-1).content, /Ledger is busy right now and will read it as soon as it's free/);
  const delivered = turnEnds(runtime, ledger.id, 2);
  await runtime.call('approvals.respond', [payload.id, 'deny']);
  await slow;
  await delivered;
  const after = runtime.store.getThread(ledger.id);
  assert.match(after.messages.filter((m) => m.role === 'user').at(-1).content[0].text, /FYI: second note/);
});

test('send_to_user notifies; from a background copy it is posted into the thread', async () => {
  const { runtime } = makeRuntime((params) => {
    if (isCopy(params)) return lastToolResult(params) ? text('posted') : toolCall('p2', 'send_to_user', { message: 'Halfway there: 50 of 100 files done.' });
    const user = lastUserText(params);
    if (lastToolResult(params) || user.startsWith('<task_result')) return text('ok');
    if (user === 'notify') return toolCall('p1', 'send_to_user', { message: 'The build is **red**.', title: 'Build failed' });
    return toolCall('s1', 'start_task', { task: 'Process files.', title: 'Files' });
  });
  const id = primaryId(runtime);
  const log = events(runtime);
  const thread = await send(runtime, id, 'notify');
  assert.equal(toolResults(thread).at(-1).content, 'Sent to the user, with a notification.');
  const notify = log.find((e) => e.channel === 'notify');
  assert.deepEqual(notify.payload, { kind: 'message', agentId: id, title: 'HopBot: Build failed', body: 'The build is **red**.' });
  assert.deepEqual((await runtime.call('threads.get', [id])).posts, [], 'the tool call itself shows it in the thread');

  const woken = turnEnds(runtime, id, 2);
  await runtime.call('agent.send', [id, { text: 'process' }]);
  await woken;
  const { posts, messages } = await runtime.call('threads.get', [id]);
  assert.equal(posts.length, 1);
  assert.equal(posts[0].text, 'Halfway there: 50 of 100 files done.');
  assert.ok(posts[0].index > 0 && posts[0].index <= messages.length);
  assert.ok(log.some((e) => e.channel === 'agent:event' && e.payload.type === 'user-post' && e.payload.chatId === id));
  assert.equal(log.filter((e) => e.channel === 'notify').length, 2);
});

test('ask_user waits for an answer from the given options', async () => {
  const { runtime } = makeRuntime((params) => {
    if (lastToolResult(params)) return text('ok');
    if (lastUserText(params) === 'free') return toolCall('q2', 'ask_user', { question: 'What should the post say?' });
    if (lastUserText(params) === 'too many') return toolCall('q3', 'ask_user', { question: 'Pick', options: ['1', '2', '3', '4', '5', '6', '7'] });
    return toolCall('q1', 'ask_user', { question: 'Which city?', options: ['Lisbon', 'Porto', 'Porto'] });
  });
  const id = primaryId(runtime);
  const log = events(runtime);
  const asked = nextEvent(runtime, (e) => e.channel === 'question:request');
  const turn = send(runtime, id, 'plan a trip');
  const { payload } = await asked;
  assert.deepEqual({ ...payload, id: undefined }, { id: undefined, chatId: id, agentId: id, toolUseId: 'q1', question: 'Which city?', options: ['Lisbon', 'Porto'], allowText: false });
  assert.equal((await runtime.call('state.get')).questions.length, 1);
  assert.ok(log.some((e) => e.channel === 'notify' && e.payload.kind === 'question'));
  await assert.rejects(runtime.call('questions.respond', [payload.id, 'Madrid']), /Pick one of the options/);
  await runtime.call('questions.respond', [payload.id, 'Porto']);
  assert.equal(toolResults(await turn).at(-1).content, 'The user answered: Porto');
  await assert.rejects(runtime.call('questions.respond', [payload.id, 'Porto']), /already answered/);

  const free = nextEvent(runtime, (e) => e.channel === 'question:request');
  const freeTurn = send(runtime, id, 'free');
  const freeQ = (await free).payload;
  assert.equal(freeQ.allowText, true);
  await runtime.call('questions.respond', [freeQ.id, 'Something short and sweet']);
  assert.equal(toolResults(await freeTurn).at(-1).content, 'The user answered: Something short and sweet');

  const stopQ = nextEvent(runtime, (e) => e.channel === 'question:request');
  const stopTurn = send(runtime, id, 'stop me');
  await stopQ;
  await runtime.call('agent.stop', [id]);
  const stopped = toolResults(await stopTurn).at(-1);
  assert.equal(stopped.is_error, true);
  assert.match(stopped.content, /didn't answer/);

  const tooMany = toolResults(await send(runtime, id, 'too many')).at(-1);
  assert.match(tooMany.content, /INVALID_INPUT.*at most 6/);
});

test('web search and fetch are declared per model, and a paused turn is resumed', async () => {
  const opus = toolDefinitions({ toolsVersion: TOOLS_VERSION }, { model: 'claude-opus-5-5' });
  assert.deepEqual(opus.filter((t) => t.name?.startsWith('web_')).map((t) => t.type), ['web_search_20260209', 'web_fetch_20260209']);
  const haiku = toolDefinitions({ toolsVersion: TOOLS_VERSION }, { model: 'claude-haiku-5-5' });
  assert.deepEqual(haiku.filter((t) => t.name?.startsWith('web_')).map((t) => t.type), ['web_search_20250305', 'web_fetch_20250910']);

  const search = [
    { type: 'server_tool_use', id: 'srvtoolu_1', name: 'web_search', input: { query: 'lisbon weather' } },
    { type: 'web_search_tool_result', tool_use_id: 'srvtoolu_1', content: [{ type: 'web_search_result', url: 'https://weather.example/lisbon', title: 'Lisbon weather', encrypted_content: 'abc', page_age: null }] },
  ];
  const { runtime, client } = makeRuntime((params, i) => {
    if (i === 0) return { role: 'assistant', model: 'claude-haiku-5-5', stop_reason: 'pause_turn', content: search, usage: { input_tokens: 50, output_tokens: 5 } };
    return text('It is sunny in Lisbon.');
  });
  const id = primaryId(runtime);
  await runtime.call('agents.update', [id, { model: 'claude-haiku-5-5' }]);
  const thread = await send(runtime, id, 'weather in lisbon?');
  assert.equal(client.requests[0].tools.find((t) => t.name === 'web_search').type, 'web_search_20250305');
  assert.deepEqual(client.requests[1].messages.at(-1), { role: 'assistant', content: search }, 'resumed with the paused turn last');
  assert.deepEqual(thread.messages.map((m) => m.role), ['user', 'assistant', 'assistant']);
  assert.equal(runtime.shell.calls.length, 0, 'nothing ran locally');
});

test('a task that was running when HopBot quit is reported as interrupted', async () => {
  const dir = freshDir('interrupted');
  const first = makeRuntime(() => text('ok'), { dir });
  const id = primaryId(first.runtime);
  const taskId = '11111111-2222-4333-8444-555555555555';
  fs.writeFileSync(path.join(dir, 'tasks.json'), JSON.stringify({ tasks: [{ id: taskId, agentId: id, workerId: id, workerName: 'HopBot', copy: true, title: 'Long build', task: 'x', status: 'running', createdAt: 1, depth: 1, inbox: [] }] }));
  const { runtime, client } = makeRuntime(() => text('ok'), { dir });
  assert.equal((await runtime.call('tasks.list', [id]))[0].status, 'interrupted');
  assert.equal(runtime.runs.size, 0, 'no turn starts by itself');
  await send(runtime, id, 'hi');
  const user = client.requests[0].messages.findLast((m) => m.role === 'user');
  assert.match(user.content[0].text, /^<task_result id="11111111-2222-4333-8444-555555555555" title="Long build" status="interrupted"/);
});

test('send_to_user hands files from the workspace to the user and refuses others', async () => {
  const { runtime } = makeRuntime((params) => {
    if (lastToolResult(params)) return text('ok');
    if (lastUserText(params) === 'leak') return toolCall('f2', 'send_to_user', { message: 'Here', files: ['/etc/passwd'] });
    return toolCall('f1', 'send_to_user', { message: 'The strategy PDF.', files: ['report.pdf'] });
  });
  const id = primaryId(runtime);
  const workspace = runtime.store.getSettings().workspace;
  fs.mkdirSync(workspace, { recursive: true });
  fs.writeFileSync(path.join(workspace, 'report.pdf'), '%PDF-1.7 hello');
  let thread = await send(runtime, id, 'give me the file');
  assert.match(toolResults(thread).at(-1).content, /They can preview and save this file from the chat:\n- .*report\.pdf \(14 B\)/);
  const info = await runtime.call('files.stat', [id, 'report.pdf']);
  assert.equal(info.mime, 'application/pdf');
  const chunk = await runtime.call('files.read', [id, 'report.pdf', 0]);
  assert.equal(Buffer.from(chunk.data, 'base64').toString(), '%PDF-1.7 hello');
  assert.equal(chunk.eof, true);

  thread = await send(runtime, id, 'leak');
  const refused = toolResults(thread).at(-1);
  assert.equal(refused.is_error, true);
  assert.match(refused.content, /outside the HopBot workspace/);
  await assert.rejects(runtime.call('files.read', [id, '/etc/passwd', 0]), /outside the HopBot workspace/);
});
