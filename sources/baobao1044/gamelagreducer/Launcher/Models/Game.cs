using System.Text.Json.Serialization;

namespace GameLagReducer.Models;

/// <summary>
/// Game engine type. Determines which hook profile and tweak defaults apply.
/// </summary>
public enum GameEngine
{
    /// <summary>Unknown / not yet detected. User must pick manually.</summary>
    Unknown,

    /// <summary>Unity engine. Detected via UnityPlayer.dll / boot.config / *_Data folder.</summary>
    Unity,

    /// <summary>Unreal Engine. Detected via *.uproject / Saved/Config / Binaries/Win64.</summary>
    Unreal,

    /// <summary>Custom engine or generic. No engine-specific tweaks, only generic GPU hooks.</summary>
    Custom,
}

/// <summary>
/// A game entry in the library. Maps 1:1 to a game executable on disk.
/// </summary>
public class Game
{
    /// <summary>Stable unique id (GUID). Used as key in library and profile references.</summary>
    public string Id { get; set; } = Guid.NewGuid().ToString("N");

    /// <summary>User-facing display name. Defaults to executable name without extension.</summary>
    public string Name { get; set; } = string.Empty;

    /// <summary>Absolute path to the game executable.</summary>
    public string ExecutablePath { get; set; } = string.Empty;

    /// <summary>Working directory. Defaults to directory of ExecutablePath.</summary>
    public string WorkingDirectory { get; set; } = string.Empty;

    /// <summary>Extra command-line arguments passed to the game on launch.</summary>
    public string Arguments { get; set; } = string.Empty;

    /// <summary>Detected or user-selected engine. Drives tweak defaults.</summary>
    public GameEngine Engine { get; set; } = GameEngine.Unknown;

    /// <summary>True if an anti-cheat service was detected in the game folder. Triggers warning UI.</summary>
    public bool HasAntiCheat { get; set; }

    /// <summary>Optional anti-cheat name (e.g. "EasyAntiCheat", "BattlEye", "Vanguard"). Empty if none.</summary>
    public string AntiCheatName { get; set; } = string.Empty;

    /// <summary>Id of the profile applied to this game. Empty = use default preset.</summary>
    public string ProfileId { get; set; } = string.Empty;

    /// <summary>ISO 8601 timestamp of when the game was added.</summary>
    public string AddedAt { get; set; } = DateTime.UtcNow.ToString("o");

    /// <summary>Last launched timestamp (ISO 8601). Empty if never launched.</summary>
    public string LastLaunchedAt { get; set; } = string.Empty;

    /// <summary>Computes a display-friendly engine label.</summary>
    [JsonIgnore]
    public string EngineLabel => Engine switch
    {
        GameEngine.Unity => "Unity",
        GameEngine.Unreal => "Unreal",
        GameEngine.Custom => "Custom",
        _ => "Unknown",
    };
}
