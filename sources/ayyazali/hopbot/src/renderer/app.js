// HopBot main window: agent sidebar, each agent's single conversation thread,
// composer, approvals, agent details panel, dialogs and settings. The agents shown
// belong to the active computer (This Mac or a server; see computers-ui.js).
import { initComputers } from './computers-ui.js';
import { initAttachments } from './attachments-ui.js';
import { initConnectors } from './connectors-ui.js';
import { initDictation } from './dictation-ui.js';
import { fileList } from './files-ui.js';
import { openViewer } from './file-viewer.js';
import { renderLibrary } from './library-ui.js';
import { modelChooser } from './models-ui.js';
import { parseAttachmentsNote } from './attachments-note.js';
import { initScreenView } from './screen-view.js';
import { DEVICE, ICONS, agentColor, avatar, describeToolUse, el, hopDots, liveLabel, markdown, resultImage, resultText, svg } from './render.js';

const api = window.hopbot;
const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const SUMMARY_MARKER = '<conversation_summary>';

/** Which provider runs a model id: "openai:…" and "openrouter:…", else Anthropic. */
const providerOf = (model) => (/^(openai|openrouter|custom):/.exec(model ?? '')?.[1] ?? 'anthropic');
// Models picked from OpenAI or OpenRouter join the known list (for their names in the app).
const modelMenus = { setModels: (models) => { state.models = models; } };

const state = {
  host: null, // { kind: 'mac'|'server', name, computerTools }
  computerId: null, // the active computer's id ('local' for this one)
  agents: [],
  sections: [],
  shapes: [],
  colors: {},
  threads: new Map(), // agentId -> summary { unread, preview, updatedAt }
  agentId: null, // selected agent
  thread: null, // the selected agent's full thread
  running: new Set(), // agentIds
  live: new Map(), // agentId -> streaming blocks
  turnStarted: new Map(), // agentId -> when its running turn started
  activity: new Map(), // agentId -> what its running tool is doing, for the status line
  avatarFlash: new Map(), // agentId -> { state: 'done' | 'error', until }, shown briefly after a turn
  turnFailed: new Set(), // agentIds whose running turn reported an error
  compacting: new Set(),
  approvals: new Map(),
  questions: new Map(), // ask_user questions waiting for an answer
  tasks: new Map(), // the open agent's background tasks by id
  settings: null,
  uploadLimits: null, // the active computer's attachment limits (null: an older server)
  apiKeySource: null,
  apiKeys: {}, // provider -> 'saved' | 'environment' | null
  providers: {}, // provider -> { label, keyUrl, … }
  models: [],
  detailsOpen: false,
  detailsTab: 'details',
  unsectionedCollapsed: false,
  connection: { state: 'online' },
};

const toolCards = new Map(); // tool_use id -> card parts for the open thread

const agentById = (id) => state.agents.find((a) => a.id === id);
const currentAgent = () => agentById(state.agentId) ?? state.agents[0];

// --- conversation rendering --------------------------------------------------------

const convo = $('conversation');
let committed;
let liveNode;

function resetConversation() {
  toolCards.clear();
  convo.replaceChildren();
  committed = el('div', { class: 'turn' });
  liveNode = el('div', { class: 'turn' });
  convo.append(committed, liveNode);
}

function scrollToBottom(force = false) {
  const nearBottom = convo.scrollHeight - convo.scrollTop - convo.clientHeight < 160;
  if (force || nearBottom) convo.scrollTop = convo.scrollHeight;
}

function renderEmpty() {
  const agent = currentAgent();
  if (!agent) return;
  const onServer = state.host?.kind === 'server';
  const suggestions = agent.primary
    ? [
        ['Create an agent', 'Create a new agent called Ledger that helps me track my monthly spending.'],
        onServer ? ['Check the server', 'How much disk space and memory does this server have?'] : ['Tidy my Downloads', 'Sort the files in ~/Downloads into folders by type.'],
        ['Remember me', 'Remember that I prefer short answers and metric units.'],
        onServer ? ['Set up a project', 'Create a folder for my blog drafts and a README explaining it.'] : [`Check my ${DEVICE}`, 'How much disk space is left, and what is using the most?'],
      ]
    : [];
  committed.append(
    el('div', { class: 'empty' },
      el('div', { class: 'mark' }, avatar(agent.avatar, state.colors, 64)),
      el('h2', { text: agent.primary ? 'What should we do?' : agent.name }),
      el('p', {
        text: agent.primary
          ? `HopBot can run commands, edit files, search the web, remember things, run routines on a schedule, create agents and hand them work${state.host?.computerTools ? ', and with computer use on, see your screen and use your apps' : ''}. ${state.host?.kind === 'server' ? 'On a server it just gets on with it.' : 'It asks you first only before anything risky.'}`
          : agent.role || 'This agent has its own instructions, memory and conversation.',
      }),
      suggestions.length
        ? el('div', { class: 'suggestions' },
            suggestions.map(([title, prompt]) =>
              el('button', { class: 'suggestion', onclick: () => { $('input').value = prompt; autosize(); $('input').focus(); } }, el('b', { text: title }), prompt),
            ),
          )
        : el('button', { class: 'btn', type: 'button', onclick: () => openDetails('details'), text: agent.instructions ? 'View instructions' : 'Add instructions' }),
    ),
  );
}

function renderThread() {
  resetConversation();
  const messages = state.thread?.messages ?? [];
  const posts = [...(state.thread?.posts ?? [])].sort((a, b) => a.index - b.index);
  if (messages.length === 0 && posts.length === 0) renderEmpty();
  turn = null;
  work = null;
  messages.forEach((message, i) => {
    while (posts.length && posts[0].index <= i) committed.append(postCard(posts.shift()));
    appendMessage(message, i);
  });
  if (turn && state.running.has(state.agentId)) {
    turn.running = true;
    turn.startedAt = state.turnStarted.get(state.agentId) ?? turn.startedAt;
    turn.endedAt = null;
    for (const group of turn.groups) updateWorkLabel(group);
  }
  for (const post of posts) committed.append(postCard(post));
  renderLive();
  renderPendingApprovals();
  renderPendingQuestions();
  refreshTaskCards();
  renderContextMeter();
  scrollToBottom(true);
}

function textOf(message) {
  const blocks = typeof message.content === 'string' ? [{ type: 'text', text: message.content }] : message.content ?? [];
  return blocks.filter((b) => b.type === 'text').map((b) => b.text).join('\n');
}

/** A role:"system" note (profile or date change) as a small centered pill. */
function systemPill(message) {
  const text = typeof message.content === 'string' ? message.content : textOf(message);
  const labels = [];
  if (text.includes('<profile_update>')) labels.push('Profile updated');
  const task = text.match(/^Background task "([^"]*)" \([^)]*\) is (\w+)/);
  if (task) labels.push(task[2] === 'done' ? `Task “${task[1]}” reported back` : `Task “${task[1]}” ${task[2]}`);
  const date = text.match(/Today is now (\d{4}-\d{2}-\d{2})/);
  if (date) labels.push(new Date(`${date[1]}T12:00:00`).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' }));
  return el('div', { class: 'event-pill', title: text.slice(0, 600) }, svg(ICONS.info), el('span', { text: labels.join(' · ') || 'Note' }));
}

function summaryDivider(text) {
  const summary = text.split(SUMMARY_MARKER)[1]?.split('</conversation_summary>')[0]?.trim() ?? '';
  const body = el('div', { class: 'summary-body', hidden: true }, markdown(summary));
  return el('div', { class: 'summary-divider' },
    el('button', { class: 'event-pill', type: 'button', onclick: () => { body.hidden = !body.hidden; } }, svg(ICONS.layers), el('span', { text: 'Earlier messages were summarized · show summary' })),
    body,
  );
}

function agentMessageBubble(text) {
  const from = text.match(/<agent_message from="([^"]*)">/)?.[1] ?? 'another agent';
  const body = text.split(/<agent_message from="[^"]*">\n?/)[1]?.split('\n</agent_message>')[0] ?? text;
  const sender = state.agents.find((a) => a.name === from);
  return el('div', { class: 'msg-agent' },
    el('div', { class: 'agent-from' }, sender ? avatar(sender.avatar, state.colors, 18) : null, el('span', { text: `Message from ${from}` })),
    el('div', { class: 'bubble' }, markdown(body)),
  );
}

/** Text blocks HopBot adds to a thread (summaries, routine runs, task results, agent messages) get their own look. */
function specialBlock(text) {
  if (text.startsWith(SUMMARY_MARKER)) return summaryDivider(text);
  if (text.startsWith('<agent_message ')) return agentMessageBubble(text);
  if (text.startsWith('<routine ')) return routinePill(text);
  if (text.startsWith('<task_result ')) return taskResultCard(text);
  if (text.startsWith('<background_task ') || text.startsWith('<task_message ')) return taskRequestBubble(text);
  return null;
}

function appendMessage(message, index = null) {
  if (!message) return;
  if (message.role === 'system') {
    committed.append(systemPill(message));
    return;
  }
  if (message.role === 'user') {
    const blocks = typeof message.content === 'string' ? [{ type: 'text', text: message.content }] : message.content;
    for (const r of blocks.filter((b) => b.type === 'tool_result')) setToolResult(r.tool_use_id, r.content, r.is_error);
    // A summary isn't a new request: one can even land in the middle of a long turn.
    const isSummary = blocks.some((b) => b.type === 'text' && b.text?.startsWith(SUMMARY_MARKER));
    if (!isSummary && blocks.some((b) => b.type !== 'tool_result')) startTurn(index);
    let plain = [];
    const flush = () => {
      if (plain.length) {
        // Pictures sit above the text; a picture-only message has no bubble.
        const images = plain.filter((b) => b.type === 'image');
        const texts = plain.filter((b) => b.type === 'text');
        committed.append(
          el('div', { class: 'msg-user' },
            images.length ? el('div', { class: `user-images${images.length > 1 ? ' grid' : ''}` }, ...images.map((b) => el('img', { src: `data:${b.source.media_type};base64,${b.source.data}`, alt: 'Attached image', onclick: (e) => e.currentTarget.classList.toggle('zoomed') }))) : null,
            texts.length ? el('div', { class: 'bubble' }, texts.map((b) => b.text).join('\n')) : null,
          ),
        );
      }
      plain = [];
    };
    for (const block of blocks) {
      if (block.type === 'image') plain.push(block);
      // PDFs the model reads directly are also listed in the <attachments> note, which shows them.
      if (block.type !== 'text') continue;
      const attached = parseAttachmentsNote(block.text);
      if (attached) {
        flush();
        committed.append(el('div', { class: 'msg-user' }, fileList(state.agentId, attached.map((f) => f.path)) ?? ''));
        continue;
      }
      const special = specialBlock(block.text);
      if (special) {
        flush();
        committed.append(special);
      } else {
        plain.push(block);
      }
    }
    flush();
    return;
  }
  appendAssistant(message);
}

