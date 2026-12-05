"""Import the full NTSC-U PlayStation disc into GameData/PS1 for the PC build."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import statistics
import struct
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
DISC_TOOLS = ROOT / "DemoWork"
sys.dont_write_bytecode = True
sys.path.insert(0, str(DISC_TOOLS))
from importer import EXECUTABLE_SHA256, music
from disc_input import Disc
import mdec


def movie_directory(disc):
    """Read STR directory entries while leaving their Mode 2 sectors intact."""
    record = disc.read(16, 2048)[156:190]
    directory = disc.read(int.from_bytes(record[2:6], "little"),
                          int.from_bytes(record[10:14], "little"))
    offset = 0
    while offset < len(directory):
        length = directory[offset]
        if not length:
            offset = (offset // 2048 + 1) * 2048
            continue
        entry = directory[offset:offset + length]
        if len(entry) >= 36 and entry[25] & 2 and entry[33:33 + entry[32]] == b"STR":
            disc.scan(int.from_bytes(entry[2:6], "little"),
                      int.from_bytes(entry[10:14], "little"), "STR/")
            return [row for row in disc.entries if row[0].startswith("STR/") and row[0].endswith(".STR")]
        offset += length
    raise ValueError("PS1 movie directory missing")


def store_movie(disc, entry, out):
    """A movie kept as the disc has it (its raw 2352-byte sectors, picture and sound together): the game decodes and plays
    it itself, so the import needs nothing installed. The report reads the frame size, frame count and rate from the
    video sectors' headers."""
    path, sector, size = entry
    name = Path(path).stem
    data = b"".join(disc.sector(disc.data, sector + i) for i in range((size + 2047) // 2048))
    if not data or len(data) % 2352:
        raise ValueError("Incomplete movie on the disc: " + name)
    (out / (name + ".STR")).write_bytes(data)
    frame_starts, audio_start, width, height = [], None, 0, 0
    sector_count = len(data) // 2352
    for index in range(sector_count):
        offset = index * 2352
        if data[offset + 18] & 4:
            if audio_start is None:
                audio_start = index
        elif data[offset + 24:offset + 28] == bytes.fromhex("60 01 01 80") and struct.unpack_from("<H", data, offset + 28)[0] == 0:
            frame_starts.append(index)
            if not width:
                width, height = struct.unpack_from("<HH", data, offset + 40)
    if not frame_starts or not width:
        raise ValueError("No video in movie: " + name)
    cadence = round(statistics.median(b - a for a, b in zip(frame_starts, frame_starts[1:]))) if len(frame_starts) > 1 else 10
    divisor = math.gcd(150, cadence)
    return {
        "name": name, "source": entry, "raw_sha256": hashlib.sha256(data).hexdigest(),
        "width": width, "height": height, "fps": f"{150 // divisor}/{cadence // divisor}", "frames": len(frame_starts),
        "playback_seconds": sector_count / 150, "audio_start_sector": audio_start,
    }


def install(image, root):
    game_data = Path(root).resolve() / "GameData"
    if game_data.is_symlink() or game_data.is_junction():
        raise ValueError("GameData must be a real directory")
    game_data.mkdir(parents=True, exist_ok=True)
    target = game_data / "PS1"
    if target.is_symlink() or target.is_junction():
        raise ValueError("GameData/PS1 must be a real directory")
    expected = json.loads((DISC_TOOLS / "supported_files.json").read_text())
    disc = Disc(image, DISC_TOOLS / "third_party/libchdr-build/libchdr.dll")
    try:
        executable = disc.file("SLUS_000.07")
        if hashlib.sha256(executable).hexdigest() != EXECUTABLE_SHA256:
            raise ValueError("Use the supported NTSC-U Alien Trilogy PS1 disc (SLUS-00007)")
        missions = disc.file("LANGUAGE/MISSIONU.TXT").decode("ascii")
        codes = [code.replace(".", "") for code in re.findall(r"^(\d\.\d\.\d) ", missions, re.M)]
        if len(codes) != 35:
            raise ValueError("Unexpected campaign table")
        tracks = struct.unpack_from("<35H", executable, 0x63974)
        sound_ids = struct.unpack_from("<35H", executable, 0x6392c)
        banks = []
        for index in sound_ids:
            pointer = struct.unpack_from("<I", executable, 0x5adf8 + index * 36)[0]
            offset = pointer - 0x80010000 + 2048
            end = executable.index(0, offset)
            banks.append(executable[offset:end].decode("ascii").lstrip("\\").split(";")[0].replace("\\", "/"))
        available = {track["track"]: track for track in disc.tracks if track["mode"] == "AUDIO"}
        needed = {2, *tracks}
        if not needed <= available.keys():
            raise ValueError("The disc image is missing CD audio tracks")
        movies = movie_directory(disc)
        if len(movies) != 15:
            raise ValueError("Unexpected number of PS1 movies")
        with tempfile.TemporaryDirectory(prefix=".ps1-import-", dir=game_data) as directory:
            stage = Path(directory) / "PS1"
            cd = stage / "CD"
            for name, descriptor in expected.items():
                data = disc.file(name)
                if len(data) != descriptor["size"] or hashlib.sha256(data).hexdigest() != descriptor["sha256"]:
                    raise ValueError("Disc file failed verification: " + name)
                path = cd / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            (stage / "level_music.txt").write_text("".join(f"{code} {track}\n" for code, track in zip(codes, tracks)))
            (stage / "level_sfx.txt").write_text("".join(f"{code} {bank}\n" for code, bank in zip(codes, banks)))
            for name in ("Decoded", "Music", "Movies"):
                (stage / name).mkdir()
            for name in ("COLONY", "PRISHOLD", "BONESHIP", "BACKDROP"):
                (stage / "Decoded" / (name + ".rgba")).write_bytes(mdec.decode((cd / "GFX" / (name + ".BS")).read_bytes()))
            for number in sorted(needed):
                print(f"Extracting CD audio track {number}", flush=True)
                music(disc, available[number], stage / "Music" / f"track{number:02}.wav")
            movie_report = []
            for entry in movies:
                print("Copying movie " + entry[0], flush=True)
                movie_report.append(store_movie(disc, entry, stage / "Movies"))
            (stage / "import.json").write_text(json.dumps({
                "disc_sha256": EXECUTABLE_SHA256, "disc_files": len(expected),
                "campaign_missions": len(codes), "tracks": sorted(needed), "movies": movie_report
            }, indent=2))
            backup = None
            if target.exists():
                backup = game_data / ("PS1.previous-" + uuid.uuid4().hex)
                target.rename(backup)
            try:
                stage.rename(target)
            except OSError:
                if backup:
                    backup.rename(target)
                raise
            print(f"Full PS1 import ready in {target}")
            if backup:
                shutil.rmtree(backup, ignore_errors=True)
    finally:
        disc.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disc", required=True, type=Path)
    parser.add_argument("--output", default=ROOT, type=Path)
    args = parser.parse_args()
    install(args.disc, args.output)
