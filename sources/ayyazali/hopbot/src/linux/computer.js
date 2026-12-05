// Executes members of Claude's computer toolset on a Linux server's virtual
// display (src/server/display.js), with the same execute(name, input) interface
// and results as src/mac/computer.js. Screenshots come from ImageMagick and are
// scaled to 1280x800, so Claude's coordinates map back through toDisplayPoint;
// mouse and keyboard go through xdotool. Every command runs through execFile with
// an argument list, never a shell, and with DISPLAY/XAUTHORITY for that screen.
import { execFile } from 'node:child_process';
import { screenshotSize, toDisplayPoint, MAX_EDGE } from '../core/geometry.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const image = (png) => [{ type: 'image', source: { type: 'base64', media_type: 'image/png', data: png.toString('base64') } }];
const ok = [{ type: 'text', text: 'OK' }];
const MAX_TYPE = 20_000;

const BUTTONS = { left_click: 1, middle_click: 2, right_click: 3, double_click: 1, triple_click: 1 };
const CLICKS = { double_click: 2, triple_click: 3 };
const SCROLL_BUTTONS = { up: 4, down: 5, left: 6, right: 7 };

const MODIFIERS = {
  shift: 'shift', ctrl: 'ctrl', control: 'ctrl', alt: 'alt', option: 'alt', opt: 'alt',
  super: 'super', cmd: 'super', command: 'super', meta: 'super', win: 'super',
};
const KEYS = {
  return: 'Return', enter: 'Return', kp_enter: 'KP_Enter', tab: 'Tab', space: 'space',
  backspace: 'BackSpace', delete: 'Delete', del: 'Delete', insert: 'Insert', escape: 'Escape', esc: 'Escape',
  left: 'Left', right: 'Right', up: 'Up', down: 'Down', home: 'Home', end: 'End',
  page_up: 'Prior', pageup: 'Prior', prior: 'Prior', page_down: 'Next', pagedown: 'Next', next: 'Next',
  volumeup: 'XF86AudioRaiseVolume', volumedown: 'XF86AudioLowerVolume', mute: 'XF86AudioMute',
  '-': 'minus', '=': 'equal', ',': 'comma', '.': 'period', '/': 'slash', ';': 'semicolon', "'": 'apostrophe',
  '`': 'grave', '\\': 'backslash', '[': 'bracketleft', ']': 'bracketright', '+': 'plus',
};

/**
 * Turns one combo ("ctrl+shift+t", "Return", "cmd+c") into an xdotool keysym
 * sequence. Throws on anything that isn't a key name, so nothing that looks like
 * an option ever reaches xdotool.
 */
export function xdotoolCombo(combo) {
  let parts = String(combo).trim().split('+');
  // "ctrl++" is ctrl and the plus key.
  if (parts.length >= 2 && parts.at(-1) === '' && parts.at(-2) === '') parts = [...parts.slice(0, -2), '+'];
  const key = parts.pop();
  if (!key) throw new Error(`empty key combo: ${combo}`);
  const mods = parts.map((part) => {
    const mod = MODIFIERS[part.trim().toLowerCase()];
    if (!mod) throw new Error(`unknown modifier: ${part}`);
    return mod;
  });
  const lower = key.toLowerCase();
  let sym = KEYS[lower] ?? MODIFIERS[lower];
  if (!sym && /^f([1-9]|1[0-9]|2[0-4])$/.test(lower)) sym = lower.toUpperCase();
  if (!sym && /^[A-Za-z0-9]$/.test(key)) sym = key;
  if (!sym && /^[A-Za-z][A-Za-z0-9_]*$/.test(key)) sym = key; // other X keysyms, e.g. KP_Add, XF86Back
  if (!sym) throw new Error(`unknown key: ${key}`);
  return [...mods, sym].join('+');
}

/** Splits key text into combos ("ctrl+a Delete" is two). */
export function xdotoolCombos(text) {
  const combos = String(text ?? '').trim().split(/\s+/).filter(Boolean);
  if (!combos.length) throw new Error('text is required: the key or key combination to press');
  return combos.map(xdotoolCombo);
}

