#pragma once
#include <windows.h>
// Windows' Compression API (cabinet.dll, Windows 8 and later), used by replays and the packed cinematics. Its MinGW header
// hides it for the older Windows version this build targets, so the calls are declared here.
extern "C" {
typedef void* COMPRESSOR_HANDLE;typedef void* DECOMPRESSOR_HANDLE;
__declspec(dllimport) BOOL WINAPI CreateCompressor(DWORD,void*,COMPRESSOR_HANDLE*);
__declspec(dllimport) BOOL WINAPI Compress(COMPRESSOR_HANDLE,const void*,SIZE_T,void*,SIZE_T,SIZE_T*);
__declspec(dllimport) BOOL WINAPI CloseCompressor(COMPRESSOR_HANDLE);
__declspec(dllimport) BOOL WINAPI CreateDecompressor(DWORD,void*,DECOMPRESSOR_HANDLE*);
__declspec(dllimport) BOOL WINAPI Decompress(DECOMPRESSOR_HANDLE,const void*,SIZE_T,void*,SIZE_T,SIZE_T*);
__declspec(dllimport) BOOL WINAPI CloseDecompressor(DECOMPRESSOR_HANDLE);
}
inline constexpr DWORD CompressXpress=3,CompressXpressHuff=4,CompressLzms=5;   // COMPRESS_ALGORITHM_*
