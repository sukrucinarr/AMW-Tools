# Robotech: Battlecry — the rounds up to 30-11-2026

The log of the finished rounds, as `PENDING.md` had it at `f93a1c5` (its lines 259 to 2311), not a word
changed. It is kept for what was found on the way, what was measured and what was tried and left out: 14
commits have a short message or none, and for those it is the only account. **It is a history: its "Left:" and
"Next:" say what was so then, and many were done later. What is pending is in `PENDING.md`.**

### Recompilation

- **Names** (26-10-2026): 2,239 of the 6,590 functions have a real name: the XDK's libraries almost
  whole (D3D 234 of 251, DSOUND 298 of 360, XPP 211 of 233), the C runtime and XAPI in `.text`, the
  engine's 35 object classes and all their slots, the object system, the engine's files, formatted strings,
  rectangles, random numbers, screen, text, the renderer's start and state setters, and the scene
  objects; the game's own object system (game/objects: 27 `GameObject` functions, families of types,
  handles with a serial, pools, messages delivered to state machines, the update every frame) and its
  object types by family. The functions the bridges wrap are called by their names too
  (`D3DDevice_Swap`, not the recompiler's `sub_00157530`). No placeholders (Sebas: no name that is a
  number, an offset or an address; `tools/noise_report.py` counts them, 0).
  - The object types: 13 families, 370 types, 1,207 functions by type and slot
    (`tools/find_registries.py`). 239 types have a `type` line in `symbols.txt`, named from their own
    strings (the name a trigger or an action copies into its objects, the asset an entity, an effect or
    a screen loads) or from what makes them (a weapon from the entity that creates it, with its sound;
    a missile from the launcher that fires it, `MissileLauncherCreateMissile`; the HUD from the
    elements it creates), and `tools/symbols.py merge` names their registering functions and callbacks
    in bulk with a description each (767), with 16 callbacks several types share named by hand: 785 of
    the 1,207. By family: Player 1 of 1, Entity 57 of 74, Weapon 30 of 43, Effect 71 of 87, Structure
    1 of 2, Item 5 of 6, Component 0 of 1, Trigger 15 of 16, Action 35 of 35, Steering 0 of 16, Node 5
    of 26, ScreenElement 6 of 27, Screen 13 of 36. Left, 131 types whose strings and makers do not say
    what they are: the steering behaviours (no strings; the vehicles create three of them), most nodes,
    screen elements and screens, and the types that differ from another only in their numbers (three
    VF-1SX and two VF-1AX whose registrations hand the shared Veritech code different tables; the four
    rdf_ missiles and their launchers, the VF-1s' guns, the female power armours' weapons at two sizes;
    the three Hiro Excaliburs; effects 0 to 5, 23 to 25, 27, 28, 30, 42, 51). Their names come from
    reading what each does.
  - `game/unsorted` went up from 1,655 to 1,723 functions with this: the 179 between the screens'
    functions from 0x0001C510 to 0x000269C0 were laid out in `game/screens` because screen functions
    were on both sides, and the object system sits among them, so they were not the screens'.
  - Left: the rest of the game's own code (about 4,400 functions, a retail build whose strings name
    little; xboxrecomp's naming paths need RTTI, assert strings, a map file or a Fusion package, and
    this title has none; nor do the PlayStation 2 and GameCube builds, both stripped, with no map file
    on their discs, nor the sequel, Robotech: Invasion: see the dead hypotheses).
  - **Named from their decompiled C** (21/22-11-2026): 2,951 of the 3,307 functions the decompiler writes
    without a name, in four waves (`tools/naming/`): each function's C with its call sites went to a
    model (deepseek-v4.1-flash, through cranker-llm's remote worker) for a name and a sentence or a
    `skip`, its answer's form checked by `check_names.py` (one line a function, a CamelCase name that is
    no other symbol's, no placeholder); every name then reviewed against the code by a model of another
    family (gpt-6-luna): OK kept, BETTER takes the reviewer's name, WRONG left out (325 of them), and a
    name drafted for two functions left out for the next wave. Each wave ran on the C the one before
    named, so its callees were named: 1,721, 793, 309, 128 (the fourth reviewed by the local Qwen3.8-27B,
    the remote's daily allowance spent; 4 of its reviews the worker spilled to the remote, deepseek
    reviewing its own drafts, were dropped and their names left out). In `symbols.txt` they are the four sections
    "functions named from their decompiled C" (one a wave), a `func` and a `comment` each; the `sub_` names in the
    comments then rewritten to the names they got. Not read by a person: a name may say less than the
    function does, or a little more; treat them as a reading to correct, not as a finding.
    A fifth wave (25-11-2026, Sebas: Claude alone, without cranker): of the 356 the models skipped, the 40
    that call the most named functions for their length were read by Claude Opus 5.5, 12 named, 28 left
    with the reason (the AI states and conditions with their fields unnamed, callbacks of types not known);
    no other model reviewed them (`merge_names.py w5 merge --unreviewed "read by ..."`, its section's
    heading says so). Two of them were weapon types' first uses, which led to "The veritech's and the
    female power armour's guns" below (they are `_Startup`s now); and `WeaponSceneObjectHandleMessage`
    (0xD1900) shows that `ScreenElementCreateSceneObject` and `ScreenElementSetupSceneObject` are not a
    screen element's only. Left: 344 (their code says nothing yet: raw memory and other unnamed calls),
    and the 948 recompiled functions without a name. The descriptions write `arg0`, `MEM32(0x...)` and
    register names, which `noise_report` counts in the decompiled_ kinds (arguments 87,504 to 88,954).
    Not understood yet: the recompiled C's counts went down with this round (registers 341,760 to
    319,971, labels 40,015 to 33,537, gotos 17,847 to 14,902) with its function count the same.
    To run a wave: `py -3 tools/naming/make_name_tasks.py wN`, the worker's `batch` on
    `build/cr/names/wN/tasks.jsonl` with `--role draft --prompt-prefix tools/naming/name_prompt.txt`,
    `merge_names.py wN review`, `batch` on its `review.jsonl` with `--role review --prompt-prefix
    tools/naming/review_prompt.txt`, `merge_names.py wN merge`; then the decompiler and `pipeline.py names`.
- **The base for the decompilation** (25-10-2026), done: `symbols/symbols.txt` is the one place of the
  names, descriptions, files and types (SegaSonic's format: `func`, `data`, `var`, `struct`, `field`,
  `file`, `comment`; `tools/symbols.py header` makes `symbols.h`, an accessor per field and variable for
  the C written by hand, reading the guest's memory in place); the recompiled C is laid out in 61 files
  by subject with each function's description in its header; C written by hand goes in `src/game/` and
  takes its recompiled version's place (`tools/hand_functions.py`, the recompiler's
  `--manual-functions`); and two checks. `tools/verify_c.py` runs each function written by hand against
  the game's own machine code with xboxrecomp's conformance harness (it caught a function returning 2
  for 1 on purpose: 11 of 33 vectors). `tools/scenario.py` plays the menu, the first mission and a save
  to an empty hard disk with a pad script by frame and every clock the game reads tied to the frames
  (`ROBOTECH_VIRTUAL_CLOCK`: the engine's counter, the date time() seeds srand with and saves are
  stamped with, the tick count; the kernel thunk of KeQuerySystemTime points at it), so two runs
  repeat frame for frame and file for file (60 of 60), and compares them with saved references. The
  save's list of saves shows the host's file times, so the scenario ends before it.
