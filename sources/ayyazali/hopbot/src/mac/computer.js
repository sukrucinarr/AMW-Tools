// Executes members of Claude's computer toolset (computer_toolset_20260801).
// Mouse and keyboard go through the native hopbot-input helper; screenshots go
// through screen.js. Coordinates from Claude are screenshot pixels and are mapped
// to display points using the most recent screenshot's geometry.
import { spawn } from 'node:child_process';
import path from 'node:path';
import readline from 'node:readline';
import { toDisplayPoint } from '../core/geometry.js';
import { captureScreen, zoomRegion } from './screen.js';

export class InputHelper {
  constructor(binaryPath) {
    this.binaryPath = binaryPath;
    this.pending = new Map();
    this.nextId = 1;
  }

  #ensure() {
    if (this.proc) return;
    this.proc = spawn(this.binaryPath, [], { stdio: ['pipe', 'pipe', 'inherit'] });
    readline.createInterface({ input: this.proc.stdout }).on('line', (line) => {
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        return;
      }
      const waiter = this.pending.get(msg.id);
      if (!waiter) return;
      this.pending.delete(msg.id);
      msg.ok ? waiter.resolve(msg.result) : waiter.reject(new Error(msg.error));
    });
    this.proc.on('exit', () => {
      this.proc = null;
      for (const waiter of this.pending.values()) waiter.reject(new Error('input helper exited'));
      this.pending.clear();
    });
  }

  request(op, params = {}) {
    this.#ensure();
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(`${JSON.stringify({ id, op, ...params })}\n`);
    });
  }

  dispose() {
    this.proc?.kill();
    this.proc = null;
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const image = (png) => [{ type: 'image', source: { type: 'base64', media_type: 'image/png', data: png.toString('base64') } }];
const ok = [{ type: 'text', text: 'OK' }];

export class Computer {
  constructor({ helper, onScreenshot } = {}) {
    this.helper = helper;
    this.onScreenshot = onScreenshot;
    this.shot = null;
  }

  async #screenshot() {
    const { png, shot } = await captureScreen();
    this.shot = shot;
    this.onScreenshot?.(png);
    return png;
  }

  async #point(coordinate) {
    if (!this.shot) await this.#screenshot();
    return toDisplayPoint(coordinate, this.shot);
  }

  /** Runs one member and returns tool_result content. Throws on failure. */
  async execute(name, input = {}) {
    const h = this.helper;
    switch (name) {
      case 'screenshot':
        return image(await this.#screenshot());
      case 'zoom':
        if (!this.shot) await this.#screenshot();
        return image(zoomRegion(this.shot, input.region));
      case 'cursor_position': {
        if (!this.shot) await this.#screenshot();
        const p = await h.request('cursor_position');
        const x = Math.round(((p.x - this.shot.originX) * this.shot.width) / this.shot.pointWidth);
        const y = Math.round(((p.y - this.shot.originY) * this.shot.height) / this.shot.pointHeight);
        return [{ type: 'text', text: `X=${x}, Y=${y}` }];
      }
      case 'wait':
        await sleep(Math.min(Number(input.duration) || 1, 300) * 1000);
        return ok;
      case 'mouse_move':
        await h.request('mouse_move', { coordinate: await this.#point(input.coordinate) });
        return ok;
      case 'left_click':
      case 'right_click':
      case 'middle_click':
      case 'double_click':
      case 'triple_click': {
        const button = name === 'right_click' ? 'right' : name === 'middle_click' ? 'middle' : 'left';
        const count = name === 'double_click' ? 2 : name === 'triple_click' ? 3 : 1;
        const coordinate = input.coordinate ? await this.#point(input.coordinate) : undefined;
        await h.request('click', { button, count, coordinate, text: input.text });
        break;
      }
      case 'left_click_drag':
        await h.request('drag', {
          start_coordinate: await this.#point(input.start_coordinate),
          coordinate: await this.#point(input.coordinate),
          text: input.text,
        });
        break;
      case 'left_mouse_down':
      case 'left_mouse_up':
        await h.request(name);
        break;
      case 'scroll':
        await h.request('scroll', {
          scroll_direction: input.scroll_direction,
          scroll_amount: input.scroll_amount,
          coordinate: input.coordinate ? await this.#point(input.coordinate) : undefined,
          text: input.text,
        });
        break;
      case 'type':
        await h.request('type', { value: String(input.text ?? '') });
        break;
      case 'key':
        await h.request('key', { value: String(input.text ?? ''), repeat: input.repeat });
        break;
      case 'hold_key':
        await h.request('hold_key', { value: String(input.text ?? ''), duration: input.duration });
        break;
      default:
        throw new Error(`unsupported computer action: ${name}`);
    }
    await sleep(150); // let the UI settle before Claude's next screenshot
    return ok;
  }

  dispose() {
    this.helper?.dispose();
  }
}

export function helperPath(appRoot) {
  return path.join(appRoot, 'native/bin/hopbot-input');
}
