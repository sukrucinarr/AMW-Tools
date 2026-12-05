// Keys and end-to-end encryption for phones that reach hopbot-server through
// a relay (src/relay/relay.js). The relay only passes bytes along: it
// can't read or change what a phone and its server say to each other.
//
// Each server has an Ed25519 key (config.json relayKey). Its public half is the
// server's id at the relay and travels in the pairing code, so the phone knows
// exactly which key its server holds.
//
//   relay -> server  { type: 'challenge', nonce }
//   server -> relay  { type: 'auth', host, signature }      signs "hopbot-relay-auth-v1\n<nonce>"
//
// A phone's connection starts with a handshake (both sides pick fresh X25519
// keys; the server signs them, so only the real server can answer):
//
//   phone -> server  { type: 'hello', v: 1, e }               e: the phone's X25519 public key
//   server -> phone  { type: 'welcome', v: 1, e, sig }        sig: Ed25519 over the transcript
//     transcript = "hopbot-e2e-v1\n" || host key || phone e || server e
//     keys = HKDF-SHA256(X25519(e, e'), salt = SHA-256(transcript), info = "hopbot-e2e-v1 keys", 64)
//            phone->server = keys[0..32), server->phone = keys[32..64)
//
// Every frame after that is binary: AES-256-GCM with the nonce
// 0x00000000 || uint64 big-endian frame number, counted separately each way, so
// a dropped, repeated or reordered frame fails to open. (AES because phones have
// it in hardware: the app's JavaScript can't encrypt fast enough on its own.) The phone's first frame
// is { type: 'auth', token }; the server checks the access token before anything
// else.
import crypto from 'node:crypto';

export const E2E_VERSION = 1;
const LABEL = 'hopbot-e2e-v1';
const RELAY_AUTH = 'hopbot-relay-auth-v1';
const TAG_BYTES = 16;

/** A server id at the relay: its Ed25519 public key, base64url (43 characters). */
export const HOST_ID = /^[A-Za-z0-9_-]{43}$/;

export class E2EError extends Error {}

// Node takes raw 32-byte keys only inside these DER wrappers.
const DER = {
  edPublic: Buffer.from('302a300506032b6570032100', 'hex'),
  edPrivate: Buffer.from('302e020100300506032b657004220420', 'hex'),
  xPublic: Buffer.from('302a300506032b656e032100', 'hex'),
};

const b64 = (bytes) => Buffer.from(bytes).toString('base64url');

function bytes(text, length, what) {
  const buf = typeof text === 'string' && /^[A-Za-z0-9_-]*$/.test(text) ? Buffer.from(text, 'base64url') : Buffer.alloc(0);
  if (buf.length !== length) throw new E2EError(`The ${what} is damaged.`);
  return buf;
}

const rawPublic = (keyObject) => keyObject.export({ format: 'der', type: 'spki' }).subarray(-32);
const edPublic = (hostId) => crypto.createPublicKey({ key: Buffer.concat([DER.edPublic, bytes(hostId, 32, 'server id')]), format: 'der', type: 'spki' });
const xPublic = (raw) => crypto.createPublicKey({ key: Buffer.concat([DER.xPublic, raw]), format: 'der', type: 'spki' });

/** A new server key, stored as its 32-byte seed in base64url. */
export function newRelayKey() {
  return crypto.randomBytes(32).toString('base64url');
}

/** The server's identity from its stored key: { privateKey, hostId }. */
export function relayIdentity(seed) {
  const privateKey = crypto.createPrivateKey({ key: Buffer.concat([DER.edPrivate, bytes(seed, 32, 'relay key')]), format: 'der', type: 'pkcs8' });
  return { privateKey, hostId: b64(rawPublic(crypto.createPublicKey(privateKey))) };
}

export function signRelayChallenge(identity, nonce) {
  return b64(crypto.sign(null, Buffer.from(`${RELAY_AUTH}\n${nonce}`), identity.privateKey));
}

/** For the relay: whether `signature` proves the sender holds the key named `hostId`. */
export function verifyRelayChallenge(hostId, nonce, signature) {
  try {
    return crypto.verify(null, Buffer.from(`${RELAY_AUTH}\n${nonce}`), edPublic(hostId), bytes(signature, 64, 'signature'));
  } catch {
    return false;
  }
}

