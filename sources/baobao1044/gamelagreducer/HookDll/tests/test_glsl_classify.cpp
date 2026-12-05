// Unit tests for ClassifyGlsl + ExtractVersionLine (pure functions).
// Build as a standalone exe (no GPU / no game needed):
//   cmake --build build --config Release --target glsl_classify_tests
//   ./build/Release/glsl_classify_tests
// Exits 0 on all-pass, 1 on any failure.

#include "../include/glsl_classify.h"

#include <cstdio>

static int failures = 0;

#define CK(expr, name) do { if (!(expr)) { printf("FAIL: %s\n", name); ++failures; } } while (0)

int main() {
    using S = hookdll::GlslStage;

    // Vertex: gl_Position present.
    CK(hookdll::ClassifyGlsl("#version 330\nvoid main(){ gl_Position=vec4(1); }") == S::Vertex, "vertex gl_Position");

    // Fragment (modern): out vec4 output declaration.
    CK(hookdll::ClassifyGlsl("#version 330\nout vec4 f; void main(){ f=vec4(1); }") == S::Fragment, "fragment out vec4");

    // Fragment (legacy): gl_FragColor.
    CK(hookdll::ClassifyGlsl("#version 120\nvoid main(){ gl_FragColor=vec4(1); }") == S::Fragment, "fragment gl_FragColor");

    // Compute: layout(local_size_x=...).
    CK(hookdll::ClassifyGlsl("#version 430\nlayout(local_size_x=1) in; void main(){}") == S::Compute, "compute");

    // Vertex wins over fragment marker: a vertex shader that also declares an
    // out vec4 (e.g. for a transform-feedback varying) should classify as Vertex.
    CK(hookdll::ClassifyGlsl("#version 330\nout vec4 v_color; void main(){ gl_Position=vec4(1); }") == S::Vertex, "vertex beats out vec4");

    // Unknown: no markers.
    CK(hookdll::ClassifyGlsl("void main(){}") == S::Unknown, "unknown");

    // ExtractVersionLine: present.
    CK(hookdll::ExtractVersionLine("#version 330 core\nvoid main(){}") == "#version 330 core\n", "version line present");

    // ExtractVersionLine: absent.
    CK(hookdll::ExtractVersionLine("void main(){}") == "", "version line absent");

    if (failures == 0) {
        printf("ALL PASS\n");
        return 0;
    }
    printf("%d FAILURES\n", failures);
    return 1;
}
