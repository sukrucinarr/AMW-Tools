// Choosing a model: a Provider menu (Anthropic, OpenAI, OpenRouter, or a local
// or custom server), then a Model menu with that provider's models. Claude's
// models are built in; OpenAI's and OpenRouter's are fetched from the provider
// (only ones that can use tools, since agents need them), a custom server's from
// its own model list, with "Other model id…" for anything not listed. In
// Settings the chooser also shows the chosen provider's key, and for a custom
// server its address and context size.
import { DEVICE, el } from './render.js';

const api = window.hopbot;
const CUSTOM = '__custom';
const lists = new Map(); // provider -> fetched models, kept for the session

const cleanError = (error) => String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
const providerOf = (model) => (/^(openai|openrouter|custom):/.exec(model ?? '')?.[1] ?? 'anthropic');
const PROVIDER_NAMES = { anthropic: 'Anthropic (Claude)', custom: 'Local or custom server' };

/** The models to list for a provider: fetched (or built in), plus ones added earlier. */
async function modelsFor(provider, known) {
  const mine = known.filter((m) => (m.provider ?? 'anthropic') === provider);
  if (provider === 'anthropic') return mine;
  if (!lists.has(provider)) lists.set(provider, await api.models.available(provider));
  const fetched = lists.get(provider);
  return [...fetched, ...mine.filter((m) => !fetched.some((f) => f.id === m.id))];
}

/** OpenRouter's hundreds of models, grouped by the company before the slash. */
function options(provider, models, current) {
  const option = (m) => el('option', { value: m.id, text: m.label, selected: m.id === current });
  if (provider !== 'openrouter') return models.map(option);
  const groups = new Map();
  for (const m of models) {
    const company = m.id.replace(/^openrouter:/, '').split('/')[0];
    if (!groups.has(company)) groups.set(company, []);
    groups.get(company).push(m);
  }
  return [...groups].sort(([a], [b]) => a.localeCompare(b)).map(([company, items]) => el('optgroup', { label: company }, items.map(option)));
}

/** The API key field for one provider: status, Save, and where to get a key. */
function keyField(provider, info, { apiKeys, host, onSaved }) {
  const onServer = host?.kind === 'server';
  const input = el('input', { type: 'password', placeholder: info.keyHint, autocomplete: 'off', spellcheck: 'false', 'aria-label': `${info.label} API key` });
  const status = el('p', { class: 'note' });
  const describe = (source) => {
    status.textContent =
      source === 'environment' ? `Using ${info.env} from the environment.`
      : source === 'saved' ? (onServer ? `A key is saved on ${host.name}. Enter a new one to replace it, or save an empty field to remove it.` : `A key is saved ${DEVICE === 'Mac' ? 'in your Keychain' : 'encrypted on this PC'}. Enter a new one to replace it, or save an empty field to remove it.`)
      : info.keyOptional ? 'Not needed for Ollama or LM Studio. Add one if your server asks for it.'
      : `No ${info.label} key yet.`;
  };
  describe(apiKeys[provider]);
  const save = el('button', {
    type: 'button',
    text: 'Save',
    onclick: async () => {
      try {
        const source = await api.settings.setApiKey(input.value, provider);
        input.value = '';
        describe(source);
        if (!source) status.textContent = 'Key removed.';
        onSaved?.(provider, source);
      } catch (error) {
        status.textContent = cleanError(error);
      }
    },
  });
  return el('div', { class: 'key-field' },
    el('div', { class: 'key-head' }, el('span', { text: info.keyOptional ? 'API key (optional)' : `${info.label} API key` }), info.keyUrl ? el('a', { href: info.keyUrl, target: '_blank', rel: 'noreferrer', class: 'key-link', text: 'Get a key' }) : null),
    el('div', { class: 'row' }, input, save),
    status,
  );
}