// --- turns and work groups ------------------------------------------------------------------
//
// The transcript shows what the user needs and keeps the agent's
// working steps out of the way: each turn's commands, file reads, searches,
// memory updates and interim notes go into a collapsed "Worked for 1m 12s · 9
// steps" group. Messages for the user (send_to_user, with files), questions,
// approvals, agent and routine changes, agent messages, background tasks and the
// final answer stay in the conversation. A text block is an interim note when its
// message also calls a working tool; the message that ends the turn is the answer.

// Tool calls the user sees in the conversation itself; every other tool is a working step.
const VISIBLE_TOOLS = new Set(['send_to_user', 'ask_user', 'start_task', 'message_agent', 'create_agent', 'update_agent', 'create_routine', 'update_routine', 'delete_routine']);
const isWorkStep = (block) => block.type === 'server_tool_use' || !VISIBLE_TOOLS.has(block.name);

let turn = null; // { startedAt, endedAt, running, groups }
let work = null; // the work group steps are going into

function startTurn(index) {
  const timing = index === null ? null : state.thread?.turnTimes?.find((t) => t.start === index);
  turn = { startedAt: timing?.startedAt ?? null, endedAt: timing?.endedAt ?? null, running: false, groups: [] };
  work = null;
}

/** The current turn's work group, or a new one when something visible came after it. */
function workGroup() {
  turn ??= { startedAt: null, endedAt: null, running: false, groups: [] };
  if (work && work.turn === turn && committed.lastElementChild === work.node) return work;
  const label = el('span', { class: 'work-label' });
  const body = el('div', { class: 'work-steps' });
  const node = el('div', { class: 'work collapsed' },
    el('button', { class: 'work-head', type: 'button', onclick: () => node.classList.toggle('collapsed') }, svg(ICONS.chevron), label),
    body,
  );
  committed.append(node);
  work = { node, label, body, turn, steps: 0, failed: 0, denied: 0 };
  turn.groups.push(work);
  updateWorkLabel(work);
  return work;
}

