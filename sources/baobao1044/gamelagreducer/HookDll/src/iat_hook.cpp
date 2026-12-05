#include "iat_hook.h"
#include "logger.h"

#include <windows.h>
#include <cstring>
#include <cstddef>

namespace hookdll {

// Walks the PE header of `module` to find the IAT entry for
// `importDll`!`funcName`. Returns a pointer to the IAT slot (the slot that
// holds the resolved function pointer), or nullptr if not found.
static void** FindIatSlot(HMODULE module, const char* importDll, const char* funcName) {
    if (!module) return nullptr;

    auto base = reinterpret_cast<BYTE*>(module);
    auto dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return nullptr;

    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return nullptr;

    auto& importsDir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (importsDir.Size == 0) return nullptr;

    auto importDesc = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(
        base + importsDir.VirtualAddress);

    for (; importDesc->Name != 0; ++importDesc) {
        const char* dllName = reinterpret_cast<const char*>(base + importDesc->Name);
        // Case-insensitive compare (Windows DLL names are case-insensitive).
        if (_stricmp(dllName, importDll) != 0) continue;

        auto thunkRef = reinterpret_cast<IMAGE_THUNK_DATA*>(
            base + (importDesc->OriginalFirstThunk
                ? importDesc->OriginalFirstThunk : importDesc->FirstThunk));
        auto funcRef = reinterpret_cast<IMAGE_THUNK_DATA*>(base + importDesc->FirstThunk);

        for (; thunkRef->u1.AddressOfData != 0; ++thunkRef, ++funcRef) {
            // Skip ordinal imports (high bit set).
            if (IMAGE_SNAP_BY_ORDINAL(thunkRef->u1.Ordinal)) continue;

            auto byName = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(
                base + thunkRef->u1.AddressOfData);
            if (strcmp(byName->Name, funcName) == 0) {
                return reinterpret_cast<void**>(&funcRef->u1.Function);
            }
        }
    }
    return nullptr;
}

bool IatHook::Install(HMODULE module, const char* importDll,
    const char* funcName, void* newFn, void** originalOut) {
    void** slot = FindIatSlot(module, importDll, funcName);
    if (!slot) {
        HOOK_LOG(std::string("IatHook: ") + importDll + "!" + funcName + " not in IAT.");
        return false;
    }

    DWORD oldProtect = 0;
    if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &oldProtect)) {
        HOOK_LOG("IatHook: VirtualProtect failed.");
        return false;
    }
    if (originalOut) *originalOut = *slot;
    *slot = newFn;
    DWORD dummy;
    VirtualProtect(slot, sizeof(void*), oldProtect, &dummy);

    HOOK_LOG_HEX(std::string("IatHook: patched ") + importDll + "!" + funcName, newFn);
    return true;
}

void IatHook::Remove(HMODULE module, const char* importDll,
    const char* funcName, void* original) {
    if (!original) return;
    void** slot = FindIatSlot(module, importDll, funcName);
    if (!slot) return;

    DWORD oldProtect = 0;
    if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &oldProtect)) return;
    *slot = original;
    DWORD dummy;
    VirtualProtect(slot, sizeof(void*), oldProtect, &dummy);
}

}  // namespace hookdll
