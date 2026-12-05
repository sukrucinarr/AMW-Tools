#pragma once

#include <string>

namespace hookdll {

/// Tweak profile received from the Launcher via IPC. Mirrors Launcher/Models/Tweaks.cs.
/// Fields are kept simple (POD) so they can be parsed from JSON by hand without a
/// JSON library dependency (Phase 2 — YAGNI: only the fields we actually use).
struct Tweaks {
    int renderScaleMode = 0;   // 0=Off, 1=Scale, 2=Custom
    double renderScale = 0.75;
    int customWidth = 1280;
    int customHeight = 720;
    int fpsCap = 0;
    bool simplifyVertexShaders = false;
    bool simplifyPixelShaders = false;
    bool skipComputeShaders = false;
    double lodBias = 0.0;
    bool disableTessellation = false;
    bool disablePostProcessing = false;
    int maxTextureMipLevel = 0;
    bool disableGeometryShader = false;
    bool msaaOff = false;
    bool skipSmallDraws = false;
    int skipSmallDrawThreshold = 256;
};

/// IPC client. Connects to the Launcher's named pipe, receives the tweak profile,
/// and sends back log/telemetry lines. Mirrors Launcher/Services/IpcServer.cs.
///
/// Protocol (line-based JSON, see IpcServer.cs):
///   Launcher → DLL:  {"cmd":"profile","profile":{...}}
///   Launcher → DLL:  {"cmd":"ping"}
///   DLL → Launcher:  {"log":"message"}
///   DLL → Launcher:  {"ack":"profile"}
class IpcClient {
public:
    /// Connects to the Launcher pipe. Blocks up to timeoutMs.
    /// Returns true on success. Safe to call from DllMain (separate thread).
    static bool Connect(int timeoutMs = 5000);

    /// Disconnects and closes the pipe.
    static void Disconnect();

    /// Returns true if currently connected.
    static bool IsConnected();

    /// Blocks until a profile message is received, or returns false on timeout/disconnect.
    /// The received tweaks are stored in `out`.
    static bool WaitForProfile(Tweaks& out, int timeoutMs = 10000);

    /// Sends a log line to the Launcher. No-op if not connected.
    static void SendLog(const std::string& message);

    /// Sends an acknowledgment that the profile was applied.
    static void SendAck(const std::string& what);

    /// Sends a telemetry value (e.g. FPS).
    static void SendTelemetry(const std::string& name, double value);
};

}  // namespace hookdll

#define IPC_LOG(msg) hookdll::IpcClient::SendLog(msg)
