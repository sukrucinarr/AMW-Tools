#include "glsl_classify.h"

namespace hookdll {

// Classify by keyword. Order matters:
//   1. Compute: layout(local_size...). Must be checked first because a compute
//      shader has no gl_Position/gl_FragColor and would otherwise be Unknown.
//   2. Vertex: gl_Position. Checked before fragment so a vertex shader that
//      also declares an `out vec4` (e.g. transform-feedback varying) is
//      correctly identified as vertex, not fragment.
//   3. Fragment: gl_FragColor (legacy) or an `out vec4` output declaration
//      (modern #version >= 130).
GlslStage ClassifyGlsl(std::string_view src) {
    if (src.find("layout(local_size") != std::string_view::npos) return GlslStage::Compute;
    if (src.find("gl_Position") != std::string_view::npos) return GlslStage::Vertex;
    if (src.find("gl_FragColor") != std::string_view::npos) return GlslStage::Fragment;
    if (src.find("out vec4") != std::string_view::npos) return GlslStage::Fragment;
    return GlslStage::Unknown;
}

// Extract the leading "#version ..." directive (the first one, if present).
// Returns the line including its trailing newline, or "" if there is none.
// The replacement shaders prepend this so the GLSL version / profile matches
// the original — avoids feature-level mismatches and #version redefinition.
std::string ExtractVersionLine(std::string_view src) {
    auto p = src.find("#version");
    if (p == std::string_view::npos) return "";
    auto e = src.find('\n', p);
    auto line = src.substr(p, (e == std::string_view::npos ? std::string_view::npos : e - p));
    return std::string(line) + "\n";
}

}  // namespace hookdll
