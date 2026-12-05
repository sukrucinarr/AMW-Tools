// Routines: tasks an agent runs on its own on a schedule (every N minutes or
// hours, daily, on weekdays, weekly, or once at a set time), or when a webhook
// on hopbot-server is called. They are stored in <dataDir>/routines.json and
// run by RoutineScheduler, which lives in the runtime so it works the same on
// the Mac and on servers. Times are the host's local time.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { writeJsonAtomic } from './json-file.js';

export const SCHEDULE_TYPES = ['every', 'daily', 'weekdays', 'weekly', 'once', 'webhook'];
export const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
export const ROUTINE_LIMITS = { name: 80, prompt: 8000, perAgent: 50, minMinutes: 5, maxMinutes: 30 * 24 * 60 };

const TIME_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;
const AT_RE = /^(\d{4})-(\d{2})-(\d{2})[T ]([01]\d|2[0-3]):([0-5]\d)$/;
const MINUTE = 60_000;

export class RoutineError extends Error {}

/**
 * Turns tool or UI fields into a stored schedule. `now` is used to reject
 * one-off times in the past. Throws RoutineError with a message for Claude.
 */
export function parseSchedule({ schedule, every, unit, time, day, at } = {}, now = Date.now()) {
  if (!SCHEDULE_TYPES.includes(schedule)) throw new RoutineError(`schedule must be one of ${SCHEDULE_TYPES.join(', ')}`);
  const needTime = () => {
    if (typeof time !== 'string' || !TIME_RE.test(time)) throw new RoutineError('time must be 24-hour "HH:MM", e.g. "08:30"');
    return time;
  };
  switch (schedule) {
    case 'every': {
      const u = unit ?? 'minutes';
      if (!['minutes', 'hours'].includes(u)) throw new RoutineError('unit must be minutes or hours');
      if (!Number.isInteger(every) || every < 1) throw new RoutineError('every must be a whole number of minutes or hours');
      const minutes = u === 'hours' ? every * 60 : every;
      if (minutes < ROUTINE_LIMITS.minMinutes) throw new RoutineError(`routines can run at most every ${ROUTINE_LIMITS.minMinutes} minutes`);
      if (minutes > ROUTINE_LIMITS.maxMinutes) throw new RoutineError('use daily or weekly for intervals longer than 30 days');
      return { type: 'every', every, unit: u };
    }
    case 'daily':
    case 'weekdays':
      return { type: schedule, time: needTime() };
    case 'weekly':
      if (!DAYS.includes(day)) throw new RoutineError(`day must be one of ${DAYS.join(', ')}`);
      return { type: 'weekly', day, time: needTime() };
    case 'once': {
      const when = parseLocal(at);
      if (when === null) throw new RoutineError('at must be a local date and time, "YYYY-MM-DDTHH:MM"');
      if (when <= now) throw new RoutineError('at is in the past; pick a time in the future');
      return { type: 'once', at: at.replace(' ', 'T') };
    }
    default:
      return { type: 'webhook' };
  }
}

/** "YYYY-MM-DDTHH:MM" in local time -> epoch ms, or null if invalid. */
export function parseLocal(text) {
  const m = typeof text === 'string' ? AT_RE.exec(text) : null;
  if (!m) return null;
  const [y, mo, d, h, mi] = m.slice(1).map(Number);
  const date = new Date(y, mo - 1, d, h, mi);
  if (date.getFullYear() !== y || date.getMonth() !== mo - 1 || date.getDate() !== d) return null;
  return date.getTime();
}

/**
 * The first time after `after` the schedule is due, or null if never again.
 * `anchor` is when an interval schedule started (or was last due), so runs stay
 * on the same grid, and a run missed during downtime happens once, not many times.
 */
export function nextRun(schedule, after, anchor = after) {
  switch (schedule?.type) {
    case 'every': {
      const step = schedule.every * (schedule.unit === 'hours' ? 60 : 1) * MINUTE;
      if (anchor > after) return anchor;
      return anchor + (Math.floor((after - anchor) / step) + 1) * step;
    }
    case 'daily':
    case 'weekdays':
    case 'weekly': {
      const [h, mi] = schedule.time.split(':').map(Number);
      const start = new Date(after);
      for (let i = 0; i <= 8; i++) {
        const candidate = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i, h, mi);
        if (candidate.getTime() <= after) continue;
        const dow = candidate.getDay();
        if (schedule.type === 'weekdays' && (dow === 0 || dow === 6)) continue;
        if (schedule.type === 'weekly' && DAYS[dow] !== schedule.day) continue;
        return candidate.getTime();
      }
      return null;
    }
    case 'once': {
      const at = parseLocal(schedule.at);
      return at !== null && at > after ? at : null;
    }
    default:
      return null;
  }
}

