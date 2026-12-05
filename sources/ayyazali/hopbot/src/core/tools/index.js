// Tool definitions sent to Claude, and execution of the tool_use blocks Claude
// returns, with the user's approval policy applied before anything runs.
import { describeEdit, isWrite, runEditor } from './editor.js';
import { commandRisk } from './risk.js';
import { OBSERVE_ONLY, computerRisk, describeAction } from './computer-actions.js';
import { AGENT_TOOLS, AGENT_TOOL_NAMES, MESSAGE_AGENT_V4, describeAgentCall, runAgentTool } from './agent-tools.js';
import { MEMORY_TOOL, runMemory } from './memory.js';
import { ROUTINE_INPUT_LIMITS, ROUTINE_TOOLS, ROUTINE_TOOL_NAMES, describeRoutineCall } from './routine-tools.js';
import { CONNECTOR_INPUT_LIMITS, CONNECTOR_TOOLS, CONNECTOR_TOOL_NAMES, describeConnectorCall } from './connector-tools.js';
import { SKILL_INPUT_LIMITS, SKILL_TOOLS, SKILL_TOOL_NAMES, describeSkillCall } from './skill-tools.js';
import { HISTORY_INPUT_LIMITS, HISTORY_TOOLS, HISTORY_TOOL_NAMES } from './history-tools.js';
import { SEND_TO_USER_V6, TASK_INPUT_LIMITS, TASK_TOOLS, TASK_TOOL_NAMES, USER_TOOLS, USER_TOOL_NAMES } from './task-tools.js';
import { assertValidInput } from './validate.js';
import { webTools } from './web.js';

export const BASH = { type: 'bash_20250124', name: 'bash' };
export const EDITOR = { type: 'text_editor_20250728', name: 'str_replace_based_edit_tool' };
export const COMPUTER = { type: 'computer_toolset_20260801' };
export const HALT_TEXT = 'Not executed: an earlier computer action in this turn failed.';

/**
 * Each thread segment records the tool-list version it started with, and the
 * list stays fixed until the segment ends: changing tools mid-conversation
 * changes the prompt prefix, which breaks caching and invalidates earlier
 * thinking blocks. When the version changes, the thread is summarized into a
 * new segment that uses the new list.
 * Version 1: shell + editor (+ computer). Version 2 adds memory and agent tools.
 * Version 3: same tools; the computer toolset is declared whenever the host has a
 * screen, and the per-agent Computer use switch decides whether it may run.
 * Version 4 adds web search and fetch (server-side), routines, background tasks,
 * send_to_user, ask_user, and async delivery for message_agent.
 * Version 5: the same tools as version 4.
 * Version 6: send_to_user can hand files to the user.
 * Version 7 adds search_history and read_history.
 * Version 8 adds list_connector_tools and use_connector (connected apps).
 * Version 9 adds save_skill and delete_skill.
 */
export const TOOLS_VERSION = 9;

/** The product name tool descriptions use. */
export function brandFor() {
  return { app: 'HopBot', server: 'hopbot-server' };
}

/** Fills the {APP} and {SERVER} placeholders in a tool's descriptions. */
function branded(tool, brand) {
  if (!tool.input_schema && !tool.description) return tool;
  const fill = (text) => text.replaceAll('{APP}', brand.app).replaceAll('{SERVER}', brand.server);
  const walk = (value) => {
    if (typeof value === 'string') return fill(value);
    if (Array.isArray(value)) return value.map(walk);
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, k === 'enum' || k === 'required' || k === 'type' || k === 'name' ? v : walk(v)]));
    return value;
  };
  return walk(tool);
}

/** Tools the runtime executes itself (they need its runs, threads or scheduler). */
export const RUNTIME_TOOL_NAMES = new Set(['message_agent', ...ROUTINE_TOOL_NAMES, ...TASK_TOOL_NAMES, ...USER_TOOL_NAMES, ...HISTORY_TOOL_NAMES, ...CONNECTOR_TOOL_NAMES, ...SKILL_TOOL_NAMES]);
const INPUT_LIMITS = { ...ROUTINE_INPUT_LIMITS, ...TASK_INPUT_LIMITS, ...HISTORY_INPUT_LIMITS, ...CONNECTOR_INPUT_LIMITS, ...SKILL_INPUT_LIMITS };

