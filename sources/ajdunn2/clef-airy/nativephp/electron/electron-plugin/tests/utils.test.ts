import axios from 'axios';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it, vi } from 'vitest';
import { configureSigning } from '../src/server/nativeEventSignature';
import state from '../src/server/state';
import { notifyLaravel } from '../src/server/utils';

vi.mock('axios');
vi.mock('electron-store');

describe('Utils test', () => {
    it('notifies laravel', async () => {
        state.phpPort = 8000;
        state.randomSecret = 'i-am-secret';

        await notifyLaravel('endpoint', { payload: 'payload' });

        expect(axios.post).toHaveBeenCalledWith(
            `http://127.0.0.1:8000/_native/api/endpoint`,
            { payload: 'payload' },
            {
                headers: {
                    'X-NativePHP-Secret': 'i-am-secret',
                },
            },
        );
    });

    it('signs event posts with the app key', async () => {
        const directory = mkdtempSync(join(tmpdir(), 'clef-airy-'));
        const key = Buffer.from('0123456789abcdef0123456789abcdef').toString('base64');
        writeFileSync(join(directory, '.env'), `APP_KEY=base64:${key}\n`);
        expect(configureSigning(directory)).toBe(true);

        state.phpPort = 8000;
        state.randomSecret = 'i-am-secret';

        await notifyLaravel('events', { event: 'App\\Events\\Something' });

        const call = vi.mocked(axios.post).mock.calls.at(-1);
        const body = call?.[1];
        const config = call?.[2] as { headers: Record<string, string> };

        expect(body).toBe('{"event":"App\\\\Events\\\\Something"}');
        expect(config.headers['Content-Type']).toBe('application/json');
        expect(config.headers['X-NativePHP-Secret']).toBe('i-am-secret');
        expect(config.headers['X-Native-Event-Signature']).toMatch(/^[a-f0-9]{64}$/);
        expect(config.headers['X-Native-Event-Nonce']).toMatch(/^[a-f0-9]{32}$/);
        expect(config.headers['X-Native-Event-Timestamp']).toMatch(/^\d+$/);
    });
});
