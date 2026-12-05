// Computers: the switcher at the top of the sidebar, the list in Settings, and
// the Add-a-computer wizard (install over SSH, or connect to a running server).
import { DEVICE } from './render.js';

const $ = (id) => document.getElementById(id);

export function initComputers({ api, el, svg, ICONS, cleanError, onSwitched, beforeSwitch, onStatus }) {
  let data = { active: 'local', computers: [], status: { state: 'online' } };
  let target = null; // the SSH form's values while the wizard runs
  let pendingKey = null; // { keyRef, publicKey } for a HopBot-made key
  let fileKey = null; // { keyRef, file } for the user's own key
  let installed = null;

  const activeComputer = () => data.computers.find((c) => c.id === data.active) ?? data.computers[0];

  // --- sidebar switcher ----------------------------------------------------------

  function dot(state) {
    return el('i', { class: `conn-dot ${state}`, title: state === 'online' ? 'Connected' : state === 'connecting' ? 'Connecting…' : 'Not connected' });
  }

  function renderSwitch() {
    const current = activeComputer();
    $('computer-switch').replaceChildren(
      svg(current?.kind === 'local' ? ICONS.laptop : ICONS.server),
      el('span', { class: 'computer-name', text: current?.name ?? `This ${DEVICE}` }),
      dot(data.status?.state ?? 'online'),
      svg(ICONS.chevron),
    );
  }

  function renderMenu() {
    const items = data.computers.map((c) =>
      el('button', { class: `computer-item${c.id === data.active ? ' active' : ''}`, type: 'button', role: 'menuitemradio', 'aria-checked': String(c.id === data.active), onclick: () => switchTo(c.id) },
        svg(c.kind === 'local' ? ICONS.laptop : ICONS.server),
        el('span', { class: 'computer-text' }, el('b', { text: c.name }), el('span', { text: c.kind === 'local' ? `Agents run on this ${DEVICE}` : c.kind === 'ssh' ? `${c.username}@${c.host}` : c.url })),
        c.id === data.active ? svg(ICONS.check) : null,
      ),
    );
    $('computer-menu').replaceChildren(
      ...items,
      el('div', { class: 'menu-sep' }),
      el('button', { class: 'computer-item', type: 'button', role: 'menuitem', onclick: () => { toggleMenu(false); openWizard(); } }, svg(ICONS.plus), el('span', { class: 'computer-text' }, el('b', { text: 'Add a computer…' }), el('span', { text: 'A VPS or any Linux machine' }))),
    );
  }

  function toggleMenu(open = $('computer-menu').hidden) {
    renderMenu();
    $('computer-menu').hidden = !open;
    $('computer-switch').setAttribute('aria-expanded', String(open));
  }

  async function switchTo(id) {
    toggleMenu(false);
    if (id === data.active) return;
    await beforeSwitch?.();
    data = await api.computers.activate(id);
    renderSwitch();
    report(data.status);
    if (id === 'local') onSwitched(); // a server reloads once it connects (runtime:reconnected)
  }

  function report(status) {
    const current = activeComputer();
    data.status = status;
    renderSwitch();
    onStatus({ ...status, name: current?.name });
  }

  // --- settings list ------------------------------------------------------------------

  async function renderList() {
    data = await api.computers.list();
    renderSwitch();
    const rows = data.computers.map((c) =>
      el('div', { class: 'computer-row' },
        svg(c.kind === 'local' ? ICONS.laptop : ICONS.server),
        el('span', { class: 'computer-text' },
          el('b', { text: c.name }),
          el('span', { text: c.kind === 'local' ? `Agents on this ${DEVICE}` : [c.kind === 'ssh' ? `${c.username}@${c.host}` : c.url, c.version ? `v${c.version}` : null].filter(Boolean).join(' · ') }),
        ),
        c.id === data.active ? el('span', { class: 'active-tag', text: 'In use' }) : el('button', { class: 'btn small', type: 'button', onclick: async () => { await switchTo(c.id); renderList(); }, text: 'Use' }),
        c.kind === 'ssh' ? el('button', { class: 'btn small', type: 'button', title: 'Update HopBot on this server', onclick: () => runUpdate(c) }, 'Update') : null,
        c.kind === 'ssh' ? el('button', { class: 'btn small', type: 'button', onclick: () => showLogs(c) }, 'Logs') : null,
        c.kind === 'local' ? null : el('button', { class: 'btn small', type: 'button', title: 'Show a QR code for the HopBot phone app', onclick: () => openPhone(c) }, 'Pair phone'),
        c.kind === 'local' ? null : el('button', { class: 'row-x', type: 'button', title: `Remove ${c.name}`, onclick: async () => { data = await api.computers.remove(c.id); renderList(); onSwitched(); } }, svg(ICONS.close)),
      ),
    );
    $('computer-list').replaceChildren(...rows);
  }

  async function showLogs(c) {
    $('logs-heading').textContent = `${c.name}: server logs`;
    $('logs-text').textContent = 'Loading…';
    $('logs-dialog').showModal();
    try {
      $('logs-text').textContent = (await api.computers.logs(c.id)) || '(empty)';
    } catch (error) {
      $('logs-text').textContent = cleanError(error);
    }
  }

  async function runUpdate(c) {
    openWizard('progress');
    $('wizard-title').textContent = `Update ${c.name}`;
    resetProgress();
    try {
      await api.computers.update(c.id);
      finishProgress({ computer: c, updated: true });
    } catch (error) {
      failProgress(error, { canGoBack: false });
    }
    renderList();
  }

  // --- pair a phone -------------------------------------------------------------------------
  // Phones reach a server at an address of their own: Tailscale Serve's
  // private HTTPS address (which HopBot can set up on SSH servers, installing
  // Tailscale if need be), or a proxy's. A server set up with a relay of its own
  // offers that too. The QR code (made in the main process, which keeps the
  // token) packs the way in and the server's access token.

  let phone = null; // { computer, setup, seq, timer, mode: 'relay' | 'address' }

  const relayReady = (setup) => Boolean(setup?.relay?.enabled && setup.relay.host);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const SIGN_IN_WAIT_MS = 15 * 60_000;

  /** Text with its https:// links made clickable (they open in the browser). */
  function linkified(text) {
    return String(text).split(/(https:\/\/\S+?)(?=[.,)]?(?:\s|$))/).map((part, i) => (i % 2 ? el('a', { href: part, target: '_blank', rel: 'noreferrer', text: part }) : part));
  }

  function phoneMessage(id, text, tone) {
    if (id === 'phone-error') $(id).replaceChildren(...linkified(text ?? ''));
    else $(id).textContent = text ?? '';
    if (id === 'phone-check') $(id).className = `phone-check${tone ? ` ${tone}` : ''}`;
    if (id === 'phone-error') $(id).hidden = !text;
  }

  function phonePlaceholder(text) {
    $('phone-qr').replaceChildren(el('span', { class: 'placeholder', text }));
    $('phone-steps').hidden = true;
    $('phone-copy').disabled = true;
    phoneMessage('phone-check', '');
  }

  function renderPhoneHint() {
    const hint = $('phone-hint');
    hint.hidden = false;
    if (!phone.setup) return hint.replaceChildren('Looking for an address your phone can reach…');
    hint.replaceChildren(...phoneAddressHint(phone.setup));
  }

  const tailscaleButton = (label) => el('button', { class: 'btn small', type: 'button', id: 'phone-tailscale', onclick: setUpTailscale }, label);

  function phoneAddressHint(setup) {
    if (setup.kind === 'direct') return ['Use the server’s address on a network your phone is on too, such as its Tailscale name or IP, or its LAN address.'];
    const ts = setup.tailscale;
    if (ts?.servedUrl) return [el('span', {}, 'Tailscale gives this server a private HTTPS address on your tailnet. On your phone, install ', el('b', { text: 'Tailscale' }), ' and sign in to the same account.')];
    const proxy = el('span', {}, ' Or enter the address of a proxy you run in front of port ', el('code', { text: String(setup.port ?? 7766) }), '.');
    if (ts?.state === 'Running') {
      return [el('span', {}, 'This server is on Tailscale as ', el('b', { text: ts.name }), '. Tailscale Serve gives it a private HTTPS address your phone can use, with no ports opened.'), el('br'), tailscaleButton('Set up Tailscale Serve')];
    }
    const now = !ts
      ? 'HopBot installs Tailscale on the server (this needs sudo), then you sign it in to your Tailscale account.'
      : ts.state === 'NoService'
        ? 'Tailscale is installed on the server but not running; HopBot starts it, then you sign it in.'
        : 'Tailscale is installed on the server; sign it in to your Tailscale account.';
    return [el('span', {}, 'Your phone reaches this server through ', el('b', { text: 'Tailscale' }), ', a private network for your devices: no ports opened. ', now), proxy, el('br'), tailscaleButton('Set up Tailscale')];
  }

  /** While the server waits for its Tailscale sign-in: the link, and that HopBot is waiting. */
  function showSignIn(url) {
    $('phone-hint').replaceChildren(
      el('span', {}, 'Sign the server in to Tailscale (any account; use the same one on your phone). HopBot carries on when you’re done.'),
      el('br'),
      el('a', { class: 'btn small primary', href: url, target: '_blank', rel: 'noreferrer', text: 'Sign in to Tailscale' }),
      el('span', { class: 'phone-waiting', text: ' Waiting for the sign-in…' }),
    );
  }

  /** Install, sign in, then Serve: each step that's still needed, until the server has its address. */
  async function setUpTailscale() {
    const current = phone;
    const id = current.computer.id;
    const step = (label) => {
      const button = $('phone-tailscale');
      if (button) Object.assign(button, { disabled: true, textContent: label });
    };
    const stillOpen = () => phone === current && $('phone-dialog').open;
    phoneMessage('phone-error', null);
    try {
      let ts = current.setup.tailscale;
      if (!ts || ts.state === 'NoService') {
        step('Installing Tailscale on the server…');
        ts = await api.computers.phoneTailscale(id, 'install');
        if (!stillOpen()) return;
      }
      if (ts.state !== 'Running') {
        step('Starting the sign-in…');
        ts = await api.computers.phoneTailscale(id, 'login');
        const deadline = Date.now() + SIGN_IN_WAIT_MS;
        while (ts?.state !== 'Running') {
          if (!stillOpen()) return;
          if (Date.now() > deadline) throw new Error('The sign-in took too long. Try again.');
          if (ts?.authUrl) showSignIn(ts.authUrl);
          await sleep(3000);
          if (!stillOpen()) return;
          ts = await api.computers.phoneTailscale(id, 'status');
        }
        current.setup = { ...current.setup, tailscale: ts };
        renderPhoneHint();
      }
      if (!ts.servedUrl) {
        step('Turning on Tailscale Serve…');
        const { url } = await api.computers.phoneServe(id);
        ts = { ...ts, servedUrl: url };
      }
      if (!stillOpen()) return;
      current.setup = { ...current.setup, tailscale: ts, url: ts.servedUrl };
      renderPhoneHint();
      $('phone-url').value = ts.servedUrl;
      renderPhoneQr();
    } catch (error) {
      if (phone !== current) return;
      renderPhoneHint();
      phoneMessage('phone-error', cleanError(error));
    }
  }

  /** Shows the relay's code, or the address field and its code. */
  function setPhoneMode(mode) {
    phone.mode = mode;
    $('phone-address').hidden = mode !== 'address';
    const toggle = $('phone-mode');
    toggle.hidden = !relayReady(phone.setup);
    toggle.textContent = mode === 'relay' ? 'Use an address instead (Tailscale or a proxy)' : 'Use the server’s relay instead';
    if (mode === 'relay') return renderPhoneQr();
    renderPhoneHint();
    if (phone.setup?.url && !$('phone-url').value.trim()) $('phone-url').value = phone.setup.url;
    if ($('phone-url').value.trim()) renderPhoneQr();
    else phonePlaceholder('Enter the address above to show the code.');
  }

  async function openPhone(c) {
    clearTimeout(phone?.timer);
    phone = { computer: c, setup: null, seq: 0, timer: null, mode: null };
    $('phone-heading').textContent = `Pair a phone with ${c.name}`;
    $('phone-url').value = '';
    $('phone-address').hidden = true;
    $('phone-mode').hidden = true;
    phoneMessage('phone-error', null);
    phonePlaceholder('Getting the code…');
    if (!$('phone-dialog').open) $('phone-dialog').showModal();
    const current = phone;
    try {
      const setup = await api.computers.phoneSetup(c.id);
      if (phone !== current) return;
      phone.setup = setup;
      setPhoneMode(relayReady(setup) ? 'relay' : 'address');
    } catch (error) {
      if (phone !== current) return;
      phone.setup = { kind: c.kind, relay: null, tailscale: null, port: null };
      setPhoneMode('address');
      phoneMessage('phone-error', `Couldn’t check the server: ${cleanError(error)}`);
    }
  }

  /** What the code holds: null for the relay, else the address field's. */
  const phoneTarget = () => (phone.mode === 'relay' ? null : $('phone-url').value.trim());

  async function renderPhoneQr() {
    if (!phone) return;
    const seq = ++phone.seq;
    const url = phoneTarget();
    phoneMessage('phone-error', null);
    if (url === '') return phonePlaceholder('Enter the address above to show the code.');
    try {
      const qr = await api.computers.phoneQr(phone.computer.id, url);
      if (seq !== phone.seq) return;
      $('phone-qr').replaceChildren(el('img', { src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(qr.svg)}`, alt: `QR code for pairing a phone with ${phone.computer.name}` }));
      $('phone-steps').hidden = false;
      $('phone-copy').disabled = false;
      if (url === null) {
        const { state, error } = phone.setup.relay;
        if (state === 'online') phoneMessage('phone-check', 'Ready. Your phone connects through the server’s relay, encrypted end to end.', 'ok');
        else phoneMessage('phone-check', `This server isn’t connected to its relay right now${error ? ` (${error})` : ''}. The code works once it is.`, 'warn');
        return;
      }
      phoneMessage('phone-check', 'Checking the address…');
      const { result } = await api.computers.phoneCheck(phone.computer.id, qr.url);
      if (seq !== phone.seq) return;
      if (result === 'ok') phoneMessage('phone-check', 'This server answers at that address.', 'ok');
      else if (result === 'other') phoneMessage('phone-check', 'A different HopBot server answers at that address.', 'warn');
      else phoneMessage('phone-check', `This ${DEVICE} can’t reach that address. That’s fine if your phone is on a network this ${DEVICE} isn’t.`);
    } catch (error) {
      if (seq !== phone.seq) return;
      phonePlaceholder('The code shows here once the address is right.');
      phoneMessage('phone-error', cleanError(error));
    }
  }

  // --- wizard ----------------------------------------------------------------------------

  function show(step) {
    for (const node of document.querySelectorAll('#computer-dialog .wizard-step')) node.hidden = node.dataset.step !== step;
    const titles = { choose: 'Add a computer', ssh: 'Install on my server', fingerprint: 'Check the server', progress: 'Installing HopBot server', direct: 'Connect to a running server' };
    $('wizard-title').textContent = titles[step] ?? 'Add a computer';
    if (step === 'ssh') ensureNewKey();
  }

  async function ensureNewKey() {
    if (pendingKey) return;
    pendingKey = await api.computers.newKey();
    $('new-public-key').value = pendingKey.publicKey;
  }

  function openWizard(step = 'choose') {
    target = null;
    installed = null;
    for (const id of ['ssh-error', 'direct-error', 'install-error']) $(id).hidden = true;
    show(step);
    if (!$('computer-dialog').open) $('computer-dialog').showModal();
  }

  function authValue() {
    return $('ssh-form').elements.namedItem('auth').value;
  }

  function syncAuthDetails() {
    for (const node of document.querySelectorAll('.auth-detail')) node.hidden = node.dataset.auth !== authValue();
  }

  function formError(id, error) {
    $(id).textContent = cleanError(error);
    $(id).hidden = false;
  }

  async function submitSsh(event) {
    event.preventDefault();
    $('ssh-error').hidden = true;
    const f = $('ssh-form').elements;
    target = {
      host: f.namedItem('host').value.trim(),
      port: Number(f.namedItem('port').value || 22),
      username: f.namedItem('username').value.trim(),
      name: f.namedItem('name').value.trim(),
      copyApiKey: f.namedItem('copyApiKey').checked,
      screen: f.namedItem('screen').checked,
    };
    const auth = authValue();
    if (auth === 'password' && !f.namedItem('password').value) return formError('ssh-error', 'Enter the password.');
    if (auth === 'keyfile' && !fileKey) return formError('ssh-error', 'Choose your key file.');
    const submit = event.submitter;
    submit.disabled = true;
    submit.textContent = 'Connecting…';
    try {
      target.fingerprint = await api.computers.probe({ host: target.host, port: target.port });
      $('fp-host').textContent = `${target.host}${target.port === 22 ? '' : `:${target.port}`}`;
      $('fp-value').textContent = target.fingerprint;
      show('fingerprint');
    } catch (error) {
      formError('ssh-error', error);
    } finally {
      submit.disabled = false;
      submit.textContent = 'Continue';
    }
  }

  function resetProgress() {
    $('install-steps').replaceChildren();
    for (const id of ['install-error', 'install-done', 'install-back', 'install-retry', 'install-close', 'install-switch']) $(id).hidden = true;
  }

  function onProgress(step) {
    const list = $('install-steps');
    let row = list.querySelector(`[data-id="${step.id}"]`);
    if (!row) {
      row = el('li', { 'data-id': step.id }, el('i', { class: 'step-icon' }), el('div', { class: 'step-text' }, el('b'), el('span')));
      list.append(row);
    }
    row.className = `step ${step.state}`;
    row.querySelector('b').textContent = step.label;
    row.querySelector('span').textContent = step.detail ?? '';
  }

  function failProgress(error, { canGoBack = true } = {}) {
    formError('install-error', error);
    $('install-back').hidden = !canGoBack;
    $('install-retry').hidden = !canGoBack;
    $('install-close').hidden = false;
  }

  function finishProgress({ computer, warnings = [], updated = false }) {
    installed = computer;
    const done = $('install-done');
    done.replaceChildren(
      el('b', { text: updated ? `${computer.name} is up to date.` : `${computer.name} is ready.` }),
      el('p', { text: updated ? 'Its agents, conversations and memories were kept.' : `Agents you create there keep working while your ${DEVICE} sleeps. Switch to it to start.` }),
      ...warnings.map((w) => el('p', { class: 'muted', text: w })),
    );
    done.hidden = false;
    $('install-close').hidden = false;
    $('install-switch').hidden = updated || data.active === computer.id;
  }

  async function runInstall() {
    show('progress');
    resetProgress();
    const f = $('ssh-form').elements;
    const choice = authValue();
    const auth =
      choice === 'password'
        ? { type: 'password', password: f.namedItem('password').value }
        : choice === 'keyfile'
          ? { type: 'key', keyRef: fileKey.keyRef, passphrase: f.namedItem('passphrase').value }
          : { type: 'key', keyRef: pendingKey.keyRef };
    try {
      const result = await api.computers.install({ ...target, auth });
      f.namedItem('password').value = '';
      if (choice === 'newkey') pendingKey = null;
      if (choice === 'keyfile') fileKey = null;
      finishProgress(result);
      data = await api.computers.list();
      renderSwitch();
    } catch (error) {
      failProgress(error);
    }
  }

  async function submitDirect(event) {
    event.preventDefault();
    $('direct-error').hidden = true;
    const f = $('direct-form').elements;
    const pairingCode = f.namedItem('pairingCode').value.trim();
    const request = pairingCode ? { pairingCode, name: f.namedItem('name').value.trim() } : { url: f.namedItem('url').value.trim(), token: f.namedItem('token').value.trim(), name: f.namedItem('name').value.trim() };
    const submit = event.submitter;
    submit.disabled = true;
    submit.textContent = 'Connecting…';
    try {
      const { computer } = await api.computers.addDirect(request);
      $('direct-form').reset();
      show('progress');
      resetProgress();
      finishProgress({ computer });
      data = await api.computers.list();
      renderSwitch();
    } catch (error) {
      formError('direct-error', error);
    } finally {
      submit.disabled = false;
      submit.textContent = 'Connect';
    }
  }

  function wire() {
    $('computer-switch').addEventListener('click', (e) => {
      e.stopPropagation();
      toggleMenu();
    });
    document.addEventListener('click', (e) => {
      if (!$('computer-menu').hidden && !$('computer-menu').contains(e.target)) toggleMenu(false);
    });
    $('add-computer').addEventListener('click', () => openWizard());
    $('wizard-close').addEventListener('click', () => $('computer-dialog').close());
    for (const button of document.querySelectorAll('#computer-dialog [data-go]')) button.addEventListener('click', () => show(button.dataset.go));
    for (const radio of document.querySelectorAll('#ssh-form input[name="auth"]')) radio.addEventListener('change', syncAuthDetails);
    $('copy-public-key').addEventListener('click', async () => {
      await navigator.clipboard.writeText($('new-public-key').value);
      $('copy-public-key').textContent = 'Copied';
      setTimeout(() => ($('copy-public-key').textContent = 'Copy public key'), 1500);
    });
    $('choose-key-file').addEventListener('click', async () => {
      try {
        const chosen = await api.computers.chooseKey($('ssh-form').elements.namedItem('passphrase').value);
        if (chosen) {
          fileKey = chosen;
          $('key-file-name').textContent = chosen.file;
          $('ssh-error').hidden = true;
        }
      } catch (error) {
        formError('ssh-error', error);
      }
    });
    $('ssh-form').addEventListener('submit', submitSsh);
    $('direct-form').addEventListener('submit', submitDirect);
    $('phone-url').addEventListener('input', () => {
      if (!phone) return;
      clearTimeout(phone.timer);
      phone.timer = setTimeout(renderPhoneQr, 450);
    });
    $('phone-url').addEventListener('keydown', (event) => {
      if (event.key !== 'Enter') return;
      event.preventDefault(); // Enter would close the dialog form
      clearTimeout(phone?.timer);
      renderPhoneQr();
    });
    $('phone-copy').addEventListener('click', async () => {
      if (!phone) return;
      try {
        await api.computers.phoneCopy(phone.computer.id, phoneTarget());
        $('phone-copy').textContent = 'Copied';
        setTimeout(() => ($('phone-copy').textContent = 'Copy code'), 1500);
      } catch (error) {
        phoneMessage('phone-error', cleanError(error));
      }
    });
    $('phone-mode').addEventListener('click', () => {
      if (phone?.setup) setPhoneMode(phone.mode === 'relay' ? 'address' : 'relay');
    });
    $('phone-dialog').addEventListener('close', () => {
      clearTimeout(phone?.timer);
      phone = null;
    });
    $('fp-trust').addEventListener('click', runInstall);
    $('install-retry').addEventListener('click', runInstall);
    $('install-close').addEventListener('click', () => $('computer-dialog').close());
    $('install-switch').addEventListener('click', async () => {
      $('computer-dialog').close();
      if ($('settings').open) $('settings').close();
      await switchTo(installed.id);
    });
    api.computers.onProgress(onProgress);
    api.computers.onStatus((status) => {
      if (status.id === data.active) report(status);
    });
  }

  return {
    async init() {
      wire();
      data = await api.computers.list();
      renderSwitch();
      report(data.status);
    },
    renderList,
    openWizard,
    toggleMenu,
    /** Opens Pair a phone for a server (the first one when no id is given). */
    async openPhone(id) {
      if (!data.computers.length) data = await api.computers.list();
      const c = data.computers.find((x) => (id ? x.id === id : x.kind !== 'local'));
      if (c) openPhone(c);
    },
  };
}