/**
 * Strict tool use compiles every strict schema into one grammar, and the API
 * rejects a request whose strict tools have more than 24 optional parameters in
 * total. These tools have many optional fields, so from tools version 4 they
 * aren't strict; their inputs are still checked by validateToolInput before they
 * run. (Earlier versions keep their original definitions byte for byte, so old
 * conversation segments still match the prefix their thinking blocks were made with.)
 */
export const STRICT_OPTIONAL_LIMIT = 24;
const NOT_STRICT_FROM_V4 = new Set(['create_agent', 'update_agent', 'create_routine', 'update_routine']);

function withinStrictBudget(tool) {
  if (!NOT_STRICT_FROM_V4.has(tool.name)) return tool;
  const { strict: _strict, ...rest } = tool;
  return rest;
}

/** Optional parameters a schema contributes to the strict-tools budget. */
export function optionalParameterCount(schema) {
  let count = 0;
  if (schema?.type === 'object' && schema.properties) {
    const required = new Set(schema.required ?? []);
    for (const [key, value] of Object.entries(schema.properties)) {
      if (!required.has(key)) count++;
      count += optionalParameterCount(value);
    }
  } else if (schema?.type === 'array') {
    count += optionalParameterCount(schema.items);
  }
  return count;
}

/**
 * The tools for a thread segment ({ toolsVersion, computerTools }) or a legacy
 * chat ({ toolsVersion, computerUse }). `model` picks the web tool versions the
 * model supports; the list of names is the same for every model.
 */
export function toolDefinitions({ toolsVersion = 1, computerTools, computerUse } = {}, { model } = {}) {
  let tools;
  if (toolsVersion >= 4) {
    const agentTools = AGENT_TOOLS.map((t) => (t.name === 'message_agent' ? MESSAGE_AGENT_V4 : t));
    const userTools = toolsVersion >= 6 ? USER_TOOLS.map((t) => (t.name === 'send_to_user' ? SEND_TO_USER_V6 : t)) : USER_TOOLS;
    const historyTools = toolsVersion >= 7 ? HISTORY_TOOLS : [];
    const connectorTools = toolsVersion >= 8 ? CONNECTOR_TOOLS : [];
    const skillTools = toolsVersion >= 9 ? SKILL_TOOLS : [];
    const custom = [...agentTools, ...skillTools, ...ROUTINE_TOOLS, ...TASK_TOOLS, ...userTools, ...historyTools, ...connectorTools].map(withinStrictBudget).map((t) => branded(t, brandFor(toolsVersion)));
    tools = [BASH, EDITOR, MEMORY_TOOL, ...custom, ...webTools(model)];
  } else {
    tools = toolsVersion >= 2 ? [BASH, EDITOR, MEMORY_TOOL, ...AGENT_TOOLS.map((t) => branded(t, brandFor(toolsVersion)))] : [BASH, EDITOR];
  }
  return (computerTools ?? computerUse) ? [...tools, COMPUTER] : tools;
}

const result = (block, content, isError = false) => ({
  type: 'tool_result',
  tool_use_id: block.id,
  ...(block.toolset_name ? { toolset_name: block.toolset_name } : {}),
  content,
  ...(isError ? { is_error: true } : {}),
});

/**
 * What kind of permission a tool call needs, or null when it needs none. Shell
 * commands carry `risk`: a short reason the command is risky, or null when the
 * "only risky ones" policy can let it through.
 * @param {object} block
 * @param {{ safeRoots?: string[], cwd?: string, connectorInfo?: (app, tool) => object|null }} [context]
 *   folders a command may change without asking; the shell's working folder; what a connected app's tool does
 */
