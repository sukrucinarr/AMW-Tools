# xemu as the reference

`xemu-reference.patch` makes [xemu](https://github.com/xemu-project/xemu), the original Xbox emulator,
into the reference the port's scenarios are set against, as MAME is for an arcade game's port: the
original game runs a scenario's pad script and its frames are dumped with the numbers the port's have.
`tools/xemu_reference.py` runs it. xemu is an emulator: even a frame the same as its is not proof of what a
console shows.

The patch is against xemu's commit `dc10b4cea96e403d30c17ed53551fdaf023bc17f` (27-10-2026). It is
licensed as xemu is, GPL-2.0-or-later; xemu itself is not part of this repository, and nothing of it, or of
the patch, is part of the port.

## What it changes

Everything but the first point happens only when `XEMU_REFERENCE_DIR` is set; otherwise xemu runs as it
always does.

- **Which pad scripts it plays, told before it starts.** `-reference_format`, on its own, prints
  `xemu-reference format: pad script 2` and ends, before any window or setting is read. The same text is in
  the executable, and `xemu_reference.py` looks for it first: an older one, which lacks it, would open its
  window and save the user's settings, so it is never run to be asked. It is taken to play the buttons
  alone, and is refused any script with more.
- **Frames.** At each flip of the GPU (`NV097_FLIP_STALL`) the colour surface is read back and written as
  `fNNNNN.bmp` every `XEMU_REFERENCE_DUMP` frames (1280 x 480, the game's own buffer; the console halves it
  as it shows it, and `picture_compare.py` does too). Frames count from the game's first present: the
  console's start flips some 30 times before it, which the port does not have. The run ends at
  `XEMU_REFERENCE_EXIT`, whose frame is dumped too; the port ends before it.
- **The game's clock and pad, answered as the port answers them.** The port's scenarios run on a clock
  tied to the frames (`src/clock_bridge.c`) and answer the pad at `XInputGetState`
  (`src/input_bridge.c`); on the console the clock goes on while the game loads, some six seconds before
  the menu, and the pad comes over USB a few milliseconds late. So `XEMU_REFERENCE_HOOKS` names the same
  functions (`swap`, `counter`, `ticks`, `date`, `pad`, by their addresses in symbols.txt) and xemu
  answers them as the port does: the translator calls a helper before the function's first instruction,
  which counts a present or answers the call and returns from it. The pad script and everything the game
  times land on the same frames in both.
- **The first pad's script, whole.** `XEMU_REFERENCE_SCRIPT` takes the port's format (the header of
  `src/input_bridge.c`) for the first pad, by the frame: the buttons, the sticks (`lx=-100`, `ry=50`), their
  buttons (`lthumb`, `rthumb`) and `p0.`. Where two steps overlap, their buttons add up and the last one
  written wins an axis. A step that is none, one of another pad (`p1.` to `p3.`) or in milliseconds, or more
  than 512 steps, end xemu before it starts, with exit code 2, and say why. The reader needs nothing of
  xemu's (`ui/xemu-reference-script.c`), so it can be checked on its own. Each change of the pad handed to
  the game is logged.
- **Words of memory watched.** `XEMU_REFERENCE_WATCH` takes the port's `ROBOTECH_WATCH` format, and each word
  is logged as the port logs it, with the same frames: as the swap hook counts each. It is read without the
  game's knowing: no page fault, no page marked as read, and only from the console's RAM, since a device's
  register can change by being read. A word that is not there is `none`. Where the port takes a pointer past
  its 64 MB as none, xemu goes by whether there is any RAM there.
- **The console's RAM recorded, for the game's state.** With `XEMU_REFERENCE_MEMORY` (a file) and
  `XEMU_REFERENCE_MEMORY_TIME` (the address of `vcGameTime`), as the game calls its present and before that
  does anything, the time is written at each present and, at the first one of each time, the physical pages
  that are not as they were at the last one written, with CR0, CR3 and CR4
  (`XEMU_REFERENCE_MEMORY_EVERY` takes one time in so many). The RAM is only copied. xemu knows nothing of
  the state: `xemu_state.py` reads it from the recording, with the rows of `src/state_layout.h`.
- **Hooks or words that cannot be read** end xemu as a script does. They used to be passed over.
- **The pad over USB.** Without a `pad` hook the script goes through the emulated controller; xemu's
  controller test mode, on while a notification has the focus, is kept off so the game gets it.
- **Windows builds** without Developer Mode: the build tree's `qemu-bundle` is copied where symbolic links
  cannot be made (`scripts/symlink-install-tree.py`).

**Not there**: a second pad. The pad hook answers whatever handle it is asked with, and one pad is
connected, so a script of the other pads, and with it any match of two players, cannot be set against the
original. Also still the console's, not the port's: the date the kernel's `KeQuerySystemTime` gives XAPI's
own calls (a save's folder times; the port points that thunk at its date too), and everything the GPU draws.

## Building it on Windows

In MSYS2's MINGW64 shell, once:

```bash
pacman -S --noconfirm --needed base-devel git bison flex diffutils make mingw-w64-x86_64-toolchain mingw-w64-x86_64-meson mingw-w64-x86_64-ninja mingw-w64-x86_64-pkgconf mingw-w64-x86_64-python mingw-w64-x86_64-python-yaml mingw-w64-x86_64-glib2 mingw-w64-x86_64-pixman mingw-w64-x86_64-SDL2 mingw-w64-x86_64-sdl3 mingw-w64-x86_64-cmake mingw-w64-x86_64-zstd mingw-w64-x86_64-libepoxy mingw-w64-x86_64-libsamplerate mingw-w64-x86_64-openssl mingw-w64-x86_64-curl mingw-w64-x86_64-glslang mingw-w64-x86_64-spirv-tools mingw-w64-x86_64-vulkan-headers mingw-w64-x86_64-vulkan-loader mingw-w64-x86_64-tomlplusplus
```

```bash
git clone https://github.com/xemu-project/xemu.git ../xemu
```

```bash
cd ../xemu && git checkout dc10b4cea96e403d30c17ed53551fdaf023bc17f && git apply ../robotech-decomp/tools/reference/xemu/xemu-reference.patch
```

```bash
./build.sh
```

That downloads xemu's own dependencies (`subprojects/`) the first time. With them there, it can be built
again from what is on the disk alone, in a tree of its own, with nothing downloaded:

```bash
export TAR_OPTIONS=--force-local && mkdir -p ../xemu/build-reference && cd ../xemu/build-reference && ../configure --extra-cflags='-DXBOX=1 -Wno-error -lIphlpapi -lCrypt32' --target-list=i386-softmmu --disable-download && ninja qemu-system-i386.exe
```

Without `TAR_OPTIONS`, MSYS2's tar takes the `D:` of a path for another machine, and unpacking
`subprojects/dsp56300` ends the configuring. A tree is of the folder it was configured in: moved to another,
it has to be made again. xemu has the date it was built in it, so each build, even of the same sources, is
another executable with another hash, and makes the sets there are stale: do not build it again for nothing.

`xemu_reference.py` looks for it in `../xemu/build/qemu-system-i386.exe` (`XEMU_EXE` to change it), for
MINGW64's libraries in `msys64/mingw64/bin` on any drive (`XEMU_LIBRARIES`) and for the libslirp xemu
builds in `subprojects/slirp` beside the executable (`XEMU_SLIRP`).

## Running it

What xemu needs that is the console's is your own: its MCPX boot ROM, a BIOS, an EEPROM and a hard disk
image, in `../xemu-files` (`XEMU_FILES`): `mcpx/mcpx_1.0.bin`, `bios/*.bin`, `eeprom.bin`,
`hdd/xbox_hdd.qcow2`. None of them is written: the hard disk is QEMU's `-snapshot`'s, and its hash is taken
before and after each run; the EEPROM is copied into the run's folder (where there is none xemu makes one
with random keys). The game is a disc image `tools/make_xiso.py` makes from `game/`.

```bash
py -3 tools/xemu_reference.py menu
```

A run of each side has a folder of its own, and is kept as a set only when it is whole: it ended by
itself with exit code 0 and says it reached the last frame, it has exactly the frames there have to be,
each whole, of its size and written by it, nothing that made it changed meanwhile, and it did what the
scenario's `expect` lines say, on xemu too, by the same words. A set's `set.json`
has what made it, and a set is compared only while all of that is what there is now and its frames are the
ones it recorded (the header of `xemu_reference.py` has what is in it). What counts of a scenario is what
changes its run, and not its comments, its limit, or what it records or expects. They land in
`analysis/xemu_compare/`: `original/NAME/` and `port/NAME/`, `failed/` for the ones that are not sets, and
beside them an image of where the furthest frame differs. xemu's have `reference.log` (the hooks, the pads
handed to the game, the frame each dump is at).