/** Modifiers to hold during a click or scroll ("shift", "ctrl+alt"). */
export function heldModifiers(text) {
  if (!text) return [];
  return String(text).split('+').map((part) => {
    const mod = MODIFIERS[part.trim().toLowerCase()];
    if (!mod) throw new Error(`unknown modifier: ${part}`);
    return mod;
  });
}

function point(value, name = 'coordinate') {
  if (!Array.isArray(value) || value.length !== 2 || !value.every((n) => Number.isFinite(Number(n)))) throw new Error(`${name} must be [x, y]`);
  return value.map(Number);
}

/** Runs a program; resolves with its stdout (a Buffer). */
export function execRunner(env) {
  return (command, args, { input } = {}) =>
    new Promise((resolve, reject) => {
      const child = execFile(command, args, { env, encoding: 'buffer', maxBuffer: 64 * 1024 * 1024, timeout: 30_000 }, (error, stdout, stderr) => {
        if (error) reject(new Error(`${command} failed: ${stderr?.toString().trim() || error.message}`));
        else resolve(stdout);
      });
      if (input) child.stdin.end(input);
      else child.stdin.end();
    });
}

export class LinuxComputer {
  /**
   * @param {object} options
   * @param {string} options.display      e.g. ':1'
   * @param {string} [options.xauthority]
   * @param {(command, args, { input }) => Promise<Buffer>} [options.run]  for tests
   * @param {number} [options.width]      the display's size in pixels
   * @param {number} [options.height]
   * @param {number} [options.settleMs]   pause after input, before the next screenshot
   */
  constructor({ display, xauthority, run, width = 1920, height = 1200, settleMs = 150 }) {
    this.run = run ?? execRunner({ ...process.env, DISPLAY: display, ...(xauthority ? { XAUTHORITY: xauthority } : {}) });
    this.pointWidth = width;
    this.pointHeight = height;
    this.settleMs = settleMs;
    this.shot = null;
  }

  get geometry() {
    const { width, height } = screenshotSize(this.pointWidth, this.pointHeight);
    return { originX: 0, originY: 0, pointWidth: this.pointWidth, pointHeight: this.pointHeight, width, height };
  }

  xdotool(args) {
    return this.run('xdotool', args.map(String));
  }

