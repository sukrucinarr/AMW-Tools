#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace hookdll {

/// 64-bit FNV-1a hash. Fast, no dependency (SHA256 would be overkill for a cache
/// key — collisions are irrelevant here: worst case two shaders alias and we pick
/// the wrong cached replacement, which the user would notice and re-capture).
/// FNV-1a is ~5 lines and good enough for bytecode fingerprinting.
uint64_t HashBytecode(const void* data, size_t size);

/// Shader cache. Stores original bytecode + disassembled text on disk so the user
/// (and future phases) can inspect what a game's shaders look like.
///
/// Layout:
///   %AppData%\GameLagReducer\shaders\<hash>.bin   — original bytecode
///   %AppData%\GameLagReducer\shaders\<hash>.asm  — disassembled DXBC text
///
/// Phase 4 uses this for capture + inspection. Replacement lookup is by hash:
/// if a `<hash>.repl.bin` file exists (dropped there by the user or a future
/// editor), the hook will substitute it for the original bytecode.
class ShaderCache {
public:
    /// Returns the singleton cache root directory, creating it if needed.
    /// e.g. C:\Users\<user>\AppData\Roaming\GameLagReducer\shaders
    static std::string CacheDir();

    /// Saves the original bytecode to <hash>.bin. No-op if already cached.
    /// Returns the hash (also used as the cache key).
    static uint64_t SaveOriginal(const void* bytecode, size_t size);

    /// Saves disassembled text to <hash>.asm. Overwrites if present (disasm is
    /// deterministic for a given bytecode).
    static void SaveDisasm(uint64_t hash, const std::string& text);

    /// If a replacement bytecode file <hash>.repl.bin exists, loads it into out
    /// and returns true. Used by the hook to swap in a modified shader.
    static bool LoadReplacement(uint64_t hash, std::vector<uint8_t>& out);

    /// Returns true if <hash>.bin already exists (shader already captured).
    static bool HasOriginal(uint64_t hash);
};

}  // namespace hookdll
