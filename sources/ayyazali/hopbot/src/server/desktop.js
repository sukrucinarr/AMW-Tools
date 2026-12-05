// The desktop on the server's screen: one shared desktop for every agent and
// the user. openbox draws window titlebars (minimize, maximize, close), tint2 is
// the taskbar at the bottom (launchers, open and minimized windows, a clock), and
// pcmanfm draws the wallpaper and desktop icons. Closing Chromium leaves the
// desktop usable; it reopens from the taskbar, the desktop or a right-click.
//
// Everything here is generated into <home>/desktop on each start, and the
// desktop's programs get XDG_CONFIG_HOME pointing there, so the server user's own
// ~/.config is never touched. Shortcuts open the agents' workspace folder, never
// HopBot's own folder (config, secrets).
import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);

/** Quotes one argument for a .desktop Exec line or an openbox command. */
export function quoteArg(arg) {
  const text = String(arg);
  if (/^[A-Za-z0-9_@%+=:,./-]+$/.test(text)) return text.replaceAll('%', '%%');
  return `"${text.replace(/(["`$\\])/g, '\\$1').replaceAll('%', '%%')}"`;
}

const xml = (text) => String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** The apps on the desktop, the taskbar and the right-click menu. Pure, for tests. */
export function desktopApps({ browser, browserArgs = [], workspace, terminal = 'lxterminal' }) {
  const apps = [];
  if (browser) apps.push({ id: 'chromium', name: 'Chromium', comment: 'Browse the web', icon: 'chromium', argv: [browser, ...browserArgs] });
  apps.push({ id: 'files', name: 'Files', comment: "The agents' files, with free disk space", icon: 'system-file-manager', argv: ['pcmanfm', workspace] });
  apps.push({ id: 'terminal', name: 'Terminal', comment: "A shell in the agents' folder", icon: 'utilities-terminal', argv: terminal === 'lxterminal' ? ['lxterminal', `--working-directory=${workspace}`] : ['xterm'] });
  return apps;
}

