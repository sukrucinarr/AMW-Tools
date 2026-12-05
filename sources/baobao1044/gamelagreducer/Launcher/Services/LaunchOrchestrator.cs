using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using GameLagReducer.Models;

namespace GameLagReducer.Services;

/// <summary>
/// Orchestrates a single game launch: starts the IPC server, injects the HookDll,
/// sends the tweak profile, and monitors the game process until exit.
///
/// Decoupled from the UI so it can be unit-tested and reused. The UI subscribes to
/// events for status updates.
/// </summary>
public class LaunchOrchestrator : IDisposable
{
    private readonly GameLibrary _library;
    private readonly IpcServer _ipc = new();
    private IntPtr _processHandle = IntPtr.Zero;
    private Task? _monitorTask;
    private CancellationTokenSource? _cts;

    /// <summary>Raised with a status/log message (UI shows in log panel).</summary>
    public event Action<string>? Status;

    /// <summary>Raised when the launched game exits.</summary>
    public event Action? GameExited;

    /// <summary>True if a game is currently launched and being monitored.</summary>
    public bool IsRunning => _processHandle != IntPtr.Zero;

    public LaunchOrchestrator(GameLibrary library)
    {
        _library = library;
        _ipc.LogReceived += msg => Status?.Invoke($"[hook] {msg}");
        _ipc.TelemetryReceived += (name, value) => Status?.Invoke($"[telemetry] {name}={value:F1}");
        _ipc.ProfileAcknowledged += () => Status?.Invoke("[hook] Profile applied.");
        _ipc.Disconnected += () => Status?.Invoke("[hook] HookDll disconnected.");
    }

    /// <summary>
    /// Launches a game with the HookDll injected and the resolved profile applied.
    /// </summary>
    /// <param name="game">The game to launch.</param>
    /// <param name="dllPath">Absolute path to HookDll.dll.</param>
    /// <returns>True if the launch started successfully.</returns>
    public bool Launch(Game game, string dllPath)
    {
        if (IsRunning)
        {
            Status?.Invoke("A game is already running. Wait for it to exit first.");
            return false;
        }

        // Resolve the profile: game's profile, or fall back to the Medium preset.
        var profile = !string.IsNullOrEmpty(game.ProfileId)
            ? _library.GetProfile(game.ProfileId)
            : _library.GetProfile("preset-medium");
        profile ??= _library.GetProfile("preset-medium");
        if (profile == null)
        {
            Status?.Invoke("No profile available (not even built-in presets).");
            return false;
        }

        Status?.Invoke($"Launching '{game.Name}' with profile '{profile.Name}'...");

        // Start the IPC server BEFORE injecting so the DLL can connect immediately.
        _cts = new CancellationTokenSource();
        _ipc.Start();
        Status?.Invoke("[ipc] Server started, waiting for HookDll to connect...");

        // Inject + launch. The game starts suspended, DLL loads, then resumes.
        var result = ProcessInjector.LaunchWithInjection(
            game.ExecutablePath, game.WorkingDirectory, game.Arguments, dllPath);

        if (!result.Success)
        {
            Status?.Invoke($"[error] Launch failed: {result.Error}");
            _ipc.Stop();
            _cts?.Dispose();
            _cts = null;
            return false;
        }

        _processHandle = result.ProcessHandle;
        Status?.Invoke($"[ok] Game launched (PID {result.ProcessId}). Sending profile...");

        // Send the profile. The DLL's IPC worker will receive it.
        // Small delay to let the DLL connect — it spawns a thread in DllMain.
        _ = SendProfileWhenConnected(profile.Tweaks);

        // Monitor the process for exit (background task, non-blocking).
        _monitorTask = Task.Run(() => MonitorProcess(result.ProcessId));

        // Update last-launched timestamp.
        game.LastLaunchedAt = DateTime.UtcNow.ToString("o");
        _library.UpdateGame(game);

        return true;
    }

    /// <summary>Sends the profile once the DLL has connected (retries for up to 5s).</summary>
    private async Task SendProfileWhenConnected(Tweaks tweaks)
    {
        // The DLL connects in a background thread; give it a moment.
        // We retry SendProfile a few times — the IPC server queues nothing, so if the
        // DLL isn't connected yet the write is silently dropped. Polling IsConnected
        // isn't exposed, so we just retry with small delays.
        for (int i = 0; i < 20; i++)
        {
            _ipc.SendProfile(tweaks);
            await Task.Delay(250);
            if (_cts?.IsCancellationRequested == true) return;
        }
        Status?.Invoke("[ipc] Profile sent (will be applied when DLL connects).");
    }

    /// <summary>Waits for the game process to exit, then cleans up.</summary>
    private void MonitorProcess(uint pid)
    {
        try
        {
            // Wait on the process handle (efficient — no polling).
            ProcessInjector.WaitForExit(_processHandle);
        }
        catch { /* process may have already exited */ }

        Status?.Invoke($"[ok] Game (PID {pid}) exited.");
        ProcessInjector.CloseProcessHandle(_processHandle);
        _processHandle = IntPtr.Zero;
        _ipc.Stop();
        _cts?.Cancel();
        _cts?.Dispose();
        _cts = null;
        GameExited?.Invoke();
    }

    /// <summary>Stops monitoring and disconnects IPC. Does NOT kill the game.</summary>
    public void Dispose()
    {
        _cts?.Cancel();
        if (_processHandle != IntPtr.Zero)
            ProcessInjector.CloseProcessHandle(_processHandle);
        _ipc.Dispose();
    }
}
