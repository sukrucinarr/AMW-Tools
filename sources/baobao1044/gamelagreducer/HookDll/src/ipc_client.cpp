#include "ipc_client.h"
#include "logger.h"

#include <windows.h>
#include <string>
#include <thread>
#include <mutex>
#include <atomic>

namespace hookdll {

// Pipe name must match Launcher/Services/IpcServer.cs
static const char* kPipeName = "\\\\.\\pipe\\GameLagReducer_IPC";

static HANDLE g_pipe = nullptr;
static std::mutex g_writeMtx;
static std::atomic<bool> g_connected{false};

// Minimal hand-rolled JSON value extractor. Avoids pulling a JSON library.
// Looks for `"key":value` and returns the value substring. Returns empty if not found.
static std::string ExtractValue(const std::string& json, const std::string& key) {
    std::string needle = "\"" + key + "\":";
    auto pos = json.find(needle);
    if (pos == std::string::npos) return "";
    pos += needle.size();
    // skip whitespace
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t')) pos++;
    if (pos >= json.size()) return "";
    // string value
    if (json[pos] == '"') {
        auto end = json.find('"', pos + 1);
        return end == std::string::npos ? "" : json.substr(pos + 1, end - pos - 1);
    }
    // number/bool/null — read until comma or closing brace
    auto end = pos;
    while (end < json.size() && json[end] != ',' && json[end] != '}' && json[end] != ']') end++;
    return json.substr(pos, end - pos);
}

static bool WriteLine(const std::string& line) {
    if (!g_connected || g_pipe == nullptr) return false;
    std::lock_guard<std::mutex> lock(g_writeMtx);
    std::string buf = line + "\n";
    DWORD written = 0;
    return WriteFile(g_pipe, buf.c_str(), (DWORD)buf.size(), &written, nullptr) && written == buf.size();
}

static bool ReadLine(std::string& out) {
    if (!g_connected || g_pipe == nullptr) return false;
    out.clear();
    char c;
    DWORD read = 0;
    while (ReadFile(g_pipe, &c, 1, &read, nullptr) && read == 1) {
        if (c == '\n') return true;
        if (c != '\r') out.push_back(c);
    }
    return false;
}

bool IpcClient::Connect(int timeoutMs) {
    if (g_connected) return true;
    // Try connecting in a loop — the Launcher creates the pipe server before injecting,
    // but there may be a brief race. Retry for up to timeoutMs.
    int slept = 0;
    while (slept < timeoutMs) {
        g_pipe = CreateFileA(kPipeName, GENERIC_READ | GENERIC_WRITE,
            0, nullptr, OPEN_EXISTING, 0, nullptr);
        if (g_pipe != INVALID_HANDLE_VALUE) {
            g_connected = true;
            HOOK_LOG("IPC: connected to Launcher pipe.");
            return true;
        }
        // ERROR_PIPE_BUSY means server is busy — wait. Other errors mean not ready yet.
        Sleep(50);
        slept += 50;
    }
    HOOK_LOG("IPC: failed to connect to Launcher pipe (timeout).");
    return false;
}

void IpcClient::Disconnect() {
    g_connected = false;
    if (g_pipe && g_pipe != INVALID_HANDLE_VALUE) {
        CloseHandle(g_pipe);
    }
    g_pipe = nullptr;
}

bool IpcClient::IsConnected() {
    return g_connected;
}

bool IpcClient::WaitForProfile(Tweaks& out, int timeoutMs) {
    if (!g_connected) return false;
    // Read lines until we get a profile command or timeout.
    // We do a simple blocking read with a watchdog thread.
    std::atomic<bool> gotProfile{false};
    std::atomic<bool> timedOut{false};
    std::string receivedProfile;

    std::thread watchdog([&] {
        Sleep(timeoutMs);
        timedOut = true;
        // Cancel pending read by disconnecting — harsh but effective for a watchdog.
        // The read thread will get a short read and exit.
        if (!gotProfile) {
            HOOK_LOG("IPC: WaitForProfile timed out.");
            CancelIo(g_pipe);
        }
    });
    watchdog.detach();

    std::string line;
    while (!timedOut && ReadLine(line)) {
        // Look for "cmd":"profile"
        if (line.find("\"cmd\":\"profile\"") != std::string::npos) {
            // Extract the profile object — find "profile":{ ... }
            auto p = line.find("\"profile\":{");
            if (p != std::string::npos) {
                // Find matching closing brace
                int depth = 0;
                size_t start = line.find('{', p + 10);
                size_t end = start;
                for (; end < line.size(); end++) {
                    if (line[end] == '{') depth++;
                    else if (line[end] == '}') { depth--; if (depth == 0) { end++; break; } }
                }
                receivedProfile = line.substr(start, end - start);
            } else {
                receivedProfile = "{}";
            }
            gotProfile = true;
            break;
        }
        // Ignore ping and other commands for now
    }

    if (!gotProfile) return false;

    // Parse the profile fields by hand (minimal — only the ones we use)
    out.renderScaleMode = std::atoi(ExtractValue(receivedProfile, "renderScaleMode").c_str());
    out.renderScale = std::atof(ExtractValue(receivedProfile, "renderScale").c_str());
    out.customWidth = std::atoi(ExtractValue(receivedProfile, "customWidth").c_str());
    out.customHeight = std::atoi(ExtractValue(receivedProfile, "customHeight").c_str());
    out.fpsCap = std::atoi(ExtractValue(receivedProfile, "fpsCap").c_str());
    out.simplifyVertexShaders = ExtractValue(receivedProfile, "simplifyVertexShaders") == "true";
    out.simplifyPixelShaders = ExtractValue(receivedProfile, "simplifyPixelShaders") == "true";
    out.skipComputeShaders = ExtractValue(receivedProfile, "skipComputeShaders") == "true";
    out.lodBias = std::atof(ExtractValue(receivedProfile, "lodBias").c_str());
    out.disableTessellation = ExtractValue(receivedProfile, "disableTessellation") == "true";
    out.disablePostProcessing = ExtractValue(receivedProfile, "disablePostProcessing") == "true";
    out.maxTextureMipLevel = std::atoi(ExtractValue(receivedProfile, "maxTextureMipLevel").c_str());
    out.disableGeometryShader = ExtractValue(receivedProfile, "disableGeometryShader") == "true";
    out.msaaOff = ExtractValue(receivedProfile, "msaaOff") == "true";
    out.skipSmallDraws = ExtractValue(receivedProfile, "skipSmallDraws") == "true";
    out.skipSmallDrawThreshold = std::atoi(ExtractValue(receivedProfile, "skipSmallDrawThreshold").c_str());

    HOOK_LOG("IPC: received profile (fpsCap=" + std::to_string(out.fpsCap) +
             ", renderScale=" + std::to_string(out.renderScale) + ")");
    return true;
}

void IpcClient::SendLog(const std::string& message) {
    // Escape quotes in the message
    std::string escaped;
    escaped.reserve(message.size() + 8);
    for (char c : message) {
        if (c == '"' || c == '\\') escaped.push_back('\\');
        escaped.push_back(c);
    }
    WriteLine("{\"log\":\"" + escaped + "\"}");
}

void IpcClient::SendAck(const std::string& what) {
    WriteLine("{\"ack\":\"" + what + "\"}");
}

void IpcClient::SendTelemetry(const std::string& name, double value) {
    WriteLine("{\"telemetry\":\"" + name + "\",\"value\":" + std::to_string(value) + "}");
}

}  // namespace hookdll