/** A custom server's address and context size, with shortcuts for well-known local servers. */
function endpointFields({ settings, localServers, host, saveSettings, onChange }) {
  const url = el('input', { type: 'text', value: settings.customBaseURL ?? '', placeholder: 'http://localhost:11434/v1', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Server address' });
  const context = el('input', { type: 'number', min: '2048', step: '1024', value: String(settings.customContext ?? 32768), 'aria-label': 'Context size in tokens' });
  const status = el('p', { class: 'note', text: host?.kind === 'server' ? `The address is reached from ${host.name}, so "localhost" means that server.` : '"localhost" means this computer.' });
  const save = async () => {
    try {
      await saveSettings({ customBaseURL: url.value.trim(), customContext: Number(context.value) || 32768 });
      onChange();
    } catch (error) {
      status.textContent = cleanError(error);
    }
  };
  return el('div', { class: 'endpoint-fields' },
    el('div', { class: 'key-head' }, el('span', { text: 'Server address' })),
    el('div', { class: 'row' }, url, el('button', { type: 'button', text: 'Save', onclick: save })),
    el('div', { class: 'endpoint-presets' }, el('span', { text: 'Shortcuts:' }), ...localServers.map((s) => el('button', { type: 'button', class: 'chip', text: s.name, onclick: () => { url.value = s.url; save(); } }))),
    status,
    el('label', { class: 'field context-field' }, 'Context size (tokens)', context),
    el('p', { class: 'note', text: 'HopBot summarizes long conversations before this fills up. Agents need room for their tools: give Ollama at least 32k (OLLAMA_CONTEXT_LENGTH=32768) and pick a model that supports tool calling.' }),
  );
}

/**
 * The provider and model menus.
 * @param {object} o
 * @param {string|null} o.current        the stored model id (null: the default)
 * @param {Array} o.models               known models: Claude's and ones added earlier
 * @param {object} o.providers           provider -> { label, keyUrl, keyHint, env }
 * @param {object} o.apiKeys             provider -> 'saved' | 'environment' | null
 * @param {string} [o.defaultLabel]      offer "Default" (an agent following the global setting)
 * @param {object} [o.keys]              show the key field (and the custom server's address): { host, onSaved, saveSettings }
 * @param {object} [o.settings]          the computer's settings (the custom server's address and context size)
 * @param {Array} [o.localServers]       shortcuts for the custom server's address
 * @param {(id: string|null) => void} o.onPick   a model (or null for the default) was chosen
 * @param {(models: Array) => void} [o.onModels] the known models changed
 */
export function modelChooser({ current, models, providers, apiKeys, defaultLabel = null, keys = null, settings = {}, localServers = [], onPick, onModels }) {
  let known = models;
  let provider = current ? providerOf(current) : defaultLabel ? '' : 'anthropic';
  const providerSelect = el('select', { 'aria-label': 'Provider' });
  const modelSelect = el('select', { 'aria-label': 'Model' });
  const customInput = el('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Model id' });
  const customRow = el('div', { class: 'row model-custom', hidden: true }, customInput, el('button', { type: 'button', text: 'Use', onclick: () => useCustom() }));
  const note = el('p', { class: 'note' });
  const keyBox = el('div');
  const modelField = el('label', { class: 'field' }, 'Model', modelSelect);

  providerSelect.replaceChildren(
    ...(defaultLabel ? [el('option', { value: '', text: defaultLabel })] : []),
    ...Object.entries(providers).map(([id, p]) => el('option', { value: id, text: PROVIDER_NAMES[id] ?? p.label })),
  );
  providerSelect.value = provider;

  const pick = async (id, meta = null) => {
    try {
      // Remember the name and context size of models from other providers (labels; when to summarize).
      if (id && providerOf(id) !== 'anthropic') {
        known = await api.models.add({ id, label: meta?.label ?? id.replace(/^\w+:/, ''), context: meta?.context ?? undefined });
        onModels?.(known);
      }
      current = id;
      onPick(id);
    } catch (error) {
      note.textContent = cleanError(error);
    }
  };

  const useCustom = () => {
    const raw = customInput.value.trim();
    if (!raw) return;
    pick(/^(openai|openrouter|custom):/.test(raw) ? raw : `${provider}:${raw}`);
    customRow.hidden = true;
  };

  async function renderModels() {
    customRow.hidden = true;
    note.textContent = '';
    const onSaved = (p, source) => {
      apiKeys = { ...apiKeys, [p]: source };
      lists.delete(p);
      keys.onSaved?.(p, source);
      renderModels();
    };
    keyBox.replaceChildren(
      ...(keys && provider === 'custom' ? [endpointFields({ settings, localServers, host: keys.host, saveSettings: async (patch) => {
        settings = await keys.saveSettings(patch);
      }, onChange: () => {
        lists.delete('custom');
        renderModels();
      } })] : []),
      ...(keys && provider ? [keyField(provider, providers[provider], { apiKeys, ...keys, onSaved })] : []),
    );
    modelField.hidden = !provider;
    if (!provider) return;
    modelSelect.disabled = true;
    modelSelect.replaceChildren(el('option', { text: 'Loading models…' }));
    let list = [];
    try {
      list = await modelsFor(provider, known);
    } catch (error) {
      note.textContent =
        provider === 'custom' && !settings.customBaseURL ? (keys ? 'Enter your server’s address below to list its models.' : 'Set your server’s address in Settings first.')
        : provider === 'custom' ? `${cleanError(error)}. Is the server running?`
        : keys && !apiKeys[provider] ? `Save your ${providers[provider].label} key below to list its models.`
        : cleanError(error);
    }
    const here = current && providerOf(current) === provider;
    if (here && !list.some((m) => m.id === current)) list = [{ id: current, label: current.replace(/^\w+:/, '') }, ...list];
    modelSelect.replaceChildren(
      ...(here ? [] : [el('option', { value: '', text: list.length ? 'Choose a model…' : 'No models listed', selected: true })]),
      ...options(provider, list, current),
      ...(provider === 'anthropic' ? [] : [el('option', { value: CUSTOM, text: 'Other model id…' })]),
    );
    modelSelect.disabled = false;
    modelSelect.onchange = () => {
      if (modelSelect.value === CUSTOM) {
        customInput.placeholder = provider === 'openai' ? 'gpt-5' : provider === 'custom' ? 'llama3.1:8b' : 'deepseek/deepseek-chat';
        customRow.hidden = false;
        customInput.focus();
        return;
      }
      if (modelSelect.value) pick(modelSelect.value, list.find((m) => m.id === modelSelect.value));
    };
    if (!note.textContent && provider === 'custom') {
      note.textContent = `${list.length} model${list.length === 1 ? '' : 's'} on ${settings.customBaseURL}. Computer use and web search need Claude.`;
    } else if (!note.textContent && provider !== 'anthropic') {
      note.textContent = !apiKeys[provider] && !keys ? `No ${providers[provider].label} key yet: add one in Settings.` : provider === 'openrouter' ? `${list.length} model${list.length === 1 ? '' : 's'} that can use tools.` : '';
    }
  }

  providerSelect.addEventListener('change', () => {
    provider = providerSelect.value;
    if (!provider) pick(null); // back to the default
    renderModels();
  });
  renderModels();

  return el('div', { class: 'model-chooser' },
    el('div', { class: 'grid-2' }, el('label', { class: 'field' }, 'Provider', providerSelect), modelField),
    customRow,
    note,
    keyBox,
  );
}
