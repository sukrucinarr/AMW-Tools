#pragma once
// Language packs (Options > Language): plain UTF-8 text files in languages/ beside the game, one per language, that
// translate what the game shows. English is built in; anything a pack leaves out stays English. Translation happens
// where text is drawn (ExplorerFont), so the game itself keeps working in English underneath.
//
// A pack:
//   @name Русский              the name shown in Options
//   @code ru                   short code saved in the settings
//   Door activated             an English line exactly as the game shows it...
//   = Дверь открыта            ...and its translation on the next line (\n for a line break)
//   NEXT WAVE IN #             # stands for a number, filled in from the English
//   = СЛЕДУЮЩАЯ ВОЛНА ЧЕРЕЗ #
//   @mission 1.1.1             a mission briefing: its title, then its lines as MISSIONU.TXT lays them out
//   @title Вход                (&0 and &1 switch the briefing's two colours), up to @end
//   &0...
//   @end
// Lines starting with // are comments.
//
// Labels made of parts are found piece by piece: "> Sound Effects: 100%" finds "Sound Effects", a lone "Back" is
// found as is, "THE QUEEN IS DEAD" also matches a pack's "The Queen is dead" (and comes out in capitals).
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

class ExplorerLanguage {
public:
    struct Pack { std::wstring code, name; std::filesystem::path file; };
    struct Mission { std::wstring title; std::vector<std::wstring> lines; };

    static ExplorerLanguage& current() { static ExplorerLanguage language; return language; }

    // The packs in <root>/languages (English first, always there).
    void scan(const std::filesystem::path& root) {
        found.assign(1, Pack{L"en", L"English", {}});
        std::error_code error;
        const auto folder = root / "languages";
        if (!std::filesystem::is_directory(folder, error)) return;
        std::vector<Pack> packs;
        for (auto& entry : std::filesystem::directory_iterator(folder, error)) {
            if (entry.path().extension() != ".txt" || entry.path().filename() == "template.txt") continue;   // the blank template is not a language
            Pack pack{entry.path().stem().wstring(), entry.path().stem().wstring(), entry.path()};
            std::ifstream in(entry.path(), std::ios::binary);
            std::string line;
            for (int i = 0; i < 40 && std::getline(in, line); ++i) {
                const auto text = trim(utf8(line));
                if (text.rfind(L"@name ", 0) == 0) pack.name = trim(text.substr(6));
                else if (text.rfind(L"@code ", 0) == 0) pack.code = trim(text.substr(6));
            }
            if (pack.code != L"en") packs.push_back(pack);
        }
        std::sort(packs.begin(), packs.end(), [](auto& a, auto& b) { return a.name < b.name; });
        found.insert(found.end(), packs.begin(), packs.end());
    }
    const std::vector<Pack>& packs() const { return found; }
    const std::wstring& code() const { return selected; }
    const std::wstring& name() const {
        for (auto& pack : found) if (pack.code == selected) return pack.name;
        return found.front().name;
    }
    bool english() const { return table.empty() && missions.empty(); }

    // Switch language (an unknown code, or "en", is English).
    void select(const std::wstring& code) {
        table.clear(); upper.clear(); missions.clear(); cache.clear(); selected = L"en";
        if (wchar_t* file = _wgetenv(L"TRILOGY_LANGUAGE_MISSING"); file && *file) missingFile = file;   // development: log untranslated text
        auto pack = std::find_if(found.begin(), found.end(), [&](auto& p) { return p.code == code; });
        if (pack == found.end() || pack->file.empty()) return;
        selected = pack->code;
        std::ifstream in(pack->file, std::ios::binary);
        std::string raw;
        std::wstring key;
        Mission* mission = nullptr;
        while (std::getline(in, raw)) {
            auto line = utf8(raw);
            if (!line.empty() && line.back() == L'\r') line.pop_back();
            if (line.size() >= 1 && line[0] == 0xfeff) line.erase(0, 1);
            if (mission) {   // a briefing, up to @end
                if (trim(line) == L"@end") { mission = nullptr; continue; }
                if (line.rfind(L"@title ", 0) == 0) { mission->title = trim(line.substr(7)); continue; }
                mission->lines.push_back(line);
                continue;
            }
            const auto text = trim(line);
            if (text.empty() || text.rfind(L"//", 0) == 0) continue;
            if (text.rfind(L"@mission ", 0) == 0) { mission = &missions[trim(text.substr(9))]; key.clear(); continue; }
            if (text[0] == L'@') continue;
            if (text[0] == L'=') {
                if (key.empty()) continue;
                auto value = unescape(trim(text.substr(1)));
                if (!value.empty()) { table[key] = value; upper[caps(key)] = value; }
                key.clear();
                continue;
            }
            key = unescape(text);
        }
    }

    const Mission* mission(const std::wstring& code) const {
        auto it = missions.find(code);
        return it == missions.end() ? nullptr : &it->second;
    }

    // The text as the selected language shows it (itself when there is no translation).
    std::wstring translate(const std::wstring& text) const {
        if (table.empty() || text.empty()) return text;
        if (auto it = cache.find(text); it != cache.end()) return it->second;
        auto result = find(text, 0);
        if (cache.size() > 4096) cache.clear();
        cache.emplace(text, result);
        return result;
    }

    // Development: every string shown that has no translation goes to this file (one per line, numbers as #).
    void recordMissing(const std::filesystem::path& file) { missingFile = file; }

    static std::wstring utf8(const std::string& text) {
        if (text.empty()) return {};
        const int length = MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0);
        std::wstring out(length, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), out.data(), length);
        return out;
    }

