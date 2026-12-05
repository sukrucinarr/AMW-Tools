import assert from 'node:assert/strict';
import { test } from 'node:test';
import { OAuthLoopback } from '../src/main/oauth-loopback.js';

test('the loopback hands the code to the runtime that asked, then stops listening', async () => {
  const calls = [];
  const runtime = { call: async (method, args) => { calls.push([method, args]); return { ok: true }; } };
  // The "browser": follows the sign-in page, which redirects back to the loopback.
  const browse = async (url) => {
    const state = new URL(url).searchParams.get('state');
    setTimeout(async () => {
      const stray = await fetch('http://127.0.0.1:47621/callback?code=x&state=someone-else');
      assert.equal(stray.status, 404, 'unknown states are refused');
      const page = await fetch(`http://127.0.0.1:47621/callback?code=abc&state=${state}`);
      assert.match(await page.text(), /Connected/);
    }, 20);
  };
  const loopback = new OAuthLoopback(browse);
  const result = await loopback.authorize('https://auth.example.com/authorize?client_id=c&state=s123', runtime);
  assert.deepEqual(result, { ok: true });
  assert.deepEqual(calls, [['connectors.finishAuth', ['s123', 'abc']]]);
  assert.equal(loopback.server, null, 'closed once nothing is waiting');
  await assert.rejects(loopback.authorize('http://evil.example.com/authorize?state=1', runtime), /https/);
  await assert.rejects(loopback.authorize('https://auth.example.com/authorize', runtime), /no state/);
});

test('a denied sign-in rejects with the reason', async () => {
  const loopback = new OAuthLoopback(async (url) => {
    const state = new URL(url).searchParams.get('state');
    setTimeout(() => fetch(`http://127.0.0.1:47621/callback?error=access_denied&error_description=User%20said%20no&state=${state}`), 20);
  });
  await assert.rejects(loopback.authorize('https://auth.example.com/a?state=s9', { call: async () => ({}) }), /User said no/);
  loopback.dispose();
});
