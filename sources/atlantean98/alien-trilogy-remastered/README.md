# Alien Trilogy: Atlantean98 Enhanced Version

A native Windows port of *Alien Trilogy* (Probe/Acclaim, 1996). The game's logic was recovered from the original
executable as C++, routine by routine, and runs on the PlayStation version's data from your own disc, with modern
rendering and controls and a set of new modes.

By **Atlantean / NobleElite**. Current version: **v0.9.6-beta**.

> **Not the official remaster.** Nightdive Studios and Atari have announced their own remaster of the game,
> [*Alien Trilogy: Definitive Edition*](https://www.pcgamer.com/games/fps/the-scariest-fps-of-the-90s-is-getting-a-modern-remaster-from-nightdive-studios/),
> for PC and consoles. This project is unrelated to it: an unofficial fan port, previously called *Alien Trilogy:
> Remastered*, now renamed **Alien Trilogy: Atlantean98 Enhanced Version** so the two aren't confused.
> The download and folder names below still say "Remastered" until the next release renames them.
>
> Thank you all for your help, I will continue to work on this with the fixes and additional game modes for this repo, but I may slow
> down development, and if Atari and/or Nightdive Studios would like me to take this repo down, I will do so.
>
> I am genuinely elated they are making an official remaster, we've all waited so long for this!! Thank you Atari and Nightdive Studios!
> You bet I'll be playing the Definitive Edition Day One.
>
> The link to the official Definitive Edition is here: https://www.gog.com/en/game/alien_trilogy_definitive_edition
> **Please go and wishlist and support the official game!**

## Coming next: v0.9.7-beta

[![Alien Trilogy: Atlantean98 Enhanced Version - what's coming in v0.9.7-beta](https://img.youtube.com/vi/yoZnDUhhbtQ/maxresdefault.jpg)](https://youtu.be/yoZnDUhhbtQ)

**Click on the image above to see some of the A/B fixes in action on YouTube!**

A major accuracy update, due next week. It was tested side by side against the original PlayStation game, reading its
live memory while playing, so the port now matches it far more closely:

- **Enemy AI rebuilt from the original's code.** Xenomorphs, dogs, warriors, Queens and the human enemies chase, flank
  and give up as they do on the PlayStation, at its speeds, and they see you and wake up in the same places.
- **Weapons.** The original's pistol fire rate, reload timing and shotgun knockback. Seismic charges and grenades no
  longer freeze in mid-air when thrown while moving sideways or backwards.
- **Falling damage** from high drops, the original's step-up onto ledges, and its **death animation and fade to black**,
  frame for frame.
- **Atmosphere Basement's organic walls** block your way until you blow them up, as in the original.
- Eggs, pickups, hazards, the facehugger latch, the Handler and ceiling aliens were checked against the original too.
- **A few of the smaller changes are not in this video.**

Watch the video above for the changes in action.

## Download and play

You don't need to build anything to play:

1. Download the latest `Alien_Trilogy_Remastered_v….zip` from the [Releases](../../releases) page and extract it.
2. Run `Alien Trilogy Remastered.exe`, select your own disc image's `.cue` file (PlayStation, NTSC-U / USA,
   SLUS-00007, dumped as BIN/CUE), and wait for the import.
3. Click **PLAY**.

The release's `README.md` covers the requirements, controls and
troubleshooting. No game files are included in the release or in this repository.

**On Linux or the Steam Deck?** There's no native Linux version yet (it's planned once the Windows version is
finished), but the Windows version runs well through Proton GE. The release's `README.md` has a *Playing on Linux*
section with the steps.

**Antivirus warning?** A few antivirus engines (4 of 66 on VirusTotal for v0.9.5-beta) flag the release with generic
heuristic labels such as "GenKryptik". It's a false positive. New programs that aren't code-signed often trip these,
especially ones that unpack files, as the launcher does from your disc. The rest report it clean, every release is built
from the source in this repository, and the detections have been reported to the vendors. Only download the game from
this repository's [Releases](../../releases) page.

To build it yourself instead, see [Getting started](#getting-started) below.

## A note from me

> I used AI to mostly help me build this, specifically Claude Opus 5.5 for the gameplay you see here. The native PC
> build was built using Codex GPT Sol 6.1 originally, but will have holes patched using Claude in the future. I also make
> no money from this, and I don't wish to make any money from this in the future; This is FOR the community, FROM the
> community. I've loved this game and franchise nearly as much as I love Tomb Raider, so this is a passion project
> purely! If you find an issue, please be respectful and allow me time to fix the issues!
>
> I will always be honest about any AI usage, but I will always keep creative control and auditing, whilst adding my own
> ideas of modernised add-ons like free-look, 60fps+, anti-aliasing, unique game modes, and more.
>
> You WILL be required to use your own copy of Alien Trilogy, and you are to provide your own game's assets. I will never
> distribute any game files, just the program itself, and the program will extract your own copy for play.
>
> Thank you all for playing, and I will be happy to update this in my free time.

### Balance is still being tuned

**Survival** and **Extermination** aren't completely balanced yet. If you play them, your feedback helps find the right
balance between the player and the enemies. For example: waves that felt too easy or too hard, enemies that hit too
hard or soak up too much damage, ammo or health that ran short or piled up, or a squad that's too strong or too weak.
Please share it on the [Issues](../../issues) page; there's a *Balance feedback* form.

## Reporting bugs and crashes

The game keeps a log of every session, so problems can be tracked down and fixed:

- Each run gets its own folder in `logs\` (in the release: `game\logs\`, or click **OPEN LOGS** in the launcher). It
  holds `session.log`, with the version, your system, what you played and any errors (minor ones too), and after a
  crash `crash.txt` with what went wrong and where.
- Sessions with a crash or an error are kept permanently; clean sessions are pruned to the newest 30.
- Your Windows user folder and user name are blanked out of these logs, so you can post them publicly. `crash.dmp` is
  optional to attach: it can contain folder paths.

Open a [bug report](../../issues/new/choose) and attach `session.log` (and `crash.txt` if there is one) from that run's
folder.

## Credits, AI Disclosure & Licensing

### Creative direction and original modes

**Atlantean / NobleElite** is the creator, creative director and game designer of this native C++ source port and of
everything it adds to the original game:

- the original game modes: **Survival**, **Queen's Revenge!** and the three-act **Extermination** campaign
- the custom AI behaviours, including the Extermination squad
- the split-screen implementation
- the level editor

*Alien Trilogy* itself was made by Probe Entertainment and published by Acclaim in 1996; the original game's credits
are shown in full in the in-game Credits screen.

### Forks, other ports and attribution

This project is open source under the MIT License (see [`LICENSE`](LICENSE)). You are welcome to fork the code, build
on it, or adapt the custom game modes for your own projects and ports. When you do:

- keep the copyright and license notices, as the MIT License requires, and
- please include visible credit to **Atlantean / NobleElite**, with a link back to this repository, in your project's
  README or credits (and in-game, where your project has a credits screen).

### AI assistance

AI tools (Claude and Codex) were used during development to help with reconstructing the C++ engine from the original
executable, debugging, and generating code. This was done under the creative direction, system design, testing and
gameplay tuning of Atlantean / NobleElite, who decided what was built, how the game should play, and what was kept.

### Maintenance and support

Post-beta updates are worked on in spare time, so please allow a few days to a week for a reply to bug reports or
feedback. Community forks and pull requests are welcome; see [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Before you start

**No game files are included.** You need your own copy of the PlayStation version (NTSC-U, *Alien Trilogy (USA)*) as
a CUE/BIN dump. The import step reads it and writes the game's data into `GameData/`, which is never committed.

## What's in it

- The full campaign, 46 maps across all three sections, including secret areas, original difficulty rules, saves and
  level passwords.
- DirectX 11, DirectX 12, Vulkan and software renderers, with resolution/FOV/MSAA/texture-filtering options and a
  photo mode.
- Keyboard, mouse and controller support (Xbox and PlayStation pads), with remapping and rumble.
- Level skip for the beta: Page Down / Page Up jump to the next / previous level in the story campaign (not in
  Survival, Extermination or co-op).
- **Survival**: endless waves in three arenas, plus *Queen's Revenge!* and Xeno Skull modifiers.
- **Extermination**: unlocks once you complete the main game (its final level, 3.9.1). Three levels with a
  three-strong squad of Alien Handlers who fight, can be downed and revived; recover the crew ID tags and clear every alien
  before extraction. Levels 1 and 2 each join two campaign maps into one.
- Online co-op for the full campaign and Survival (see `Co-op Readme.txt`), replays and achievements.

## Requirements

- Windows 10 or 11, x64
- CMake 3.20 or newer and Ninja
- A Clang toolchain that targets MinGW-w64 (for example [llvm-mingw](https://github.com/mstorsjo/llvm-mingw)); the
  bundled SDL3 is the MinGW build
- Git and an internet connection the first time you configure (CMake fetches bgfx's sources)
- Python 3 with Pillow (`pip install pillow`) for the import and level tools
- .NET Framework 4 (part of Windows) for the co-op connection helper, built automatically

## Getting started

Clone or extract the repository to a **short folder path**, such as `C:\src\Alien-Trilogy-Remastered`: the graphics
library the build downloads has very long file paths, and deep folders (Desktop, Downloads, OneDrive) can pass
Windows' path-length limit. Run these from the repository root.

1. Import your disc:

   ```
   python tools/import_pc_ps1.py --disc "D:\path\to\Alien Trilogy (USA).cue"
   ```

2. Build the generated levels (the Survival arenas and the Extermination levels):

   ```
   python tools/build_game_data.py
   ```

3. Configure and build:

   ```
   cmake -S decompilation/cpp -B decompilation/cpp/build -G Ninja -DCMAKE_CXX_COMPILER=clang++
   powershell -ExecutionPolicy Bypass -File tools/build_playable.ps1
   ```

4. Play with one of the launchers in the root folder: `Play DirectX 11.cmd`, `Play DirectX 12.cmd`, `Play Vulkan.cmd`
   or `Play Software.cmd`.

### Packaging a release

`python tools/package_release.py` builds the player package: the launcher, a stripped Release build, the importer
with a private Python, and the player README. It writes `Release/Alien_Trilogy_Remastered_v<version>/` and a zip of
it, and refuses to finish if any game data or local user path ends up inside. It needs a Release build first:

```
cmake -S decompilation/cpp -B decompilation/cpp/build-release -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++
cmake --build decompilation/cpp/build-release --target recovered_level_explorer
```

The version number lives in `decompilation/cpp/ExplorerVersion.h`.

## Testing

The game carries its own self-tests. Each runs headless and exits non-zero on failure (the reason is written to
`decompilation/reports/exploration-error.txt`):

```
decompilation/cpp/build/recovered_world_explorer.exe --menu-self-test
decompilation/cpp/build/recovered_world_explorer.exe --survival-self-test
decompilation/cpp/build/recovered_world_explorer.exe --isolation-self-test
```

`tools/check_playable.ps1` runs the wider playable suite. `recovered_checks.exe` (build it with
`cmake --build decompilation/cpp/build --target recovered_checks`) checks the
recovered routines themselves, and the `tools/check_*.py` scripts compare them against the original executable's
instructions (they need the DOS version's `TRILOGY.EXE` in `GameData/`; see `tools/setup_decompiler.py`).

## Layout

| Path | What it is |
| --- | --- |
| `decompilation/cpp/` | The game. The recovered original routines (`PlayerMovement.cpp`, `EnemyAI.cpp`, `LevelLoading.cpp` and so on) build into a library; `LevelExplorer.cpp` and the `Explorer*` files are the PC host around them (window, renderers, audio, HUD, menus, modes). |
| `decompilation/third_party/` | bgfx (GPU renderers) and SDL3 (controllers). |
| `tools/` | Build scripts, the disc importer, level builders (`build_extermination_decks.py`, `stitch_maps.py`), and checks. |
| `Xbox360/tools/` | The level reader/writer and Survival arena generators. They come from a side project, an Xbox 360 build (see below), and are shared with the PC version. |
| `DemoWork/` | The disc-image reader and movie decoder the importer uses (only these scripts are published). |
| `LevelEditor/` | A level editor (`Level Editor.bat`, or `Level Editor (2D).bat`). |

**About the Xbox 360 references:** anything in this repository that mentions the Xbox 360 refers to a side project,
an Xbox 360 homebrew build of the game that I worked on alongside the PC version. That build isn't part of this
repository and isn't released; only the level scripts the PC version shares with it are here (see
[`Xbox360/tools/README.md`](Xbox360/tools/README.md)).

## Contributing

Forks and pull requests are welcome; see [`CONTRIBUTING.md`](CONTRIBUTING.md) for the rules. In short:

- Source files use CRLF line endings.
- Keep the recovered routines faithful to the original. New behaviour belongs in the host (`Explorer*`, `LevelExplorer.cpp`)
  or in the mode code, not inside a recovered routine.
- Add or extend a self-test for what you change, and run the three self-tests above before opening a pull request.
- Never commit game data: anything read from the disc, the `GameData/` folder, or files generated from them.
- Forks and ports keep the copyright notices and credit Atlantean / NobleElite with a link back here.

## License

The project's code is under the MIT License (see `LICENSE`), copyright Atlantean / NobleElite. The license covers the
project's own code only: it grants no rights to *Alien Trilogy*'s game data, which is not included. Third-party
libraries in `decompilation/third_party` keep their own licenses.

## Legal

*Alien Trilogy* and the *Alien* franchise belong to their respective owners. This project contains no game assets and
needs a legally owned copy of the game to run.