function formatDuration(ms) {
  const s = Math.max(1, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

function updateWorkLabel(group) {
  const t = group.turn;
  const steps = `${group.steps} step${group.steps === 1 ? '' : 's'}`;
  const last = t.groups.at(-1) === group;
  const parts = [t.running ? `Working · ${steps}` : last && t.startedAt && t.endedAt ? `Worked for ${formatDuration(t.endedAt - t.startedAt)} · ${steps}` : steps];
  if (group.failed) parts.push(`${group.failed} failed`);
  if (group.denied) parts.push(`${group.denied} denied`);
  group.label.textContent = parts.join(' · ');
  group.node.classList.toggle('has-failed', group.failed > 0);
}

function finishTurn() {
  if (!turn) return;
  turn.running = false;
  turn.endedAt ??= Date.now();
  for (const group of turn.groups) updateWorkLabel(group);
}

function appendAssistant(message) {
  const blocks = message.content ?? [];
  const interim = blocks.some((b) => (b.type === 'tool_use' || b.type === 'server_tool_use') && isWorkStep(b));
  let out = null;
  const visible = () => {
    if (!out || committed.lastElementChild !== out) {
      out = el('div', { class: 'msg-assistant' });
      committed.append(out);
    }
    return out;
  };
  for (const block of blocks) {
    if (block.type === 'text' && block.text) {
      if (interim) workGroup().body.append(el('div', { class: 'work-note' }, markdown(block.text)));
      else visible().append(markdown(block.text));
    } else if (block.type === 'thinking' && block.thinking?.trim()) {
      // Thinking summaries are part of the work; with no steps in the turn there's nowhere to put them.
      const group = interim ? workGroup() : turn?.groups.at(-1);
      group?.body.append(el('div', { class: 'note-update', text: block.thinking.trim() }));
    } else if (block.type === 'tool_use' || block.type === 'server_tool_use') {
      if (!isWorkStep(block)) {
        visible().append(createToolCard(block));
        continue;
      }
      const group = workGroup();
      group.body.append(createToolCard(block));
      toolCards.get(block.id).group = group;
      group.steps += 1;
      updateWorkLabel(group);
    } else if (block.type?.endsWith('_tool_result') && block.tool_use_id) {
      setServerResult(block);
    } else if (block.type === 'fallback') {
      visible().append(el('div', { class: 'fallback-note', text: `Continued on ${block.to?.model ?? 'another model'}.` }));
    }
  }
}

/** The attributes of the opening tag of a HopBot block, e.g. <routine name="…">. */
function tagAttrs(text) {
  const head = text.slice(0, text.indexOf('>') + 1);
  const attrs = {};
  for (const [, key, value] of head.matchAll(/(\w+)="([^"]*)"/g)) attrs[key] = value.replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  return attrs;
}

function tagBody(text, tag) {
  return text.split('\n').slice(1).join('\n').split(`</${tag}>`)[0].trim();
}

/** A routine run: a centered pill; click to see the routine's prompt. */
function routinePill(text) {
  const { name, trigger } = tagAttrs(text);
  const body = el('div', { class: 'summary-body', hidden: true }, markdown(tagBody(text, 'routine')));
  return el('div', { class: 'summary-divider' },
    el('button', { class: 'event-pill routine-run', type: 'button', onclick: () => { body.hidden = !body.hidden; } },
      svg(ICONS.clock), el('span', { text: `Routine ${name ?? ''} ran${trigger === 'webhook' ? ' (webhook)' : ''}` })),
    body,
  );
}

/** A background task's report, delivered into the thread that started it. */
function taskResultCard(text) {
  const { title, status } = tagAttrs(text);
  const words = { done: 'finished', error: 'failed', stopped: 'was stopped', interrupted: 'was interrupted' };
  const body = el('div', { class: 'tool-body' }, el('div', { class: 'prose-small' }, markdown(tagBody(text, 'task_result'))));
  const card = el('div', { class: `tool task-result${status === 'done' ? '' : ' collapsed'}` },
    el('button', { class: 'tool-head', type: 'button', onclick: () => card.classList.toggle('collapsed') },
      svg(ICONS.branch), el('span', { class: 'label' }, el('b', { text: `Background task ${words[status] ?? status}` }), title ?? ''),
    ),
    body,
  );
  return card;
}

/** A task another agent handed to this one (or a follow-up to it). */
function taskRequestBubble(text) {
  const followUp = text.startsWith('<task_message ');
  const { from, title } = tagAttrs(text);
  const sender = state.agents.find((a) => a.name === from);
  const label = followUp ? 'Follow-up on a background task' : `Background task from ${from ?? 'another agent'}${title ? `: ${title}` : ''}`;
  return el('div', { class: 'msg-agent' },
    el('div', { class: 'agent-from' }, sender ? avatar(sender.avatar, state.colors, 18) : svg(ICONS.branch), el('span', { text: label })),
    el('div', { class: 'bubble' }, markdown(tagBody(text, followUp ? 'task_message' : 'background_task'))),
  );
}

/** A send_to_user message posted by one of the agent's background copies. */
function postCard(post) {
  return el('div', { class: 'user-post' },
    el('div', { class: 'post-head' }, svg(ICONS.bell), el('span', { text: post.title ? `${post.title} · from a background task` : 'From a background task' })),
    markdown(post.text),
    fileList(state.agentId, post.files) ?? '',
  );
}

function createToolCard(block) {
  const info = describeToolUse(block);
  const status = el('span', { class: 'status' });
  const body = el('div', { class: 'tool-body' });
  if (info.pill) return createAgentPill(block, info, status, body);
  if (block.name === 'send_to_user') return createUserMessageCard(block, status);
  if (block.name === 'ask_user') return createQuestionCard(block, status);
  const head = el('button', { class: 'tool-head', type: 'button', onclick: () => card.classList.toggle('collapsed') },
    svg(info.icon),
    el('span', { class: 'label' }, el('b', { text: info.verb }), info.code ? el('code', { text: info.label }) : info.label),
    status,
  );
  const card = el('div', { class: 'tool collapsed' }, head, body);
  if (block.name === 'bash' && block.input?.command?.includes('\n')) {
    body.append(el('pre', { class: 'cmd', text: block.input.command }));
  }
  if ((block.name === 'message_agent' || block.name === 'message_task') && block.input?.message) {
    body.append(el('div', { class: 'cmd prose-small' }, markdown(block.input.message)));
  }
  if (block.name === 'start_task' && block.input?.task) {
    body.append(el('div', { class: 'cmd prose-small' }, markdown(block.input.task)));
  }
  if (block.type === 'server_tool_use') card.classList.add('web');
  const parts = { card, status, body, block, approval: null };
  if (block.name === 'start_task') {
    parts.taskBar = el('div', { class: 'task-bar', hidden: true });
    card.append(parts.taskBar);
  }
  toolCards.set(block.id, parts);
  return card;
}

/** send_to_user: the message itself, shown as a highlighted note to the user. */
function createUserMessageCard(block, status) {
  const input = block.input ?? {};
  const card = el('div', { class: 'user-post' },
    el('div', { class: 'post-head' }, svg(ICONS.bell), el('span', { text: input.title || (input.files?.length ? (input.files.length === 1 ? 'A file for you' : 'Files for you') : 'Message for you') }), status),
    markdown(input.message ?? ''),
    fileList(state.agentId, input.files) ?? '',
  );
  toolCards.set(block.id, { card, status, body: card, block, approval: null });
  return card;
}

/** ask_user: the question with answer buttons and/or a text box while it waits; the answer after. */
function createQuestionCard(block, status) {
  const input = block.input ?? {};
  const controls = el('div', { class: 'question-controls', hidden: true });
  const answer = el('div', { class: 'question-answer', hidden: true });
  const card = el('div', { class: 'question-card' },
    el('div', { class: 'post-head' }, svg(ICONS.question), el('span', { text: 'Question' }), status),
    el('div', { class: 'question-text', text: input.question ?? '' }),
    controls,
    answer,
  );
  toolCards.set(block.id, { card, status, body: card, block, approval: null, controls, answer });
  return card;
}

/** Shows answer controls for a pending question, inside its card or as a standalone card (background copies). */
function renderQuestion(request) {
  if ((request.agentId ?? request.chatId) !== state.agentId) return;
  let parts = toolCards.get(request.toolUseId);
  if (!parts) {
    if (committed.querySelector(`[data-question="${request.id}"]`)) return;
    const card = createQuestionCard({ id: request.toolUseId, name: 'ask_user', input: { question: request.question } }, el('span', { class: 'status' }));
    card.dataset.question = request.id;
    card.querySelector('.post-head span').textContent = 'Question from a background task';
    committed.append(card);
    parts = toolCards.get(request.toolUseId);
  }
  const respond = async (value) => {
    try {
      await api.questions.respond(request.id, value);
    } catch (error) {
      notice('error', cleanError(error));
    }
  };
  const buttons = request.options.map((option) => el('button', { class: 'btn', type: 'button', onclick: () => respond(option), text: option }));
  const field = request.allowText ? el('input', { type: 'text', maxlength: '2000', placeholder: request.options.length ? 'Or type an answer…' : 'Type your answer…' }) : null;
  const form = field
    ? el('form', { class: 'question-form', onsubmit: (e) => { e.preventDefault(); if (field.value.trim()) respond(field.value.trim()); } },
        field, el('button', { class: 'btn primary', type: 'submit', text: 'Answer' }))
    : null;
  parts.controls.replaceChildren(...buttons, ...(form ? [form] : []));
  parts.controls.hidden = false;
  setToolStatus(request.toolUseId, 'waiting');
  parts.status.textContent = 'Waiting for you';
  scrollToBottom(true);
}

function clearQuestion({ id, answer }) {
  const request = state.questions.get(id);
  state.questions.delete(id);
  const parts = request && toolCards.get(request.toolUseId);
  if (!parts) return;
  parts.controls.hidden = true;
  if (answer) {
    parts.answer.textContent = `You answered: ${answer}`;
    parts.answer.hidden = false;
  }
}

function renderPendingQuestions() {
  for (const request of state.questions.values()) renderQuestion(request);
}

/** web_search / web_fetch results: a short list of what was found or read. */
function setServerResult(block) {
  const parts = toolCards.get(block.tool_use_id);
  if (!parts) return;
  const content = block.content;
  parts.body.querySelectorAll('.result').forEach((n) => n.remove());
  if (content && !Array.isArray(content) && /error/.test(content.type ?? '')) {
    setToolStatus(block.tool_use_id, 'error');
    parts.body.append(el('pre', { class: 'result', text: `Failed: ${content.error_code ?? 'error'}` }));
    return;
  }
  setToolStatus(block.tool_use_id, 'done');
  if (block.type === 'web_search_tool_result' && Array.isArray(content)) {
    parts.status.textContent = `${content.length} result${content.length === 1 ? '' : 's'}`;
    parts.body.append(el('ul', { class: 'result web-results' }, content.filter((r) => r.url).map((r) => el('li', {}, link(r.url, r.title || r.url)))));
  } else if (block.type === 'web_fetch_tool_result' && content?.url) {
    parts.body.append(el('div', { class: 'result web-results' }, link(content.url, content.content?.title || content.url)));
  }
}

function link(url, label) {
  return el('a', { href: url, onclick: (e) => { e.preventDefault(); api.ui.openExternal(url); }, text: label });
}

/** create_agent / update_agent render as a centered pill in the transcript. */
function createAgentPill(block, info, status, body) {
  const input = block.input ?? {};
  const label = el('span', { class: 'pill-label', text: `${info.verb} ${info.label}` });
  const look = { shape: input.shape ?? agentByName(input.name ?? input.agent)?.avatar?.shape, color: input.color ?? agentByName(input.name ?? input.agent)?.avatar?.color };
  const routine = block.name.endsWith('_routine');
  const pill = el('button', {
    class: 'pill', type: 'button',
    onclick: () => {
      const target = routine ? null : agentByName(input.name ?? input.agent);
      if (target) selectAgent(target.id);
      else if (routine && card.classList.contains('done')) openDetails('details');
      else card.classList.toggle('collapsed');
    },
  }, routine ? svg(ICONS.clock) : avatar(look, state.colors, 18), label, status);
  const card = el('div', { class: 'tool pill-card collapsed' }, pill, body);
  toolCards.set(block.id, { card, status, body, block, approval: null, pillLabel: label, pill: info });
  return card;
}

function agentByName(name) {
  if (!name) return null;
  const needle = String(name).toLowerCase();
  return state.agents.find((a) => a.id === name || a.name.toLowerCase() === needle) ?? null;
}

function setToolStatus(id, value) {
  const parts = toolCards.get(id);
  if (!parts) return;
  const waitsForReply = parts.block.name === 'message_agent' && !parts.block.input?.async;
  const labels = { waiting: 'Waiting', running: waitsForReply ? 'Waiting for reply' : 'Running', done: '', error: 'Failed', denied: 'Denied', skipped: 'Skipped' };
  parts.status.className = `status ${value}`;
  parts.status.textContent = labels[value] ?? '';
}

function setToolResult(id, content, isError) {
  const parts = toolCards.get(id);
  if (!parts) return;
  const text = resultText(content);
  const image = resultImage(content);
  const isDenied = isError && /denied/i.test(text);
  setToolStatus(id, isError ? (isDenied ? 'denied' : 'error') : 'done');
  if (parts.group && isError) {
    if (isDenied) parts.group.denied += 1;
    else parts.group.failed += 1;
    updateWorkLabel(parts.group);
  }
  if (parts.pill && !isError) {
    const past = { create_agent: 'Created agent', update_agent: 'Updated agent', create_routine: 'Created routine', update_routine: 'Updated routine', delete_routine: 'Deleted routine' }[parts.block.name];
    parts.pillLabel.textContent = `${past} ${parts.pill.label}`;
    parts.card.classList.add('done');
    return;
  }
  if (parts.block.name === 'send_to_user') return;
  if (parts.block.name === 'ask_user') {
    const answered = text.match(/^The user answered: ([\s\S]*)$/)?.[1];
    parts.controls.hidden = true;
    parts.answer.textContent = answered ? `You answered: ${answered}` : text;
    parts.answer.hidden = false;
    return;
  }
  if (parts.block.name === 'start_task' && !isError) {
    parts.taskId = text.match(/task ([0-9a-f-]{36})/)?.[1] ?? null;
    updateTaskCard(parts);
    return;
  }
  parts.body.querySelectorAll('.result').forEach((n) => n.remove());
  if (image) parts.body.append(el('img', { class: 'result', src: image, alt: 'Screenshot' }));
  else if (parts.block.name === 'message_agent' && text && !isError) parts.body.append(el('div', { class: 'result prose-small' }, markdown(text)));
  else if (text && text !== 'OK') parts.body.append(el('pre', { class: 'result', text }));
  if ((isError && !parts.group) || parts.block.name === 'message_agent') parts.card.classList.remove('collapsed');
}

// --- background tasks ------------------------------------------------------------------

const TASK_STATUS = { running: 'Running', done: 'Done', error: 'Failed', stopped: 'Stopped', interrupted: 'Interrupted' };

/** A start_task card shows its task's live status, with Stop while it runs. */
function updateTaskCard(parts) {
  const task = parts.taskId && state.tasks.get(parts.taskId);
  if (!task) {
    setToolStatus(parts.block.id, 'done');
    return;
  }
  parts.status.className = `status ${task.status === 'running' ? 'running' : task.status === 'done' ? 'done' : 'error'}`;
  parts.status.textContent = TASK_STATUS[task.status] ?? task.status;
  const where = task.copy ? 'In a copy of this agent' : `With ${task.workerName}`;
  parts.taskBar.replaceChildren(...[
    el('span', { text: task.status === 'running' ? `${where} · started ${timeAgo(task.createdAt)}` : `${where} · ${TASK_STATUS[task.status]?.toLowerCase() ?? task.status} ${timeAgo(task.finishedAt)}` }),
    task.status === 'running' ? el('button', { class: 'btn small danger', type: 'button', onclick: () => api.tasks.stop(task.id), text: 'Stop' }) : null,
  ].filter(Boolean));
  parts.taskBar.hidden = false;
}

function refreshTaskCards() {
  for (const parts of toolCards.values()) if (parts.block.name === 'start_task' && parts.taskId) updateTaskCard(parts);
}

async function loadTasks(agentId = state.agentId) {
  if (!agentId) return;
  const list = await api.tasks.list(agentId);
  if (agentId !== state.agentId) return;
  state.tasks = new Map(list.map((t) => [t.id, t]));
  refreshTaskCards();
}

function timeAgo(ms) {
  if (!ms) return '';
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ms).toLocaleDateString();
}

/**
 * The bottom of a running turn: the answer as it streams in, or one status line
 * ("Running a command · 12s") while the agent works. Interim text that turns out
 * to come before a tool call moves into the work group when its message is done.
 */
function renderLive() {
  liveNode.replaceChildren();
  const id = state.agentId;
  if (!id || !state.running.has(id)) return;
  const wrap = el('div', { class: 'msg-assistant' });
  if (state.compacting.has(id)) {
    wrap.append(statusLine('Summarizing earlier messages so the conversation can keep going'));
    liveNode.append(wrap);
    return;
  }
  const blocks = (state.live.get(id) ?? []).filter(Boolean);
  const last = blocks.at(-1);
  if (last?.type === 'text' && last.text) {
    for (const block of blocks) if (block.type === 'text' && block.text) wrap.append(markdown(block.text));
    wrap.lastChild.classList.add('cursor');
  } else {
    let label = state.activity.get(id) ?? 'Working';
    if (last?.type === 'thinking') label = lastLine(last.text) || 'Thinking';
    else if (last?.type === 'tool_use' || last?.type === 'server_tool_use') label = liveLabel(last);
    wrap.append(statusLine(label));
  }
  liveNode.append(wrap);
}

function lastLine(text) {
  const lines = (text ?? '').split('\n').map((l) => l.trim().replace(/^[#*_\s]+|[*_]+$/g, '')).filter(Boolean);
  const line = lines.at(-1) ?? '';
  return line.length > 90 ? `${line.slice(0, 89)}…` : line;
}

// The status line re-renders on every streamed token; reusing its avatar keeps the animation smooth.
let liveAvatarCache = null;
function liveAvatar() {
  const agent = currentAgent();
  if (!agent) return null;
  const key = `${agent.id}:${agent.avatar?.shape}:${agent.avatar?.color}`;
  if (liveAvatarCache?.key !== key) liveAvatarCache = { key, node: avatar(agent.avatar, state.colors, 20, { agent: agent.id }) };
  return liveAvatarCache.node;
}

function statusLine(label) {
  const started = state.turnStarted.get(state.agentId);
  const agent = currentAgent();
  return el('div', { class: 'working' }, liveAvatar() ?? el('i'), hopDots(agentColor(agent?.avatar, state.colors)), el('span', { class: 'working-label', text: label }),
    started ? el('span', { class: 'working-time', text: `· ${formatDuration(Date.now() - started)}` }) : null);
}

// Keeps the status line's timer current.
setInterval(() => {
  const node = liveNode?.querySelector('.working-time');
  const started = state.turnStarted.get(state.agentId);
  if (node && started) node.textContent = `· ${formatDuration(Date.now() - started)}`;
}, 1000);

let liveFrame = 0;
function scheduleLive() {
  if (liveFrame) return;
  liveFrame = requestAnimationFrame(() => {
    liveFrame = 0;
    renderLive();
    scrollToBottom();
  });
}

function notice(kind, text) {
  committed.append(el('div', { class: kind === 'error' ? 'error-card' : 'info-card', text }));
  scrollToBottom(true);
}

function renderContextMeter() {
  const meter = $('context-meter');
  const tokens = state.thread?.contextTokens ?? 0;
  meter.hidden = tokens < 1000;
  meter.textContent = `${Math.round(tokens / 1000)}k context`;
  meter.title = 'How much of the conversation the agent is reading each turn. At about 150k tokens, older messages are summarized automatically.';
}

// --- approvals ------------------------------------------------------------------------

const ownerOf = (request) => request.agentId ?? request.chatId;

function renderApproval(request) {
  if (ownerOf(request) !== state.agentId) {
    renderOtherApprovals();
    return;
  }
  const parts = request.taskId ? null : toolCards.get(request.toolUseId);
  const respond = (decision) => api.approvals.respond(request.id, decision);
  const scope = { shell: 'commands', write: 'file edits', computer: 'computer actions', agent: 'agent changes', routine: 'routine changes', connector: 'app actions' }[request.kind];
  const task = request.taskId ? state.tasks.get(request.taskId) : null;
  const question = request.kind === 'shell' ? `Run this command?${request.risk ? ` It ${request.risk}.` : ''}` : `${request.title}?`;
  const bar = el('div', { class: 'approval' },
    el('span', { text: request.taskId ? `Background task${task ? ` “${task.title}”` : ''}: ${question}` : question }),
    el('button', { class: 'btn danger', type: 'button', onclick: () => respond('deny'), text: 'Deny' }),
    el('button', { class: 'btn', type: 'button', onclick: () => respond('chat'), text: `Allow all ${scope} for now` }),
    el('button', { class: 'btn primary', type: 'button', onclick: () => respond('once'), text: 'Allow' }),
  );
  if (parts) {
    if (request.detail && !parts.body.querySelector('.cmd')) parts.body.prepend(el('pre', { class: 'cmd', text: request.detail }));
    parts.card.classList.remove('collapsed');
    parts.card.closest('.work')?.classList.remove('collapsed');
    parts.approval?.remove();
    parts.approval = bar;
    parts.card.append(bar);
    bar.querySelector('.btn.primary').focus({ preventScroll: true });
  } else {
    committed.append(el('div', { class: 'tool', 'data-approval': request.id }, el('div', { class: 'tool-body' }, el('pre', { class: 'cmd', text: request.detail || request.title })), bar));
  }
  scrollToBottom(true);
}

/** Another agent (e.g. one this agent messaged) is waiting for the user's OK. */
function renderOtherApprovals() {
  const others = [...state.approvals.values()].filter((r) => ownerOf(r) !== state.agentId);
  const banner = $('banner');
  if (banner.dataset.kind === 'approval' || !banner.dataset.kind) {
    if (others.length === 0) {
      if (banner.dataset.kind === 'approval') hideBanner();
      return;
    }
    const agent = agentById(ownerOf(others[0]));
    showBanner(`${agent?.name ?? 'Another agent'} needs your approval: ${others[0].title}`, 'Open', () => selectAgent(ownerOf(others[0])), 'approval');
  }
}

function renderPendingApprovals() {
  for (const request of state.approvals.values()) if (ownerOf(request) === state.agentId) renderApproval(request);
  renderOtherApprovals();
}

function clearApproval(id) {
  const request = state.approvals.get(id);
  state.approvals.delete(id);
  if (!request) return;
  const parts = toolCards.get(request.toolUseId);
  parts?.approval?.remove();
  if (parts) {
    parts.approval = null;
    if (parts.pill) parts.card.classList.add('collapsed');
  }
  committed?.querySelector(`[data-approval="${id}"]`)?.remove();
  renderOtherApprovals();
}

// --- sidebar --------------------------------------------------------------------------------

function agentActivity(agentId) {
  const summary = state.threads.get(agentId);
  return {
    unread: Boolean(summary?.unread) && agentId !== state.agentId,
    running: state.running.has(agentId),
    waiting: [...state.approvals.values(), ...state.questions.values()].some((r) => ownerOf(r) === agentId),
    preview: summary?.preview ?? '',
  };
}

function statusDot({ running, unread, waiting }, agent) {
  if (waiting) return el('i', { class: 'wait-dot', title: 'Waiting for you' });
  if (running) return hopDots(agentColor(agent?.avatar, state.colors), { small: true, title: 'Working' });
  if (unread) return el('i', { class: 'unread-dot', title: 'New reply' });
  return null;
}

function agentTile(agent) {
  const activity = agentActivity(agent.id);
  return el('button', {
    class: `agent-tile${agent.id === state.agentId ? ' active' : ''}`, type: 'button', title: agent.role ? `${agent.name} · ${agent.role}` : agent.name,
    onclick: () => selectAgent(agent.id),
    oncontextmenu: (e) => { e.preventDefault(); api.agents.showMenu(agent.id); },
  },
    el('span', { class: 'tile-avatar' }, avatar(agent.avatar, state.colors, 46, { agent: agent.id }), statusDot(activity, agent)),
    el('span', { class: 'tile-name', text: agent.name }),
    el('span', { class: 'tile-role', text: agent.role || ' ' }),
  );
}

function agentRow(agent) {
  const activity = agentActivity(agent.id);
  return el('div', {
    class: `agent-row${agent.id === state.agentId ? ' active' : ''}${activity.unread ? ' unread' : ''}`, role: 'button', tabindex: '0',
    onclick: () => selectAgent(agent.id),
    onkeydown: (e) => e.key === 'Enter' && selectAgent(agent.id),
    oncontextmenu: (e) => { e.preventDefault(); api.agents.showMenu(agent.id); },
  },
    avatar(agent.avatar, state.colors, 34, { agent: agent.id }),
    el('span', { class: 'row-text' },
      el('span', { class: 'row-title' }, el('b', { text: agent.name }), agent.role ? el('span', { class: 'role-tag', text: agent.role }) : null),
      el('span', { class: 'row-preview', text: activity.waiting ? 'Waiting for you' : activity.running ? 'Working…' : activity.preview || 'No messages yet' }),
    ),
    statusDot(activity, agent),
    el('button', { class: 'row-menu', type: 'button', title: 'Agent actions', onclick: (e) => { e.stopPropagation(); api.agents.showMenu(agent.id); } }, svg(ICONS.dots)),
  );
}

function sectionBlock({ id, name, collapsed, agents, implicit = false }) {
  const toggle = async () => {
    if (implicit) {
      state.unsectionedCollapsed = !state.unsectionedCollapsed;
      renderSidebar();
    } else {
      await api.sections.update(id, { collapsed: !collapsed });
    }
  };
  return el('section', { class: `side-section${collapsed ? ' collapsed' : ''}` },
    el('div', { class: 'section-head', oncontextmenu: (e) => { if (!implicit) { e.preventDefault(); api.sections.showMenu(id); } } },
      el('button', { class: 'section-toggle', type: 'button', onclick: toggle, 'aria-expanded': String(!collapsed) },
        svg(ICONS.chevron), el('span', { text: name }), el('span', { class: 'count', text: String(agents.length) }),
      ),
      implicit ? null : el('button', { class: 'row-menu', type: 'button', title: 'Section actions', onclick: () => api.sections.showMenu(id) }, svg(ICONS.dots)),
    ),
    collapsed ? null : el('div', { class: 'section-list' }, agents.length ? agents.map(agentRow) : el('div', { class: 'section-empty', text: 'Move agents here from their ••• menu' })),
  );
}

function renderSidebar() {
  screenView.refresh({ waiting: state.approvals.size + state.questions.size });
  const pinned = state.agents.filter((a) => a.pinned);
  $('pinned').replaceChildren(...pinned.map(agentTile));
  $('pinned').hidden = pinned.length === 0;
  const rest = state.agents.filter((a) => !a.pinned);
  const blocks = state.sections.map((s) => sectionBlock({ ...s, agents: rest.filter((a) => a.section === s.id) }));
  const loose = rest.filter((a) => !a.section || !state.sections.some((s) => s.id === a.section));
  if (loose.length) blocks.push(sectionBlock({ id: null, name: state.sections.length ? 'Other agents' : 'Agents', collapsed: state.unsectionedCollapsed, agents: loose, implicit: true }));
  $('sections').replaceChildren(...blocks);
}

// --- agents and threads -------------------------------------------------------------------------

function applyAgents(data) {
  Object.assign(state, { agents: data.agents, sections: data.sections, shapes: data.shapes, colors: data.colors });
  if (!agentById(state.agentId)) state.agentId = state.agents[0]?.id ?? null;
}

async function loadAgents() {
  applyAgents(await api.agents.list());
}

function applyThreads(list) {
  state.threads = new Map(list.map((t) => [t.agentId, t]));
}

async function refreshThreads() {
  applyThreads(await api.threads.list());
  renderSidebar();
}

async function selectAgent(agentId) {
  state.agentId = agentId;
  const [thread, tasks] = await Promise.all([api.threads.get(agentId), api.tasks.list(agentId)]);
  if (state.agentId !== agentId) return; // the user moved on while loading
  state.thread = thread;
  state.tasks = new Map(tasks.map((t) => [t.id, t]));
  renderHeader();
  renderSidebar();
  renderComposer();
  renderThread();
  markReadIfVisible();
  if (state.detailsOpen) renderDetails();
  $('input').focus();
}

function markReadIfVisible() {
  const summary = state.threads.get(state.agentId);
  if (summary?.unread && document.hasFocus()) {
    summary.unread = false;
    api.threads.markRead(state.agentId);
    renderSidebar();
  }
}

function renderHeader() {
  const agent = currentAgent();
  const head = $('agent-head');
  head.replaceChildren();
  if (agent) {
    head.append(
      avatar(agent.avatar, state.colors, 26, { agent: agent.id }),
      el('span', { class: 'head-name', text: agent.name }),
      agent.role ? el('span', { class: 'role-tag', text: agent.role }) : null,
    );
  }
  $('computer-badge').hidden = !(agent?.computerUse && state.host?.computerTools);
  $('input').placeholder = `Message ${agent?.name ?? 'HopBot'}…`;
}

function renderComposer() {
  screenView.refresh({ waiting: state.approvals.size + state.questions.size });
  const agent = currentAgent();
  const running = agent && state.running.has(agent.id);
  const offline = state.connection.state !== 'online';
  $('send').hidden = Boolean(running);
  $('stop').hidden = !running;
  const toggle = $('computer-toggle');
  toggle.checked = Boolean(agent?.computerUse);
  toggle.disabled = !state.host?.computerTools;
  $('computer-toggle-wrap').hidden = !state.host?.computerTools;
  $('capture').hidden = false;
  const modelId = agent?.model ?? state.settings?.model;
  const effort = agent?.effort ?? state.settings?.effort;
  const model = state.models.find((m) => m.id === modelId);
  const otherProvider = model && model.provider && model.provider !== 'anthropic';
  $('model-hint').textContent = [state.host?.kind === 'server' ? `on ${state.host.name}` : null, model ? `${model.label} · ${effort} effort` : modelId ?? null, otherProvider && agent?.computerUse ? 'computer use needs Claude' : null].filter(Boolean).join(' · ');
  $('input').disabled = offline;
  updateSendEnabled();
}

function updateSendEnabled() {
  $('send').disabled = state.connection.state !== 'online' || (!$('input').value.trim() && !attachmentsUi?.count);
}

let dictation = null;
let connectorsUi = null;
let attachmentsUi = null;
let waitingForUploads = false;

async function send() {
  if (dictation?.finishThenSend()) return; // sends once the last words are in
  const text = $('input').value;
  const agentId = state.agentId;
  if (!agentId || (!text.trim() && !attachmentsUi.count)) return;
  if (state.running.has(agentId) || waitingForUploads) return;
  const provider = providerOf(agentById(agentId)?.model ?? state.settings?.model);
  if (provider === 'custom' && !state.settings?.customBaseURL) {
    showBanner('Set the address of your local or custom model server to use this model.', 'Open Settings', openSettings);
    return;
  }
  if (provider !== 'custom' && !state.apiKeys[provider]) {
    const fresh = await api.state();
    state.apiKeys = fresh.apiKeys ?? {};
    state.apiKeySource = fresh.apiKeySource;
    if (!state.apiKeys[provider]) {
      const label = state.providers[provider]?.label ?? 'Anthropic';
      showBanner(state.host?.kind === 'server' ? `Add your ${label} API key for ${state.host.name} to use this model.` : `Add your ${label} API key to use this model.`, 'Open Settings', openSettings);
      return;
    }
  }
  // Files upload as soon as they're attached; a big one may still be going.
  let attachments;
  waitingForUploads = attachmentsUi.uploading;
  try {
    attachments = await attachmentsUi.payload();
  } catch (error) {
    notice('error', cleanError(error));
    return;
  } finally {
    waitingForUploads = false;
  }
  $('input').value = '';
  autosize();
  try {
    await api.agent.send(agentId, { text, ...attachments.message });
    attachmentsUi.clear(attachments.ids);
  } catch (error) {
    // Keep what the user wrote and attached so they can fix it and send again.
    if (!$('input').value) {
      $('input').value = text;
      autosize();
    }
    notice('error', cleanError(error));
  }
}

function autosize() {
  const input = $('input');
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight, 220)}px`;
  updateSendEnabled();
}

function showBanner(text, actionLabel, action, kind = 'info') {
  const banner = $('banner');
  banner.dataset.kind = kind;
  banner.replaceChildren(el('span', { text }), actionLabel ? el('button', { class: 'btn', type: 'button', text: actionLabel, onclick: () => { hideBanner(); action(); } }) : null);
  banner.hidden = false;
}

function hideBanner() {
  const banner = $('banner');
  banner.hidden = true;
  delete banner.dataset.kind;
}

// --- avatar states ---------------------------------------------------------------------------------
//
// A bot only moves while it is busy: idle bots stay still, so
// motion means work. The animations themselves are CSS (styles.css, .avatar[data-state]).

const FLASH_MS = 8000;

function avatarState(agentId) {
  const flash = state.avatarFlash.get(agentId);
  if (flash && flash.until > Date.now()) return flash.state;
  if (!state.running.has(agentId)) return '';
  if ([...state.approvals.values(), ...state.questions.values()].some((r) => ownerOf(r) === agentId)) return 'waiting';
  if (state.compacting.has(agentId)) return 'thinking';
  const last = (state.live.get(agentId) ?? []).filter(Boolean).at(-1);
  if (last?.type === 'thinking') return 'thinking';
  if (last?.type === 'text' && last.text) return 'streaming';
  return 'working';
}

/** Sets each animated avatar's data-state; nodes whose state didn't change keep their animation running. */
function refreshAvatars() {
  for (const node of document.querySelectorAll('.avatar[data-agent]')) {
    const next = avatarState(node.dataset.agent);
    if ((node.dataset.state ?? '') === next) continue;
    if (next) node.dataset.state = next;
    else delete node.dataset.state;
  }
}

// Avatars are re-created whenever the sidebar, header or panel re-render; give new ones their state.
let avatarFrame = 0;
new MutationObserver(() => {
  if (avatarFrame) return;
  avatarFrame = requestAnimationFrame(() => {
    avatarFrame = 0;
    refreshAvatars();
  });
}).observe(document.body, { childList: true, subtree: true });
// Hidden windows don't need moving bots.
document.addEventListener('visibilitychange', () => document.body.classList.toggle('window-hidden', document.hidden));

function flashAvatar(agentId, kind) {
  state.avatarFlash.set(agentId, { state: kind, until: Date.now() + FLASH_MS });
  setTimeout(refreshAvatars, FLASH_MS + 50);
}

// --- agent events --------------------------------------------------------------------------------

function onAgentEvent(event) {
  // A background copy's own thread isn't shown; its status comes from tasks:changed.
  if (event.taskId) return;
  const agentId = event.chatId;
  const isOpen = agentId === state.agentId;
  switch (event.type) {
    case 'user-post':
      if (isOpen && state.thread) {
        (state.thread.posts ??= []).push(event.post);
        refreshLibrary();
        committed.append(postCard(event.post));
        scrollToBottom(true);
      }
      break;
    case 'turn-start':
      state.avatarFlash.delete(agentId);
      state.turnFailed.delete(agentId);
      state.running.add(agentId);
      state.compacting.delete(agentId);
      state.live.set(agentId, []);
      state.turnStarted.set(agentId, Date.now());
      state.activity.delete(agentId);
      if (isOpen && state.thread) {
        if (state.thread.messages.length === 0) resetConversation();
        state.thread.messages.push(event.message);
        appendMessage(event.message);
        if (turn) Object.assign(turn, { running: true, startedAt: state.turnStarted.get(agentId), endedAt: null });
        if (event.note) {
          state.thread.messages.push(event.note);
          appendMessage(event.note);
        }
        renderLive();
        scrollToBottom(true);
      }
      renderSidebar();
      break;
    case 'compacting':
      state.running.add(agentId);
      state.compacting.add(agentId);
      if (isOpen) renderLive();
      renderSidebar();
      break;
    case 'compacted':
      state.compacting.delete(agentId);
      if (isOpen && state.thread) {
        state.thread.messages.push(event.message);
        state.thread.contextTokens = 0;
        appendMessage(event.message);
        renderContextMeter();
      }
      break;
    case 'block-start': {
      const blocks = state.live.get(agentId) ?? [];
      blocks[event.index] = { ...event.block, text: '' };
      state.live.set(agentId, blocks);
      if (isOpen) scheduleLive();
      break;
    }
    case 'text-delta':
    case 'thinking-delta': {
      const block = state.live.get(agentId)?.[event.index];
      if (block) block.text += event.text;
      if (isOpen) scheduleLive();
      break;
    }
    case 'stream-retry':
      state.live.set(agentId, []);
      if (isOpen) scheduleLive();
      break;
    case 'assistant-message':
    case 'tool-results':
      state.live.set(agentId, []);
      if (event.type === 'tool-results') state.activity.delete(agentId);
      if (isOpen && state.thread) {
        state.thread.messages.push(event.message);
        appendMessage(event.message);
        renderLive();
        scrollToBottom();
      }
      break;
    case 'tool-progress': {
      const block = toolCards.get(event.toolUseId)?.block;
      if (event.status === 'waiting' || event.status === 'running') {
        state.activity.set(agentId, liveLabel(block));
      }
      if (isOpen) {
        setToolStatus(event.toolUseId, event.status);
        scheduleLive();
      }
      break;
    }
    case 'refusal':
      if (isOpen) notice('info', `Claude declined this request.${event.explanation ? ` ${event.explanation}` : ''}`);
      break;
    case 'stopped':
      if (isOpen) notice('info', 'Stopped.');
      break;
    case 'error':
      state.turnFailed.add(agentId);
      if (isOpen) notice('error', event.message);
      break;
    case 'turn-end':
      flashAvatar(agentId, state.turnFailed.has(agentId) ? 'error' : 'done');
      state.turnFailed.delete(agentId);
      state.running.delete(agentId);
      state.compacting.delete(agentId);
      state.live.delete(agentId);
      state.turnStarted.delete(agentId);
      state.activity.delete(agentId);
      if (isOpen) {
        finishTurn();
        renderLive();
        api.threads.get(agentId).then((thread) => {
          if (state.agentId !== agentId || !state.thread) return;
          state.thread.contextTokens = thread.contextTokens;
          state.thread.turnTimes = thread.turnTimes;
          refreshLibrary();
          renderContextMeter();
        });
      }
      renderSidebar();
      break;
  }
  if (isOpen) renderComposer();
  refreshAvatars();
}

// --- details panel ---------------------------------------------------------------------------------

function openDetails(tab = state.detailsTab) {
  if (tab !== 'computer') screenView.closeStage();
  state.detailsOpen = true;
  state.detailsTab = tab;
  $('details').hidden = false;
  renderDetails();
  syncScreen();
}

/** Redraws the Library tab if it's showing (new files arrived). */
function refreshLibrary() {
  if (state.detailsOpen && state.detailsTab === 'library' && state.thread) renderLibrary($('tab-library'), { agentId: state.agentId, thread: state.thread });
}

function closeDetails() {
  screenView.closeStage();
  state.detailsOpen = false;
  $('details').hidden = true;
  syncScreen();
}

/** The server screen streams only while its tab is in view. */
function syncScreen() {
  screenView.setVisible(state.detailsOpen && state.detailsTab === 'computer' && document.visibilityState === 'visible');
}

function section(title, ...children) {
  return el('section', { class: 'detail-section' }, el('h3', { text: title }), ...children);
}

function appearancePicker(current, onPick) {
  const shapes = el('div', { class: 'shape-picker' },
    state.shapes.map((shape) =>
      el('button', { class: `shape-option${shape === current.shape ? ' selected' : ''}`, type: 'button', title: shape, 'aria-pressed': String(shape === current.shape), onclick: () => onPick({ shape }) },
        avatar({ shape, color: current.color }, state.colors, 30)),
    ),
  );
  const colors = el('div', { class: 'color-picker' },
    Object.entries(state.colors).map(([name, hex]) =>
      el('button', { class: `swatch${name === current.color ? ' selected' : ''}`, type: 'button', title: name, 'aria-pressed': String(name === current.color), style: `--swatch:${hex}`, onclick: () => onPick({ color: name }) }),
    ),
  );
  const picker = el('div', { class: 'appearance' }, shapes, colors);
  // Show the pick right away; the saved agent re-renders the panel when it arrives.
  picker.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    const group = button.parentElement;
    for (const other of group.children) {
      other.classList.toggle('selected', other === button);
      other.setAttribute('aria-pressed', String(other === button));
    }
    const hop = (group.classList.contains('shape-picker') ? button : shapes.querySelector('.selected'))?.querySelector('.avatar');
    if (hop) {
      hop.dataset.state = 'done';
      setTimeout(() => delete hop.dataset.state, 800);
    }
    if (group.classList.contains('color-picker')) {
      const color = button.title;
      shapes.querySelectorAll('.shape-option').forEach((option) => option.replaceChildren(avatar({ shape: option.title, color }, state.colors, 30)));
    }
  });
  return picker;
}

/** Skills from Markdown files on this Mac (SKILL.md with front matter, or any how-to). */
async function importSkills(agentId) {
  try {
    const added = await api.agents.importSkills(agentId);
    if (added.length) renderDetails();
  } catch (error) {
    alert(cleanError(error));
  }
}

async function updateAgent(id, fields) {
  try {
    await api.agents.update(id, fields);
  } catch (error) {
    alert(cleanError(error));
  }
}

function cleanError(error) {
  return String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
}

let detailsRequest = 0;
async function renderDetails() {
  if (!state.detailsOpen) return;
  const agent = currentAgent();
  if (!agent) return;
  const request = ++detailsRequest;
  const [details, routines, tasks] = await Promise.all([api.agents.details(agent.id), api.routines.list(agent.id), api.tasks.list(agent.id)]);
  if (request !== detailsRequest) return;

  $('details-hero').replaceChildren(
    avatar(agent.avatar, state.colors, 72, { agent: agent.id }),
    el('h2', { text: agent.name }),
    el('p', { text: agent.role || (agent.primary ? 'Primary agent' : 'No role yet') }),
  );
  for (const tab of document.querySelectorAll('.tab')) tab.setAttribute('aria-selected', String(tab.dataset.tab === state.detailsTab));
  for (const name of ['details', 'library', 'computer']) $(`tab-${name}`).hidden = name !== state.detailsTab;
  if (state.detailsTab === 'library') renderLibrary($('tab-library'), { agentId: agent.id, thread: state.thread });

  const text = (label, field, value, max, multiline = false) => {
    const input = multiline
      ? el('textarea', { rows: '6', maxlength: String(max), placeholder: 'What should this agent do? How should it work and talk?' })
      : el('input', { type: 'text', maxlength: String(max) });
    input.value = value ?? '';
    input.addEventListener('change', () => updateAgent(agent.id, { [field]: input.value }));
    return el('label', { class: 'field' }, label, input);
  };
  const defaultModel = state.models.find((m) => m.id === state.settings?.model)?.label ?? state.settings?.model ?? 'Settings';
  const modelPicker = modelChooser({
    current: agent.model ?? null,
    models: state.models,
    providers: state.providers,
    apiKeys: state.apiKeys,
    defaultLabel: `Default (${defaultModel})`,
    settings: state.settings ?? {},
    onPick: (id) => updateAgent(agent.id, { model: id }),
    onModels: modelMenus.setModels,
  });
  const effortSelect = el('select', { onchange: (e) => updateAgent(agent.id, { effort: e.target.value || null }) },
    el('option', { value: '', text: 'Default', selected: !agent.effort }),
    ['low', 'medium', 'high', 'xhigh', 'max'].map((v) => el('option', { value: v, text: v, selected: v === agent.effort })),
  );

  const skills = details.skills.length
    ? details.skills.map((s) =>
        el('div', { class: 'list-row' },
          el('button', { class: 'list-main', type: 'button', onclick: () => editSkill(agent.id, s), text: s.title }),
          el('button', { class: 'row-x', type: 'button', title: `Delete ${s.title}`, onclick: async () => { if (confirm(`Delete the skill “${s.title}”?`)) { await api.agents.deleteSkill(agent.id, s.slug); renderDetails(); } } }, svg(ICONS.close)),
        ),
      )
    : [el('p', { class: 'muted', text: 'How-tos this agent follows, written in Markdown.' })];
  const docs = details.docs.length
    ? details.docs.map((d) =>
        el('div', { class: 'list-row' },
          el('span', { class: 'list-main', text: d.name }),
          el('span', { class: 'list-meta', text: kb(d.bytes) }),
          el('button', { class: 'row-x', type: 'button', title: `Remove ${d.name}`, onclick: async () => { await api.agents.deleteDoc(agent.id, d.name); renderDetails(); } }, svg(ICONS.close)),
        ),
      )
    : [el('p', { class: 'muted', text: 'Docs it should know. Text files are included in what it reads.' })];
  const memories = details.memories.length
    ? details.memories.map((m) =>
        el('div', { class: 'list-row' },
          el('button', { class: 'list-main mono', type: 'button', onclick: () => viewMemory(agent.id, m.path), text: m.path.replace('/memories/', '') }),
          el('span', { class: 'list-meta', text: kb(m.bytes) }),
          el('button', { class: 'row-x', type: 'button', title: 'Forget this memory', onclick: async () => { if (confirm(`Forget ${m.path}?`)) { await api.agents.deleteMemory(agent.id, m.path); renderDetails(); } } }, svg(ICONS.close)),
        ),
      )
    : [el('p', { class: 'muted', text: `Nothing yet. ${agent.name} saves what it learns here as you work together, and keeps it even after long conversations are summarized.` })];

  $('tab-details').replaceChildren(...[
    section('Appearance', appearancePicker(agent.avatar, (pick) => updateAgent(agent.id, pick))),
    section('Profile', text('Name', 'name', agent.name, 52), text('Role', 'role', agent.role, 80)),
    section('Instructions', text('', 'instructions', agent.instructions, 8000, true)),
    section('Routines', ...routineRows(agent, routines)),
    tasks.length ? section('Background tasks', ...tasks.slice(0, 5).map(taskRow)) : null,
    section('Model', modelPicker, el('label', { class: 'field effort-field' }, 'Effort', effortSelect)),
    section('Skills', ...skills, el('div', { class: 'button-row' },
      el('button', { class: 'btn small', type: 'button', onclick: () => editSkill(agent.id, null), text: 'Add skill' }),
      el('button', { class: 'btn small', type: 'button', title: 'Add skills from Markdown files, such as SKILL.md', onclick: () => importSkills(agent.id), text: 'Import from file…' }),
    )),
    section('Knowledge', ...docs, el('button', { class: 'btn small', type: 'button', onclick: async () => { try { await api.agents.addDocs(agent.id); renderDetails(); } catch (e) { alert(cleanError(e)); } }, text: 'Add documents…' })),
    section('Memories', ...memories),
    el('p', { class: 'muted small-print', text: `Changes apply on ${agent.name}'s next message; it's told about them in its conversation.` }),
    agent.primary ? null : el('button', { class: 'btn danger wide', type: 'button', onclick: () => deleteAgent(agent.id), text: `Delete ${agent.name}` }),
  ].filter(Boolean));

  const onServer = state.host?.kind === 'server';
  const computerSection = [
    section('Runs on',
      el('div', { class: 'perm-line' }, el('span', { text: state.host?.name ?? `This ${DEVICE}` }), el('b', { class: state.connection.state === 'online' ? 'yes' : 'no', text: state.connection.state === 'online' ? 'Online' : state.connection.state })),
      el('p', { class: 'muted', text: onServer ? `This agent lives on the server and keeps working while your ${DEVICE} is off.` : `This agent lives on this ${DEVICE} and works while HopBot is open.` }),
    ),
    section('Workspace', el('code', { class: 'path', text: details.workspace ?? 'Created with its first message' }), el('p', { class: 'muted', text: "Its shell starts here, and its file tool can only touch files inside." })),
  ];
  if (state.host?.computerTools) {
    const toggle = el('input', { type: 'checkbox', checked: agent.computerUse, onchange: (e) => updateAgent(agent.id, { computerUse: e.target.checked }) });
    const rows = [el('label', { class: 'toggle' }, toggle, el('span', { class: 'switch', 'aria-hidden': 'true' }), onServer ? 'Let this agent use the server’s screen, mouse and keyboard' : 'Let this agent see the screen and use the mouse and keyboard')];
    if (onServer) {
      rows.push(el('p', { class: 'muted', text: 'Agents take turns on the one screen. While you have control, their clicks and typing wait for you.' }));
    } else {
      const perms = await api.permissions.get();
      rows.push(
        el('div', { class: 'perm-line' }, el('span', { text: 'Accessibility' }), el('b', { class: perms.accessibility ? 'yes' : 'no', text: perms.accessibility ? 'Granted' : 'Not granted' })),
        el('div', { class: 'perm-line' }, el('span', { text: 'Screen Recording' }), el('b', { class: perms.screen === 'granted' ? 'yes' : 'no', text: perms.screen === 'granted' ? 'Granted' : 'Not granted' })),
      );
    }
    computerSection.push(section('Computer use', ...rows));
  } else {
    computerSection.push(section('Computer use', el('p', { class: 'muted', text: 'Not available on this server: it has no screen. Agents here use the shell and files.' })));
  }
  $('computer-info').replaceChildren(...computerSection);
}

function routineRows(agent, routines) {
  if (!routines.length) return [el('p', { class: 'muted', text: `Tasks ${agent.name} runs by itself on a schedule. Ask it, e.g. “every weekday at 8:00, summarize my inbox”.` })];
  return routines.map((r) => {
    const toggle = el('input', {
      type: 'checkbox', checked: r.enabled,
      onchange: async (e) => {
        try {
          await api.routines.update(r.id, { enabled: e.target.checked });
          renderDetails();
        } catch (error) {
          e.target.checked = !e.target.checked;
          alert(cleanError(error));
        }
      },
    });
    const meta = r.enabled
      ? r.nextRunAt ? `Next ${formatWhen(r.nextRunAt)}` : r.schedule.type === 'webhook' ? 'Waiting for its webhook' : 'On'
      : 'Off';
    const last = r.lastRunAt ? ` · last ${r.lastStatus === 'ok' ? 'ran' : r.lastStatus} ${timeAgo(r.lastRunAt)}` : '';
    return el('div', { class: `routine-row${r.enabled ? '' : ' off'}` },
      el('label', { class: 'toggle', title: r.enabled ? 'Turn off' : 'Turn on' }, toggle, el('span', { class: 'switch', 'aria-hidden': 'true' })),
      el('div', { class: 'routine-text', title: r.prompt },
        el('b', { text: r.name }),
        el('span', { text: cap(r.description) }),
        el('span', { class: 'list-meta', text: `${meta}${last}` }),
        r.webhookKey
          ? el('button', { class: 'link-btn', type: 'button', onclick: () => api.ui.copy(`curl -X POST -H "Authorization: Bearer ${r.webhookKey}" <server-url>/routines/${r.id}/run`), text: 'Copy webhook command' })
          : null,
      ),
      el('button', { class: 'row-x', type: 'button', title: `Delete ${r.name}`, onclick: async () => { if (confirm(`Delete the routine “${r.name}”?`)) { await api.routines.remove(r.id); renderDetails(); } } }, svg(ICONS.close)),
    );
  });
}

function taskRow(task) {
  return el('div', { class: 'list-row' },
    svg(ICONS.branch),
    el('span', { class: 'list-main', title: task.task, text: task.title }),
    el('span', { class: `status ${task.status === 'running' ? 'running' : task.status === 'done' ? 'done' : 'error'}`, text: TASK_STATUS[task.status] ?? task.status }),
    task.status === 'running' ? el('button', { class: 'row-x', type: 'button', title: 'Stop this task', onclick: () => api.tasks.stop(task.id) }, svg(ICONS.close)) : null,
  );
}

const cap = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '');

function formatWhen(ms) {
  const d = new Date(ms);
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  const time = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === today.toDateString()) return `today ${time}`;
  if (d.toDateString() === tomorrow.toDateString()) return `tomorrow ${time}`;
  return `${d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })} ${time}`;
}

async function deleteAgent(id) {
  try {
    if (await api.agents.remove(id)) {
      await reloadAgents();
      selectAgent(state.agents[0].id);
    }
  } catch (error) {
    alert(cleanError(error));
  }
}

function kb(bytes) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
}

// --- dialogs --------------------------------------------------------------------------------------

function promptText(title, value = '') {
  const dialog = $('prompt-dialog');
  $('prompt-title').textContent = title;
  $('prompt-input').value = value;
  dialog.returnValue = '';
  dialog.showModal();
  $('prompt-input').select();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'ok' ? $('prompt-input').value.trim() : null), { once: true });
  });
}

const draft = { shape: 'pebble', color: 'blue' };
/** Form controls by name (form.name and form.role are properties of the form itself). */
const field = (name) => $('agent-form').elements.namedItem(name);

function renderAgentDialogPreview() {
  $('agent-preview').replaceChildren(
    avatar(draft, state.colors, 64),
    el('div', {}, el('b', { text: field('name').value.trim() || 'New agent' }), el('span', { text: field('role').value.trim() || 'Role' })),
  );
  const picker = appearancePicker(draft, (pick) => {
    Object.assign(draft, pick);
    renderAgentDialogPreview();
  });
  const [shapes, colors] = [...picker.children]; // copy first: the collection is live
  $('dialog-shapes').replaceChildren(shapes);
  $('dialog-colors').replaceChildren(colors);
}

function openAgentDialog() {
  const form = $('agent-form');
  form.reset();
  Object.assign(draft, { shape: state.shapes[Math.floor(Math.random() * state.shapes.length)] ?? 'pebble', color: Object.keys(state.colors)[Math.floor(Math.random() * 8)] ?? 'blue' });
  $('dialog-section').replaceChildren(
    el('option', { value: '', text: 'No section' }),
    ...state.sections.map((s) => el('option', { value: s.id, text: s.name })),
    el('option', { value: '__new', text: 'New section…' }),
  );
  $('agent-error').hidden = true;
  renderAgentDialogPreview();
  $('agent-dialog').showModal();
  field('name').focus();
}

async function submitAgentDialog(event) {
  if (event.submitter?.value !== 'create') return;
  event.preventDefault();
  let section = field('section').value || null;
  if (section === '__new') {
    const name = await promptText('Section name');
    if (!name) return;
    section = name;
  }
  try {
    const created = await api.agents.create({
      name: field('name').value,
      role: field('role').value,
      instructions: field('instructions').value,
      shape: draft.shape,
      color: draft.color,
      section,
      pinned: field('pinned').checked,
    });
    $('agent-dialog').close();
    await reloadAgents();
    selectAgent(created.id);
  } catch (error) {
    $('agent-error').textContent = cleanError(error);
    $('agent-error').hidden = false;
  }
}

function editSkill(agentId, skill) {
  const dialog = $('skill-dialog');
  $('skill-heading').textContent = skill ? 'Edit skill' : 'New skill';
  $('skill-title').value = skill?.title ?? '';
  $('skill-content').value = skill ? skill.content.replace(/^#\s+.+\n+/, '').trim() : '';
  $('skill-error').hidden = true;
  dialog.returnValue = '';
  dialog.showModal();
  const save = async (event) => {
    if (event.submitter?.value !== 'save') return;
    event.preventDefault();
    try {
      await api.agents.saveSkill(agentId, { title: $('skill-title').value, content: $('skill-content').value, slug: skill?.slug });
      dialog.close();
      renderDetails();
    } catch (error) {
      $('skill-error').textContent = cleanError(error);
      $('skill-error').hidden = false;
    }
  };
  const form = dialog.querySelector('form');
  form.addEventListener('submit', save);
  dialog.addEventListener('close', () => form.removeEventListener('submit', save), { once: true });
}

async function viewMemory(agentId, path) {
  $('memory-heading').textContent = path;
  $('memory-text').textContent = await api.agents.readMemory(agentId, path);
  $('memory-dialog').showModal();
}

async function reloadAgents() {
  await loadAgents();
  await refreshThreads();
  renderHeader();
  renderComposer();
}

// --- settings --------------------------------------------------------------------------------------

async function openSettings() {
  const [data, client] = await Promise.all([api.state(), api.client.get()]);
  state.settings = data.settings;
  state.apiKeySource = data.apiKeySource;
  state.apiKeys = data.apiKeys ?? {};
  state.providers = data.providers ?? {};
  state.models = data.models;
  const onServer = data.host.kind === 'server';
  const on = onServer ? `on ${data.host.name}` : `on this ${DEVICE}`;
  $('key-host').textContent = on;
  $('workspace-host').textContent = on;
  $('model-settings').replaceChildren(modelChooser({
    current: data.settings.model,
    models: data.models,
    providers: state.providers,
    apiKeys: state.apiKeys,
    settings: data.settings,
    localServers: data.localServers ?? [],
    keys: {
      host: data.host,
      saveSettings: async (patch) => {
        state.settings = await api.settings.update(patch);
        renderComposer();
        return state.settings;
      },
      onSaved: (provider, source) => {
        state.apiKeys = { ...state.apiKeys, [provider]: source };
        if (provider === 'anthropic') state.apiKeySource = source;
        if (source) hideBanner();
      },
    },
    onPick: (id) => updateSetting({ model: id }),
    onModels: modelMenus.setModels,
  }));
  $('effort').value = data.settings.effort;
  $('workspace').textContent = data.settings.workspace;
  $('workspace').title = data.settings.workspace;
  $('workspace').hidden = onServer;
  $('workspace-input').hidden = !onServer;
  $('workspace-input').value = data.settings.workspace;
  $('choose-workspace').textContent = onServer ? 'Save' : 'Change…';
  $('hotkey').value = client.hotkey;

  for (const row of document.querySelectorAll('.policy')) row.querySelector('select').value = data.settings.approvals[row.dataset.kind] ?? 'ask';
  renderPermissions(client.permissions);
  await computersUi.renderList();
  $('settings').showModal();
}

function renderPermissions(p) {
  const set = (id, granted) => {
    const b = $(id).querySelector('b');
    b.textContent = granted ? 'Granted' : 'Not granted';
    b.className = granted ? 'yes' : 'no';
    $(id).querySelector('button').hidden = granted;
  };
  set('perm-accessibility', p.accessibility);
  set('perm-screen', p.screen === 'granted');
}

async function updateSetting(patch) {
  try {
    state.settings = await api.settings.update(patch);
    renderComposer();
  } catch (error) {
    alert(cleanError(error));
  }
}

function wireSettings() {
  $('open-settings').addEventListener('click', openSettings);
  $('effort').addEventListener('change', (e) => updateSetting({ effort: e.target.value }));
  $('save-hotkey').addEventListener('click', () => api.client.update({ hotkey: $('hotkey').value.trim() }).catch((e) => alert(cleanError(e))));
  $('choose-workspace').addEventListener('click', async () => {
    try {
      state.settings = state.host?.kind === 'server' ? await api.settings.update({ workspace: $('workspace-input').value.trim() }) : await api.settings.chooseWorkspace();
      $('workspace').textContent = state.settings.workspace;
    } catch (error) {
      alert(cleanError(error));
    }
  });
  for (const row of document.querySelectorAll('.policy')) {
    row.querySelector('select').addEventListener('change', (e) => updateSetting({ approvals: { [row.dataset.kind]: e.target.value } }));
  }
  for (const button of document.querySelectorAll('.permission button')) {
    button.addEventListener('click', async () => renderPermissions(await api.permissions.request(button.dataset.kind)));
  }
}

// --- boot --------------------------------------------------------------------------------------------

function wireUi() {
  for (const [id, icon] of [['new-agent', ICONS.plus], ['toggle-details', ICONS.panel], ['close-details', ICONS.close]]) $(id).append(svg(icon));
  for (const node of document.querySelectorAll('[data-icon="close"]')) node.append(svg(ICONS.close));

  $('composer').addEventListener('submit', (e) => {
    e.preventDefault();
    send();
  });
  $('input').addEventListener('input', autosize);
  $('input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  $('stop').addEventListener('click', () => state.agentId && api.agent.stop(state.agentId));
  dictation = initDictation({ input: $('input'), chip: $('dictation'), button: $('mic'), autosize, send });
  connectorsUi = initConnectors({ button: $('apps-button'), host: () => state.host });
  attachmentsUi = initAttachments({ strip: $('attachments'), button: $('attach'), input: $('input'), onError: (message) => notice('error', message), onChange: updateSendEnabled, limits: () => state.uploadLimits });
  $('capture').addEventListener('click', async () => {
    try {
      await attachmentsUi.addScreenshot(await api.screen.capture());
    } catch (error) {
      notice('error', `Couldn't capture the screen: ${cleanError(error)}`);
    }
  });
  $('computer-toggle').addEventListener('change', (e) => state.agentId && updateAgent(state.agentId, { computerUse: e.target.checked }));
  $('new-agent').addEventListener('click', openAgentDialog);
  $('new-section').addEventListener('click', async () => {
    const name = await promptText('New section');
    if (name) await api.sections.create(name).catch((e) => alert(cleanError(e)));
  });
  $('agent-head').addEventListener('click', () => (state.detailsOpen ? closeDetails() : openDetails()));
  $('toggle-details').addEventListener('click', () => (state.detailsOpen ? closeDetails() : openDetails()));
  $('close-details').addEventListener('click', closeDetails);
  for (const tab of document.querySelectorAll('.tab')) tab.addEventListener('click', () => openDetails(tab.dataset.tab));
  $('agent-form').addEventListener('submit', submitAgentDialog);
  for (const name of ['name', 'role']) field(name).addEventListener('input', renderAgentDialogPreview);

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.agentId && state.running.has(state.agentId) && !document.querySelector('dialog[open]')) {
      api.agent.stop(state.agentId);
    }
  });
  window.addEventListener('focus', async () => {
    markReadIfVisible();
    if ($('settings').open) renderPermissions(await api.permissions.get());
  });
}

