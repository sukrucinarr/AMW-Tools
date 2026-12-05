// Agents: named assistants with their own identity, instructions, memories,
// skills and knowledge docs. Plain files under <userData>/agents/<id>/, plus a
// sidebar.json for sidebar sections. No Electron imports, so this is testable.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export const SHAPES = ['pebble', 'drop', 'cloud', 'hex', 'leaf', 'star'];
export const COLORS = {
  amber: '#e8a33d',
  coral: '#ef7357',
  rose: '#e2588d',
  violet: '#8b6cf0',
  blue: '#3d8bf2',
  teal: '#1fb3a5',
  green: '#4dbd68',
  slate: '#7c8798',
};
export const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
export const LIMITS = { name: 52, role: 80, instructions: 8000, sectionName: 40, skillChars: 20_000, docBytes: 256 * 1024 };
export const DOC_EXTENSIONS = ['.md', '.txt', '.csv', '.json', '.yaml', '.yml', '.xml', '.html'];

export class AgentError extends Error {}

const ID_RE = /^[a-f0-9-]{36}$/;

function writeJsonAtomic(file, value) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2));
  fs.renameSync(tmp, file);
}

function cleanText(value, field, max, { required = false } = {}) {
  if (value === undefined || value === null) {
    if (required) throw new AgentError(`${field} is required`);
    return undefined;
  }
  if (typeof value !== 'string') throw new AgentError(`${field} must be text`);
  const text = field === 'instructions' ? value.trim() : value.replace(/\s+/g, ' ').trim();
  if (required && !text) throw new AgentError(`${field} can't be empty`);
  if (text.length > max) throw new AgentError(`${field} must be at most ${max} characters`);
  return text;
}

/**
 * Reads a skill file such as Claude's SKILL.md: YAML front matter with name and
 * description, then Markdown. Returns { title, content } for saveSkill: the name
 * (else the first heading, else `fallbackTitle`) and the text, with the
 * description kept as an opening line.
 */
