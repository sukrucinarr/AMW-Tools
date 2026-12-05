#pragma once
#include <algorithm>
#include <array>
#include <cmath>
// Options > Graphics > Brightness: contrast, gamma, highlights, midtones and shadows (each -10..10, 0 = unchanged), as one
// 256-entry tone curve applied to the world's colours after its own brightness curve and fog - the GPU's world shader
// reads it as a texture, the software renderer as a table. The HUD and menus are left as they are.
inline std::array<unsigned char, 256> explorerGradeCurve(int contrast, int gamma, int highlights, int midtones, int shadows) {
    std::array<unsigned char, 256> curve{};
    const double contrastScale = 1 + contrast * .03, gammaExponent = std::pow(2., -gamma * .075);   // at most +-30% contrast, gamma 0.6-1.7
    for (int i = 0; i < 256; ++i) {
        const double x = i / 255.;
        double y = (x - .5) * contrastScale + .5;
        const double shadowWeight = (1 - x) * (1 - x), highlightWeight = x * x, midWeight = 1 - (2 * x - 1) * (2 * x - 1);
        y += .02 * (shadows * shadowWeight + midtones * midWeight + highlights * highlightWeight);
        y = std::pow(std::clamp(y, 0., 1.), gammaExponent);
        curve[size_t(i)] = (unsigned char)std::lround(std::clamp(y, 0., 1.) * 255);
    }
    return curve;
}
inline bool explorerGradeIdentity(int contrast, int gamma, int highlights, int midtones, int shadows) {
    return !contrast && !gamma && !highlights && !midtones && !shadows;
}
