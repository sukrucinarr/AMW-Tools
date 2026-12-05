// Computer-use action metadata, kept free of Electron imports so it can be tested.
import { commandRisk } from './risk.js';

/** Members that only observe the screen; they never need the user's approval. */
export const OBSERVE_ONLY = new Set(['screenshot', 'zoom', 'cursor_position', 'wait']);

// Shortcuts that quit apps, delete files, close everything or end the session.
const RISKY_KEYS = [
  [/^(cmd|command|super|meta)\+q$/, 'Quits an app'],
  [/^(ctrl|control)\+(cmd|command)\+q$|^super\+l$/, 'Locks the computer'],
  [/^(cmd|command|super|meta)\+(shift\+)?(backspace|delete)$|^(shift\+)?(cmd|command)\+(shift\+)?(backspace|delete)$/, 'Deletes files'],
  [/^(cmd|command)\+(alt|option)\+(esc|escape)$/, 'Force quits apps'],
  [/^(cmd|command)\+shift\+q$|^(ctrl|control)\+(alt|option)\+(delete|del)$/, 'Logs out or ends the session'],
  [/^(alt|option)\+f4$/, 'Closes an app'],
];

/**
 * Why a computer action is sensitive, or null for everyday ones (clicks,
 * scrolling, ordinary typing). On the user's own computer only these ask under
 * the "only risky ones" policy: destructive shortcuts, and typing a risky command.
 */
export function computerRisk(name, input = {}, context = {}) {
  if (name === 'key' || name === 'hold_key') {
    const combo = String(input.text ?? '').toLowerCase().replace(/\s+/g, '');
    for (const [pattern, reason] of RISKY_KEYS) if (pattern.test(combo)) return reason;
    return null;
  }
  if (name === 'type') {
    const risk = commandRisk(String(input.text ?? '').trim(), context);
    return risk ? `Types a command that ${risk.charAt(0).toLowerCase()}${risk.slice(1)}` : null;
  }
  return null;
}

export function describeAction(name, input) {
  const at = input.coordinate ? ` at (${input.coordinate.join(', ')})` : '';
  switch (name) {
    case 'type':
      return `Type "${input.text}"`;
    case 'key':
      return `Press ${input.text}${input.repeat > 1 ? ` ×${input.repeat}` : ''}`;
    case 'hold_key':
      return `Hold ${input.text} for ${input.duration}s`;
    case 'scroll':
      return `Scroll ${input.scroll_direction} ×${input.scroll_amount}${at}`;
    case 'left_click_drag':
      return `Drag from (${input.start_coordinate?.join(', ')}) to (${input.coordinate?.join(', ')})`;
    default:
      return `${name.replace(/_/g, ' ')}${at}${input.text ? ` with ${input.text}` : ''}`;
  }
}
