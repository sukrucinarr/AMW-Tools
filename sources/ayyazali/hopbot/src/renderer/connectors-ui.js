// "Connect apps": a catalog of apps agents can use (MCP servers): search,
// category chips, a section per category with Add buttons,
// and a "connected" view to sign in again or remove an app. Apps run in the
// active computer's runtime; sign-ins open in the browser and come back to
// HopBot (src/main/oauth-loopback.js). Apps that only accept OAuth clients
// registered with the vendor (`needsClient` in the catalog) wait at the bottom,
// behind "Use your own OAuth client"; every other app signs in by itself. When an
// app turns HopBot's own registration down, the user can bring their own client.
import { DEVICE, ICONS, el, svg } from './render.js';

const api = window.hopbot;
const CATEGORY_ORDER = ['Password Managers', 'Productivity', 'Communication', 'Design', 'Code', 'Data', 'Sales', 'Marketing', 'Finance', 'Research', 'Support'];
const TILE_COLORS = ['#e8a33d', '#e5735b', '#d4608f', '#8b6cf0', '#4f8ef7', '#45b0a3', '#5cb86a', '#7c8798'];

const cleanError = (error) => String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');

/**
 * The catalog apps that match a search and category: `apps` sign in by themselves
 * (dynamic client registration, an API key, no sign-in or a local command), and
 * `ownClient` apps need an OAuth client the user registered with the vendor.
 */
function browseLists(catalog, { query = '', category = 'All' } = {}) {
  const matches = catalog.filter((e) => (category === 'All' || e.category === category) && (!query || `${e.name} ${e.description} ${e.category}`.toLowerCase().includes(query)));
  return { apps: matches.filter((e) => !e.needsClient), ownClient: matches.filter((e) => e.needsClient) };
}

/** The domains an app's address leaves to the user, like {shop} in https://{shop}/api/mcp. */
const urlParams = (entry) => [...new Set([...String(entry?.remote?.url ?? '').matchAll(/\{(\w+)\}/g)].map((m) => m[1]))];

