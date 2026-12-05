"""Write languages/template.txt: every piece of English the game can show, as an empty language pack to translate.

  - the game's own text: each line drawn from decompilation/cpp (menus, notices, Survival, Extermination, co-op...)
  - the mission briefings, from your imported disc (GameData/PS1/CD/LANGUAGE/MISSIONU.TXT), as @mission blocks

Copy it to languages/<code>.txt, set @name and @code, and fill in each "= " line (lines left empty stay English).
See decompilation/cpp/ExplorerLanguage.h for the format. The template holds text from your own disc: keep it to
yourself, and share only your translations.

Usage: python tools/language_template.py
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "decompilation" / "cpp"
MISSIONS = ROOT / "GameData" / "PS1" / "CD" / "LANGUAGE" / "MISSIONU.TXT"
OUT = ROOT / "languages" / "template.txt"

LITERAL = re.compile(r'L"((?:[^"\\]|\\.)*)"')
# Statements whose text never reaches the screen (errors for the log, self-tests, paths, switches).
NOT_SHOWN = re.compile(r"require\(|runtime_error|check\(|Diagnostics::|throw |\.bmp|GameData|\.json|\.wav|\.sav|\.cfg|"
                       r"L\"--|GetCommandLineW|logic_error|invalid_argument|fs::path|filesystem::path|DXGI|bgfx",
                       re.IGNORECASE)


def unescape(text):
    return text.replace('\\"', '"').replace("\\'", "'").replace("\\n", "\n").replace("\\\\", "\\")


def escape(text):
    return text.replace("\n", "\\n")


def game_strings():
    found = {}
    if not SOURCE.is_dir():   # the released game has no source: take the English lines of a shipped pack
        for pack in sorted((ROOT / "languages").glob("*.txt")):
            if pack.name == "template.txt":
                continue
            lines = pack.read_text(encoding="utf-8").splitlines()
            for line, following in zip(lines, lines[1:]):
                if following.startswith("=") and line and not line.startswith(("=", "@", "//")):
                    found.setdefault(line.replace("\\n", "\n"), pack.name)
        return found
    files = sorted(SOURCE.glob("Explorer*.cpp")) + sorted(SOURCE.glob("Explorer*.h")) + [SOURCE / "LevelExplorer.cpp"]
    for path in files:
        if path.name in ("ExplorerCyrillic.h", "ExplorerLanguage.h"):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for statement in line.split(";"):
                if NOT_SHOWN.search(statement):
                    continue
                for match in LITERAL.finditer(statement):
                    text = unescape(match.group(1)).strip()
                    if text.endswith(":"):
                        text = text[:-1].strip()   # "Label: " + value: the label alone (values are found on their own)
                    if not re.search(r"[A-Za-z]{2}", text) or re.fullmatch(r"[A-Z0-9_]+\.[A-Z0-9]{2,4}", text):
                        continue
                    found.setdefault(text, f"{path.name}:{number}")
    return found


def briefings():
    if not MISSIONS.exists():
        return []
    blocks, block = [], None
    for raw in MISSIONS.read_text(encoding="latin-1").splitlines():
        line = raw.rstrip("\r")
        match = re.match(r"^(\d)\.(\d)\.(\d) (.*)$", line)
        if match and block is None:
            block = {"code": ".".join(match.groups()[:3]), "title": match.group(4).strip(), "lines": [], "stars": 0}
            continue
        if block is None:
            continue
        if line == "*":
            block["stars"] += 1
            if block["stars"] == 2:
                blocks.append(block)
                block = None
            continue
        if block["stars"] == 1:
            block["lines"].append(line)
    return blocks


def main():
    OUT.parent.mkdir(exist_ok=True)
    out = ["// Alien Trilogy: Remastered - language pack template (python tools/language_template.py).",
           "// Copy to languages/<code>.txt, set @name and @code, and translate each line after its '='.",
           "// # stands for a number. \\n is a line break. Leave a line empty to keep the English.",
           "@name Your language", "@code xx", ""]
    for text, where in game_strings().items():
        out += [f"// {where}", escape(text), "= ", ""]
    for block in briefings():
        out += [f"@mission {block['code']}", f"@title {block['title']}"] + block["lines"] + ["@end", ""]
    OUT.write_text("\n".join(out), encoding="utf-8")
    print(f"{OUT}: {len(game_strings())} lines of the game's own text, {len(briefings())} briefings")


if __name__ == "__main__":
    main()
