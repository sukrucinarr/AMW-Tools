using System;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using GameLagReducer.Models;

namespace GameLagReducer.Services;

/// <summary>
/// Named-pipe IPC server. The Launcher creates the server before injecting the DLL;
/// the injected HookDll connects as a client to receive the tweak profile and send
/// back log/telemetry lines.
///
/// Protocol (line-based, newline-delimited JSON):
///   Launcher → DLL:  {"cmd":"profile","profile":{...Tweaks JSON...}}
///   Launcher → DLL:  {"cmd":"ping"}
///   DLL → Launcher:  {"log":"message"}
///   DLL → Launcher:  {"telemetry":"fps","value":60}
///   DLL → Launcher:  {"ack":"profile"}
///
/// Uses System.IO.Pipes (built-in) — no external dependency.
/// </summary>
public class IpcServer : IDisposable
{
    // Pipe name must match HookDll's client. Keep in sync with HookDll/src/ipc_client.cpp.
    public const string PipeName = "GameLagReducer_IPC";

    private NamedPipeServerStream? _server;
    private StreamReader? _reader;
    private StreamWriter? _writer;
    private CancellationTokenSource? _cts;
    private Task? _listenTask;

    /// <summary>Raised when a log line is received from the DLL.</summary>
    public event Action<string>? LogReceived;

    /// <summary>Raised when telemetry is received from the DLL.</summary>
    public event Action<string, double>? TelemetryReceived;

    /// <summary>Raised when the DLL acknowledges the profile was applied.</summary>
    public event Action? ProfileAcknowledged;

    /// <summary>Raised when the DLL disconnects (game closed or hook lost).</summary>
    public event Action? Disconnected;

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    /// <summary>
    /// Starts the pipe server and begins listening for the DLL to connect.
    /// Non-blocking — runs in a background task.
    /// </summary>
    public void Start()
    {
        _cts = new CancellationTokenSource();
        _listenTask = Task.Run(() => ListenLoop(_cts.Token));
    }

    /// <summary>Stops the server and closes the connection.</summary>
    public void Stop()
    {
        _cts?.Cancel();
        try { _server?.Dispose(); } catch { }
        try { _reader?.Dispose(); } catch { }
        try { _writer?.Dispose(); } catch { }
    }

    /// <summary>
    /// Sends the tweak profile to the connected DLL. No-op if not connected yet.
    /// </summary>
    public void SendProfile(Tweaks tweaks)
    {
        if (_writer == null) return;
        var msg = new { cmd = "profile", profile = tweaks };
        var json = JsonSerializer.Serialize(msg, JsonOpts);
        try
        {
            _writer.WriteLine(json);
            _writer.Flush();
        }
        catch { /* connection lost — Disconnected event will fire from listener */ }
    }

    /// <summary>Sends a ping to keep the connection alive / check liveness.</summary>
    public void SendPing()
    {
        if (_writer == null) return;
        try
        {
            _writer.WriteLine("{\"cmd\":\"ping\"}");
            _writer.Flush();
        }
        catch { }
    }

    private async void ListenLoop(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            // Create a fresh server stream for each connection (supports reconnect).
            _server = new NamedPipeServerStream(PipeName,
                PipeDirection.InOut, 1,
                PipeTransmissionMode.Byte,
                PipeOptions.Asynchronous);

            try
            {
                await _server.WaitForConnectionAsync(ct);
            }
            catch (OperationCanceledException) { return; }
            catch (Exception ex)
            {
                LogReceived?.Invoke($"[IPC] Listen error: {ex.Message}");
                _server.Dispose();
                return;
            }

            _reader = new StreamReader(_server, new UTF8Encoding(false));
            _writer = new StreamWriter(_server, new UTF8Encoding(false)) { AutoFlush = true };
            LogReceived?.Invoke("[IPC] HookDll connected.");

            // Read loop for this connection
            try
            {
                string? line;
                while ((line = await _reader.ReadLineAsync(ct)) != null)
                {
                    HandleMessage(line);
                }
            }
            catch (OperationCanceledException) { return; }
            catch { /* connection dropped — fall through to disconnect */ }

            LogReceived?.Invoke("[IPC] HookDll disconnected.");
            Disconnected?.Invoke();
            try { _reader.Dispose(); _reader = null; } catch { }
            try { _writer.Dispose(); _writer = null; } catch { }
            try { _server.Dispose(); _server = null; } catch { }
        }
    }

    private void HandleMessage(string line)
    {
        try
        {
            using var doc = JsonDocument.Parse(line);
            if (!doc.RootElement.TryGetProperty("log", out var logVal))
            {
                if (doc.RootElement.TryGetProperty("telemetry", out var telVal) &&
                    doc.RootElement.TryGetProperty("value", out var valEl) &&
                    telVal.GetString() == "fps" && valEl.TryGetDouble(out var fps))
                {
                    TelemetryReceived?.Invoke("fps", fps);
                }
                else if (doc.RootElement.TryGetProperty("ack", out var ackVal) &&
                         ackVal.GetString() == "profile")
                {
                    ProfileAcknowledged?.Invoke();
                }
                return;
            }
            LogReceived?.Invoke(logVal.GetString() ?? string.Empty);
        }
        catch (JsonException)
        {
            // Non-JSON line — treat as plain log text
            LogReceived?.Invoke(line);
        }
    }

    public void Dispose()
    {
        Stop();
        _cts?.Dispose();
    }
}
