// Tools for an agent's own routines: tasks it runs by itself on a schedule or
// when a webhook is called. The runtime executes them (it owns the scheduler).
import { DAYS, ROUTINE_LIMITS, SCHEDULE_TYPES } from '../routines.js';

const scheduleProperties = {
  schedule: {
    type: 'string',
    enum: SCHEDULE_TYPES,
    description:
      'When it runs: "every" (every N minutes or hours: set every and unit), "daily" (set time), "weekdays" (Monday to Friday, set time), "weekly" (set day and time), "once" (set at), or "webhook" (only when its webhook on {SERVER} is called).',
  },
  every: { type: 'integer', description: `For "every": how many minutes or hours between runs. At least ${ROUTINE_LIMITS.minMinutes} minutes.` },
  unit: { type: 'string', enum: ['minutes', 'hours'], description: 'For "every": minutes or hours. Defaults to minutes.' },
  time: { type: 'string', description: 'For daily, weekdays and weekly: 24-hour local time "HH:MM", e.g. "08:30".' },
  day: { type: 'string', enum: DAYS, description: 'For weekly: the day of the week.' },
  at: { type: 'string', description: 'For once: local date and time "YYYY-MM-DDTHH:MM", in the future.' },
  webhook: { type: 'boolean', description: 'Also let it be started by an HTTP webhook ({SERVER} only). The user copies the URL and key from the Routines list; you never see the key.' },
};

export const ROUTINE_TOOLS = [
  {
    name: 'create_routine',
    description:
      "Create a routine: a task you will run by yourself on a schedule, e.g. \"every weekday at 8:00 summarize my inbox\" or \"every 2 hours check the build\". When it is due, {APP} starts a turn in this conversation with the routine's prompt, even if the user isn't around. Write the prompt as instructions to your future self that stand on their own. Use it when the user asks for something recurring, scheduled or at a later time. Times are the computer's local time. Results the user should see go through send_to_user.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        name: { type: 'string', description: `A short name for the routine, e.g. "Morning inbox summary". At most ${ROUTINE_LIMITS.name} characters.` },
        prompt: { type: 'string', description: 'What to do each time it runs, written as instructions to yourself.' },
        ...scheduleProperties,
      },
      required: ['name', 'prompt', 'schedule'],
      additionalProperties: false,
    },
  },
  {
    name: 'update_routine',
    description: "Change one of your routines: its name, prompt or schedule, or turn it off or on. Only include what changes; to change the schedule, give schedule and its fields together.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        routine: { type: 'string', description: 'The current name or id of the routine.' },
        name: { type: 'string', description: 'New name.' },
        prompt: { type: 'string', description: 'New prompt.' },
        enabled: { type: 'boolean', description: 'false pauses the routine, true resumes it.' },
        ...scheduleProperties,
      },
      required: ['routine'],
      additionalProperties: false,
    },
  },
  {
    name: 'list_routines',
    description: 'List your routines with their schedules, whether they are on, and when they last and next run.',
    strict: true,
    eager_input_streaming: true,
    input_schema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'delete_routine',
    description: 'Delete one of your routines for good. To stop it for a while, use update_routine with enabled: false instead.',
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: { routine: { type: 'string', description: 'The name or id of the routine.' } },
      required: ['routine'],
      additionalProperties: false,
    },
  },
];

export const ROUTINE_TOOL_NAMES = new Set(ROUTINE_TOOLS.map((t) => t.name));

export const ROUTINE_INPUT_LIMITS = {
  name: { maxLength: ROUTINE_LIMITS.name },
  prompt: { maxLength: ROUTINE_LIMITS.prompt },
  every: { minimum: 1, maximum: ROUTINE_LIMITS.maxMinutes },
};

/** What the approval card shows. */
export function describeRoutineCall(name, input = {}) {
  if (name === 'create_routine') return { title: `Create routine “${input.name ?? ''}”`, detail: [scheduleSummary(input), input.prompt].filter(Boolean).join('\n\n') };
  if (name === 'update_routine') {
    const changes = Object.entries(input)
      .filter(([k]) => k !== 'routine')
      .map(([k, v]) => `${k}: ${v}`);
    return { title: `Update routine “${input.routine ?? ''}”`, detail: changes.join('\n') };
  }
  if (name === 'delete_routine') return { title: `Delete routine “${input.routine ?? ''}”`, detail: '' };
  return null;
}

function scheduleSummary(input) {
  switch (input.schedule) {
    case 'every': return `Every ${input.every ?? '?'} ${input.unit ?? 'minutes'}`;
    case 'daily': return `Every day at ${input.time ?? '?'}`;
    case 'weekdays': return `Weekdays at ${input.time ?? '?'}`;
    case 'weekly': return `Every ${input.day ?? '?'} at ${input.time ?? '?'}`;
    case 'once': return `Once at ${input.at ?? '?'}`;
    case 'webhook': return 'When its webhook is called';
    default: return '';
  }
}
