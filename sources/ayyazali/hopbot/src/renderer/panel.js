// The floating panel shown while HopBot controls the computer: what it is doing
// now, approval prompts, and a Stop button. It never takes keyboard focus.
import { describeToolUse, truncate } from './render.js';

const api = window.hopbot;
const $ = (id) => document.getElementById(id);
let activeChat = null;
let pending = [];
const live = new Map(); // block index -> {type, text}

function setStatus(text) {
  $('status').textContent = text;
}

function renderAsk() {
  const request = pending[0];
  $('ask').hidden = !request;
  $('status').hidden = Boolean(request);
  if (!request) return;
  $('question').textContent = request.kind === 'shell' ? `Run: ${truncate(request.detail, 80)}` : `${request.title}?`;
  $('question').title = request.detail || request.title;
}

function respond(decision) {
  const request = pending[0];
  if (request) api.approvals.respond(request.id, decision);
}

$('allow').addEventListener('click', () => respond('once'));
$('allow-chat').addEventListener('click', () => respond('chat'));
$('deny').addEventListener('click', () => respond('deny'));
$('stop').addEventListener('click', () => activeChat && api.agent.stop(activeChat));
$('show').addEventListener('click', () => api.ui.showMain());

api.approvals.onRequest((request) => {
  pending.push(request);
  renderAsk();
});
api.approvals.onResolved(({ id }) => {
  pending = pending.filter((r) => r.id !== id);
  renderAsk();
});

api.agent.onEvent((event) => {
  switch (event.type) {
    case 'turn-start':
      activeChat = event.chatId;
      live.clear();
      setStatus('Thinking…');
      break;
    case 'block-start':
      live.set(event.index, { ...event.block, text: '' });
      if (event.block.type === 'tool_use') setStatus(`${describeToolUse({ ...event.block, input: {} }).verb}…`);
      break;
    case 'thinking-delta':
    case 'text-delta': {
      const block = live.get(event.index);
      if (!block) break;
      block.text += event.text;
      if (block.text.trim()) setStatus(truncate(block.text.trim().replace(/\s+/g, ' '), 200));
      break;
    }
    case 'assistant-message': {
      live.clear();
      const tools = event.message.content.filter((b) => b.type === 'tool_use');
      if (tools.length) setStatus(tools.map((b) => describeToolUse(b).label).join(' → '));
      break;
    }
    case 'error':
      setStatus(`Error: ${event.message}`);
      break;
    case 'turn-end':
      if (event.chatId === activeChat) activeChat = null;
      break;
  }
});

api.approvals.pending().then((requests) => {
  pending = requests;
  renderAsk();
});