export function parseSkillFile(text, fallbackTitle = 'Skill') {
  let body = String(text ?? '').replace(/^\uFEFF/, '').trim();
  let name = null;
  let description = null;
  const front = /^---\s*\n([\s\S]*?)\n---\s*(?:\n|$)/.exec(body);
  if (front) {
    body = body.slice(front[0].length).trim();
    for (const line of front[1].split('\n')) {
      const match = /^(name|description)\s*:\s*(.*)$/.exec(line.trim());
      if (match) {
        const value = match[2].trim().replace(/^["']|["']$/g, '');
        if (match[1] === 'name') name = value;
        else description = value;
      }
    }
  }
  const heading = /^#\s+(.+)$/m.exec(body);
  const title = (name || heading?.[1] || fallbackTitle).trim().slice(0, 80);
  // The title becomes the skill's own heading, so drop a leading duplicate.
  if (heading && body.startsWith(heading[0]) && heading[1].trim().toLowerCase() === title.toLowerCase()) body = body.slice(heading[0].length).trim();
  const content = [description && `${description}`, body].filter(Boolean).join('\n\n');
  return { title, content };
}

/** Turns a skill title into a safe file name. */
export function skillSlug(name) {
  const slug = String(name ?? '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60);
  if (!slug) throw new AgentError('skill name must contain letters or numbers');
  return slug;
}

function pickAvatar(seed) {
  const hash = crypto.createHash('sha256').update(seed).digest();
  const colors = Object.keys(COLORS);
  return { shape: SHAPES[hash[0] % SHAPES.length], color: colors[hash[1] % colors.length] };
}

export class AgentStore {
  /**
   * @param {string} dir   the app's userData folder
   * @param {{ modelIds?: string[], isModel?: (id: string) => boolean }} options  allowed per-agent model overrides
   */
  constructor(dir, { modelIds = [], isModel = (id) => modelIds.includes(id) } = {}) {
    this.root = path.join(dir, 'agents');
    this.sidebarFile = path.join(dir, 'sidebar.json');
    this.isModel = isModel;
    fs.mkdirSync(this.root, { recursive: true });
    this.agents = new Map();
    for (const id of fs.readdirSync(this.root)) {
      if (!ID_RE.test(id)) continue;
      try {
        this.agents.set(id, JSON.parse(fs.readFileSync(path.join(this.root, id, 'agent.json'), 'utf8')));
      } catch {
        // a half-written or foreign folder; ignore it
      }
    }
    try {
      this.sidebar = JSON.parse(fs.readFileSync(this.sidebarFile, 'utf8'));
    } catch {
      this.sidebar = { sections: [] };
    }
  }

  // --- agents ------------------------------------------------------------------

  /** Creates the primary "HopBot" agent on first run; returns it. */
  ensurePrimary() {
    const existing = [...this.agents.values()].find((a) => a.primary);
    if (existing) return existing;
    return this.create(
      { name: 'HopBot', role: 'Your main assistant', shape: 'pebble', color: 'amber', pinned: true },
      { primary: true },
    );
  }

  primary() {
    return this.ensurePrimary();
  }

  list() {
    return [...this.agents.values()].sort((a, b) => (b.primary - a.primary) || a.createdAt - b.createdAt || a.name.localeCompare(b.name));
  }

  get(id) {
    const agent = typeof id === 'string' ? this.agents.get(id) : undefined;
    if (!agent) throw new AgentError(`no agent with id ${id}`);
    return agent;
  }

  /** Finds an agent by id or by name (case-insensitive). */
  find(ref) {
    if (typeof ref !== 'string' || !ref.trim()) return null;
    const needle = ref.trim().toLowerCase();
    return this.agents.get(ref.trim()) ?? [...this.agents.values()].find((a) => a.name.toLowerCase() === needle) ?? null;
  }

  #dir(id) {
    if (!ID_RE.test(id)) throw new AgentError('invalid agent id');
    return path.join(this.root, id);
  }

  #save(agent) {
    agent.updatedAt = Date.now();
    fs.mkdirSync(this.#dir(agent.id), { recursive: true });
    writeJsonAtomic(path.join(this.#dir(agent.id), 'agent.json'), agent);
    this.agents.set(agent.id, agent);
    return agent;
  }

  #validate(fields, current = null) {
    const out = {};
    const name = cleanText(fields.name, 'name', LIMITS.name, { required: !current });
    if (name !== undefined) {
      const clash = [...this.agents.values()].find((a) => a.id !== current?.id && a.name.toLowerCase() === name.toLowerCase());
      if (clash) throw new AgentError(`an agent named "${clash.name}" already exists`);
      out.name = name;
    }
    const role = cleanText(fields.role, 'role', LIMITS.role);
    if (role !== undefined) out.role = role;
    const instructions = cleanText(fields.instructions, 'instructions', LIMITS.instructions);
    if (instructions !== undefined) out.instructions = instructions;
    if (fields.shape !== undefined || fields.color !== undefined) {
      const avatar = { ...(current?.avatar ?? {}) };
      if (fields.shape !== undefined) {
        if (!SHAPES.includes(fields.shape)) throw new AgentError(`shape must be one of ${SHAPES.join(', ')}`);
        avatar.shape = fields.shape;
      }
      if (fields.color !== undefined) {
        if (!(fields.color in COLORS)) throw new AgentError(`color must be one of ${Object.keys(COLORS).join(', ')}`);
        avatar.color = fields.color;
      }
      out.avatar = avatar;
    }
    if (fields.model !== undefined) {
      if (fields.model !== null && !this.isModel(fields.model)) throw new AgentError(`unknown model ${fields.model}`);
      out.model = fields.model;
    }
    if (fields.effort !== undefined) {
      if (fields.effort !== null && !EFFORTS.includes(fields.effort)) throw new AgentError(`effort must be one of ${EFFORTS.join(', ')}`);
      out.effort = fields.effort;
    }
    if (fields.pinned !== undefined) out.pinned = Boolean(fields.pinned);
    if (fields.computerUse !== undefined) out.computerUse = Boolean(fields.computerUse);
    if (fields.section !== undefined) out.section = this.#resolveSection(fields.section);
    return out;
  }

  /** `section` may be a section id, a section name (created if new), or null. */
  #resolveSection(section) {
    if (section === null || section === '') return null;
    if (typeof section !== 'string') throw new AgentError('section must be text');
    const byId = this.sidebar.sections.find((s) => s.id === section);
    if (byId) return byId.id;
    const name = cleanText(section, 'section', LIMITS.sectionName, { required: true });
    const byName = this.sidebar.sections.find((s) => s.name.toLowerCase() === name.toLowerCase());
    return (byName ?? this.createSection(name)).id;
  }

  create(fields, { primary = false } = {}) {
    const valid = this.#validate(fields ?? {});
    const id = crypto.randomUUID();
    const avatar = { ...pickAvatar(id), ...(valid.avatar ?? {}) };
    const agent = {
      id,
      name: valid.name,
      role: valid.role ?? '',
      avatar,
      instructions: valid.instructions ?? '',
      model: valid.model ?? null,
      effort: valid.effort ?? null,
      section: valid.section ?? null,
      pinned: valid.pinned ?? false,
      computerUse: valid.computerUse ?? false,
      folder: null, // the agent's workspace folder name, assigned on its first message
      primary,
      createdAt: Date.now(),
    };
    for (const sub of ['memories', 'skills', 'docs']) fs.mkdirSync(path.join(this.#dir(id), sub), { recursive: true });
    return this.#save(agent);
  }

  update(id, fields) {
    const agent = this.get(id);
    const valid = this.#validate(fields ?? {}, agent);
    return this.#save({ ...agent, ...valid });
  }

  /**
   * Gives the agent a workspace folder name under `base`, once. The primary agent
   * works in `base` itself; other agents get a folder named after them, chosen
   * so it doesn't collide with another agent's or an existing folder.
   */
  assignFolder(id, base) {
    const agent = this.get(id);
    if (agent.folder !== null && agent.folder !== undefined) return agent.folder;
    let folder = '';
    if (!agent.primary) {
      let stem = 'agent';
      try {
        stem = skillSlug(agent.name);
      } catch {
        // a name with no letters or digits, e.g. emoji only
      }
      const taken = new Set([...this.agents.values()].map((a) => a.folder).filter(Boolean));
      folder = stem;
      for (let n = 2; taken.has(folder) || fs.existsSync(path.join(base, folder)); n++) folder = `${stem}-${n}`;
    }
    this.#save({ ...agent, folder });
    return folder;
  }

  delete(id) {
    const agent = this.get(id);
    if (agent.primary) throw new AgentError(`${agent.name} is the primary agent and can't be deleted`);
    fs.rmSync(this.#dir(id), { recursive: true, force: true });
    this.agents.delete(id);
  }

  // --- sidebar sections --------------------------------------------------------

  #saveSidebar() {
    writeJsonAtomic(this.sidebarFile, this.sidebar);
  }

  sections() {
    return this.sidebar.sections;
  }

  createSection(name) {
    const clean = cleanText(name, 'section name', LIMITS.sectionName, { required: true });
    const existing = this.sidebar.sections.find((s) => s.name.toLowerCase() === clean.toLowerCase());
    if (existing) return existing;
    const section = { id: crypto.randomUUID(), name: clean, collapsed: false };
    this.sidebar.sections.push(section);
    this.#saveSidebar();
    return section;
  }

  updateSection(id, { name, collapsed } = {}) {
    const section = this.sidebar.sections.find((s) => s.id === id);
    if (!section) throw new AgentError('no such section');
    if (name !== undefined) section.name = cleanText(name, 'section name', LIMITS.sectionName, { required: true });
    if (collapsed !== undefined) section.collapsed = Boolean(collapsed);
    this.#saveSidebar();
    return section;
  }

  deleteSection(id) {
    this.sidebar.sections = this.sidebar.sections.filter((s) => s.id !== id);
    this.#saveSidebar();
    for (const agent of this.agents.values()) {
      if (agent.section === id) this.#save({ ...agent, section: null });
    }
  }

  // --- memories, skills, docs ---------------------------------------------------

  memoryRoot(id) {
    this.get(id);
    const dir = path.join(this.#dir(id), 'memories');
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }

  /** Memory files for the details panel: [{ path: '/memories/x.md', bytes, preview }]. */
  listMemories(id) {
    const root = this.memoryRoot(id);
    const out = [];
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        if (entry.name.startsWith('.')) continue;
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) walk(full);
        else if (entry.isFile()) {
          const text = fs.readFileSync(full, 'utf8');
          out.push({ path: `/memories/${path.relative(root, full).split(path.sep).join('/')}`, bytes: Buffer.byteLength(text), preview: text.slice(0, 160) });
        }
      }
    };
    walk(root);
    return out.sort((a, b) => a.path.localeCompare(b.path));
  }

  skillsDir(id) {
    this.get(id);
    const dir = path.join(this.#dir(id), 'skills');
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }

  listSkills(id) {
    const dir = this.skillsDir(id);
    return fs
      .readdirSync(dir)
      .filter((f) => f.endsWith('.md'))
      .sort()
      .map((file) => {
        const content = fs.readFileSync(path.join(dir, file), 'utf8');
        const title = content.match(/^#\s+(.+)$/m)?.[1]?.trim() ?? file.replace(/\.md$/, '');
        return { slug: file.replace(/\.md$/, ''), title, content };
      });
  }

  /** Saves a skill as Markdown with the title as its first heading. */
  saveSkill(id, { title, content, slug: previous }) {
    const cleanTitle = cleanText(title, 'skill name', 80, { required: true });
    const body = typeof content === 'string' ? content.trim() : '';
    if (body.length > LIMITS.skillChars) throw new AgentError(`skill text must be at most ${LIMITS.skillChars} characters`);
    const slug = skillSlug(cleanTitle);
    const dir = this.skillsDir(id);
    if (previous && previous !== slug) fs.rmSync(path.join(dir, `${skillSlug(previous)}.md`), { force: true });
    fs.writeFileSync(path.join(dir, `${slug}.md`), `# ${cleanTitle}\n\n${body}\n`);
    return { slug, title: cleanTitle };
  }

  deleteSkill(id, slug) {
    fs.rmSync(path.join(this.skillsDir(id), `${skillSlug(slug)}.md`), { force: true });
  }

  docsDir(id) {
    this.get(id);
    const dir = path.join(this.#dir(id), 'docs');
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }

  listDocs(id) {
    const dir = this.docsDir(id);
    return fs
      .readdirSync(dir)
      .filter((f) => !f.startsWith('.'))
      .sort()
      .map((name) => ({ name, bytes: fs.statSync(path.join(dir, name)).size }));
  }

  /** Copies a text document into the agent's knowledge docs. */
  addDoc(id, sourcePath) {
    const ext = path.extname(sourcePath).toLowerCase();
    if (!DOC_EXTENSIONS.includes(ext)) throw new AgentError(`only text documents can be added (${DOC_EXTENSIONS.join(' ')})`);
    const stat = fs.statSync(sourcePath);
    if (!stat.isFile()) throw new AgentError('not a file');
    if (stat.size > LIMITS.docBytes) throw new AgentError(`documents must be at most ${LIMITS.docBytes / 1024} KB`);
    const name = path.basename(sourcePath).replace(/[^\w.\- ]+/g, '_');
    fs.copyFileSync(sourcePath, path.join(this.docsDir(id), name));
    return { name, bytes: stat.size };
  }

  /**
   * Saves a text document from its content. Used when the file lives on another
   * machine (the desktop app reads it and sends it to the server).
   */
  addDocContent(id, { name, content }) {
    const base = path.basename(String(name ?? ''));
    const ext = path.extname(base).toLowerCase();
    if (!DOC_EXTENSIONS.includes(ext)) throw new AgentError(`only text documents can be added (${DOC_EXTENSIONS.join(' ')})`);
    if (typeof content !== 'string') throw new AgentError('document content must be text');
    const bytes = Buffer.byteLength(content);
    if (bytes > LIMITS.docBytes) throw new AgentError(`documents must be at most ${LIMITS.docBytes / 1024} KB`);
    const safe = base.replace(/[^\w.\- ]+/g, '_');
    fs.writeFileSync(path.join(this.docsDir(id), safe), content);
    return { name: safe, bytes };
  }

  deleteDoc(id, name) {
    const dir = this.docsDir(id);
    const target = path.join(dir, path.basename(String(name)));
    if (path.dirname(target) !== dir) throw new AgentError('invalid document name');
    fs.rmSync(target, { force: true });
  }

  readDocs(id) {
    const dir = this.docsDir(id);
    return this.listDocs(id).map(({ name }) => ({ name, content: fs.readFileSync(path.join(dir, name), 'utf8') }));
  }
}