**The sets of 27 and 28-10-2026** (`analysis/reference`) have no record of what made them, so they are of
unknown source: never written over, and never compared as a result.

Each frame is set against the port's of the same number by `tools/picture_compare.py`: the mean difference
of their channels, 0 to 255, over the whole picture, which a scenario's `original` line is the most of
(1.5, and 2.0 in the training and in Goodbye Graystone), and four measures of its small parts. The game's
1280 columns halved to the port's 640 leave differences in the edges, so what an area is allowed goes with
its texture. Those limits are provisional, set with the pictures of October. What they let by is in the
tool's header, with how often: above all, a short thin line with little contrast that only one of the two
draws, and anything moved two pixels or less.

The training's dialogue goes on as each voice line ends, and xemu's sound keeps the emulator's clock, not
the frames, so a portrait or a line can show a little earlier or later from run to run.

## The state

```bash
py -3 tools/reference/xemu/xemu_state.py MEMORY STATE
```

`MEMORY` is xemu's recording of the RAM and `STATE` the port's of its state (`ROBOTECH_RECORD_STATE`). Two
of either can be set against each other too, to see how far apart two runs of one program are. They are
matched by the session and the game's time, at the first picture of each time, and never by the picture's
number; a time that only one has fails. Whole numbers have to be the same, and floats too, but for the
fields with a margin (`--margins`). What was not compared is never a pass: time 0, which is not one moment (a
whole level loads in it, and its first picture is from before that), and the times whose memory xemu did not
record. With all the rest the same it ends with 3, not 0. It also says how many of the times compared have
more than one state in the port's recording, and what changes in them.

