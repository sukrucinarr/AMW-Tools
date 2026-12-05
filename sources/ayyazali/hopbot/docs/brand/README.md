# HopBot brand

**Hopper** is HopBot's mark: a round amber head with two ears, the right one
flopping over. A bot that hops.

| File | Use |
|---|---|
| `hopper-mark.svg` | The mark on its own: website, docs, stickers, next to the wordmark |
| `hopper-mark-windows.svg` | The Windows app icon: the mark with a deeper amber edge so it shows on light taskbars |
| `hopper-glyph.svg` | One color, no eyes: menu bar, tray, monochrome and tinted icons |
| `hopper-icon.svg` | The full-bleed square app icon |
| `icon-layers/` | Background and foreground layers for Apple's Icon Composer (macOS 26 icons) |
| `dmg-background.svg` | The Mac installer window; exported to `build/dmg-background.tiff` (1x and 2x) |

Exports in use: `build/icon.png` (macOS, with its rounded square and shadow),
`build/icon-win.png` (Windows), `assets/tray*.png` (drawn by
`scripts/make-icons.js`) and the website's `src/app/icon.svg` and `HopperMark` component.

## Colors

| Name | Hex | Use |
|---|---|---|
| Amber | `#e8a33d` | The mark, buttons, highlights |
| Amber light | `#f6c879` | Inside the ears |
| Amber deep | `#d98b22` | Windows icon and tray, where amber needs more contrast |
| Cream | `#fdf6ea` → `#f3dfbd` | The app icon's background |
| Ink | `#14161b` | Pupils, text, dark backgrounds |

## Wordmark

"HopBot" in **Manrope ExtraBold** (800), tracking −3.5%, set to the right of
the mark at about two thirds of its height. Ink on light backgrounds, cream
(`#fbf6ee`) on dark ones.

## Keep it recognizable

- Leave space around the mark of at least half its width.
- Below 24 px use the glyph, not the mark: the eyes and inner ears disappear.
- Don't recolor the mark (except one-color uses), stretch it, add effects or
  outlines, or rotate it.
- The agents' own avatars (pebble, drop, cloud, hex, leaf, star) are
  characters in the app, not the logo.
