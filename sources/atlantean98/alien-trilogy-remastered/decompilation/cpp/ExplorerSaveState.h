#pragma once
// Save states (Options > Save anywhere, off by default; the campaign only): a snapshot of a level in play - the game's
// whole memory image plus what each part of the port keeps beside it - written to decompilation/user/saves/state<n>.sav.
// Loading reloads the level as normal and lays the snapshot over it. These helpers write the port's own containers with
// the co-op serializer (trivially copyable values, counted lists).
#include "ExplorerCoop.h"
#include <array>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace explorer_state {

constexpr unsigned Magic = 0x53535441;   // "ATSS"
constexpr unsigned Version = 1;
constexpr unsigned Slots = 3;
constexpr unsigned Limit = 1u << 20;   // the most entries any one list may hold

template <class K, class V>
void map(trilogy::coop::Writer& w, const std::map<K, V>& values) {
    w.pod(unsigned(values.size()));
    for (const auto& [key, value] : values) { w.pod(key); w.pod(value); }
}
template <class K, class V>
std::map<K, V> map(trilogy::coop::Reader& r) {
    const auto count = r.pod<unsigned>();
    if (count > Limit) throw std::runtime_error("Invalid save state");
    std::map<K, V> values;
    for (unsigned i = 0; i < count; ++i) { const auto key = r.pod<K>(); values[key] = r.pod<V>(); }
    return values;
}
template <class K>
void set(trilogy::coop::Writer& w, const std::set<K>& values) {
    w.pod(unsigned(values.size()));
    for (const auto& key : values) w.pod(key);
}
template <class K>
std::set<K> set(trilogy::coop::Reader& r) {
    const auto count = r.pod<unsigned>();
    if (count > Limit) throw std::runtime_error("Invalid save state");
    std::set<K> values;
    for (unsigned i = 0; i < count; ++i) values.insert(r.pod<K>());
    return values;
}
inline void bits(trilogy::coop::Writer& w, const std::vector<bool>& values) {
    std::vector<unsigned char> bytes(values.begin(), values.end());
    w.list(bytes);
}
inline std::vector<bool> bits(trilogy::coop::Reader& r) {
    const auto bytes = r.list<unsigned char>(Limit);
    return std::vector<bool>(bytes.begin(), bytes.end());
}
inline void text(trilogy::coop::Writer& w, const std::wstring& value) { w.list(std::vector<wchar_t>(value.begin(), value.end())); }
inline std::wstring text(trilogy::coop::Reader& r) { const auto chars = r.list<wchar_t>(65536); return {chars.begin(), chars.end()}; }

// The label of the state in a slot ("1.1.1 Entrance"), or empty when the slot holds none.
inline std::wstring label(const std::filesystem::path& file) {
    std::ifstream f(file, std::ios::binary);
    unsigned header[3]{};
    if (!f.read(reinterpret_cast<char*>(header), sizeof header) || header[0] != Magic || header[1] != Version || header[2] > (1u << 26)) return {};
    std::vector<unsigned char> blob(header[2]);
    if (!f.read(reinterpret_cast<char*>(blob.data()), blob.size())) return {};
    try { trilogy::coop::Reader r{blob}; r.text(); r.text(); r.pod<unsigned>(); return text(r); } catch (const std::exception&) { return {}; }
}

}   // namespace explorer_state