/** Quotes one argument for /bin/sh. */
function shellQuote(arg) {
  return /^[A-Za-z0-9_./=:,@%+-]+$/.test(arg) ? arg : `'${String(arg).replace(/'/g, `'\\''`)}'`;
}

function desktopEntry(app) {
  return ['[Desktop Entry]', 'Type=Application', `Name=${app.name}`, `Comment=${app.comment}`, `Icon=${app.icon}`, `Exec=${app.argv.map(quoteArg).join(' ')}`, 'Terminal=false', ''].join('\n');
}

/** Every generated file, relative to the desktop folder. Pure, for tests. */
export function desktopFiles({ dir, apps, workspace, wallpaper }) {
  const files = {};
  const desktopDir = 'Desktop';
  for (const app of apps) {
    files[`applications/${app.id}.desktop`] = desktopEntry(app);
    files[`${desktopDir}/${app.id}.desktop`] = desktopEntry(app);
  }
  // A plain link to the agents' workspace, where each agent has its folder.
  files[`${desktopDir}/agents-files.desktop`] = ['[Desktop Entry]', 'Type=Link', "Name=Agents' files", 'Icon=folder-documents', `URL=file://${encodeURI(workspace)}`, ''].join('\n');

  // glib reads only absolute paths (or $HOME/…) here.
  files['config/user-dirs.dirs'] = `XDG_DESKTOP_DIR="${path.join(dir, desktopDir)}"\n`;
  files['config/libfm/libfm.conf'] = ['[config]', 'quick_exec=1', 'single_click=0', '', '[ui]', 'big_icon_size=48', ''].join('\n');
  files['config/pcmanfm/default/pcmanfm.conf'] = ['[config]', 'bm_open_method=0', '', '[ui]', 'show_statusbar=1', 'win_width=1100', 'win_height=700', 'view_mode=icon', ''].join('\n');
  files['config/pcmanfm/default/desktop-items-0.conf'] = [
    '[*]',
    'wallpaper_mode=crop',
    'wallpaper_common=1',
    `wallpaper=${wallpaper}`,
    'desktop_bg=#111827',
    'desktop_fg=#f3f4f6',
    'desktop_shadow=#000000',
    'desktop_font=Noto Sans 10',
    'show_wm_menu=1', // right-click on the desktop opens the openbox menu below
    'sort=name;ascending;',
    'show_documents=0',
    'show_trash=0',
    'show_mounts=0',
    '',
  ].join('\n');

  files['config/openbox/menu.xml'] = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<openbox_menu xmlns="http://openbox.org/3.4/menu">',
    '  <menu id="root-menu" label="HopBot">',
    ...apps.map((app) => `    <item label="${xml(app.name)}"><action name="Execute"><command>${xml(app.argv.map(quoteArg).join(' '))}</command></action></item>`),
    "    <item label=\"Agents' files\"><action name=\"Execute\"><command>" + xml(['pcmanfm', workspace].map(quoteArg).join(' ')) + '</command></action></item>',
    '  </menu>',
    '</openbox_menu>',
    '',
  ].join('\n');

  files['config/tint2/tint2rc'] = [
    'panel_items = LTC',
    'panel_size = 100% 40',
    'panel_margin = 0 0',
    'panel_padding = 8 4 10',
    'panel_background_id = 1',
    'panel_position = bottom center horizontal',
    'panel_layer = top',
    'panel_monitor = all',
    'strut_policy = follow_size',
    'wm_menu = 1',
    'autohide = 0',
    '',
    '# 1: panel',
    'rounded = 0',
    'border_width = 0',
    'background_color = #0b0f17 94',
    'border_color = #000000 0',
    '# 2: window button',
    'rounded = 6',
    'border_width = 0',
    'background_color = #ffffff 7',
    'border_color = #000000 0',
    '# 3: active window button',
    'rounded = 6',
    'border_width = 1',
    'background_color = #e8a33d 30',
    'border_color = #e8a33d 80',
    '',
    'launcher_padding = 2 4 8',
    'launcher_background_id = 0',
    'launcher_icon_size = 26',
    'launcher_icon_theme = Adwaita',
    ...apps.map((app) => `launcher_item_app = ${path.join(dir, 'applications', `${app.id}.desktop`)}`),
    '',
    'taskbar_mode = single_desktop',
    'taskbar_padding = 6 0 6',
    'taskbar_background_id = 0',
    'taskbar_name = 0',
    'task_text = 1',
    'task_icon = 1',
    'task_centered = 0',
    'task_maximum_size = 240 32',
    'task_padding = 8 4 6',
    'task_font = Noto Sans 10',
    'task_font_color = #e6e8ec 100',
    'task_iconified_font_color = #9aa1ad 100',
    'task_background_id = 2',
    'task_active_background_id = 3',
    'task_iconified_background_id = 2',
    'mouse_left = toggle_iconify',
    'mouse_middle = none',
    'mouse_right = close',
    'mouse_scroll_up = none',
    'mouse_scroll_down = none',
    '',
    'time1_format = %H:%M',
    'time2_format = %a %d %b',
    'time1_font = Noto Sans Bold 10',
    'time2_font = Noto Sans 8',
    'clock_font_color = #e6e8ec 100',
    'clock_padding = 10 0',
    'clock_background_id = 0',
    '',
  ].join('\n');
  return files;
}

/**
 * Openbox's own rc.xml with one virtual desktop (so a stray scroll can't hide
 * every window) and titlebar and menu text big enough on a 1920x1200 screen
 * that is usually watched scaled down.
 */
export function openboxRc(systemRc) {
  return systemRc
    .replace(/<number>\d+<\/number>/, '<number>1</number>')
    .replace(/<theme>[\s\S]*?<\/theme>/, (theme) => theme.replace(/<size>\d+<\/size>/g, '<size>11</size>'));
}

/**
 * The wallpaper: a dark gradient with the HopBot mark (its pebble character) and
 * name. Drawn with ImageMagick; returns false if that fails (the desktop then
 * uses a plain color).
 */