async function onUiCommand({ command, data, agentId, sectionId }) {
  if (command === 'select-agent') {
    if (agentById(agentId)) selectAgent(agentId);
    return;
  }
  switch (command) {
    case 'attach-image':
      await attachmentsUi.addScreenshot(data);
      $('input').focus();
      break;
    case 'show-details':
      await selectAgent(agentId);
      openDetails('details');
      break;
    case 'delete-agent':
      await deleteAgent(agentId);
      break;
    case 'new-section': {
      const name = await promptText('New section');
      if (name) await api.agents.update(agentId, { section: name, pinned: false }).catch((e) => alert(cleanError(e)));
      break;
    }
    case 'rename-section': {
      const current = state.sections.find((s) => s.id === sectionId);
      const name = await promptText('Rename section', current?.name ?? '');
      if (name) await api.sections.update(sectionId, { name }).catch((e) => alert(cleanError(e)));
      break;
    }
  }
}

/** Loads everything from the active computer. Called at startup and after switching or reconnecting. */
async function loadAll() {
  const data = await api.state();
  const computer = await activeComputerInfo();
  // Uploads live on the computer they were sent to: switching computers drops
  // them. (A switch from the menu drops them first, so their cancels reach it.)
  const computerId = computer?.id ?? 'local';
  if (state.computerId && state.computerId !== computerId) attachmentsUi?.discard();
  state.computerId = computerId;
  state.host = data.host;
  state.uploadLimits = data.uploadLimits ?? null; // older servers take files inside the message instead
  state.settings = data.settings;
  state.apiKeySource = data.apiKeySource;
  state.apiKeys = data.apiKeys ?? { anthropic: data.apiKeySource };
  state.providers = data.providers ?? {};
  state.models = data.models;
  applyAgents(data);
  applyThreads(data.threads);
  connectorsUi?.refresh(); // the apps connected on this computer
  screenView.setContext({ host: data.host, computer });
  state.running = new Set(data.running);
  state.approvals = new Map(data.approvals.map((r) => [r.id, r]));
  state.questions = new Map((data.questions ?? []).map((q) => [q.id, q]));
  state.live.clear();
  state.compacting.clear();
  const keep = agentById(state.agentId) ? state.agentId : null;
  const latest = data.threads[0]?.agentId;
  await selectAgent(keep ?? (agentById(latest) ? latest : state.agents[0]?.id));
  if (!Object.values(state.apiKeys).some(Boolean) && !state.settings?.customBaseURL) showBanner(data.host.kind === 'server' ? `Add an API key for ${data.host.name} to start: Anthropic, OpenAI or OpenRouter.` : 'Welcome to HopBot. Add an API key to start: Anthropic, OpenAI or OpenRouter.', 'Open Settings', openSettings, 'key');
  else if ($('banner').dataset.kind === 'key') hideBanner();
}

