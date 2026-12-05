using System.Collections.Generic;
using System.IO;
using System.Linq;
using GameLagReducer.Models;

namespace GameLagReducer.Services;

/// <summary>
/// Detects a game's engine by scanning its folder for signature files.
/// Returns Unknown if no signature matches; caller should then ask the user.
/// </summary>
public static class EngineDetector
{
    /// <summary>
    /// Scans the game folder (parent of the executable) for engine signatures.
    /// </summary>
    /// <param name="executablePath">Absolute path to the game .exe.</param>
    /// <returns>Detected engine, or Unknown if no signature matched.</returns>
    public static GameEngine Detect(string executablePath)
    {
        if (string.IsNullOrWhiteSpace(executablePath))
            return GameEngine.Unknown;

        var exeFile = new FileInfo(executablePath);
        if (!exeFile.Exists)
            return GameEngine.Unknown;

        var gameDir = exeFile.DirectoryName ?? string.Empty;
        if (string.IsNullOrEmpty(gameDir))
            return GameEngine.Unknown;

        // Enumerate top-level dirs ONCE — reused for both Unity checks.
        // TopLevelOnly: engine signatures live next to the exe, not deep in data trees.
        // try/catch: game folders often contain access-denied subdirs that would
        // otherwise throw UnauthorizedAccessException and abort detection.
        List<string> topDirs;
        try { topDirs = Directory.EnumerateDirectories(gameDir).ToList(); }
        catch (UnauthorizedAccessException) { return GameEngine.Unknown; }

        // Unity: UnityPlayer.dll next to exe, or *_Data folder sibling
        var dataDirs = topDirs.Where(d => d.EndsWith("_Data", StringComparison.OrdinalIgnoreCase)).ToList();
        if (File.Exists(Path.Combine(gameDir, "UnityPlayer.dll")) || dataDirs.Count > 0)
            return GameEngine.Unity;

        // Older Unity: boot.config inside *_Data
        if (dataDirs.Any(d => File.Exists(Path.Combine(d, "boot.config"))))
            return GameEngine.Unity;

        // Unreal: shipped games have no .uproject — rely on directory layout.
        // (Source builds keep .uproject at the project root, so TopLevelOnly suffices.)
        if (topDirs.Any(d => string.Equals(Path.GetFileName(d), "Saved", StringComparison.OrdinalIgnoreCase) &&
                             Directory.Exists(Path.Combine(d, "Config"))) ||
            Directory.Exists(Path.Combine(gameDir, "Engine", "Binaries", "Win64")) ||
            Directory.Exists(Path.Combine(gameDir, "Binaries", "Win64")) ||
            Directory.EnumerateFiles(gameDir, "*.uproject").Any())
        {
            return GameEngine.Unreal;
        }

        return GameEngine.Unknown;
    }
}
