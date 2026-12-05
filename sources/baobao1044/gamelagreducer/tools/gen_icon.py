"""Generate the Game Lag Reducer app icon as a multi-resolution .ico.

Design: a dark rounded-square tile (#1E1E2E) with a bold purple (#7B5CFF)
lightning bolt — "lag reduction / speed". Clean enough to read at 16px.
Drawn at 512 then exported at 16/32/48/64/128/256 (Pillow ICO multi-res).
No external assets, no AI, no network.
"""
import math
from PIL import Image, ImageDraw, ImageFilter

# Theme palette (matches App.xaml)
BG = (30, 30, 46, 255)        # #1E1E2E
BG2 = (42, 42, 60, 255)      # #2A2A3C (subtle gradient end)
BOLT = (123, 92, 255, 255)    # #7B5CFF accent
BOLT_HI = (155, 124, 255, 255)  # #9B7CFF accent hover (highlight edge)
EDGE = (54, 54, 80, 255)      # #363650 border

S = 512  # working size
R = 96   # corner radius for the rounded square


def rounded_tile(img, radius, fill, border=None):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=radius, fill=fill)
    if border is not None:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=radius, outline=border, width=6)


def bolt_polygon(cx, cy, w, h):
    """A classic lightning bolt centered at (cx,cy), width w, height h.
    Points go clockwise from the top tip."""
    # proportions tuned to look like a fat, readable bolt
    top = cy - h / 2
    bot = cy + h / 2
    left = cx - w / 2
    right = cx + w / 2
    midL = cx - w * 0.10
    midR = cx + w * 0.42
    # zig-zag bolt outline (clockwise)
    return [
        (cx, top),            # top tip
        (right, cy - h * 0.02),
        (midR, cy + h * 0.02),  # right notch in
        (right, cy + h * 0.18),
        (cx + w * 0.04, bot),   # bottom tip
        (left, cy + h * 0.06),
        (midL, cy + h * 0.02),  # left notch out
        (left, cy - h * 0.10),
        (cx - w * 0.04, top + h * 0.06),
    ]


def render(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    # sub-pixel accurate draw via supersample: draw at S then downscale
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rounded_tile(base, R, BG, EDGE)

    d = ImageDraw.Draw(base)
    # subtle vertical gradient: darken bottom slightly for depth
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        a = int(40 * t)
        gd.line([(0, y), (S, y)], fill=(0, 0, 0, a))
    base = Image.alpha_composite(base, grad)
    d = ImageDraw.Draw(base)

    # lightning bolt — bold, centered, slightly above center
    pts = bolt_polygon(cx=S / 2, cy=S / 2 - 8, w=S * 0.46, h=S * 0.66)
    d.polygon(pts, fill=BOLT)
    # highlight edge on the left for a touch of dimension
    d.line(pts[:4], fill=BOLT_HI, width=10, joint="curve")
    d.line([pts[7], pts[8], pts[0]], fill=BOLT_HI, width=10, joint="curve")

    # soft glow under the bolt for pop
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.polygon(pts, fill=(123, 92, 255, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(28))
    base = Image.alpha_composite(glow, base)

    # downscale to target size with LANCZOS for crisp edges
    return base.resize((size, size), Image.LANCZOS)


def main():
    sizes = [16, 32, 48, 64, 128, 256]
    images = [render(s) for s in sizes]
    # Pillow multi-res ICO: pass the largest plus a sizes list, or pass a list.
    images[-1].save(
        r"C:/Users/Admin/Downloads/New folder (5)/Launcher/app.ico",
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=images[:-1],
    )
    # also keep a 512 PNG for reference / GitHub og
    render(512).save(r"C:/Users/Admin/Downloads/New folder (5)/Launcher/app.png")
    print("wrote app.ico (16/32/48/64/128/256) + app.png (512)")


if __name__ == "__main__":
    main()