private:
    std::vector<Pack> found{Pack{L"en", L"English", {}}};
    std::wstring selected = L"en";
    std::unordered_map<std::wstring, std::wstring> table, upper;
    std::map<std::wstring, Mission> missions;
    mutable std::unordered_map<std::wstring, std::wstring> cache;
    std::filesystem::path missingFile;

    static std::wstring trim(const std::wstring& s) {
        const auto a = s.find_first_not_of(L" \t\r\n"), b = s.find_last_not_of(L" \t\r\n");
        return a == std::wstring::npos ? std::wstring() : s.substr(a, b - a + 1);
    }
    static std::wstring unescape(const std::wstring& s) {
        std::wstring out;
        for (size_t i = 0; i < s.size(); ++i) {
            if (s[i] == L'\\' && i + 1 < s.size() && s[i + 1] == L'n') { out += L'\n'; ++i; }
            else out += s[i];
        }
        return out;
    }
    static wchar_t capital(wchar_t c) {
        if (c >= L'a' && c <= L'z') return wchar_t(c - 32);
        if (c >= 0x430 && c <= 0x44f) return wchar_t(c - 32);
        if (c >= 0x450 && c <= 0x45f) return wchar_t(c - 80);
        return c;
    }
    static std::wstring caps(std::wstring s) { for (auto& c : s) c = capital(c); return s; }
    static bool letter(wchar_t c) { return (c >= L'A' && c <= L'Z') || (c >= L'a' && c <= L'z') || (c >= 0x400 && c <= 0x4ff); }
    static bool allCaps(const std::wstring& s) {
        bool any = false;
        for (auto c : s) { if (c >= L'a' && c <= L'z') return false; any |= c >= L'A' && c <= L'Z'; }
        return any;
    }

    // Exact, then with numbers as #, then in capitals.
    bool whole(const std::wstring& text, std::wstring& out) const {
        if (auto it = table.find(text); it != table.end()) { out = it->second; return true; }
        std::wstring key;
        std::vector<std::wstring> numbers;
        for (size_t i = 0; i < text.size();) {
            if (iswdigit(text[i])) {
                size_t j = i;
                while (j < text.size() && (iswdigit(text[j]) || (text[j] == L'.' && j + 1 < text.size() && iswdigit(text[j + 1])))) ++j;
                numbers.push_back(text.substr(i, j - i));
                key += L'#';
                i = j;
            } else key += text[i++];
        }
        auto fill = [&](std::wstring value) {
            size_t n = 0;
            for (size_t at = 0; (at = value.find(L'#', at)) != std::wstring::npos && n < numbers.size();) {
                value.replace(at, 1, numbers[n]);
                at += numbers[n++].size();
            }
            return value;
        };
        if (!numbers.empty()) if (auto it = table.find(key); it != table.end()) { out = fill(it->second); return true; }
        if (allCaps(text)) {
            if (auto it = upper.find(text); it != upper.end()) { out = caps(it->second); return true; }
            if (!numbers.empty()) if (auto it = upper.find(caps(key)); it != upper.end()) { out = caps(fill(it->second)); return true; }
        }
        return false;
    }

    std::wstring find(const std::wstring& text, int depth) const {
        std::wstring out;
        if (whole(text, out)) return out;
        if (depth > 4) return text;
        // Several lines: each on its own.
        if (text.find(L'\n') != std::wstring::npos) {
            std::wstring result;
            size_t from = 0;
            while (true) {
                const auto to = text.find(L'\n', from);
                result += find(text.substr(from, to == std::wstring::npos ? std::wstring::npos : to - from), depth + 1);
                if (to == std::wstring::npos) break;
                result += L'\n';
                from = to + 1;
            }
            return result;
        }
        // Decoration round the words (a selection marker, a trailing mark): the words alone.
        size_t a = 0, b = text.size();
        while (a < b && !letter(text[a]) && !iswdigit(text[a])) ++a;
        while (b > a && !letter(text[b - 1]) && !iswdigit(text[b - 1])) --b;
        if (a > 0 && whole(text.substr(a), out)) return text.substr(0, a) + out;   // a marker in front only ("> Back!")
        if (a > 0 || b < text.size()) {
            const auto core = text.substr(a, b - a);
            if (whole(core, out)) return text.substr(0, a) + out + text.substr(b);
        }
        // "Label: value", "Name - detail": each part.
        for (const wchar_t* separator : {L": ", L" - ", L"  "}) {
            const auto at = text.find(separator);
            if (at == std::wstring::npos) continue;
            const size_t length = wcslen(separator);
            const auto left = find(text.substr(0, at), depth + 1), right = find(text.substr(at + length), depth + 1);
            if (left != text.substr(0, at) || right != text.substr(at + length)) return left + separator + right;
        }
        const bool translated = std::any_of(text.begin(), text.end(), [](wchar_t c) { return c >= 0x400 && c <= 0x4ff; });
        if (!missingFile.empty() && !translated && letter(text.empty() ? L' ' : text[std::min(a, text.size() - 1)])) {
            std::wstring key;
            for (auto c : text) key += iswdigit(c) ? L'#' : c;
            static std::map<std::wstring, bool> written;
            if (!written[key]) {
                written[key] = true;
                std::ofstream file(missingFile, std::ios::app | std::ios::binary);
                const int length = WideCharToMultiByte(CP_UTF8, 0, key.data(), int(key.size()), nullptr, 0, nullptr, nullptr);
                std::string bytes(length, '\0');
                WideCharToMultiByte(CP_UTF8, 0, key.data(), int(key.size()), bytes.data(), length, nullptr, nullptr);
                file << bytes << "\n";
            }
        }
        return text;
    }
};
