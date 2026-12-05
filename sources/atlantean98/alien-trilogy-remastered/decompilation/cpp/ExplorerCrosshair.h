#pragma once
// The aiming crosshair (Options > Graphics > Crosshair): one shape per weapon, drawn into the HUD overlay (premultiplied
// ARGB, as the tracker and status art) so every renderer shows it. Reactive crosshairs open up as the gun fires and the
// player moves and close again, turn red over an alien in the line of fire, flash a hit marker when a shot lands and
// dim while reloading. The Smart Gun's shows its real targeting: the narrow cone it picks aliens from (ExplorerEnemies::
// fireWeapon) and a box round each alien it would fire at.
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>

struct ExplorerCrosshair {
    enum Style : unsigned { Off, Static, Reactive };
    // Weapons as the HUD numbers them: 0 pistol, 1 shotgun, 2 pulse rifle, 3 smart gun, 4 flamethrower.
    unsigned weapon = 0;
    double spread = 0;       // 0 (closed) .. 1 (fully open)
    bool onTarget = false;   // an alien in the line of fire
    double hit = 0;          // hit marker, 1 just landed .. 0 gone
    bool reloading = false;
    double coneHalfWidth = 0;   // Smart Gun: the targeting cone's half width on screen, in pixels
    std::vector<std::array<int, 4>> locks;   // Smart Gun: the aliens it would fire at (left, top, right, bottom)

    // How far one shot opens each weapon's crosshair, and how far it can open (in 240-line HUD pixels).
    static double kick(unsigned weapon) { constexpr double k[] = {.45, 1., .22, .12, .06}; return weapon < 5 ? k[weapon] : .3; }
    static double reach(unsigned weapon) { constexpr double r[] = {7, 9, 6, 0, 4}; return weapon < 5 ? r[weapon] : 6; }

