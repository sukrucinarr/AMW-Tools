using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace GameLagReducer.Services;

/// <summary>
/// Detects anti-cheat software bundled with a game by scanning for known
/// service executables and folders. Used to warn the user before injecting.
/// </summary>
public static class AntiCheatDetector
{
    /// <summary>
    /// Known anti-cheat signatures. Key = display name, Value = list of file/folder names
    /// that indicate the anti-cheat is present in the game folder.
    /// </summary>
    private static readonly (string Name, string[] Signatures)[] KnownAntiCheats =
    {
        ("EasyAntiCheat", new[] { "EasyAntiCheat", "EasyAntiCheat_x64.dll", "EasyAntiCheat_x86.dll" }),
        ("BattlEye", new[] { "BEService", "BattlEye", "BEClient.dll" }),
        ("Vanguard (Riot)", new[] { "vgc", "vgk.dll", "Vanguard" }),
        ("EQU8", new[] { "EQU8", "equ8.dll" }),
        ("nProtect GameGuard", new[] { "GameGuard", "nProtect" }),
        ("XignCode", new[] { "xigncode", "XignCode" }),
        ("Denuvo Anti-Cheat", new[] { "DenuvoAntiCheat" }),
        ("ACE Anti-Cheat (Tencent)", new[] { "ACE-BASE", "ACE-Guard", "AntiCheatExpert" }),
    };

    /// <summary>
    /// Scans the game folder for known anti-cheat signatures.
    /// </summary>
    /// <param name="executablePath">Absolute path to the game .exe.</param>
    /// <returns>Anti-cheat name if detected, empty string if none found.</returns>
    public static string Detect(string executablePath)
    {
        if (string.IsNullOrWhiteSpace(executablePath))
            return string.Empty;

        var exeFile = new FileInfo(executablePath);
        if (!exeFile.Exists)
            return string.Empty;

        var gameDir = exeFile.DirectoryName ?? string.Empty;
        if (string.IsNullOrEmpty(gameDir))
            return string.Empty;

        // Collect entry names from top-level + one level of subfolders.
        // Anti-cheat binaries live next to the exe or in a known subfolder (e.g. EasyAntiCheat/),
        // never buried deep — so AllDirectories would waste time scanning asset trees.
        // try/catch: game folders often contain access-denied subdirs.
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (var e in Directory.EnumerateFileSystemEntries(gameDir))
                names.Add(Path.GetFileName(e));
            foreach (var sub in Directory.EnumerateDirectories(gameDir))
            {
                foreach (var e in Directory.EnumerateFileSystemEntries(sub))
                    names.Add(Path.GetFileName(e));
            }
        }
        catch (UnauthorizedAccessException) { /* partial scan is fine */ }

        foreach (var (name, signatures) in KnownAntiCheats)
        {
            if (signatures.Any(sig => names.Contains(sig)))
                return name;
        }

        return string.Empty;
    }
}
