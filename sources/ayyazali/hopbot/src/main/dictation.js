// Dictation for the message box: drives native/bin/hopbot-speech (Apple's speech
// recognizer, on-device when the language supports it) and forwards its events
// to the window. Dictation always happens on this Mac, whichever computer the
// agent runs on. One session at a time; the helper starts on first use.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import { EventEmitter } from 'node:events';

export class Dictation extends EventEmitter {
  constructor(helperPath) {
    super();
    this.helperPath = helperPath;
    this.proc = null;
    this.buffer = '';
  }

  get available() {
    return process.platform === 'darwin' && fs.existsSync(this.helperPath);
  }

  #ensure() {
    if (this.proc) return this.proc;
    const proc = spawn(this.helperPath, [], { stdio: ['pipe', 'pipe', 'ignore'] });
    this.proc = proc;
    this.buffer = '';
    proc.stdout.setEncoding('utf8');
    proc.stdout.on('data', (chunk) => {
      this.buffer += chunk;
      let newline;
      while ((newline = this.buffer.indexOf('\n')) >= 0) {
        const line = this.buffer.slice(0, newline);
        this.buffer = this.buffer.slice(newline + 1);
        try {
          this.emit('event', JSON.parse(line));
        } catch {
          // not ours
        }
      }
    });
    proc.on('exit', () => {
      if (this.proc !== proc) return;
      this.proc = null;
      this.emit('event', { type: 'state', value: 'stopped' });
    });
    proc.on('error', (error) => this.emit('event', { type: 'error', code: 'failed', message: error.message }));
    return proc;
  }

  #send(command) {
    this.#ensure().stdin.write(`${JSON.stringify(command)}\n`);
  }

  start(locale) {
    if (!this.available) {
      this.emit('event', { type: 'error', code: 'unavailable', message: 'Dictation needs macOS.' });
      return;
    }
    this.#send({ cmd: 'start', ...(typeof locale === 'string' && /^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$/.test(locale) ? { locale } : {}) });
  }

  stop() {
    if (this.proc) this.#send({ cmd: 'stop' });
  }

  cancel() {
    if (this.proc) this.#send({ cmd: 'cancel' });
  }

  dispose() {
    this.proc?.stdin.end();
    this.proc?.kill();
    this.proc = null;
  }
}
