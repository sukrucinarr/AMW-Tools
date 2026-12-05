# Robotech: Battlecry — native port

A native port of Vicious Cycle's 2002 Xbox game *Robotech: Battlecry* — not an emulator. The original
Xbox executable is statically recompiled into C with [xboxrecomp](https://github.com/sp00nznet/xboxrecomp)
and linked against a runtime that stands in for the Xbox kernel, its GPU, its sound and its controllers.

Where it is going:

- **Windows, Xbox Series, Linux and Mac.** Direct3D 11 first, for Windows and Xbox Series; Vulkan after,
  for Linux and Mac.
- **The game brought up to date**: higher resolutions, widescreen, frame rate, and DLSS.
- **New to it**: multiplayer and mods.

**This repository contains no game data and none of the game's machine code.** What is not decompiled yet
runs as recompiled C, which is generated on your machine from your own copy of the game (the build reads
it and never changes it) and is not committed. What the repository holds of the game is its decompiled C,
written by hand (`src/game/`) and by the decompiler (`src/decompiled/`: `tools/decompile.py` generates it,
and it is committed), and the names of `symbols/symbols.txt`.

## Status

- [x] XBE analysis: title TM-002 (NTSC, linked 2002-08-05), XDK 4721 (XAPILIB, XBOXKRNL, LIBCMT, D3D8 not
      LTCG, DSOUND), Bink 1; 115 kernel imports, all of them covered by the runtime
- [x] The whole executable recompiled into C: 6,590 functions, 5,203 of them the game and its engine
      (Vicious Cycle's own, `vc*` engine classes and `gc*` game classes, no RTTI), the rest the XDK's D3D8,
      DirectSound and peripheral libraries and Bink
- [x] Native build with MSVC (x64)
- [x] The XDK library code named: XbSymbolDatabase finds the entry points (all 77 Direct3D ones the game
      calls, DirectSound, XAPI; `symbols/xdk_symbols.json`), and matching the XBE against the XDK's own
      `.lib` files names the rest that did not change from 4721 to 5849 (`symbols/lib_matches.json`,
      with the libraries' variables); the engine's 35 object classes and their callbacks come from the
      descriptors the game registers (`symbols/classes.json`); the game's own object system (families
      of types, handles, messages and state machines) and 239 of its 370 object types, named from their
      own strings or from what makes them, their functions in bulk (`symbols/registries.json` and the
      type lines); with the engine named as it is decompiled, 2,239 functions with a real name, and
      2,951 more named from their decompiled C by two models, one drafting and one reviewing (`tools/naming`)
- [x] Boots: creates its Direct3D device and plays the legal screen and the TDK, Harmony Gold and
      Vicious Cycle logo movies through Direct3D 11, whole frames at their speed
- [x] The menu and the first mission through Direct3D 11: render states, vertex and index buffers, the
      engine's own 2D draws, vertex programs (on the CPU by default, on the GPU with
      `ROBOTECH_VP_GPU=1`); sound, the pad and the keyboard,
      saves on the hard disk (`PENDING.md` has
      what is wrong and what is missing)
- [x] The first of the engine decompiled into C (`src/game/engine/`): the object system (27 functions
      and the classes' default callbacks), the files, the formatted strings, the rectangles, the random
      numbers, the screen (the Direct3D device, the viewport, clearing and showing it), the text
      (fonts, measuring and laying out strings), the render state setters, 19 classes'
      registrations and the scene objects' tree, 134 functions, every name real; the menu, the first mission and a save as the recompiled ones played them, frame for frame
- [x] The structured decompiler: arcade-decomp's (SegaSonic's), with an x86 frontend written here and kept in
      console-decomp since 30-11-2026 (`tools/console/x86`); 4,424 of the game's functions in its C (`src/decompiled/`), with no goto, in the
      recompiled ones' place, calling the ones still recompiled and through a pointer as the
      recompiled code does, their
      x87 floating point as C doubles rounded as the x87 rounds them, a float handed back a double
      returned; every function goes where the original's jumps go (`tools/check_c_structure.py`, 0
      problems in the 4,424); the scenarios frame for frame as before