async function activeComputerInfo() {
  const { active, computers } = await api.computers.list();
  return computers.find((c) => c.id === active) ?? null;
}

const screenView = initScreenView({
  api,
  el,
  svg,
  ICONS,
  cleanError,
  agentName: (id) => agentById(id)?.name ?? null,
  currentAgent: () => {
    const agent = currentAgent();
    return agent ? { id: agent.id, name: agent.name, running: state.running.has(agent.id) } : null;
  },
  // The stage's composer: the same message the main composer would send.
  sendToAgent: async (text) => {
    const agent = currentAgent();
    if (!agent) return;
    if (state.running.has(agent.id)) throw new Error(`${agent.name} is still working. Wait for it, or minimize to stop it.`);
    await api.agent.send(agent.id, { text });
  },
});

const computersUi = initComputers({
  api,
  el,
  svg,
  ICONS,
  cleanError,
  onSwitched: () => loadAll().catch((e) => notice('error', cleanError(e))),
  // Cancel staged uploads while their computer is still the active one; an unreachable one gets a few seconds.
  beforeSwitch: () => Promise.race([attachmentsUi?.discard(), new Promise((resolve) => setTimeout(resolve, 3000))]),
  onStatus: (status) => {
    state.connection = status;
    if (status.state === 'online') screenView.reconnect();
    if (status.state === 'online') {
      if ($('banner').dataset.kind === 'connection') hideBanner();
    } else if (status.state === 'offline') {
      showBanner(`Can't reach ${status.name ?? 'the server'}${status.error ? `: ${status.error}` : ''}. Retrying…`, null, null, 'connection');
    }
    renderComposer();
  },
});

