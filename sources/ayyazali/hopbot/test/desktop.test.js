import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { desktopApps, desktopFiles, openboxRc, prepareDesktop, quoteArg } from '../src/server/desktop.js';
import { browserArgs, processSpecs } from '../src/server/display.js';
import { readWorkspace } from '../src/core/store.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hb-desk-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

const home = '/home/deploy/.hopbot-server';
const workspace = '/home/deploy/HopBot';
const args = browserArgs({ profileDir: `${home}/browser` });
const apps = desktopApps({ browser: '/usr/bin/chromium', browserArgs: args, workspace });

test('the desktop has Chromium, Files and Terminal, all on the agents\' workspace', () => {
  assert.deepEqual(apps.map((a) => a.name), ['Chromium', 'Files', 'Terminal']);
  assert.deepEqual(apps[1].argv, ['pcmanfm', workspace]);
  assert.deepEqual(apps[2].argv, ['lxterminal', `--working-directory=${workspace}`]);
  // The launchers start the same browser, with the same profile, as the screen does.
  assert.deepEqual(apps[0].argv, ['/usr/bin/chromium', ...args]);
  assert.deepEqual(desktopApps({ browser: null, workspace }).map((a) => a.id), ['files', 'terminal']);
});

test('desktop files never point at HopBot\'s own folder', () => {
  const dir = `${home}/desktop`;
  const files = desktopFiles({ dir, apps, workspace, wallpaper: `${dir}/wallpaper.png` });
  assert.deepEqual(Object.keys(files).filter((f) => f.startsWith('Desktop/')).sort(), ['Desktop/agents-files.desktop', 'Desktop/chromium.desktop', 'Desktop/files.desktop', 'Desktop/terminal.desktop']);
  assert.match(files['Desktop/agents-files.desktop'], /^URL=file:\/\/\/home\/deploy\/HopBot$/m);
  assert.match(files['Desktop/files.desktop'], /^Exec=pcmanfm \/home\/deploy\/HopBot$/m);
  // Only the browser profile (its own data) and the generated desktop live under ~/.hopbot-server.
  for (const [name, content] of Object.entries(files)) {
    for (const line of content.split('\n').filter((l) => l.includes(home))) {
      assert.match(line, /\.hopbot-server\/(browser|desktop)/, `${name}: ${line}`);
    }
  }
  assert.match(files['config/pcmanfm/default/desktop-items-0.conf'], /^show_wm_menu=1$/m);
  assert.match(files['config/libfm/libfm.conf'], /^quick_exec=1$/m);
  assert.match(files['config/pcmanfm/default/pcmanfm.conf'], /^show_statusbar=1$/m, 'free disk space shows in the status bar');
  assert.equal(files['config/user-dirs.dirs'], `XDG_DESKTOP_DIR="${dir}/Desktop"\n`);
  const menu = files['config/openbox/menu.xml'];
  assert.match(menu, /<menu id="root-menu"/);
  assert.match(menu, /label="Agents&#39;|label="Agents' files"/);
  const tint2 = files['config/tint2/tint2rc'];
  assert.match(tint2, /^panel_position = bottom center horizontal$/m);
  assert.match(tint2, /^mouse_left = toggle_iconify$/m, 'a taskbar button brings a minimized window back');
  assert.equal(tint2.match(/^launcher_item_app = /gm).length, 3);
});

test('launch commands are quoted for .desktop files and openbox', () => {
  assert.equal(quoteArg('/usr/bin/chromium'), '/usr/bin/chromium');
  assert.equal(quoteArg('--window-size=1920,1200'), '--window-size=1920,1200');
  assert.equal(quoteArg('/home/my user/Hop "Bot"'), '"/home/my user/Hop \\"Bot\\""');
  assert.equal(quoteArg('100%'), '100%%');
  assert.equal(quoteArg('$HOME'), '"\\$HOME"');
});

test('openbox gets one desktop and readable fonts', () => {
  const rc = '<theme><font place="MenuItem"><size>9</size></font></theme>\n<desktops><number>4</number></desktops><other><size>3</size></other>';
  assert.equal(openboxRc(rc), '<theme><font place="MenuItem"><size>11</size></font></theme>\n<desktops><number>1</number></desktops><other><size>3</size></other>');
});

test('the browser opens with the desktop but is never restarted after it is closed', () => {
  const specs = processSpecs({ display: ':1', xauth: '/h/run/xauth', runDir: '/h/run', browser: '/usr/bin/chromium', profileDir: '/h/browser', tint2rc: '/h/desktop/config/tint2/tint2rc' });
  const byName = Object.fromEntries(specs.map((s) => [s.name, s]));
  assert.deepEqual(byName.taskbar.args, ['-c', '/h/desktop/config/tint2/tint2rc']);
  assert.deepEqual(byName.desktop.args, ['--desktop']);
  assert.equal(byName.browser.once, true);
  assert.ok(!byName.taskbar.once && !byName.desktop.once && !byName.openbox.once);
  const bare = processSpecs({ display: ':1', xauth: 'x', runDir: '/r', browser: null, desktop: { tint2: false, pcmanfm: false } });
  assert.deepEqual(bare.map((s) => s.name), ['xvfb', 'openbox', 'vnc', 'vnc-view'], 'older screens without the desktop packages still start');
});

test('prepareDesktop writes executable launchers and makes the workspace', async () => {
  const h = path.join(tmp, 'home');
  const ws = path.join(tmp, 'Work Space');
  const systemRc = path.join(tmp, 'rc.xml');
  fs.writeFileSync(systemRc, '<number>4</number>');
  const out = await prepareDesktop({ home: h, workspace: ws, browser: '/usr/bin/chromium', browserArgs: ['--user-data-dir=/x'], terminal: 'lxterminal', width: 64, height: 40, systemRc });
  assert.ok(fs.statSync(ws).isDirectory());
  assert.equal(out.env.XDG_CONFIG_HOME, path.join(h, 'desktop', 'config'));
  assert.equal(fs.statSync(path.join(h, 'desktop/Desktop/chromium.desktop')).mode & 0o111, 0o111);
  assert.match(fs.readFileSync(path.join(h, 'desktop/Desktop/files.desktop'), 'utf8'), /^Exec=pcmanfm "[^"]*Work Space"$/m);
  assert.equal(fs.readFileSync(path.join(h, 'desktop/config/openbox/rc.xml'), 'utf8'), '<number>1</number>');
});

test('the browser launcher stays short, whatever the profile path (tint2 crashes on long ones)', async () => {
  const h = path.join(tmp, 'home2');
  const dir = path.join(h, 'desktop', '86a07f0b-2251-4101-9cc0-38749ab75c44');
  const longArgs = ['--user-data-dir=/home/deploy/.hopbot-server/browsers/86a07f0b-2251-4101-9cc0-38749ab75c44', '--no-first-run', '--no-default-browser-check', '--password-store=basic', '--disable-dev-shm-usage', '--start-maximized', '--window-size=1920,1200', '--no-sandbox', "--lang=it's"];
  await prepareDesktop({ home: h, dir, workspace: path.join(tmp, 'ws2'), browser: '/usr/bin/chromium', browserArgs: longArgs, terminal: 'lxterminal', width: 64, height: 40, systemRc: '/nonexistent' });
  const exec = /^Exec=(.*)$/m.exec(fs.readFileSync(path.join(dir, 'applications/chromium.desktop'), 'utf8'))[1];
  assert.equal(exec, path.join(dir, 'bin', 'browser'));
  const script = fs.readFileSync(exec, 'utf8');
  assert.equal(fs.statSync(exec).mode & 0o111, 0o111);
  assert.match(script, /^#!\/bin\/sh\nexec \/usr\/bin\/chromium --user-data-dir=\/home\/deploy\/\.hopbot-server\/browsers\/86a07f0b[^\n]* '--lang=it'\\''s' "\$@"\n$/);
  assert.match(fs.readFileSync(path.join(dir, 'config/tint2/tint2rc'), 'utf8'), /launcher_item_app = .*86a07f0b-2251-4101-9cc0-38749ab75c44\/applications\/chromium\.desktop/);
});

test('the workspace is read from saved settings', () => {
  const dir = path.join(tmp, 'data');
  fs.mkdirSync(dir);
  assert.equal(readWorkspace(dir), path.join(os.homedir(), 'HopBot'));
  fs.writeFileSync(path.join(dir, 'settings.json'), JSON.stringify({ workspace: '/srv/agents' }));
  assert.equal(readWorkspace(dir), '/srv/agents');
});