- [x] Every byte of the XBE classified (`tools/coverage.py`, `analysis/coverage.txt`): code, data whose
      layout is known, data the code reaches, fill, unknown. Of the game's own (its and the engine's code,
      and the data its code reaches in `.rdata` and `.data`), 1,237,883 bytes of code with none unknown;
      1,147,268 of data described, 4,298 reached but not yet typed, 38,108 of fill and 13,963 unknown, all
      of them in its data; tables of records in place by their fields in the decompiled C (`Levels`, the
      pads with a field for each control, the object system's families and types, the screens' sprites,
      the entity types' records of where their constants are and the constants, the weapons', the guns',
      the heavy cannons', the turret cannons', the missiles' and the chunks' records and constants, the
      veritechs' constants by model, mode and pack, the mechs' motions, the pad's items a mission has off), the players and what 82 types get by name
      (their models, nodes, scenes, materials and sounds) by name, a float with a name read and written
      by it; 947 of the texts the code hands on by the words they say (`tools/symbols.py texts`);
      the decompiled C reads or writes 75 places at a raw address; Ghidra, headless, as a
      second reading of the whole program with the project's names and types (`tools/ghidra`, `tools/console/xbox/ghidra`)
      (30-11-2026)
- [x] Native sound: the 29 DirectSound entries the game and its Bink call answered on the host
      (`src/dsound_bridge.c`, with the XDK's own behaviour), the Xbox ADPCM decoded and mixed to 48 kHz
      stereo (`src/sound_mixer.c`) and played through xboxrecomp's audio output (XAudio2); the 3D is a
      distance and a pan, and the reverb is not heard yet
- [x] Two players: up to four XInput pads, also put in and taken out while the game runs (checked with a
      stand-in for XInput, not with real pads yet), and versus mode's split screen, each player's view drawn
      and cleared in its own half: `tools/check_pads.py` plays into one of its eight levels
- [x] The game's gamma, applied to the picture the window shows
- [x] The scenarios repeat exactly: every picture, the game's state and its sound, the same in two runs of each of
      the fourteen. Three of them fight, with the player's shots, hits, kills and changes of mode seen in the
      game's own data. 50 more load a level and play it for some seconds, and the frames that each dumps are
      the same in two runs: the 57 levels have a reference. Two more lose a mission, and none wins one
- [x] The original game as the reference: the scenarios played in xemu on the port's clock and first pad. In
      seven of the nine compared, all the state that was compared is the same to the bit (in the other two, xemu
      has some messages that the port has not: in the training, a voice lasts longer in some of xemu's runs
      than in others, and why is not known; nor is it known why in Ambush Hills); in the three fights, the
      shots, hits, kills and modes watched change at the same frames, and the rest of their state has not
      been compared;
      and the pictures of the twelve are within limits that are still provisional. **The water of three
      other levels is lighter and warmer in the port**, plainly in one of them (Graveyard): why, and which
      is right, are not known. The sound has not been compared, and xemu is not the console (`PENDING.md`,
      "(a)") (1-12-2026)
- [ ] The rest of Direct3D 8 routed to Direct3D 11 (`docs/d3d.md` maps how the game uses it): vertex
      programs on the GPU by default, pixel shaders, render targets
- [ ] Higher resolutions, widescreen, frame rate
- [ ] Xbox Series (UWP, Direct3D 11)
- [ ] Vulkan, for Linux and Mac
- [ ] DLSS
- [ ] Multiplayer
- [ ] Mods
- [ ] The game's code decompiled into readable C, and its formats (the `VC2` resource containers of
      levels, packs and textures, the Xbox ADPCM sound and music) as editable files

## Getting started

Requirements: Git, Python 3.10 or newer (3.14 is the one used here) with `capstone` (`pip install capstone`),
CMake 3.20 or newer, and Visual Studio Build Tools (MSVC, x64).

1. This repository with its submodules, and beside it the toolkit, xboxrecomp, at the version this project
   is built with:

   ```bash
   git clone --recurse-submodules https://github.com/cheviman/robotech-decomp
   ```

   ```bash
   git clone --branch v0.17.0 https://github.com/sp00nznet/xboxrecomp
   ```

   In a repository cloned without its submodules, `git submodule update --init` gets them: the build does
   not configure without `tools/console`. xboxrecomp is used unchanged (what the game needs from it is set
   up from here, in `src/main.c` and `src/recomp_manual.c`), and its version is the one `xboxrecomp.txt`
   has: the build and `tools/pipeline.py` stop with any other, or with changes in it, and say how to get
   it. `-DROBOTECH_ANY_XBOXRECOMP=ON` and `--any-toolkit` go on with whatever is there. The rest of the
   steps are run from this repository's folder.

2. Your game: the game's folder (`default.xbe`, `dsstdfx.bin` and `Media/`), from the Xbox disc or from
   the Xbox 360 "Xbox Originals" package, at `game/`: a copy, or a link to where you keep it:

   ```
   mklink /J game "D:\Games\Robotech Battlecry"
   ```

3. Recompile the XBE into C (`src/recomp/gen/`), which takes some minutes. The analysis goes to `analysis/`:

   ```bash
   py -3 tools/pipeline.py
   ```

4. Build:

   ```bash
   cmake -S . -B build -A x64
   ```

   ```bash
   cmake --build build --config Release --parallel
   ```

5. Run, from the repository's root (where `game\` is); it needs no settings:

   ```bash
   build/Release/robotech_battlecry.exe
   ```

   The first pad is also the keyboard: the arrows the d-pad, Enter START, Z X C V the A B X Y buttons and
   W A S D the left stick. `ROBOTECH_WINDOW_SCALE` sizes the window (2 by default, 1280 x 960),
   `ROBOTECH_GAME_DIR` takes the game from another folder, and `ROBOTECH_VP_GPU=1` runs its vertex
   programs on the GPU instead of the CPU (`PENDING.md` has what it was measured at). The runtime's own
   settings are in xboxrecomp's documentation.

   The sound is the game's DirectSound answered on the host, and `RECOMP_AUDIO_WAV=<file>` records what
   is played. The XDK's DirectSound and the USB side of its XAPI are out of the build: the port answers
   what the game calls of them (`py -3 tools/console/xbox/tools/lib_boundary.py --each xdk --whole bink` lists each library's frontier).

A build from a clean clone, with these steps, played the eleven scenarios there were frame for frame
(30-11-2026), on one Windows machine and with the game's folder without its movies. **That was before
`symbols/icall_targets.json` and `symbols/icall_sites.json` were in the repository**: with them the recompiled
code is another (1,887 functions stay recompiled, and not 1,944), and a clean clone has not been tried since.

A clean clone cannot make `src/decompiled/` again as it is. What the calls through pointers reached in play,
which the decompiler needs, is in `symbols/` (`icall_targets.json` and `icall_sites.json`). But the C comes
from this project's disassembly of 26-10-2026, which is in `analysis/` and not in this repository, and one
made again is not the same: when it was tried, with those two files, the decompiler wrote the 4,424
functions and three more, with 133 changed (`PENDING.md`, "(f)").

Once the game has been run, the whole pipeline also adds what that run reached to those two files, so they
can show up as changed in git (`symbols/README.md`).

`symbols/xdk_symbols.json` comes from scanning the XBE with
[XbSymbolDatabase](https://github.com/Cxbx-Reloaded/XbSymbolDatabase)'s command-line tool; to make it
again:

```
XbSymbolDatabaseCLI analysis\default.xbe -e > analysis\xbsymbols.txt
py -3 tools/console/xbox/tools/xdk_symbols.py analysis/xbsymbols.txt
```

`symbols/lib_matches.json` comes from matching the XBE against the static libraries of an XDK (5849
here: `d3d8.lib`, `dsound.lib`, `xapilib.lib`, `libcmt.lib`, `libcpmt.lib`, `xboxkrnl.lib`, in one folder);
to make it again:

```
py -3 tools/console/xbox/tools/match_libs.py --libs D:/xdk/lib
```

## Changing the decompilation

The game's C is written by hand, a function at a time, into `src/game/` by subject; each takes its
recompiled version's place. Everything else under `src/recomp/gen/` is generated and never edited by
hand.

- **Names, descriptions, files, types**: `symbols/symbols.txt`, the one place they live (its header says
  how to read it); `struct`, `field` and `var` lines become `symbols.h`'s accessors for the C written by
  hand (`vcClassDesc_create(p)`, `vcClassByType(type)`). A `var` whose type is a structure is records of
  it in place (`var Levels Level[76]`), which the decompiled C reads by field (`Level_chapter(Levels(level))`);
  an address of a place with a name goes by it where the C uses it as a value (`ecx = Levels_VA;`). `tools/symbols.py merge` and `layout` write the tools' findings into its generated sections;
  a line written by hand wins. Then `py -3 tools/pipeline.py names` regenerates the C. A function the
  decompiler writes that gets a name needs the decompiled C first: `py -3.14 tools/decompile.py build`,
  then `py -3 tools/pipeline.py hand` (or `names` after it), or the recompiled code still calls it by its
  `sub_` name and the link fails (`sub_0001A700_entry` unresolved).
- **A function written by hand**: C in `src/game/`, by its name in `symbols.txt` and with a signature
  of its own, the guest's memory read through `symbols.h`'s accessors. Beside it, its entry
  (`ENTRY_CDECL2(vcObjectFind)`, `src/game/decomp.h`) is the function as the recompiled code calls
  it, its arguments on the guest stack (or in the registers the compiler used,
  `ENTRY_REGISTERS_VOID(vcSceneObjectUnlink, g_eax, g_esi, g_ebx)`) and its result in eax; the pipeline's `hand` step hands the
  entries to the recompiler, which generates no body for them and calls the entries instead. It calls
  the functions still recompiled with `CALL(vcFileReadU32, file, at)` and a callback with
  `CALL_AT(address, ...)`, and one written by hand directly (the build takes C4113 as an error, so a
  `CALL` left on a function that has become C fails); a local it hands them by address lives in the
  guest's stack.
- **A bug of the game's own** stays in the C as the game has it, and the port fixes it in
  `src/port_fixes.c` behind a setting that is on by default (`ROBOTECH_FIX_LOADING_PROGRESS`,
  `ROBOTECH_FIX_SAVE_NAME`; `=0` turns one off, `ROBOTECH_FIXES=0` all of them): `NAME_port` there is
  called in the place of the decompiled `NAME`'s entry (`tools/hand_functions.py`) and calls it in turn,
  and a function still recompiled is wrapped in `src/recomp_manual.c`. The scenarios run with the fixes
  off, as the original, but for the one of each fix (its `fixes on` line), which has to fail with
  `tools/scenario.py --fixes off`.
- **Checking that nothing changed**, after every change:

  ```bash
  py -3 tools/verify_c.py
  ```

  ```bash
  py -3.14 -B tools/verify_c.py --decompiled
  ```

  ```bash
  py -3 tools/scenario.py
  ```

  ```bash
  py -3 tools/check_pads.py
  ```

  ```bash
  build/tests/test_video.exe
  ```

  ```bash
  py -3 tools/noise_report.py
  ```

  ```bash
  py -3.14 -B tools/check_c_structure.py build/structure
  ```

  `verify_c.py` runs each function written by hand against the game's own machine code with
  xboxrecomp's conformance harness (it needs a 32-bit MSVC): what it hands back and the memory, the game's
  variables included, and names any function it compared with nothing. With `--decompiled` it does so with
  the ones the decompiler writes that take no register, and the ones by hand that they call: 1,770 are the
  same in every vector compared and 14 differ, so it exits with 1. It does not compare a vector whose outcome
  on the original depends on what was on its stack. Most of those vectors mean nothing to the game: alike,
  they do not say that the C is right with the game's values (`PENDING.md` has each of those and what is not
  compared).
  `scenario.py` plays the scripted scenarios
  of `tests/scenarios/` (the menu, the first mission, a save, the training, a mission of each
  chapter, reached with the code that unlocks them, and three fights) with every clock the game reads
  tied to the frames and an empty save folder of its own, so runs repeat frame for frame, and compares
  every dumped frame and saved file with the reference the build before wrote (`--save` records it). A run has to end by
  itself after its last frame: one that ends any other way fails, even with exit code 0 (a window closed).
  What a failed run says is kept in `analysis/scenarios_failed/`, and `--repeat N` runs a scenario N times.
  A scenario can also say what the game's own data has to do, by the frame (its `expect` lines: the player's
  shots go up, an enemy's kill is counted...), which the frames alone do not show; and, with `records yes`, it
  records the run and compares **every picture, the game's state at each and its sound** too (`NAME.pictures`,
  `NAME.state` and `NAME.sound`). They are compared exactly, and the first difference is told: the picture, the
  object or the sound, what of it, and both values. A recording that is not whole fails. All of that is the port
  against its own earlier results: alike, they say that nothing changed, not that it is as the original.
  `--no-records` leaves the recordings out. `tools/record_frames.py`, `record_state.py` and `record_sound.py`
  compare two runs' folders by themselves and show what a recording has; for both images of a picture that
  differs, keep the executable that made the reference (`record_frames.py --dump`).
  A pad script (`src/input_bridge.c` has its form) plays up to four pads, sticks too, and only they are
  read: not the machine's pads nor its keyboard.
  `check_pads.py` sees what no scenario can, more than one pad: it runs the executable beside a stand-in
  for Windows' XInput (`tests/pads/`), follows which pads the game opens as they are plugged in and taken
  out, and plays into a two-player match, where it looks at the line between the halves of the screen and
  at the rumble. It also checks what the game makes of a script's buttons and sticks. `test_video.exe`
  (`tests/video/`) draws through the port's video interface and looks at every pixel: clears of a part, draws in a viewport that is a part of the target, and what the window
  shows with a gamma ramp (four of its checks read the window, and failed once with nobody at the machine and
  its screen most likely off). Both run alone, as the scenarios do.
  `noise_report.py` counts what keeps the generated C from reading as written, the XBE's bytes of the game's
  own that are unknown or not yet typed among them (`tools/coverage.py`), and fails if a count went up
  (`--save` after a round that brought some down). It also says how much of the decompiled C is clean
  (`tools/faithful.py`), the measure the port waits for: 99% of the lines. The scenarios run alone: under another heavy process, two of them
  went their own way once at frame 2880 (the race the clock tied to the frames does not cover).
  `check_c_structure.py` writes the C again into the folder it is given and compares each function's jumps
  with the ifs, loops, switches and control variables its C is written from, by every way there is and in
  100 runs on made-up outcomes. It exits with 1 if any function differs or is left unchecked, or if the C is
  not the one in `src/decompiled/`. With `--faults 2` it also puts faults into copies of the trees, to show
  that they are seen. It takes a few minutes, or some 15 more if the analysis has to be worked out again, and
  writes only in that folder. It does not check the statements themselves, nor how the C is printed.
- **Which functions the scenarios run** (not whether they are right, nor for whom they were called) takes a
  build of its own, off by default (`ROBOTECH_TRACE_FUNCTIONS`; `src/trace/` has how it works, and
  `tools/function_runs.py --help` how to make it and what it can say). It only works with MSVC for x64.
- **Checking against the original**: the same scenarios run on the original game in xemu, patched to
  dump its frames with the port's numbers and to answer the game's clock and first pad, sticks too, as the
  port does (`tools/reference/xemu/` has the patch, how to build it and what it needs of your own console),
  and each frame is set against the port's. It fails when a run is not whole, when its sets are of another
  scenario or build, or when a frame is further than the scenario's `original` line allows. A script of
  another pad is refused. `tools/picture_compare.py` also looks at each small part of a picture, its thin
  lines and its tone, with limits that are provisional, and `tools/reference/xemu/README.md` has how the
  state is compared:

  ```bash
  py -3 tools/xemu_reference.py
  ```

## Layout

```
game/                   your game's folder (ignored by git)
src/main.c              host entry: loads the XBE, brings up the runtime, calls the recompiled entry point;
                        names the Direct3D device's GPU fence
src/game/               the game's C written by hand, by subject (engine/objects.c, files.c, format.c,
                        rects.c, random.c, screen.c, text.c, render.c, classes.c, scene.c, vector.c); decomp.h and
                        decomp.c, what joins it to the recompiled C
src/recomp_manual.c     the bridges' wrappers around recompiled functions, by the functions' names
src/d3d11_bridge.c      the Direct3D bridge: the game's D3D calls answered, and drawn through src/video/
src/video/              the port's video interface (video.h) and its first backend: Direct3D 11, through
                        xboxrecomp's D3D8 layer (video_d3d11.c)
src/input_bridge.c      the pads and the keyboard answered from the host's XInput, and the pad scripts
src/dsound_bridge.c     the game's DirectSound answered on the host: buffers, their 3D, the listener
src/sound_mixer.c       mixes the game's sounds from its memory (PCM, Xbox ADPCM) to the audio device
src/state_record.c      records each picture's hash and the game's state with it (off by default)
src/state_layout.h      what is recorded of the state, with the functions that show what each thing is
src/trace/              what records the functions that run, for a build of its own (off by default)
src/crt_math.c          two entries of the C runtime's fmod table that the recompiler has no function at
src/clock_bridge.c      the clock tied to the frames, for runs compared frame for frame
src/port_fixes.c        the port's fixes of the game's own bugs, each behind a setting that is on by default
tests/scenarios/        the scripted scenarios and their references (tools/scenario.py): the dumped frames and,
                        for the ones that record, every picture, the state and the sound
tests/scenarios/levels/ a short scenario for each other level, with its dumped frames, and two that lose a
                        mission, nearly three minutes each. They are run by name and not by default, and
                        LEVELS.md has which one covers each level
tests/pads/             the stand-in for Windows' XInput whose pads tools/check_pads.py scripts
tests/video/            the checks of the video interface (build/tests/test_video.exe)
xboxrecomp.txt          the version of xboxrecomp this project is built with
cmake/                  the check of that version, as the build is configured and each time it is built
src/recomp/gen/         the recompiled C, laid out by subject: xdk/, bink/, engine/, game/ (ignored by git;
                        tools/pipeline.py writes it)
symbols/xdk_symbols.json  the XDK library symbols XbSymbolDatabase finds in the XBE (names and addresses)
symbols/lib_matches.json  the XDK library functions and variables matched against the XDK's .lib files
symbols/classes.json    the engine's object classes and their callbacks
symbols/registries.json the game's object types and their functions, by family
symbols/icall_targets.json  the functions the game's runs reached through pointers (addresses)
symbols/icall_sites.json  what each call through a pointer reached in those runs (addresses)
symbols/symbols.txt     the one place of the names, descriptions and files of the C
tools/pipeline.py       xboxrecomp's pipeline, with every output inside this repository
tools/symbols.py        writes the tools' names and the file lines into symbols/symbols.txt
tools/string_table.py   lists the game's texts by their number, from main.pak's string table (into analysis/)
tools/apply_names.py    writes the names of symbols.txt into the disassembly before recompiling
tools/apply_files.py    tells the recompiler each function's file, from symbols.txt
tools/organize_gen.py   lays the recompiled C out in its files, each function with its description
tools/noise_report.py   counts what keeps the generated C from reading as written (baseline beside it)
tools/faithful.py       how much of the decompiled C is clean, and what each kind of leftover costs
tools/coverage.py       classifies every byte of the XBE: code, data described or reached, fill, unknown
tools/console/          console-decomp (a git submodule): what every Xbox game shares, in xbox/: the libraries named
                        (xdk_symbols.py, match_libs.py), each library's frontier (lib_boundary.py) and the traps of
                        the ones out of the build (libraries_out.py; CMakeLists.txt, ROBOTECH_XDK_OUT), Ghidra's
                        scripts, and the method's documents
tools/conformance.py    runs xboxrecomp's oracle: the game's machine code and the C side by side
tools/hand_functions.py lists the functions written by hand (src/game/) and wrapped (src/recomp_manual.c),
                        for the recompiler
tools/verify_c.py       checks functions' C, by hand or the decompiler's, against the game's machine code
tools/scenario.py       plays the scenarios and compares their frames with the references
tools/check_pads.py     checks which of the host's pads the game finds, the match two of them play, and what
                        the game reads from the pads a script plays
tools/check_c_structure.py  checks that each function's C goes where its jumps go, by every way
tools/function_runs.py  which functions the scenarios run, and what each one adds
tools/record_frames.py  compares every picture of two runs, or of a run and its reference, and dumps chosen ones
tools/record_state.py   compares the game's state at every picture of two runs, or of a run and its reference
tools/record_sound.py   reads a run's recorded sound, compares it with another and saves it as a reference
tools/picture_compare.py  compares the port's pictures with xemu's, part by part
tools/make_test_saves.py  writes the hard disk of the save_name scenario: saves that overflow the profile name
tools/find_classes.py   makes symbols/classes.json from the class descriptors the game registers
tools/find_registries.py  makes symbols/registries.json from the game's object type registries
tools/make_xiso.py      packs the game's folder into an Xbox disc image (XDVDFS) for xemu
tools/xemu_reference.py runs the scenarios on the original game in xemu and sets its frames against the port's
tools/reference/xemu/   the patch that makes xemu the reference (GPL-2.0-or-later, as xemu), and its build
tools/decompile.py      the game's functions through arcade-decomp's decompiler: lifted, their stack and
                        data flow followed, their signatures found, their C written into src/decompiled/
tools/console/          console-decomp (a git submodule), what the consoles' games share. Its x86/ is the
                        decompiler's x86 frontend, written in this repository and moved there: the functions
                        decoded, lifted to its IR, made graphs, their C written; recompiled.py, what each
                        function left recompiled reads, writes and takes, read from its machine code, for
                        the decompiled C that calls it; driver.py, what tools/decompile.py uses that is no
                        game's
src/decompiled/         the decompiled C (tools/decompile.py build), each function in its recompiled
                        version's place, and x86.h, what it calls for the x86's own arithmetic and to call
                        the recompiled code
tools/core/             arcade-decomp (a git submodule), the decompiler the frontend feeds
PENDING.md              what the port waits for, what is missing and in what order
docs/d3d.md             how the game uses Direct3D: the map for the Direct3D 11 path
docs/rounds.md          the log of the rounds up to 30-11-2026: a history, nothing in it is pending
analysis/               the pipeline's data: a copy of the XBE, disassembly, function and ABI databases
                        (ignored by git)
licenses/               licenses of the code this project starts from
```

## How the port works

- **Game code.** xboxrecomp lifts the XBE's x86 code into C, a function per function, with the CPU's
  registers and flags as variables and the Xbox's memory at the addresses the game expects; the C is
  compiled into a native executable. A function that is decompiled takes its recompiled version's place.
  Of the libraries the game linked statically, Direct3D, DirectSound and XAPI's USB side are not run: the
  port answers what the game calls of them. Bink, the C runtime and the rest of XAPI run as recompiled
  code too.
- **Kernel.** The Xbox kernel calls the game imports are answered by the runtime with the host's
  operating system: files from `game/`, threads, events, memory.
- **Graphics.** The game's Direct3D is not run either: each of its entries is answered on the host
  (`src/d3d11_bridge.c`) and drawn through the port's own video interface, whose first backend is Direct3D
  11 (`src/video/`; `docs/d3d.md`).
- **Sound.** The game's DirectSound is not run: each of its entries is answered on the host, as the
  XDK's own would answer it, and each buffer the game fills is a voice of a mixer that reads it in the
  game's memory, decodes the Xbox's ADPCM and plays it through the host's audio device.
- **The game's files** are read where the game asks for them, from your copy, unchanged.

## Legal

- This project is licensed under the BSD 3-Clause License; see `LICENSE`.
- `CMakeLists.txt`, `src/main.c` and `src/recomp_manual.c` started from xboxrecomp's
  `templates/new-game` (MIT); see `licenses/xboxrecomp.txt`. xboxrecomp itself is not part of this
  repository.
- `src/vertex_program_hlsl.c` translates the vertex programs to HLSL after XboxXBERecomp's
  `runtime/gpu/shaders.cpp` (MIT); see `licenses/XboxXBERecomp.txt`. XboxXBERecomp itself is not part of
  this repository.
- `tools/reference/xemu/xemu-reference.patch` changes xemu and is licensed as xemu is, GPL-2.0-or-later;
  xemu itself is not part of this repository, and neither are the console's MCPX ROM, BIOS or hard disk
  it runs with.
- `symbols/xdk_symbols.json` is the output of XbSymbolDatabase (MIT): names and addresses, no code.
- `symbols/lib_matches.json` holds names and addresses only: the XDK's libraries are read on your
  machine, and no XDK code or file is part of this repository.
- `symbols/icall_targets.json` and `symbols/icall_sites.json` hold addresses, seen as the game ran, and
  xboxrecomp's marks on them: no code.
- No game data and none of the game's machine code is distributed by this project: the recompiled C is
  generated from your own copy of the game and stays on your machine. The decompiled C in `src/game/` is
  written by hand for this project, and the one in `src/decompiled/` by its decompiler.
- Robotech is a trademark of Harmony Gold USA, Inc. Robotech: Battlecry was developed by Vicious Cycle
  Software and published by TDK Mediactive. This project is not affiliated with or endorsed by them or by
  Microsoft.
