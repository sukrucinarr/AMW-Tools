#include "logger.h"

#include <windows.h>
#include <shlobj.h>
#include <mutex>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <chrono>
#include <ctime>

namespace hookdll {

Logger& Logger::Instance() {
    static Logger instance;
    return instance;
}

Logger::Logger() = default;

std::string Logger::GetLogPath() const {
    char appData[MAX_PATH] = {0};
    if (SUCCEEDED(SHGetFolderPathA(nullptr, CSIDL_APPDATA, nullptr, 0, appData))) {
        std::string dir = std::string(appData) + "\\GameLagReducer";
        CreateDirectoryA(dir.c_str(), nullptr);
        return dir + "\\hook.log";
    }
    return "hook.log";
}

void Logger::Log(const std::string& message) {
    static std::mutex mtx;
    std::lock_guard<std::mutex> lock(mtx);

    auto now = std::chrono::system_clock::now();
    auto t = std::chrono::system_clock::to_time_t(now);
    std::tm tm{};
    localtime_s(&tm, &t);

    std::ostringstream ss;
    ss << std::put_time(&tm, "%H:%M:%S") << " [" << GetCurrentProcessId() << "] " << message << "\n";

    std::ofstream f(GetLogPath(), std::ios::app);
    if (f) f << ss.str();
}

void Logger::LogHex(const std::string& label, void* ptr) {
    std::ostringstream ss;
    ss << label << " = 0x" << std::hex << reinterpret_cast<uintptr_t>(ptr);
    Log(ss.str());
}

}  // namespace hookdll
