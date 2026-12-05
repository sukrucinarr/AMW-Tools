#pragma once

#include <string>

namespace hookdll {

/// Simple file logger. Writes to %AppData%\GameLagReducer\hook.log.
/// Thread-safe via a mutex. Used for debugging injection and hook attachment.
class Logger {
public:
    static Logger& Instance();

    /// Logs a message with a timestamp prefix.
    void Log(const std::string& message);

    /// Logs a message with a hex pointer value (useful for hook addresses).
    void LogHex(const std::string& label, void* ptr);

private:
    Logger();
    std::string GetLogPath() const;
};

}  // namespace hookdll

/// Convenience macro for logging.
#define HOOK_LOG(msg) hookdll::Logger::Instance().Log(msg)
#define HOOK_LOG_HEX(label, ptr) hookdll::Logger::Instance().LogHex(label, ptr)
