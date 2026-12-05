// The only bridge between HopBot's sandboxed renderers and the main process.
// Runtime operations go through one channel ('rt:call') to whichever computer is
// active (This Mac or a server); the main process checks every method name.
const { contextBridge, ipcRenderer } = require('electron');

function subscribe(channel, callback) {
  const listener = (_event, payload) => callback(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
}

const call = (method, ...params) => ipcRenderer.invoke('rt:call', method, params);

contextBridge.exposeInMainWorld('hopbot', {
  platform: process.platform,
  state: () => call('state.get'),
  settings: {
    update: (patch) => call('settings.update', patch),
    setApiKey: (key, provider) => call('settings.setApiKey', key, provider),
    chooseWorkspace: () => ipcRenderer.invoke('local:choose-workspace'),
  },
  models: {
    available: (provider) => call('models.available', provider),
    add: (model) => call('models.add', model),
    remove: (id) => call('models.remove', id),
  },
  client: {
    get: () => ipcRenderer.invoke('client:get'),
    update: (patch) => ipcRenderer.invoke('client:update', patch),
  },
  agents: {
    list: () => call('agents.list'),
    create: (fields) => call('agents.create', fields),
    update: (id, fields) => call('agents.update', id, fields),
    remove: (id) => ipcRenderer.invoke('agents:confirm-delete', id),
    details: (id) => call('agents.details', id),
    saveSkill: (id, skill) => call('agents.saveSkill', id, skill),
    deleteSkill: (id, slug) => call('agents.deleteSkill', id, slug),
    addDocs: (id) => ipcRenderer.invoke('agents:add-docs', id),
    importSkills: (id) => ipcRenderer.invoke('agents:import-skills', id),
    deleteDoc: (id, name) => call('agents.deleteDoc', id, name),
    readMemory: (id, path) => call('agents.readMemory', id, path),
    deleteMemory: (id, path) => call('agents.deleteMemory', id, path),
    showMenu: (id) => ipcRenderer.invoke('agents:menu', id),
    onChanged: (callback) => subscribe('agents:changed', callback),
  },
  sections: {
    create: (name) => call('sections.create', name),
    update: (id, fields) => call('sections.update', id, fields),
    remove: (id) => call('sections.delete', id),
    showMenu: (id) => ipcRenderer.invoke('sections:menu', id),
  },
  threads: {
    list: () => call('threads.list'),
    get: (agentId) => call('threads.get', agentId),
    markRead: (agentId) => call('threads.markRead', agentId),
    onChanged: (callback) => subscribe('threads:changed', callback),
  },
  agent: {
    send: (agentId, payload) => call('agent.send', agentId, payload),
    stop: (agentId) => call('agent.stop', agentId),
    running: () => call('agent.running'),
    onEvent: (callback) => subscribe('agent:event', callback),
  },
  // Large attachments, sent in pieces while the user types (see src/core/uploads.js).
  uploads: {
    begin: (info) => call('uploads.begin', info),
    chunk: (uploadId, offset, data) => call('uploads.chunk', uploadId, offset, data),
    finish: (uploadId) => call('uploads.finish', uploadId),
    cancel: (uploadId) => call('uploads.cancel', uploadId),
  },
  routines: {
    list: (agentId) => call('routines.list', agentId),
    update: (id, patch) => call('routines.update', id, patch),
    remove: (id) => call('routines.delete', id),
    onChanged: (callback) => subscribe('routines:changed', callback),
  },
  tasks: {
    list: (agentId) => call('tasks.list', agentId),
    stop: (taskId) => call('tasks.stop', taskId),
    onChanged: (callback) => subscribe('tasks:changed', callback),
  },
  questions: {
    respond: (id, answer) => call('questions.respond', id, answer),
    onRequest: (callback) => subscribe('question:request', callback),
    onResolved: (callback) => subscribe('question:resolved', callback),
  },
  approvals: {
    respond: (id, decision) => call('approvals.respond', id, decision),
    pending: () => call('approvals.pending'),
    onRequest: (callback) => subscribe('approval:request', callback),
    onResolved: (callback) => subscribe('approval:resolved', callback),
  },
  connectors: {
    catalog: () => call('connectors.catalog'),
    list: () => call('connectors.list'),
    add: (spec) => call('connectors.add', spec),
    connect: (id) => call('connectors.connect', id),
    remove: (id) => call('connectors.remove', id),
    authorize: (authUrl) => ipcRenderer.invoke('connectors:authorize', authUrl),
    onChanged: (callback) => subscribe('connectors:changed', callback),
  },
  dictation: {
    start: (locale) => ipcRenderer.invoke('dictation:start', locale),
    stop: () => ipcRenderer.invoke('dictation:stop'),
    cancel: () => ipcRenderer.invoke('dictation:cancel'),
    openSettings: (kind) => ipcRenderer.invoke('dictation:open-settings', kind),
    onEvent: (callback) => subscribe('dictation:event', callback),
  },
  images: {
    toJpeg: (data) => ipcRenderer.invoke('images:to-jpeg', data),
  },
  files: {
    stat: (agentId, file) => call('files.stat', agentId, file),
    read: (agentId, file, offset, length) => call('files.read', agentId, file, offset, length),
    save: (agentId, file) => ipcRenderer.invoke('files:save', agentId, file),
    open: (agentId, file) => ipcRenderer.invoke('files:open', agentId, file),
    reveal: (agentId, file, savedPath) => ipcRenderer.invoke('files:reveal', agentId, file, savedPath),
  },
  computers: {
    list: () => ipcRenderer.invoke('computers:list'),
    activate: (id) => ipcRenderer.invoke('computers:activate', id),
    probe: (target) => ipcRenderer.invoke('computers:probe', target),
    newKey: () => ipcRenderer.invoke('computers:new-key'),
    chooseKey: (passphrase) => ipcRenderer.invoke('computers:choose-key', passphrase),
    install: (request) => ipcRenderer.invoke('computers:install', request),
    addDirect: (request) => ipcRenderer.invoke('computers:add-direct', request),
    update: (id) => ipcRenderer.invoke('computers:update', id),
    logs: (id) => ipcRenderer.invoke('computers:logs', id),
    phoneSetup: (id) => ipcRenderer.invoke('computers:phone-setup', id),
    phoneServe: (id) => ipcRenderer.invoke('computers:phone-serve', id),
    phoneTailscale: (id, step) => ipcRenderer.invoke('computers:phone-tailscale', id, step),
    phoneQr: (id, url) => ipcRenderer.invoke('computers:phone-qr', id, url),
    phoneCopy: (id, url) => ipcRenderer.invoke('computers:phone-copy', id, url),
    phoneCheck: (id, url) => ipcRenderer.invoke('computers:phone-check', id, url),
    remove: (id) => ipcRenderer.invoke('computers:remove', id),
    onProgress: (callback) => subscribe('computers:progress', callback),
    onStatus: (callback) => subscribe('connection:status', callback),
    onReconnected: (callback) => subscribe('runtime:reconnected', callback),
  },
  screen: {
    capture: () => ipcRenderer.invoke('screen:capture'),
    // A server's shared screen (Computer tab).
    state: (agentId) => ipcRenderer.invoke('screen:state', agentId),
    start: (agentId) => ipcRenderer.invoke('screen:start', agentId),
    open: (mode, agentId) => ipcRenderer.invoke('screen:open', mode, agentId),
    takeControl: (agentId) => ipcRenderer.invoke('screen:take-control', agentId),
    releaseControl: (agentId) => ipcRenderer.invoke('screen:release-control', agentId),
    onState: (callback) => subscribe('screen:state', callback),
    onAction: (callback) => subscribe('computer:action', callback),
  },
  permissions: {
    get: () => ipcRenderer.invoke('permissions:get'),
    request: (kind) => ipcRenderer.invoke('permissions:request', kind),
  },
  ui: {
    onCommand: (callback) => subscribe('ui:command', callback),
    showMain: () => ipcRenderer.invoke('window:show-main'),
    isFullScreen: () => ipcRenderer.invoke('window:is-full-screen'),
    setFullScreen: (on) => ipcRenderer.invoke('window:set-full-screen', on),
    onFullScreen: (callback) => subscribe('window:full-screen', callback),
    openExternal: (url) => ipcRenderer.invoke('shell:open-external', url),
    copy: (text) => ipcRenderer.invoke('clipboard:write', text),
  },
});