/** A short human description, e.g. "weekdays at 08:00". */
export function describeSchedule(schedule, { webhook = false } = {}) {
  const cap = (s) => s[0].toUpperCase() + s.slice(1);
  let text;
  switch (schedule?.type) {
    case 'every':
      text = schedule.every === 1 ? `every ${schedule.unit === 'hours' ? 'hour' : 'minute'}` : `every ${schedule.every} ${schedule.unit}`;
      break;
    case 'daily': text = `every day at ${schedule.time}`; break;
    case 'weekdays': text = `weekdays at ${schedule.time}`; break;
    case 'weekly': text = `every ${cap(schedule.day)} at ${schedule.time}`; break;
    case 'once': text = `once on ${schedule.at.replace('T', ' at ')}`; break;
    default: return 'when its webhook is called';
  }
  return webhook ? `${text}, or when its webhook is called` : text;
}

export function newWebhookKey() {
  return `kwh_${crypto.randomBytes(24).toString('base64url')}`;
}

/** Stores every agent's routines in one 0600 JSON file (it holds webhook keys). */
export class RoutineStore {
  constructor(dir) {
    this.file = path.join(dir, 'routines.json');
    this.routines = this.#load();
  }

  #load() {
    try {
      const data = JSON.parse(fs.readFileSync(this.file, 'utf8'));
      return Array.isArray(data.routines) ? data.routines : [];
    } catch {
      return [];
    }
  }

  #save() {
    writeJsonAtomic(this.file, { routines: this.routines }, 0o600);
  }

  list(agentId) {
    return this.routines.filter((r) => !agentId || r.agentId === agentId).map((r) => ({ ...r }));
  }

  get(id) {
    const routine = this.routines.find((r) => r.id === id);
    if (!routine) throw new RoutineError('No routine with that id.');
    return routine;
  }

  /** One of an agent's routines by id or (case-insensitive) name. */
  find(agentId, ref) {
    const needle = String(ref ?? '').trim().toLowerCase();
    return this.routines.find((r) => r.agentId === agentId && (r.id === ref || r.name.toLowerCase() === needle)) ?? null;
  }

  #checkName(agentId, name, selfId = null) {
    const clean = typeof name === 'string' ? name.trim() : '';
    if (!clean) throw new RoutineError('name is required');
    if (clean.length > ROUTINE_LIMITS.name) throw new RoutineError(`name must be at most ${ROUTINE_LIMITS.name} characters`);
    if (this.routines.some((r) => r.agentId === agentId && r.id !== selfId && r.name.toLowerCase() === clean.toLowerCase())) {
      throw new RoutineError(`There is already a routine named "${clean}". Use update_routine to change it.`);
    }
    return clean;
  }

  #checkPrompt(prompt) {
    const clean = typeof prompt === 'string' ? prompt.trim() : '';
    if (!clean) throw new RoutineError('prompt is required');
    if (clean.length > ROUTINE_LIMITS.prompt) throw new RoutineError(`prompt must be at most ${ROUTINE_LIMITS.prompt} characters`);
    return clean;
  }

  /**
   * @param {string} agentId
   * @param {{ name, prompt, schedule: object, webhook?: boolean, enabled?: boolean }} fields  schedule from parseSchedule
   */
  create(agentId, { name, prompt, schedule, webhook = false, enabled = true }, now = Date.now()) {
    if (this.routines.filter((r) => r.agentId === agentId).length >= ROUTINE_LIMITS.perAgent) {
      throw new RoutineError(`An agent can have at most ${ROUTINE_LIMITS.perAgent} routines. Delete one first.`);
    }
    const routine = {
      id: crypto.randomUUID(),
      agentId,
      name: this.#checkName(agentId, name),
      prompt: this.#checkPrompt(prompt),
      schedule,
      webhookKey: webhook || schedule.type === 'webhook' ? newWebhookKey() : null,
      enabled: Boolean(enabled),
      createdAt: now,
      nextRunAt: null,
      lastRunAt: null,
      lastStatus: null, // 'ok' | 'error' | 'skipped' | 'running'
      lastNote: null,
      runCount: 0,
    };
    routine.nextRunAt = routine.enabled ? nextRun(schedule, now, now) : null;
    this.routines.push(routine);
    this.#save();
    return { ...routine };
  }

  /** Changes name, prompt, schedule, webhook or enabled. Re-plans the next run from `now`. */
  update(id, patch = {}, now = Date.now()) {
    const routine = this.get(id);
    const next = { ...routine };
    if (patch.name !== undefined) next.name = this.#checkName(routine.agentId, patch.name, id);
    if (patch.prompt !== undefined) next.prompt = this.#checkPrompt(patch.prompt);
    if (patch.schedule !== undefined) next.schedule = patch.schedule;
    if (patch.webhook !== undefined) next.webhookKey = patch.webhook ? routine.webhookKey ?? newWebhookKey() : null;
    if (next.schedule.type === 'webhook' && !next.webhookKey) next.webhookKey = newWebhookKey();
    if (patch.enabled !== undefined) next.enabled = Boolean(patch.enabled);
    if (patch.schedule !== undefined || patch.enabled !== undefined) {
      next.nextRunAt = next.enabled ? nextRun(next.schedule, now, now) : null;
      if (next.enabled && next.schedule.type === 'once' && next.nextRunAt === null) throw new RoutineError('That one-off time has passed; pick a new time.');
    }
    Object.assign(routine, next);
    this.#save();
    return { ...routine };
  }

  /** Records that a run started or finished. */
  record(id, fields) {
    const routine = this.routines.find((r) => r.id === id);
    if (!routine) return null;
    Object.assign(routine, fields);
    this.#save();
    return { ...routine };
  }

  delete(id) {
    const before = this.routines.length;
    this.routines = this.routines.filter((r) => r.id !== id);
    if (this.routines.length === before) throw new RoutineError('No routine with that id.');
    this.#save();
  }

  deleteForAgent(agentId) {
    const before = this.routines.length;
    this.routines = this.routines.filter((r) => r.agentId !== agentId);
    if (this.routines.length !== before) this.#save();
  }

  /** Routines whose time has come. */
  due(now) {
    return this.routines.filter((r) => r.enabled && r.nextRunAt !== null && r.nextRunAt <= now);
  }

  earliest() {
    let min = null;
    for (const r of this.routines) if (r.enabled && r.nextRunAt !== null && (min === null || r.nextRunAt < min)) min = r.nextRunAt;
    return min;
  }
}

