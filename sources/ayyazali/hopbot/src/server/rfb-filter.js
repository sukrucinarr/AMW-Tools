// Reads the client-to-server half of an RFB (VNC) stream as it passes through
// the /screen bridge. In view mode it drops input (key, pointer and clipboard
// messages) before they reach x11vnc, as a second layer behind x11vnc's own
// -viewonly. In control mode it lets everything through and reports input, so
// the desktop lease can tell when the user stops using the screen.
//
// Only the messages noVNC sends to a server that uses no authentication are
// understood; anything else ends the connection rather than being guessed at.

export class RfbProtocolError extends Error {}

/** Client message types (RFC 6143 section 7.5, plus the extensions noVNC uses). */
export const MSG = {
  setPixelFormat: 0,
  setEncodings: 2,
  updateRequest: 3,
  key: 4,
  pointer: 5,
  cutText: 6,
  enableContinuousUpdates: 150,
  fence: 248,
  qemu: 255,
};

const INPUT = new Set([MSG.key, MSG.pointer, MSG.cutText, MSG.qemu]);
const MAX_CUT_TEXT = 10 * 1024 * 1024;

export class RfbInputFilter {
  /**
   * @param {object} options
   * @param {boolean} options.allowInput  false in view mode
   * @param {() => void} [options.onInput]  called for each input message seen
   */
  constructor({ allowInput, onInput } = {}) {
    this.allowInput = Boolean(allowInput);
    this.onInput = onInput;
    this.buffer = Buffer.alloc(0);
    // Before its first message the client sends its protocol version (12 bytes),
    // the security type it picked (1 byte, from version 3.7 on) and ClientInit (1 byte).
    this.phase = 'version';
    this.dropped = 0;
  }

  /** Takes the next chunk from the client; returns the bytes to forward to the server. */
  push(chunk) {
    this.buffer = this.buffer.length ? Buffer.concat([this.buffer, chunk]) : Buffer.from(chunk);
    const out = [];
    for (;;) {
      const size = this.#nextSize();
      if (size === null || this.buffer.length < size) break;
      const message = this.buffer.subarray(0, size);
      this.buffer = this.buffer.subarray(size);
      if (this.#keep(message)) out.push(message);
      else this.dropped++;
    }
    return out.length === 1 ? out[0] : Buffer.concat(out);
  }

  /** The size of the next message, or null when more bytes are needed to tell. */
  #nextSize() {
    const b = this.buffer;
    if (b.length < 1) return null;
    switch (this.phase) {
      case 'version':
        return 12;
      case 'security':
        if (b[0] !== 1) throw new RfbProtocolError('only the "None" security type is bridged');
        return 1;
      case 'init':
        return 1;
    }
    switch (b[0]) {
      case MSG.setPixelFormat:
        return 20;
      case MSG.setEncodings:
        return b.length < 4 ? null : 4 + 4 * b.readUInt16BE(2);
      case MSG.updateRequest:
        return 10;
      case MSG.key:
        return 8;
      case MSG.pointer:
        return 6;
      case MSG.cutText: {
        if (b.length < 8) return null;
        // A negative length is the extended clipboard format; the size is its absolute value.
        const length = Math.abs(b.readInt32BE(4));
        if (length > MAX_CUT_TEXT) throw new RfbProtocolError('clipboard message too large');
        return 8 + length;
      }
      case MSG.enableContinuousUpdates:
        return 10;
      case MSG.fence:
        return b.length < 9 ? null : 9 + b[8];
      case MSG.qemu:
        // noVNC sends only the QEMU extended key event (subtype 0), 12 bytes.
        if (b.length < 2) return null;
        if (b[1] !== 0) throw new RfbProtocolError(`unsupported QEMU message ${b[1]}`);
        return 12;
      default:
        throw new RfbProtocolError(`unsupported client message ${b[0]}`);
    }
  }

  #keep(message) {
    switch (this.phase) {
      case 'version': {
        const match = /^RFB (\d{3})\.(\d{3})\n$/.exec(message.toString('latin1'));
        if (!match) throw new RfbProtocolError('not an RFB client');
        this.phase = Number(match[2]) >= 7 ? 'security' : 'init';
        return true;
      }
      case 'security':
        this.phase = 'init';
        return true;
      case 'init':
        this.phase = 'messages';
        return true;
    }
    if (!INPUT.has(message[0])) return true;
    this.onInput?.();
    return this.allowInput;
  }
}
