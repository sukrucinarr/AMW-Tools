using System;
using System.IO;
using System.Linq;

namespace GameLagReducer.Services;

/// <summary>
/// Manages the shader cache directory (%AppData%\GameLagReducer\shaders\).
///
/// The cache is written by the HookDll (C++ side, Phase 4) as:
///   <hash>.bin      — original bytecode
///   <hash>.asm      — disassembled DXBC text
///   <hash>.repl.bin — user-provided replacement (optional)
///
/// This service (Phase 8) lets the Launcher inspect and clear the cache from
/// the Settings tab. It uses System.IO directly — no IPC needed, since the
/// cache is plain files on disk shared between the Launcher and HookDll via
/// the same %AppData% path.
/// </summary>
public static class ShaderCacheManager
{
    private static readonly string CacheDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
        "GameLagReducer", "shaders");

    /// <summary>Cache directory path. Created on first cache write by HookDll.</summary>
    public static string DirectoryPath => CacheDir;

    /// <summary>Total size of all files in the cache, in bytes. 0 if dir missing.</summary>
    public static long GetSize()
    {
        if (!Directory.Exists(CacheDir)) return 0;
        try
        {
            long total = 0;
            foreach (var f in Directory.EnumerateFiles(CacheDir, "*", SearchOption.AllDirectories))
            {
                try { total += new FileInfo(f).Length; } catch { /* file deleted mid-scan */ }
            }
            return total;
        }
        catch { return 0; }
    }

    /// <summary>Number of cached shader files (each shader = up to 3 files).</summary>
    public static int GetFileCount()
    {
        if (!Directory.Exists(CacheDir)) return 0;
        try
        {
            int count = 0;
            foreach (var _ in Directory.EnumerateFiles(CacheDir, "*", SearchOption.AllDirectories))
                count++;
            return count;
        }
        catch { return 0; }
    }

    /// <summary>
    /// Returns both size and file count in a single enumeration (avoids scanning
    /// the cache directory twice when the Settings tab refreshes).
    /// </summary>
    public static (long size, int count) GetSizeAndCount()
    {
        if (!Directory.Exists(CacheDir)) return (0, 0);
        try
        {
            long total = 0;
            int count = 0;
            foreach (var f in Directory.EnumerateFiles(CacheDir, "*", SearchOption.AllDirectories))
            {
                count++;
                try { total += new FileInfo(f).Length; } catch { }
            }
            return (total, count);
        }
        catch { return (0, 0); }
    }

    /// <summary>Deletes all files in the cache directory. Returns true on success.</summary>
    public static bool Clear()
    {
        if (!Directory.Exists(CacheDir)) return true;
        try
        {
            Directory.Delete(CacheDir, recursive: true);
            return true;
        }
        catch { return false; }
    }
}