function paramLabel(key) {
  const words = key.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  const label = /\bdomain$/.test(words) ? words : `${words} domain`;
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/**
 * An app's tile: its logo for catalog apps (app-icons/<icon>.png, the vendor's own
 * icon on a rounded tile), else its initial on a color picked from its name.
 */
function appIcon(name, size = 40, icon = null) {
  if (/^[a-z0-9-]{1,40}$/.test(icon ?? '')) return el('img', { class: 'app-icon', src: `app-icons/${icon}.png`, alt: '', draggable: 'false', style: `width:${size}px;height:${size}px` });
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return el('span', { class: 'app-icon', style: `width:${size}px;height:${size}px;font-size:${Math.round(size * 0.45)}px;background:${TILE_COLORS[h % TILE_COLORS.length]}`, text: name.replace(/[^A-Za-z0-9]/g, '').charAt(0).toUpperCase() || '?' });
}

export function initConnectors({ button, host }) {
  // busy: key -> progress text; cancel: key -> stops waiting for a sign-in in the browser.
  const state = { catalog: [], redirect: '', connected: [], view: 'browse', category: 'All', query: '', form: null, ownClient: false, busy: new Map(), cancel: new Map() };

  const search = el('input', { type: 'search', class: 'apps-search', placeholder: 'Search apps', autocomplete: 'off' });
  const chips = el('div', { class: 'apps-chips' });
  const body = el('div', { class: 'apps-body' });
  const connectedLink = el('button', { type: 'button', class: 'apps-connected-link' });
  const dialog = el('dialog', { class: 'sheet apps-dialog' },
    el('div', { class: 'apps-head' },
      el('h2', { text: 'Connect Apps' }),
      connectedLink,
      el('button', { type: 'button', class: 'icon-button', 'aria-label': 'Close', onclick: () => dialog.close() }, svg(ICONS.close)),
    ),
    el('div', { class: 'apps-toolbar' }, search, el('button', { type: 'button', class: 'btn', text: 'Add custom app', onclick: () => openForm({ custom: true }) })),
    chips,
    body,
  );
  document.body.append(dialog);

  search.addEventListener('input', () => {
    state.query = search.value.trim().toLowerCase();
    state.view = 'browse';
    state.form = null;
    render();
  });
  connectedLink.addEventListener('click', () => {
    state.view = state.view === 'connected' ? 'browse' : 'connected';
    state.form = null;
    render();
  });

  const connectedFor = (entry) => state.connected.find((c) => c.catalogId === entry?.id);
  /** A connected app's tile, with its catalog logo when it came from the catalog. */
  const connectorIcon = (c, size) => appIcon(c.name, size, state.catalog.find((e) => e.id === c.catalogId)?.icon);

  async function loadCatalog() {
    const { catalog, redirect } = await api.connectors.catalog();
    state.catalog = catalog;
    state.redirect = redirect;
  }

  async function refresh() {
    if (!state.catalog.length) await loadCatalog().catch(() => {}); // for the logos on the toolbar button
    try {
      state.connected = await api.connectors.list();
    } catch {
      state.connected = [];
    }
    renderButton();
    if (dialog.open) render();
  }

  function renderButton() {
    const icons = state.connected.slice(0, 3).map((c) => connectorIcon(c, 16));
    button.replaceChildren(el('span', { text: state.connected.length ? `Apps · ${state.connected.length}` : 'Connect apps' }), ...(icons.length ? [el('span', { class: 'apps-button-icons' }, ...icons)] : []));
  }

  // --- browsing -------------------------------------------------------------------------------

  /** What an app is doing right now ("Sign in in your browser…"), with Cancel while a sign-in is open. */
  function busyStatus(key) {
    const busy = state.busy.get(key);
    if (!busy) return null;
    const cancel = state.cancel.get(key);
    return el('span', { class: 'apps-status' }, busy, cancel ? el('button', { type: 'button', class: 'btn', text: 'Cancel', onclick: cancel }) : null);
  }

  function actionFor(entry) {
    const connected = connectedFor(entry);
    const busy = busyStatus(entry.id);
    if (busy) return busy;
    if (!connected) return el('button', { type: 'button', class: 'btn apps-add', text: 'Add', onclick: () => add(entry) });
    if (connected.status === 'needs_auth') return el('button', { type: 'button', class: 'btn apps-add', text: 'Sign in', onclick: () => reconnect(connected) });
    if (connected.status === 'error') return el('button', { type: 'button', class: 'btn apps-add', title: connected.error ?? '', text: 'Retry', onclick: () => reconnect(connected) });
    // Connected, or added and not yet used since HopBot started: it connects when an agent needs it.
    return el('span', { class: 'apps-status ok' }, svg(ICONS.check), 'Added');
  }

  function row(entry) {
    const connected = connectedFor(entry);
    const error = connected?.status === 'error' ? connected.error : null;
    const about = entry.notes ? `${entry.description}\n\n${entry.notes}` : entry.description;
    return el('div', { class: 'apps-row', title: error ? `${error}\n\n${about}` : about },
      appIcon(entry.name, 40, entry.icon),
      el('div', { class: 'apps-text' }, el('b', { text: entry.name }), el('span', { class: error ? 'error' : '', text: error ?? entry.description })),
      actionFor(entry),
    );
  }

  function renderChips() {
    const categories = CATEGORY_ORDER.filter((c) => state.catalog.some((e) => e.category === c && (state.ownClient || !e.needsClient)));
    chips.replaceChildren(...['All', ...categories].map((name) =>
      el('button', { type: 'button', class: `apps-chip${state.category === name ? ' active' : ''}`, text: name, onclick: () => { state.category = name; state.view = 'browse'; state.form = null; render(); } })));
  }

  /** The developer option: apps that need an OAuth client registered with the vendor. */
  function ownClientSection(apps) {
    const toggle = el('input', { type: 'checkbox', checked: state.ownClient, onchange: () => { state.ownClient = toggle.checked; render(); } });
    const names = apps.slice(0, 3).map((e) => e.name).join(', ');
    return el('section', { class: 'apps-section' },
      el('h3', { text: 'Use your own OAuth client' }),
      el('label', { class: 'toggle' }, toggle, el('span', { class: 'switch', 'aria-hidden': 'true' }), `Show ${apps.length} more app${apps.length === 1 ? '' : 's'} for developers (${names}${apps.length > 3 ? '…' : ''})`),
      state.ownClient ? [
        el('p', { class: 'apps-note', text: 'These apps only accept sign-ins from OAuth apps registered with them. Register one in the app’s developer console with this redirect URL, then click Add and paste its client ID:' }),
        el('code', { class: 'apps-code', text: state.redirect }),
        el('div', { class: 'apps-grid' }, ...apps.map(row)),
      ] : null,
    );
  }

  function renderBrowse() {
    const { apps, ownClient } = browseLists(state.catalog, state);
    if (!apps.length && !ownClient.length) return body.replaceChildren(el('p', { class: 'apps-empty', text: 'No apps match. You can add any MCP server with "Add custom app".' }));
    const parts = [];
    if (!apps.length) parts.push(el('p', { class: 'apps-empty', text: 'No ready-to-use apps match.' }));
    else if (state.query || state.category !== 'All') parts.push(el('div', { class: 'apps-grid' }, ...apps.map(row)));
    else {
      parts.push(...CATEGORY_ORDER.filter((c) => apps.some((e) => e.category === c)).map((category) =>
        el('section', { class: 'apps-section' }, el('h3', { text: category }), el('div', { class: 'apps-grid' }, ...apps.filter((e) => e.category === category).map(row)))));
    }
    if (ownClient.length) parts.push(ownClientSection(ownClient));
    body.replaceChildren(...parts);
  }

  function renderConnected() {
    if (!state.connected.length) return body.replaceChildren(el('p', { class: 'apps-empty', text: 'No apps connected yet.' }));
    const statusText = { connected: (c) => `Connected · ${c.tools ?? 0} tools`, needs_auth: () => 'Needs sign-in', error: (c) => `Error: ${c.error ?? 'unknown'}`, connecting: () => 'Connecting…', disconnected: () => 'Connects when an agent uses it' };
    body.replaceChildren(el('div', { class: 'apps-list' }, ...state.connected.map((c) =>
      el('div', { class: 'apps-row', title: c.error ?? '' },
        connectorIcon(c, 40),
        el('div', { class: 'apps-text' }, el('b', { text: c.name }), el('span', { class: c.status === 'error' ? 'error' : '', text: (statusText[c.status] ?? statusText.disconnected)(c) }), el('span', { class: 'apps-where', text: c.url ?? c.command ?? '' })),
        busyStatus(c.catalogId ?? c.id) ?? el('div', { class: 'apps-actions' },
          el('button', { type: 'button', class: 'btn', text: c.status === 'needs_auth' ? 'Sign in' : 'Reconnect', onclick: () => reconnect(c) }),
          el('button', { type: 'button', class: 'btn danger', text: 'Remove', onclick: () => remove(c) }),
        ),
      ))));
  }

  // --- adding ---------------------------------------------------------------------------------

  /** What the user must enter before an app can connect, or null to connect right away. */
  function needsForm(entry) {
    if (!entry.remote) return true; // a local app runs a command: show it and ask for its secrets
    return entry.remote.auth === 'api_key' || Boolean(entry.needsClient) || urlParams(entry).length > 0;
  }

  function add(entry) {
    if (needsForm(entry)) openForm({ entry });
    else connect({ catalogId: entry.id }, entry);
  }

  // Re-rendering a form would clear what the user typed; show progress on its button instead.
  function showBusy(key, text) {
    state.busy.set(key, text);
    const submit = state.view === 'form' ? body.querySelector('.apps-form button[type="submit"]') : null;
    if (submit) {
      submit.textContent = text;
      submit.disabled = true;
    } else render();
  }

  /**
   * Adds or reconnects an app (`start` asks the runtime), signing in in the browser if
   * it asks. Returns the vendor's error when the app turned HopBot's own OAuth client
   * down and the user's own client could work instead, else null.
   */
  async function attempt(start, entry, key, ownClient) {
    let result = await start();
    if (result.authUrl) {
      let cancel;
      const cancelled = new Promise((_, reject) => { cancel = () => reject(Object.assign(new Error('Sign-in cancelled.'), { cancelled: true })); });
      state.cancel.set(key, cancel);
      showBusy(key, 'Sign in in your browser…');
      try {
        result = await Promise.race([api.connectors.authorize(result.authUrl), cancelled]);
      } catch (error) {
        // Apps that only take clients they approved may refuse at their sign-in page instead.
        if (!entry?.mayNeedClient || ownClient) throw error;
        return error.cancelled ? `${entry.name} didn’t finish signing in. If it showed an error instead, it may only accept apps it has approved.` : cleanError(error);
      } finally {
        state.cancel.delete(key);
      }
    }
    if (result?.needsClient && entry) return result.error;
    if (result?.error) throw new Error(result.error);
    return null;
  }

  /** After an attempt: the own-client form if the app refused HopBot, else the latest list. */
  async function settle(entry, refused) {
    if (refused) {
      state.form = { entry, refused };
      state.view = 'form';
      await refresh();
    } else if (state.view === 'form' && state.form) {
      // Keep the form (and what was typed) on screen after an error.
      state.connected = await api.connectors.list().catch(() => state.connected);
      renderButton();
    } else await refresh();
  }

  async function connect(spec, entry) {
    const key = entry?.id ?? 'custom';
    showBusy(key, 'Connecting…');
    let refused = null;
    try {
      // The user's own client replaces the attempt the app turned down.
      const old = state.form?.refused ? connectedFor(entry) : null;
      if (old) await api.connectors.remove(old.id);
      refused = await attempt(() => api.connectors.add(spec), entry, key, Boolean(spec.clientId));
      if (!refused) state.form = null;
    } catch (error) {
      if (!error.cancelled) alert(cleanError(error));
      const submit = body.querySelector('.apps-form button[type="submit"]');
      if (submit) {
        submit.textContent = 'Connect';
        submit.disabled = false;
      }
    } finally {
      state.busy.delete(key);
      await settle(entry, refused);
    }
  }

  async function reconnect(connector) {
    const entry = state.catalog.find((e) => e.id === connector.catalogId) ?? null;
    const key = connector.catalogId ?? connector.id;
    showBusy(key, 'Connecting…');
    let refused = null;
    try {
      refused = await attempt(() => api.connectors.connect(connector.id), entry, key, false);
    } catch (error) {
      if (!error.cancelled) alert(cleanError(error));
    } finally {
      state.busy.delete(key);
      await settle(entry, refused);
    }
  }

  async function remove(connector) {
    if (!confirm(`Remove ${connector.name}? Agents will no longer be able to use it, and its sign-in is deleted from HopBot.`)) return;
    try {
      await api.connectors.remove(connector.id);
    } catch (error) {
      alert(cleanError(error));
    }
    await refresh();
  }

  function field(label, input, hint) {
    return el('label', { class: 'field' }, label, input, hint ? el('span', { class: 'field-hint', text: hint }) : null);
  }

  function openForm(form) {
    state.form = form;
    state.view = 'form';
    render();
  }

  function renderForm() {
    const { entry, custom, refused } = state.form;
    const where = host()?.kind === 'server' ? `on ${host().name}` : `on this ${DEVICE}`;
    const parts = [];
    const values = {};
    const input = (name, attrs = {}) => (values[name] = el('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', ...attrs }));
    const clientFields = () => [field('Client ID', input('clientId', { required: true })), field('Client secret (if it has one)', input('clientSecret', { type: 'password' }))];
    if (custom) {
      const kind = el('select', {}, el('option', { value: 'remote', text: 'Remote server (URL)' }), el('option', { value: 'local', text: 'Local command' }));
      const auth = el('select', {}, el('option', { value: 'oauth', text: 'Sign in (OAuth)' }), el('option', { value: 'api_key', text: 'API key' }), el('option', { value: 'none', text: 'None' }));
      values.kind = kind;
      values.auth = auth;
      const remote = el('div', {}, field('Server URL', input('url', { placeholder: 'https://example.com/mcp' })), field('Sign-in', auth),
        field('API key (for API key sign-in)', input('apiKey', { type: 'password' })), field('Header (optional)', input('header', { placeholder: 'Authorization' }), 'Sent as "Bearer <key>" in Authorization unless you name another header.'),
        field('OAuth client ID (optional)', input('clientId'), `Only if the app requires your own client. Redirect URL: ${state.redirect}`), field('OAuth client secret (optional)', input('clientSecret', { type: 'password' })));
      const local = el('div', { hidden: true }, field('Command', input('command', { placeholder: 'npx -y @example/mcp-server' }), `Runs ${where} with the arguments after the first word.`),
        field('Environment variables (optional)', (values.env = el('textarea', { rows: 3, placeholder: 'API_TOKEN=…' })), 'One NAME=value per line. Stored securely, not in plain settings.'));
      kind.addEventListener('change', () => { remote.hidden = kind.value !== 'remote'; local.hidden = kind.value !== 'local'; });
      parts.push(field('Name', input('name', { placeholder: 'e.g. Trello' })), field('Type', kind), remote, local);
    } else {
      for (const key of urlParams(entry)) parts.push(field(paramLabel(key), input(`param:${key}`, { placeholder: 'example.com', required: true }), `Goes in ${entry.name}’s address: ${entry.remote.url}`));
      if (refused) {
        parts.push(el('div', { class: 'error-card', text: refused }),
          el('p', { class: 'apps-note', text: `${entry.name} may only accept apps it has approved. If you have your own OAuth client for it, register this redirect URL with it and paste its details:` }),
          el('code', { class: 'apps-code', text: state.redirect }), ...clientFields());
      } else if (entry.remote?.auth === 'api_key') {
        parts.push(field('API key', input('apiKey', { type: 'password' }), `From your ${entry.name} account settings. Stored securely ${where}.`));
      } else if (entry.needsClient) {
        parts.push(el('p', { class: 'apps-note', text: `${entry.name} only accepts sign-ins from apps registered with it. Create an OAuth client in its developer console with this redirect URL, then paste its details:` }),
          el('code', { class: 'apps-code', text: state.redirect }), ...clientFields());
      } else if (entry.local && !entry.remote) {
        parts.push(el('p', { class: 'apps-note', text: `${entry.name} runs as a program ${where}:` }), el('code', { class: 'apps-code', text: [entry.local.command, ...entry.local.args].join(' ') }));
        for (const variable of entry.local.env.filter((v) => v.secret)) parts.push(field(variable.name, input(`env:${variable.name}`, { type: 'password' })));
        if (!entry.local.env.some((v) => v.secret)) parts.push(el('p', { class: 'apps-note', text: 'Only connect programs you trust: they run with your account’s access.' }));
      }
    }
    const submit = async (event) => {
      event.preventDefault();
      const get = (name) => values[name]?.value?.trim() ?? '';
      const prefixed = (prefix) => Object.fromEntries(Object.entries(values).filter(([k]) => k.startsWith(prefix)).map(([k, v]) => [k.slice(prefix.length), v.value.trim()]));
      let spec;
      if (custom) {
        if (get('kind') === 'local') {
          const [command, ...args] = get('command').split(/\s+/).filter(Boolean);
          const env = Object.fromEntries(get('env').split('\n').map((l) => l.trim()).filter((l) => l.includes('=')).map((l) => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim()]));
          spec = { name: get('name'), command, args, env };
        } else {
          spec = { name: get('name'), url: get('url'), auth: get('auth'), apiKey: get('apiKey'), header: get('header') || undefined, clientId: get('clientId') || undefined, clientSecret: get('clientSecret') || undefined };
        }
      } else {
        spec = { catalogId: entry.id, apiKey: get('apiKey') || undefined, clientId: get('clientId') || undefined, clientSecret: get('clientSecret') || undefined, env: prefixed('env:'), urlParams: prefixed('param:') };
      }
      await connect(spec, entry ?? null);
      if (!state.form) {
        state.view = custom ? 'connected' : 'browse';
        render();
      }
    };
    body.replaceChildren(el('form', { class: 'apps-form', onsubmit: submit },
      el('div', { class: 'apps-form-head' }, appIcon(entry?.name ?? 'Custom', 36, entry?.icon), el('div', {}, el('b', { text: entry?.name ?? 'Custom app' }), el('span', { text: entry?.description ?? 'Any MCP server, remote or local.' }))),
      ...parts,
      entry?.docs ? el('a', { class: 'apps-docs', href: entry.docs, onclick: (e) => { e.preventDefault(); api.ui.openExternal(entry.docs); }, text: `${entry.name} setup docs` }) : null,
      el('footer', {},
        el('button', { type: 'button', class: 'btn', text: 'Back', onclick: () => { state.form = null; state.view = 'browse'; render(); } }),
        el('button', { type: 'submit', class: 'btn primary', text: state.busy.get(entry?.id ?? 'custom') ?? 'Connect' }),
      ),
    ));
  }

  function render() {
    connectedLink.replaceChildren(...state.connected.slice(0, 4).map((c) => connectorIcon(c, 20)), el('span', { text: state.view === 'connected' ? 'Browse apps' : `${state.connected.length} connected` }), svg(ICONS.chevron));
    renderChips();
    chips.hidden = state.view !== 'browse';
    if (state.view === 'connected') renderConnected();
    else if (state.view === 'form' && state.form) renderForm();
    else renderBrowse();
  }

  async function open() {
    try {
      await loadCatalog();
    } catch (error) {
      alert(cleanError(error));
      return;
    }
    state.view = 'browse';
    state.form = null;
    await refresh();
    render();
    dialog.showModal();
    search.focus();
  }

  button.addEventListener('click', open);
  api.connectors.onChanged(() => refresh());
  return { refresh, open };
}
