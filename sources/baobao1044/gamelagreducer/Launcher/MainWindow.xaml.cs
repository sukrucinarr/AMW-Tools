using System;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Navigation;
using GameLagReducer.Models;
using GameLagReducer.Services;
using GameLagReducer.ViewModels;
using Microsoft.Win32;

namespace GameLagReducer;

public partial class MainWindow : Window, INotifyPropertyChanged
{
    private readonly GameLibrary _library = new();
    private readonly LaunchOrchestrator _orchestrator;

    private ObservableCollection<GameViewModel> _games = new();
    private ObservableCollection<ProfileViewModel> _profiles = new();
    private readonly ObservableCollection<string> _logLines = new();

    public ObservableCollection<GameViewModel> Games
    {
        get => _games;
        set { _games = value; OnPropertyChanged(nameof(Games)); }
    }

    public ObservableCollection<ProfileViewModel> Profiles
    {
        get => _profiles;
        set { _profiles = value; OnPropertyChanged(nameof(Profiles)); }
    }

    public ObservableCollection<string> LogLines => _logLines;

    public MainWindow()
    {
        InitializeComponent();
        DataContext = this;
        _orchestrator = new LaunchOrchestrator(_library);
        _orchestrator.Status += OnLaunchStatus;
        _orchestrator.GameExited += OnGameExited;
        LogList.ItemsSource = LogLines;
        RefreshGames();
        RefreshProfiles();
        UpdateCacheInfo();
    }

    private void OnLaunchStatus(string msg)
    {
        // Marshal to UI thread
        Dispatcher.Invoke(() =>
        {
            LogLines.Add($"{DateTime.Now:HH:mm:ss} {msg}");
            // Keep log capped to last 500 lines to avoid unbounded memory.
            while (LogLines.Count > 500) LogLines.RemoveAt(0);
            LogList.ScrollIntoView(LogLines[LogLines.Count - 1]);
            StatusText.Text = msg;
        });
    }

    private void OnGameExited()
    {
        Dispatcher.Invoke(() => StatusText.Text = "Game exited. Ready.");
    }

    // ---- Game Library tab ----

    private void RefreshGames()
    {
        Games = new ObservableCollection<GameViewModel>(
            _library.Games.Select(g => new GameViewModel(g)));
        GameList.ItemsSource = Games;
        GameCountText.Text = $"{Games.Count} game{(Games.Count == 1 ? "" : "s")}";
    }