    void draw(unsigned* pixels, int width, int height, Style style) const {
        if (style == Off || !pixels || width <= 0 || height <= 0) return;
        const double u = height / 240.0;   // one original HUD pixel
        const int t = std::max(1, int(std::lround(u * .5)));   // stroke thickness
        const double open = style == Reactive ? std::clamp(spread, 0.0, 1.0) * reach(weapon) * u : 0;
        const bool red = style == Reactive && onTarget;
        const unsigned alpha = style == Reactive && reloading ? 0x70 : 0xe6;
        const unsigned colour = premultiply(red ? 0xff4030 : 0x50ff70, alpha);
        const unsigned shade = (alpha * 3 / 5) << 24;   // a dark edge, so it reads on bright walls too
        const int cx = width / 2, cy = height / 2;

        auto rect = [&](int x0, int y0, int x1, int y1, unsigned c) {
            x0 = std::max(x0, 0); y0 = std::max(y0, 0); x1 = std::min(x1, width); y1 = std::min(y1, height);
            for (int y = y0; y < y1; ++y) for (int x = x0; x < x1; ++x) pixels[size_t(y) * width + x] = c;
        };
        // A stroke from (x0, y0) to (x1, y1) (horizontal or vertical), outlined.
        auto line = [&](int x0, int y0, int x1, int y1) {
            const int ax = std::min(x0, x1), bx = std::max(x0, x1) + t, ay = std::min(y0, y1), by = std::max(y0, y1) + t;
            rect(ax - 1, ay - 1, bx + 1, by + 1, shade);
        };
        auto fill = [&](int x0, int y0, int x1, int y1) {
            rect(std::min(x0, x1), std::min(y0, y1), std::max(x0, x1) + t, std::max(y0, y1) + t, colour);
        };
        auto stroke = [&](int x0, int y0, int x1, int y1) { line(x0, y0, x1, y1); fill(x0, y0, x1, y1); };
        auto strokes = [&](std::initializer_list<std::array<int, 4>> list) {
            for (auto& s : list) line(s[0], s[1], s[2], s[3]);
            for (auto& s : list) fill(s[0], s[1], s[2], s[3]);
        };
        auto px = [&](double v) { return int(std::lround(v)); };
        const int h = t / 2;

        switch (weapon) {
        case 0: {   // pistol: a fine cross with a gap that opens with each shot
            const int gap = px(2 * u + open), len = px(4 * u);
            strokes({{cx - gap - len, cy - h, cx - gap, cy - h}, {cx + gap, cy - h, cx + gap + len, cy - h},
                     {cx - h, cy - gap - len, cx - h, cy - gap}, {cx - h, cy + gap, cx - h, cy + gap + len}});
            break;
        }
        case 1: {   // shotgun: the spread of the pellets - four corner brackets round a centre dot
            const int r = px(7 * u + open), arm = px(3 * u);
            strokes({{cx - r, cy - r, cx - r + arm, cy - r}, {cx - r, cy - r, cx - r, cy - r + arm},
                     {cx + r - arm, cy - r, cx + r, cy - r}, {cx + r, cy - r, cx + r, cy - r + arm},
                     {cx - r, cy + r, cx - r + arm, cy + r}, {cx - r, cy + r - arm, cx - r, cy + r},
                     {cx + r - arm, cy + r, cx + r, cy + r}, {cx + r, cy + r - arm, cx + r, cy + r},
                     {cx - h, cy - h, cx - h, cy - h}});
            break;
        }
        case 2: {   // pulse rifle: a cross with long arms and a centre dot, for its rapid bursts
            const int gap = px(3 * u + open), len = px(6 * u);
            strokes({{cx - gap - len, cy - h, cx - gap, cy - h}, {cx + gap, cy - h, cx + gap + len, cy - h},
                     {cx - h, cy + gap, cx - h, cy + gap + len}, {cx - h, cy - h, cx - h, cy - h}});
            break;
        }
        case 3: {   // smart gun: its targeting cone either side, a centre dot, and a box round each alien it locks on to
            const int w = std::max(px(10 * u), px(coneHalfWidth)), tall = px(9 * u), tick = px(3 * u);
            strokes({{cx - w, cy - tall, cx - w, cy + tall}, {cx - w, cy - tall, cx - w + tick, cy - tall},
                     {cx - w, cy + tall, cx - w + tick, cy + tall}, {cx + w, cy - tall, cx + w, cy + tall},
                     {cx + w - tick, cy - tall, cx + w, cy - tall}, {cx + w - tick, cy + tall, cx + w, cy + tall},
                     {cx - h, cy - h, cx - h, cy - h}});
            if (style == Reactive) {
                const unsigned lock = premultiply(0xff4030, alpha);
                for (auto& b : locks) {
                    const int arm = std::max(px(3 * u), std::min(b[2] - b[0], b[3] - b[1]) / 4);
                    for (auto& s : std::initializer_list<std::array<int, 4>>{
                             {b[0], b[1], b[0] + arm, b[1]}, {b[0], b[1], b[0], b[1] + arm}, {b[2] - arm, b[1], b[2], b[1]},
                             {b[2], b[1], b[2], b[1] + arm}, {b[0], b[3], b[0] + arm, b[3]}, {b[0], b[3] - arm, b[0], b[3]},
                             {b[2] - arm, b[3], b[2], b[3]}, {b[2], b[3] - arm, b[2], b[3]}}) {
                        line(s[0], s[1], s[2], s[3]);
                        rect(std::min(s[0], s[2]), std::min(s[1], s[3]), std::max(s[0], s[2]) + t, std::max(s[1], s[3]) + t, lock);
                    }
                }
            }
            break;
        }
        default: {   // flamethrower: a wide arc the stream fans out across, and a dot where it starts
            const int w = px(6 * u + open), dip = px(3 * u);
            std::vector<std::array<int, 2>> dots;
            for (int i = -w; i <= w; i += std::max(1, t)) dots.push_back({cx + i, cy + px(dip * (1 - double(i) * i / (double(w) * w)))});
            for (auto& d : dots) line(d[0], d[1], d[0], d[1]);
            for (auto& d : dots) fill(d[0], d[1], d[0], d[1]);
            stroke(cx - h, cy - h, cx - h, cy - h);
            break;
        }
        }
        if (style == Reactive && hit > 0) {   // hit marker: four short diagonals out from the centre
            const unsigned mark = premultiply(0xffffff, unsigned(0xff * std::clamp(hit, 0.0, 1.0)));
            const int inner = px(4 * u), outer = px(7 * u);
            for (int d = inner; d <= outer; ++d)
                for (int sx : {-1, 1}) for (int sy : {-1, 1})
                    rect(cx + sx * d - t / 2, cy + sy * d - t / 2, cx + sx * d - t / 2 + t, cy + sy * d - t / 2 + t, mark);
        }
    }

private:
    static unsigned premultiply(unsigned rgb, unsigned alpha) {
        auto c = [&](unsigned shift) { return ((rgb >> shift) & 255) * alpha / 255; };
        return alpha << 24 | c(16) << 16 | c(8) << 8 | c(0);
    }
};
