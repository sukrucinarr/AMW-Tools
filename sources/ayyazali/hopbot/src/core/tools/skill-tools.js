// save_skill and delete_skill: agents add and remove real skills (the how-tos in
// an agent's Skills list, loaded into its profile), with the user's approval
// like other agent changes. Before these existed, agents faked skills by writing
// files and editing their own instructions.
import { LIMITS } from '../agents.js';

export const SKILL_TOOLS = [
  {
    name: 'save_skill',
    description:
      "Add a skill to an agent, or replace one with the same title. A skill is a how-to the agent follows whenever a task fits it; it appears in the agent's Skills in HopBot and is loaded into its profile from then on. Use it when the user asks you (or another agent) to learn, add or remember a skill, procedure, playbook or style guide, or gives you a SKILL.md: pass its text as content (front matter with name and description is fine). Never paste skills into instructions or keep them only as files.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        title: { type: 'string', description: 'A short name, e.g. "Article writing". At most 80 characters.' },
        content: { type: 'string', description: `The how-to in Markdown: when to use it and the steps. At most ${LIMITS.skillChars} characters.` },
        agent: { type: 'string', description: 'Name or id of the agent to give it to. Leave out for yourself.' },
      },
      required: ['title', 'content'],
      additionalProperties: false,
    },
  },
  {
    name: 'delete_skill',
    description: "Remove a skill from an agent's Skills, by its title.",
    strict: true,
    eager_input_streaming: true,
    input_schema: {
      type: 'object',
      properties: {
        title: { type: 'string', description: 'The skill\'s title as it appears in the agent\'s Skills.' },
        agent: { type: 'string', description: 'Name or id of the agent. Leave out for yourself.' },
      },
      required: ['title'],
      additionalProperties: false,
    },
  },
];

export const SKILL_TOOL_NAMES = new Set(SKILL_TOOLS.map((t) => t.name));

// Limits are keyed by field name across tools; "title" already has one (80 characters).
export const SKILL_INPUT_LIMITS = {
  content: { maxLength: LIMITS.skillChars + 2000 },
};

/** What the approval card shows. */
export function describeSkillCall(name, input = {}, agentName = null) {
  const who = input.agent || agentName || 'this agent';
  if (name === 'save_skill') return { title: `Add skill “${input.title ?? ''}” to ${who}`, detail: String(input.content ?? '').slice(0, 4000) };
  return { title: `Remove skill “${input.title ?? ''}” from ${who}`, detail: '' };
}