async function boot() {
  // Mac-only parts (computer use on this computer, dictation) hide elsewhere; see styles.css.
  document.documentElement.dataset.platform = api.platform;
  wireUi();
  wireSettings();
  api.agent.onEvent(onAgentEvent);
  api.approvals.onRequest((request) => {
    state.approvals.set(request.id, request);
    state.activity.set(ownerOf(request), 'Waiting for your OK');
    scheduleLive();
    renderApproval(request);
    renderSidebar();
  });
  api.approvals.onResolved(({ id }) => {
    clearApproval(id);
    renderSidebar();
  });
  api.questions.onRequest((request) => {
    state.questions.set(request.id, request);
    renderQuestion(request);
    renderSidebar();
  });
  api.questions.onResolved((resolved) => {
    clearQuestion(resolved);
    renderSidebar();
  });
  api.tasks.onChanged(({ agentId }) => {
    if (agentId !== state.agentId) return;
    loadTasks(agentId).catch(() => {});
    const typing = $('details').contains(document.activeElement) && document.activeElement.matches('input, textarea, select, [contenteditable="true"]');
    if (state.detailsOpen && !typing) renderDetails();
  });
  api.routines.onChanged(() => {
    if (state.detailsOpen && !$('details').contains(document.activeElement)) renderDetails();
  });
  api.ui.onCommand(onUiCommand);
  api.agents.onChanged(async () => {
    await loadAgents();
    renderSidebar();
    renderHeader();
    renderComposer();
    if (!state.thread?.messages.length) renderThread();
    if (state.detailsOpen && !$('details').contains(document.activeElement)) renderDetails();
    else if (state.detailsOpen) $('details-hero').replaceChildren(avatar(currentAgent().avatar, state.colors, 72, { agent: currentAgent().id }), el('h2', { text: currentAgent().name }), el('p', { text: currentAgent().role || '' }));
  });
  api.threads.onChanged(async () => {
    await refreshThreads();
    markReadIfVisible();
  });
  api.computers.onReconnected(() => loadAll().catch(() => {}));
  document.addEventListener('visibilitychange', syncScreen);

  await computersUi.init();
  // A server may still be connecting; it loads again once it says hello.
  await loadAll().catch(() => {});

  const view = params.get('view');
  if (view === 'details') openDetails('details');
  if (view === 'details-bottom') {
    openDetails('details');
    setTimeout(() => { document.querySelector('.details-scroll').scrollTop = 1e6; }, 400);
  }
  if (view === 'computer-tab') openDetails('computer');
  if (view === 'apps') connectorsUi.open();
  if (view === 'library') openDetails('library');
  if (view?.startsWith('view-file:')) openViewer(state.agentId, view.slice('view-file:'.length));
  if (view === 'attachments') {
    // A Retina-sized screenshot: it must come out under the API's 5 MB image limit.
    const canvas = new OffscreenCanvas(4000, 3000);
    const ctx = canvas.getContext('2d');
    for (let i = 0; i < 4000; i += 40) for (let j = 0; j < 3000; j += 40) { ctx.fillStyle = `hsl(${(i * j) % 360} 70% 50%)`; ctx.fillRect(i, j, 40, 40); }
    canvas.convertToBlob({ type: 'image/png' }).then(async (blob) => {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      let binary = '';
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      await attachmentsUi.addScreenshot(btoa(binary));
    });
  }
  if (view === 'apps-connected') connectorsUi.open().then(() => document.querySelector('.apps-connected-link')?.click());
  if (view === 'computer-stage') {
    openDetails('computer');
    screenView.openStage();
  }
  if (view === 'thread-top') setTimeout(() => { convo.scrollTop = 0; }, 400);
  if (view === 'routines') {
    openDetails('details');
    setTimeout(() => {
      const box = document.querySelector('.details-scroll');
      const heading = [...document.querySelectorAll('.detail-section h3')].find((h) => h.textContent === 'Routines');
      if (box && heading) box.scrollTop += heading.getBoundingClientRect().top - box.getBoundingClientRect().top - 12;
    }, 400);
  }
  if (view === 'new-agent') openAgentDialog();
  if (view === 'settings') openSettings();
  if (view === 'settings-custom') {
    openSettings().then(() => {
      const provider = document.querySelector('#model-settings select');
      provider.value = 'custom';
      provider.dispatchEvent(new Event('change'));
    });
  }
  if (view === 'settings-openrouter') {
    openSettings().then(() => {
      const provider = document.querySelector('#model-settings select');
      provider.value = 'openrouter';
      provider.dispatchEvent(new Event('change'));
    });
  }
  if (view === 'wizard') computersUi.openWizard();
  if (view === 'wizard-ssh') computersUi.openWizard('ssh');
  if (view === 'computer-menu') computersUi.toggleMenu(true);
  if (view === 'phone') computersUi.openPhone();
}

boot();