export async function drawWallpaper(file, { width = 1920, height = 1200, exec = run } = {}) {
  const cx = Math.round(width / 2);
  const cy = Math.round(height * 0.42);
  let font = null;
  try {
    font = (await exec('fc-match', ['-f', '%{file}', 'Noto Sans:bold'])).stdout.trim() || null;
  } catch {
    // no fontconfig: skip the name
  }
  const args = [
    '-size', `${width}x${height}`, 'gradient:#0f172a-#123a44',
    '(', '-size', `${width}x${height}`, 'radial-gradient:#e8a33d26-#00000000', ')', '-compose', 'over', '-composite',
    '-fill', '#e8a33d', '-draw', `roundrectangle ${cx - 90},${cy - 82} ${cx + 90},${cy + 82} 70,70`,
    '-fill', '#ffffff', '-draw', `circle ${cx - 30},${cy - 6} ${cx - 30},${cy + 12}`, '-draw', `circle ${cx + 30},${cy - 6} ${cx + 30},${cy + 12}`,
    '-fill', '#1a1206', '-draw', `circle ${cx - 26},${cy - 2} ${cx - 26},${cy + 7}`, '-draw', `circle ${cx + 34},${cy - 2} ${cx + 34},${cy + 7}`,
  ];
  if (font) {
    args.push('-font', font, '-fill', '#e6e8ecdd', '-pointsize', '46', '-gravity', 'north', '-annotate', `+0+${cy + 112}`, 'HopBot');
    args.push('-fill', '#9aa1adcc', '-pointsize', '20', '-annotate', `+0+${cy + 176}`, 'Your agent’s own screen');
  }
  args.push('-depth', '8', file);
  try {
    await exec('convert', args);
    return true;
  } catch {
    return false;
  }
}

/**
 * Writes the desktop's files into `dir` (default <home>/desktop; each agent's
 * screen has its own). Returns the environment its programs need.
 */
export async function prepareDesktop({ home, dir = path.join(home, 'desktop'), workspace, browser, browserArgs, terminal, width, height, systemRc = '/etc/xdg/openbox/rc.xml' }) {
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(workspace, { recursive: true });
  const wallpaper = path.join(dir, 'wallpaper.png');
  if (!fs.existsSync(wallpaper)) await drawWallpaper(wallpaper, { width, height });
  // Desktop icons come from Desktop/: start it fresh so removed apps go away.
  fs.rmSync(path.join(dir, 'Desktop'), { recursive: true, force: true });
  // The launchers start the browser through a short script: tint2 crashes on a
  // launcher whose command line is longer than about 250 characters, and the
  // browser's (with this screen's profile path) can be.
  let launcher = browser;
  if (browser) {
    launcher = path.join(dir, 'bin', 'browser');
    fs.mkdirSync(path.dirname(launcher), { recursive: true });
    fs.writeFileSync(launcher, `#!/bin/sh\nexec ${[browser, ...browserArgs].map(shellQuote).join(' ')} "$@"\n`, { mode: 0o755 });
    fs.chmodSync(launcher, 0o755);
  }
  const apps = desktopApps({ browser: launcher, browserArgs: [], workspace, terminal });
  for (const [rel, content] of Object.entries(desktopFiles({ dir, apps, workspace, wallpaper }))) {
    const file = path.join(dir, rel);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, content);
    if (rel.endsWith('.desktop')) fs.chmodSync(file, 0o755); // pcmanfm runs only executable launchers
  }
  try {
    fs.writeFileSync(path.join(dir, 'config/openbox/rc.xml'), openboxRc(fs.readFileSync(systemRc, 'utf8')));
  } catch {
    // no system rc.xml: openbox uses its built-in defaults
  }
  return {
    dir,
    env: { XDG_CONFIG_HOME: path.join(dir, 'config') },
    tint2rc: path.join(dir, 'config/tint2/tint2rc'),
  };
}
