// Background tasks: work an agent hands off and doesn't wait for. start_task
// returns a task id at once; when the task finishes, its result is added to the
// starting agent's conversation and that agent gets a new turn to act on it.
// Also the tools for talking to the user from the background: send_to_user and
// ask_user. The runtime executes all of them.

export const TASK_LIMITS = { task: 20_000, title: 80, message: 20_000, perAgent: 5, post: 20_000, question: 2000, option: 120 };

export const TASK_TOOLS = [
  {
    name: 'start_task',
    description:
      "Start a background task and get its id right away, without waiting for it. The task runs either in another of the user's agents (give agent) or in a fresh copy of you with your instructions, memory, tools and workspace but none of this conversation (leave agent out). Use it for work that takes a while or can run in parallel while you carry on: research, long builds, several independent pieces. When the task finishes, its result is added to this conversation and you get a turn to act on it. Write the task so it stands on its own. Prefer message_agent when you need the answer before you can continue.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        task: { type: 'string', description: 'What to do, with all the context needed. The worker can\'t see this conversation.' },
        title: { type: 'string', description: `A short label shown to the user, e.g. "Research flight prices". At most ${TASK_LIMITS.title} characters.` },
        agent: { type: 'string', description: 'Name or id of another agent to run the task. Leave out to run it in a copy of yourself.' },
      },
      required: ['task', 'title'],
      additionalProperties: false,
    },
  },
  {
    name: 'check_task',
    description: 'Check on a background task you started: whether it is still running, what it has done so far, and its result if it finished.',
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: { task_id: { type: 'string', description: 'The id start_task returned.' } },
      required: ['task_id'],
      additionalProperties: false,
    },
  },
  {
    name: 'message_task',
    description: 'Send a follow-up message to a background task you started: more detail, a correction, or a next step after it finished. If it is still working, it reads the message when it finishes what it is doing now. Its next result comes back to you like the first.',
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        task_id: { type: 'string', description: 'The id start_task returned.' },
        message: { type: 'string', description: 'What to tell the task.' },
      },
      required: ['task_id', 'message'],
      additionalProperties: false,
    },
  },
  {
    name: 'stop_task',
    description: "Stop a background task you started. Work it already did stays done; you won't get a result for it.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: { task_id: { type: 'string', description: 'The id start_task returned.' } },
      required: ['task_id'],
      additionalProperties: false,
    },
  },
];

export const USER_TOOLS = [
  {
    name: 'send_to_user',
    description:
      "Post a message to the user in your conversation and show them a desktop notification. Use it when the user isn't necessarily watching: in a routine, a background task, or after a long job, to deliver a result, a heads-up or something that needs their attention. In a normal reply to the user, just answer instead.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        message: { type: 'string', description: 'The message, in Markdown. Make it complete: the user may read only this.' },
        title: { type: 'string', description: 'A few words for the notification, e.g. "Build failed" or "Morning summary".' },
      },
      required: ['message'],
      additionalProperties: false,
    },
  },
  {
    name: 'ask_user',
    description:
      'Ask the user a question and wait for the answer, shown in the conversation as buttons (give options) and/or a short text box (allow_text). Use it when you need a decision or a missing detail before you can continue, especially to choose between a few clear options. Don\'t use it for yes/no permission to run an action: {APP} already asks the user before consequential actions.',
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        question: { type: 'string', description: 'The question, short and specific.' },
        options: { type: 'array', items: { type: 'string' }, description: 'Up to 6 short answers to show as buttons.' },
        allow_text: { type: 'boolean', description: 'Also let the user type their own answer. Defaults to true when there are no options.' },
      },
      required: ['question'],
      additionalProperties: false,
    },
  },
];

/**
 * send_to_user from tools version 6: it can also hand files to the user, which is
 * how a file made on a server reaches the desktop. Version 4-5 segments keep the
 * definition above byte for byte.
 */
export const SEND_TO_USER_V6 = {
  name: 'send_to_user',
  description:
    "Post a message to the user in your conversation, optionally with files, and show them a desktop notification. To give the user a file you made or found (a PDF, image, spreadsheet, document, video, archive…), pass its path in files: it appears in the chat where they can preview it, open it and save it to their own computer. This is the only way the user gets a file: they may be on a different computer and can't open paths you mention, so never paste, encode or re-create a file's contents to deliver it. Use it in a normal reply too whenever there's a file to hand over, then keep your reply short. Without files, use it when the user isn't necessarily watching: in a routine, a background task, or after a long job.",
  strict: true,
  eager_input_streaming: true,
  input_schema: {
    type: 'object',
    properties: {
      message: { type: 'string', description: 'The message, in Markdown. Make it complete: the user may read only this. With files, a sentence on what they are is enough.' },
      title: { type: 'string', description: 'A few words for the notification, e.g. "Build failed" or "Morning summary".' },
      files: { type: 'array', items: { type: 'string' }, description: 'Paths of files to hand over, absolute or relative to your workspace folder. They must be inside the HopBot workspace; copy a file there first if it is elsewhere. Up to 10.' },
    },
    required: ['message'],
    additionalProperties: false,
  },
};

export const TASK_TOOL_NAMES = new Set(TASK_TOOLS.map((t) => t.name));
export const USER_TOOL_NAMES = new Set(USER_TOOLS.map((t) => t.name));

export const TASK_INPUT_LIMITS = {
  task: { maxLength: TASK_LIMITS.task },
  title: { maxLength: TASK_LIMITS.title },
  message: { maxLength: TASK_LIMITS.message },
  question: { maxLength: TASK_LIMITS.question },
  options: { minItems: 1, maxItems: 6, items: { type: 'string', maxLength: TASK_LIMITS.option } },
  files: { maxItems: 10, items: { type: 'string', maxLength: 4096 } },
};
