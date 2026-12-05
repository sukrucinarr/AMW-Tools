using System.Collections.Generic;
using System.Windows;
using GameLagReducer.Models;

namespace GameLagReducer.ViewModels;

/// <summary>
/// View-model wrapper for Game that exposes UI-friendly properties (Visibility badges).
/// </summary>
public class GameViewModel
{
    private readonly Game _game;

    public GameViewModel(Game game) => _game = game;

    public Game Game => _game;
    public string Id => _game.Id;
    public string Name => _game.Name;
    public string ExecutablePath => _game.ExecutablePath;
    public string EngineLabel => _game.EngineLabel;
    public string AntiCheatName => _game.AntiCheatName;
    public bool HasAntiCheat => _game.HasAntiCheat;

    /// <summary>Visibility for the anti-cheat warning badge.</summary>
    public Visibility AntiCheatVisibility =>
        _game.HasAntiCheat ? Visibility.Visible : Visibility.Collapsed;

    /// <summary>Id of the profile assigned to this game (empty = default preset).</summary>
    public string ProfileId
    {
        get => _game.ProfileId;
        set => _game.ProfileId = value;
    }
}

/// <summary>
/// View-model wrapper for Profile that exposes UI-friendly properties (preset badge).
/// </summary>
public class ProfileViewModel
{
    private readonly Profile _profile;

    public ProfileViewModel(Profile profile) => _profile = profile;

    public Profile Profile => _profile;
    public string Id => _profile.Id;
    public string Name => _profile.Name;
    public string Description => _profile.Description;
    public bool IsPreset => _profile.IsPreset;

    /// <summary>Display name with a PRESET prefix for dropdowns.</summary>
    public string DisplayName => _profile.IsPreset ? $"★ {_profile.Name}" : _profile.Name;

    /// <summary>Visibility for the "PRESET" badge. Only shown for built-in presets.</summary>
    public Visibility PresetBadgeVisibility =>
        _profile.IsPreset ? Visibility.Visible : Visibility.Collapsed;
}
