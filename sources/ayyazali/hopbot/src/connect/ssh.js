// Thin promise wrapper around ssh2 for installing and reaching hopbot-server.
// Host keys are pinned: the first connection shows the user the server's
// fingerprint to confirm, and later connections refuse a different key.
import crypto from 'node:crypto';
import net from 'node:net';
import ssh2 from 'ssh2';

const { Client, utils } = ssh2;

export class HostKeyMismatch extends Error {}

export function fingerprintOf(keyBlob) {
  return `SHA256:${crypto.createHash('sha256').update(keyBlob).digest('base64').replace(/=+$/, '')}`;
}

/** A new ed25519 key pair in OpenSSH format for HopBot to log in with. */
export function generateKeyPair(comment = 'hopbot') {
  const pair = utils.generateKeyPairSync('ed25519', { comment });
  return { privateKey: pair.private, publicKey: pair.public.trim() };
}

/** Throws a readable error if a private key can't be parsed (or needs a passphrase). */
export function checkPrivateKey(privateKey, passphrase) {
  const parsed = utils.parseKey(privateKey, passphrase || undefined);
  if (parsed instanceof Error) {
    throw new Error(/encrypted|passphrase/i.test(parsed.message) ? 'This key is protected by a passphrase. Enter it to continue.' : `Couldn't read this key: ${parsed.message}`);
  }
  const key = Array.isArray(parsed) ? parsed[0] : parsed;
  return { type: key.type, publicKey: `${key.type} ${key.getPublicSSH().toString('base64')}` };
}

function friendly(error, { host, port }) {
  const msg = String(error?.message ?? error);
  if (error?.level === 'client-authentication' || /authentication methods failed/i.test(msg)) return new Error(`The server at ${host} didn't accept these credentials.`);
  if (/ENOTFOUND|EAI_AGAIN/.test(msg)) return new Error(`Couldn't find a server called ${host}. Check the address.`);
  if (/ECONNREFUSED/.test(msg)) return new Error(`${host} refused the connection on port ${port}. Is SSH running there, and is the port right?`);
  if (/ETIMEDOUT|Timed out/i.test(msg)) return new Error(`Timed out connecting to ${host}:${port}. Check the address and any firewall.`);
  return error instanceof Error ? error : new Error(msg);
}

/**
 * Opens an SSH connection.
 * @param {object} options  { host, port, username, privateKey?, passphrase?, password?, fingerprint? }
 *   With `fingerprint`, the server's host key must match it exactly.
 * @returns {Promise<SshConnection>}
 */
export function connect({ host, port = 22, username, privateKey, passphrase, password, fingerprint, readyTimeout = 20_000 }) {
  return new Promise((resolve, reject) => {
    const client = new Client();
    let seen = null;
    let mismatch = false;
    client
      .on('ready', () => resolve(new SshConnection(client, seen)))
      .on('error', (error) => reject(mismatch ? new HostKeyMismatch(`The server's identity changed (expected ${fingerprint}, got ${seen}). If you rebuilt the server this is expected; otherwise someone may be intercepting the connection.`) : friendly(error, { host, port })))
      .connect({
        host,
        port,
        username,
        privateKey,
        passphrase: passphrase || undefined,
        password: password || undefined,
        readyTimeout,
        keepaliveInterval: 15_000,
        keepaliveCountMax: 4,
        hostVerifier: (key) => {
          seen = fingerprintOf(key);
          if (fingerprint && seen !== fingerprint) {
            mismatch = true;
            return false;
          }
          return true;
        },
      });
  });
}

/** Learns a server's host key fingerprint without logging in. */
export function probeFingerprint({ host, port = 22, timeout = 15_000 }) {
  return new Promise((resolve, reject) => {
    const client = new Client();
    let seen = null;
    client
      .on('error', (error) => (seen ? resolve(seen) : reject(friendly(error, { host, port }))))
      .on('ready', () => {
        client.end();
        resolve(seen);
      })
      .connect({
        host,
        port,
        username: 'hopbot-probe',
        readyTimeout: timeout,
        // Record the key, then refuse it so no login is attempted.
        hostVerifier: (key) => {
          seen = fingerprintOf(key);
          return false;
        },
      });
  });
}

export class SshConnection {
  constructor(client, fingerprint) {
    this.client = client;
    this.fingerprint = fingerprint;
    this.closed = false;
    client.on('close', () => {
      this.closed = true;
      this.onClose?.();
    });
  }

  /** Runs a command; resolves { code, stdout, stderr }. `input` is written to stdin. */
  exec(command, { input, timeoutMs = 600_000 } = {}) {
    return new Promise((resolve, reject) => {
      this.client.exec(command, (error, stream) => {
        if (error) return reject(error);
        let stdout = '';
        let stderr = '';
        const timer = setTimeout(() => {
          stream.close();
          reject(new Error(`Timed out after ${Math.round(timeoutMs / 1000)}s: ${command.slice(0, 80)}`));
        }, timeoutMs);
        stream.on('data', (d) => (stdout += d));
        stream.stderr.on('data', (d) => (stderr += d));
        stream.on('close', (code) => {
          clearTimeout(timer);
          resolve({ code: code ?? 0, stdout, stderr });
        });
        if (input !== undefined) stream.end(input);
        else stream.end();
      });
    });
  }

  /** Like exec, but throws with stderr when the command fails. */
  async run(command, options) {
    const result = await this.exec(command, options);
    if (result.code !== 0) {
      const detail = (result.stderr || result.stdout).trim().split('\n').slice(-6).join('\n');
      throw new Error(detail || `command failed with exit code ${result.code}`);
    }
    return result.stdout;
  }

  upload(localPath, remotePath) {
    return new Promise((resolve, reject) => {
      this.client.sftp((error, sftp) => {
        if (error) return reject(error);
        sftp.fastPut(localPath, remotePath, (err) => {
          sftp.end();
          err ? reject(err) : resolve();
        });
      });
    });
  }

  /**
   * Listens on 127.0.0.1:<random port> and forwards each connection to
   * remoteHost:remotePort on the server's side. Returns { port, close }.
   */
  forward(remotePort, remoteHost = '127.0.0.1') {
    return new Promise((resolve, reject) => {
      const server = net.createServer((socket) => {
        this.client.forwardOut('127.0.0.1', socket.remotePort ?? 0, remoteHost, remotePort, (error, stream) => {
          if (error) {
            socket.destroy();
            return;
          }
          socket.pipe(stream).pipe(socket);
          stream.on('close', () => socket.destroy());
          socket.on('close', () => stream.close?.());
        });
      });
      server.once('error', reject);
      server.listen(0, '127.0.0.1', () => resolve({ port: server.address().port, close: () => server.close() }));
    });
  }

  end() {
    this.client.end();
  }
}