/**
 * Wakes up when the next routine is due (checking at least once a minute, so a
 * sleeping laptop or a clock change can't make it miss one) and hands due
 * routines to `run(routine)`. Before running, the next time is planned from now:
 * a routine missed while HopBot was off runs once when it starts, not once per
 * missed slot.
 */
export class RoutineScheduler {
  /**
   * @param {object} deps
   * @param {RoutineStore} deps.store
   * @param {(routine) => void} deps.run  starts the routine's turn (or records a skip)
   * @param {() => void} [deps.onChange]  routines were re-planned
   * @param {number} [deps.maxWait]
   */
  constructor({ store, run, onChange, maxWait = MINUTE }) {
    Object.assign(this, { store, run, onChange, maxWait });
    this.timer = null;
    this.running = false;
  }

  start() {
    this.running = true;
    this.tick();
  }

  stop() {
    this.running = false;
    clearTimeout(this.timer);
    this.timer = null;
  }

  /** Call after routines change so the timer matches the new plan. */
  refresh() {
    if (this.running) this.#arm();
  }

  tick() {
    if (!this.running) return;
    const now = Date.now();
    const due = this.store.due(now);
    for (const routine of due) {
      const once = routine.schedule.type === 'once';
      this.store.record(routine.id, {
        nextRunAt: once ? null : nextRun(routine.schedule, now, routine.nextRunAt),
        enabled: once ? false : routine.enabled,
      });
    }
    if (due.length) this.onChange?.();
    for (const routine of due) {
      try {
        this.run({ ...routine });
      } catch {
        // a failing run must not stop the others
      }
    }
    this.#arm();
  }

  #arm() {
    clearTimeout(this.timer);
    this.timer = null;
    const next = this.store.earliest();
    if (next === null) return;
    const wait = Math.min(Math.max(next - Date.now(), 0), this.maxWait);
    this.timer = setTimeout(() => this.tick(), wait);
    this.timer.unref?.();
  }
}