export function approvalFor(block, context = {}) {
  if (block.toolset_name === 'computer') {
    if (OBSERVE_ONLY.has(block.name)) return null;
    return { kind: 'computer', title: describeAction(block.name, block.input ?? {}), detail: '', risk: computerRisk(block.name, block.input ?? {}, context) };
  }
  if (block.name === 'bash') {
    if (block.input?.restart) return null;
    const command = String(block.input?.command ?? '');
    return { kind: 'shell', title: 'Run a command', detail: command, risk: commandRisk(command, context) };
  }
  if (block.name === EDITOR.name) {
    if (!isWrite(block.input)) return null;
    return { kind: 'write', ...describeEdit(block.input ?? {}) };
  }
  if (SKILL_TOOL_NAMES.has(block.name)) {
    return { kind: 'agent', ...describeSkillCall(block.name, block.input ?? {}) };
  }
  if (block.name === 'create_agent' || block.name === 'update_agent') {
    return { kind: 'agent', ...describeAgentCall(block.name, block.input ?? {}) };
  }
  if (block.name === 'use_connector') {
    const input = block.input ?? {};
    return { kind: 'connector', ...describeConnectorCall(input, context.connectorInfo?.(input.app, input.tool)) };
  }
  if (block.name === 'create_routine' || block.name === 'update_routine' || block.name === 'delete_routine') {
    return { kind: 'routine', ...describeRoutineCall(block.name, block.input ?? {}) };
  }
  return null;
}

export class ToolExecutor {
  /**
   * @param {object} deps
   * @param {(req: {chatId, cwd, command}) => Promise<{output, exitCode, timedOut}>} deps.runShell
   * @param {(chatId, cwd) => Promise<void>} deps.restartShell
   * @param {{execute(name, input, chat): Promise<any[]>, check?(name, chat): void}} deps.computer
   *   `check` may refuse an action before the user is asked to approve it
   * @param {(request) => Promise<'once'|'chat'|'deny'>} deps.requestApproval
   * @param {() => object} deps.getPolicy  current approval policy: {shell, write, computer, agent, routine} -> 'ask' | 'risky' | 'auto'
   *   ('risky' asks only for calls approvalFor marks risky)
   * @param {(chat) => string[]} [deps.safeRoots]  folders a thread's commands may change without asking
   * @param {(app, tool) => object|null} [deps.connectorInfo]  a connected app's tool, for its approval
   * @param {import('../agents.js').AgentStore} [deps.agents]  for the memory and agent tools
   * @param {(event) => void} [deps.onAgentsChanged]  called after an agent tool creates or updates an agent
   * @param {(chat) => boolean} [deps.computerAllowed]  whether this thread's agent has computer use on
   * @param {(chat) => object} [deps.toolsFor]  the tool list the thread's current segment declares
   * @param {(chat, block, { signal }) => Promise<any>} [deps.runtimeTool]  runs the tools in RUNTIME_TOOL_NAMES (input already validated)
   */
  constructor({ runShell, restartShell, computer, requestApproval, getPolicy, agents, onAgentsChanged, computerAllowed, toolsFor, runtimeTool, safeRoots, connectorInfo }) {
    Object.assign(this, { runShell, restartShell, computer, requestApproval, getPolicy, agents, onAgentsChanged, runtimeTool });
    this.computerAllowed = computerAllowed ?? ((chat) => Boolean(chat.computerUse));
    this.toolsFor = toolsFor ?? ((chat) => toolDefinitions(chat));
    this.safeRoots = safeRoots ?? ((chat) => (chat.workspace ? [chat.workspace] : []));
    this.shellCwd = new Map(); // chatId -> the shell's working folder after its last command
    this.connectorInfo = connectorInfo ?? (() => null);
    this.chatGrants = new Map(); // chatId -> Set of kinds allowed until the app restarts
  }

