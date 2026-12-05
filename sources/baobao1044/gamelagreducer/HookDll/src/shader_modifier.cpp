#include "shader_modifier.h"
#include "shader_cache.h"
#include "logger.h"
#include "ipc_client.h"

#include <windows.h>
#include <d3dcompiler.h>
#include <cstdio>
#include <mutex>
#include <atomic>
#include <vector>
#include <cstdint>

#pragma comment(lib, "d3dcompiler.lib")

namespace hookdll {

// ---- State ----
static std::mutex g_mtx;
static Tweaks g_tweaks{};

// Pre-compiled no-op compute shader bytecode (lazy init).
static std::vector<uint8_t> g_noopCompute;
static std::once_flag g_noopOnce;

// Pre-compiled lightweight vertex/pixel shader bytecode (lazy init).
static std::vector<uint8_t> g_simpleVertex;
static std::vector<uint8_t> g_simplePixel;
static std::once_flag g_simpleVertexOnce;
static std::once_flag g_simplePixelOnce;

// ---- No-op compute shader ----
// A compute shader that does nothing. Compiled once with D3DCompile, reused
// for every compute shader the game tries to create when SkipComputeShaders is on.
// We compile for cs_5_0 (D3D11 feature level 11.0). The thread group size [1,1,1]
// is the minimum; the shader body is empty so it costs ~nothing on the GPU.
static const char* kNoopComputeHlsl =
    "[numthreads(1,1,1)] void cs_main() {}";

const std::vector<uint8_t>& ShaderModifier::GetNoopComputeBytecode() {
    std::call_once(g_noopOnce, [] {
        ID3DBlob* blob = nullptr;
        ID3DBlob* errors = nullptr;
        HRESULT hr = D3DCompile(kNoopComputeHlsl, strlen(kNoopComputeHlsl),
            nullptr, nullptr, nullptr, "cs_main", "cs_5_0",
            0, 0, &blob, &errors);
        if (FAILED(hr) || !blob) {
            HOOK_LOG("ShaderModifier: no-op compute compile failed.");
            if (errors) {
                HOOK_LOG(std::string("  D3DCompile: ") +
                    (const char*)errors->GetBufferPointer());
                errors->Release();
            }
            return;
        }
        g_noopCompute.assign(
            (const uint8_t*)blob->GetBufferPointer(),
            (const uint8_t*)blob->GetBufferPointer() + blob->GetBufferSize());
        blob->Release();
        HOOK_LOG("ShaderModifier: no-op compute shader compiled (" +
            std::to_string(g_noopCompute.size()) + " bytes).");
    });
    return g_noopCompute;
}

// ---- Lightweight replacement shaders ----
// These are intentionally tiny pass-through shaders. Their goal is to reduce
// GPU work in the game by replacing heavy vertex/pixel shader programs with
// very inexpensive variants when the user enables the corresponding tweak.
static const char* kSimpleVertexHlsl =
    "struct VS_IN { float4 pos : POSITION; };"
    "struct VS_OUT { float4 pos : SV_POSITION; };"
    "VS_OUT main(VS_IN input) { VS_OUT o; o.pos = input.pos; return o; }";

static const char* kSimplePixelHlsl =
    "float4 main(float4 pos : SV_POSITION) : SV_Target { return float4(0.35f, 0.35f, 0.35f, 1.0f); }";

static bool CompileReplacementShader(const char* hlsl, const char* entry, const char* target,
    std::vector<uint8_t>& outBytes) {
    ID3DBlob* blob = nullptr;
    ID3DBlob* errors = nullptr;
    HRESULT hr = D3DCompile(hlsl, strlen(hlsl), nullptr, nullptr, nullptr,
        entry, target, 0, 0, &blob, &errors);
    if (FAILED(hr) || !blob) {
        if (errors) {
            HOOK_LOG(std::string("ShaderModifier: compile failed: ") +
                (const char*)errors->GetBufferPointer());
            errors->Release();
        }
        return false;
    }

    outBytes.assign(
        (const uint8_t*)blob->GetBufferPointer(),
        (const uint8_t*)blob->GetBufferPointer() + blob->GetBufferSize());
    blob->Release();
    return true;
}

const std::vector<uint8_t>& ShaderModifier::GetSimpleVertexBytecode() {
    std::call_once(g_simpleVertexOnce, [] {
        if (CompileReplacementShader(kSimpleVertexHlsl, "main", "vs_4_0", g_simpleVertex)) {
            HOOK_LOG("ShaderModifier: simplified vertex shader compiled (" +
                std::to_string(g_simpleVertex.size()) + " bytes).");
        } else {
            HOOK_LOG("ShaderModifier: simplified vertex shader compile failed.");
        }
    });
    return g_simpleVertex;
}

const std::vector<uint8_t>& ShaderModifier::GetSimplePixelBytecode() {
    std::call_once(g_simplePixelOnce, [] {
        if (CompileReplacementShader(kSimplePixelHlsl, "main", "ps_4_0", g_simplePixel)) {
            HOOK_LOG("ShaderModifier: simplified pixel shader compiled (" +
                std::to_string(g_simplePixel.size()) + " bytes).");
        } else {
            HOOK_LOG("ShaderModifier: simplified pixel shader compile failed.");
        }
    });
    return g_simplePixel;
}

// ---- Disassembly ----
// D3DDisassemble is the public DXBC → text disassembler in d3dcompiler.dll.
// Output is DXBC assembly (not HLSL — there is no public reassembler), so we
// save it for inspection only. Phase 5 may parse it for keyword detection
// (e.g. "dcl_tessellation" → disable tessellation).
static std::string Disassemble(const void* bytecode, SIZE_T size) {
    ID3DBlob* disasm = nullptr;
    HRESULT hr = D3DDisassemble(bytecode, size, 0, nullptr, &disasm);
    if (FAILED(hr) || !disasm) return "";
    std::string text((const char*)disasm->GetBufferPointer(), disasm->GetBufferSize());
    disasm->Release();
    return text;
}

// ---- Public API ----

void ShaderModifier::SetTweaks(const Tweaks& tweaks) {
    std::lock_guard<std::mutex> lock(g_mtx);
    g_tweaks = tweaks;
    char buf[256];
    std::snprintf(buf, sizeof(buf),
        "ShaderModifier: tweaks set (skipCS=%d, simplifyVS=%d, simplifyPS=%d)",
        tweaks.skipComputeShaders, tweaks.simplifyVertexShaders, tweaks.simplifyPixelShaders);
    HOOK_LOG(buf);
    IPC_LOG(buf);
}

ProcessedShader ShaderModifier::Process(ShaderStage stage,
    const void* bytecode, SIZE_T bytecodeLength) {

    ProcessedShader result;
    result.bytecode = bytecode;
    result.bytecodeLength = bytecodeLength;

    // 1. Hash + cache original (always — capture is the foundation).
    uint64_t hash = ShaderCache::SaveOriginal(bytecode, bytecodeLength);
    result.originalHash = hash;

    // 2. Disassemble + save .asm on first capture only. D3DDisassemble is not
    // free, so we gate on an in-memory set of already-disassembled hashes.
    // (A game has hundreds of unique shaders, not millions — a vector with a
    // 4096 cap is plenty and avoids a std::unordered_set dependency.)
    static std::mutex disasmMtx;
    static std::vector<uint64_t> disasmDone;
    {
        std::lock_guard<std::mutex> lock(disasmMtx);
        bool found = false;
        for (auto h : disasmDone) if (h == hash) { found = true; break; }
        if (!found) {
            std::string text = Disassemble(bytecode, bytecodeLength);
            if (!text.empty()) {
                ShaderCache::SaveDisasm(hash, text);
            }
            disasmDone.push_back(hash);
            if (disasmDone.size() > 4096) disasmDone.erase(disasmDone.begin());
        }
    }

    // 3. User-provided replacement file wins over built-in tweaks.
    std::vector<uint8_t> userRepl;
    if (ShaderCache::LoadReplacement(hash, userRepl)) {
        result.replacement = std::move(userRepl);
        result.bytecode = result.replacement.data();
        result.bytecodeLength = result.replacement.size();
        result.modified = true;
        char buf[128];
        std::snprintf(buf, sizeof(buf), "[Shader] %016llx: user replacement applied",
            (unsigned long long)hash);
        IPC_LOG(buf);
        return result;
    }

    // 4. Built-in tweaks.
    Tweaks t;
    {
        std::lock_guard<std::mutex> lock(g_mtx);
        t = g_tweaks;
    }

    if (stage == ShaderStage::Compute && t.skipComputeShaders) {
        const auto& noop = GetNoopComputeBytecode();
        if (!noop.empty()) {
            result.replacement = noop;  // copy (cheap: ~200 bytes)
            result.bytecode = result.replacement.data();
            result.bytecodeLength = result.replacement.size();
            result.modified = true;
            char buf[128];
            std::snprintf(buf, sizeof(buf), "[Shader] %016llx: compute → no-op",
                (unsigned long long)hash);
            IPC_LOG(buf);
        }
        return result;
    }

    if (stage == ShaderStage::Vertex && t.simplifyVertexShaders) {
        const auto& simple = GetSimpleVertexBytecode();
        if (!simple.empty()) {
            result.replacement = simple;
            result.bytecode = result.replacement.data();
            result.bytecodeLength = result.replacement.size();
            result.modified = true;
            char buf[128];
            std::snprintf(buf, sizeof(buf), "[Shader] %016llx: vertex → simplified",
                (unsigned long long)hash);
            IPC_LOG(buf);
        }
        return result;
    }

    if (stage == ShaderStage::Pixel && (t.simplifyPixelShaders || t.disablePostProcessing)) {
        const auto& simple = GetSimplePixelBytecode();
        if (!simple.empty()) {
            result.replacement = simple;
            result.bytecode = result.replacement.data();
            result.bytecodeLength = result.replacement.size();
            result.modified = true;
            char buf[128];
            std::snprintf(buf, sizeof(buf), "[Shader] %016llx: pixel → simplified",
                (unsigned long long)hash);
            IPC_LOG(buf);
        }
        return result;
    }

    return result;
}

}  // namespace hookdll
