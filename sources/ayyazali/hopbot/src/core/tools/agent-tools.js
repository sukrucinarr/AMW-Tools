// Tools that let Claude create and manage HopBot agents from chat, e.g.
// "create a new agent called collosom". Custom tools with strict schemas; inputs
// are validated again here because eager input streaming skips server validation.
import { COLORS, LIMITS, SHAPES } from '../agents.js';
import { validateToolInput } from './validate.js';

const SHAPE_ENUM = SHAPES;
const COLOR_ENUM = Object.keys(COLORS);

const profileProperties = {
  role: { type: 'string', description: `One short line saying what the agent does, e.g. "Finance YouTube" or "Inbox triage". At most ${LIMITS.role} characters.` },
  instructions: { type: 'string', description: 'How the agent should behave: its responsibilities, tone, rules and anything it should always or never do. Written to the agent in the second person.' },
  shape: { type: 'string', enum: SHAPE_ENUM, description: 'Avatar shape.' },
  color: { type: 'string', enum: COLOR_ENUM, description: 'Avatar color.' },
  section: { type: 'string', description: 'Sidebar section to file the agent under. A new section is created if none has this name.' },
};

const MESSAGE_AGENT = {
  name: 'message_agent',
  description:
    "Send a message to another of the user's {APP} agents and get its reply. The message is added to that agent's own conversation, it does the work with its own instructions, memory and tools (the user still approves its actions), and its reply comes back to you as this tool's result. Use it when the user asks you to message, ask, tell, brief or hand work to another agent, or when another agent's role fits part of a task better. Write the message so it stands on its own: the other agent can't see this conversation.",
  strict: true,
  eager_input_streaming: true,
  input_schema: {
    type: 'object',
    properties: {
      agent: { type: 'string', description: 'The name or id of the agent to message.' },
      message: { type: 'string', description: 'What to tell or ask the agent, with all the context it needs.' },
    },
    required: ['agent', 'message'],
    additionalProperties: false,
  },
};

/** Tools version 4 adds async delivery to message_agent. */
export const MESSAGE_AGENT_V4 = {
  ...MESSAGE_AGENT,
  description: `${MESSAGE_AGENT.description} With async: true the message is delivered without waiting: you get no reply here, and the other agent works on it in its own conversation (it can message you back). Use async for hand-offs and FYIs.`,
  input_schema: {
    ...MESSAGE_AGENT.input_schema,
    properties: {
      ...MESSAGE_AGENT.input_schema.properties,
      async: { type: 'boolean', description: "Deliver without waiting for a reply. If the agent is busy, it gets the message when it's free." },
    },
  },
};

export const AGENT_TOOLS = [
  {
    name: 'create_agent',
    description:
      "Create a new {APP} agent: a named assistant with its own avatar, instructions, memory and chats, shown in the user's sidebar. Use this when the user asks you to create, make or set up an agent, bot, assistant or teammate. Pick a fitting avatar shape and color if the user doesn't say. Write instructions from what the user told you; don't invent responsibilities they didn't ask for. After it's created, tell the user they can open it from the sidebar.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        name: { type: 'string', description: `The agent's name, as the user gave it. At most ${LIMITS.name} characters.` },
        ...profileProperties,
        pinned: { type: 'boolean', description: 'Pin the agent to the top of the sidebar.' },
      },
      required: ['name'],
      additionalProperties: false,
    },
  },
  {
    name: 'update_agent',
    description: "Change an existing agent's name, role, instructions, avatar, sidebar section or pin. Only include the fields to change.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        agent: { type: 'string', description: 'The current name or id of the agent to change.' },
        name: { type: 'string', description: 'New name.' },
        ...profileProperties,
        pinned: { type: 'boolean', description: 'Pin or unpin the agent.' },
      },
      required: ['agent'],
      additionalProperties: false,
    },
  },
  MESSAGE_AGENT,
  {
    name: 'list_agents',
    description: "List the user's {APP} agents with their names, roles and sidebar sections.",
    strict: true,
    eager_input_streaming: true,
    input_schema: { type: 'object', properties: {}, additionalProperties: false },
  },
];

export const AGENT_TOOL_NAMES = new Set(AGENT_TOOLS.map((t) => t.name));

/** Checks a tool input against its schema; returns an error message or null. */
export function validateAgentToolInput(name, input) {
  const tool = name === 'message_agent' ? MESSAGE_AGENT_V4 : AGENT_TOOLS.find((t) => t.name === name);
  if (!tool) return `unknown tool ${name}`;
  return validateToolInput(tool, input);
}

/** What the approval card shows for an agent tool call. */
export function describeAgentCall(name, input = {}) {
  if (name === 'create_agent') {
    const details = [input.role && `Role: ${input.role}`, input.section && `Section: ${input.section}`, input.instructions && `Instructions:\n${input.instructions}`];
    return { title: `Create agent “${input.name ?? ''}”`, detail: details.filter(Boolean).join('\n') };
  }
  if (name === 'message_agent') {
    return { title: `Message ${input.agent ?? 'an agent'}`, detail: input.message ?? '' };
  }
  if (name === 'update_agent') {
    const changes = Object.entries(input)
      .filter(([k]) => k !== 'agent')
      .map(([k, v]) => `${k}: ${v}`);
    return { title: `Update agent “${input.agent ?? ''}”`, detail: changes.join('\n') };
  }
  return null;
}

function summary(agent, sections) {
  const section = sections.find((s) => s.id === agent.section)?.name;
  return [
    `- ${agent.name}${agent.primary ? ' (primary)' : ''}`,
    agent.role && `role: ${agent.role}`,
    section && `section: ${section}`,
    agent.pinned && 'pinned',
    `id: ${agent.id}`,
  ]
    .filter(Boolean)
    .join(' · ');
}

/**
 * Runs an agent tool. `agents` is the AgentStore; `onChange(event)` is told
 * about creations and updates so the UI can refresh. Returns result text.
 */
export function runAgentTool(agents, name, input, { onChange } = {}) {
  const problem = validateAgentToolInput(name, input);
  if (problem) throw new Error(JSON.stringify({ INVALID_INPUT: problem }));
  switch (name) {
    case 'list_agents': {
      const all = agents.list();
      return all.length ? all.map((a) => summary(a, agents.sections())).join('\n') : 'No agents yet.';
    }
    case 'create_agent': {
      const agent = agents.create(input);
      onChange?.({ type: 'created', agent });
      return `Created agent "${agent.name}" (id ${agent.id}). It now appears in the user's sidebar.`;
    }
    case 'message_agent':
      throw new Error('message_agent is handled by the runtime');
    case 'update_agent': {
      const target = agents.find(input.agent);
      if (!target) throw new Error(`No agent named or with id "${input.agent}". Use list_agents to see them.`);
      const { agent: _ref, ...fields } = input;
      const agent = agents.update(target.id, fields);
      onChange?.({ type: 'updated', agent });
      return `Updated agent "${agent.name}".`;
    }
    default:
      throw new Error(`unknown tool ${name}`);
  }
}
