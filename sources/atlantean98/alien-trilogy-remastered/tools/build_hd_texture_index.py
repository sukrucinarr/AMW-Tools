"""Build textures/index.txt: which HD replacement image belongs to which original texture page.

DuckStation texture packs (such as ElectronicRave's Alien Trilogy HD Texture Pack) name each image after DuckStation's
own hash of the PS1 video memory, which this game never has. So instead each image is matched by picture: it is shrunk
back to the original size and compared with every texture page (and palette bank) on the disc, the closest one wins.

The game then keys each page by an FNV-1a hash of its raw texel bytes and its palette bank (ExplorerHdTextures.h), so
index lines are:   <page key hex> <x> <y> <width> <height> <image file name>
(x, y, width, height: the part of the 256x256 page the image covers).

Usage: python tools/build_hd_texture_index.py <folder holding the pack's PNGs> [--out textures/index.txt]
"""
import argparse
import re
import struct
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parents[1]
SPRITE = re.compile(r"^texupload-(?:ST)?(P4|P8|C16)-[0-9A-F]{16}-[0-9A-F]{16}-\d+x\d+-0-0-(\d+)x(\d+)-P\d+-\d+\.png$", re.I)
NAME = re.compile(r"^texpage-(?:ST)?(P4|P8)-[0-9A-F]{16}-[0-9A-F]{16}-(\d+)x(\d+)-(\d+)-(\d+)-(\d+)x(\d+)-P(\d+)-(\d+)\.png$", re.I)


def chunks(path):
    data = path.read_bytes()
    if data[:4] != b"FORM":
        return {}
    out, p = {}, 12
    while p + 8 <= len(data):
        n = struct.unpack(">I", data[p + 4:p + 8])[0]
        out[data[p:p + 4].decode("latin-1")] = data[p + 8:p + 8 + n]
        p += 8 + n + (n & 1)
    return out


