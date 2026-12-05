#pragma once

#include <cstdint>
#include <vector>
#include <windows.h>
#include "ipc_client.h"  // for Tweaks

namespace hookdll {

/// Shader stage. Matches the three D3D11 Create*Shader entry points we hook.
enum class ShaderStage {
    Vertex,
    Pixel,
    Compute,
};

/// Result of processing a shader through the modifier pipeline.
struct ProcessedShader {
    /// Pointer to the bytecode to actually pass to Create*Shader. Points either
    /// to the original buffer (no modification) or to `replacement` (if modified).
    const void* bytecode = nullptr;
    SIZE_T bytecodeLength = 0;

    /// Owned replacement buffer (only used when we generate a new shader).
    std::vector<uint8_t> replacement;

    /// True if the shader was modified (for logging/telemetry).
    bool modified = false;

    /// Hash of the original bytecode (for cache lookup + logging).
    uint64_t originalHash = 0;
};

/// Shader modifier. The core of Phase 4.
///
/// Pipeline (applied per Create*Shader call):
///   1. Hash the incoming bytecode.
///   2. Save original to cache (if not already present).
///   3. Disassemble via D3DDisassemble and save .asm (first capture only).
///   4. Check for a user-provided <hash>.repl.bin → use it if present.
///   5. Apply built-in tweaks based on the active profile:
///        - SkipComputeShaders → replace compute with a no-op compute shader.
///        - SimplifyVertexShaders → replace vertex with a pass-through shader.
///        - SimplifyPixelShaders / DisablePostProcessing → replace pixel with
///          a flat-color pass-through shader.
///
/// All replacement shaders are pre-compiled once and cached in memory, so the
/// cost per Create*Shader call is a hash + a couple of file existence checks.
class ShaderModifier {
public:
    /// Sets the active tweak profile. Must be called before any Process() call.
    /// Called once from dllmain after the profile is received via IPC.
    static void SetTweaks(const Tweaks& tweaks);

    /// Processes an incoming shader. Returns a ProcessedShader whose `bytecode`
    /// and `bytecodeLength` should be forwarded to the original Create*Shader.
    static ProcessedShader Process(ShaderStage stage,
        const void* bytecode, SIZE_T bytecodeLength);

private:
    /// Lazily compiles the no-op compute shader (cached after first call).
    /// Returns nullptr if compilation fails (D3DCompile error).
    static const std::vector<uint8_t>& GetNoopComputeBytecode();

    /// Lazily compiles the simplified vertex shader (cached after first call).
    static const std::vector<uint8_t>& GetSimpleVertexBytecode();

    /// Lazily compiles the simplified pixel shader (cached after first call).
    static const std::vector<uint8_t>& GetSimplePixelBytecode();
};

}  // namespace hookdll
