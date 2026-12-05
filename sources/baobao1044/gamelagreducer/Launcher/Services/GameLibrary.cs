using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using GameLagReducer.Models;

namespace GameLagReducer.Services;

/// <summary>
/// Persists the game library and profiles as JSON files in %AppData%\GameLagReducer.
/// Uses System.Text.Json (built-in) — no SQLite dependency needed for a small library.
/// </summary>
public class GameLibrary
{
    private static readonly string AppDataDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
        "GameLagReducer");

    private static readonly string GamesPath = Path.Combine(AppDataDir, "games.json");
    private static readonly string ProfilesPath = Path.Combine(AppDataDir, "profiles.json");

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    private readonly List<Game> _games = new();
    private readonly List<Profile> _profiles = new();

    public IReadOnlyList<Game> Games => _games;
    public IReadOnlyList<Profile> Profiles => _profiles;

    public GameLibrary()
    {
        Load();
    }

    /// <summary>Loads games and profiles from disk. Creates defaults on first run.</summary>
    private void Load()
    {
        Directory.CreateDirectory(AppDataDir);

        if (File.Exists(GamesPath))
        {
            try
            {
                var json = File.ReadAllText(GamesPath);
                var games = JsonSerializer.Deserialize<List<Game>>(json, JsonOpts);
                if (games != null) _games.AddRange(games);
            }
            catch { /* corrupt file — start fresh */ }
        }

        if (File.Exists(ProfilesPath))
        {
            try
            {
                var json = File.ReadAllText(ProfilesPath);
                var profiles = JsonSerializer.Deserialize<List<Profile>>(json, JsonOpts);
                if (profiles != null) _profiles.AddRange(profiles);
            }
            catch { /* corrupt file — start fresh */ }
        }

        // Always ensure built-in presets exist (in case user deleted profiles.json)
        EnsureBuiltInPresets();
    }

    /// <summary>Ensures the built-in presets are present.</summary>
    private void EnsureBuiltInPresets()
    {
        foreach (var preset in Profile.CreateBuiltInPresets())
        {
            if (_profiles.All(p => p.Id != preset.Id))
                _profiles.Add(preset);
        }
    }

    /// <summary>Persists games and profiles to disk.</summary>
    public void Save()
    {
        Directory.CreateDirectory(AppDataDir);
        File.WriteAllText(GamesPath, JsonSerializer.Serialize(_games, JsonOpts));
        File.WriteAllText(ProfilesPath, JsonSerializer.Serialize(_profiles, JsonOpts));
    }

    // ---- Game CRUD ----

    /// <summary>Adds a game to the library. Returns the added game.</summary>
    public Game AddGame(Game game)
    {
        _games.Add(game);
        Save();
        return game;
    }

    /// <summary>Removes a game by id. Returns true if removed.</summary>
    public bool RemoveGame(string id)
    {
        var removed = _games.RemoveAll(g => g.Id == id) > 0;
        if (removed) Save();
        return removed;
    }

    /// <summary>Updates an existing game by id.</summary>
    public void UpdateGame(Game game)
    {
        var idx = _games.FindIndex(g => g.Id == game.Id);
        if (idx >= 0)
        {
            _games[idx] = game;
            Save();
        }
    }

    /// <summary>Gets a game by id, or null.</summary>
    public Game? GetGame(string id) => _games.FirstOrDefault(g => g.Id == id);

    // ---- Profile CRUD ----

    /// <summary>Adds a custom profile. Presets cannot be added via this method.</summary>
    public Profile AddProfile(Profile profile)
    {
        if (profile.Kind == ProfileKind.Preset)
            throw new ArgumentException("Cannot add a preset profile. Presets are built-in.", nameof(profile));
        _profiles.Add(profile);
        Save();
        return profile;
    }

    /// <summary>Removes a custom profile by id. Presets cannot be removed.</summary>
    public bool RemoveProfile(string id)
    {
        var profile = _profiles.FirstOrDefault(p => p.Id == id);
        if (profile == null || profile.IsPreset) return false;
        var removed = _profiles.RemoveAll(p => p.Id == id) > 0;
        if (removed) Save();
        return removed;
    }

    /// <summary>Updates an existing custom profile. Presets are read-only.</summary>
    public void UpdateProfile(Profile profile)
    {
        var idx = _profiles.FindIndex(p => p.Id == profile.Id);
        if (idx < 0) return;
        if (_profiles[idx].IsPreset)
            throw new InvalidOperationException("Cannot modify a built-in preset. Create a custom profile instead.");
        _profiles[idx] = profile;
        Save();
    }

    /// <summary>Gets a profile by id, or null.</summary>
    public Profile? GetProfile(string id) => _profiles.FirstOrDefault(p => p.Id == id);

    /// <summary>Exports a profile to a JSON file for sharing.</summary>
    public void ExportProfile(string id, string outputPath)
    {
        var profile = GetProfile(id) ?? throw new KeyNotFoundException($"Profile '{id}' not found.");
        File.WriteAllText(outputPath, JsonSerializer.Serialize(profile, JsonOpts));
    }

    /// <summary>Imports a profile from a JSON file. Returns the imported profile.</summary>
    public Profile ImportProfile(string inputPath)
    {
        var json = File.ReadAllText(inputPath);
        var profile = JsonSerializer.Deserialize<Profile>(json, JsonOpts)
            ?? throw new InvalidDataException("Invalid profile file.");
        // Force custom kind + new id to avoid colliding with presets
        profile.Kind = ProfileKind.Custom;
        profile.Id = Guid.NewGuid().ToString("N");
        _profiles.Add(profile);
        Save();
        return profile;
    }
}