function ephemeral() {
  const { publicKey, privateKey } = crypto.generateKeyPairSync('x25519');
  return { privateKey, raw: rawPublic(publicKey) };
}

function sessionKeys(privateKey, peerRaw, transcript) {
  const shared = crypto.diffieHellman({ privateKey, publicKey: xPublic(peerRaw) });
  if (shared.every((b) => b === 0)) throw new E2EError('The handshake used an unsafe key.');
  const salt = crypto.createHash('sha256').update(transcript).digest();
  const okm = Buffer.from(crypto.hkdfSync('sha256', shared, salt, `${LABEL} keys`, 64));
  return { phoneToServer: okm.subarray(0, 32), serverToPhone: okm.subarray(32) };
}

const transcriptOf = (hostId, phoneKey, serverKey) => Buffer.concat([Buffer.from(`${LABEL}\n`), bytes(hostId, 32, 'server id'), phoneKey, serverKey]);

/** Encrypts frames one way and opens them the other, each direction with its own key and counter. */
export class SecretBox {
  #sendKey;
  #receiveKey;
  #sent = 0n;
  #received = 0n;

  constructor(sendKey, receiveKey) {
    this.#sendKey = sendKey;
    this.#receiveKey = receiveKey;
  }

  static #nonce(counter) {
    const nonce = Buffer.alloc(12);
    nonce.writeBigUInt64BE(counter, 4);
    return nonce;
  }

  /** Text in, an encrypted frame out. */
  seal(text) {
    const cipher = crypto.createCipheriv('aes-256-gcm', this.#sendKey, SecretBox.#nonce(this.#sent++), { authTagLength: TAG_BYTES });
    return Buffer.concat([cipher.update(Buffer.from(text, 'utf8')), cipher.final(), cipher.getAuthTag()]);
  }

  /** An encrypted frame in, its text out; throws if it was changed, repeated or is out of order. */
  open(frame) {
    const data = Buffer.isBuffer(frame) ? frame : Buffer.from(frame);
    if (data.length < TAG_BYTES) throw new E2EError('A message was cut short.');
    const decipher = crypto.createDecipheriv('aes-256-gcm', this.#receiveKey, SecretBox.#nonce(this.#received), { authTagLength: TAG_BYTES });
    decipher.setAuthTag(data.subarray(data.length - TAG_BYTES));
    let plain;
    try {
      plain = Buffer.concat([decipher.update(data.subarray(0, data.length - TAG_BYTES)), decipher.final()]);
    } catch {
      throw new E2EError('A message failed its integrity check.');
    }
    this.#received++;
    return plain.toString('utf8');
  }
}

/** The server's side: answers a phone's hello. Returns the welcome to send and the session's box. */
export function acceptHandshake(identity, hello) {
  if (hello?.type !== 'hello' || hello.v !== E2E_VERSION) throw new E2EError('This phone speaks a different version of HopBot. Update the app or the server.');
  const phoneKey = bytes(hello.e, 32, 'phone key');
  const own = ephemeral();
  const transcript = transcriptOf(identity.hostId, phoneKey, own.raw);
  const keys = sessionKeys(own.privateKey, phoneKey, transcript);
  return {
    welcome: { type: 'welcome', v: E2E_VERSION, e: b64(own.raw), sig: b64(crypto.sign(null, transcript, identity.privateKey)) },
    box: new SecretBox(keys.serverToPhone, keys.phoneToServer),
  };
}

/**
 * The phone's side (used by tests and anything else that connects the way the
 * app does): `hello` to send, and `finish(welcome)` to check the server's
 * answer against `hostId` and get the session's box.
 */
export function startHandshake(hostId) {
  const own = ephemeral();
  return {
    hello: { type: 'hello', v: E2E_VERSION, e: b64(own.raw) },
    finish(welcome) {
      if (welcome?.type !== 'welcome' || welcome.v !== E2E_VERSION) throw new E2EError('The server answered in a way HopBot doesn’t understand.');
      const serverKey = bytes(welcome.e, 32, 'server key');
      const transcript = transcriptOf(hostId, own.raw, serverKey);
      if (!crypto.verify(null, transcript, edPublic(hostId), bytes(welcome.sig, 64, 'signature'))) throw new E2EError('This isn’t the server you paired with.');
      const keys = sessionKeys(own.privateKey, serverKey, transcript);
      return new SecretBox(keys.phoneToServer, keys.serverToPhone);
    },
  };
}