What stands for the port in a result is the final executable of round 2 and its recordings, not the ones
made along the way.

What it costs, on 01-12-2026, with every time recorded: 0.2 to 1.6 GB in each of the nine scenarios with an
`original` line, and up to 4 seconds more than without it (one run of each; two of the training and of Ambush
Hills). **Look at its frames too**: in eight of them they were the same as without it, and in the training 29 of
31, twice, the last two with a later dialogue. **The training's runs vary, and it is not shown that recording
is why.** A voice (004.WAV.vo) is closed 7 pictures after it starts, as in the port, or plays whole, some 123,
and then the last two frames are other ones. What goes with it is `MusicStreamEndOffset` as that voice starts:
2196 in the run in which it was seen closed early, and -1 in the three in which it played whole. Those are the two
whose memory was recorded and one of four with nothing recorded, with the same two other frames, byte for byte.
The other three have the set's frames, and it was in one of them that it was seen closed early. **What decides
it is not known, and nothing was tried to find out.** xemu's sound goes by the real time, the machine's load was
not measured, and the odd one followed four words more: none of that is shown to be why, and it may be chance.

On that day, against the final port's and with no margins, every field compared was the same, to the bit:

| Scenario | Times compared |
|---|---|
| mission1 | 966 |
| Goodbye Graystone, Force of Arms, Besieged | 1,547 each |
| Rebel's Revenge | 1,548 |
| The menu; the save | 300; 281 |

In two, every field of the records in both was the same too, but the queue of the mission's messages
(`MissionMessage`) had records that only xemu had, the same ones in a second recording, so they are apart. They
count neither as the same nor as a fault of the port's:

- **The training** (58, over its 1,572 times): a message waits in the queue while the voice above plays
  whole, as it did in both recordings, and the 58 are those times. The training's queue is not compared until a
  recording has its set's frames.
- **Ambush Hills** (1, at one of 1,547 times): a message leaves the queue one time later than in the port.
  Why, and whether it does without recording, is not known.

Time 0 was not compared. The fights of combat were not recorded on xemu. That says nothing of other
scenarios, of what `state_layout.h` leaves out, or of a console.

## Checking it

```bash
py -3 tools/reference/xemu/check_scripts.py
```

The port's reader of scripts (`src/input_bridge.c`, as it is) and xemu's, built without the game and
without xemu, have to make the same of one list of good and bad scripts, all 22 bytes the game is given, at
each frame; and `xemu_reference.py` must not let by any that xemu's refuses. It needs MSVC and MINGW64's
gcc.

```bash
py -3 tools/reference/xemu/check_sets.py
```

No failed, partial, stale or unknown set is ever compared, and what the picture checks have to see they
see, with a stand-in for each program and made-up pictures: neither the game nor xemu is run.

```bash
py -3 tools/reference/xemu/check_state.py
```

How the state is read and compared, on a small made-up game in a console's memory with its pages shuffled,
with one thing wrong at a time.

```bash
py -3 tools/reference/xemu/check_sticks.py
```

The game, in the port and in xemu, gets the same pad on the same frames, by its own variables; what has to
be refused is. This one runs both. When the game opens the pad is told and not compared: no hook answers that,
and xemu's USB takes some 30 frames to find it.