  async #approved(chat, needed, block) {
    if (!needed) return true;
    const policy = this.getPolicy()[needed.kind];
    if (policy === 'auto') return true;
    if (policy === 'risky' && needed.risk === null) return true;
    const grants = this.chatGrants.get(chat.id);
    if (grants?.has(needed.kind)) return true;
    const decision = await this.requestApproval({ chatId: chat.id, agentId: chat.agentId, ...(chat.taskId ? { taskId: chat.taskId } : {}), toolUseId: block.id, ...needed });
    if (decision === 'chat') {
      if (!this.chatGrants.has(chat.id)) this.chatGrants.set(chat.id, new Set());
      this.chatGrants.get(chat.id).add(needed.kind);
    }
    return decision === 'once' || decision === 'chat';
  }

  async #runOne(chat, block, signal) {
    if (block.toolset_name === 'computer') {
      if (!this.computer) throw new Error("This computer has no screen to control, so the computer tools aren't available here.");
      if (!this.computerAllowed(chat)) throw new Error('Computer use is off for this agent. Ask the user to turn on Computer use if the task needs the screen.');
      return this.computer.execute(block.name, block.input ?? {}, chat);
    }
    if (block.name === 'bash') {
      if (block.input?.restart) {
        this.shellCwd.delete(chat.id);
        await this.restartShell(chat.id, chat.workspace);
        return 'The shell was restarted.';
      }
      if (typeof block.input?.command !== 'string') throw new Error('command is required');
      const { output, exitCode, timedOut, cwd } = await this.runShell({ chatId: chat.id, cwd: chat.workspace, command: block.input.command });
      if (cwd) this.shellCwd.set(chat.id, cwd);
      else this.shellCwd.delete(chat.id); // timed out or restarted: back in the workspace
      if (timedOut) throw new Error(output);
      const body = output || '(no output)';
      return exitCode === 0 ? body : `${body}\n[exit code ${exitCode}]`;
    }
    if (block.name === EDITOR.name) {
      return runEditor(chat.workspace, block.input ?? {});
    }
    const tool = this.toolsFor(chat).find((t) => t.name === block.name);
    if (!tool) throw new Error(`unknown tool: ${block.name}`);
    if (block.name === MEMORY_TOOL.name) {
      return runMemory(this.agents.memoryRoot(chat.agentId), block.input ?? {});
    }
    if (RUNTIME_TOOL_NAMES.has(block.name)) {
      assertValidInput(tool, block.input, INPUT_LIMITS);
      if (!this.runtimeTool) throw new Error(`${block.name} is not available here.`);
      return this.runtimeTool(chat, block, { signal });
    }
    if (AGENT_TOOL_NAMES.has(block.name)) {
      return runAgentTool(this.agents, block.name, block.input ?? {}, { onChange: this.onAgentsChanged });
    }
    throw new Error(`unknown tool: ${block.name}`);
  }

  /**
   * Runs every tool_use block in order and returns one tool_result per block.
   * Computer actions stop at the first failure; later computer blocks in the
   * same turn are answered with the halt text, as the toolset requires.
   * `onProgress(block, status, content)` reports each block's state to the UI.
   */
  async executeAll(chat, blocks, { signal, onProgress } = {}) {
    const results = [];
    let computerHalted = false;
    for (const block of blocks) {
      if (signal?.aborted) {
        results.push(result(block, 'Not executed: the user stopped the task.', true));
        continue;
      }
      if (block.toolset_name === 'computer' && computerHalted) {
        results.push(result(block, HALT_TEXT, true));
        onProgress?.(block, 'skipped');
        continue;
      }
      try {
        if (block.toolset_name === 'computer') this.computer?.check?.(block.name, chat);
        onProgress?.(block, 'waiting');
        const allowed = await this.#approved(chat, approvalFor(block, { safeRoots: this.safeRoots(chat), cwd: this.shellCwd.get(chat.id), connectorInfo: this.connectorInfo }), block);
        if (!allowed) {
          if (block.toolset_name === 'computer') computerHalted = true;
          results.push(result(block, 'The user denied this action.', true));
          onProgress?.(block, 'denied');
          continue;
        }
        onProgress?.(block, 'running');
        const content = await this.#runOne(chat, block, signal);
        results.push(result(block, content));
        onProgress?.(block, 'done', content);
      } catch (error) {
        if (block.toolset_name === 'computer') computerHalted = true;
        const message = String(error?.message ?? error);
        results.push(result(block, message, true));
        onProgress?.(block, 'error', message);
      }
    }
    return results;
  }

  forgetChat(chatId) {
    this.chatGrants.delete(chatId);
    this.shellCwd.delete(chatId);
  }
}