  async #screenshot() {
    const full = await this.run('import', ['-window', 'root', '-depth', '8', 'png:-']);
    const geometry = this.geometry;
    const png = await this.run('convert', ['png:-', '-resize', `${geometry.width}x${geometry.height}!`, '-depth', '8', 'png:-'], { input: full });
    this.shot = { ...geometry, full };
    return png;
  }

  /** Display pixels for a screenshot coordinate, clamped to the screen. */
  #point(coordinate, name) {
    const [x, y] = toDisplayPoint(point(coordinate, name), this.shot ?? this.geometry);
    return [Math.min(this.pointWidth - 1, Math.max(0, Math.round(x))), Math.min(this.pointHeight - 1, Math.max(0, Math.round(y)))];
  }

  async #zoom(region) {
    if (!Array.isArray(region) || region.length !== 4) throw new Error('region must be [x0, y0, x1, y1]');
    const [x0, y0, x1, y1] = region.map(Number);
    if (!(x1 > x0 && y1 > y0)) throw new Error('region must have x1 > x0 and y1 > y0');
    if (!this.shot) await this.#screenshot();
    const fx = this.pointWidth / this.shot.width;
    const fy = this.pointHeight / this.shot.height;
    const left = Math.max(0, Math.round(x0 * fx));
    const top = Math.max(0, Math.round(y0 * fy));
    const width = Math.min(Math.round((x1 - x0) * fx), this.pointWidth - left);
    const height = Math.min(Math.round((y1 - y0) * fy), this.pointHeight - top);
    if (width < 1 || height < 1) throw new Error('region is outside the screen');
    return this.run('convert', ['png:-', '-crop', `${width}x${height}+${left}+${top}`, '+repage', '-resize', `${MAX_EDGE}x${MAX_EDGE}>`, '-depth', '8', 'png:-'], { input: this.shot.full });
  }

  /** Holds modifiers around `body` (xdotool keydown/keyup). */
  async #withModifiers(text, body) {
    const mods = heldModifiers(text);
    if (mods.length) await this.xdotool(['keydown', mods.join('+')]);
    try {
      await body();
    } finally {
      if (mods.length) await this.xdotool(['keyup', mods.join('+')]);
    }
  }

  /** Runs one member and returns tool_result content. Throws on failure. */
  async execute(name, input = {}) {
    switch (name) {
      case 'screenshot':
        return image(await this.#screenshot());
      case 'zoom':
        return image(await this.#zoom(input.region));
      case 'cursor_position': {
        const out = (await this.xdotool(['getmouselocation', '--shell'])).toString();
        const px = Number(/X=(\d+)/.exec(out)?.[1]);
        const py = Number(/Y=(\d+)/.exec(out)?.[1]);
        const g = this.shot ?? this.geometry;
        return [{ type: 'text', text: `X=${Math.round((px * g.width) / g.pointWidth)}, Y=${Math.round((py * g.height) / g.pointHeight)}` }];
      }
      case 'wait':
        await sleep(Math.min(Number(input.duration) || 1, 300) * 1000);
        return ok;
      case 'mouse_move':
        await this.xdotool(['mousemove', '--sync', ...this.#point(input.coordinate)]);
        break;
      case 'left_click':
      case 'right_click':
      case 'middle_click':
      case 'double_click':
      case 'triple_click': {
        if (input.coordinate) await this.xdotool(['mousemove', '--sync', ...this.#point(input.coordinate)]);
        const count = CLICKS[name] ?? 1;
        await this.#withModifiers(input.text, () => this.xdotool(['click', ...(count > 1 ? ['--repeat', count, '--delay', 80] : []), BUTTONS[name]]));
        break;
      }
      case 'left_click_drag': {
        const start = this.#point(input.start_coordinate, 'start_coordinate');
        const end = this.#point(input.coordinate);
        await this.#withModifiers(input.text, async () => {
          await this.xdotool(['mousemove', '--sync', ...start]);
          await this.xdotool(['mousedown', 1]);
          // A few steps in between, so apps see a drag rather than a jump.
          for (const t of [0.25, 0.5, 0.75, 1]) {
            await this.xdotool(['mousemove', '--sync', Math.round(start[0] + (end[0] - start[0]) * t), Math.round(start[1] + (end[1] - start[1]) * t)]);
          }
          await this.xdotool(['mouseup', 1]);
        });
        break;
      }
      case 'left_mouse_down':
        await this.xdotool(['mousedown', 1]);
        break;
      case 'left_mouse_up':
        await this.xdotool(['mouseup', 1]);
        break;
      case 'scroll': {
        const button = SCROLL_BUTTONS[input.scroll_direction];
        if (!button) throw new Error('scroll_direction must be up, down, left or right');
        const amount = Math.min(Math.max(1, Math.round(Number(input.scroll_amount) || 1)), 50);
        if (input.coordinate) await this.xdotool(['mousemove', '--sync', ...this.#point(input.coordinate)]);
        await this.#withModifiers(input.text, () => this.xdotool(['click', '--repeat', amount, '--delay', 30, button]));
        break;
      }
      case 'type': {
        const text = String(input.text ?? '');
        if (text.length > MAX_TYPE) throw new Error(`text is longer than ${MAX_TYPE} characters; type it in parts or use the shell`);
        await this.xdotool(['type', '--delay', 12, '--', text]);
        break;
      }
      case 'key': {
        const repeat = Math.min(Math.max(1, Math.round(Number(input.repeat) || 1)), 100);
        await this.xdotool(['key', '--clearmodifiers', ...(repeat > 1 ? ['--repeat', repeat, '--repeat-delay', 50] : []), ...xdotoolCombos(input.text)]);
        break;
      }
      case 'hold_key': {
        const combos = xdotoolCombos(input.text);
        const seconds = Math.min(Math.max(0, Number(input.duration) || 0), 30);
        await this.xdotool(['keydown', ...combos]);
        try {
          await sleep(seconds * 1000);
        } finally {
          await this.xdotool(['keyup', ...combos]);
        }
        break;
      }
      default:
        throw new Error(`unsupported computer action: ${name}`);
    }
    await sleep(this.settleMs); // let the UI settle before Claude's next screenshot
    return ok;
  }
}