def fnv(*parts):
    h = 0xcbf29ce484222325
    for part in parts:
        for b in part:
            h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def pages():
    """Every texture page and palette bank: (key, label, RGB image, opaque mask)."""
    files = sorted((ROOT / "GameData/PS1/CD").rglob("*GFX.BIN")) + sorted((ROOT / "GameData/PS1/CD").rglob("*.BND"))
    seen = set()
    for f in files:
        try:
            c = chunks(f)
        except Exception:
            continue
        for tag, data in c.items():
            if not tag.startswith("TP") or len(data) not in (65536, 32768) or ("CL" + tag[2:]) not in c:
                continue
            pal = c["CL" + tag[2:]]
            colors = 16 if len(data) == 32768 else 256
            banks = struct.unpack("<H", pal[:2])[0]
            if 4 + banks * colors * 2 > len(pal):
                continue
            if len(data) == 65536:
                indices = data
            else:
                indices = bytes(v for b in data for v in (b & 15, b >> 4))
            for bank in range(banks):
                raw = pal[4 + bank * colors * 2:4 + (bank + 1) * colors * 2]
                key = fnv(data, raw)
                if key in seen:
                    continue
                seen.add(key)
                lut_rgb, lut_a = [], []
                for i in range(colors):
                    v = raw[i * 2] | raw[i * 2 + 1] << 8
                    lut_rgb.append(((v & 31) * 255 // 31, (v >> 5 & 31) * 255 // 31, (v >> 10 & 31) * 255 // 31))
                    lut_a.append(0 if v == 0 or (v & 0x7FFF) == 0x7C1F else 255)
                rgb = Image.new("RGB", (256, 256))
                rgb.putdata([lut_rgb[i] for i in indices])
                mask = Image.new("L", (256, 256))
                mask.putdata([lut_a[i] for i in indices])
                yield key, f"{f.relative_to(ROOT).as_posix()} {tag} bank {bank}", rgb, mask


def difference(a_rgb, a_mask, b_rgb, b_mask):
    """Mean colour difference where both are opaque, and the share of b's opaque pixels that overlap a's."""
    both = ImageChops.multiply(a_mask, b_mask)
    covered = ImageStat.Stat(both).sum[0]
    total = ImageStat.Stat(b_mask).sum[0]
    if covered <= 0 or total <= 0:
        return 1e9, 0.0
    diff = ImageChops.difference(a_rgb, b_rgb)
    err = sum(ImageStat.Stat(diff, both).mean) / 3
    return err, covered / total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("--out", default=str(ROOT / "textures" / "index.txt"))
    ap.add_argument("--sprites", default=str(ROOT / "trailer" / "sprites"), help="the frames --sprite-dump wrote")
    args = ap.parse_args()
    library = list(pages())
    print(f"{len(library)} original pages and palette banks", file=sys.stderr)
    thumbs = {}
    lines, unmatched = [], []
    images = sorted(p for p in Path(args.pack).rglob("*.png") if NAME.match(p.name))
    for n, png in enumerate(images):
        m = NAME.match(png.name)
        x, y, w, h = (int(v) for v in m.group(4, 5, 6, 7))
        if x + w > 256 or y + h > 256:
            unmatched.append((png.name, "outside a page"))
            continue
        hd = Image.open(png).convert("RGBA")
        small = hd.resize((w, h), Image.Resampling.BOX)
        s_rgb, s_mask = small.convert("RGB"), small.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        # quick pass on 1/4 size thumbnails, then the closest few at full size
        tw, th = max(1, w // 4), max(1, h // 4)
        q_rgb, q_mask = s_rgb.resize((tw, th), Image.Resampling.BOX), s_mask.resize((tw, th), Image.Resampling.BOX).point(lambda a: 255 if a >= 128 else 0)
        ranked = []
        for i, (key, label, rgb, mask) in enumerate(library):
            t = thumbs.get((i, x, y, w, h))
            if t is None:
                c_rgb, c_mask = rgb.crop((x, y, x + w, y + h)), mask.crop((x, y, x + w, y + h))
                t = thumbs[(i, x, y, w, h)] = (c_rgb, c_mask, c_rgb.resize((tw, th), Image.Resampling.BOX),
                                               c_mask.resize((tw, th), Image.Resampling.BOX).point(lambda a: 255 if a >= 128 else 0))
            err, cover = difference(q_rgb, q_mask, t[2], t[3])
            if cover > 0.5:
                ranked.append((err, i))
        ranked.sort()
        best = None
        for _, i in ranked[:6]:
            t = thumbs[(i, x, y, w, h)]
            err, cover = difference(s_rgb, s_mask, t[0], t[1])
            if cover > 0.6 and (best is None or err < best[0]):
                best = (err, i)
        if best and best[0] < 24:
            key, label = library[best[1]][:2]
            lines.append(f"{key:016x} {x} {y} {w} {h} {png.name}")
            print(f"[{n + 1}/{len(images)}] {png.name} -> {label} (difference {best[0]:.1f})", file=sys.stderr)
        else:
            unmatched.append((png.name, f"closest difference {best[0]:.1f}" if best else "no candidate"))
    # Sprite frames (the pack's "texupload" images): matched against the game's own decoded enemy frames of the same size,
    # dumped by the development probe --sprite-dump as <w>x<h>-<key>.raw (0xAARRGGBB). Index lines: key 0 0 w h image.
    frames = {}
    for raw in sorted(Path(args.sprites).glob("*.raw")) if Path(args.sprites).is_dir() else []:
        size, key = raw.stem.split("-")
        w, h = (int(v) for v in size.split("x"))
        data = raw.read_bytes()
        if len(data) != w * h * 4:
            continue
        rgba = Image.frombytes("RGBA", (w, h), data, "raw", "BGRA")
        frames.setdefault((w, h), []).append((int(key, 16), rgba.convert("RGB"), rgba.getchannel("A").point(lambda a: 255 if a >= 128 else 0)))
    print(f"{sum(len(v) for v in frames.values())} original sprite frames", file=sys.stderr)
    uploads = sorted(p for p in Path(args.pack).rglob("*.png") if SPRITE.match(p.name))
    for n, png in enumerate(uploads):
        w, h = (int(v) for v in SPRITE.match(png.name).group(2, 3))
        candidates = frames.get((w, h), [])
        if not candidates:
            unmatched.append((png.name, f"no {w}x{h} frame"))
            continue
        small = Image.open(png).convert("RGBA").resize((w, h), Image.Resampling.BOX)
        s_rgb, s_mask = small.convert("RGB"), small.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        best = None
        for key, rgb, mask in candidates:
            err, cover = difference(s_rgb, s_mask, rgb, mask)
            if cover > 0.6 and (best is None or err < best[0]):
                best = (err, key)
        if best and best[0] < 36:   # redrawn frames differ more; only same-size frames compete
            lines.append(f"{best[1]:016x} 0 0 {w} {h} {png.name}")
            print(f"[{n + 1}/{len(uploads)}] {png.name} -> frame {best[1]:016x} (difference {best[0]:.1f})", file=sys.stderr)
        else:
            unmatched.append((png.name, f"closest difference {best[0]:.1f}" if best else "no candidate"))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    header = ["# HD texture index (tools/build_hd_texture_index.py): page key, x, y, width, height, image file name.",
              "# Images: ElectronicRave's Alien Trilogy HD Texture Pack (DuckStation), placed anywhere under textures/."]
    out.write_text("\n".join(header + sorted(lines)) + "\n", encoding="utf-8")
    print(f"{out}: {len(lines)} matched, {len(unmatched)} not matched", file=sys.stderr)
    for name, why in unmatched:
        print(f"  unmatched {name}: {why}", file=sys.stderr)


if __name__ == "__main__":
    main()
