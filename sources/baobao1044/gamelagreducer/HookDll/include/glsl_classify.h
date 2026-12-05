#pragma once

#include <string>
#include <string_view>

namespace hookdll {

/// GLSL shader stage classification (pure, testable).
/// Used by opengl_hook to decide whether a glShaderSource upload is a
/// fragment / vertex / compute shader so it can substitute a flat or no-op
/// replacement. Unknown sources are never modified.
enum class GlslStage {
    Vertex,
    Fragment,
    Compute,
    Unknown,
};

/// Classifies a GLSL source string into a shader stage by keyword.
/// Order matters: compute is detected first (layout(local_size...), then
/// vertex (gl_Position), then fragment (gl_FragColor or "out vec4").
/// Returns Unknown if no marker matches.
GlslStage ClassifyGlsl(std::string_view src);

/// Extracts the leading "#version ..." line (with trailing newline) from a
/// GLSL source string. Returns "" if there is no #version directive. The
/// returned line is prepended to a replacement shader so the GLSL version
/// matches the original (avoids redefinition / feature-level mismatches).
std::string ExtractVersionLine(std::string_view src);

}  // namespace hookdll