    private void AddGame_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Select game executable",
            Filter = "Executable files (*.exe)|*.exe|All files (*.*)|*.*",
        };
        if (dlg.ShowDialog() != true) return;

        var exePath = dlg.FileName;
        var engine = EngineDetector.Detect(exePath);
        var antiCheat = AntiCheatDetector.Detect(exePath);

        // If engine not detected, ask user to pick
        if (engine == GameEngine.Unknown)
        {
            var choice = PickEngineDialog();
            if (choice == null) return; // user cancelled
            engine = choice.Value;
        }

        var game = new Game
        {
            Name = Path.GetFileNameWithoutExtension(exePath),
            ExecutablePath = exePath,
            WorkingDirectory = Path.GetDirectoryName(exePath) ?? string.Empty,
            Engine = engine,
            HasAntiCheat = !string.IsNullOrEmpty(antiCheat),
            AntiCheatName = antiCheat,
        };

        _library.AddGame(game);
        RefreshGames();
        StatusText.Text = $"Added: {game.Name} ({game.EngineLabel})";
    }

    /// <summary>Shows a dialog to pick engine manually. Returns null if cancelled.</summary>
    private GameEngine? PickEngineDialog()
    {
        var msg = "Could not auto-detect the game engine.\n\nPlease pick the engine:";
        var result = MessageBox.Show(
            msg + "\n\nYes = Unity\nNo = Unreal\nCancel = Custom (generic)",
            "Pick Engine",
            MessageBoxButton.YesNoCancel,
            MessageBoxImage.Question);
        return result switch
        {
            MessageBoxResult.Yes => GameEngine.Unity,
            MessageBoxResult.No => GameEngine.Unreal,
            MessageBoxResult.Cancel => GameEngine.Custom,
            _ => null,
        };
    }

    private void RemoveGame_Click(object sender, RoutedEventArgs e)
    {
        if (GameList.SelectedItem is not GameViewModel selected) return;
        var confirm = MessageBox.Show(
            $"Remove '{selected.Name}' from the library?\n(This does not delete the game files.)",
            "Confirm Remove", MessageBoxButton.YesNo, MessageBoxImage.Question);
        if (confirm != MessageBoxResult.Yes) return;

        _library.RemoveGame(selected.Id);
        RefreshGames();
        StatusText.Text = $"Removed: {selected.Name}";
    }

    private void GameList_SelectionChanged(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        RemoveGameBtn.IsEnabled = GameList.SelectedItem is GameViewModel;
    }

    private void GameProfile_Changed(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        // ComboBox SelectionChanged fires during initial binding (SelectedValue set
        // from the game's ProfileId). Ignore those — only act on real user changes.
        // We detect this by checking e.AddedItems is non-empty AND the combo is loaded.
        if (sender is not System.Windows.Controls.ComboBox combo || !combo.IsLoaded) return;
        if (e.AddedItems.Count == 0) return;
        if (combo.Tag is not string gameId) return;

        var game = _library.GetGame(gameId);
        if (game == null) return;

        // SelectedValue is the profile Id (string). Empty = default preset.
        var newProfileId = combo.SelectedValue as string ?? string.Empty;
        if (game.ProfileId == newProfileId) return;  // no change

        game.ProfileId = newProfileId;
        _library.UpdateGame(game);
        var profileName = string.IsNullOrEmpty(newProfileId)
            ? "default (Medium)"
            : _library.GetProfile(newProfileId)?.Name ?? "unknown";
        StatusText.Text = $"{game.Name} → profile: {profileName}";
    }

    private void LaunchGame_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button btn || btn.Tag is not string id) return;
        var game = _library.GetGame(id);
        if (game == null) return;

        // Anti-cheat warning before launch
        if (game.HasAntiCheat)
        {
            var warn = MessageBox.Show(
                $"⚠ WARNING: '{game.Name}' has anti-cheat ({game.AntiCheatName}).\n\n" +
                "Injecting into this game may result in a PERMANENT BAN.\n\n" +
                "Do you want to continue?",
                "Anti-Cheat Warning",
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning);
            if (warn != MessageBoxResult.Yes) return;
        }

        // Resolve HookDll path. Built into Launcher output dir (see HookDll CMakeLists.txt).
        // AppContext.BaseDirectory is reliable for both `dotnet run` and published single-file
        // (Assembly.Location returns "" for single-file apps — see IL3000 warning).
        var exeDir = AppContext.BaseDirectory;
        var dllPath = Path.Combine(exeDir, "HookDll", "Release", "HookDll.dll");
        if (!File.Exists(dllPath))
            dllPath = Path.Combine(exeDir, "HookDll", "Debug", "HookDll.dll");
        if (!File.Exists(dllPath))
        {
            var build = MessageBox.Show(
                $"HookDll.dll not found at:\n{dllPath}\n\n" +
                "Build HookDll first (see README). Launch without injection?",
                "HookDll Missing",
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning);
            if (build != MessageBoxResult.Yes) return;
            // Launch without injection as a fallback
            try
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                {
                    FileName = game.ExecutablePath,
                    Arguments = game.Arguments,
                    WorkingDirectory = game.WorkingDirectory,
                    UseShellExecute = false,
                });
                StatusText.Text = $"Launched {game.Name} (no injection — DLL missing).";
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Launch failed: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
            }
            return;
        }

        // Launch with injection via the orchestrator.
        _orchestrator.Launch(game, dllPath);
    }

    private void GameList_MouseDoubleClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        // Double-click also launches
        if (GameList.SelectedItem is GameViewModel selected)
        {
            LaunchGame_Click(new Button { Tag = selected.Id }, e);
        }
    }

    private void ClearLog_Click(object sender, RoutedEventArgs e)
    {
        LogLines.Clear();
    }

    // Opens the footer GitHub link in the default browser.
    private void FooterLink_RequestNavigate(object sender, RequestNavigateEventArgs e)
    {
        try { Process.Start(new ProcessStartInfo(e.Uri.AbsoluteUri) { UseShellExecute = true }); }
        catch { /* no default browser / blocked — ignore */ }
        e.Handled = true;
    }

    // ---- Profiles tab ----

    private void RefreshProfiles()
    {
        Profiles = new ObservableCollection<ProfileViewModel>(
            _library.Profiles.Select(p => new ProfileViewModel(p)));
        ProfileList.ItemsSource = Profiles;
    }

    private void AddProfile_Click(object sender, RoutedEventArgs e)
    {
        var profile = new Profile
        {
            Name = "New Profile",
            Description = "Custom profile",
            Kind = ProfileKind.Custom,
        };
        // Phase 7: open the editor immediately so the user can name + tweak it.
        var editor = new ProfileEditorWindow(profile, saved =>
        {
            _library.AddProfile(saved);
        });
        editor.Owner = this;
        if (editor.ShowDialog() == true)
        {
            RefreshProfiles();
            StatusText.Text = $"Created profile: {profile.Name}";
        }
    }

    private void EditProfile_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button btn || btn.Tag is not string id) return;
        var profile = _library.GetProfile(id);
        if (profile == null) return;

        if (profile.IsPreset)
        {
            MessageBox.Show(
                "Built-in presets are read-only.\nCreate a custom profile to customize tweaks.",
                "Preset Read-Only",
                MessageBoxButton.OK,
                MessageBoxImage.Information);
            return;
        }

        // Phase 7: open the profile editor modal. The editor edits the live
        // profile object; on Save we persist via UpdateProfile and refresh.
        var editor = new ProfileEditorWindow(profile, saved =>
        {
            _library.UpdateProfile(saved);
        });
        editor.Owner = this;
        if (editor.ShowDialog() == true)
        {
            RefreshProfiles();
            StatusText.Text = $"Saved profile: {profile.Name}";
        }
    }

    private void ProfileList_SelectionChanged(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        // Selection-only; no action needed yet
    }

    private void ExportProfile_Click(object sender, RoutedEventArgs e)
    {
        if (ProfileList.SelectedItem is not ProfileViewModel selected) return;
        var dlg = new SaveFileDialog
        {
            Title = "Export profile",
            Filter = "Profile JSON (*.json)|*.json",
            FileName = $"{selected.Name}.json",
        };
        if (dlg.ShowDialog() != true) return;
        try
        {
            _library.ExportProfile(selected.Id, dlg.FileName);
            StatusText.Text = $"Exported: {dlg.FileName}";
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Export failed: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void ImportProfile_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Import profile",
            Filter = "Profile JSON (*.json)|*.json",
        };
        if (dlg.ShowDialog() != true) return;
        try
        {
            var imported = _library.ImportProfile(dlg.FileName);
            RefreshProfiles();
            StatusText.Text = $"Imported: {imported.Name}";
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Import failed: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    // ---- Settings tab: shader cache management (Phase 8) ----

    private void RefreshCache_Click(object sender, RoutedEventArgs e) => UpdateCacheInfo();

    private void ClearCache_Click(object sender, RoutedEventArgs e)
    {
        var (size, _) = ShaderCacheManager.GetSizeAndCount();
        if (size == 0)
        {
            StatusText.Text = "Shader cache is already empty.";
            return;
        }
        var confirm = MessageBox.Show(
            $"Delete all cached shaders ({FormatBytes(size)})?\n" +
            "Captured shaders will be re-captured on next launch. " +
            "User replacement files (.repl.bin) will also be deleted.",
            "Clear Shader Cache", MessageBoxButton.YesNo, MessageBoxImage.Question);
        if (confirm != MessageBoxResult.Yes) return;

        if (ShaderCacheManager.Clear())
        {
            UpdateCacheInfo();
            StatusText.Text = "Shader cache cleared.";
        }
        else
        {
            MessageBox.Show("Could not clear the cache (files may be in use by a running game).",
                "Error", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private void UpdateCacheInfo()
    {
        var (size, count) = ShaderCacheManager.GetSizeAndCount();
        CacheInfoText.Text = size == 0
            ? "Cache is empty."
            : $"{count} files · {FormatBytes(size)} · {ShaderCacheManager.DirectoryPath}";
    }

    private static string FormatBytes(long bytes) => bytes switch
    {
        < 1024 => $"{bytes} B",
        < 1024 * 1024 => $"{bytes / 1024.0:F1} KB",
        < 1024 * 1024 * 1024 => $"{bytes / (1024.0 * 1024):F1} MB",
        _ => $"{bytes / (1024.0 * 1024 * 1024):F2} GB",
    };

    // ---- INotifyPropertyChanged ----

    public event PropertyChangedEventHandler? PropertyChanged;
    private void OnPropertyChanged(string name) =>
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}
