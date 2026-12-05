#include "shader_cache.h"
#include "logger.h"

#include <windows.h>
#include <shlobj.h>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <sys/stat.h>

namespace hookdll {

// ---- FNV-1a 64-bit ----
// Public domain hash. Good distribution, ~5 lines, no dependency.
uint64_t HashBytecode(const void* data, size_t size) {
    const uint8_t* p = static_cast<const uint8_t*>(data);
    uint64_t h = 0xcbf29ce484222325ULL;        // FNV offset basis
    for (size_t i = 0; i < size; ++i) {
        h ^= p[i];
        h *= 0x100000001b3ULL;                  // FNV prime
    }
    return h;
}

// ---- Path helpers ----

static std::string AppDataRoot() {
    char path[MAX_PATH] = {};
    if (SUCCEEDED(SHGetFolderPathA(nullptr, CSIDL_APPDATA, nullptr, 0, path))) {
        return std::string(path) + "\\GameLagReducer";
    }
    return "C:\\GameLagReducer";  // fallback (rare)
}

static std::string HashToHex(uint64_t h) {
    char buf[20];
    std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)h);
    return buf;
}

static bool DirExists(const std::string& path) {
    struct stat st;
    return stat(path.c_str(), &st) == 0 && (st.st_mode & S_IFDIR);
}

static bool MakeDir(const std::string& path) {
    if (DirExists(path)) return true;
    // CreateDirectory needs the parent to exist; recurse up.
    auto pos = path.find_last_of("\\/");
    if (pos != std::string::npos && pos > 3) {
        MakeDir(path.substr(0, pos));
    }
    return CreateDirectoryA(path.c_str(), nullptr) != 0 || DirExists(path);
}

// ---- ShaderCache ----

std::string ShaderCache::CacheDir() {
    static std::string dir;
    if (!dir.empty()) return dir;
    dir = AppDataRoot() + "\\shaders";
    MakeDir(dir);
    return dir;
}

static std::string FilePath(uint64_t hash, const char* suffix) {
    return ShaderCache::CacheDir() + "\\" + HashToHex(hash) + suffix;
}

uint64_t ShaderCache::SaveOriginal(const void* bytecode, size_t size) {
    uint64_t hash = HashBytecode(bytecode, size);
    std::string path = FilePath(hash, ".bin");
    if (HasOriginal(hash)) return hash;  // already cached — don't rewrite
    std::ofstream f(path, std::ios::binary);
    if (!f) {
        HOOK_LOG("ShaderCache: cannot write " + path);
        return hash;
    }
    f.write(static_cast<const char*>(bytecode), (std::streamsize)size);
    return hash;
}

void ShaderCache::SaveDisasm(uint64_t hash, const std::string& text) {
    std::string path = FilePath(hash, ".asm");
    std::ofstream f(path);
    if (!f) return;
    f << text;
}

bool ShaderCache::LoadReplacement(uint64_t hash, std::vector<uint8_t>& out) {
    std::string path = FilePath(hash, ".repl.bin");
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f) return false;
    auto size = f.tellg();
    if (size <= 0) return false;
    f.seekg(0);
    out.resize((size_t)size);
    f.read(reinterpret_cast<char*>(out.data()), size);
    return true;
}

bool ShaderCache::HasOriginal(uint64_t hash) {
    struct stat st;
    return stat(FilePath(hash, ".bin").c_str(), &st) == 0;
}

}  // namespace hookdll