- **The original as the reference** (27-10-2026), done: xemu runs the scenarios on the original XBE
  (`tools/xemu_reference.py`, with the patch and its build in `tools/reference/xemu/`) and dumps its frames
  with the port's numbers, as MAME does for an arcade game. Counting xemu's flips was not enough: the
  console's clock goes on while the game loads (some six seconds of console time between flip 34 and 38
  before the menu, none on the port's), so the animations were shifted and the distance to the port grew
  from 6 to 27; and the console's start flips 33 times before the game's first present. xemu answers the
  same functions the port replaces as the port does (Swap counted, QueryPerformanceCounter,
  GetTickCount, GetSystemTimeAsFileTime, XInputGetState: a helper the translator calls before their first
  instruction), and its frames count from the first present. Now the menu, the first mission and the save
  are the same on both, the flight and the shots included, at a distance of 1.23 or less (the mean
  difference of the channels, 0 to 255) for the whole run, and each scenario's `original` line (1.5)
  fails the comparison when a frame goes further. The first thing it found: the menu's background emblem
  scrolls a texture by its texture matrix, which the port left still (5.0 at frame 840, now 0.98; the
  bridge now gives the layer the texture matrices as D3D applies them). What is left is the edges, from
  the console's 1280 halved to 640. The training (27-10-2026) was 121.9 apart, a black screen and a
  white fighter: the game draws the fighter's shadow to a texture, and the bridge drew everything to the
  back buffer; now 3.2 (its `original` 6.0), what is left the dialogue's timing. Every mission is in
  reach of a scenario (28-10-2026): the game menu takes codes (MainMenuScreen: with L and R held,
  left, up, down, A, right, B, START open a keyboard, whose text it sets against twelve codes, each a
  bit of the cheats' word), and WEWILLWIN unlocks every mission; a scenario's `code` line types one with
  the pad, so xemu runs it as the port does. A mission of each chapter is a scenario now: Force of Arms
  (m104, in space) at 1.25 from the start; Ambush Hills (m201), Goodbye Graystone (m1401) and Besieged
  (m2101) were 4.22, 5.20 and 18.61 apart, the table fog missing: the layer's pixel shader takes -z of
  the camera-space position for the depth, as if the camera looked down -z, and D3D's look down +z.
  The bridge turns the camera space's z for the layer (the view's third column, the projection's third
  row; the coordinates generated in camera space turned back by their texture matrix), and they are at
  1.35, 1.49 and 1.25; the training went from 3.2 to 1.60 with it (its scaffolds' edges), Rebel Revenge
  (m701) is at 1.45. All 22 missions of the Story Mode's menu were set against the original once
  (28-10-2026; with the code, chapter by chapter: R moves a chapter, right goes round a row of three,
  down to the second row; the second chapter's fourth is under its middle). Of the other 16, fourteen
  are within 1.25 to 2.55 of it, what is left the edges and the finest textures (the console draws
  1280 across, and so at another mip level), and two went apart. Deadly Storm (m1201) was 8.5 at a frame where the port still showed a
  line of dialogue: two runs of xemu differ there, its sound's clock. Backlash (m1701) went its own way
  from frame 3240 (39.1): two of the port's runs differ there and xemu's repeat, as Rebel Revenge's
  first run did (from 3240 too, the Battloid somewhere else, 32.7). The game has one thread of its
  own; beside it run the runtime's (the GPU interrupt's DPC, some six a frame, on xboxrecomp's timer
  thread) and the sound mixer's. The mixer brought the mix up to the frames presented, frames x 800
  samples, where a read of the game's brings it to the clock, whose frame rounds down to a sample short
  of that: which thread came first set where a voice the game started began, a sample apart. It goes
  up to the clock's own value for the frames now (clock_FramesTime). Whether that was Backlash's race is
  not shown: of nine runs of Backlash before the change one went its own way; after it, the survey's
  sixteen missions run again are as close to the original as before, Backlash's one run too; the
  GPU's DPC still runs on another thread. Load brings it out: on 05-11-2026, with another heavy process
  running beside them (tools/coverage.py), Besieged and Force of Arms both went their own way at frame
  2880 (6 of 30 dumps each), and run again alone both were their references, as the other seven were.
  Left: the date the
  kernel gives XAPI's own calls is still the console's in xemu (a save's folder times); xemu's sound
  keeps the emulator's clock, so a voice line, and the dialogue that waits for it, ends on frames that
  change from run to run.
- **The engine in C, so far** (26-10-2026), each function the original's in what it does, read from its
  machine code (which callers read eax after it decided which hand nothing back):
  - the object system, `src/game/engine/objects.c`: the 27 functions from 0x001102C0 to 0x00111160 and
    the classes' three default callbacks;
  - the files, `files.c`: the 15 from 0x001160C0 to 0x00116560 (opening, creating, the 64 KB buffer,
    reading, seeking) and the table of the objects read from one;
  - the formatted strings, `format.c`: the two static buffers `vcFormat` uses in turn, and
    `vcStrLower`;
  - the rectangles, `rects.c`: setting, copying, growing, moving, reading one, placing one against
    the screen's title-safe part;
  - the random numbers, `random.c`: the game's sequence (restarted by `vcRandomReset`) and the
    cosmetic one (the rumble, the string manager, line effects; never restarted), a hash of a seed and
    a count; the floats worked on the emulated x87 as the original rounds them, handed back in st(0)
    (`ENTRY_CDECL0_FLOAT`);
  - the screen, `screen.c`: 9 of the 12 functions from 0x00115CA0 to 0x001160B0, the device's
    creation (640 x 480, its present parameters by the XDK's names), the title-safe part, the viewport,
    the clears and the swap. Left recompiled: the gamma ramp's, `vcScreenSetGamma` (its floats go
    through the C runtime's `pow`), and two whose purpose is not known yet (0x00115D00, 0x00115D20). 8
    of the 9 run in the scenarios; `vcScreenShutdown` runs only when the game ends, which it never does;
  - the text, `text.c`: the 13 functions from 0x001165B0 to 0x00116B60, the fonts (the default one
    read from defaultfont.tga), the characters' height and scale, a string's width, and drawing one at
    a point, aligned, shadowed, or laid out in lines within a rectangle; nearly all of it x87
    arithmetic, each operation in the original's order and rounding. 8 run in the scenarios; the 5 that
    do not are setters and `vcTextShutdown`. A width or a height is handed back in st(0)
    (`ENTRY_CDECL1_FLOAT`, `ENTRY_CDECL2_FLOAT`), which `tools/verify_c.py` does not compare: those are
    checked by the scenarios, where all but `vcTextSetScale` run. The text drawing itself,
    `vcFontDrawString`, a quad per character pushed to the GPU, stays recompiled;
  - the renderer's state setters, `render.c`: a render state and a texture stage's state set only when
    they change (the engine keeps the last values), the XDK's `D3DDevice_SetRenderState` and
    `D3DDevice_SetTextureStageState` inlined around that: simple, deferred and complex states, by the
    XDK's tables (`D3DSIMPLERENDERSTATEENCODE`, `D3DDIRTYFROM*`) and its functions. Both run in the
    scenarios. The renderer's start, `vcRenderInit` and `vcRenderBuffersInit`, stays recompiled for
    now;
  - the classes' registrations, `classes.c`: 19 of the 35, the ones that only build their
    `vcClassDesc` and hand it to `vcRegisterClass`, each a table read from the descriptors the game
    registers and checked against them byte for byte (all 35, capacities too, the same with these in
    C). The other 16 do more (a scene object's table of functions, vcLight's and vcSound's own
    globals, gcLevel's objects) and stay recompiled until that is read. The callbacks themselves
    stay recompiled: each needs its class's object read and its fields named first;
  - the scene objects, `scene.c`: 20 functions of the `vcSceneObject` every object placed in the
    world has (its rotation and position in the world and in its parent's frame, a bounding box, the
    box the queries test, flags, the game's entity it belongs to, its handle, and a tree of parent,
    children and siblings by handles): the scene's start and end, finding an object's through its
    type's table of functions, its flags (and a child taking its parent's), user, transform and
    bounds, starting and copying one, attaching it to a parent and taking it off, removing it, and
    what a change of flags does: putting it in the bounds quadtree (6 levels) or taking it out, as a
    sphere around its box, and out of the hit quadtree (7 levels, which the queries go through). Five
    take their arguments in registers as the compiler passed them (`ENTRY_REGISTERS_VOID`: eax, ecx,
    edx, esi, edi, ebx and the stack); calling a recompiled one, the C keeps the caller's esi and ebx.
    23 run in the scenarios (`vcSceneShutdown`, `vcSceneObjectReleaseChildren` and
    `vcSceneObjectGetBounds` do not). Still recompiled: the quadtrees, placing an object in its
    parent's frame, what entering and leaving the bounds quadtree does besides (the vcLight module),
    and putting an object in the hit quadtree, `vcSceneObjectInsertHitBounds`: with a radius under a
    ten-thousandth it moves the entry it has to a centre it never worked out, whatever its stack
    held, which C cannot hold the same;
  - the vector maths, `vector.c`: `vcTransformPoint`, a point turned by a rotation and moved.

  Their locals handed to other code by address live in the guest's stack, in a frame of the
  original's size and at its offsets (`vcTextDrawInRect` aligns its frame to 8 bytes, as the original
  does); a word the original keeps in its own argument's slot is in the
  frame too, or in a C variable when only the x87 reads it (called from other C, that slot is the caller's). The menu, the first mission and the save
  play as before, frame for frame and file for file (134 functions); once in some ten runs, right
  after a build, the first mission's frame 2280 differed and the eight runs after it did not: a race
  the clock tied to the frames does not cover (the game has one thread of its own; see the original
  as the reference, Backlash). Of the first 59, 45 run in them (36 called
  from the recompiled code, 9 only from other C). `tools/verify_c.py` compares 26 with the machine code
  (209 vectors, 0 different), the game's own memory too (26-10-2026: until then only the memory the
  arguments point into, so a function that writes the game's variables passed whatever it wrote,
  and the ones with no result were not checked; a constant broken on purpose fails now); until 26-10-2026 it compared 11 while it counted 16: the harness mapped
  only the bytes the XBE's file holds, and a function that reads a variable in `.data`'s uninitialised
  part (`vcRandomCount`, `vcScreenWidth`) faulted on the original with every vector. It maps them now
  (zero, as the console's loader leaves them) and names a function compared with nothing:
  `vcObjectGetName`, which reads the class table, empty there. The other 11 of the first 59 that do not
  run are read against the machine code only: `vcObjectCollectChanged`, `vcObjectSystemShutdown`,
  `vcObjectGetSize`, `vcClassForEach`, `vcClassAddRefAll`, `vcClassDecRefAll`, `vcObjectClearChanged`,
  `vcFileCreate`, `vcFileExists`, `vcFileReadRect`, `vcFormatAppend`. `vcSceneObjectGet` is counted
  among the ones compared but faults with every vector: it jumps through the table of types, empty in
  the harness. Next: the quadtrees themselves and the scene's queries, then the classes' objects
  and their callbacks, the small ones first.
- **The disassembly, run again from scratch** (26-10-2026): 6,590 functions where the one in use had
  6,646. The 59 starts it no longer has are each inside a function it has (mostly ones the indirect
  calls seeded, which now reach over them); the code is the same, lifted as part of its neighbour, and the scenarios play as before, with
  no indirect call left unresolved. The function count of `tools/noise_report.py` moved with it.
- **Noise that comes from xboxrecomp's conventions**, counted and explained: the recompiler calls a
  function written by hand through the replacement lookup (`RECOMP_ICALL_SAFE`, "manual call", so that
  a replacement in `recomp_lookup_manual` wins), and this project replaces none there:
  `tools/organize_gen.py` turns each into a direct call to the entry, a tail jump too (26-10-2026). And `tools/verify_c.py`
  compares eax and the memory, not edx: the harness compares edx as its recompiled code keeps every
  register, but after a call to a function that hands back 32 bits or nothing no caller reads edx (the
  calling convention leaves it undefined), and the original leaves there whatever it loaded last. A function the bridges wrap keeps
  its recompiled body under its real name, `NAME_gen` (26-10-2026; the toolkit names it
  `sub_<address>_gen` and finds the wrappers by that name, so the recompiler reads a copy of
  `src/recomp_manual.c` in its naming, `tools/hand_functions.py`, and `tools/organize_gen.py` names
  the bodies after): the 61 bodies left the "unnamed".
- **Noise** (`tools/noise_report.py`, baseline in `tools/noise_baseline.txt`): the generated C is a
  recompilation, every register a variable, every flag a temporary, every jump a label. The way to C
  that reads as written is xboxrecomp's decompilation path (`docs/DECOMP.md`): `tools.split` gives a
  function per file with its original bytes and signature, `tools.conformance` runs the original and
  the C side by side, and the recompiler's `--exclude-manual` lets each function written by hand take
  the generated one's place while the game keeps running. Both run here: `tools.split` wrote the 6,646
  functions to `analysis/split/` (with the manifest), and `tools/conformance.py` runs the toolkit's
  oracle with this machine's 32-bit MSVC (it looks only under Visual Studio 2022). First measure, 12
  functions of the game, 29 vectors: 4 differ, all in `sub_00011A80`, which hands back the x87 status
  word: the original has the precision bit (0x20) set and the recompiled C does not, the lifter not
  modelling the x87 exception flags. A finding for xboxrecomp, kept apart.
- Functions the disassembler missed are found when the game calls them through a pointer
  (`[ICALL] Failed to resolve`); `symbols/seed_functions.json` lists the ones seeded by hand, and the
  build records every target (`analysis/icall_targets.dump`, merged by the pipeline's `feedback` step).
- A function the disassembler splits in pieces works only if every jump between the pieces lands on a
  function start; a jump into the middle of a piece becomes a call to an unresolved stub, which returns
  without running anything. `RECOMP_STUB_LOG=1` shows them (`[STUB] unresolved 0x... reached`); each one
  found gets a seed. The mission tick's epilogue was one (`symbols/README.md`): the fade over the first
  mission never cleared and the guest stack lost bytes every tick.

### Decompilation to C

- **The structured decompiler** (26-10-2026), started: the recompiled C runs the game an instruction at a
  time, with the CPU's registers and flags as variables; the way to C a person reads is arcade-decomp's
  decompiler (SegaSonic's, `tools/core`, a git submodule), which takes any processor lifted to its IR,
  with an x86 frontend of this repository's (`tools/x86`: Capstone decodes, the integer instructions and
  their flags lift as Intel's manual says, the functions become graphs; the stack's arguments pass in
  registers ARG0 up, since the decompiler's passes take inputs from registers). `tools/decompile.py
  check`: of the 5,150 functions of the game's code, 3,860 lift (213,492 instructions) and the core's
  stack analysis follows them all, 3,219 with the stack as slots and 641 kept in memory (a local whose
  address is passed on, about 370; EBP as a frame pointer, about 90; the rest pieces of other
  functions). Not lifted yet: the x87 (about 1,100 functions; the IR had integers only, see below), calls and
  jumps through a pointer (147), and a few odd ones. `tools/decompile.py analyse`: the 1,395 whose
  calls all reach functions with their stack in slots go through the core's data flow, its registers
  saved and put back, its conditions (1,004 branches compare values instead of flags) and its
  signatures (`GameObjectFromHandle`: one argument, its result in EAX).
- **The decompiled C in the game** (27-10-2026): `tools/decompile.py build` writes 1,333 functions
  through the core's writer into `src/decompiled/decompiled.c`, structured, with no goto, the game's
  memory the recompiled C's (MEM8/16/32, the same bytes), and an entry each, NAME_entry, which the
  recompiled code calls in their place (`tools/hand_functions.py` hands them to the recompiler with
  the ones written by hand); `src/decompiled/x86.h` has what the C calls for the x86's own arithmetic.
  Left out: the XDK's and Bink's functions, the ones written by hand or wrapped, and the ones the C
  written by hand calls as recompiled code. The game plays the menu, the first mission and the save
  frame for frame and file for file as the references, 60 of 60. Found on the way, by halving the set
  with `tools/decompile.py subset` and the menu's
  scenario: a function that ends by jumping to another passes that one's arguments on, its caller's
  slots above its own, so it takes as many (`sub_000BF9C0`, whose tail call reads five where it reads
  one). `tools/verify_c.py --decompiled` runs them against the original too, but the toolkit's harness
  calls the game's code with arguments of its own, which most functions of the game take for
  pointers and fault on, and loses the XBE's mapping to Windows' address randomisation in long runs:
  the scenarios are the check.
- **The decompiled C calls the recompiled code** (27-10-2026): 2,610 functions in the build (from
  1,333), 0 goto, the menu, the first mission and the save as the references, 60 of 60. A function no
  longer needs every function it calls decompiled: a call of one that stays recompiled (390 of them:
  the x87's, the XDK's, the ones written by hand, the ones that call through a pointer...) goes as the
  recompiled code makes it, the registers it reads in the globals, its arguments on the guest's stack
  under the return address the original pushes (`x86_call`, `src/decompiled/x86.h`), its results
  read back; 4,238 such calls. An entry whose function calls recompiled code puts EBX, EBP, ESI and EDI
  back as they came, as the original's pops did. What such a function reads, writes on some way back
  and on every one, and the arguments it takes, comes from its machine code: `tools/x86/recompiled.py`
  follows each function with ESP (from its start, or from where "and esp, -16" aligned it), EBP as a
  frame and the registers it saves and puts back, per part of register as the core's data flow, its
  callees' summaries worked out together; a call through a pointer by the compiler's convention for
  code it cannot see, dropping what the run saw its targets drop, what the caller drops after it, or
  what was pushed for it (stdcall); the kernel's by xboxrecomp's table of their arguments
  (`stdcall_args_for_ordinal`); the C runtime's `_chkstk`, `__SEH_prolog` and `__SEH_epilog` by what
  they do to their caller's frame; a function that takes the address of its arguments (`vcFormat`,
  `GameObjectSendMessage`) with as many as each caller drops. When it cannot tell, a register is
  "maybe" written, and the C hands the caller's value in and reads it back, which is right either
  way. It knows 4,111 of the game's 5,150 functions; set against the core's data flow for the 1,389
  both see, it never says a register is always written where the core does not, and where they differ
  the core is the one that cannot tell (a register saved inside an if). Not known, and code that calls
  them stays recompiled: the C runtime's x87 helpers that read their caller's caller's frame
  (`sub_001485F1`, 235 functions behind it), DirectSound's pool, whose switch has no guard (170),
  `memmove`'s jumps by tables past where the disassembler ends it (145), and calls through a pointer
  whose arguments cannot be told. Found by halving the new functions against the first mission (it
  stayed in the briefing from frame 1200): `sub_0001166C` is no function but a piece of another's
  code ("pop edi" of a register the code that jumps there saved, then "ret"), which came in once its
  callee no longer had to be decompiled; every function decompiled now has to come out even in its
  own machine code too.
- The decompiled C's noise is counted apart (`tools/noise_report.py`, the decompiled_ kinds), with the
  bridge to the recompiled code: 1,896 functions without a name, 2,057 without a description, 60,814
  registers kept as variables by their names (23.3 a function, 17.6 before the bridge: each call of
  recompiled code hands its registers in and reads its results back by the globals), 666 flags,
  30,806 parameters named arg0 up (11.8 a function, 4.3 before: the arguments of every x86_call), 2,968
  stack slots named by their offset, 11,760 reads and writes at a raw address (4.5 a function, 7.4
  before).
- **The comparisons back** (27-10-2026): flags 12,171 to 664. The lifter binds the registers an
  instruction that sets the flags reads to temporaries (`Lifter.operand`), as the V60's does, so the
  core's condition recovery finds the values compared still holding at the branch: "cmp eax, ebx; jl"
  is `if (eax < ebx)`; "test eax, eax" the flags of EAX itself, `if (eax != 0u)`, not
  `(eax & eax) != 0u`. Left: the borrow idioms ("neg eax; sbb eax, eax", a boolean by the carry) and
  flags a call or another block sets. And a call through a pointer reads no register from the game's
  C and the C runtime's (their callbacks are cdecl), only from the XDK's C++ (ECX, "this"): 4,419
  registers fewer handed to the recompiled code (`GameObjectTypeRelease` alone took ECX and EDX at
  575 calls, for the type callbacks it calls).
- **The arguments where they are** (27-10-2026): stack slots 39,382 to 2,968. A function's argument it
  never changes is read where it came (ARG0 + n), wherever nothing before set that register for a call
  or called, and its copy into the function's own slot goes when no read needs it
  (`arguments.read_in_place`); a word pushed for a call that nothing else reads goes into its ARG
  register where it is pushed, when no call comes in between (`arguments.pass_pushes`): "push 4; push
  edx; call calloc" is `arg1_2 = 4u; arg0_2 = edx;`, not two slots the call reads after. Left: the
  arguments of a call as their own variables (arg0_2 = edx; then the call), 32,675 of them with the
  parameters, since the core's calls read their registers implicitly: putting the values into the call
  needs calls with their arguments as expressions in tools/core, which SegaSonic shares.
- **The game's variables by name in the decompiled C** (27-10-2026): reads and writes at a raw address
  13,918 to 11,760. A place `symbols.txt` names goes by the name `symbols.h` gives it (`emit.GuestNames`):
  `GameObjectTime = vcGameTime;`, an element of an array `D3D__TextureState(3)`, any other place in a
  variable or at a data label by its address, `MEM32(vcDataDir_VA + 0x4u)`; a float or a string by its
  address too, since their C types are no integers. Left: the 11,760 at places of `.data` nothing names
  yet (about 10,000 addresses, most read or written once: structures the game keeps in place, set up
  field by field), which want `var` and `struct` lines. An array's element by a computed index goes by
  name too, when the address is its start plus the index times its elements' size:
  `GameObjectFamilies(edx)`.
- **Parameters and locals by name** (27-10-2026): `symbols.txt` takes SegaSonic's `param FUNCTION REG
  NAME` (a register, eax..., or an argument on the stack, arg0 up) and `local FUNCTION WHERE REG NAME`
  (by the instructions that write it, or "entry"), which `tools/decompile.py` hands the core's writer.
  Eight param lines of the object system (`GameObjectPauseFamily(uint32_t family, uint32_t paused)`)
  took 1,869 arg names out of the C, since the core calls what a caller passes by the callee's name for
  it. Next: the naming itself, in batches (parameters, locals, the game's variables and structures),
  each batch checked by the scenarios; the functions written by hand calling the decompiled ones
  directly; the x87.
- **2,749 functions in the build** (27-10-2026, from 2,610): 139 that called a function taking the
  address of an argument (`vcObjectGet` passes `&name` on, 118 of them; `vcFileSkip`, `vcFormat`...)
  from a caller that drops the arguments later, after more code, had no count for the call. The count
  is now what `tools/x86/recompiled.py` saw pushed for the call since the call before it (the registers
  the caller saved left out), before what the caller drops right after it: six calls of `vcObjectGet`
  in a row, dropped together by one "add esp, 0x30" after the last, each hand it its 2 arguments, not
  the last 12. Of the game's 2,401 functions still out: the x87 (about 1,070, the IR has integers
  only), the stack kept in memory (603: a local whose address is passed on, EBP as a frame), the XDK's,
  Bink's and the ones written by hand (265), callees whose effects `recompiled.py` cannot tell (about
  120), calls and jumps through a pointer (52).
- **2,910 in the build: the stack in memory** (27-10-2026, from 2,749). A function whose stack the core
  cannot turn into slots (a local whose address is handed on, EBP as a frame) keeps it in the guest's
  memory, as the V60's do (stack.MEMORY_SP): its SP is the guest's, `g_esp`, a register the whole
  program shares, and its pushes, pops and locals are `MEM32(g_esp + n)`. It takes its arguments in
  ARG registers as the others do and lays them out over its return address's place as it starts, SP
  put back on every way out (`arguments.in_memory`; as many as `recompiled.py` reads it take, none
  counted by its callers); its calls take their callees' arguments from where it pushed them, and of
  recompiled code it calls only the return address goes on (`x86_call(..., 0)`, `x86_jump` for a jump).
  Found on the way: the core keeps a register the whole program shares live where a function ends only
  when told it is one (`cleanup.eliminate`'s context, and the other passes' too): without it the pops
  and the frame's putting back went, and the menu stopped at its first frame. The noise grows with
  them: 14,020 stack accesses of theirs counted among the memory at a computed address, 18,384
  registers (big functions, 114 each). Left: their frames by name.
- **3,328 in the build: the x87** (28-10-2026, from 2,910; 4,424 of the game's 5,150 lift, from
  3,860). The x87's stack is not a stack in the C: its depth at each instruction is known before the
  code runs (`tools/x86/x87.py`: empty where a function starts and calls, one value left by one that
  hands a float back, the C runtime's helpers taking theirs from it), and st(i) is the register of its
  depth, f0 to f7. 1,010 of the 1,104 functions of the game that use the x87 have a depth at every
  instruction. The core takes floating-point values as 64-bit values with operators of their own
  ("f.something", `tools/core/decompiler/floats.py`), which its integer passes leave alone, and writes
  them as doubles, as the recompiled code keeps the x87's registers: a float loaded as FLD loads it
  (FLOAT_AT: a signaling NaN made quiet), each operation rounded as the control word says
  (x87_round), a value written to a float's memory rounded then (MEMF), the trigonometry and the
  conversions to integers as the recompiled code works them out (`src/decompiled/x86.h`). The compare
  idiom, "fcom; fnstsw ax; test ah, mask; j(n)e or j(n)p", is a branch on the compare's outcome, NaN
  as the x87 has it: `!(f0 <= t1)`, `MEMF(...) != ...`. A call or a jump to the C runtime's _ftol2 is
  the conversion it does (x87_ftol). This first step takes the functions whose x87 stays inside them:
  nothing taken from its stack or left on it, and every call to one that takes and leaves nothing.
  SegaSonic's C comes out of the core as it did, byte for byte. The nine scenarios frame for frame as
  their references. Found on the way: the game's control word is not always the 24 bits of precision
  the Xbox starts with: 0x023F (53 bits) in the missions, which x87_round follows; a "jmp _ftol2" that
  ends a function (the animations' frame count, 0x0011CE20) had its conversion lost, and the missions
  went their own way from frame 2400 (a missile's trail drawn across the screen) until it was the
  conversion too. Left: the functions that take or hand back x87 values (56 hand a float back in
  st(0); their callers with them), the 94 without a depth known, fptan, fsincos, frndint and the like;
  the floats' names (f0 is a register's, not a value's).
- **3,726 in the build: the floats handed back** (28-10-2026, from 3,328; 4,789 of the game's 5,150
  lift, from 4,424). A function that hands back a float in st(0) is C that returns a double (32 of
  them), or hands it back through `double *p_f0` when it hands back registers too (15): its st(0)
  where it returns is FLOAT0, the st(0) of a caller whose stack was empty at the call, the only way the
  game calls one. The recompiled code that calls one finds the float on its stack (the entry pushes it,
  x87_push); a call to one still recompiled takes it off (x87_pop, 244 calls). In the data flow the
  values a function keeps on the x87's stack are its own, since a callee's go above its caller's
  (decompile.py's Flow drops the float registers from what a callee writes, but for the float it hands
  back). Of the 1,008 calls of the 79 functions that hand back a float, none reads EAX after it before
  writing it but one in the C runtime (crt_fload_withFB, past the game's code): they hand back the float
  alone. A function with no x87 code of its own that hands on the float a call left it, or converts it
  with _ftol2, has its depths worked out too, so that its C does with the float what the original does.
  Found on the way: one function the C writer refuses (sub_0001D1A0, which copies a structure onto the
  stack for its callee, newly in reach once its callee lifted) took 459 others out of the build, its
  callers having been written calling its C, and theirs calling them; the build now goes through the
  analysis again without the ones refused, which stay recompiled alone. The nine scenarios frame for
  frame as their references, on the core with SegaSonic's latest (fa3fadc) under it. For a processor
  without floating-point registers the core's change writes the same types as before; it was not run on
  SegaSonic and OutRunners this time (OutRunners' session had its checkout in use). Left of the x87: 73
  functions without a depth known, 19 that call the C runtime's helpers that take their values from the
  stack (_CIacos, _CIpow and their kin), 22 that take floats on the stack themselves, 24 with an
  instruction the depth's walk does not reach, 7 with fnstsw outside a compare, 4 with fptan; the
  floats' names.
- **3,762 in the build: the calls through a pointer** (29-10-2026, from 3,726; 4,896 of the game's 5,150
  lift, from 4,789). A call through a pointer ("call [eax + 0x3A0]", the objects' callbacks and the
  classes' functions) is a call of its own in the C, as the recompiled code makes it: x86_icall finds the
  function at the address by the recompiler's tables (one written by hand, recompiled or decompiled, or
  the kernel's), as RECOMP_ICALL_SAFE_AT does, with its arguments and return address on the guest's
  stack; for the data flow it is code the compiler cannot see, with the convention that comes with it
  (EAX, ECX and EDX written; ECX and EDX read where the functions a run saw it reach read them,
  recompiled.py). It goes in only where what the callee drops is certain, which recompiled.py's
  summaries now keep by the call's address: a kernel function's, the drop the functions a run saw it
  reach agree on, or nothing where the caller drops the arguments itself right after it; a stdcall
  guessed because the function comes out even that way would put the C's frame where the original may
  not have it. Its words: what it drops, when it drops them; what its caller drops after it ("add esp,
  N", "pop ecx"); or what was pushed for it, the registers the caller saved too when the functions seen
  read more (a register passed as it came, ESI holding an object). 49 calls in the C; the recompiled
  code's own, from 897 to 850. The nine scenarios frame for frame as their references. Left: 28
  functions whose calls through a pointer drop what is only a guess, 17 that jump through one; of the
  107 more that lift, 36 more in the build (the rest drop out in the analysis or with their callers, not
  looked into yet).
- **4,259 in the build: the roots of the code not known** (29-10-2026, from 3,762; 4,921 of the game's
  5,150 lift, from 4,896). Of the 71 more that lift, the ones out of the build were the XDK's and Bink's,
  which stay out; what kept the game's own out was the code recompiled.py does not know, which the C
  never calls: 993 of the game's functions, nearly all through a few roots of the C runtime's and the
  XDK's. Now known: the C runtime's x87 helpers _CIacos, _CIasin, _CIpow and _CIfmod, which run on through
  their return address, by MSVC's contract for its intrinsics (their values on the x87's stack, none on
  the guest's, EAX, ECX and EDX theirs to change: 235 functions with them); DirectSound's MemFree, whose
  PoolFree ends in "jmp [ExFreePool]" through the kernel's table, followed as the kernel's function
  returning for it (160); memmove, whose last bytes' table is indexed from -4 to -1 after "sub ecx, 4; jb"
  (141); MSVC's sparse switches, their index a byte of a table of its own (`tools/x86/disassembler.py`:
  sub_0002FAA0, sub_0001A700, D3D_PixelJar_GetSurfaceFormat); frames set below their locals ("lea ebp,
  [esp - 0x54]") put back by "add ebp, 0x54" before "mov esp, ebp"; and the kernel's DbgPrint, reached by
  a jump the stdcall table of xboxrecomp's has no drop for: cdecl, as every call drops its arguments
  right after it, and as many as each call hands it. 429 of the game's functions still not known. Found on
  the way: DbgPrint's arguments counted first by the most a call drops after it, 70 words where one
  caller drops several calls' together ("add esp, 0x118"), made the summaries of the functions that print
  read 70 words of their stack, and three missions went their own way from frame 2640, until each call
  counted them (found by turning the round's changes off one at a time: a build of part of the
  decompiled functions does not test the rest, since a function's signature comes out of its callers
  being decompiled or not); and a byte table its compare does not bound (D3D_LazySetTextureTransform's)
  took the D3D draws and 162 functions out of the build until its entries were read as before. The build
  keeps the functions the C writer refuses (analysis/refused_functions.json) and goes through the
  analysis once. The nine scenarios frame for frame as their references. Left as roots: jumps through a
  pointer whose callers do not all drop the arguments right after (sub_0001EAD0, an object's callback, 33
  functions with it; vcSceneObjectGet, 24), sub_00133FB0, which reads its return address (24).
- **4,332 in the build: the last roots of the code not known** (29-10-2026, from 4,259; 4,922 lift).
  A jump through a pointer is cdecl where one call of its function drops the arguments right after it
  (a function has one convention for all its calls; the others drop them later with another call's:
  sub_0001EAD0, vcSceneObjectGet), its arguments as many as each call hands it. "lea esp, [esp]", the
  compiler's fill before a loop, is nothing to recompiled.py, which took it for the address of the
  return address (sub_00133FB0). 330 of the game's functions not known, from 429, nearly all pieces of
  others the disassembler took for functions of their own, reached by a jump (they return with ESP
  where their owner has it, or hand its return address on). Found on the way: a call of a function that
  counts its arguments by its callers was handed the words pushed for it without the registers the
  caller saved, and a register passed as it came ("push esi; push 0x10") went missing: ambush_hills went
  its own way from frame 2880, goodbye_graystone from 3240. decompile.site_count now takes what the
  caller drops right after the call, else every word pushed for it, never fewer than the callee reads
  (a word more is one it never looks at), for the C runtime's sprintf and its kin too. The nine
  scenarios frame for frame as their references.
- **4,365 in the build: functions with variable arguments whose stack stays in memory** (29-10-2026,
  from 4,332). Of the game's functions that lift and stayed out, 88 took the address of their arguments
  (a variable argument list: GameObjectSendMessage, a message and what goes with it) and kept their stack
  in memory, which lays the arguments out on the guest's stack as it starts, as many as it takes. Such a
  function now lays out the most any call of it hands it (decompile.calls_count, each call counted by
  site_count; none where a call does not say, a jump reaches the function or a run saw it called through
  a pointer), and each call hands it its own words (decompile.escaping_calls), the rest 0, words it
  never looks at. Found on the way: a caller whose stack stays in memory took the most words, past its
  own pushes up to its return address, and the C writer refused 21 functions that were in before; and the
  words a call does not hand left unset made every caller seem to carry its caller's on (2,479 functions
  out of the build) until they were 0 (arguments.unhanded). The nine scenarios frame for frame as their
  references. Of the rest that lift and stay out, some 200 are pieces of other functions; 21 have a frame
  "mov esp, ebp" ends where the scan lost EBP; 23 call code not known; 16 go with a function they call or
  that calls them.
- **4,374 in the build: the C runtime's x87 helpers called from the C** (29-10-2026, from 4,365; 4,932
  lift, from 4,922). A call of _CIacos, _CIasin or _CIfmod, which take their values from the top of the
  x87's stack and leave their result in st(0), is an expression of x86.h's (`f0 = x87_CIacos(0x...u, f0)`):
  the values onto the recompiled code's stack, the deepest first, the recompiled helper run with the
  original's return address under it, its result taken off (x87.lift_crt). 9 calls in the C. _CIpow is
  in no function of the disassembler's own (crt_CIpow_default lies inside another's bounds), and its
  callers stay out. The nine scenarios frame for frame as their references.
- **The data by name, before the functions' names** (30-10-2026; the order arcade-decomp's kit now
  follows, Sebas: the data named and typed before the C, so that the C never reads the program's bytes
  by their address). The decompiled C read 23,536 places at an address (12,974 of them): 17,550 words of
  `.data` (the game's variables), 3,904 floats of `.rdata` (the compiler's constants), 1,014 floats of
  `.data`, some 530 others. First step: a finite float or double the x87 loads from `.rdata`, which the
  XBE's header marks read-only and nothing writes, is its value (`x87.READ_ONLY`), written as the C
  literal in the fewest digits that make that float (`0.033f`; `0.5`, `255.0` without the f where the
  digits are the float exactly, so that no two float literals are worked out as floats in one
  expression: none are). Reads at an address: 23,536 to 19,611. The nine scenarios frame for frame as
  their references. Next: the XBE's bytes classified (code, data, fill), then its tables and variables
  named and typed (symbols.txt `var`, `struct`, `field`), the strings and the integer constants of
  `.rdata`; the functions' names after that.
- **The XBE's bytes classified** (05-11-2026): `tools/coverage.py` gives every byte of every section, as the
  loader lays it out, one class, as arcade-decomp's coverage does for a program ROM: code (the functions'
  bytes), described data (symbols.txt's var lines, jump tables and the byte tables of sparse switches, the
  strings, the constants the code loads from `.rdata` by address with the instruction's width, the words
  that hold a function's entry or a string's start, the kernel's import table, the title's and the saves'
  images and Dolby's program), referenced data (from a place the code reaches up to the next known thing),
  fill (int3, nop, zeros and MSVC's multi-byte nops such as "lea ecx, [ecx+0]" between a function and its
  jump table or the next function; zeros up to a word after described data) and unknown. The game's own is
  its and the engine's code (symbols.txt's file lines: XAPI and the C runtime lie among it in `.text`) and
  the part of `.rdata` and `.data` its code reaches, the linker having put each object's constants and
  variables one after another: a place is the game's when its code (or symbols.txt) reaches it, the
  libraries' when only theirs does, the bytes after it with it. The game's: 1,237,883 bytes of code, none
  unknown; 64,267 described, 898,918 referenced (nearly all of `.data`'s uninitialised part, the game's
  variables), 39,408 fill, 15,284 unknown (12,964 in `.rdata`, 2,320 in `.data`). The libraries': 34,730
  unknown, most of it Bink's, DirectSound's and the C runtime's tables in `.rdata` that their code reaches
  through a register. `tools/noise_report.py` counts the game's unknown and referenced bytes
  (`xbe_unknown_bytes`, `xbe_untyped_bytes`). What the unknown data is: elements of tables the code walks by
  an index (records of 0xA8 bytes from 0x1B00C0, each a mission's, "v602", "v103"...; a run of float
  records in `.rdata` from 0x1922D8; pairs of halfwords from 0x1BA55C) after a string the scanner found
  inside one of them, which ends the referenced run before it; they go once the tables are typed. Left in
  the code: two pieces of XAPI that only an exception's scope table reaches (0x15E21, 0x1601B), counted
  with the libraries. Next: the tables typed (their count and their record's structure), then the
  variables, named in batches by the subsystem whose functions reach them.
- **The core on arcade-decomp's c069e35** (05-11-2026, from a832d1d: the game's state as one structure,
  pointers kept into it, tables by name, counted indexes, the other games' commits). For x86 the only change
  is 16 `unreachable();` after a switch whose every case returns (`src/decompiled/x86.h` defines it as
  `__assume(0)`, as the other games' support headers do); the game's state as a structure is a profile's
  setting (`memory.STATE`) Robotech's does not set yet: the Xbox's memory left behind (below) is that step.
  Counted now: the control flags the structurer keeps where a jump has no other C (`bool L_<address>`,
  `decompiled_control_flags`), 206 in 81 functions; four of those end in a chain of ifs over their flags
  after a switch, which MSVC warns can run off the end without a value (C4715: sub_000A2540,
  sub_000CBD10, sub_000CC0A0, sub_000D4680), where the original's cases always set one of them.
- **Tables of records in place, by their fields** (05-11-2026). A `var` of symbols.txt takes a structure
  for its type: one record in place (`var EntityFamily GameObjectFamily`) or a table of them (`var Levels
  Level[76]`); symbols.h gives the table's address, `NAME_VA`, and each record's, `NAME(i)`, which the
  fields' accessors take. The decompiled C reads a record's field by name where the code reaches it at a
  fixed address or by an index times the record's size (`Level_chapter(Levels(level))`,
  `GameObjectType_size(ReconLightEffectType_VA) = 0x70u;`), a record's address worked out from an index as
  `Levels(level)`, and any address of a place symbols.txt names that the C uses as a value by that name
  (`ecx = Levels_VA;`, `x86_rep_stos32(PlayerFamily_VA, 0u, 0x86u);`): tools/x86/emit.py's GuestNames, and
  the X86Emitter's address_text, the core's hook for an address used as a value (the board's memories and
  ROM of the core's are not the Xbox's). The macros are the numbers they replace, so the C does the same.
  Typed so: the levels (75 and the one that ends them; a level's file, `m101`, which the game loads as
  NAME_f, and its title's number in the string table); the four pads' records (0x210 bytes from 0x2BE140,
  each ending in the pad's last two reads, `read` where vcPadRead writes and `read_before` where the read
  before it is moved; the two arrays of 24 words at 0x60 and 0x120 and the floats before them not named
  yet); the default font's character offsets in their texture cells (vcDefaultFontLefts); and the object
  system's records, which `tools/symbols.py merge` now writes from symbols/registries.json and the type
  lines in a section of its own: each family's GameObjectFamily (13, `EntityFamily`) and the GameObjectType
  of each type with a name (239, `ReconLightEffectType`), which its registering function fills in.
  tools/coverage.py counts a record's named fields as described and the rest of it as referenced; and it
  counts a table a register indexes ("[eax + table]") as a reference too (the font's offsets were unknown
  for that). Measured: reads and writes at a raw address 19,611 to 15,663; data addresses written as
  numbers (a new kind, `decompiled_data_addresses`) 15,513 to 14,047; memory at a computed address
  112,854 to 112,805 and at a named place no field names (a new kind, `decompiled_unnamed_fields`: what was
  a raw address and is now `MEM32(vcPads(1) + 0x78u)`) 30 to 1,720; the XBE's unknown bytes of the game
  15,284 to 14,448 (the levels' records went; the bytes after a typed record that only an earlier
  reference had reached became unknown), untyped 898,918 to 856,201. The nine scenarios frame for frame as
  their references. Left: the 131 types without a name, whose records keep their addresses.
- **The pads by their controls, the vehicles' constants and the names' buffers** (10-11-2026). The pad's
  record is typed whole. `vcPadUpdate` goes through eight pads once a frame, not four (`vcPadInit` clears
  eight, and the table ends where `vcObjectCacheData` starts): the four ports', read with `vcPadRead`, and
  four more that code not read yet fills (0x23D258 to 0x23D270, sub_00111720, sub_001128B0; a recording
  played back, by its looks). Of a pad's last two reads, a byte a control in the engine's own order of 24
  (0 to 3 the sticks' axes, 4 and 5 the sticks pressed in, 6 to 9 the d-pad, 10 and 12 the triggers, 14 to
  17 X A Y B, 18 white, 19 black, 20 START, 21 BACK; 11, 13, 22 and 23 none of the Xbox's), it makes five
  arrays: each control's value as a float (a stick's axis -1 to 1, a button 0 to 1), whether it was
  pressed or released in this frame, whether it was pressed twice within `vcPadDoublePressTime`, and when
  it was pressed. A field for each control in each array, 100 of them, since the game asks for a control
  at a fixed address (3,482 instructions reach the pads' records): `vcPad_pressed_up(vcPads(1))`,
  `FLOAT_AT(vcPad_left_y_VA(vcPads(1)))`. With them the pad's functions by name, in a file of their own
  (engine/pad: `vcPadInit`, `vcPadShutdown`, `vcPadReset`, `vcPadClearPresses`, `vcPadUpdate`,
  `vcPadSetDeadZones`, `vcPadCloseAll`, `vcPadIsOpen`, `vcPadGetHandle`, `vcPadUpdateDevices`), the dead
  zones, the ports' handles and the sticks' calibration (`vcPadCalibrations`). The vehicles: each of the
  four vehicle types keeps 62 constants in `.rdata` after its model's and its shadow's names
  (`VehicleParameters`, no field named yet; its registering function stores each one's address in the
  type's record), and after the four lie the same four again, byte for byte, which no code and no word of
  the image points at: what this file had as records of 0x12C bytes from 0x1922A4 were those copies with
  their strings between them. `tools/coverage.py` counts the rest of a name's buffer as described: the
  zeros after a string the code reaches, up to 16, 32, 64, 128 or 256 bytes from where the code takes it,
  when the next known thing or a -1 comes there (the types' files keep each name in a char[64]; 8,522 of
  the unknown bytes were those zeros). Measured: memory at a named place no field names 1,720 to 684;
  data addresses written as numbers 14,047 to 13,773; reads and writes at a raw address 15,663 to 15,654;
  functions without a name in the decompiled C 3,376 to 3,366; the XBE's unknown bytes of the game 14,448
  to 3,841, untyped 856,201 to 853,701. The nine scenarios frame for frame as their references;
  `tools/verify_c.py` 209 vectors, 0 different. `tools/decompile.py build` took 28 minutes with another
  project's decompilation running beside it. Left: a pad's control reached by a pad's offset worked out
  before (`MEM32(eax_2 + vcPad_pressed_start_VA(vcPads_VA))`, `MEM8(eax_2 + (vcPads_VA + 0x1E6u))` for
  `read_before[6]`: the emitter names a field's start, not a place inside an array field, and takes an
  index for a record's only where it sees the multiplication); the floats through `FLOAT_AT` of a
  field's address, not the field; `VehicleParameters`' fields, from the vehicles' state machine; the
  pads' recording; and the unknown bytes that are left: the -1 and the word after each name's buffer
  (172 runs of 4 bytes: the effects' and sounds' references, a name and the handle found for it), the
  tables in `.data` that sub_0012C5C0 walks up to 0x1BA66C (pairs of halfwords, by their looks the edges
  between the points of rings of 5 and of 9; the function is not read yet), the tables of words at
  0x1B9974 and 0x1B99D8, and constants nothing reaches by an address after a name (0x18FF60, the runs of
  33 to 37 bytes from 0x1930C1 and 0x19394D).
- **What the types get by name, and the players** (10-11-2026). Measured first: of the decompiled C's 15,654
  reads and writes at a raw address (10,523 addresses), 7,281 are in game/entities' functions, 2,279 in
  game/unsorted's, 1,521 in the weapons', 1,310 in the screens' and under 500 in all the engine's; 4,171 in
  the types' `X_Register` and 2,197 in their `X_Startup`. Named in this round, 179 `var` lines: what 82
  types get by name in their `X_Startup` and keep at a fixed place until their `X_Shutdown` (176: 78 numbers
  of a model's node, 24 scenes, 22 materials, 16 objects of a model, 10 sounds, 10 first objects of a scene,
  6 motions, 4 textures, 3 particle systems, and three tables the type walks as one: `SumoPackWeaponModels`
  15, `SuperVeritechPackWeaponModels` 5, `CiviliansNodeMotions` 4), by the type, the name asked for and what
  it is (`MacIIModel`, `FighterPodFrontGunNode`, `PauseScreenCursorSound`); and the players: `Players` (each
  player's object, a handle of the Player family; 201 places in the C), `PlayerCount` (38) and `PlayerPorts`
  (the pad's port each plays with; 27). Read for it: what the object system's classes are by number (1
  vcTexture, 2 vcMaterial, 8 vcSceneExport, 9 vcMotionFiles, 10 vcMultiSub, 11 vcParticleSystem, 12
  vcMultiSubObject, 15 vcSnd, 29 vcSound) and the four functions that get these, not named yet: sub_00121DF0
  (a new vcMultiSubObject from the vcMultiSub of a name), sub_0011EA70 (the number of a model's node, by its
  name; -1 for none), sub_0010E920 (a new vcSound from the vcSnd of a name), sub_00133CF0 (the first object
  of a scene). Left without a line, 95 of the 292 found: the first word of something larger, which is
  whatever the C hands on the address of or has bytes after it nothing else reaches (the screens' textures,
  each the start of a record of 0x3C bytes that sub_00126A10, sub_00126CE0 and sub_00126D00 take; the
  effects' particle systems and the veritechs' models, each the start of what the type's objects share,
  which a function of the type hands back the address of; the turrets' four motions, the record their
  parameters point at); a name a type stores at several places; and what functions without a name get (193
  places). The emitter (`tools/x86/emit.py`, GuestNames): a place inside an array field goes by the field
  (`MEM8(eax + (vcPad_read_before_VA(vcPads_VA) + 0x9u))`, 77 places), and a 16-bit read of the high half
  of a 32-bit variable is the variable shifted (`vcClassByType(((uint16_t)(ZenScoutShipScene >> 16)))`: a
  handle's class). Measured: reads and writes at a raw address 15,654 to 14,778; data addresses written as
  numbers 13,773 to 13,736; memory at a computed address 112,797 to 112,779; memory at a named place no
  field names 684, as before; the XBE's untyped bytes of the game 853,701 to 852,889, its unknown bytes
  3,841 to 3,845: the word at 0x1BC994, between `PlayerCount` and `EntityFamily`, which no instruction of
  the program touches and was counted as reached only for lying after 0x1BC990. The nine scenarios frame for
  frame as their references; `tools/verify_c.py` 209 vectors, 0 different. `tools/decompile.py build` twice, 28 minutes each (the first with the 292, which
  made 12,672 bytes unknown after the words that start something larger). Left, by what removes the most:
  the entities' records of 65 pointers (61 types' `X_Register` clear and fill one, 0x104 bytes: 62 pointers
  to the type's constants in `.rdata`, +0x34 to its target node's number, +0xC0 to its record of motions,
  +0x100 to another record of its own; an entity's first word points at its type's; about 3,900 reads; some
  35 of the 65 offsets have a reader in the decompiled C and no more than a dozen say what the constant is:
  hit points at +0x00 by its looks, 1000, 100 and 250 at +0x18 to +0x20 for every type), which wants the
  mechs' state machine (0x6A180, not lifted) read; the mechs' records of motions (0x55 words, 36 handles
  from +0x58, each stored and released by a statement of its own: slide back, run back, idle, idle or alarm,
  walk, run, slide forward, slide left, strafe left, strafe right, slide right, turn in place left, turn in
  place, up, land soft, land, five more "up", five "fall", run back, run, strafe left, strafe right, alert
  pose, alarm, the two turns in alarm, two with no name; about 2,300 reads with the Shutdowns); the weapons'
  records (27 words a type) and the effects' (14); the screens' records of 0x3C bytes; and the most-read
  addresses still raw: 0x1EAB20 to 0x1EAB2C (205 reads, the main menu's state), 0x1EA7F4 (96, floats),
  0x2B5E60 (38), 0x219A04 (36), 0x1BC760 (35), 0x1EA5F8 (32), 0x1B0A64 (30).
- **The sprites, the menus' sounds and the floats by name** (11-11-2026). An image drawn on the screen is a
  record of 0x3C bytes, read whole from the ten functions of the engine that take one and typed as
  `vcSprite`: its texture, its width and height, where it hangs from the place it is drawn at (`offset_x`,
  `offset_y`: half its size back when centred), a scale, the texture's coordinates of its four edges and a
  colour for each corner; the word at +4 nothing reads. The functions, not named yet: sub_00126D20 (sets
  one up: a texture, a width, a height, the whole texture, white), sub_00126D90 (a part of a texture, from a
  rectangle in texels, flipped across or down if asked), sub_00126C90 (its texture), sub_00126CC0 (its
  offset), sub_00126CE0 (centred), sub_00126D00 (its four colours the same), sub_00126C40 (a copy),
  sub_00126C70 (lets go of its texture), sub_00126890 (draws it at a place, if any of it is on the screen),
  sub_00126A10 (draws it turned by an angle in degrees). 200 sprites lie at fixed addresses (624 reads at a
  raw address inside them); 19 have a line, the ones of types with a name whose texture, got by name, says
  which each is (`PauseScreenGUIPauseHeaderSprite`, `PickupReticleElementPickUpRet04Sprite`). The menus'
  sounds: the screens' code asks for one by setting a word, and the screen on top plays its own sound for it
  and clears the word: `MenuCursorSoundAsked`, `MenuCancelSoundAsked`, `MenuConfirmSoundAsked` (55, 76 and
  59 places in the C; each screen keeps cursor.wav, Cancel_Back_S.wav and Confirm_S.wav in that order).
  The mission complete screen's `MissionCompleteScreenLineY` and `MissionCompleteScreenLineX`: where it
  writes its next line, each line moving the next down by its height. The emitter
  (`tools/x86/emit.py`, GuestNames.float_place): a float symbols.txt names (a variable or an element of an
  array of f32, an f32 field of a record in place, at a fixed address or by a table's index) is read as its
  value, `(double)vcPad_left_x(vcPads(0))`, and written by its name, `MissionCompleteScreenLineY =
  (float)x87_round(...)`, where it was `FLOAT_AT(vcPad_left_x_VA(vcPads(0)))` and `MEMF(...)`: the
  conversion to a double makes a signaling NaN quiet as FLD does (x86.h's x87_float), and the value goes
  into the arithmetic as a double, as before. 708 reads of a float by name, 647 of them the pads'.
  Measured: reads and writes at a raw address 14,778 to 14,392; memory at a named place no field names 684
  to 65 (what is left: a float's bits moved as a word, `MEM32(vcSprite_width_VA(...))`, and the screen's
  and the viewport's rectangles reached past their first word); data addresses written as numbers 13,736
  to 13,651; the XBE's untyped bytes of the game 852,889 to 851,805, its unknown bytes 3,845, as before.
  The nine scenarios frame for frame as their references; `tools/verify_c.py` 209 vectors, 0 different.
  Left: the other 181 sprites (a screen's several cut from one texture, each to be named for what it
  shows; the ones of types without a name; the two headings with a word after their sprite that nothing
  reaches, at 0x1E6420 and 0x20FED0); the mission complete screen's other statics (two tables of 7 words
  from 0x1EA7B4 and 0x1EA7D0, a float at 0x1EA7FC it prints); 0x2BF2F4 and 0x2BF2F8 (45 reads: the right
  edge its lines end 5 pixels before, by its looks); and the floats of `.data` to name now that a float
  goes by its name (about 1,000 reads through `FLOAT_AT` of a raw address).
- **Ghidra for reading, and the entities' record read with it** (11-11-2026, Sebas: Ghidra alone, headless,
  as a reading aid; its C never goes into the build). The scripts are console-decomp's since 29-11-2026
  (`tools/console/xbox/ghidra/`, `tools/console/xbox/docs/ghidra.md`; `tools/ghidra/prepare.py` here runs its `prepare.py`
  and writes `types.txt`): `prepare.py` writes the XBE's
  sections as one flat image at their addresses and the list of function starts and names;
  `XboxSeed.java` marks them before the analysis and turns the analysis of non-returning functions off
  (Ghidra took GameObjectFromHandle, vcObjectRelease and twelve more for functions that never return and
  ended their callers at the call); `XboxDecompileAll.java` writes every function's C to
  `analysis/ghidra/out/all.c` (6,598 functions, one not decompiled; the import and the analysis take 32
  seconds); `show.py` prints some functions of it and `readers.py` lists who reads each word of the record
  an object's first word points at. No XBE loader is needed (BinaryLoader at 0x11000, x86:LE:32:default,
  the windows compiler spec); Ghidra 12.2 at `D:\ghidra`, a JDK of 25 or newer. What it adds: the 2,200
  functions tools/decompile.py does not lift, as C. 48 of the 65 words of the entities' record have a
  reader in it, against 35 in the project's own C. Read so far (each word a pointer to the constant, but
  for the three that point at other things): +0x00 the hit points (an entity's own count starts from it,
  and the damage that finishes it is this times a factor); +0x2C the mass (a change of speed times it is
  the force; a collision's damage is speed times it); +0x30 the radius (the box around its position, how
  near counts as arrived, two radii summed for a collision); +0x34 points at the number of the model's
  node "target"; +0x38 and +0x3C the forces that speed it up and stop it forward, +0x40 and +0x44 up and
  down, +0x48 and +0x4C sideways (sub_0004EDB0 works out, for each of its three axes, the force that takes
  its speed to the top speed times what the entity asks for at +0x20, +0x28 and +0x24, and keeps it within
  the second of the pair where it goes against the speed, the first otherwise); +0x50 what the top speeds
  are multiplied by, and +0x54 what those limits are, while it boosts (the entity's +0x2C above 0); +0x68 and +0x6C the top speed forward and backward;
  +0x70 the top speed up and down and +0x74 sideways (its speed along each of its axes over these is what
  it keeps at +0x20 to +0x28); +0x78 the speed it starts at (over +0x68; 100 for the pod officer, 0 for
  the rest); +0xC0 points at its record of motions; +0xC4, +0xCC and +0xD0 the camera's place behind it
  (added to the player's own, the first doubled with two players), +0xD4 a count of at most 60 for the
  camera and +0xD8 to +0xE4 two pairs for its two angles; +0xEC the angle in degrees of the cone ahead of
  it a point is tested against (120, 90, 160); +0xF0 the chance it blows up when its death's motion ends
  (it goes on to fade otherwise), +0xF4 the milliseconds it waits after that motion before either (its
  state's timer is the motion's length plus this), +0xF8 the milliseconds its remains take to fade; +0x100 points at its
  record of death motions (two lists of pairs, a motion and how many times it plays, counted at +4 and +8,
  from +0x84 and +0x94; one is picked at random). Not read yet: +0x04 (0 for every type), +0x08, +0x10 and
  +0x18 (copied to the entity at +0xA8, +0xB0 and +0x178 when it is set up), +0x24 and +0x28 (a value
  scaled by a factor of the entity's side, sub_0002D450), +0x64 (a limit of the vector at +0x78), +0xB0 and
  +0xB8, +0xE8 (a flag), +0xFC, and the 17 with no reader. The words from +0x0C to +0x2C also show
  readers that are another record's (sub_000218F0 copies them from an object that is not an entity: the
  weapons' record, by its looks). `XboxTypes.java` gives Ghidra what the project knows, from the `types.txt` `prepare.py` writes:
  symbols.txt's 19 structures and 538 variables at their addresses, and the registers and stack arguments
  of the 1,607 functions that take a register (`analysis/decompiled_signatures.json`, less the four a
  function only saves). In its C of the whole program: a field by its name 461 to 5,699 times
  (`vcPads[0].pressed_a`), `unaff_` registers 14,432 to 10,263, `in_E..` 5,305 to 2,420, addresses as
  `DAT_` 50,876 to 44,825. Next for Ghidra: the entities' record and the entity itself as structures, with
  the types' callbacks' second argument as a pointer to one, so that it writes those fields through
  pointers by name; and each round's new names (run `prepare.py` and the three scripts again).
- **The entities' record typed: `EntitySpec`** (11-11-2026). The record of 65 words an entity's first word
  points at is a structure, with the 21 fields read so far (above: `hit_points`, `mass`, `radius`,
  `target_node`, the six forces `thrust`, `brake` and their `_vertical` and `_sideways`, `boost`,
  `boost_force`, the four top speeds `speed_forward`, `speed_backward`, `speed_vertical`,
  `speed_sideways`, `motions`, `explode_chance`, `death_wait`, `fade_time`, `death_motions`), each a
  pointer to the constant, and the records of the 48 types with a name are in place (`MacIISpec`,
  `GladiatorSpec`): `EntitySpec_hit_points(MacIISpec_VA) = 0x19DB24u;` where it was
  `MEM32(0x208618u) = 0x19DB24u;`. Measured: reads and writes at a raw address 14,392 to 11,519; memory
  at a named place no field names 65 to 2,009, as it was meant to: the 44 words nobody has read yet, in 48
  records (`MEM32(MacIISpec_VA + 0x4u)`), each of which goes by its name in all of them once it is read;
  data addresses written as numbers 13,651 to 13,565; the XBE's untyped bytes 851,805 to 847,773, its
  unknown bytes 3,845, as before. `tools/verify_c.py` 209 vectors, 0 different. The nine scenarios frame
  for frame as their references, two of them (ambush_hills from frame 2520, besieged from 2760) only on a
  second run alone: the first went beside another project's decompilation. `tools/decompile.py build` now
  ends with the seconds each of its four stages took (the analysis, each function tidied, the typing, each
  function written), to see what of its 28 minutes can be shared among processes or kept between builds
  (a change of names only changes the last stage); what of that falls in `tools/core` goes to
  arcade-decomp first. Left: the 13 records of types without a name and the player's veritech's
  (0x1EB740); the constants themselves, each type's block in `.rdata` that these words point at (the
  vehicles' are `VehicleParameters`), which the same field names would type; the 44 words not read; the
  weapons' record (19 words a type, 18 types with a name, with 7 more words before it; an object that is
  not an entity points at it the same way) and the effects'.
- **`tools/decompile.py build` from 26 minutes to 2 and a quarter, or 10 and a half** (11-11-2026, Sebas:
  under 10). Measured first, by stage: the analysis of the whole program 1,360 s of 1,534 (the data flow,
  solved five times, 80 % of it), each function tidied 89 s, the typing 25 s, each function written 60 s.
  Three things, each leaving `src/decompiled` byte for byte as it was: (1) the analysis is kept
  (`analysis/decompile_analysis.pickle`, 61 MB, the tool's own file) and read by the next build when
  nothing it is worked out from has changed (`analysis_key`: the XBE and what the disassembler found, the
  functions' names and files, the ones left recompiled, the calls through a pointer seen, and the code of
  the analysis; not symbols.txt's variables, structures and fields, nor the code that only writes the C):
  a round of names or of the emitter takes 136 s; `--fresh` works it out again. (2) The data flow goes
  through a function again only where its summary can come out different (`Flow.solve_summaries`: the
  summaries it looked up, what is live where it ends, its code or the summary kept has changed), in the
  core's order, each seeing what it sees in the core's rounds: 280,000 times a function is gone through
  to 32,875, every summary, signature and exit the same as before (compared one by one). (3) Python 3.14
  in place of 3.10 (1.28 times as fast, the same C) with its own compiler on (`PYTHON_JIT=1`, which the
  tool sets by itself; an eighth less): run it as `py -3.14 tools/decompile.py build`, the launcher's
  default being the free-threaded 3.14t, which has no such compiler and is slower. A build that works the
  analysis out: 625 s (lifting 46, the calls' summaries 91, the data flow 307, each function tidied 51,
  the typing 16, written 40). Tried and left out: the writing shared among six processes (slower, and a
  prototype's widths are known only to the process that wrote the function); threads on 3.14t (the
  structurer keeps its modes in the module's globals). The data flow's part is in the core since
  (`decompiler/dataflow.py`, `Program.solve_summaries`; arcade-decomp's branch `faster-summaries`, 59b4f57,
  on c069e35, which `tools/core` points at), for the other games, whose C has to come out the same before
  it joins arcade-decomp's main; Robotech's own Flow keeps only what is the x87's. Left: what is left of
  the analysis is the calls' summaries (91 s) and the data flow's three solves after the first.
- **The entity types' constants: `EntityConstants`** (11-11-2026). What an `EntitySpec`'s words point at
  is a record too: each type's file keeps its constants one after another in `.rdata` (the mass, the
  radius, the hit points, the forces, the top speeds...), and 35 of the 40 types with a name and a whole
  record lay them out the same where a field of the record has a name (0xF4 bytes from the mass; two
  words nobody has read swap places in 8 of them). `EntityConstants`, 19 fields with `EntitySpec`'s names
  and their own types (floats, but `death_wait`, `fade_time` and `camera_lag`, counts), and each of the 35
  types' blocks in place (`MacIIConstants`): `EntitySpec_hit_points(MacIISpec_VA) =
  EntityConstants_hit_points_VA(MacIIConstants_VA);`. Not typed: ZenCruiserTurret1, ZenReEntryPod,
  ZenReconShip, ZenShuttle and SeaSergeant, which keep constants of their own among them (two after the
  radius in four, three before the mass in one). Read with Ghidra and named in `EntitySpec`: `camera_lag`
  (+0xD4), how many of the entity's last places the camera's is the mean of (sub_000213A0 keeps them, 60 at
  most, in what the player's camera works on). Still not told apart there: +0xC4, +0xCC and +0xD0, three
  values the camera's own move towards step by step (the first doubled with two players), and +0xD8 to
  +0xE4, two pairs for the two angles it turns by towards what the entity aims at (sub_00021700).
  Measured: data addresses written as numbers 13,565 to 11,430; memory at a named place no field names
  2,009 to 1,965; the XBE's untyped bytes 847,773 to 845,024, its unknown bytes 3,845 to 3,839; reads at a
  raw address 11,519, as before. `tools/verify_c.py` 209 vectors, 0 different. The nine scenarios frame
  for frame as their references, `training` (from frame 2400) only on a second run alone. The round took
  6 minutes 22 seconds from symbols.txt to the executable (the analysis read from the build before).
  Two things seen under another project's decompilation running beside: a scenario of play differs in its
  last frames (ambush_hills, besieged, training so far) and comes out right when run again alone; and
  `verify_c.py` run right after another run of the title says "0 function vectors", which is no
  comparison, not a pass: run it again.
- **The mechs' records of motions, looked at with Ghidra and not typed** (11-11-2026). `EntitySpec`'s
  `motions` (+0xC0) does not always point at the record of 0x55 words: ZenReconShip, ZenShuttle and
  SeaSergeant point it at one of two records of 0x30 bytes of their own, by their state; the one function
  of the shared code that goes through it, sub_000417F0, plays the motion at its +0x28 or its +0x2C
  (sub_001206A0) by whether the entity holds something (its +0x190). Of the mechs' record, the 36
  handles from +0x58 are touched at a fixed address only by each type's Startup and Shutdown
  (`tools/console/xbox/ghidra/through.py` and a search of Ghidra's C for each word: no function reads them by a number
  times 4, nor through the entity's +0x27C but for Excalibur's alert pose, +0xD0, at +0x1D8 of what its
  type's objects share): how the game reaches a motion when it plays one is not found yet, so the slots
  have only the names of what the types load into them (17 of the 36 agree: slide back, run back, idle,
  walk, run, slide forward, slide left, strafe left, strafe right, slide right, turn in place left, turn
  in place, up, land soft, land, alert pose, alarm). Left as it is until the reader is found: a record
  typed with the other 19 unnamed would only move 500 reads to "no field names". Where to look: what
  sub_0011E770 and sub_0011E970 do with the model and the records Startup builds on its stack, and the
  entity's +0x2C8 (`MEM32(eax + 0x2C8u) = ecx_2 + 0x8F4u` where a veritech is made).
- **The Entity types without a name, looked at; one named** (11-11-2026). 17 of the family's 74 have none.
  `RepCollisionHull` (Entity 34) is named as its three siblings are, by the scene it gets
  (rep_collision_hull), with its record (`RepCollisionHullSpec`), its constants, laid out as most
  (`RepCollisionHullConstants`) and its scene; the word between its type's record and its record
  (0x204744), which nothing touches, is 4 more unknown bytes. The other 16, and why not yet: the
  veritechs 26 and 58 (the model VF-1AX; 58's Startup also gets 491.wav) and 29, 56 and 57 (VF-1SX): their
  registering functions are the same but for the type's number, its block of data and which of two
  functions sets the block up (sub_0005C300 for the S ones, the M ones' too; sub_00061FA0 for the A
  ones), and no code tests their type's number (26 once, in sub_00101A50): what tells them apart is which
  level uses which, in the levels' files, whose format is not read (26 to 29 are registered as A, B, J, S,
  by B's and J's names the X set's own A and S; not taken for certain). The Excaliburs 31, 54 and 64
  beside Excalibur (12): the same Startup but for 520.wav in 54's. The female power armours 24 and 35
  (the state machine `FemalePowerArmor_StateMachine`; 24's number is tested in 13 places) and a second
  male one, 55. The missiles 70 and 72 (the scene rdf_light_missile) and 71 and 73 (rdf_heavy_missile),
  two of each, to be named by what fires them, as their four named siblings were. And type 1 (the first
  object of the scene rdf_heavy_missile, 620 bytes, a state machine of its own): the code tests for its
  number in 32 places; where a mech takes hold of something (sub_000417F0) it is held by another node
  than the rest (+0xFE4 of what the mech's type shares, not +0xFE0): something a mech carries, by its
  looks. Measured: functions without a name in the decompiled C 3,366 to 3,362; reads at a raw address
  11,519 to 11,442; data addresses written as numbers 11,430 to 11,366; memory at a named place no field
  names 1,965 to 2,008 (its record's unread words); the XBE's unknown bytes 3,839 to 3,843. `verify_c.py`
  209 vectors, 0 different; the nine scenarios frame for frame as their references, at the first run.
  With a function named the analysis is worked out again: 13 minutes for `decompile.py build` with two
  other decompilations running beside, 17 for the whole round.
- **The weapons' records and the missiles': `WeaponSpec`, `GunSpec`, `MissileSpec`** (11-11-2026). Checked
  first, over the decompiled C: 24 functions clear a record of 19 words, and they are two records. What
  was not as it looked: a weapon's first word does not point at the record of 19 but at the 7 words before
  it. Every type of the Weapon family (43 registered) starts what its objects share with those 7 words,
  each pointing at a constant of the type: the family's own record, `WeaponSpec`. The type's own function
  hands back its address (sub_000CCD60 for RaiderXMachineGunWeapon) and the weapon's creation stores it in
  the weapon's first word and its +0x1C (sub_00101B70 for the guns, by the type's number; sub_00100880 for
  the heavy cannons). After it each kind of weapon keeps a record of its own: 19 words in the 16 guns
  (`GunSpec`: their shots are the particles of a vcBeamParticleSystem, fired in bursts; one state machine,
  0x101DD0), 11 in the five heavy cannons, 13 in the four turret cannons, 12 in six types without a name,
  none in the launchers, the packs and the flares. A missile's record of 19 words (`MissileSpec`) lies
  just before its `EntitySpec`: the missile keeps its address at +0x26C and +0x274 (sub_0005B460, by the
  type's number) and its first word points 0x4C bytes on (sub_00059620). How each field was told, with
  Ghidra's C: `WeaponSpec` `cost` (+0x00) and `reload` (+0x0C) in sub_00028320, which lets a shot go when
  more than `reload` milliseconds have passed since the weapon's last and the energy the weapon draws on,
  less `cost` times a factor, is not below 0 (the callers take it away: sub_00100360, sub_00100CF0);
  `range` (+0x08) is the length of the ray a heavy cannon's shot is tested along (sub_00100460); `damage`
  (+0x10) is the third word of the message 0xF001 to what a shot hits (sub_00100460, sub_00100B70,
  sub_000C9120) and what sub_0001B3E0 shares out around; `speed` (+0x14) is what sub_00019D60 leads the
  target by (it solves for when a shot of that speed meets a target at its velocity; sub_000286B0) and
  what a gun's shot leaves with, along the aim, added to its owner's velocity (sub_00100DC0 and the three
  after it); `alert_radius` (+0x18) is handed to sub_0001B230, which sends a record of kind 3 with where
  the shot hit to every entity of the other side with an AI (the list at 0x2AEB60) nearer than it.
  `GunSpec`: `aim_angle` (+0x00) is the angle in degrees whose tangent, times the distance, bounds how far
  from where the gun points sub_000286B0 turns the shot towards the target; `shots` (+0x18) is how many
  particles the beam system is made for (sub_00139780), `life` (+0x1C) its +0x110, which a new particle's
  time left starts from (sub_00137C50), `length` (+0x24) its +0x160, where a particle's streak stops
  growing, `color` (+0x2C) three floats sub_00101B70 packs into the system's colour; `shot_gap`, `burst_gap`
  and `burst_shots` (+0x34, +0x3C, +0x44) with a `_random` after each (a random amount up to it, more or
  less) are the time to the burst's next shot, the time to the next burst and the shots of a burst
  (sub_001018E0, sub_00101A00); `damage`, `cost`, `range`, `reload` and `speed` point at the constants
  `WeaponSpec`'s do. `MissileSpec`: `speed`, `mass` and `thrust` (+0x00, +0x04, +0x08) in sub_00059B60 and
  sub_0005A250 (it steers with the force that takes its velocity to `speed` towards where it will meet its
  target, at most `thrust`; a force over `mass` is what its velocity changes by; over `speed` it is cut to
  it; with no target `thrust` pushes it straight on); `damage` (+0x10) the message's third word and
  `blast_inner`, `blast_outer` (+0x3C, +0x40) what sub_0001B3E0 gets with it: every entity nearer than the
  outer one gets the damage, all of it within the inner one, falling to nothing between them
  (sub_0005A410); `life` (+0x14) is the timer of its flying state, at whose end it goes (sub_0005B6D0);
  `steer_interval` (+0x18) the milliseconds to the next time it works out its steering (sub_0005AB50);
  `launch_speed` and `launch_speed_random` (+0x1C, +0x20) the part of `speed` it is given forward when
  launched (sub_0005AC60); `swing`, `swing_time` and `turn_time` (+0x30 to +0x38) how far each warhead
  goes off the path, the time of a swing and of a turn round it (set in sub_0005AFB0, used in
  sub_0005A410); `alert_radius` (+0x48) as the weapons'. The constants: a gun type's are 0xD8 bytes laid
  out the same in the 16 (`GunConstants`, with the names of its material and its sound, 64 bytes each,
  among them: `GunConstants_sound_VA(RaiderXMachineGunWeaponConstants_VA)` where the Startup had
  0x1A4770), a missile type's 19 words one after another, the same in the 8 (`MissileConstants`). In
  place: the `WeaponSpec` of the 30 weapon types with a name, the `GunSpec` and `GunConstants` of the 14
  guns with one, the `MissileSpec` and `MissileConstants` of the 4 missiles with one (66 lines). Measured:
  reads at a raw address 11,442 to 10,899; data addresses written as numbers 11,366 to 10,816; memory at a
  named place no field names 2,008 to 2,100, the 92 words not read: `WeaponSpec`'s +0x04 in 30 records (0
  for the guns, 300 for the heavy cannons, 150 or 750 for the launchers), `GunSpec`'s +0x0C (the same
  constant), +0x28 (0.2 to 0.4, handed over with each shot and kept in the particle) and +0x30 (250 or
  500) in 14, `MissileSpec`'s +0x0C (150 to 400), +0x24, +0x28 and +0x2C (16, 1600 and 4500 as `swing`,
  `swing_time` and `turn_time`; the first two are kept in the missile at +0x280 and +0x288, whose reader
  was not found) and +0x44 (0.25: what its steering is scaled by, with a push sideways, while its target is behind
  it) in 4; the XBE's untyped bytes 844,788 to 841,723, its unknown bytes 3,843 to 3,831 (three bytes of a
  constant in each of the four missiles, now inside a record). `tools/verify_c.py` 209 vectors, 0
  different, at the second and third runs: the first after the build said 176 vectors with 32 different
  (another flavour of the fluke: fewer vectors from the title, not 0). The nine scenarios frame for frame
  as their references, `training` (17 of its 30 frames, from frame 1560) only on a second run alone:
  another project's decompilation was running beside. The round took 2 minutes 56 seconds of
  `decompile.py build` (the analysis read from the build before) and 3 minutes 13 of compiling. Left: the heavy cannons', the
  turret cannons' and the six unnamed types' own records; the other weapon types' constants (their
  `WeaponSpec` words still point at numbers); the two guns and four missiles without a name; the words
  above; what follows the records in what a type's objects share (a gun's sound at +0x6C and the two
  effect types it makes at +0xB4 and +0xB8, a missile's at +0x150 on).
- **The heavy cannons', the turret cannons' and the launchers'** (11-11-2026). The other weapon kinds'
  own records, read the same way. The five heavy cannons (Weapon 39, 40, 42, 43, 44; the railgun is one;
  creation sub_00100880, state machine 0x100A10) keep 11 words after their `WeaponSpec`:
  `HeavyCannonSpec`. Their shot is a ray, not a particle: fired (sub_00100360: the muzzle's effect, the
  energy taken), the weapon waits `shot_delay` (+0x20) milliseconds as its state's timer and then tests
  the ray and shows the trail (sub_00100820, sub_00100460). The trail is a vcGeometryTrail whose +0xE4,
  +0xE8 and +0xF0 the creation fills from the record: `trail_life` (+0x18), the milliseconds each of its
  points starts with and loses as time passes (vcGeometryTrail_InUse); `trail_fade` (+0x1C), below which a
  point's time left makes it fainter, and `trail_width` (+0x24), how far each edge is put from the middle
  (the drawing, sub_001465B0); `color` (+0x28) three floats packed into its +0x118; `aim_angle` (+0x00) as
  the guns', handed to sub_000286B0. The four turret cannons (Weapon 36, 37, 38, 45; creation sub_000F4030,
  state machine 0xF43F0) keep 13: `TurretCannonSpec`. Their shots are a beam system's particles as the
  guns', one a shot: `shots` (+0x1C), `life` (+0x20), `length` (+0x28) and `color` (+0x30) go where the
  guns' go (sub_00139780, the system's +0x110, +0x160 and +0x138), `speed` (+0x24) times the aim plus
  the owner's velocity is the shot's (sub_000F4210), `aim_angle` (+0x00) in sub_000F3EA0; a hit of theirs
  does not carry the whole damage but the damage over the frames the streak takes to pass (`length` over
  `speed` times 0.033; sub_000F3D10). Both kinds' constants are laid out the same in all of the kind (0xC0
  bytes in the five, 0xC8 in the four), with the material's and the sound's names: `HeavyCannonConstants`,
  `TurretCannonConstants`. The eight launchers and the flares' weapon have no record but the `WeaponSpec`
  and six constants each, one type after another: `LauncherConstants`. In place for the types with a name:
  4 heavy cannons, 4 turret cannons, 4 launchers and the flares' (21 lines); every word of a named gun's,
  heavy cannon's, turret cannon's and launcher's `WeaponSpec` now points at a place with a name. Measured:
  reads at a raw address 10,899 to 10,803; data addresses written as numbers 10,816 to 10,610; memory at
  a named place no field names 2,100 to 2,116, the 16 words not read: `HeavyCannonSpec`'s +0x0C in 4 (the
  constant of `WeaponSpec`'s second word), `TurretCannonSpec`'s +0x0C (the same), +0x18 (250 to 1500
  milliseconds: sub_000F3F40 hands it to the weapon's owner, which adds it to the time when the cannon
  has fired and keeps it at its +0x270) and +0x2C (0.75 to 2, kept in the particle as `GunSpec`'s +0x28)
  in 4; the XBE's untyped bytes 841,723 to 840,874, its unknown bytes 3,831, as before.
  `tools/verify_c.py` 209 vectors, 0 different, twice. The nine scenarios frame for frame as their references, at the first
  run. Left: `WeaponSpec`'s second word,
  which no reader of a weapon's was found for (the two found at that offset walk the Item family); the
  six types without a name with 12 words of their own (records at 0x220574 to 0x2209D4, creation
  sub_000D16B0) and the fifth heavy cannon, the two guns and the four launchers without one; MacIICannon,
  whose code reads its constants at their addresses (0x1A3CF0 on: 60 and 180 at +0xBC and +0xC0 are the
  radii sub_0001B3E0 gets), and the two packs, whose constants are many more than the five their
  `WeaponSpec` points at.
- **The chunks' record: `ChunksSpec`** (11-11-2026). Measured first where the reads at a raw address
  are (10,803): 7,102 in functions without a name; of the types with one, Entity 2,372 (1,110 in the
  Startups and 1,026 in the Shutdowns: the mechs' motions), Effect 620, Weapon 427 (380 of them in the two
  packs' Startups, which fill by hand two records of where each pack's missiles leave from: nodes, counts
  and three floats a tube), the rest under 50 each. Of the effects' 620, 208 were one record: the 16
  types of ChunksEffect_StateMachine (the characters' and the Cyclops's damage chunks, Chunk1's three
  sizes) clear and fill 13 words each. What a type's objects share is how many pieces an effect has (its
  Startup sets it: 6, 8 or 16), its scene and that record; the type's own function hands back its address
  and the effect's creation keeps it at +0xD68, the record's at +0xD64 (sub_0010AFE0, by the type's
  number, which also makes each piece as a copy of one of the scene's objects at random). How each field
  was told: `delay` (+0x00) is the timer of the effect's first state, at whose end it throws
  (ChunksEffect_StateMachine, sub_0010B160); each throw sets the timer to `throw_gap` (+0x08) and throws
  `throw_count` (+0x10) of the pieces not in the air, and when more than `throw_time` (+0x04) has passed
  since the effect was set up it goes to its second state, whose timer is `end_wait` (+0x0C) and whose end
  is the effect's; a piece thrown gets `life` (+0x14) as the milliseconds after which it is hidden
  and counted back (sub_0010AC80), a direction at random within `throw_angle` (+0x30) degrees of the
  effect's (sub_00115BD0), a speed of `speed` (+0x24) more or less `speed_random` (+0x28), a turning rate
  about each axis of `spin` (+0x18) more or less `spin_random` (+0x1C) (sub_00115490: the first plus the
  second times a random number from -1 to 1), and, where the level's gravity (0x1B7708) is not 0,
  `gravity` (+0x20), three floats its place gains times the square of its time. `ChunksConstants`, 0x4C
  bytes the same in the 16, and each type's `ChunksSpec`, its constants and its count of pieces
  (`Chunk1SmallEffectPieces`) in place: 48 lines. Measured: reads at a raw address 10,803 to 10,579; data
  addresses written as numbers 10,610 to 10,370; memory at a named place no field names 2,116 to 2,132,
  the one word not read in 16 records (+0x2C: 1.6, or 3 for Chunk1's); the XBE's untyped bytes 840,874 to
  838,919, its unknown bytes 3,831, as before. `tools/verify_c.py` 209 vectors, 0 different, twice.
  The nine scenarios frame for frame as their references, `training` (8 of its 30 frames, from frame
  2640) only run again alone, twice: another project's decompilation was running beside. Left of the effects: MotionTrailEffect's record of 9 words; the eleven muzzle flashes, each
  with five words its Register clears one by one; what the Startups get (219 reads) and the Shutdowns let
  go of (86).
- **The texts by name, from a rule and not one by one** (11-11-2026, Sebas: something that covers more
  than a record a round). Measured first what is left by what it is, not by where: the 10,579 reads at a
  raw address go to 6,449 places, 5,025 of them read once (the 100 most read are 13 % of the reads): 8,141
  are words of `.data` the code also writes, the game's variables, which only reading names. The 10,370
  data addresses written as numbers are another matter: 2,109 are strings (1,808 uses of where one starts,
  301 of a place inside one) and 5,050 are constants of `.rdata`, 3,050 of them in five functions
  (sub_0005C300, sub_0005E1E0, sub_000600C0, sub_00061FA0, sub_00063E80) that store 610 addresses each:
  the veritechs' set-up, the next block to read. The strings need no reading: `tools/symbols.py texts`
  writes a generated section of symbols.txt with a `var NAME char[N]` for each string of
  `analysis/disasm/strings.json` that an instruction has as an immediate, that none reads as data or
  points into (`xrefs.json`), and that no other line names or holds. The name is the text's own words and
  `Text` (`gunvent02` is `Gunvent02Text`, `TargetSwitch.wav` `TargetSwitchWavText`); a text several places
  hold, as each type's file has its own copy of a motion's name, takes the name of the one type whose
  functions use that place before it (`Pod Officer alert` in PodOfficer's file is
  `PodOfficerPodOfficerAlertText`) and has no line where that does not tell the places apart. 947 named. Left out, counted by the tool: 1,118 places of a text several hold that one type
  does not tell apart (most used by functions without a name: they get theirs when the types do), 95 that
  only the credits' function uses (sub_000B69E0: lines the game shows, people's names, not the names of
  things), 56 that are not the words of a name (formats, sentences, a digit first), 35 inside a place
  another line names (the guns' materials and sounds). In the decompiled C `arg0 = 0x1A3E50u;` is `arg0 =
  SumoPackWeaponSumoChestText_VA;`. Measured: data addresses written as numbers 10,370 to 9,514; reads at
  a raw address 10,579 to 10,572 and memory at a named place no field names 2,132 to 2,139, the same seven
  reads: where the compiler copied a text in line, its last two or three bytes are read at the text's end
  (`MEM16(PlayerStandInEntityText_VA + 0x14u)`), which was a raw address before; the XBE's unknown bytes
  3,831, as before. `tools/verify_c.py` 209 vectors, 0 different, twice. The nine scenarios frame for frame as their references, at the first run. A change of
  `tools/symbols.py` is a change of the analysis's code to `decompile.py build`, which worked the analysis
  out again (552 s). Left of the strings: 952 uses of 761 places, and the 301 uses inside one (what
  strings.json takes for a string and the code uses in parts: to look at).
- **The veritechs' block: ten `EntitySpec` a model, and their constants typed** (11-11-2026). The five functions that store 610
  addresses each do not fill a record of 610 words of its own: they fill ten `EntitySpec` a model. One
  function a model, whose name is the text 8 bytes before its constants: VF-1SX (sub_0005C300, constants
  from 0x193E28), VF-1JX (sub_0005E1E0, 0x194C48), VF-1BX (sub_000600C0, 0x195A68), VF-1AX (sub_00061FA0,
  0x196888), VF-1DX (sub_00063E80, 0x1976A8); the five lay everything out the same but for one number
  (+0xF90 of the block: 5, 4, 5, 4, 3). The block is what a veritech type's objects share (0x17B0 bytes,
  five at 0x1EEE08, 0x1F05B8, 0x1F1D68, 0x1F3518 and 0x1F4CC8; three more registers call two of the
  functions, not read); a veritech keeps its address at +0x2C4 and its first word points at one of the
  ten records, by its mode and its pack (its +0x180: 0 none, 1 the super veritech pack, 2 the sumo pack;
  sub_00044880 sets it where it makes the pack's weapon, Weapon 12 or 13, and picks the record from a
  table of mode and pack). The records: with no pack +0x004, +0x300, +0x558 and +0x730; with the super
  veritech pack +0xB80, +0xC84, +0xD88 and +0xE8C; with the sumo pack +0x978 and +0xA7C, the first two
  modes only. The modes by the motions each record's `motions` points at (sub_000424C0 loads them by
  name): the first two both have the battloid's (the sets at +0x108 and +0x404 of the block, the same
  names), the third the guardian's (+0x65C: "guardian hover"), the fourth the fighter's (+0x834). Which
  of the first two a battloid gets is bit 0 of the level's kind (0x1EB888, from sub_000271D0: 8 the menu,
  1 where sub_0002E140 says so, 2 where the level's +0x88 is set, 4 otherwise; sub_00047160 tests
  it), and that bit is whether the level has a terrain: sub_0002E140 hands back +0xD0 of the object at
  0x1EA274, which sub_0002DDD0 and sub_0002DF50 fill with the level's vcTerrain (the object sub_00123F10,
  among vcTerrain's functions, takes). So the first record is the battloid's on a level with a terrain and
  the second its on one without. The constants: each record's are 0xF4 bytes from its mass laid out as
  `EntityConstants` for the 18 other fields with a name, one record after another (from +0x20 of the
  model's constants the four with no pack, from +0x860 the six with one), and the ten `hit_points` point
  at the model's first constant (20000). Typed: `VeritechConstants`, `EntityConstants` without
  `hit_points` (0xF4 bytes, 18 fields), a model's ten in place by mode and pack
  (`VF1SXVeritechBattloidConstants`, `VF1SXVeritechBattloidNoTerrainConstants`,
  `VF1SXVeritechGuardianSuperVeritechPackConstants`...) and its hit points (`VF1SXVeritechHitPoints`): 55
  lines, and 3,050 places of the decompiled C by them. Not typed: the ten records themselves in what the
  types share, which the code fills and reads through a pointer, not at an address.
  Also seen: the block's +0xF90 (5, 4 or 3) and +0xF94 (4) are numbers a veritech keeps at its +0x264,
  the second with the sumo pack, and +0xF98 a flag tested with the level's kind (8, the menu).
- **Reading with an agent, tried blind** (11-11-2026, Sebas: could cheaper agents take sections?). One
  Haiku agent was given Ghidra's C of the missiles' code from before any of today's names (2,020 lines,
  26 functions), the constants' values and how a missile reaches its record, and asked for each of the 19
  words a verdict (certain, unclear, not read), a name only where certain, and the line that shows it. Its
  11 certain ones mean what `MissileSpec`'s fields say; it invented nothing for the words nobody reads and
  found the two that are kept in the missile and not used; the seven lines of its that were looked up are
  in the file as quoted. It left unclear three that are named here: the mass (it saw the arithmetic and
  would not call it), and two that needed what the brief did not give (a constant's value, a function
  outside the extract). Two slips: the swing's size "from 0" (from half), and the steering's cap called
  an acceleration (a force: it is divided by the mass after). 169,000 tokens and four and a half minutes.
  So the reading can be handed out, an extract an agent, with every function it will need in the extract
  and the names and the quoted lines checked here before anything is written; the build and the checks
  stay in one place. Its doubt on `swing_time` had this file's comment corrected (a whole swing takes
  three quarters to one and a half of it).
- **Zones of variables read by agents, Haiku and then Opus** (11-11-2026, Sebas: give two agents work; then:
  Haiku reasons too simply, take them up to Opus). An extract a zone (`zone.py` of the session's scratchpad:
  Ghidra's C of every function that touches an address of the zone, with each place's first value and how
  the C uses it), an agent an extract, each with leave to print other functions with
  `tools/console/xbox/ghidra/show.py`. Haiku, two agents (137,000 and 201,000 tokens, under five minutes): of the
  engine's zone at 0x248D28 it told nine variables that held when read here (the storage devices and the
  vertex shaders, below); of the game's two zones it told the shape of everything and the meaning of
  little: 15 of its 17 "certain" names were a shape's (`RecordArray`, `SlotPool`, `Row1PercentLeft`), not
  what the thing is, and two were taken. Opus, two agents on the same kind of brief with the rule spelt
  out (a shape's description is not a name) and leave to follow callers and callees (117,000 and 197,000
  tokens, two and five minutes): it followed the chain to where the meaning is fixed, the action that
  sets the twelve words, the XDK calls behind the saved games, the death of an entity behind a tally,
  and said what it could not settle and what would. Every line of the four reports that was looked up is
  in Ghidra's C as quoted. What it shows: Haiku is enough for a record whose readers are in one extract;
  telling what a loose variable is takes following the program, and that is Opus's. Named from them,
  each checked here in the code (33 lines): the pad's items a mission has off, a record of twelve words
  at 0x2AEB20 (`ControllerItems`, `ControllerItemsDisabled`: DisableControllerItemsAction sets a word a
  bit of its mask in sub_000DEA10, and the players' control code tests each where it reads that control
  of vcPads: 106 places of the C); the saved games the game finds on each storage device and the job on
  them going on (`StorageDeviceSavedGames`, its count, `SavedGamesTask`, the three of the listing,
  `SavedGameDevice`); the game's tallies (`Stats`, `StatsCount`); the engine's storage devices
  (`vcStorageDevices`, `vcStorageDeviceCount`, `vcMemoryUnitCount`, `vcStorageEvent`, the memory units put
  in and taken out) and its vertex shaders on the device (`vcVertexShaderCurrent`, where the next goes,
  how many are loaded); the mission complete screen's cursor sound and the game's AI data (`AIData`).
  Left from the agents' reports, each a lead and not checked: the game in play is a record of 0x370 bytes
  at 0x1EA288, the saved game's image (its name, a random id, the player's name, the version, a word a
  level, 29 tallies, the medals' stars, and at +0x350 on the options: `Cheats` is its +0x364), which typing
  whole means taking the lines that name places inside it into a structure; a storage device's record of
  saved games holds 16 of those, then how many, its state and its free room; the mission complete
  screen's seven counts and seven cursors of its sections (0x1EA7B4 and 0x1EA7D0 on: the missions opened,
  the medals won) and its four percentages, which wait for the game's texts 0x6D2 to 0x6D5 and 0x79D; the
  record at 0x1EA810 is Screen 13's GameObjectType, a screen that shows a level's loading and has no name
  yet; 0x248D28 on is four numbers a drawing function sorts its four children by.
  Measured for the three together (the veritechs, the agents' variables): reads at a raw address 10,572 to
  10,306; data addresses written as numbers 9,514 to 6,460; memory at a named place no field names 2,139,
  as before; the XBE's untyped bytes 838,919 to 835,327, its unknown bytes 3,831 to 3,727 (120 fewer in
  the veritechs' constants, 16 more after the twelve words of `ControllerItemsDisabled`, which nothing
  reaches and counted before with the word they follow). `tools/verify_c.py` 209 vectors, 0 different,
  twice. The nine scenarios frame for frame as their references; force_of_arms (6 of its 30 frames, from
  frame 2880) and mission1 (2 of 20, from 2160) only run again alone, twice each: the full run went
  beside the agents and another project's decompilation.
- **Two more zones by Opus agents, and the mission complete screen's sections** (11-11-2026). The densest
  zones left, an agent each. The options and their neighbours (0x1AEC70, 0x1B1D78, 0x1B777C on): named and
  checked here, the level's view (`LevelNearPlane`, `LevelFarPlane`: gcLevel_Load takes them from the
  level and sub_00113310 builds the projection with them, far over far less near), `Difficulty` (0 to 2:
  sub_000A57C0 moves an enemy's chance to hit by -10, 0 or 10), `VibrationOn` and `VibrationKept`,
  `VersusKillLimit` and `VersusWinner` (sub_00024BB0 ends a match of two when a player's tally reaches
  the limit), `MusicVolume` and `SoundVolume` (0 to 14; sub_000B36C0 and sub_000B36F0 set them and the
  level's music's and the engine's sounds' with them), the sound options' bars (`VolumeBarAlphas`,
  `VolumeBarColor`) and `RadarRange`. The player's zone (0x1EB3E4 to 0x1EB840, 320 reads): the five
  motions the menu's veritech plays by mode (`MenuVeritechBattloidWalkMotion`...), named; and four more
  `EntitySpec` at 0x1EB428 (fighter), 0x1EB530 (guardian), 0x1EB638 (battloid, no terrain) and 0x1EB740
  (battloid), which sub_00046280 fills where a veritech's start data has its +0x54 set, pointing the
  veritech at them in the model's ten's place (its +0x2FC is 1 then and its +0x184 1), with constants of
  their own laid out as `VeritechConstants` (hit points 100000 at 0x1917D8, the four sets from 0x1917F4)
  whatever the model: not named, what that word of the start data says of a veritech is not read (Entity_Load
  and the levels' files would tell; they are 260 of the zone's reads). The mission complete screen's
  seven counts and seven cursors, cleared together by loops of seven in sub_00032FF0, are two tables
  (`MissionCompleteScreenSectionCounts`, `MissionCompleteScreenSectionCursors`: each of five counts is
  handed to the text function with its section's heading, texts 0x7AD and 0x6D2 to 0x6D5): 107 places.
  25 lines. Left as leads from the two reports, not checked: the two health gauges' and two green
  gauges' colour words at 0x1B777C on (a word a channel; which gauge each is waits for the entity's
  fields they show); a gravity of (0, -50, 0) at 0x1B77E4 that sub_000F2AA0 adds to an entity's speed
  (whose entities': not settled); 0x1AEC90, which turns the menus' highlight off; the d-pad's waiting
  command and its repeat at 0x1EB3EC to 0x1EB40C. Measured: reads at a raw address 10,306 to 10,025;
  data addresses written as numbers 6,460 to 6,457; memory at a named place no field names 2,139 to 2,158:
  19 places where the code moves the four bytes of `LevelNearPlane`, `LevelFarPlane` or `RadarRange` as a
  word (hands the float on as an argument), which the C writes `MEM32(LevelFarPlane_VA)`: the place has
  its name, the emitter does not write a float's bits by its name yet; the XBE's unknown bytes 3,727 to
  3,763: 28 bytes after `VibrationKept` (seven words, 255, 150, 75 and four more, a second set of bar
  opacities and colour no code reaches) and 8 after `LevelFarPlane` (2000.0 and 1, the same), which counted
  before with the word they follow. `tools/verify_c.py` 209 vectors, 0 different, twice. The nine
  scenarios frame for frame as their references, at the first run.
- **The mechs' motions typed: `MechMotions`** (11-11-2026). What "The mechs' records of motions, looked at
  with Ghidra and not typed" above was left waiting for, found by an Opus agent asked the one question
  (how does a motion of the record reach the screen) and checked here. The search before missed the reader
  because Ghidra writes it as a table of words (`puVar6[0x1a]`), not as an offset: sub_00050EF0, the
  update of the entities that walk, ends in sub_0004FB50(the entity, its `EntitySpec`, its rotation),
  which takes `motions` and, from the entity's speed along its three axes, its turning, what it asks for
  (its +0x28 up, its +0x2C the boost) and its flags, picks one or two of the record's motions and sets
  them in the model's first layer with how much of each (sub_001205C0: the layer's two motions and the
  milliseconds of the change; the weight is its sixth word, the rate its seventh). So a mech's walk is a
  blend by speed: idle and walk below `walk_speed` (+0x00), walk and run up to `run_speed` (+0x04), and
  past it the run with `slide_forward`; `run_back` by `run_back_speed` (+0x0C); the strafes and slides
  sideways the same way; `turn_left` and `turn_right` in place; in the air `rise`, the five of `thrust`
  while it asks to go up and the five of `fall` (the middle one blended with the one of where it moves),
  `land_soft` and `land` blended by how hard it comes down (sub_00120790); the four of `boost` alone
  while it boosts; `alarm` and its two turns while the entity's flag 0x200 is on. The slots' names are
  what that function plays each for and agree with what the types load into each (the VF-1SX's "battloid
  bj fall back" at +0xB4, "battloid boost forward" at +0xC4). The record also holds two sets of sounds of
  the shape the weapons' is (16 handles, how many, which next; sub_0010E370 takes the next): the hard
  landing's at +0x10 and the steps' at +0xE8, with whether the steps sound (+0x130) and where in each of
  five motions a step sounds (+0x134; sub_0004FA20, sub_0004EC50). `alert` (+0xD0) each type plays itself.
  `MechMotions`, 46 fields, and the records of the 17 types with a name whose Startup or Shutdown clears
  one in place (`GladiatorMotions`): 874 places of the C. Not named: +0x08 (a rate of the walk-to-run
  blend), +0x64 (the idle while flag 0x100 is on: the Gladiator's with its hatches open), +0xE0 (the walk
  of an entity whose +0x180 is 2) and +0xE4, which nothing reads. Six more records are of types without a
  name. With it, from a second agent's zones, checked here (19 lines): the level's box as its file gives
  it and as places are tested against it (`LevelFileBoundsMin`/`Max`, `LevelBoundsMin`/`Max`),
  `LevelMusic`, `gcLevelObject`, the mission complete screen's blinking (`...PulseAlpha`, `...FadeAlpha`,
  their steps, `...FadeHold`, `...VersusResultText`), the mission failed screen's confirm sound and the
  three figures' nodes (`MovementPatternFigure1Node`...). And a third agent's answer to what the four
  `EntitySpec` at 0x1EB428 on are for: not settled, and the code says why: no code that Ghidra decompiled
  sets the word of the start data (+0x54) that sub_00046280 fills them on, so that branch does not run in
  the game as it is. The start data's 0x5C bytes as that agent read them (sub_00019A30): the position at
  +0x00, the orientation from +0x0C, a hit points' count that replaces the type's when above 0 at +0x34,
  the player at +0x3C, the opening state at +0x40, the side at +0x44 (the first player's veritech 1, the
  second's -1), the pack at +0x48, whether a player controls it at +0x4C (the entity's flag 0x8000).
  Measured: reads at a raw address 10,025 to 8,896; data addresses written as numbers 6,457 to 6,379;
  memory at a named place no field names 2,158 to 2,286: 79 the four words of `MechMotions` not named,
  49 where the code copies the level's box a word at a time (`MEM32(LevelBoundsMax_VA + 0x4u)`: floats
  moved by their bits, as the 19 before); the XBE's untyped bytes 835,151 to 829,663, its unknown bytes
  3,763 to 3,839: 4 bytes after each of 15 records of motions (the record is 0x154 bytes and the next
  thing starts 8 on), 4 after the mission failed screen's sound, 4 after `gcLevelObject` and 8 between the
  level's box and the camera's place that follows it, words no code reaches. `tools/verify_c.py` 209
  vectors, 0 different, twice. The nine scenarios frame for frame as their references, at the first run.
  Left as leads, not checked: the camera node's place and rotation at 0x24EC00 and 0x24EC0C (Node 12 has
  no name), six objects that wall the level's box at 0x1E64D0, the AI's tables' counts at 0x20F7E0 on.
- **Fishing by a thing, the cinematics first** (11-11-2026, Sebas: find a ship, its weapons and things, and
  stay there; or the cinematics, the menus, the levels, the codes). A thing whole, followed through its
  links in the code, each link holding the next: here from the three strings that speak of movies (".bik",
  the path's format with vcMovie, "Not a Bink file.") to who uses them and who calls those. A movie is a
  Bink file played by its name: `MoviePlay` (the name, whether it can be skipped, with any button or only
  A and START: `MovieSkipPressed`) opens it and loops a frame a turn until it ends or a pad skips it. The
  engine's part, between its textures' code and its scene's: `vcMovieOpen` (the path, `vcMoviePath`, ".bik"
  added, `BinkOpen`, a texture), `vcMovieDrawFrame` (the canonical loop of Bink's: `BinkWait`,
  `BinkDoFrame`, `BinkCopyToBuffer` into the texture locked, that drawn on the whole screen and shown,
  `BinkNextFrame`), `vcMovieIsPlaying` (its frame against how many it has), `vcMovieClose`
  (`BinkClose`), and `vcMovieSetSoundSystem` (`BinkSetSoundSystem` with `BinkOpenDirectSound` and the
  engine's DirectSound). Thirteen movies: TDKLogo, HarmonyLogo, VCLogo, Intro and RoboLegal where the
  game starts (sub_000124D0, not named: it does more than that), Intro again from three places of the main
  menu, and the story's by level: `LevelPlayMovie` (a chapter's, M100 to M500, before its first levels
  while `LevelChapterNotStarted`, no level of it finished; M103 and M104 before levels 2 and 4) and
  `LevelPlayEndMovie` (M500Post once level 49 is finished). 19 functions named, 11 of them described,
  with their arguments. Not named: sub_000B0160, which plays a movie whose name it is handed (a menu of
  movies, by its looks). Measured: functions without a name 962 to 948 in the recompiled C and 3,362 to
  3,357 in the decompiled, without a description 2,027 to 2,021 and 3,565 to 3,560; parameters named by
  their place 88,507 to 88,503; nothing went up. `tools/verify_c.py` 209 vectors, 0 different (one run in
  between said "0 function vectors", the known fluke of a run right after another). The nine scenarios
  frame for frame as their references, at the first run. With functions named the analysis was worked
  out again. The menus as they stand: 13 of the 36 screen types have a name (MainMenu, Sniper, Pause,
  Loading, HUD, Splash, Controller, MissionComplete, MissionFailed, Credits, Awards, Medals, Interviews)
  and 6 of the 27 screen elements; the texts they show are numbers handed to the string table, not read.
  Next things to fish: the veritech (13 types without a name, their missiles and launchers, two guns), a
  screen with its textures, a level with what it loads, the codes by what each bit of `Cheats` gates.
- **The veritech, fished** (11-11-2026). An Opus agent followed its chain whole and what it brought was
  checked here. It set an old note right first: of the 13 types of Veritech_StateMachine eight had their
  names (VF1DX, VF1BX, VF1JX and the five of two players, VF1DM to VF1SM); the five without were the ones
  whose asset another type has too. What tells them apart, from the code: sub_00017AE0 makes a player's
  veritech of type 0, 26, 27, 28 or 29, and of 59 to 63 in their place when both players are there (and
  the respawn after three seconds always); the types' set-up functions pair them by model, so 26 is
  `VF1AX` and 29 `VF1SX`, a player's as VF1BX and VF1JX are. Entity 58 loads the VF-1AX with a skin of its
  own it does not let the player choose, Izzy's (`SkinIzzyText`, the fourth of sub_00044530's table), and
  a voice bank of its own (491.wav): `VF1AXIzzy`. Entity 56 and 57 are the VF-1SX with Roy's skin, the
  same in everything the code shows but their number and their block: not named, the levels' files would
  tell which is which. The missiles: `MissileLauncherCreateMissile` makes the missile of the launcher's
  type (Weapon 5 Entity 70, 6 71, 9 72, 10 73), and a veritech makes itself launchers 9 and 10 where a
  player controls it (its flag 0x8000, from its start data) and 5 and 6 where none does (sub_00046280);
  the damage in each launcher's constants is its missile's (60, 150, 100, 175), which pairs them a second
  way. So `RDFLightMissile` and `RDFHeavyMissile` (their assets rdf_light_missile and rdf_heavy_missile)
  with `RDFLightMissileLauncherWeapon` and `RDFHeavyMissileLauncherWeapon`, and the player's four with
  `Player` before: 11 types named, their functions with them (33), and their records in place (the four
  missiles' `MissileSpec`, `EntitySpec` and `MissileConstants`, the four launchers' `WeaponSpec` and
  `LauncherConstants`: 20 lines); `tools/symbols.py texts` names five more texts with them. Not named,
  from the same report and not checked: the veritech's four gun pods are Weapon 0, 1, 2 and 34 (one a
  mode, by which function fires each: 2 the battloid's, 0 the guardian's, 34 the fighter's; what 1 is for
  is not settled); Weapon 25 and 26 are the female power armour's and 42 a male power armour's, not the
  veritech's; Entity 1 is a thing that does not move, of the asset rdf_heavy_missile, that no code makes by
  its number; and most of the tests for "type 1" in the code are of Node 1, `PlayerStandInEntityNode`,
  not of it. Measured: functions without a name in the decompiled C 3,357 to 3,324, without a description
  3,560 to 3,527; reads at a raw address 8,896 to 8,692; data addresses written as numbers 6,379 to 6,243;
  memory at a named place no field names 2,286 to 2,318 (the 32 words not read of the twelve new records:
  five of each `MissileSpec`, two of each missile's `EntitySpec`, one of each `WeaponSpec`); the XBE's
  untyped bytes 829,663 to 827,995, its unknown bytes 3,839 to 3,855 (the word between a newly named
  type's record and what follows it, which nothing reaches, less three bytes of each missile's constants
  now inside a record). `tools/verify_c.py` 209 vectors, 0 different, twice. The nine scenarios frame for
  frame as their references, at the first run.
- **The cheats, each bit by where it acts** (13-11-2026, Sebas: the codes' part). Read here, without an
  agent: the readers are 30 lines of Ghidra's C in 14 functions. What settled each bit is the game's own
  answer to its code: `MainMenuEnterCode` hands the string table a number (0x78E to 0x798, 0x7B6), and the
  table is in `main.pak` (from 0x400FC, 2,049 records of a name of 16 bytes, `IDS_CHEAT_P1`, and an
  offset from 0x4A110 to its text): WEWILLWIN 2 "unlocked all missions", WHERESMAX 4 and 0x2000 "all
  veritechs and awards", SUPERMECH 1 "invincibility", SPACEFOLD 8 "faster gunpod ammo refresh", MARSBASE
  0x10 "faster missile refresh", MIRIYA both, MISSMACROSS 0x80 "all veritech designs", BACKSTABBER 0x400
  "one shot kills", SNIPER 0x800 "one shot sniper kills", MULTIMAYHEM 0x100 "all multiplayer missions",
  DEATHGRIP 0x4000 "press the fire button to instantly kill targets". Each reader agrees with its text:
  `EntityTakeDamage` (the damage message 0xF001's answer) makes it 0 on a player's entity under 1;
  `EntityRecharge` fills the gun ammo (the entity's +0xA8) at every update under 8 and brings the missiles
  (+0xB0) back at 0.099 instead of 0.033 under 0x10; `GunHit` (Weapon 0, 1, 23, 24, 34) and `SniperHit`
  (Weapon 2) send 100000 under 0x400, and only `SniperHit` under 0x800; `Player_Update` sends 100000 to
  the entity's first target locked on, once it has stayed 250 ms, at X under 0x4000; 4 meets every
  requirement of the veritechs to choose (`VeritechRequirementMet`), 0x2000 makes every award's rank 3
  (`AwardRank`), 0x80 opens every paint design (`PaintDesignIsOpen`). A player's entity is told by its
  +0x18C, the handle of what controls it: of the Player family. The tables the unlocks read, in place:
  `VeritechChoices` (16 of `VeritechChoice`: the name's text, two requirements, the model; the plain
  ones, the armored ones, which also ask for award 9 and a versus arena, the super ones, which ask for
  level 35, and the female power armour), `PaintDesignNames` (11), `AwardRanks` (19 shorts) and
  `PaintDesignsEarned` (11 words), the last two in the saved game. And five words of `EntitySpec` by
  `EntityRecharge`: `hit_points_refill` (0 for every type), `gun_ammo`, `gun_ammo_refill`, `missiles`,
  `missiles_refill`. 13 functions named, with `LevelRequirementsMet` and `LevelNext` (the level the game
  goes on to). Left as leads, not checked: tally 1 of `Stats` also makes a player invincible
  (`EntityTakeDamage`); sub_0002EFF0 applies the saved game's image to the game (the levels finished, 29
  tallies, the options by the save's version) and clears the cheats of a save before version 6; the main
  menu clears them where a new game starts (sub_00035B80, after the dialog of the free blocks, text
  0x4BA). Measured: functions without a name in the decompiled C 3,324 to 3,311, without a description
  3,527 to 3,514; parameters named by their place 88,503 to 87,971; reads at a raw address 8,692 to 8,685;
  data addresses written as numbers 6,243 to 6,213; memory at a named place no field names 2,318 to
  2,085 (the five new words of the `EntitySpec` records in place); the XBE's untyped bytes 827,995 to
  826,547, its unknown bytes 3,855 to 3,859 (the 0 that ends `PaintDesignNames`, which nothing reaches,
  counted before with the word it follows). `tools/verify_c.py` 209 vectors, 0 different, twice. The nine
  scenarios frame for frame as their references, at the first run. The build's order mattered: the
  pipeline's recompilation ran before `tools/decompile.py build` and called the newly named functions
  by their `sub_` names (13 unresolved at the link); `pipeline.py hand` after the decompiler mended it
  (README has it now).
- **The game's texts by their number: `tools/string_table.py`** (13-11-2026, Sebas: the short part). The
  texts are not in the XBE: the code asks `vcStringManagerGetText` for one by its number, of the
  vcStringManager object "stringtable" (`StringTable`; `StringTableInit` gets it, `StringTableRelease`
  lets it go, `StringTableGet` hands it back), which `main.pak` holds: after the object's class (0x12),
  its name and a GUID, the count (2,049) and the size of the texts' block twice, then a record a text (its
  name, `IDS_...`, in 16 bytes, and its text's offset from the end of the records), then the texts. The
  tool finds the object by its name and writes `analysis/string_table.txt` (number, name, text: the
  game's, so not in git), or prints the ones asked for (`py -3 tools/string_table.py 796 7B6`). Left, the
  long part: the decompiled C still writes `MainMenuCodeAnswer = 0x796u`, and the emitter has no way to
  write a number by a name (no enum, no constant by its use); where the code hands a text's number on
  (`vcStringManagerGetText`'s second argument, 115 calls in the decompiled C; `Level.title_string`,
  `VeritechChoice.name_string`, `PaintDesignNames`, `MainMenuCodeAnswer`), a header of `#define IDS_...`
  or a comment, Sebas's call. Measured: functions without a name in the decompiled C 3,311 to 3,307,
  without a description 3,514 to 3,510; parameters named by their place 87,971 to 87,504; reads at a raw
  address 8,685 to 8,678; the XBE's untyped bytes 826,547 to 826,543. With functions named the analysis
  was worked out again (829 s). `tools/verify_c.py` 209 vectors, 0 different, three times (one run in
  between stopped at "the harness could not map the XBE's code in 12 runs", right after the build). The
  nine scenarios frame for frame as their references, at the first run.
- **The veritech's and the female power armour's guns, fished** (25-11-2026, Sebas: follow a thing, as
  the ship; Claude alone). From two first uses of the fifth naming wave to their types: a type's
  `_Register` stores its `GameObjectType` at the family + 0x10 + 4 × its number (PodAutoCannonWeapon, 16,
  at +0x50), and the models' "type managers" of the weapon family were types without a name:
  `WeaponFamilyRegisterTypeManager` is Weapon 0's register, `...FirstTypeManager` 1's, `...Second...` 2's,
  `...Third...` 34's, `...Fourth...` 23's, `WeaponFamilyClassInit` 24's (and `WeaponFamilyInit` its first
  use), `WeaponFamilyRegisterGameObjectType` 26's. What each is, from its sound and who makes it: Weapon 0,
  1, 2 and 34 load gu11_long.wav, the VF-1's GU-11 gun pod, and `VeritechInitialize` makes all four for
  every veritech, a player's or not (slots +0x288 to +0x294); 2 is the sniper shot (`SniperHit`, 500
  damage, 12,000 range): `GU11SniperGunPodWeapon`; 34 is also the only gun of VF1AXFighter and
  VF1SXFighter, which only fly: `GU11FighterGunPodWeapon`. 23 to 26 are `FemalePowerArmorInitWeapons`'
  (the Queadluun-Rau's tri-barrel lasers and autocannons): two of 23 and two of 24 where its start flags
  (`& 0x3F800`) are 0xC000, else one of 26 and one of 25: `FPAPairedTriBarrelLaserWeapon`,
  `FPAPairedAutoCannonWeapon`, `FPATriBarrelLaserWeapon`, `FPAAutoCannonWeapon`. Their constants pair them
  (23 as 26, 24 near 25) in two layouts: 25 and 26 are `GunConstants` with the guns' state machine
  (0x101DD0), 0, 1, 2, 23, 24 and 34 another record (the sound at +0x70, not +0x78) with
  `WeaponSceneObjectHandleMessage` (0xD1900). Six `type` lines, their 18 functions named by
  `symbols.py merge`. Left: Weapon 0 and 1 (GU-11s both; 0 the guardian's by the agent's report, not
  checked; 1 has half the damage, twice the shots, short streaks), 3, 32, 41 and 42 (a male power armour's,
  by the report; its register is `PodOfficerHeavyCannonWeaponFamilyInitialize`, a model's name), what
  0xC000 is in the female power armour's start flags, and the record of 0xD1900's types, untyped. The
  same mistake runs through the other families: of the ~100 registers that store a type at a raw address
  (`MEM32(arg0 + 0x..u) = 0x2.....u`, the types without a `type` line), the models named nearly all
  "XFamilyY" (`ScreenFamilySetHandler`, `NodeFamilySlotInit`, `EffectFamilyRegisterHandlers`...): each is
  one type's `_Register`, its `_Startup` and `_Shutdown` beside it, a type to name by its strings.
  Measured (with the fifth wave before it): functions without a name in the decompiled C 344 to 341,
  without a description 547 to 544; reads at a raw address 8,711 to 8,663; data addresses written as
  numbers 6,223 to 6,217; the XBE's untyped bytes 826,543 to 826,135, its unknown bytes 3,859 to 3,883
  (the word after each of the six new types' records, which nothing reaches, as with the veritech's).
  `tools/verify_c.py` 209 vectors, 0 different. The nine scenarios not run.
- **The types without a name, all at once: `tools/type_makers.py`** (25-11-2026, Sebas: a build of 20
  minutes for four functions is not worth it; something that covers more, and more before the build). One
  table of what the code says of every type without a `type` line (113 after the guns): who makes one by
  its number (`GameObjectCreate` with its family, or a family's own maker, found by what it hands on:
  `WeaponCreate`, `EffectCreateInstance`), the types that take a use of it and the ones it uses
  (`GameObjectTypeUse`), and, of the functions only it has and what only they call (three calls down), the
  strings, the named functions called and the named data read, the rarest first (a screen that calls
  `SoundOptionsCreate` is the sound options'). The numbers are followed through the arguments and the
  pushes in a straight line (the calls the decompiler leaves on the guest's stack too); 62 of the first
  108 had a maker seen. The effect family is 4, so a weapon's uses are its effects, and they agree with
  the guns' names: the GU-11s use 39 `VeritechMuzzleFlashEffect`, the female power armour's lasers 46
  `FPAMuzzleFlashEffect`, its autocannons 41 `MuzzleFlashBlueEffect`. **39 types named from the table**
  (and 24 more from the levels, below), each `type` line with what named it:
  - Effects: 0 to 4 are one thing by size, an explosion's asset effect with `SmokeLight02Effect` and the
    sounds explosion4.wav and explosion13.wav (`Explosion01BlastEffect`, `Explosion01MedBlastEffect`,
    `Explosion01LargeBlastEffect`, `CyclopsExplosionBlastEffect`, `CrateExplosionBlastEffect`, after the
    effect each uses: 59 to 63; "Blast" is this round's word for the explosion with its sound and smoke);
    23 to 25 the trails by who uses them (`HeavyMissileContrailEffect`, `FighterContrailEffect`,
    `LightMissileContrailEffect`); 27 `ThrustBlueEffect` and 30 `PlayerThrustBlueEffect`; 42 and 51
    `ZenCruiserTurretMuzzleEffect` and `ZenCruiserTurret1MuzzleEffect`; 86 `SparksLoopEffect`
    (sparksloop_m.wav); 87 `BuildingDebrisEffect`.
  - Weapon 42 `MalePowerArmorSniperWeapon` (it uses 47 `MPASniperEffect`); Component 0
    `ObjectGroupComponent`; Item 4 `PilotPickup` (Male01Pilot3, the animations ph idle, cheer and scare).
  - Screens, by what they call and the texts those ask for: 2 `LevelSelectScreen`, 8
    `VeritechChoiceScreen` (Armor, Speed), 17 `MenuListScreen` (every menu makes one), 18 `SaveGameScreen`,
    19 `LoadGameScreen` ("There are no saves to load."), 23 `SettingsScreen` (it makes 31 to 34; `OptionsScreen` at first, see the menus below), 25
    `VideoModeDialogScreen` ("Switch back to NTSC?"), 31 `ControlSetupScreen` (Invert, Default), 33
    `SoundSettingsScreen`, 34 `DifficultyScreen`.
  - Screen elements: 1 `TextLabelElement`, 2 `ScrolledTextElement`, 3 `MenuArrowElement`, 18
    `MissionMenuElement`, 22 `ButtonPromptElement` (GUI_xbox_buttons.tga); the HUD's by the fields they
    read: 4 `MissileCountElement` (+0xB0), 5 `GunAmmoGaugeElement` (+0xA8), 26 `HealthBarElement` (+0x17C
    against +0x180), 8 `EnemyTargetElement` (HUD_enemy_*.tga), 15 `TargetReticleElement`, 17
    `TargetMarkerElement`, 27 `MissionBoundaryElement` ("MISSION BOUNDARY!").
  `symbols.py merge` names their functions (object type functions 822 to 958), 136 of the models' names
  replaced (`GameObjectFamilyInitialize` was effect 0's register, `TrailEffectObjectTypeRegister` effect
  4's first use, `RadarElementRegisterClass` the menus' arrow's register); the fifth wave's
  `ScrolledTextElementHandleMessage` is `ScrolledTextElement_StateMachine` now. The names in the callers'
  names are the models' (`LevelSelectScreenInit`, `HudDrawHealthBar`): where no string, text or field
  stood behind one, the type was left. **Not built**: `symbols.txt` has them and the decompiled C is the
  commit's (9db8491), so the tool reads the old names in it until `tools/decompile.py build` (a newly
  named type shows no uses nor calls); `verify_c.py` and the counts wait for that build.
  Left, 50: Weapon 0 and 1 (both GU-11s, the same uses, their slots not read by an index); effects 5 and
  28; nine HUD elements (6 two bars of +0xA8 and +0x188, 7 a gauge of 95 pixels, 16 a player's number,
  9, 11, 14, 21, 23, 24); thirteen screens (the main menu's own 1, 11, 26 and its 15, a grid; 13 a second
  loading screen with CHAPTER %d; 24 the level select's chapter switch or scroll bar; 16 a dialog with YES;
  5, 6, 12, 20, 32, 35); the 16 steering behaviours, whose makers' and callees' names are the models' and
  say little; the nodes no level places (7, 20, 22, 23); Entity 1, 24 and 64, Trigger 5. The menus get
  their texts from tables, not by number (of 113 calls of `vcStringManagerGetText` 87 hand a number, few
  from a screen without a name): the next thing to fish there is those tables.
- **The levels name the types: `tools/level_names.py`** (25-11-2026, the same round, still not built). A
  level (`gcLevel/*.lvl`) keeps each node it places as a record with 0xFFFFFFFF, its family (11), its type
  and, 0x4C bytes on, the name it has in the editor; the 59 levels' names, a type, say what 17 nodes are:
  0 `FolderNode` ("entities", "global lights"), 2 `LightNode` (omni, direct, sun), 4 `HelperNode` (1,499
  "Helper - ..."), 5 `AnimationNode` ("vf-1sx guardian hover"), 6 `ModelNode` (6,353: rocks, fences,
  buildings), 8 `CameraNode`, 10 `PointNode` ("multiplayer spawn point", "control point"), 11
  `TerrainNode` (one a level, named as it), 12 `EffectNode` (smoldering smoke, fx_fire), 13 `SkyNode`, 14
  `PathNode` ("new grid", "new waypath"), 15 `SpawnGroupNode`, 17 `CinemaNode`, 18 `LinkNode`, 19
  `SoundNode` (jetloop_m.wav), 21 `CollisionVolumeNode`, 25 `KeyValCountersNode`. And a Node 1, the
  stand-in, holds the family and the type of what it stands for 34 and 35 words after its name's 64
  bytes, its name the editor's for that type: every type already named agrees (Entity.BattlePod is
  PodStandardWarrior, Entity.LaserTurret ZenCruiserTurret, Item.Nosecone NoseconePickup, 43 types), and
  the ones without a name get theirs: Entity 31 `ExcaliburHiroBoss`, 35 `FemalePowerArmor`, 54
  `ExcaliburHiro`, 55 `MalePowerArmorGorian`, 56 `VF1SXRick` and 57 `VF1SXRoy` (the two VF-1SX "the
  levels' files would tell which is which"), Structure 1 `ObjectSwapStructure`, and Item 4 is
  Item.PunyHuman: `PunyHumanPickup` (the "ph" of its animations). 63 types named since the commit, object
  type functions 822 to 1,031 by `symbols.py merge`.
- **The AI's script: `gcAIData/aidata.spt`, read as the game reads it: `tools/ai_script.py`** (25-11-2026,
  Sebas: follow the AI script; not built). `GcAIDataReadTypeTable` reads the file as cells of 32 bits
  behind tags: a rule is 0xC8, its action's number (its function the table's at 0x1B1BB8 + 4 × the number,
  0 to 0x2F; an empty entry is an action with no function of its own: FindSpline, FollowSpline, FindPath),
  three words, its name in 50 bytes and a word; then its conditions, each 0xD0, a word, the value asked
  for, a word, the condition's number (the table's at 0x1B1A48, 0 to 0x24) and 0xD5; 0xCF ends it. (The
  first try gave each action's number to the rule before it, the 0xC8 coming before its name: that is why
  FollowPath fell on an empty entry.) 34 rules, and every function the script calls has its rule's name
  now, 28 functions: the 12 the models skipped and the fifth wave left ("enters AI state N", "an AI
  condition on +0x54") and 16 that had a model's name, which said what the code moves and not what it is
  for (`EntityOnTargetAcquired` is `AIActionFireOnTarget`, `VehicleCreateGameObjectsIfNotDestroyed`
  `AIActionFollowPath`, `ObjectHandleIsValid` `AIConditionHasTarget`, `GameObjectTargetHasPairFlag`
  `AIConditionTargetVisible`; the fifth wave's `EntityAIApproachTarget` `AIActionMoveTowardsTarget`).
  The actions: MoveWithinRange, FireOnTarget, LookAround, ReturnToOrigin, FollowPath,
  FollowMovementPattern, AlertCallStrike, CallStrike, StrafeAttack, GoPreviousState, MaintainDist,
  DropTarget, FindOverrideTarget, MoveTowardsTarget, FleeReversePath, TurnTowardsSound, and the six that
  change the state, which give **the AI's states their numbers** (`SlotTableSetValue`'s): 1 Idle
  (`AIActionGoIdle`), 2 Alert, 3 Attack, 7 Return, 8 Pursue, 9 Search. The conditions: TargetVisible
  (0x06), TimerElapsed (0x0A), TargetInRange (0x0B), TargetInAttentionRadius (0x11),
  TargetInActivityRange (0x16), HasReturned (0x17), HasTarget (0x1C), WithinOriginRange (0x1D),
  WithinBattleRange (0x14 and 0x1E). After the rules, `GcAIDataReadRecords`' part: 27 states by
  behaviour (Guard_Idle 0 to FLyingPatrol_Return 26, each the rules it runs: Guard_Idle runs GoAlerted
  and FollowPath) and the behaviours the levels give an entity: Guard, Patrol_WithPause, Patrol_NoPause,
  Patrol_Flying, StaticGuard, CatsEye, Escort, ScoutPod, TransportVehicle, "Enemy turret (ship)",
  "Flying Reentry Pod", "Training Target". Left: condition 0x22 (0xA7670, Flee_ReversePath asks for it);
  the actions and conditions no rule of the file uses (states 4, 5, 6, 10, 11 and 12, of 0xABCE0 to
  0xABD70 and 0xAB2B0: Pause is one of them, no rule goes to it by a name); the records the two readers
  fill (0x2510C0, 0xB0 bytes a rule; 0x2A7220, 0xB8 a state), untyped; and the comments of the code that
  compares a state with 2 or 3, which could say Alert and Attack.
- **The steering behaviours by the AI's actions, and three screens by their texts** (25-11-2026, not
  built). With the script's actions named, who reaches each `GameObjectCreate(10, N)` names six of the
  16 steering behaviours: 5 `StrafeAttackSteering`, 6 `LookAroundSteering`, 9 `MaintainDistSteering` and
  14 `FollowPathSteering` (each made only under its AI action; 14 also by a vehicle as it loads), 0
  `LevelBoundsSteering` (made where a point leaves the level's box, `LevelBoundsMin`), 11
  `TurnToTargetSteering` (the entity's +0xA4, made again when its target at +0xC0 changes,
  `EntityAssignTarget`; under FireOnTarget and TurnTowardsSound). `type_makers.py` took a function's own
  `_entry` for another caller of it, so what a type's functions alone call stopped one call down: mended,
  and the texts showed: Screen 5 `ObjectivesScreen` ("OBJECTIVES", `ObjectiveGetEntry`), 13
  `ChapterLoadingScreen` ("CHAPTER %d", "LOADING", GUI_loading_titles06.tga), 16 `ConfirmDialogScreen`
  ("YES"). 72 types named since the commit; 41 left. Two sessions started beside this one (Sebas: one for
  the weapons and the character, one for the AI), each to leave a proposal in `build/sessions/weapons/` and
  `build/sessions/ai/` (`proposal.txt` in `symbols.txt`'s syntax, `notes.md`, `left.txt`) for this one to
  merge before the one build; neither edits `symbols.txt`, `PENDING.md` nor builds.
  Four more the same evening (Sebas: another batch, go hard, review it all afterwards), each a lane and a
  folder: the HUD, the screens and the nodes no level places (`build/sessions/hud/`), the levels' file
  format against its loaders (`levels/`, with a `tools/level_dump.py`), an audit of the models' names by
  rule (`audit/`, with `tools/audit_names.py`: `rename`, `unname`, `keep`), the loose effects and the
  battle pod fished whole (`enemy/`). What they bring is a proposal, not a finding: each is checked
  against the code here before it goes into `symbols.txt`.
- **The menus by their lists of texts** (25-11-2026, Sebas: the menus; not built). A menu's list is a
  table of text numbers in `.data`, found by looking for the labels' numbers side by side (NEW GAME 0x352,
  LOAD GAME 0x354, OPTIONS 0x34E): eight tables, `var` lines now (`GameModeMenuTexts` at 0x1B76C0,
  `StoryModeMenuTexts`, `PauseMenuTexts`, `OptionsMenuTexts`, `SettingsMenuTexts`,
  `SettingsMissionMenuTexts`, `MissionCompleteMenuTexts`, `VersusCompleteMenuTexts`), and whose code hands
  each to a `MenuListScreen` says which screen it is. The tree: the main menu's first list (Screen 26
  `GameModeMenuScreen`: TRAINING, STORY MODE, VERSUS MODE, SAVE GAME, OPTIONS, QUIT), STORY MODE (11
  `StoryModeMenuScreen`: NEW GAME, LOAD GAME), OPTIONS (1 `OptionsScreen`: CONTROLLER DIAGRAM, SETTINGS,
  EXTRAS, CREDITS), SETTINGS (23 `SettingsScreen`, titled "Settings": CONTROL SETUP, SOUND, VIDEO,
  DIFFICULTY, and only the first two in a mission), with its screens 31 `ControlSetupScreen`, 33
  `SoundSettingsScreen`, 34 `DifficultyScreen`, 25 `VideoModeDialogScreen`, and 32 `SubtitlesScreen`
  (Subtitles, On, Off, a player); the pause's list is CONTROLLER DIAGRAM, SETTINGS, RESTART MISSION, QUIT.
  23, 31 and 33 had this morning's names (`OptionsScreen`, `ControlOptionsScreen`, `SoundOptionsScreen`),
  set right by the game's own labels. And by the texts each screen's code asks for, followed from the
  function that holds the number up to the type whose function calls it: 15 `TextEntryScreen` (BACKSPACE,
  a grid of letters, the profile's heading), 35 `VersusSetupScreen` ("Versus Setup", Sniper Mode, Auto
  Targeting, Reduced Visibility, Number of Rounds), 24 `ChapterSwitchScreen` (the pad's triggers,
  chapterswitch.wav, made by the level select). 79 types named since the commit; 34 left. Of the screens:
  12 (a label over GUI_mission_screens15 and 04, made by the level select and the veritech choice), 20
  (made by the HUD), 6. Not found: who uses the list at 0x1B2810 (RESUME, QUIT), and the screen of EXTRAS
  (the codes' entry, `MainMenuEnterCode`). In passing: `FemalePowerArmorInitWeapons`' `(flags & 0x3F800)
  == 0xC000` is the entity's type, 24 (0xC000 >> 11), and Entity 24's own functions are the female power
  armour's: the variant with the paired weapons (left to the weapons' session).
- **The side sessions' proposals of 25-11-2026, merged** (26-11-2026, Sebas: take up yesterday's work,
  Claude alone, no local worker). The six sessions' folders under `build/sessions/` (not in git) were each a
  proposal, checked here before it went in, and `tools/apply_proposal.py` (new) puts one into `symbols.txt`:
  a `rename OLD NEW  # ADDRESS` everywhere OLD is (its `func` line, every comment, `param` and `local` line,
  the C written by hand), a `type` or `var` line that meets one in place of it (a type's or variable's new
  name renamed the same way, all at once, so a swap is one step), a `comment` of a function that has one by
  hand in place of it; the rest a section of its own before the naming waves'. Then the functions only a
  newly named type has lose the waves' model names, so that `symbols.py merge` gives them the type's (66
  of them in this round, as yesterday's batches did by hand).
  - `weapons/` (43 renames, 168 lines): checked in Ghidra's C the claims that change yesterday's names:
    0xE4CB0 draws +0x17C against `VeritechPackArmor[+0x180]` and only while it is not 0, 0xEB7D0 draws
    +0x174 against the EntitySpec's hit points only once +0x17C is 0 (ScreenElement 26
    `PackArmorBarElement`, 7 `HealthBarElement`), the sniper's fire reads +0x290 and the charge +0x188,
    `VeritechFindMissile` compares the missile's +0x2AC with the entity's +0x184. Left as it proposed:
    `FPAPaired...` and the six types' record as `GunPodSpec` (its `left.txt` asks both).
  - `ai/` (65 renames, 113 lines): every renamed function's callers read (`audit_names.py show`): all of
    them the AI's (the script's reader, the entities' state machines, the action table at 0x1B1C3C), so
    the generic names the models gave (`ArrayAppend`, `StringTableAdd`, `FixedListAppend`) become the
    AI's own. `AITheme.ai`, an `EntityAI` in place, is `u8[768]`: a field cannot have a structure's type.
  - `hud/` (stopped mid-work; 59 renames, 104 lines, 10 types): callers read the same way, and two types
    in the C (ScreenElement 11 `TimerElement` draws at x 320, y 40 with a black shadow; 21
    `LetterboxElement` two quads the viewport's width). Its `MissionMessageShow` taken as a rename of the
    weapons' `MessageShow`; `SettingsMissionMenuTexts` is `VersusPauseMenuTexts`.
  - `enemy/` (stopped mid-work): its `partA.md`'s proposed lines (`proposal.txt` drawn from it; 12
    renames, 4 types: Entity 1 `BuildingTarget`, 64 `ExcaliburHiroDisabled`, Effect 28
    `GuardianThrustBlueEffect`, 5 `ThrownObjectEffect`, which nothing makes; `LevelGravity` at
    0x1B7708, the `BlastEffect` functions). Its `_work.md` (the battle pod fished whole, Entity 4 and its
    kin) has no proposal yet.
  - `levels/`: `tools/level_dump.py` (new), which reads the 59 levels to their end (29,208 records, 0
    short); nothing to merge.
  - `audit/`: its `suspects.txt` is `tools/audit_names.py` (new), run again after the merge: 809 flagged
    to 757 (rule 1, a type's function under another name, 106 to 40). Its batches for review were not
    done. `build/symbols.before_types.txt`, the symbols the C was written from, must go once the C is
    built again (it was yesterday's, and made rule 8 count 394).
  Measured (26-11-2026, two builds; the first linked without `pipeline.py names` and failed on the two
  recompiled-only functions the proposals named, `AIRunRulesOfClass` and `MessageShow`: the recompiled C
  takes its names in `names`, not `hand`): functions without a name in the decompiled C 320 to 300,
  without a description 523 to 506; reads at a raw address 8,019 to 7,463; data addresses written as
  numbers 6,127 to 5,721; the XBE's untyped bytes 820,787 to 622,609; up, as each new structure and type
  brings them: unnamed fields at a named place 2,085 to 2,185, unknown bytes 4,063 to 4,191.
  `tools/verify_c.py` 209 vectors, 0 different. The nine scenarios, the first time since 9db8491: every
  frame and file as the reference (8 minutes).
  Next: the audit's suspects by rule (`audit_names.py RULE`), the battle pod from `enemy/_work.md`, and
  what each session's `left.txt` asks.
- **The 300 functions without a name, dug by four agents** (26-11-2026, Sebas: go hard with names, Claude
  Sonnet 5.5 agents, no local worker, no build). The 300 `sub_` of the decompiled C cut into four lanes by
  their files (`build/sessions2/<lane>/todo.txt`, a brief they share in `build/sessions2/BRIEF.md`), each a
  proposal reviewed here and put in with `tools/apply_proposal.py`. **204 of the 300 named in
  `symbols.txt`; not built.**
  - `types/`: Trigger 5 `SpawnStateTrigger` (486 in the levels as "Spawn State", each with a
    SpawnGroupNode; three of its functions had the OnTime trigger's names); Steering 1, 2, 3, 4, 7, 8, 15
    by their callbacks alone (`TurnToPointSteering`, `TurnToHeadingSteering`, `FaceObjectSteering`,
    `StayAtOffsetSteering`, `HoldInputSteering`, `FollowWithinRangeSteering`, `AttachToObjectSteering`):
    nothing makes them by their number and no level places one, which each type line says; 22 functions,
    26 renames (the steering types' and the trigger's functions the waves had given family names).
    Node 22 and 23 left: neither made nor placed, and nothing in their code names them.
  - `effects/`: 89, most of them a type's one-line getter that a switch on the handle's type calls
    (`<Type>SceneGet`, `<Type>SceneObjectsGet`, `<Type>RecordGet`, `<Type>ConstantsGet`), each address
    checked against that type's Startup; sampled here (0xFB290 is the slot HitSpotRedEffect's Startup
    fills). 7 renames of family names that were one type's.
  - `objects/`: 47 (the families' shutdowns, `AIUpdate`, the handles' getters by family, the versus
    setup's rows); `SceneObjectGetFlags` is `SceneObjectGetModel` (message 0xF006 answered with the
    entity's +0x194 or a node's +0xD0), `SceneObjectTypeGetDescriptor` is `FPATriBarrelLaserWeaponSpecGet`.
  - `screens/`: 47 (screens' fields by who writes them, the formations by their tables at 0x1B77F0,
    `GameLoopSetMaxTicksPerFrame`, pad playback and recording, engine loose ends with `vc`);
    `ScreenElementFamilyGetElement` is `ButtonPromptElementSetButton` (it stores the button 0 to 11).
  - Left, each lane's `left.txt`: some 25 not functions at all (a bare `ret`, a tail in padding, bytes
    inside a table: the decompiler's function starts to look at, `symbols/seed_functions.json`), AI
    actions and conditions no rule uses, accessors shared by types that give the field opposite meanings,
    engine fields written and never read.
  - The comments that named functions by their `sub_` names rewritten (`audit_names.py comments`, 71
    lines in the round); the audit 757 flagged to 744. `build/symbols.before_types.txt` is now the
    symbols.txt the last build's C came from (`build/symbols.before_sessions2.txt`): it goes after the
    next build.
  Next: the build (`decompile.py build`, `pipeline.py names`, cmake, `verify_c.py`, the nine scenarios),
  then the audit's rules 2, 3 and 5 by hand.
- **The names the audit suspects, set right or kept** (26-11-2026, Sebas: go hard; Claude Sonnet 5.5
  agents, not built). `tools/audit_names.py`'s rules 2, 3 and 5 (563 names the models gave) read by four
  agents (`build/sessions3/<lane>/`), each name renamed with its evidence, kept, or left: 210 renamed (36
  rule 2, 35 rule 3, 139 rule 5), 305 kept, 33 left. Checked here: the renames that clashed between lanes
  (`SceneObjectCreateAndInit` is `SceneObjectSetTransform`: it fetches the object by its handle and gives
  it a matrix and a place, it makes nothing; `GameObjectDestroyAndSendMessage` is
  `SteeringSendControlInput`: message 0xF005, which `EntityApplyControlInput` answers;
  `ScreenFamilyHandlePadInput` is `ConfirmDialogScreenReadPad`, its one caller), the most called
  (`GameObjectFromIndex`, 87 callers, is `EntityGetAI`: the entity's +0x198 into `EntityAIs`), the
  screens' pad readers made one pattern (`XxxScreenReadPad`). Rule 9's engine prefixes by hand here (58:
  `VcObject...` to `vcObject...`, `GcAIData...` to `gcAIData...`). What a review kept is
  `symbols/audit_kept.txt` (`RULE  NAME  why`, new), which the audit skips while the name stays. Flagged
  744 to 242. A second pass, three agents (`build/sessions4/`): rules 1 and 6 (36 renamed: the Node pools
  by their place in the family's record, 0x10 + 4 x the type, checked on CinemaNode and
  PlayerStandInEntityNode; the shared Collect and Load by the types that share them; 16 weapons' one state
  machine `DirectFireWeaponStateMachine`), rule 8 (11: four AI action slots by their number and the rules
  that use them, five decompiler splits as `...Tail`; 68 kept: the AI tables' slots and the splits), the
  rest (22: `vcRandomGet` is `vcRandomAdvance`, it hands nothing back; StrafeAttack's and MaintainDist's
  own functions; the target lists by side). In all the audit's round: 337 renamed, 497 kept, the flagged
  757 to 29. Not built.
  Left: each lane's `left.txt` (the +0xD0 of the nodes, which means a thing per type; Male power armour's
  states 0 and 1; the Settings screen's two sub-screens); the build.
- **The files by what the names now say** (26-11-2026, not built). `symbols.py layout` knew one name of
  the game's, `GameObject` (game/objects), which the models had written on anything: once the audit gave
  those functions their own names it left 1,400 in game/unsorted (1,244 at f535473). Its rules now read
  what the round settled (`subjects`): in the game's code a name that starts with a type's name
  (`ConfirmDialogScreenReadPad`) or its family's (`EntityTakeDamage`) goes to that family's folder; in
  the engine's (from 0x10C670, `ENGINE_START`: the first function after the last type's) one that starts
  with an engine class's name without its vc (`TerrainGetHeight`, vcTerrain), but for `Object` and
  `Sound`, which the models wrote for anything; in both a class's name as it is and `GAME_WORDS`: the AI
  (game/ai, new: `AI`, `EntityAI`, `gcAIData`, `TargetList`, `ObjectPair`), the vector maths, and the
  subjects that are no type's (game/level, mission, saves, stats, timers, versus, loop; engine/files,
  movie, random, storage, new folders each). **game/unsorted 1,400 to 658**, 88 files (77), 866
  stretches (414: a name's subject is not always its neighbours' file). What was game/objects by the old
  fill and is honest now: 211 functions between two `GameObject` names that were no objects' (the
  timers, the game's loop). Left in unsorted: 203 without a name, and the models' `Object...` (76) and
  `Scene...` (43) names, which say no subject. The next build writes src/recomp/gen by these files
  (CMake globs the folders).
- **The game's part by subject, seven agents** (26-11-2026, Sebas: another batch, the game's part, cut as
  yesterday's sessions were; Claude Sonnet 5.5 agents; not built). Seven lanes, each following its subject
  through the code (`build/sessions5/<lane>/`: proposal, notes, left; the brief in
  `build/sessions5/BRIEF.md`), structures first. `tools/cross_proposals.py` (new) reads the proposals
  against each other before the merge (a function or a variable named two ways, a name for two things, a
  chain of renames, a structure with two sizes, a field's offset two ways); `apply_proposal.py` now puts
  a field in the place of the one its struct has at that offset. **Structures 64 to 240, fields 744 to
  1,595, variables 2,067 to 2,267; 112 of the game's 478 functions and pieces without a name named (102
  of its 159 functions), 173 renames.** What each brought, and what was checked here:
  - `player/`: `PlayerView` (the camera record in the Player's +0x50, its modes), `VeritechModel` (each
    VF-1's block: mode records, transformation motions, nodes), the veritech's states 4 to 11 by their
    functions, the entity's boost energy (+0x178; `EntitySpec` +0x18 its most). `PlayerFireWeapon` is
    `PlayerRespawnUnit` (checked: `GameObjectCreate(2, ..., 0x5C)` and message 0x3EE, no weapon;
    `vcGameTime + 3000`), `GameObjectUpdatePadDirections` is `PlayerKeepInsideBounds`.
  - `enemies/`: a structure a type for 31 entity types (the weapons' handles their Init stores, a mode
    or reload word), `EntityDeathRecord` and a `var` for each of 41, the shared code that had no name
    (`EntityUpdate` 0x1A480, `EntityStartDeath` 0x18DF0 with 86 callers, `EntityMoveOnGround`,
    `EntityMoveFlying`, `EntityMoveShip`, `EntityControlForce`), 28 fire functions by type.
    `WeaponFireAtTarget` made dust and splashes (`EntityUpdateDustAndSplash`); the Cat's Eye's and the MAC
    II's names were swapped.
  - `weapons/`: `MissileVolley` (message 0x3E9), `MissileLauncher`, `Missile` (up to four warheads,
    each its contrail and hit test), `Flare`, `EffectStart`, the trails' and blasts' records, the
    entity's list of the missiles chasing it (+0x1DC, what the HUD and the radar read). Seven names the
    audit had kept, set right by the deeper reading (checked: `MissileDetonate` makes the contrails,
    plays the launch sound and adds the missile to its target's list: `MissileIgnite`).
  - `level/`: `gcLevel` (fog, planes, colours, the types it uses, its music), `Objective`,
    `MissionMessage`, `MissionTimer`, `TimedEvent` and `EventData` (the AI's events: the models' slot and
    entry pools), `SavedGame`, `SavedGameSlot`, `DeviceSavedGames`; `GameMain`, `GameLaunch`, the logos.
    `GamePauseSet` is `CinemaSkipSet` (A or START half a second into a cinema; it calls
    `GameLoopSetPendingTicks` with what is left of it), the `GamePause...` timers are the mission's end's.
  - `ai/`: `AIGroup`, `FormationTemplate` (the tables at 0x1B77F0 decoded: wedges, a column, blocks),
    `PathGraphNode` (a point of the route finder's graph; `PathNode` is the level's path, Node 14),
    `EntityRoute`, thirteen steering types' records, `EntityAI`'s flags, skill, route and group words.
    **The AI's groups are dead in this build**: the group works with `group_mode` 1 or 2, every theme
    has 0 and so has every entity record of the 59 levels (three AIs of m1102 have a formation and a
    group id, with mode 0), so the `AIGroup...` names (the models' `GameObjectChildList`,
    `EntityChildList`, `EntityGroup`) rest on the code alone.
  - `hud/`: `MenuListScreen` whole (four arrays of 32: texts, icons, overlays, enabled), eleven more
    screens' records and fourteen elements', `ButtonPromptSprites` (12 sprites at 0x21CE60). The
    sub-screens' accepted and cancelled flags sit at offsets that differ by type (+0x140/+0x144,
    +0x144/+0x148, +0x184/+0x188 one way or the other), which is why their shared getters have no true
    name. `HUDScreen` +0x12C is the health bar and +0x130 the pack's armour bar.
  - `logic/`: `Node` (0xD0: name, flags, place and rotation in its parent and in the world, parent,
    children, state) and 21 node types' own parts, `Trigger` and 14 trigger types', `Action` and 27
    action types', `ObjectGroupComponent` and its 16 `ObjectGroupEntry`. **A level's script**: 1,211
    components, each an entry's up to 10 triggers asked every 250 ms (message 8000; a trigger's flag 2
    inverts its answer) and, all true, its actions sent 9000; 820 of the 2,379 entries used repeat. The
    +0xD0 word is the PlayerStandInEntityNode's object (`PlayerStandInEntityNodeGetObject`).
    `tools/level_dump.py`'s labels of the node's transform words set right by
    `GameObjectUpdateHierarchyTransforms` (checked: +0xAC angles, +0x58 the matrix in the parent, +0x88
    the world's; its reads were right).
  Clashes settled here: `Entity` +0x24 is `control_sideways` (the player's lane read it as lift;
  `EntityControlForce` multiplies it by `EntitySpec.speed_sideways`), the controls as `control_...`, the
  slot at +0x90 `move_effects` (dust for the walkers, thrusts for the veritech), +0x260 `launch_speed`;
  `EntityStart` +0x3C `owner` (a unit's Player, a missile's weapon's owner); two functions both called
  `VF1FighterFire` (the mode picks: `VF1FighterFireGun`, `VF1FighterFireGunAndMissiles`).
  Left for a pass of its own: the `Player...` names the audit kept that take an entity, not a Player
  (`PlayerListEntryEnable` and its three kin are the veritech's guns out and away; `PlayerDeactivate`,
  `PlayerInitialize`, `PlayerEffectsCreate`: `player/left.txt` has a name for each);
  `WeaponFireAtTargetFromHandle` and `...ObjectFromHandle`; `EntityListHasEntries` (`AIGroupHasMembers`)
  and `TypeIndexGet` (`AIGetSkill`); two existing vars' types (`StorageDeviceSavedGames`, `Stats`); the
  319 pieces (10 named: most are a state machine's cases); 24 screens' and 14 elements' records; the
  buildings' record (0x494 bytes, described in `weapons/left.txt`), the items. game/unsorted 658 to 624;
  the audit flags 40.
- **The game's data by its types' blocks, eight agents** (26-11-2026, Sebas: another batch; Claude Sonnet
  5.5 agents; not built). The decompiled C of the game read or wrote 6,142 addresses of data as numbers
  (9,204 places; counted from the last build's C against the `var` lines, `build/raw_reads_1126.json`),
  4,003 of them in the entities: a type's `_Register` and `_Startup` fill the type's block in `.data` with
  pointers to its constants in `.rdata`. Eight lanes by the kind of type (`build/sessions6/<lane>/`, the
  brief in `build/sessions6/BRIEF.md`): armours, veritech, rdf, zentraedi, weapons, screens, effects,
  misc. **Variables 2,266 to 4,169, structures 240 to 283, fields 1,595 to 1,874; the game's addresses
  without a name 6,142 to 384** (the places that read them 9,204 to 769, by the same count: the build
  will say how many become a field's name and how many `Var + 0x..`).
  - The lanes found the blocks are made of records that exist: a type's block is its model, an
    `EntitySpec`, a `MechMotions`, an `EntityDeathRecord`, then its own tail (nodes, launchers), so most
    of it is a `var` a record (`PlayerFemalePowerArmorSpec EntitySpec`), not a structure a block: the C
    names a record's fields only where the record has a var of its own. New shapes shared by many types,
    one name each after the lanes' several: `MissileLauncherData` (0x278, what `MissileLauncherSetData`
    copies to a launcher's +0x20; some 40 vars), `MechMotionsConstants` (walk, run, blend, run back),
    `AimNodeLimits` (six floats for a node's record: which is which not proved), `vcObjectList` (0x48: 16
    clones of a sound, a count, the next; `ObjectCloneArrayCreate` is `vcObjectListCreate`),
    `ShipConstants` (the four ships' constants, their own order), `BurstRecord`, `AttachedRecord`,
    `MuzzleFlashRecord`, `TrailConstants`, `BlastConstants`, `Building`, `Item`.
  - The texts. `symbols.py texts` names a text by its words and, where the same words are in several
    places, by the one type that uses each; run again with the types named since, it names 1,073 (952).
    It cannot tell apart the same text twice in one type (a mech's motions), which the lanes named by the
    field each fills: their 1,056 `char[N]` lines were set aside, the ones the tool still left without a
    name (1,001) checked against the XBE's bytes (a string of that length at that address) and put in a
    section of their own. Five "empty names" that point at padding left out.
  - The pilots' heads were not heads: five functions (`VF1SSkinTexturesGet` and its kin, the models'
    `PilotHeadTextSetup`...) hand `SkinTextApplyToObject` the textures of one of eleven skins of a VF-1
    model (map1, map2, eye, cockpit glass: 44 names a function).
  - Clashes settled here (17 between misc and the screens' and effects' lanes, the same variables
    twice): by the evidence each line had (`TargetAcquiredSound` and `TargetSwitchSound` by their wavs;
    `CameraNodeCurrent` the handle and `CameraNodeActive` the flag; the confirm dialogs' handles, the
    main menu's veritech slot, `MissionUnlocks` and the medals' layout as the screens' lane had them).
  **Three faults of the round before, found by this one's checks and mended**: (1) `VeritechModel` was
  0x17B0 and covered the next type's `GameObjectType`, which has its var: 0x1768; (2) `SavedGameLoaded`
  (a `SavedGameSlot`) covered `Cheats`, `AwardRanks` and `PaintDesignsEarned`: no var line for it while
  those have theirs; (3) `tools/symbols.py` reads an array's size in decimal and skips the line
  otherwise, without a word: five fields written `u8[2C]`, `u8[34C]`, `u8[2E4]` were not read at all,
  and `DeviceSavedGames.slots`, `u8[3700]` for 0x3700, was read as 3,700 bytes: all six in decimal now.
  `tools/check_symbols.py` (new) tells all of that and more of `symbols.txt` against itself (a line read
  as nothing, a size that fits only as hexadecimal, variables or fields that overlap, a field past its
  structure, two lines for an address, a name for two things): 0 told now; `tools/cross_proposals.py`
  tells the proposals' variables that overlap each other or the ones there are.
  Left: the 384 addresses (floats every draw function shares at 0x18Exxx to 0x190048, the layouts'
  floats, single words); the engine's 281 addresses, not this round's; names the audit kept that these
  lanes' reading contradicts, with the earlier ones a pass of its own: `InputRepeatStateClear`,
  `InputRepeatAdvance` and `InputRepeatFlagGet` are the credits' (clear, scroll, finished),
  `SoundPlayTargetLost` plays the slot made from "TargetAcquiredM.wav" and `SoundPlayTargetAcquired` the
  one from "TargetSwitch.wav", `ControllerItemsDisabledSet` writes `PlayerControlsOn`; `vcScreenRect`, a
  `data` line some 60 functions use, as a `vcRect` var; `SavedGameSlot.record` hides the `SavedGame`'s
  fields; the launcher record's two tables (+0x2C, +0xEC) the Excaliburs fill and nothing reads.
- **The parameters' names, eight agents** (26-11-2026, Sebas: another batch; Claude Sonnet 5.5 agents;
  not built). The decompiled C calls a parameter by its place (`arg0`, a register) some 45,000 times in
  the game's code, and `symbols.txt` had 55 `param` lines for 41 functions. Of the game's 2,718 named
  functions with parameters (8,482 of them, 7.2 MB of C), the densest 2,117 went to eight lanes
  (`build/sessions7/<lane>/`: `functions.c`, the lane's functions as the last build wrote them with
  today's names put in; the brief in `build/sessions7/BRIEF.md`). **4,253 parameters named in 1,892
  functions; `param` lines 55 to 4,308.** `tools/check_params.py` (new) reads a proposal of `param` lines
  against the functions' signatures in the decompiled C: a register the function does not take, a
  (function, register) named twice or already, a name that is not snake_case, a keyword or a register's
  own, two parameters of a function with one name, a name the function's C already uses (which would
  not compile): every lane ran it to nothing told, and so does the whole. Its first version counted the
  words of the next function's description as names of the C (mended while the lanes ran; the AI lane's
  `owner` for an entity went back to `entity` where the mended check takes it).
  - Shapes made one across the lanes: a state machine is `entry`, `object`, `state`, `message`, `data`
    (190 of them; settled here against `GameObjectDeliver` before the lanes started) and, in the 55 with
    a sixth, `time` (`GameObjectDeliver` hands `GameObjectTime`); an update `entry`, `object`, `time`; a
    `_Register` `family` (it stores the type at the family's +0x2C: 236); a `_Load` `file`, `type`,
    `family_version`, `version`, as `GameObjectType.load` says.
  - 358 descriptions that named a parameter by its place say its name now (601 `argN` in them).
  - Left by the lanes (their `left.txt`, 2,327 lines): 1,818 registers the function never reads as an
    input (`ebx`, `ebp`, `esi`, `edi`: what the decompiler could not prove preserved, a matter for its
    signatures, not for names), 418 `argN` (by-value blocks whose stack layout the C lost, words only
    handed on to a callee without names), 91 others. The parameters that come in a register are the
    least sure (entities_a: Ghidra's C and the build's call sites do not always agree on what a
    register holds). Not in the round: the 601 functions past the lanes' budget (1,549 parameters), the
    engine's (5,760 uses), `GameObjectSendMessage` (message, sender, receiver, data, size) and
    `GameObjectCreate` (family, type, data, size), which only the recompiled C has.
  - Names the lanes saw wrong, for the pass of its own: `EntitySetTargetHandle` sets `Entity.lock_on`
    (its second parameter is `enabled`); `CinemaNodeInit`'s description says Reticle; `ReticleDrawElements`
    walks the CinemaNodes; the `Player...` functions that take an entity (`hud/notes.md`,
    `screens/notes.md`, `nodes/notes.md`, `entities_a/notes.md`).
- **The build of the day's rounds** (26-11-2026, 22:43 to 23:10, on 6009c1f). Everything of the day in
  one build: the decompiler took the 219 new structures, 2,100 variables, 4,253 parameters and 546 renames
  at once (4,374 functions written, the analysis worked out again in 19 minutes; `pipeline.py names`,
  a full compile) and it linked at the first try. `tools/verify_c.py` 209 vectors, 0 different. The nine
  scenarios every frame as the reference: eight in the run of all, Goodbye Graystone 4 of 30 dumps its
  own way from frame 3120 in that run and its reference twice run alone after it, the race this file
  already has (the game's thread and the sound mixer's: "Load brings it out", Besieged and Force of Arms
  at frame 2880 on 05-11-2026): `verify_c.py`, `noise_report.py`, `coverage.py` and an agent ran beside
  it. A third sighting: the scenarios are to run alone.
  Measured against the build of 19:35: functions without a name in the decompiled C 300 to 79, without a
  description 506 to 285; parameters named by their place 88,928 to 58,535; CPU registers as variables
  211,971 to 202,880; reads at a raw address 7,463 to 1,312; data addresses written as numbers 5,721 to
  727; the XBE's untyped bytes 622,609 to 314,190; the functions in no subject's file 204 to 124. Up:
  memory at a named place no field names 2,185 to 3,869 (the new variables' records, whose words nobody
  named: the next thing to name); flags as variables 1,402 to 1,405; the XBE's unknown bytes 4,191 to
  17,443: 583 runs after a variable that ends where its type says, most of them zeros (two of 4,440
  bytes at 0x21A024 and 0x21B42C, 720 at 0x24EC30, 632 at 0x21DFF8), which counted as referenced data
  "up to the next known thing" before: each says a variable is longer than its line, or a neighbour has
  none (`analysis/coverage.txt` lists them, largest first).
- **The 79 functions left without a name: 30 now** (26-11-2026, Sebas: the 79 as the aim after the
  build; built 23:28 to 00:05, on eff85c7). 30 of them were pieces the disassembler cut off the function
  before them (`tail_jump_alias`, no caller): 26 named after it here, read in the built C, `XReturn` a
  lone ret and `XTail` a longer end (`build/sessions8/pieces/`; each kept in `symbols/audit_kept.txt`
  under rule 8). 49 were functions, read again by an agent with the day's structures
  (`build/sessions8/last/`): 23 named. The floats "nobody writes" of the menus' arrows are the width
  and height of `MenuArrowDirection0Sprite` (`MenuArrowGetWidth`, `MenuArrowGetHeight`); 0x269C0 and
  0x269D0 set and read `GameplayLevelOn`; the six AI actions no rule uses by their place in the table
  at 0x1B1BB8 (`AIActionGoState4`, `5`, `10`, `11`, `12`: the state's number is all they have, no
  behaviour of aidata.spt has those states; checked: 0xABCE0 is `AIRequestState(ai, 4)`);
  `ScrolledTextOpenAtOnce` said the opposite of its value (0 opens at once): `ScrolledTextOpeningAnimated`.
  Measured: functions without a name in the decompiled C 79 to 30, without a description 285 to 236;
  `verify_c.py` 209 vectors, 0 different; the nine scenarios, run alone, every frame as the reference.
  The 30 left, each with its reason in `build/sessions8/last/left.txt`: 9 of the engine that write
  fields nothing reads (0x12FEC0, 0x13B570, 0x13B5E0, 0x13B650, 0x13EF40, 0x13EFC0, 0x140680, 0xD36B0,
  0xE6560); 5 that wait for `LevelSelectScreen`'s and `MissionMenuElement`'s records (0xB9620, 0xB9650,
  0xB9720, 0xB9750, 0xE7A70); 4 that several types share at offsets each reads its own way (0xA3830,
  0xA50B0, 0xBE000, 0xBE030); Node 23's two (0xDA610, 0xDA720); 0x25390 (1 whichever way), 0x4DD70
  (reached only from a function nothing calls), 0x4FA20 (not read to its end), 0x9CE70 (`EntitySpec`
  +0xE8 has no name), 0x113110 (a wrapper of `DoNothing`), 0x10FA40 (it sorts the rumble effects 1, 5,
  10 and 11 from the rest; what that class is, not shown) with its two ways out (0x10FA58, 0x10FA5E);
  and two that are bytes of data read as code (0xA85C3, 0xC1C85). The mend at the root, not done: the
  decompiler should not write what is no function (`symbols/coalesce.json`, which the recompiler
  takes, is empty).
- **Seven passes of names, not built** (28-11-2026, Sebas: "6 o 7 pasadas antes de tener algo", Claude
  Sonnet 5.5 agents, no local worker; `build/sessions9/<lane>/`, each brief `build/sessions9/BRIEF*.md`,
  each proposal checked and crossed here, then `apply_proposal.py`; `build/symbols.before_sessions9.txt`
  is the symbols.txt the last build's C came from). symbols.txt +3,241 lines; `check_symbols.py` 0 told,
  no two of the 4,445 variables overlap. Built the same night (decompile 934 s, a fresh analysis): it
  compiled at the first try (no parameter met a local); `verify_c.py` 209 vectors, 0 different; the nine
  scenarios, run alone, every frame and file as the reference. Measured (`noise_report.py`, saved): the
  fields at a named place 3,869 to 1,992; reads at a raw address 1,312 to 193; data addresses as
  numbers 727 to 306; `argN` in the C 58,535 to 29,062; decompiled functions without a description 236
  to 6, without a name 30 to 21; the XBE's untyped bytes 314,190 to 133,200. Up: its unknown bytes
  17,443 to 22,707 (each variable now has its size, and what lies past it is no longer "referenced up
  to the next known thing") and the stack slots by one.
  1. The fields at a named place (3,869 reads, 2,176 of them the 34 unnamed words of the 64 `EntitySpec`
     records): 30 of `EntitySpec` (the turns' thrust, brake and rate for yaw, pitch and roll, the
     limits along its own axes, the follow camera, `view_angle`, `walks`, `ai_flags`; 0x20, 0x64, 0xC8,
     0xD0 left), `AimNodeLimits` as six fields, the motions' records, `VeritechModel`'s ten specs, the
     trails, the launchers' `volley_spread`; 8 variables given their structs.
  2. The raw addresses (1,312 reads, 727 data addresses as numbers), three lanes by range: 272
     variables, 10 structures, 45 fields (the sound's 64 voices, the music stream, the pads' rumble, the
     vertex buffers and shaders, the render state stacks, the terrain's pools, 53 strings by their bytes).
  3. The 236 functions without a description: 230 described (`comment sub_XXXXXXXX` works: the loader
     keys comments by name).
  4. The 3,144 stack parameters still `argN`, eight lanes (`params_*/functions.c`, `mk_params.py`): 2,362
     named.
  5. The audit's suspects (67): 12 renamed, 25 comments set right, 37 kept; flagged 67 to 15 (10 of
     them rule 8, which the C older than the renames makes).
  6. What the lanes said contradicts the code: 15 renamed. The terrain's "layers" at +0x2A7AC are a
     `vcDecalMgr` (class 0x1F, eight groups of 0x34 bytes): `DecalMgr*`, `DecalGroup*`;
     `CircularBufferRead`, `SplineGetDirection`, `ShadowBounds*`, `PathRoute*`. 8 of the 30 `sub_`
     named (`PadRumbleEffectIsMovement`, `MoveToPointSteeringSetFlags`, `vcMaterialSetOpacity`,
     `ChapterSwitchScreenSet*`).
  7. A random sample of the day's lines (190) read against the code by two agents that wrote none of
     them: 174 right, 12 wrong, 4 doubtful; the 12 set right (`EntitySpec`'s camera swing had yaw and
     pitch the wrong way round: +0xD8 is given the heading; `VersusAutoTargetOn` is `VersusAutoTargetOff`;
     `SystemLaunchNewImage` is `SystemLaunchDashboardForBlocks`; `GameObjectUpdateYawTurn` turns the
     roll). Where the wrong ones were: pairs (yaw and pitch, on and off, left and right) named from one
     function's order; what a multiplication or an x87 expression does, read from Ghidra's C rather than
     the disassembly; arguments the recompiled C hides (`x86_call(..., 0)`); names of the earlier waves
     against today's fields. Data lines (strings, strides, sizes, tables) held.
  Next: the build (`decompile.py build`, `pipeline.py names`, cmake, `verify_c.py`, the nine scenarios)
  and `noise_report.py`; a param name that meets a local stops the compile (the 12 of the `sub_` named in
  pass 6 and the decal manager's went in without `check_params.py`, which knows the C's old names).
  After it: the parameters typed by their structure (`param_structs` exists in `tools/decompile.py`'s
  names and nothing fills it: `MEM32(entity + 0x174u)` stays 112,640 reads at a computed address until
  it does); the other decal names (`EntityAddHit`, `ParticleQuadBuildFromDirection`, `RingMeshBuild`,
  `ObjectCacheAddNearbyEntry`..., `fixes/notes.md`); the other versus rows' flags read by their texts
  (0x3A9 On, 0x3AA Off); each lane's `left.txt` (946 lines).
- **The parameters typed by their structure, and no decompiled function without a name** (29-11-2026,
  Sebas: "dejar en 0 las descompiladas sin nombre, dar struct a los parametros"; Claude Sonnet 5.5 agents,
  `build/sessions10/`). Built, `verify_c.py` 209 vectors, 0 different; the nine scenarios, run alone,
  every frame and file as the reference. Committed (`eeb8d3c`).
  1. The tool (`build/sessions10/tool/notes.md`): `param FUNCTION REG NAME STRUCT` and
     `struct NAME SIZE BASE`. The decompiler follows a parameter's structure in its own function (copies,
     constant moves, a `u32 STRUCT` field read through it) and writes `Entity_motion_flags(entity)`; an
     offset the struct names nothing at, inside its base, reads the base's field. symbols.py, check_symbols,
     check_params, apply_proposal, cross_proposals, decompile.py, x86/emit.py. `NOT_FUNCTIONS` in
     decompile.py leaves the two tail-jump entries inside `EntityAISetSlot` and
     `TextEntryScreen_StateMachine` to the recompiled C.
  2. Six lanes over the 2,877 parameters the C reads as a pointer (`survey_params.py`,
     `params_as_pointers.json`, `check_paramstruct.py`): 1,773 given a structure
     (`apply_paramstruct.py`), then 19 of the 24 a function also hands back (`*p_esi`) named and typed
     (`outputs24.proposal.txt`); the other 5 are registers the function only writes, no parameter. The
     build: 1,792 followed, 9,833 accesses in 1,279 functions, 0 refused (`analysis/param_structs_refused.txt`).
  3. 152 structs given their family's base (`add_bases.py` from the `type` lines, then Missile and
     Veritech over Entity, GunPodWeapon and MissileLauncher over Weapon).
  4. The unnamed lane: the last 19 `sub_` named, `vcShadow`, `vcObject`, `vcSkyScene`, `RawBlockNode`.
  5. Then 4 more read through their pointer as they start (`MEM32(*p_esi + 0x194u)`; `check_params.py`
     takes those now) and eight fields lanes (`BRIEF2.md`, `BRIEF3.md`, `fields_1..8/`) over what was left:
     125 structures declared (`Matrix3x3`, `Matrix4x4`, `Quaternion`, `Camera`, the vc classes' records,
     `vcSound`, `vcMusic`, `Effect` and its types, `AIPool`, `PathRoute`, `NodeStart`, sixteen screens,
     `MissionMenuElement`, `CollisionHullEntity`, the steering starts, `DirectFireWeapon`,
     `ObjectSwapStructure`...), about 560 fields, 464 parameters more. `vcObject` and `vcShadow` over
     `vcSceneObject`. Crossed: two clashes set (`Item.present`, `MacIICannonWeapon.shell_object`).
  6. A third round: the 47 state machines' `message` and `entry` still untyped (`GameObjectMessage`,
     `GameObjectEntry`, as the other 515; their reads past those are the object's, through the register
     reused); fields_9 named and typed 24 in-out registers a function reads as it starts (the other 21
     only saved or scratch: no parameter); fields_10 and fields_11 over the 350 left: 70 typed, 17
     structures more (the steerings' start records, `WeaponStart`, `TriggerStart`, `ObjectReplacedMessage`
     for 0xF009, `ObjectTransform`, `ColorRGB`, `Plane`, `Container`, `XINPUT_STATE`...).
  Of the 2,877 parameters the C reads as a pointer: 2,398 typed; 479 left, each with its reason in a
  lane's `left.txt`: 211 handles (`GameObjectFromHandle` resolves them: a number, no pointer), 165 a state
  machine's or a message's `data`, `state` or `time` (a different thing for each message, an out slot, or
  one word), 70 a number, float, string or word, 28 registers the function only saves or uses as scratch,
  5 whose record the code does not settle (`ObjectRemoveAction`, only the recompiled C calls it;
  `EntityCopyPositionFromObject`'s target, a position at +0xB8 no structure has; two `_Load` files read
  through another register; `vcDefault_CollectFirstChild`, several classes share it). The last
  build follows 2,397 parameters, 13,752 accesses in 1,627 functions, 0 refused.
  Measured (`noise_report.py`, saved): decompiled functions without a name 21 to 0, without a
  description 6 to 0; memory at a computed address 112,551 to 98,874; raw addresses 193 to 182. Up:
  memory at a named place no field names 1,992 to 6,877 (what was `MEM32(p + n)` is now
  `MEM32(Entity_orientation_VA(missile) + 0x8u)`: the list of fields to name); the recompiled C two
  functions more (the two non-functions).
  Next: the 6,877 unnamed fields (Entity's matrix at +0x38.., EntityAI, the words each lane's left.txt
  lists); `GameObjectTakeDamage` may be the direct-fire weapons' shot (fields_6/notes.md: check); `local ... STRUCT` for pointers a function gets from a handle (EntityRecharge's esi); a
  structure handed to a callee and back from one; symbols.txt's header (lines 1-31) to
  describe the two new words (the lines are in the tool's notes).
- **The reads inside a field, and the bytes no field named** (29-11-2026, Sebas: "vamos con otra tanda";
  `build/sessions11/`). Built, `verify_c.py` 209 vectors, 0 different (a first run mapped no XBE code: 0
  vectors, a second as always); the nine scenarios, run alone, every frame and file as the reference.
  Committed (`3465289`).
  1. The survey (`survey_fields.py`, `unnamed_fields.json`): of the 6,877 reads at a named place no field
     names, 6,304 were inside a field that is there (3,309 an embedded record declared as `u8[N]`, 1,253 a
     float array's element read as a word, about 1,000 a field read with another width or kind, 470 a char
     array's bytes) and 573 bytes no field covered, at 45 places.
  2. The tool (`build/sessions11/tool/notes.md`): a field whose type is a structure in place, `field OWNER
     OFFSET NAME STRUCT` or `STRUCT[N]`: a read inside it is the inner structure's field,
     `EntitySpec_motions(VeritechModel_battloid_spec_VA(edx))`; a f32 field or variable read as a word goes
     through `X_f_BITS(p)` (the same bytes; noise_report counts those as floats carried as bits now).
     symbols.py, check_symbols, x86/emit.py, decompile.py, coverage.py, ghidra/prepare.py,
     weapons_check_proposal.py.
  3. 22 embedded records given their structure: the ten `VeritechModel` specs (`EntitySpec`), `Player.view`
     (`PlayerView`), `AITheme.ai` (`EntityAI`), `Missile.launch`, `SavedGameSlot.record`,
     `DeviceSavedGames.slots`, `FriendlyReticleElement.slots`, `CiviliansNode.lanes`,
     `ObjectGroupComponent.entries`, the two launchers' `MissileLauncherData`, two `UiElement`s.
  4. The gaps lane: 22 of the 45 places named (`EntitySpec.knock_back_limit`, `camera_look_ahead`,
     `ItemSpec.radius`, `SceneHitQuery.hit_normal`, `TurretCannonSpec.owner_reload`, the motions' empty
     slots); `GameObjectGetVcObjectField` is `TurretCannonGetOwnerReload`. Its `left.txt`: 23 words the
     code writes and nothing reads (EntitySpec +0x20 and +0xC8, the weapons' second word...).
  Measured (`noise_report.py`, saved): the reads at a named place no field names 6,877 to 1,030. Up: the
  floats carried as their bits 1,467 to 3,850 (the `_BITS` reads, counted there now: they were
  `MEM32(X_VA(p) + n)` before); the XBE's unknown bytes by 4.
  Next: the `u8[N]` records still bytes (the Veritech modes `u8[44]`, the `*_sounds u8[72]`,
  `Missile.warhead_slots`, `Building.stages`, `CinemaNode.events` a list head, the names as `char[64]`);
  `VeritechConstants` past +0xC (`VF1SXVeritechBattloidConstants_VA + 0xCu` in VeritechConstantsInit); a
  float constant stored as bits (`Player_sniper_zoom_BITS(p) = 0x3E99999Au`) written as the float;
  symbols.txt's header for the new syntax.
- **The parameters still named by their place, and the arguments a caller builds** (29-11-2026, Sebas:
  "sigamos"; `build/sessions12/`). Built, `verify_c.py` 209 vectors, 0 different; the nine scenarios, run
  alone, every frame and file as the reference. Committed (`0482669`).
  1. Where the 29,056 `argN` were: 2,908 in the signatures' own 767 stack parameters (370 functions), the
     rest locals a caller builds a call's stack arguments in, 4,703 `x86_call` lines.
  2. The tool (`build/sessions12/tool/notes.md`, `tools/callees.py`): those locals take the callee's
     parameter names, from its param lines (any function now: the C runtime's, the XDK's, the recompiled
     ones; `check_params.py` checks their places against `analysis/callee_signatures.json`, the hand-written
     entries or the XDK's convention) or from a hand-written function's prototype in `src/game/`. 58 param
     lines for the C runtime and five recompiled game functions (`crt_free ptr`, `crt_calloc count size`,
     `GameObjectTypeRelease family type`...).
  3. Eight lanes over the 767: 521 named (`args_*/proposal.txt`), the rest in each `left.txt` (slots the
     function stores and never reads, most; `SceneObjectReactToNearbyPlayer`'s arg1..arg27 are a 0x68-byte
     record passed by value). Three names set right: `LevelClampObjectToBounds` arg1 `velocity`, arg2
     `next_position`; `GameObjectEntryDestroy` arg0 `type_record`, arg1 `entry` (the day before's
     review kept arg0 `entry` against GameObjectDeliver's name of then: wrong); `EntityFollowPathToPoint`
     arg1 `entity`.
  Measured (`noise_report.py`, saved): `argN` in the C 29,056 to 8,825; nothing up.
  Next: `GameObjectSendMessage`'s places (546 argument words), `EntityStartDeath`, the XDK's
  (`IDirectSoundBuffer_*`: `xdk_symbols.json` has their names); 918 words a caller leaves on the stack past
  what the callee takes; `verify_c.py`'s harness sometimes cannot map the XBE (an access violation before it
  prints: `setvbuf(stdout, NULL, _IONBF, 0)` in its main is the likely fix); the descriptions the lanes'
  `notes.md` say are wrong (`vcFileReadCheckedBlock`, `LightEnableFromObjectLists`,
  `LevelBoundsSteering_StateMachineTail`, `HUDScreen_CreateWidgets`).
- **A block of six lanes and three sessions, one build** (29-11-2026, Sebas: "bloque generoso de cosas
  para probar por cada build", "3 sesiones mas"; `build/sessions13/`). Built once: `verify_c.py` 209 vectors,
  0 different; the nine scenarios, run alone, every frame and file as the reference. Committed (`064b004`).
  1. `tools/infer_param_structs.py` (`build/sessions13/tool/notes.md`): a parameter's structure from its
     callers and callees (the build dumps `analysis/param_flow.json`), refusing handles, a message's data,
     disagreeing callers, reads past the size. Fixed point in two rounds: 187 parameters (a sample of 20: 19
     hold). 13 parameters typed by hand were handles (`suspects_3.txt`): untyped, `*_handle`.
  2. The calls lane: 159 param lines for 73 callees (`GameObjectSendMessage message_id sender receiver data
     data_size`, `EntityStartDeath`, the XDK's).
  3. The recompiled side: four lanes named and described 325 of its 342 game functions still `sub_` (most
     pieces cut off the function before them, `XxxTail`), 90 parameters; the libs session 445 of the 450
     Bink, CRT, D3D8, DirectSound and XAPI ones, 86 parameters; the comments session 1,071 descriptions.
     `D3D_LazySetCombiners` and `D3D_LazySetShaderStageProgram` had each other's names (method 0x1E70).
  4. The misc lane: four descriptions set right, 40 `VeritechConstants` fields, `VeritechMode`,
     `MissileWarhead`, `BuildingStage`, `EntityDeathStage`, `AIPathChoice`, 25 byte fields given their
     record (`*_sounds` are `vcObjectList`s, the names `char[64]`).
  5. The memory session (`build/sessions13/memory/report.md`): 83% of the reads at a computed address are in
     the 861 functions whose stack stays in guest memory because one stack address is used as a value;
     lifting their calls and saves as slots removes 42,331 directly, and keeping in memory only the slots
     whose address escapes about 6,800 more (from ~97.3k to ~48k). The ranked plan of 13 changes is there.
  Measured (`noise_report.py`, saved): the recompiled C's functions without a name 832 to 63, without a
  description 1,903 to 65; `argN` 8,825 to 5,945; memory at a computed address 98,805 to 97,278. Up: the
  named places no field names 1,030 to 1,117 and the floats as bits 3,850 to 3,967 (more typed reads, into
  gaps), the recompiled C's registers by 11, the slots by 2.
  Next: the memory report's #1 and #2 (the stack of the 861 functions, `tools/core/decompiler/stack.py`);
  meanwhile its #5, #6, #7 (a table's field at a computed record, typed tables and strides, call results
  typed); `FormationBuildPositions` builds a building's stages (a rename); `infer_param_structs.py 4` after
  this build.
- **The next block of lanes and sessions, one build** (29-11-2026, Sebas: "hae muchas sesiones, ataca de
  a mucho"; `build/sessions14/`, `build/sessions15/`). Built with the old stack: `verify_c.py` 209 vectors,
  0 different; the nine scenarios, every frame and file as the reference (this project's only load; other
  projects' were running). The logs are in `build/sessions16/block/`. Against
  `064b004`: 48 structures more (475), 692 fields more (3,466), 296 variables more (4,743), 52 functions named and 15 renamed, 237 parameters more with a structure (2,918);
  `check_symbols.py` 0 told. The proposals' clashes were settled by the evidence in their lines.
  1. The fields and parameters lanes (`sessions14/params_1`, `params_2`, `fields_a`, `fields_b`), each with
     its `left.txt`.
  2. The tables session (`sessions15/tables/notes.md`), the data session (`data/notes.md`: measured on a
     copy of symbols.txt, the untyped bytes go from 123,246 to 4,298 and the unknown from 22,715 to 22,843,
     as the build then gave; 32,190 of them are its `# unused:` lines), the typing session's structures
     (`typing/structs.txt`; its handles and results wait for the tool, below).
  3. The recompiled side's last `sub_` (`recomp/notes.md`: expected, 63 without a name to 10 and 65 without
     a description to 11; the build gave 11 and 13, the two or so more not looked into).
  4. The audit of the day's lines (`audit/verdicts.md`): 37 of the 305 sampled wrong (12.1 %), 6 of them by
     older lines. The recompiled pieces reviewed whole (`recomp_review/notes.md`): 384, 241 right, 129 wrong,
     14 fixed by the audit already. Their fixes are in.
  5. 0x11300 is `GameSessionCheckEnd` (was `VersusMatchPauseUpdate`): the callback `GameLoopRun` calls once a
     frame after the ticks, in every kind of match; it handles no pause and draws nothing.
  The build: 4,372 functions, 2,918 parameters followed, 16,874 accesses in 1,892 functions, 0 refused; the
  decompile took 14 minutes. A first one did not compile: `D3D__TextureState` and
  `vcRenderTextureStageStates`, declared as records, are indexed as words by `src/game/engine/render.c`
  (C2106), so both are `u32[128]` again. `verify_c.py` compared in two of its three runs; the third could not
  map the XBE's code, as it does now and then.
  Measured (`noise_report.py`, saved): the recompiled C's functions without a name 63 to 11, without a
  description 65 to 13; memory at a computed address 97,278 to 94,867; at a raw address 182 to 68; data
  addresses as numbers 305 to 93; `argN` 5,945 to 5,886; the decompiled C's registers 202,058 to 202,044;
  the untyped bytes 123,246 to 4,298. Up, each looked into: the floats as bits 3,967 to 4,344 (all 377 are
  `X_BITS`, more float fields typed); the named places no field names 1,117 to 1,132 (reads of another width
  or inside what is named now, such as `Trigger_state`'s byte, less those that went); the unknown bytes
  22,715 to 22,843 (words past what is now described, which the code does not reach); the recompiled
  registers and the decompiled flags, one each (words in a comment, `ebx` and "zero"; the C has none more).
  **A bug of the decompiler, not of the game, found while checking the stack branch**: the "reconnect
  controller" text (0x7EE, two `%d`) gets no number. The original hands `crt_sprintf` four words (the
  buffer, the format and two numbers, pushed before vcStringManagerGetText's own arguments); the C hands it
  two, at four calls (they return to 0x1110B and 0x11180 in GameUpdate, 0x358E6 and 0x3592C in
  PlayerPadCheck). It is the third step of `decompile.site_count`, the words pushed since the call before: a
  guess. The C at 064b004 and this block's have it (PlayerPadCheck's since b85498d), and no scenario shows
  that text. Fixed on the stack branch (e67bee2 the tools, 50b26c6 the generated C; below), not here.
  The two branches that followed, one at a time, are both in main since 30-11-2026 (below); their notes
  are in `build/sessions16/branches/` (not in git): `stack/` and `handles/`.
  - `claude/stack-lift-b609b6`, the count of a call's words (29-11-2026): what the callee drops, else what
    the first `add esp` or `pop` that frees the call's first word frees, less the words of the calls before
    it and the locals (`recompiled.Scan.call_words`); where the code does not say, the stack in memory
    whole or the function left recompiled, nothing guessed. By its report, of the 1,967 calls whose caller
    says the count: 1,272 as before, 18 handed more, 264 fewer, 50 in functions new to the C, 357 in
    functions with the stack in memory, 6 with no count (all in functions with the stack in memory). Seven
    of the 18 were short in 064b004's C, five return addresses: the reconnect text's four and
    SplineNode_Load's vcFormat at 0x3AD85, whose object's name gets another number (nothing followed that
    looks it up). 4,380 functions (8 more), 699 with a frame, 183 with all their stack in memory;
    `verify_c.py` 209 vectors, 0 different; memory at a computed address 97,278 to 56,774, registers to
    179,469, `argN` 5,945 to 4,375; up from 064b004, the slots to 19,212, the floats as bits to 6,067, the
    data addresses 305 to 340, the named places no field names to 1,132, the flags to 1,410 and the raw
    addresses to 185.
    Checked from here: the 235 frames of its nine scenarios are the references' (the save's five files not
    compared); the reconnect calls hand four words in the original's order and ChapterLoadingScreenDraw's
    three; none of the 1,961 counts of its table is under what the callee reads; the 51 `crt_sprintf` and
    `vcFormat` calls outside whole stacks whose format is a constant have just the words it asks for; of the
    29 with the format made as it runs, the 11 handed fewer words are right by the original's
    instructions, the other 18 not looked at. Left open by its notes: a callee that reads no argument does
    not mark its words, so the next call may be handed some of them too (`StringTableInit`, as before);
    the reconnect text, the mission complete, medals, awards and sniper screens are in no scenario.
  - The same branch's first part (45c41e1 the tools, 4a4a8dc the generated C, on 064b004, not pushed), the
    stack of the functions that kept it in memory (the memory report's #1 and #2; its
    `notes.md`). The first lift's scenarios differed because `ChapterLoadingScreenDraw`
    handed `crt_sprintf` two words of three, by the same guess; 74 functions went back to a whole stack for
    it, 72 of them with a frame again since the count. tools/core's change is
    `build/sessions16/stack_core.patch` as it was: not committed anywhere, and the branch's
    `tools/decompile.py` fails without it. Its notes say why each number went up.
  - **The stack branch with this block, one build** (30-11-2026, `claude/serene-banach-95b24a`: `e7934af`
    with `claude/stack-lift-b609b6` merged in; its `notes.md`). **Merged into main on 30-11-2026** (Sebas: "Merge to main"; a fast-forward, not pushed; the main
    checkout's `analysis/` files of the decompiler and its recompiled C made again with `pipeline.py names`,
    not built there). Only the
    generated C conflicted, and the build wrote it again. `verify_c.py` 209 vectors, 0 different; the nine
    scenarios, 235 frames and the save's five files, all as the reference; cmake's 3 C4715 of before;
    `check_symbols.py` 0 told. 4,380 functions (the branch's eight more than main), 699 with a guest frame,
    183 with all their stack in memory. Measured (`noise_report.py`, saved), main, the branch alone, the
    two together: `argN` 5,886, 4,375, 4,284; memory at a computed address 94,867, 56,774, 53,938;
    registers 202,044, 179,469, 179,445; under the branch's by what this block names and types (91, 2,836
    and 24). Up against main, all the branch's for its reasons: the slots 11,945 to 19,212 (the branch's
    number, no function differs), the floats as bits 4,344 to 6,483 (the branch's `float_to_bits` of the
    arguments and this block's `X_BITS`), the data addresses 93 to 124 (all 31 in the eight new functions),
    the named places no field names 1,132 to 1,148 (seven functions), the flags 1,404 to 1,411 (three).
    The raw addresses stay at 68; the recompiled side is the branch's with this block's names (2,076
    functions, 11 without a name). 2,914 parameters followed and 4 refused where this block had 2,918:
    four of its `param` lines name a parameter the branch's signatures do not take (FlareWeapon_StateMachine,
    MissileDriftUpdate and VectorAngleLessThan's arg0, vcGeometryTrail_InUse's arg1); the lines are left.
    tools/core's change is in arcade-decomp's `main` (30-11-2026, Sebas: "si, mandalo"): `d11d14d`, the
    patch on `ef66174`, 38 commits past the `59b4f57` the project was on; nobody else's callers ask for
    `addresses`. The submodule points to it: the build made again on it writes the same C byte for byte
    (the analysis 593 s for 851), `verify_c.py` 0 different, the nine scenarios all as the reference. The
    x86 frontend (`tools/x86/`) is to move to console-decomp, after the two branches (Sebas, 30-11-2026;
    its session waits for them). **Seen on the way**: a
    `pipeline.py` from `disasm` with today's xboxrecomp (v0.17.0) gives another disassembly than the
    project's of 26-10 (6,588 functions for 6,590, other ends), and with it 4,383 functions and 251 whole
    stacks; that build passed `verify_c.py` and the nine scenarios too, and is not the one measured.
    Not checked, as before: the reconnect text and the screens no scenario shows.
  - **The x86 frontend is console-decomp's** (30-11-2026, Sebas; `claude/quizzical-poitras-6c96d6`, not
    merged; console-decomp's branch `x86-frontend`, `e957184`, on its `924aed7`, not pushed: the submodule's
    gitlink points to it, so it has to reach github before this goes to main, or `git submodule update`
    fails). `tools/x86/` is `tools/console/x86/` as it was, and `tools/decompile.py` (1,496 lines to 1,176)
    keeps the game's part: which functions are the game's and which are left alone, the analysis' rounds,
    symbols.txt, the files written. What it had that names nothing of the game is `x86/driver.py`
    (Analysis, Flow, outside_summary, outside_signatures, overlapping_slots, calls_of, targets_of,
    call_results, typed_accesses, NoNames, entry_text, deep, classify, with_jit). Two changes for the move:
    `disassembler.py` finds the repository from `tools/console/x86`, and the kernel's table is read from
    `analysis/default_analysis.json` (`kernel_thunk_addr`, 0x0018EA40: the number `recompiled.py` had).
    `tools/coverage.py` and `tools/ghidra/prepare.py` put `tools/console` on the path. The analysis kept
    (`analysis/decompile_analysis.pickle`) is made again once: its key has the frontend's paths.
    Checked: `decompile.py build` on `66a6501` with the frontend moved writes `decompiled.c` and `.h` byte
    for byte (4,380 functions; the analysis afresh); cmake Release, `verify_c.py` 209 vectors and 0
    different, `check_symbols.py` 0 told, the eleven scenarios (383 frames and their files) all as the reference, with main (`97f2527`) in.
    **Left in the game's `decompile.py`** though no game's: `Typing`, `FlowTyping` and `param_flow`
    (`claude/handle-typing-1dacc1` changes them, uncommitted: moved now they would conflict), the calls'
    counts (`site_count`, `calls_count`, `outside_problem`, on the module's state) and the rounds of
    `analyse` and `write_once`, which read symbols.txt as they go. In console-decomp the XBE's reader and
    the calls of the recompiled code are still inside `x86/`, not in `xbox/`.
    **Seen on the way and fixed here** (main's since `e488233`, not the move's): with `src/port_fixes.c` a
    `decompile.py build` wrote 4,373 functions, not the 4,380 committed, and `pipeline.py names` then
    stopped at `hand` ("LoadingProgressUpdate_port, of no function src/decompiled/ defines"): `left_alone`
    took every name written in `src/*.c` for a function the hand-written C calls as recompiled code, and
    `port_fixes.c` names the seven it fixes or calls (LoadingProgressUpdate, LoadingScreenSetVisible,
    PadConfirmFlagSet, SavedGamesListRefresh, StorageDeviceScanSaveGames, vcPak_Load, vcPak_Reload).
    `left_alone` no longer reads `port_fixes.c`: its `NAME_port` wraps the decompiled `NAME` and takes no
    function's place. With that, the build on this branch with main in it writes the committed C byte
    for byte (4,380 functions) and `pipeline.py names` goes through, `hand` too. cmake, `verify_c.py` and
    the scenarios above ran on that same C, before this fix was committed.
  - The handles and the calls' results by structure (the memory report's #9; the lane paused on 29-11-2026
    as `claude/handle-typing-1dacc1`), **in main since 30-11-2026** (Sebas: everything closed, as on a
    Friday). Its tools (`tools/typed_values.py`, `Typing`'s hooks in `decompile.py`, `symbols.py`, the
    checks) and its 234 lines of symbols.txt went onto the main of the day with no conflict, the x86
    frontend already in console-decomp. symbols.txt says what a handle resolves to (`param`, `field`,
    `var` ... `@STRUCT`: the object GameObjectFromHandle and GameObjectLastObject give for it) and what a
    call hands back (`ret` lines), and the typing follows both: 144 handle parameters, 203 handle fields,
    11 words of handle variables, 27 `ret` lines, 0 refused. 4,380 functions, 355 of them changed.
    Measured (`noise_report.py`, saved): memory at a computed address 53,938 to 51,861, registers 179,445
    to 179,389; up, the floats as bits 6,483 to 6,849 (all 366 are `X_BITS`, float fields now typed) and
    the named places no field names 1,148 to 1,166 (the 18 not looked at one by one). Checked with the
    libraries' commit (`b08b3e6`) in: `check_symbols.py` 0 told, `verify_c.py` 209 vectors and 0
    different, the eleven scenarios, every frame and file as the reference. Not done: the lane's audit of
    its C function by function (`build/sessions16/branches/handles/typing/audit.py`).
