"""Shared by tools/build_<language>_pack.py: writes a language pack (decompilation/cpp/ExplorerLanguage.h) from a
language's tables - its interface lines, level and arena names, the numbered lines, the page titles, the patterns for the
per-level achievements and the briefings."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (section, level, the name the achievements use)
LEVELS = [("1", "1", "Entrance"), ("1", "2", "Outer Complex"), ("1", "3", "Recreation Rooms"), ("1", "4", "Medical Lab"),
          ("1", "5", "Garage"), ("1", "6", "Atmosphere Processor"), ("1", "7", "Atmosphere Basement"), ("1", "8", "Queen's Lair 1"),
          ("2", "1", "Living Quarters"), ("2", "2", "Canteen"), ("2", "3", "Meeting Tower"), ("2", "4", "Leadworks"),
          ("2", "5", "Mining and Smelting"), ("2", "6", "Furnace Controls"), ("2", "7", "Lead Mould"), ("2", "8", "Queen's Lair 2"),
          ("3", "1", "Tunnels"), ("3", "2", "Canyons and Catacombs"), ("3", "3", "Secrets"), ("3", "4", "Drop Lifts"),
          ("3", "5", "Egg Chambers"), ("3", "6", "Queen's Lair 3")]
DROPS = [("1", "1", "Ammunition Dump"), ("1", "2", "Ammunition Dump 2"), ("1", "3", "Ammunition Dump 3"), ("1", "4", "Security Catwalks"),
         ("2", "1", "Tunnels and Ducts 1"), ("2", "2", "Tunnels and Ducts 2"), ("3", "1", "Inorganics 1"), ("3", "2", "Inorganics 2")]
DIFFICULTY_NAMES = ["Acid Reign", "Raging Terror", "Xenomania"]

# The program's own level list (lower case as it has them) -> the names above.
PROGRAM_LEVELS = {
    "Pilots chambers 1": "Pilot's Chamber", "Pilots chambers 2": "Pilot's Chamber", "Pilots chambers 3": "Pilot's Chamber",
    "Pilots chambers 4": "Pilot's Chamber", "Pilots chambers 5": "Pilot's Chamber", "Inorganics": "Inorganics 1",
    "Drop lifts": "Drop Lifts", "Egg chambers": "Egg Chambers", "Canyons and catacombs": "Canyons and Catacombs",
    "Lead mould": "Lead Mould", "Furnace controls": "Furnace Controls", "Tunnels and ducts 1": "Tunnels and Ducts 1",
    "Tunnels and ducts 2": "Tunnels and Ducts 2", "Meeting tower": "Meeting Tower", "Living quarters": "Living Quarters",
    "Atmosphere basement": "Atmosphere Basement", "Security catwalks": "Security Catwalks", "Atmosphere processor": "Atmosphere Processor",
    "Ammunition dump 3": "Ammunition Dump 3", "Ammunition dump 2": "Ammunition Dump 2", "Ammunition dump": "Ammunition Dump",
    "Med. lab": "Medical Lab", "Recreation rooms": "Recreation Rooms", "Outer complex": "Outer Complex", "Queens lair": "Queen's Lair",
    "Queen's lair": "Queen's Lair", "Medical Laboratory": "Medical Lab", "Living Area": "Living Quarters", "Droplifts": "Drop Lifts",
    "Atmosphere Sub-Basement": "Atmosphere Basement", "Tunnels.": "Tunnels", "Ammunition Dump 1": "Ammunition Dump",
}


def write_pack(code, name, ui, levels, arenas, difficulties, counted, titles, briefings, complete, perfect, on_difficulty, drop,
               comment):
    """complete/perfect/on_difficulty/drop: format strings with {section}, {level}, {name} (and {difficulty})."""
    entries = dict(ui)
    names = dict(levels)
    for program, english in PROGRAM_LEVELS.items():
        if english in names:
            numbered = program[-1] if program[-1].isdigit() and "chambers" in program else ""
            names.setdefault(program, names[english] + (" " + numbered if numbered else ""))
    for english, translated in {**names, **arenas, **difficulties}.items():
        entries.setdefault(english, translated)
    for section, level, english in LEVELS:
        n = names[english]
        entries[f"Complete Section {section} Level {level}: {english}"] = complete.format(section=section, level=level, name=n)
        entries[f"Complete Section {section} Level {level} ({english}) with 100% kills, secrets and objectives"] = \
            perfect.format(section=section, level=level, name=n)
        for d in DIFFICULTY_NAMES:
            entries[f"Complete Section {section} Level {level} ({english}) on {d} difficulty"] = \
                on_difficulty.format(section=section, level=level, name=n, difficulty=difficulties[d])
    for section, number, english in DROPS:
        entries[f"Find and complete Section {section} Supply Drop {number}: {english}"] = drop.format(section=section, level=number, name=names[english])
    entries.update(titles)
    entries.update(counted)
    lines = [f"// Alien Trilogy: Remastered - {comment} language pack (written for this game; tools/build_{comment.lower()}_pack.py).",
             f"// Corrections welcome: edit this file, or the tables in tools/build_{comment.lower()}_pack.py.", f"@name {name}", f"@code {code}", ""]
    for english, translated in entries.items():
        if translated:
            lines += [english.replace("\n", "\\n"), "= " + translated.replace("\n", "\\n"), ""]
    for mission, (title, body) in briefings.items():
        lines += [f"@mission {mission}", f"@title {title}"] + body.split("\n") + ["@end", ""]
    out = ROOT / "languages" / f"{code}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"{out}: {len(entries)} lines, {len(briefings)} briefings")
