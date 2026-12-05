# Robotech: Battlecry — Pending

The working document: **what a port waits for, what is missing, and in what order**. Finished work is in
git, in its commit message and in the code's comments; it leaves this file. What stays besides the missing
work: the measurements it starts from and the **dead hypotheses with theirs**, so nobody tries them again.
The rounds up to 30-11-2026, as this file told them, are in `docs/rounds.md`: a history, whose "Left:" and
"Next:" are not to be trusted.

**The rule of every round** (30-11-2026): it says before it starts which condition of the port it moves, (a)
to (g), and by how much, and measures that when it ends. A round that moves none waits until the port has
started, unless Sebas asks for it. Before that rule the rounds followed the noise meter's counts, which can
go down without the port coming any nearer.

How to read the items:
- (old 525-529) is where the item was in this file as it stood at `f93a1c5` (`git show f93a1c5:PENDING.md`).
  New ones have none.
- They come from a review of the code, the data and the logs on 30-11-2026. **Only what says "checked" was
  looked at a second time, and nothing in it was built or played.** A fix described is an idea until it runs.
- Sizes are guesses: S hours, M a session, L several, XL weeks.

## What a port waits for

The conditions the other games' ports started with (SegaSonic's, OutRunners', TMNT's, The Simpsons'), put in
this game's terms. Where an arcade board's words do not fit an Xbox game, what they mean here is for Sebas to
decide ("To decide", below).

| | Condition | Today |
|---|---|---|
| a | Every scenario the same in state, picture and sound | No. **The port repeats itself exactly**: every picture, the state and the sound, in fourteen scenarios. **Against xemu**, the state is the same to the bit, in all that was compared, in seven of nine, and in the other two there are records on one side only; the pictures are within limits still provisional, but the water is different in three levels, plainly in one; the sound is not compared. They still play little: three fight, two lose a mission (by its dumped frames alone) and none wins one. The 57 levels have a reference, 50 of them of some dumped frames alone |
| b | The structure check at 0 | **Yes** (1-12-2026): `tools/check_c_structure.py`, 0 problems in the 4,424 functions, with the final sources of round 2. What it does not see is in "(b)", below |
| c | Nothing read from the original's image | No. `default.xbe` is loaded at the start; 168 of the game's 4,657 functions (by the audit's count), the CRT, Bink and part of XAPI run recompiled; 30 switches go by addresses of the original's code |
| d | The assets loaded by name | No. The game loads none of the files `tools/assets` extracts |
| e | The closing list: coverage, names and descriptions, files by subject, the README, a build from nothing | No |
| f | An SDL build for Windows, from nothing, played by Sebas | Not started. Today's build was made from nothing once, on this machine (round 1) |
| g | 99% of the lines clean (`tools/faithful.py`, the port's rule) | **21.0%** of the decompiled C's lines (50,346 of 240,309) and 7.3% of its functions; about 18.9% with the game's code not in C yet. By the core's own rule, 80.4% and 34.1% (30-11-2026) |

**How (g) is measured.** arcade-decomp's measure, with this C's spellings and the locals' names counted too.
Its measure does not look at those names, but the games that started with it hardly had one named after a
register: 187 The Simpsons and none TMNT and OutRunners, by their saved baselines, and 14,888 this one, by
the review's count of the same kind. The Simpsons started at 99.3% of the lines. Whether the port's rule is
the one to hold to is for Sebas to say.

## The rounds, in order

0. **Nothing lost, and the measure set** (30-11-2026): `left_alone` without the comments, the
   scenarios' ends checked and their failures kept, the faithful measure, the notes out of `build/`, this
   file, and main built and run. **Done**, and what showed it: the C came
   out again byte for byte (4,380 functions, with `PadQueryCapabilities`, which the old `left_alone` would have left out); the eleven scenarios are
   as the reference; a window closed half way through one fails it, though it exits with 0, and its
   log is kept; the meter's 32 counts are as they were, with 16 more beside them. **Not found**: why
   Force of Arms ended early ((a), below). `verify_c.py` told 32 differences once and none in the
   nine runs after that compared ("Beside the port").
1. **What is cheap, with its cause known** (30-11-2026): the second player's pad, `Clear`, the gamma ramp,
   the simple switches, `memmove`, the two sprite tables, xboxrecomp pinned, a clean clone tried, and the
   squashed split screen Sebas saw. **Done**. None of the four conditions it moves is met by it:
   - **(a)** The faults known that no scenario sees: 4 to 0 of the ones it began with, and two more told
     below, one of them checked. With two pads plugged in the game opens 2, not 1, and versus mode, which
     its menu has only with two, plays. None of `tools/check_pads.py`'s 12 checks fails, nor of
     `build/tests/test_video.exe`'s 57; without their fix, 6 of the first 9 pads' checks did, and the
     rumble's, and the two of the match's picture, and so did 9 of the 13 of the clears and 23 of the 36 of
     the draws in a part of the target (the others are what had to stay as it was). The gamma was also seen
     in the game: its window is the frame with the ramp, where it was the frame as drawn (some 265,000
     values away from the edges, in three pictures; 128 is shown as 116). The eleven scenarios are as their
     references, which were not touched. The fixes were tried apart: the C alone, then with the pad, the
     `Clear` and the gamma, then with the split screen's. That last one also leaves 240 frames each of the
     training and Goodbye Graystone, one in 15, as they were: in the three scenarios traced no vertex on
     the screen already is drawn in a part of it.
   - **(c)** 4,424 functions in C (4,380), 116,373 bytes of the game's code not in it (155,040), 30 switches
     on addresses (121) with 171 cases (773): 92 simple ones are on their index, each label compared with
     the XBE's tables, and the 29 of two levels are left, with one more of them in a new function. (The
     audit had 93 and 28: `GameObjectHandleGetModel`'s reads its byte on a line of its own.)
   - **(e)** 13,963 bytes of the game's not known (22,843), and the README as the clean clone showed it.
   - **(f)** xboxrecomp pinned (`xboxrecomp.txt`, checked as the build is configured, at each build and by
     `tools/pipeline.py`), and the steps of the README followed from nothing ("The build from nothing").
   - **Found on the way, and fixed with the pad**: the port's `XInputSetState` took the place of Windows' in
     the link, so xboxrecomp's call of Windows' came back to the port without end. With the second pad
     found and nothing else, a match ended the game as it loaded (a stack overflow) when that pad had been
     put in while the game ran, the only pads it sets the motors of ((a), below); with both there from the
     start it played. Named apart (`xapi_`), and `tools/symbols.py` now keeps any of XInput's names so.
2. **The net of checks, before the C changes much** (30-11 and 1-12-2026). It meets **(b)**, and moves (a),
   which it does not meet. What it set out to do, and what came of it, all on one build (the executable
   a967a3e7):
   - **Scripts**: from the first pad's buttons to the four pads, with their sticks, and nothing read of the
     host's pads or keyboard (`tools/check_pads.py`, 12 checks to 23: what the game makes of each axis and
     button is what its own code says). A step that cannot be read, or a word to watch, now ends the game:
     they were passed over in silence.
   - **Combat**: no scenario fired; now three do, each with its changes of mode and an enemy killed by the
     player: `combat_fighter` (m101: Fighter and Guardian), `combat_battloid` (m701: Battloid and sniper)
     and `combat_guardian` (m202: Guardian and Battloid). What they do is seen in the game's own data
     (a scenario's `expect` lines, 44 in the three), and each was run without its shots, and without a
     change of mode: every one of those six runs failed, for its own reason.
   - **State, picture and sound** (decision 1): every picture, the state at each and the sound, recorded and
     compared exactly (`records yes`). The fourteen scenarios ran three times, once with nothing recorded:
     the same frames in the three, and the same recordings, whole, in the other two. Their references take
     5.76 MB.
   - **Which functions run**: not known before. The eleven scenarios start 3,046 of the game's 4,657
     functions, and 3,112 with combat.
   - **Structure**: not set up before; 4,424 of 4,424 functions checked, with 0 problems.
   - **Against xemu** (the pictures were compared before, and the state was not): see "(a)".
   - **Levels**: 54 of the 57 had a reference when the round was closed (before, 7), and **all 57 have one
     since then** (1-12-2026, 19:03): the 46 of the story, the 3 of the training and the 8 arenas. The 50 new
     ones are short: they load a level and start its play, with 6 or 7 dumped frames of play each and no
     picture, state or sound recorded. Each ran twice with the same frames, one in 60 of the pictures, and
     some of each were looked at. The last three, m902, m1202 and v1202, waited for `fmod`'s skipped call
     (below), and theirs are of the build with it put right (a4d29324); the others' are of a967a3e7.
   - **Left when the round was closed** (1-12-2026, 17:45):
     - **A mission's end.** Three missions left alone were lost (m301, m2101 and m1501); none was won. **Since
       then, m301's loss has two scenarios** with their references (`levels/m301_lost_restart` and
       `levels/m301_lost_quit`): each ran twice on a967a3e7 with the same frames (162 and 156) and the same
       changes of the words watched (77 and 40), and their pictures were looked at: Mission Failed, and then
       the level played again, or Story Mode. The run that has to fail did, in its four lines alone. The
       local worker's server came up as RESTART's first run went, or just after. On a4d29324
       each ran once, as its reference, with no call skipped. Left: their state and sound recorded, and a
       mission won.
     - `rebel_revenge`, `goodbye_graystone`, `besieged` and `training` ran once more on a967a3e7, as their
       references.
     - xemu's sound, pause, the other screens as scenarios, and someone listening to the game.

     Where each is and how to go on is in its own notes, not in git (`build/ronda2/levels/notes.md`,
     `build/ronda2/xemu/NOTES.md`).
3. **The rest of the game's code in C**: the `_Startup` functions, the x87's and the others.
4. **The libraries and the start**: Bink, the CRT, the rest of XAPI, the title's start, and a build with no
   recompiled code in it.
5. **The data and the XBE**: starting data and tables as named assets, a start without the XBE, the choice
   about the assets (d).
6. **The C clean to 99%**: direct calls, frames, arguments, types, the locals' names; the names and
   descriptions reviewed. The longest.
7. **The closing**: the C by subject, the game apart from the port, the README, SDL 3 on Windows, and Sebas
   playing it. Then `robotech-port` is made.

Parts of 3 and 6 that do not cross can go earlier. Naming the locals alone does not bring the port nearer.

## To decide (Sebas)

Only the first has been answered. The other proposals are only that.

1. **(a)** Which state is compared, how far from xemu's picture is close enough, and how exact the sound has
   to be. **Answered (Sebas, 30-11-2026): the middle one of three options in each, "B".** Two comparisons,
   never taken one for the other: with the port's earlier results (what changed) and with xemu (how far from
   the original).
   - **State**: the totals (the time, the random numbers' counts, the level, the shots, the objectives), and
     the player, the enemies alive, the missiles, the AI and the mission, at each picture and by the game's
     own time. With the port's earlier results, exact. With xemu, whole numbers exact, and positions within
     a margin measured by runs.
   - **Picture**: with the port's earlier results, every frame. With xemu, a sample: the limit on the whole
     picture, one on each small part of it, and a tighter check that forgives edges moved by a pixel.
     Limits are to be tried on pictures other than the ones they were set with.
   - **Sound**: what starts and stops, its volume, pitch and place, and how loud each side is where the two
     can be matched. Not sample by sample: xemu's sound goes by the real time.
   Still open in it: the HRTF, and the reverb, which is to be listened to on xemu **with its DSP on** (it is
   off by default, and this project's setup does not turn it on).
2. **(c)** Whether the state that changes may stay at fixed addresses, and with it xboxrecomp's map of the
   console's memory. Proposed: yes, as TMNT's does, and into C beside the port; constants and starting data
   not. The skill's rule 6 bans the original's layout and its item 10 leaves the state for later, so the
   line has to be drawn.
3. **(d)** How the assets are loaded: (A) the disc's own files, which already have names, with textures and
   sounds that can be replaced (S, and M for the replacing); (B) the same, with edited assets put back into
   those files (L); (C) the open formats straight (XL: some 29 readers, 121 types of level object, glTF with
   its skin and animation). Only C keeps to the letter of "the game loads those files". Proposed: A to start,
   B beside the port.
4. **(f)** Whether Win32 and Direct3D 11 will do for the first build, or it has to be SDL 3's. Proposed: SDL
   3's window, pads and sound, Direct3D 11 still drawing.
5. **(g)** Which rule counts, and which remainders are accepted. Proposed: the port's, each remainder with
   its reason in the README.
6. **The CRT**: "al equivalente de win" (29-11-2026) goes against the port's interface, which does not call
   Windows (the same day), and against the other systems. Proposed: standard C, and the interface for what
   is the system's.
7. **Bink**: a free decoder while playing, or the movies turned into an open format as the assets are
   extracted. By licences, size and what is lost.
8. **Licences**: the executable has xboxrecomp's `apu_core.c`, which is LGPL-2.1 or later (checked: a text
   only that file has is in it), and neither the README nor `licenses/` says so. xemu's DSP is GPL and would
   make the build GPL. Proposed: the APU out if nothing needs it any more, or the licence met; the DSP only
   after the reverb's check.
9. **Which platforms, and whether there is network play**. The README says Windows, Xbox Series, Linux and
   Mac; the 29-11-2026 note says the Anbernic, Mac and Linux; the owner's list for every port adds
   Raspberry Pi, Android, iOS and Switch.
10. **The original's oddities** nobody has decided to keep or mend ("The game's own bugs", below).
11. **The texts' numbers** in the C: a header of names, or a comment beside each (old 1512-1517).

## State

| Subsystem | State | How |
|---|---|---|
| Boot | legal screen, the TDK, Harmony Gold and Vicious Cycle logos, the intro, the menu, and the first mission (`m101_f.lvl`) loads and plays: the Valkyrie flies over the coast with the HUD and the radar | |
| Video | Direct3D 11 bridge: the movies, the menu (backdrop, logo, boxes, text, prompts, the Valkyrie) and the first mission's scene and HUD; see below for what is wrong | `ROBOTECH_D3D11=1`, the default |
| Sound | native: the game's DirectSound (the 29 entries it and its Bink call) answered on the host and mixed to XAudio2 through xboxrecomp's audio output; menu and mission music, the briefing's streamed voice and the effects play. In the first mission: 73 buffers (all Xbox ADPCM, 48 and 44.1 kHz, mono and stereo), 202 voices started, 24 at once at most; as loud as on the emulated APU (0.1 dB the menu's music, 0.4 dB the mission) | `src/dsound_bridge.c`, `src/sound_mixer.c`; the XDK's DirectSound is out of the build |
| Controls | the ten entries of XAPI's USB side the game calls (the pads found, opened, read and shaken; the memory units) answered from the host (XInput pads, up to four, also put in and taken out while the game runs; the keyboard on port 0: arrows d-pad, Enter START, Z X C V = A B X Y, W A S D left stick); the menu takes the presses | `src/input_bridge.c`; XAPI's USB stack is out of the build |
| Saves | the hard disk (UDATA, TDATA) in `%LOCALAPPDATA%\RobotechBattlecry`; title metadata and images written | `ROBOTECH_SAVE_DIR` |
| Pacing | `Swap` held to 60 Hz | `ROBOTECH_FPS` |

For testing: `ROBOTECH_GAME_DIR` pointing at a copy of the game without `vcMovie` boots to the menu in
seconds (the game skips movies it cannot open); `ROBOTECH_PAD_SCRIPT` plays up to four
pads (`src/input_bridge.c` has its form).

## Before the port

### (a) The scenarios: state, picture and sound

**What they reach.** In the eleven scenarios there were, player 1 fires nothing, in any picture (checked by the
recorded state, 1-12-2026): they press only A in play, which is the boost, and five of them said otherwise till
then. The three of combat fire, hit and kill. The eleven last 471 seconds in all, 60 at the longest, and the
three of combat 220. The table counts the levels' 50 references too (`tests/scenarios/levels/`), which load a level and play it for
some seconds; the default run leaves them out, and they are run by their name.
| | Reached | Not |
|---|---|---|
| Story levels (46) | 46 loaded, 0 won; three lost, and m301's loss has references | None won |
| Training (3), versus (8) | 3, 8 loaded | No match ended |
| Veritechs (16), designs (11) | 2, 2 | 14, 9 |
| Screens (36) | about 17 | pause, options, a mission's end, versus, awards, credits... |
| Codes (12), difficulties, movies (20) | 1, the default, 0 | 11, the others, 20 |

- **Play in the scripts**: the four pads, the sticks, firing, the modes and the sniper's view are there
  (round 2). Not yet: locking on and off by hand, the packs, the decoys, picking things up, the boost's end,
  the flip, and the sumo. M.
- **Missions won, lost, retried and paused; every level; two players; the other Veritechs, screens, options
  and codes; a save loaded back.** L each, about.
- **Runs that end early or come out apart.** Force of Arms ended after 22 of its 30 dumps in the first run of
  30-11-2026 (11:47 to 11:56; the C of `0cac5a7` on the libraries before `b08b3e6`). With the libraries'
  commit in and built again all eleven passed, and its log was lost to that run. It ended early rather than
  hung: the eleven took 539 seconds, about what they always take, and a hang waits for the watchdog, three
  minutes more. With today's C and libraries it has
  run 21 times, the last 20 one after another, every frame as the reference. None in 21 still
  leaves room for up to 13 failures in 100 (95%), the load of the machine was not measured, and the
  run that ended early was of another build. A closed window also gives "the game stopped early",
  with exit code 0, so it may have been that: without the log there is no knowing. Others have come out apart under load and were run again alone until they passed
  (Backlash, Rebel Revenge, the first mission's frame 2280; later Besieged, Goodbye Graystone, the training,
  Ambush Hills). No cause shown. `tools/scenario.py --repeat N` counts them, and keeps the log of each
  failure. M. (old 374-384)
- **The 22 missions set against the original on 28-10-2026**: the 16 that were not in the scenarios had no run
  after it, and the scripts of that survey are lost (looked for in the project and in git). Five of them were
  run again on 1-12-2026, by other scripts (m1501, m601, m1801, m1001 and m1901): see the water, below. S-M.
  (old 363-380)
- **Every picture, the state and the sound are compared with the port's own earlier results** (round 2; a
  scenario's `records yes`). **That says whether anything changed, and nothing of how near the port is to the
  original.** A recording that is missing, cut short or changed fails the run, and a difference is told by its
  first picture, object and field, with both values. No tolerance is needed. In the fourteen scenarios,
  41,460 pictures and their states are the same bytes in two runs, and so is all the sound.
  - **State** (`src/state_layout.h` lists it, with the functions that show what each thing is;
    `tools/record_state.py`): the totals, the random numbers, the player, the living entities and missiles,
    the weapons, the AI, the mission and its triggers. 76,583 comparisons with `ROBOTECH_WATCH` agree in the
    three of combat, and 45,586 did in two others on an earlier build. Changes put in on purpose are named:
    86 of 86 in copies of the recordings of combat. Not recorded: what happens between two pictures (the game
    goes on by up to 4 steps of 33 ms), and what `src/state_layout.h` says is left out, and why.
  - **Pictures** (`tools/record_frames.py`): the MD5 of every picture presented, of the same bytes a dump has.
  - **Sound** (`tools/record_sound.py`): what the game asks at the 29 entries and the answers it goes by, the
    data each voice plays, hashed as it is heard, and how loud each side of the mix is every 800 frames. All
    2,447 stretches the voices play are as the disc has them. In combat, every GU-11 sound has its shot and
    every missile's its missile, by who fired and where; each shot with no sound fits one of two rules of
    the game's (a sound lost where a rule would leave it out too cannot be told). With a virtual clock only
    the game's thread mixes now: it raced with the mixer's own, and the mix could end short. Used by none of
    the fourteen: the pitch, the mixbins, the headroom, Lock and Unlock, closing DirectSound, Bink's sound,
    and a buffer released while it plays. **Nobody has listened to the game since.**
  - None of the fourteen has the end of a mission, an objective's result, a pause, versus, a pack, a decoy or a flare:
    a fault in those would pass. The three recorders took 13.7% longer in the eleven (one pair each).
- **Against the original, on xemu** (1-12-2026, `tools/xemu_reference.py`). **xemu is no console**: alike says
  only that the port does as it does.
  - **A run that failed or is not whole cannot pass any more**: the exit code, the missing pictures on either
    side and sets of another scenario, build or patch were not looked at.
  - **State**, by session and game time, each time's first picture, **with no margin**: **every field compared is
    the same to the bit in seven of the nine scenarios** (mission1, goodbye_graystone, menu, save, force_of_arms,
    rebel_revenge and besieged; 274, 242, 122, 122, 274, 236 and 274 fields, at 281 to 1,548 times). In the
    other two, the fields of the records both have are the same too, but xemu has records of the mission's
    messages that the port has not, the same ones in a second recording. **Neither a pass nor a fault**:
    - **The training (58): xemu's run varies, and why is not known.** 004.WAV.vo is closed 7 pictures after it
      starts, as in the port, or sounds whole, some 123 pictures (the cut voice, below). In the two runs whose
      memory was recorded it sounds whole, and a message waits in the queue as it does: the 58 are those
      times. **It is not shown that recording is why**: of four runs with nothing recorded, three have the
      same frames (in one of them, at 12:27, it was seen closed after 7 pictures), and in the other (13:19) it
      sounds whole, with the frames of the two recorded ones, byte for byte. Neither the machine's load nor
      the four words more that this last one followed is ruled out. Its queue of messages is not compared:
      that takes a recording with its set's frames, and these two have 29 of the 31.
    - **Ambush Hills (1)**: a message leaves the queue one of the game's times later on xemu (its last picture
      is 2749, and 2747 in the port), and all its 31 frames are its set's. Why, and whether it does with nothing
      recorded, are not known.

    The game time 0 of each session is not compared. That the comparison sees a wrong one was tried in two
    scenarios only.
    `loading_disks` and `save_name` are not compared: they are of the port's fixes, or start from a disk it made.
  - **Combat**: what is watched of the fights is the same. The 44 `expect` lines are met by both, and the 363
    changes of the words watched (19 in the three, added up) are the same, at the same frames. xemu takes
    the first pad's sticks now, as the port reads them (the second to the fourth are refused). The whole state of the three was not recorded there.
  - **Pictures**: besides the mean, a limit on each small part, one that forgives an edge moved by a
    pixel, and ones for thin lines and for the tone (`tools/picture_compare.py`). **They were set with
    October's pictures and are provisional**: none is in a scenario's file. Nine scenarios (235 frames) are
    within them and the mean's, which was no blind check: seven are of the missions October's pictures were of.
    The three of combat (111) are within the new ones; their mean, at most 2.09, has no limit. Within a limit is
    not the same picture. Of the faults put in, the new ones and the mean together saw 75%, and the mean alone 7
    to 8% (the totals go by which are put in). Still let by: most squares of 4 pixels, ones of 8 that are 24
    levels off, short lines of little contrast, and **anything moved by up to 2 pixels**. In **eight levels chosen by the hash of their names before any was
    run** (329 frames), seven are within the new ones, and the eighth is the water, below: no false alarm
    there. One can come: the radar's line in m2102 is at 0.97 of its limit. The mean is over 1.5 in 12
    frames of m1301 and m1502 (1.84 at most), which have no limit of their own.
    These eight and the five picked as leads ran a second time **on both sides**, on the same executables: their
    frames are the same byte for byte, 548 on xemu and 535 on the port, and so are all the numbers told here.
    Other work had run on the CPU beside some of the first runs, and may have beside the rest. How loaded the
    machine was in either round was not measured, so **this says that they repeat, and not that load changes
    nothing, nor which side is right**. Whether the voices that start 4 pictures late (below) touch these
    levels was not looked at.
    In m1001, picked as a lead, one frame is over, at a box's edge half a pixel wide at 640: probably one.
  - **A difference anyone sees: the water is lighter and warmer in the port**, in Graveyard (m1202, play from
    f02100: +38 +32 +23 in red, green and blue, nearly the same all over), Burning Bridges (m1501: +30 +22 +18)
    and a pool in m601 (+13 +9 +8). In Graveyard nothing else is over a limit, and its cliff is at -0.1. None
    Shall Pass (m1801) did not get to October's scene, so it says nothing of it. **Which of the two is right is
    not known, nor why**: it may be the water's second layer, its blending or a light. To begin with: trace
    the draw in m1202, and look at the stage's arguments ("Faults that no scenario sees"). M.
  - **The sound has not been compared.** xemu's goes by the real time, and the game asks where a sound is to
    decide what to do next, so whether the two can be lined up has to be found out first. xemu does the HRTF
    by default, which the port does not, and not the DSP's effects. The format is ready. L.
  - The limit of old, a mean of the whole picture, lets by a black square of 16 to 126 pixels in its middle,
    by the picture (226 of them): the 36 to 56 told before were of six. The gamma is in none of these pictures.
    `loading_disks`, `save_name` and every saved file have no reference of the original's. In xemu the dates
    the kernel gives XAPI are the console's. (old 381-384)
  - Backlash and Deadly Storm came out far from xemu on 28-10-2026 (39.12 and 8.50), and **six minutes later
    the same day both were at 1.25**: this file said that they had not been run again. Why the first two came
    out apart is not known, and today's build has not been set against xemu in them.
- **A part of what the decompiler writes is checked against the machine code** (`verify_c.py --decompiled`,
  0.11.0, 1-12-2026, 8.7 minutes), with the functions by hand that it calls. **0.7.0's numbers (1,616 the same,
  9 different), in round 2's commit, were not to be trusted**: in the harness eax was a macro of g_eax, for the
  toolkit's own code, and a local of the decompiled C's with that name hid the register. What a call handed
  back was lost in 1,039 functions, so a difference could be told that is not there, or one that is be let
  by. The game's build has no such macro. It came up with 0.8.0, which put the ones by hand in the harness:
  `AIRandomDelayBySkill` gave 412 where the original gives 523, and with no macros it is the same.
  Of the 4,424 functions it takes 2,908: 1,515 take a register, and one reads past the 12 arguments it is
  handed. 20,524 vectors are compared, 79 of them different. Its vectors are made up, so **alike says that the
  two do the same with those values, and not that the C is right with the game's**: 41 of the functions
  alike have one vector compared, and 290 have 2 to 4. (old 525-529)
  - **1,770 are the same** in every vector compared: what the entry hands back, the arguments' memory and all
    the memory that the XBE is in. 28 of them also have vectors that stop outside.
  - **No C faults, ends the harness or hangs**, and no vector is left as not known. 0.9.0 told 10 that fault:
    **in all ten, what the original itself does with some vector depends on what was on its stack** (a
    read from a file of 0 bytes fails, and they go on with a word nothing set). 0.10.0 runs the original
    twice, with its stack filled with something else, and does not compare a vector whose outcome changes: 37 of
    them, in 14 functions, 9 of which have no other compared. That is no pass, and no fault of the C's.
    `MeshReadData` is only slow: in three vectors its count is an address, the original takes 1.2 to 1.5 s and
    the C, not optimised there, 12 to 16, and both do the same. 0.11.0 gives the C 30 seconds and the
    original 5.
  - **14 differ:**
    - **2 are real, by the last bit of a double in the first of each** (the others were not measured):
      `MatrixGetForwardHeading` and `MatrixGetBasisHeading` multiply an angle that the x87 still has in 64
      bits, and the C has it rounded to 53 (`atan2`). What it changes in the game was not looked at. S.
    - 7 in an eax that they leave with the x87's status word: its low half is the status (`x87_status` in the
      C), whose exception flags the C leaves at 0, and the high half can be an address in the stack
      (`LevelClampObjectToBounds`, `MissionMenuScreenElementUpdate`, `SphereSweepIntersect`,
      `ObjectLocalGridValueAtPoint`, `QuadDrawClipped`, `BoundingBoxTransformToLocal` and
      `DrawGridRegionIndexedFans`).
    - 5 in an ecx or edx that the entry hands back and a function by hand leaves as it was
      (`RandomSpreadRange`, `FileReadTriples`, `FileReadU32Block`, `BoxTransform` and `PadSetVibration`).

    **What reads those 12 was followed in the machine code** from each direct call, every way on, through
    the functions called and back to every direct caller. The same search found what reads the result
    of `vcRandom`, `vcFileTell` and `ScreenElementIsSelected`. **Nothing found uses what was left.** Of the
    seven, none of the 187 direct calls does; seven ways go back through a pointer, and
    `MissionMenuScreenElementUpdate` has no direct call. `RandomSpreadRange` has no way left to follow.
    `FileReadU32Block`, `BoxTransform` and `FileReadTriples` have 5, 7 and 11, most of them through a pointer:
    all that reads edx is a mask of one bit, which was loaded just before. `PadSetVibration` has 64, nearly all
    back through a pointer, and three functions push its ecx to make room: `vcRandomUnit` writes over it
    before it reads it, and the other two were not looked at to their ends. So no effect is known, and for
    those ways it is not shown that there is none. S.
  - With no vector compared: 53 (the C stops at code outside in some), 9 (the stack, above) and 1,062 (the
    original cannot be called with any). 81 functions have vectors that stop outside. 348 vectors were left,
    after three ends of the harness in their function. Left: the 1,515 that take registers, vectors made from
    what the game hands each function, and the code outside. M-L.
  - **Other things that the check had wrong**, put right by 0.7.0: it compared eax of every function, handed
    four arguments alone, told three differences of each at most, let one side start from what the other had
    written outside the XBE's sections (which made `VersusSetupScreenReadPad` differ: its fifth argument was
    not why), and let a function write or read the harness's own variables. It also took any memory in
    use where the XBE goes for its own: with memory of someone else's put there, the harness of before
    went on and the one of now refuses it. It tells each of 30 faults put in the C in its own function, by
    what they change, and one is in what a function makes of a call's result. Two of six functions show a
    change of the fifth argument, and the other four show nothing with these vectors. The ones by hand are
    the same, 209 vectors and 0 different.
- Of the 134 written by hand, `verify_c.py` takes 34 and compares 26 (209 vectors, 0 different, on the final
  sources too): the other 8 fault on every vector (`vcTransformPoint`, `vcClassAddRefAll`, `vcClassDecRefAll`,
  `vcObjectGetName`, `vcObjectMarkChanged`, `vcObjectClearChanged`, `vcSceneObjectRegisterType`,
  `vcSceneObjectGet`). M (old 450-463)
- **Which functions run is measured** (round 2, `tools/function_runs.py`, with a build of its own of the final
  sources). **The eleven scenarios start 3,046 of the game's 4,657 functions, and the fourteen 3,112** (2,889 of
  4,355 decompiled, 113 of 134 by hand, 110 of 168 recompiled); **1,545 never start**. By entry, another list:
  3,112 of 5,032. **A function that started is not one that was checked**: that says nothing of its branches,
  of who called it, nor of whether what it did is right. Whether all the 1,545 can be reached by playing is not
  known. Each of the fourteen ran twice, with the same list.
  - Combat adds 66: `combat_guardian` 34, `combat_battloid` 31 and `combat_fighter` 14, some in more than one.
    21 of them start only when the player fires. That the player's own unit fires there was seen with a
    debugger, by the unit of each call and with the presses. Other units fire there too (269 calls of
    `WeaponFire` in `combat_fighter`, 47 in `combat_battloid` and 181 in `combat_guardian`); in the eleven,
    every call of `WeaponFire` looked at (in the first mission and in Force of Arms) is another unit's.
  - Never started, by a search of their names (one can be in several): weapons and firing 185 of 490, damage and
    death 68 of 173, **a mission's end 53 of 65**, versus and two players 15 of 24, hits 11 of 43, pause 11 of
    22. Of the state machines, 20 of the 36 screens' and 31 of the 47 entities'.
  - A debugger with a breakpoint on each recorded function had the very same ones in the menu (1,899) and in
    `combat_fighter` (3,486). Of the decompiled C's 9,404 pairs of functions, one that
    calls another by name, the normal options leave out 2,624 (2,539 only with /Ob2, and the other 85 with
    /Ob1 too), and the traced build's leave out none. Counted one by one, that build has all the 15,703 calls by
    name between the functions of the decompiled C and the ones written by hand, found two ways in its code
    (not the calls to recompiled code, nor the ones through a pointer). A run that is cut short is refused.
    Left: the levels, and which branches run (M-L). The build and its baseline are to be made again when the
    sources change.
- **18 of the 29 calls whose format is made as it runs** (`crt_sprintf`, `vcFormat`) were not looked at. It
  is the fault that left the reconnect text without its numbers, and the chapter's loading screen without
  one. S. (old 2228-2229)
- The reconnect text and the mission complete, medals and awards screens are in no scenario, and the stack
  lift changed their functions. `combat_battloid` opens the sniper's view; whether it looks right was not
  looked at on its own. M. (old 2231-2232)
- A callee that reads no argument does not mark its words, so the next call may be handed some of them too
  (never fewer, so harmless): `StringTableInit`. S. (old 2230-2231)
- The scenarios let by the calls through a pointer that go nowhere and the instructions not translated,
  which the runtime logs and skips (`src/recomp_manual.c`). They should ask for none unexplained. S.
- **Faults that no scenario sees:**
  - **A pad that is there when the game starts does not rumble**, the first one included (checked: in the
    runs of 30-11-2026 its `can_rumble` stays 0, and the one put in later gets 1 and its motors run). The
    game asks for a pad's motors only as `XGetDeviceChanges` tells it is put in (`vcPadUpdateDevices`), and
    `XGetDevices` gives it the ones there as it starts (`vcPadInitPlatform`). On the console that call may
    answer before any pad is found, so that they all come as changes: to be seen on xemu first. There the game
    opened the pad at frame 34, and at frame 3 in the port (1-12-2026). That agrees, and does not show it:
    nothing holds xemu's USB to the port's clock, and `can_rumble` was not watched. S.
  - **A stage's argument of 0, the vertex's colour, may be read as another one**: the layer takes a 0 in
    COLORARG1 or ALPHAARG1 as none given, the texture, and in the second ones the colour so far
    (`d3d8_shaders.c`; met while writing a check), and the bridge hands the game's values on as they are.
    Whether the game sets one was not looked at. S.
  - **A call of `fmod`'s is skipped** in m902, m1202 and v1202 (found by the levels, 1-12-2026, in one run of
    each on an earlier build, over 1,000 times in each; m1202 does it on round 2's final build too, 419
    times in a shorter run): `[ICALL] Failed to resolve VA 0x0014ABC8`. **Why** (1-12-2026): two of the
    addresses in `fmod`'s table (0x001BB448, 16 entries by the classes of its two arguments) are where the
    disassembler has no function: 0x0014ABC8 (one entry: both arguments off, and 0) and 0x0014AC6A (seven: both
    off, the indefinite value and a domain error). The port skipped the jump, so both arguments stayed
    on the x87's stack, with one of them as the result. No other table of those dispatchers has one missing.
    Both are written in `src/crt_math.c`, which `recomp_lookup_manual` finds. **Done** (1-12-2026, build
    a4d29324, no compiler warnings): none of the three levels skips a call (449, 419 and 1,018 were in one run
    of each before), and the fourteen scenarios are as their references in every picture, the state and the
    sound. Each level ran twice with the same frames. What changed in the dumped frames: 6 of m902's 41 (dark
    streaks gone on the left, and rust ones there now on the right), none of m1202's and 2 of v1202's, by
    3 pixels. None was set against the original. The entry of the indefinite value was not seen to run. S.
  - **A voice is cut to about 0.1 s, probably by the original** (not confirmed): in the training, 004.WAV.vo
    (2.05 s), just after 001.WAV.vo is skipped, is limited to 2,196 bytes, which is what was left of 001. In
    the XBE, only `MusicStreamRefill` was found to write `MusicStreamEndOffset` (0x1B8164), and opening or
    closing a stream does not clear it. **On xemu, with the same presses and nothing recorded, the game's
    words go the same way** (1-12-2026, one run): 2,196 when 001 is closed and when 004 starts, -1 in the
    next picture, and 004 closed 7 pictures after it starts. The call of `SetPlayRegion(0, 2196)` and the
    voice's stop are deduced from the XBE with those words, not seen. In the two runs whose memory was
    recorded, and in one more without (below), the word was -1 already, and 004 lasted its whole 2.05 s: with
    the same presses it does not always come up, and a run without it proves nothing of the cut. Nothing was
    heard, and no console was tried.
    **That one more run was made to see the region and the voice's state** in DirectSound's memory, by rules
    written before it (1-12-2026, 13:20), and the case did not come up: it says nothing of the cut. Every
    value that could be read is what was read of the XBE: as 001 is closed, the word goes to -1 and the
    region to (0, 2196) in the same picture, and 004 has its whole (0, 50796) all along. So nothing there
    goes against the port. Left: the case with the region followed. Without the voice's position or its
    sound that would not confirm the cut either. `training.sound` has the cut, and the port stays as it is.
    **That the port always cuts it may be of the scenarios' clock** (below): 001 is heard 4 pictures late with
    it, so it would go round some 3 pictures after the A that skips it, and on xemu within about one of
    it. That last part is worked out, not seen, and no run was made with the host's clock. S.
  - **With `ROBOTECH_VIRTUAL_CLOCK`, some voices start 4 pictures late** (1-12-2026, measured in the final
    build's recordings; a game played is never given that clock). Each time the game reads the counter,
    that clock goes a tenth of a picture on, and the sound's goes with it (`clock_bridge.c`, `mixer_Sync`). In
    the training, the two are together as 001 starts, in picture 1141; a picture later the sound's is 3.01
    ahead, and it takes four to be as the pictures again. 40 reads would do it, and they were not counted.
    It gets ahead like that once in the 11 scenarios of missions, and in 7 a voice starts then, exactly 4.00
    pictures late (`loading_disks`, `mission1`, `combat_fighter`, `training`, `force_of_arms`,
    `goodbye_graystone` and `besieged`); the other 15 voices do not. The references are right for what the
    port does with that clock, but **when set against xemu by the picture, what follows one of those voices
    may come late because of it**. Not looked at: by the game's time, which is of the same counter. Left:
    which loop reads it, and that start timed on xemu, before the sound is compared. S-M.
- **A match of two players** (fixed and seen on 30-11-2026: the second pad, the robots, the HUDs, the
  reticles and the line between the halves in their places, with the vertex programs on the CPU and on
  the GPU, the two the same byte for byte in the frame compared). Not seen: the other seven levels, a hit,
  an end, and **what one player's `Clear` did to the other's view**. In the match the game clears each
  half's depth and stencil only, and 70 of its frames are the same with the old `Clear`; it clears the
  colour of a half only in a player's modes 6 and 7 and as the match ends, which no run has reached. There
  is no match of xemu's to set it against, since its hooks answer for one pad. M.
- **Goodbye Graystone was slow in 2 of its 12 runs of 30-11-2026**, every frame as the reference: 118
  seconds (17:09) and 86 (18:56), at 10 to 25 frames a second in its heavy stretch, where the other ten
  took 64 to 69, three of them of those same sources. With the gamma and the clears of a part on and off it
  took 67 to 69. In the second the GPU was at 49% at most, and another project's job with four processes
  had started nine minutes before; nothing was watched in the first. The load of the machine is likely,
  and was not shown. S.
- **This machine ran every game at half its speed** from its start at 23:18 of 30-11 to about 08:28 of 1-12-2026
  (24 to 32 frames a second, and 57 to 59 after), with every build and the same frames. **It is not the GPU's
  clock**: it is idle (P8, 210 to 225 MHz) at both speeds. The screen off is a guess, not shown: at that time
  four of `test_video.exe`'s checks, which read the window, failed (it was white) after 210 minutes with
  nobody at the machine, and the same file passed all 57 with somebody there. How long the
  machine was not used was written down from 08:44 to 12:44: **it was never over 2.8 minutes**, and the 69
  runs wholly in that time went at 36 to 59 frames a second (the middle one 56, their starts included; the
  hours before 07:00 had 14 to 24 by the same count). So nothing there was slow with nobody at the machine,
  and the guess is neither shown nor ruled out. To tell: a run with the screen off and one with it on, with
  nothing else changed. S.
- **Sound**, beside what "Sound" has below:
  - The 3D is a distance and a pan, not the console's HRTF, whose table's sign is not confirmed: L
    (old 71-77). That a 3D voice also loses its mixbin's 6 dB is measured, not read: S (old 77-80).
  - The effects image is not run, so there is no reverb nor DSP effect: L (old 65-67). **The original's
    reverb may not be heard either**: the game hands the image its reverb's index as 0xFFFFFFFF and gives its
    positional buffers a room level of -10,000 (checked: the image's call, and one of the buffers'). To be
    listened to on xemu before any work on it. S.
  - Bink's sound has not been set against the original's, and what takes Bink's place will need it: S
    (old 85-87).

### (b) The structure check

**Met on 1-12-2026.**
- `tools/check_c_structure.py OUT_DIR` writes the C again as the build does and compares the graph of each
  function, from before the structurer touches it, with the tree its C is written from. A walk goes through
  both by every way there is, with no limit of steps; the core's 100 runs go with it (alone, they leave 2,097
  of the 32,419 blocks in no run). It exits with 1 if anything differs or is left unchecked, or if the C
  is not `src/decompiled/`'s, byte for byte.
- **In place, with the final sources of round 2** (the analysis worked out again): 4,424 checked, 0 in part, 0 not
  checked, 0 with problems, 442,400 runs, none cut short, and the C the same. The same functions, byte for
  byte, came out of two runs on a copy of `08ff124`. Nothing was wrong in the structurer or the C.
- Of 25,639 faults put into copies of the trees, the walk sees 25,540; the other 99 change nothing, each for a
  reason looked at. The first version let by one that did, equal code of another block: it now asks for
  the very same statements.
- One test is passed over, by a rule and not by its name: `ObjectGetSoundSlotIndex`'s (0x10D15C), both ways
  of which lead to the same return, which is compared. The function is checked whole.
- The trees are compared before their switches are written on an index; each of the 776 numbers of the 94
  that are is then looked up in the XBE's tables (how long these are is the disassembler's word).
- **It does not see** whether a condition or a statement is right (it would not have seen the `crt_sprintf`
  calls' missing words), nor how the writer prints the tree and works on its text afterwards.
- **The three C4715 warnings are not faults**: in the original EAX is set on every way to each return of the
  three, and their C ends in an if on a variable of `gotos.py` that is always set there, which the
  compiler cannot see. (old 788-791)
- To run again after a round that changes the C, before its references: some minutes, and 15 more if the
  analysis has to be worked out. The core's own check (`tools/core/check_structure.py`) can pass a loop that
  has lost its only way out, compares with the graph as the structurer leaves it, and tells false differences:
  to be mended in arcade-decomp, and run again in the games that rely on it. M.
### (c) Nothing from the original's image

**The game's code that is still only recompiled.** By the disassembler's ranges there
are 474 entries (functions, and pieces of them) with 116,373 bytes that are in no function of the C
(`tools/faithful.py`). Told without the pieces the disassembler takes for functions, by following the jumps
from each entry (the audit's scripts): 4,657 functions, of them 4,355 decompiled, 134 by hand and **168
recompiled** (114,603 bytes); 96.4% are in C, with some 90.6% of the bytes. They are of the game's heart
(`GameMain`, `MainMenuScreenUpdate` and `Veritech_StateMachine` among them). (old 607-610)
- **A function of the game's is in no list**: 0x00104510 (`SpawnStateTrigger_StateMachine`, 148 bytes). The
  recompiler has it (`game/unsorted.c`), and seven of the eleven scenarios run it, but `disasm/functions.json`
  does not: it is in neither the 4,657 nor the 5,032, and the decompiler does not see it. S.
- **21 `_Startup` functions** (44,747 bytes) whose stack the scan loses at "mov esp, ebp". One pattern; no
  fix tried. M.
- With it, about 147 functions would be left (69,856 bytes, some 6% of the bytes):
  - the x87: 13 of the 57 whose depth was not known are still out now that `memmove`'s is (3 for the same
    reason, the others by what they call or a branch on PF), and the ones with `fnstsw` and `fptan`: L
    (old 644-646);
  - the ones whose effects `recompiled.py` cannot tell, 41 without the pieces: M (old 715-716);
  - 68 that lift, have known effects and still stay out, 30 of them the fire functions, with
    `GameObjectSendMessage` and the engine's `_Load` ones. "Not looked into yet": M-L (old 686-687);
  - 7 calls and a jump through a pointer (`AIAnswerStateRequest`): M (old 684-685);
  - `repe cmpsb` (4), `jp`/`jnp` (3), calls with an unclear drop (6), a branch out (3), and a `daa`, a
    `popal` and an `in` each once, perhaps data read as code: M (old 511);
  - the two the C writer refuses, `TimedEventAddUndelivered` and `MusicStreamOpen`: S (old 658-663).
- 13 of the engine's functions stay recompiled because the C written by hand names them: four of the
  quadtrees', four of the scene objects', two of the renderer's start, `vcFontDrawString`,
  `vcScreenSetGamma` and `vcQuadtreeDestroy`. `StorageDeviceReadSaveGame`, which the port wraps, too. M.
  (old 400-417)
- **A build with no recompiled code in it**: today's always takes `src/recomp/gen/*.c`, and the game starts
  in XAPI's recompiled code. Besides the above and the libraries it needs the calls by address dispatched in
  C (61 `x86_icall`, 14 `CALL_AT`). M.

**The XBE and its data**
- `src/main.c` cannot start without `default.xbe` (checked); xboxrecomp puts its header and 26 sections,
  the code among them, at their own addresses. A start without it: M.
- **30 switches go by addresses of the original's code** (171 cases), read from the XBE's `.text`: the
  ones of two levels, whose index is a byte of a table of its own. Written on that byte they would still
  read it there, and the meter would not see it, so they are left whole until the byte tables are C too
  (`Instruction.byte_table`, `index_tables`). M.
- **Starting data**: 157,512 bytes the game's `.rdata` and `.data` start with. 2,821 names have to become
  tables of the C or assets (356 records, 2,175 texts, 82 arrays, 208 values). L-XL. 24,113 of the bytes
  have no name or no type: M.
- Some 2,000 functions are written as their address, a number (2,051 by `tools/faithful.py`). By
  name: M.
- 75 reads at a raw address by the meter, 31 of them in comments, and 124 addresses of data as numbers; 17
  reads or writes are at addresses under 0x200, and the one that was read is a null object's field. S-M.
  (old 2196-2197) The port's own code has fixed addresses as well (`src/d3d11_bridge.c`,
  `src/input_bridge.c`, `src/xapi_bridge.c`): S.
- xboxrecomp's runtime under the game (the console's memory, the fault handler, the kernel's files and
  threads): XL, and how much of it this condition covers is to decide (old 138-139).
- **The proof**: a scan of the executables for the XBE's bytes (as TMNT's `rom_in_executables.py`), and the
  scenarios with no XBE. S-M.

**The libraries** still in: Bink (9 entries used once the 39 functions the files misplace are told apart;
`lib_boundary.py` counts 11, with the two only Bink calls; 11 of the 212 functions wait for it): L
(old 242-244). The CRT (42 told so, 69 by `lib_boundary.py`, of which the game calls 27): L (old 245-249).
XAPI's 38 entries left, the game calling 11, and 6 wrapped: L (old 157-168), its saves, byte for byte, M
(old 195-196), and the title's start and heap, M (old 164-167). The section below has what is known of each.

### The libraries: replaced at their API, not decompiled

Written on 29-11-2026, with D3D8 still in the build. It is out since `b08b3e6` (30-11-2026), so what it alone
held back no longer counts: of XAPI's 38 entries left, 10 are reached only by libraries that are out.

Sebas, 29-11-2026: "las que son de directx hay que traducirlas a un dx moderno", "las de bink hay que
reemplazarlas, no quiero mambo con ellos", "xapi tmb". The XBE's 1,380 library functions (the XDK's D3D8,
DirectSound and XAPI, the CRT, RAD's Bink) are no target of the decompilation; the game's own code is.
- **D3D8**: answered whole at the API the game calls (29-11-2026): its 77 entries by hand
  (`src/d3d11_bridge.c`; the resources it leaves in the game's memory, `src/d3d_resources.c`), none
  wrapped, none left, and `d3d8` in `ROBOTECH_XDK_OUT`: 174 functions trapped. It has no static
  constructor. `docs/d3d.md` has each entry's contract (what it pops, returns and leaves in the game's
  memory) and what the XDK did inside its entries that the port now does on purpose (the device's first
  state, the viewport a render target takes, what `Swap` puts back). The switch to the XDK's own drawn by
  the pushbuffer executor (`ROBOTECH_PUSHBUFFER`, `RECOMP_PB_EXEC`) and the GPU-time fence `main.c`
  mirrored for the XDK's waits went with it. The bridge draws through the port's video interface
  (`src/video/video.h`; `src/video/video_d3d11.c` the first backend), and calls neither Direct3D 11 nor
  xboxrecomp's layer itself. Built, and the eleven
  scenarios as the reference (30-11-2026, `b08b3e6`). Left, as video and not as library: the
  pixel shaders (kept and counted, not drawn with), the vertex
  programs on the GPU by default, a GLSL shader writer for the next backend.
- **An interface of the port's own, and the backends under it** (Sebas, 29-11-2026: "a lo doom. una interfaz y
  dps le ponemos arriba el sdl o el dx o vulkan o metal"; the Anbernic, Mac and Linux are wanted). What
  answers a library's entry does not call Windows: it calls the port's interface (video, sound, input,
  files and saves, threads, time), as Doom's game code calls `i_video`, `i_sound` and `i_system`, and one
  backend a platform implements it. So: the rest of XAPI is written against that interface, not Win32;
  the D3D bridge keeps what is the game's (the states translated, its arrays read, the vertex programs)
  and draws through the interface, Direct3D 11 being its first backend and the HLSL one shader writer of
  several; `dsound_bridge.c` and `input_bridge.c`, written before this, call xboxrecomp's Windows layers
  (XAudio2's output, XInput) and move over when the interface exists. The runtime's own Windows parts
  (the console's memory mapped with `VirtualAlloc`, the fault handler, the kernel's files and threads) are
  the toolkit's, and a port's work too.
- **How a library leaves** (29-11-2026): `tools/console/xbox/tools/lib_boundary.py --each xdk --whole bink` lists its frontier, the functions something
  outside it reaches (a call, a jump, or a pointer in `.data`: the C runtime's start-up table of static
  constructors), and which the port answers by hand, which it only wraps (the library's code still runs
  after the port's) and which are left. Once none is left or wrapped, the library's name goes into
  `ROBOTECH_XDK_OUT` (`CMakeLists.txt`): its recompiled C leaves the build and `tools/console/xbox/tools/libraries_out.py` writes a
  trap in place of each of its functions, which stops the game and names the function if one is reached.
  The scenarios passing with the library out is the proof. They compare frames and saves, not sound.
  The frontier today: D3D8 77 entries (all by hand), XAPI 66 (22 by hand, 6 wrapped, 38 left), the CRT 69
  (all left), Bink 11 (all left).
- **DirectSound**: out of the build (29-11-2026): its 29 entries and its four static constructors answered
  by hand (`src/dsound_bridge.c`, mixed to XAudio2), 327 functions trapped, none reached in the nine
  scenarios. The switch to the XDK's own on the emulated APU (`RECOMP_AC97_READY`) went with it. Left,
  as sound and not as library: the reverb and the DSP's effects (Sound, above).
- **XAPI, the USB side** (the `XPP` section: the USB stack, the pads, the memory units): out of the build
  (29-11-2026): its ten entries and the memory unit driver's static constructor answered by hand
  (`src/input_bridge.c`), 221 functions trapped, the emulated host controller no longer started
  (`RECOMP_USB`, `xbox_OhciInit`).
- **XAPI, the rest** (183 functions in `.text`): 22 entries by hand, 6 wrapped, 38 left (29-11-2026, the
  sub-bullet "Answered" below; before it 63 left and 3 wrapped, the clock's). The game
  calls 36 of the 66; of the other 30, Bink reaches 9 (threads, events, mutexes: they go when Bink goes),
  the CRT 11 more (the heap, the last error, the thread's start), D3D8 6 more (memory, a file's end: they
  go when D3D8 goes), and 4 only the two libraries already out. By subject: files (`CreateFileA`,
  `ReadFile`, `WriteFile`, `SetFilePointer`, sizes, times, `CancelIo`, `GetOverlappedResult`), the saves
  (`XCreateSaveGame`, `XFindFirstSaveGame`..., the signature), threads and waits, the heap (`RtlAllocateHeap`
  is XAPI's own, under the CRT's `malloc`), strings (`lstrcpyA`, `wsprintfW`), time, the launch
  (`XGetLaunchInfo`, `XLaunchNewImageA`), and the title's start itself: the XBE's entry point is XAPI's,
  which makes the heap, mounts the drives and calls the CRT's start, so the port's `main.c` has to do that
  part before XAPI can leave. `local/maps/xapi_*.md` (not in the repo) has each entry's arguments, calls
  and returns as the recompiled code shows them, drafted by the local worker and not checked.
  Read on 29-11-2026, before writing any of it:
  - **XAPI cannot leave the build before Bink, the CRT and D3D8 do**: 26 of its entries are reached only
    by them (Bink is the only one that makes threads and uses mutexes and `WaitForMultipleObjects`; the
    CRT's `malloc` sits on XAPI's own `RtlAllocateHeap`; D3D8 takes memory with `XMemAlloc`, `LocalFree`
    and `XPhysicalAlloc`). What this round can do is the 36 the game calls and the start; the rest go
    with their callers, and the traps then show XAPI empty.
  - **The start** (from the XBE's entry, `mainXapiStartup` 0x00013130): `XapiInitProcess` (makes the heap
    with `RtlCreateHeap`, checks the disk's partitions, sets the title's drive letters, mounts the utility
    drive, reads the parental control setting, starts the auto power down), `_rtinit`, `_cinit` (the CRT's
    start-up tables, the static constructors among them), `GameLaunch` (0x00012E10, the game's `main`),
    and `XapiBootToDash` / `XLaunchNewImageA` when it returns. `_rtinit` and `_cinit` lie in XAPI's
    stretch of `.text`.
  - **A handle of the kernel layer is not usable from host code**: xboxrecomp answers each kernel ordinal
    in a static function of `kernel_bridge.c` that turns the game's 32-bit handle into the host's (its
    own table, its pending reads, its thread objects). The `xbox_Nt*` functions under them take host
    handles, which the port cannot get from a game handle. So an entry written by hand cannot hand a
    game handle to the kernel layer: the files answered by the port have a handle table of the port's
    own (a range no kernel handle falls in), every entry that takes a file handle moves in one step
    (`CreateFileA`, `ReadFile`, `WriteFile`, `SetFilePointer`, `GetFileSize`, `GetFileSizeEx`,
    `GetFileTime`, `CancelIo`, `GetOverlappedResult`), and `CloseHandle` tells the port's handles from
    the kernel's by their range while Bink's events and threads are still the kernel's.
  - **The game reads its files overlapped** (`ReadFile` with an `OVERLAPPED` and an event of
    `CreateEventA`, `GetOverlappedResult`, `CancelIo`): the game waits on those events only through
    `GetOverlappedResult`, never with `WaitForSingleObject` (Bink's and D3D8's only), so the port can own
    them. When a read completes decides which frame a load ends on, so the scenarios will tell whether
    reading at once is the same game.
  - **The saves have to come out byte for byte** (`XCreateSaveGame`, `XFindFirstSaveGame`, the signature
    of `XCalculateSignatureBegin`/`Update`/`End`): the `save` scenario compares the files.
  - Order: the interface's files and the file entries; strings, time and the launch; the saves; the
    start and the heap last (a heap of the port's own gives other addresses than XAPI's, which no frame
    should depend on, and the scenarios say).
  - **Answered** (29-11-2026; built, and the eleven scenarios as the reference, 30-11-2026): the port's
    system interface, `src/sys/sys.h` (files, the disk, the date, a lock; game paths in, no guest
    address nor NT status) with its Windows backend `src/sys/sys_win32.c`, and on it `src/xapi_bridge.c`:
    the files (`CreateFileA`, `ReadFile`, `SetFilePointer`, `GetFileSize`, `GetFileSizeEx`,
    `GetFileTime`, `CancelIo`, `GetOverlappedResult`), the last error (`GetLastError`, `SetLastError`:
    a variable of the host thread, since nothing else reads XAPI's TLS word), `lstrcpyA`, `lstrcpynA`,
    `lstrcatA`, `wsprintfW` (the game passes `%hs ` and `%d:`), `FileTimeToSystemTime`, `GetLocalTime` and
    `FileTimeToLocalFileTime` (the host's local time, Sebas, 29-11-2026: "del host"; the kernel layer
    took the console's time zone from the host too, so the dates drawn stay the same),
    `QueryPerformanceFrequency`, `XSetFileCacheSize`, `XGetDiskClusterSizeA`, `GetDiskFreeSpaceExA`,
    `XMUNameFromDriveLetter`; and XAPI's inner `XapiTouchDirectoryTimestamp`, which handed a
    `CreateFileA` handle straight to the kernel. Checked on the host, without the game: a test with a
    fake guest memory and a temp folder as `U:` (each entry's return, pops, pointers and last error on
    its paths, `wsprintfW` against the host's, 18,824 dates of `FileTimeToSystemTime` against Win32's).
    - **Handles**: the port's files are `0x5846xxxx` and its events `0x5845xxxx`; the kernel layer's
      are `0x48xxxxxx`. Three entries are wrapped because a handle of the kernel's still reaches them,
      each for a named reason (`recomp_manual.c`): `CloseHandle` (Bink's threads, events and mutexes,
      XAPI's searches), `WriteFile` (the XDK's `XCreateSaveGame` opens `SaveMeta.xbx` with
      `NtCreateFile` itself and writes it through `WriteFile`), `CreateEventA` (Bink's event, which its
      thread waits on; told by the return address being in Bink's code, `0x00171C40` to `0x001871F4`).
      `WriteFile` becomes by hand with the saves, the other two with Bink.
    - **When a read completes**: in `ReadFile` itself, before it returns; the `OVERLAPPED` holds the
      result, the event is set, the return is TRUE and never `ERROR_IO_PENDING`. That is what the
      kernel layer did under the XDK's `ReadFile` (`RECOMP_ASYNC_IO` unset), so no load should end on
      another frame. If a scenario does differ at a load, look first at `GetOverlappedResult`
      (`SoundStreamReadCompleted`, `OverlappedIoCancelAndClose` and `0x001296D2`) and at a read at
      the end of a file: overlapped, it is FALSE with `ERROR_HANDLE_EOF` and the status `0xC0000011`
      in `Internal`, as before.
    - **What differs from the kernel layer on purpose**: the last error is the console's where the
      layer's was its own (`ERROR_ALREADY_EXISTS` after `CREATE_ALWAYS` of a file that is there, 32
      for a sharing violation, not 31; the game reads the last error on failures only);
      `FILE_FLAG_NO_BUFFERING` is not passed to the host (the music's reads no longer need sector
      alignment); `GetDiskFreeSpaceExA` counts the disk that holds the save folder, not the one of
      the current directory (look at the save screen's free blocks if a frame differs there); the
      `[FILE]` and `[READ]` log lines and the missing-file report no longer see the game's opens
      (`ROBOTECH_TRACE_FILES=1` logs opens and closes).
    - **Left of what the game calls, and why**: `XGetVideoFlags` (the console's video
      settings: the video interface's answer); the saves (`XCreateSaveGame`, `XDeleteSaveGame`,
      `XFindFirstSaveGame`, `XFindNextSaveGame`, `XFindClose`, the signature: they need the directory
      name's hash and the keys, HMAC-SHA1 on the kernel's `XcSHA*`, and directory searches in the
      interface); `QueryPerformanceCounter`, wrapped for the virtual clock; the launch, the start and
      the heap. `dsound_bridge.c` and `input_bridge.c` still call xboxrecomp's Windows layers.
- **Bink**: replaced outright, no RAD code in the port: the movies decoded by a free decoder (or turned into
  an open format when the assets are extracted), the engine's movie player (`0x00118740`, `0x00118980`,
  `0x00118940`) fed from it.
- **The CRT** (LIBCMT, about 180 functions: memory, strings, `sprintf`, maths, `qsort`, `rand`, files, the
  start-up): each one to its Windows equivalent (Sebas, 29-11-2026: "hay que convertirlas al equivalente de
  win y listo"). Where the scenarios show a frame differ (`rand`'s sequence, `sprintf`'s rounding of a
  float, the x87 maths), that one is made to match the original (Sebas, 29-11-2026: "lo que vos decis que
  cambian el sentido del juego hay que acomodarlo").
- DirectSound: `lib_boundary.py` finds 33 of its 34 entries by hand. The other,
  `DirectSound_CMcpxAPU_DeletingDtor` (0x16A70E), is a trap that a jump in XAPI's stretch reaches; whether
  anything gets there, and to the 3 functions that only return, has not been read. S. (old 149-151)
- `local/maps/xapi_*.md` (not in the repo) are drafts nobody has checked. (old 167-168)

### (d) The assets by name

- Nothing in `src/` reads a file of `assets/` (checked). What to load is a choice ("To decide", 3).
- **Not extracted**: the 20 movies (1 GB), the fonts' widths, the voices' tables, 4 vertex programs, a pixel
  shader's definition, the title's and the saves' icons, 88 `vcPak` lists.
- **No way back into the game** for an edited asset: no packer, no loose files that win over the pack
  (`ROBOTECH_GAME_DIR` takes a whole copy of the game). A level's change of size probably fails
  (`tools/assets/levels.py`).
- `--check` is not byte for byte everywhere: 6,278 of the 7,917 textures are checked by their pixels. The
  extractors do not use the names of symbols.txt's fields, and 19.6% of the levels' values go by
  placeholders (`word_44`).

### (e) The closing list

- **The C by subject**: `decompiled.c` is one file. By symbols.txt every function has its file already, 481
  of the decompiled ones in `game/unsorted` before round 1 (29,741 lines; the meter counts only the
  recompiled ones, 114 now): S-M to write them apart, M to sort those. (old 286-289)
- **The game apart from the port.** The other games keep in `src/` only the game; here the bridges, the
  runtime's glue and the port's fixes are in it as well, and `src/game/engine/{screen,render}.c` calls
  Direct3D by the guest's stack. L.
- **Names and descriptions that are wrong.** A random sample of 60 decompiled functions, read once
  (30-11-2026, seed 20261130; 95% intervals): names 12% wrong (6 to 22) and 18% vague; descriptions 38%
  wrong (27 to 51; 27% without the small faults) and 17% vague; parameters 4% wrong and 29% vague. Most come
  from the batches named by models: 2,650 functions, never sampled, where a rough estimate is some 420 wrong
  names and 1,300 wrong descriptions. L-XL. Checked: `SavedGamesGetDeviceGameSize` hands back the free
  room, and `EntityAssignAIDataHandlers` (0xA6E98) is no function but the inside of `AIInstallFunctions`.
  Earlier samples had 12 of 190 and 37 of 305 lines wrong, and 129 of the 370 recompiled pieces reviewed:
  only the lines looked at were mended (old 304-305).
- 18 names or descriptions known to be wrong or not settled are still there: `PlayerListEntryEnable`,
  `PlayerDeactivate`, `PlayerInitialize`, `PlayerEffectsCreate`, `EntityListHasEntries`, `TypeIndexGet`,
  `InputRepeatStateClear`, `InputRepeatStateAdvance`, `InputRepeatFlagGet`, `SoundPlayTargetLost`,
  `SoundPlayTargetAcquired`, `EntitySetTargetHandle`, `CinemaNodeInit` (its description),
  `ReticleDrawElements`, `EntityAddHit`, `ParticleQuadBuildFromDirection`, `RingMeshBuild` and
  `ObjectCacheAddNearbyEntry`. S-M. (old 1861-1867)
- **Descriptions with offsets, addresses, registers or `sub_`**, or that hedge: 2,136 of the 4,380 from
  before round 1, by a search of the text. The ones a script can find first. L. (old 315)
- **False functions**: pieces the disassembler took for functions, 72 of them decompiled and 302 recompiled
  (`tail_jump_alias`); `symbols/coalesce.json` is empty, and "the mend at the root" was never made. Another
  137 decompiled ones (7,017 lines) that nothing calls may be pieces too, or callbacks. M-L. (old 1757-1760)
- **Coverage, to 0**: 13,963 bytes of the game's not known, in 649 runs.
  632 are as long as one more `MissileLauncherData` after `SumoPackWeaponLaunchers`. The rest: M
  (old 1963-1968). 4,298 bytes the code reaches have no type: M (old 2180-2181).
- **The analysis leans on runs of the game**: the starts of functions in `icall_targets.json` and what calls
  through a pointer drop in `icall_sites.json` come from play of 26-10-2026. Both are in `symbols/` since
  30-11-2026, not only in `analysis/`: that keeps them, and the analysis leans on them as before. Without
  them 970 of the 4,424 functions in C do not come out ((f), "The C cannot be made again"). It has to find
  them by itself: M-L. (old 490-492)
- **Names and notes round 2 found wrong, not mended yet** (an agent read them; the first three were looked at
  again): `vcPad`'s fields for the sticks' own buttons (-1 let go, not 0); `PlayerShotsFired[1]`, which has the
  shots of every unit no player controls while there is one player; `SoundFindNearPointOrRegister`'s "within 100
  units", which is a time, 0x64; `PlayerFighterControls`' flip (the stick goes down);
  `PlayerGuardianControls`' "60 seconds" (a height, 60 units); `MemoryPool*` (the missiles' budget);
  `PlayerControlsReadButtons` (the modes and the weapons); `PadPressedLeftToStats` (22 pressed flags);
  `VersusScoresReset` (every session's); `PlayerRequestModeChange` (leaves out the Fighter);
  `boost_energy_refill` (10%, not a half). **To check**: whether A really spends `boost_energy`, which stays at
  1000 in the eleven scenarios. S. (`build/ronda2/notes_combat.md`, not in git)
- Words no field names: `EntitySpec` +0x20 and +0xC8, `WeaponSpec` +4, `GunSpec` +0xC and +0x30,
  `MissileSpec` +0xC and +0x24 on, `ChunksSpec` +0x2C. 23 are written and never read, and each needs its
  reason in the README. S. (old 968-971)
- **The lanes' notes**: 118 `left*.txt` (6,861 lines) that nobody has gone through since. They were only in
  `build/`; copies, each compared with its original, are in `local/notes/` with the sessions' other notes
  (30-11-2026; not in git either). L to read. (old 1733-1734)
- symbols.txt's header does not tell of `param`, `local`, `ret`, a structure's base, `@STRUCT` nor records in
  place. S. (old 2087-2088)
- **The meter**: `noise_report.py` counts the descriptions as code (31 of its 68 raw addresses, 2,337 of its
  register names), `game/unsorted` only over the recompiled code, and 722 functions that are not built. 39
  functions of the libraries are in the game's files: `tools/faithful.py` leaves them out by their names,
  but `coverage.py` does not. S.
- `analysis/decompiled_cache.json` is old (374 functions differ), and `decompile.py subset` would write it
  over the C. S.
- **`indirect_calls`** went from 816 to 953 in `f93a1c5`, unexplained (947 since round 1). The library
  entries now answered by hand are the likely reason, not proved. S.
- **The documents.** The README has no "Playing", "The assets" nor "Reading the C", and some of its counts
  are old (the types', the named functions'). Its steps, and what it said of them, were put right with the
  clean clone (30-11-2026). `symbols/README.md`, `docs/d3d.md` (it names a file that does not exist) and
  `tools/assets/README.md` have old statements too. S-M.

### (f) The SDL build for Windows

- **SDL 3's window, events, pads and sound, with Direct3D 11 drawing in its window**: L, the shortest way.
  A renderer for other systems is XL, and not for this.
- **The port's interface** has video and part of the system. Sound (S-M) and input (M) have none, threads and
  time are missing, and so are the folders, the settings and the messages to the player; the sound and the
  input bridges use xboxrecomp's layers. M-L. (old 129-137) The video bridge also makes up for faults of
  xboxrecomp's Direct3D 8 layer, which belongs in the Direct3D 11 backend before there is a second one: M-L.
- **The build from nothing** (30-11-2026). The README's steps, followed in a folder of their own: what round
  1 changed put over a clone of `72d4bda` as a commit would, xboxrecomp v0.17.0 from GitHub, and as the
  game's folder a copy of it without its movies. Four minutes and some from the clone to the executable. It
  opens with no settings; the eleven scenarios are as their references, and the 12 pads' checks and the
  57 of the video pass. Without the submodules the build does not configure, and by the README before this
  one it took the last xboxrecomp, v0.18.0 (20-11-2026), which builds too and was not looked at further.
  Not tried: the clone from GitHub itself (the commits are there since 30-11-2026), another machine, other versions of
  Python, CMake or the compiler, the game's whole folder with its movies, the sound and a game by hand.
- **The C cannot be made again from nothing.** The build takes the C that is committed, so it does not need
  to. But `decompile.py build` in the clone, as round 1 tried it, wrote **3,461 functions, not 4,424** (970
  missing), because the analysis was not the project's: its disassembly had 6,644 functions and not 6,590
  (with v0.17.0 and v0.18.0 alike), and it did not know what the calls through a pointer reach. With the
  project's `icall_targets.json` and `icall_sites.json` added (in `analysis/` then), and from `pipeline.py
  disasm` on, it wrote 4,427: the 4,424 and three tails of the AI's conditions, with 133 changed (the
  entries among them), since the project's disassembly is still the one of 26-10-2026.
  The two, 55 KB of addresses (and xboxrecomp's marks on them) from play of that day, are in `symbols/`
  since 30-11-2026, byte for byte, and the pipeline and `decompile.py` read them there
  (`symbols/README.md`). Checked here, with the disassembly as it is: `decompile.py build`, its analysis
  worked out again, reads `icall_sites.json` there and writes the C byte for byte as it was. Of the
  pipeline, the paths its steps are given, and its `feedback` step on copies. **Not tried** since they
  moved: its other steps, a clean clone, and the disassembly made again (in round 1's trial, above, it
  changed the C).
  Before the whole pipeline is run on this machine: its `feedback` step would add the last run's dump
  (30-11-2026, not added), which on copies brought 249 function starts and 14 calls more and changed 9 of
  the calls; what that does to the C was not looked at. Left: the disassembly made again from the two, M
  to look at what changes. Until then this project's is in `analysis/`, which is not in git, and without it
  the C does not come out the same. (old 464-467)
- **Not looked at since the libraries were replaced** (`b08b3e6`): the sound, the movies, and a game played
  by hand; the last one played is of 26-10-2026. S (old 87). Rumble has not been felt (old 95-97), the pad
  has not been tried with the movies (old 98-101), nor a save in a mission (old 109). S each, with Sebas
  and a pad.

### (g) The faithful measure

`tools/faithful.py` measures it, with what each kind costs (30-11-2026). A line with two kinds
comes out clean only with both gone, so the last column does not add up to the whole:

| What is left | Lines with it | Clean with only that gone |
|---|---:|---:|
| registers | 136,724 | 88,196 |
| the guest's stack | 35,513 | 21,201 |
| calls the recompiled way | 19,399 | 14,764 |
| slots and arguments | 19,284 | 8,429 |
| x87 names | 8,478 | 3,022 |
| control flags | 642 | 475 |
| the CPU's flags | 1,129 | 473 |
| places without a field | 1,080 | 377 |
| memory at a computed address | 25,725 | 354 |
| switches on code addresses | 256 | 226 |
| unreachable() | 20 | 20 |
| copy-backs | 552 | 16 |
| partial writes | 204 | 0 |

Its percentage is of the C there is: the code not in C yet is (c)'s. So a function that comes in from the
recompiled code brings its own noise, and the decompiled C's counts go up while the game's go down. Round 1's
44 (8,518 of the lines counted) are behind nearly all of what went up; in the 4,380 that were there, 1,122
fewer lines are not clean by the port's rule, and only four counts rose: 75 of the arguments named by their
place, 10 of the memory at a computed address, 2 of `g_esp` and 1 of the reads for nothing.

- **The locals' names**: 185,858 mentions of registers by the meter, and not one `local` line in symbols.txt
  (checked). XL (old 560). To begin with: the core names a local by the structure read through it, or by the
  field its values come from (`local_hint`), but not here, since `decompile.py` empties `pointers.STRUCTS`
  before it writes (checked). At most 46,961 mentions, by the text alone: 32,973 of one structure, 3,622 of
  one field, and 10,366 copies of one named variable, which would need a rule of its own.
- **The guest's stack**: 717 functions with a frame in it and 190 with all their stack there, 45 of those
  for want of a frame. L. (old 619-623) One of those saves and puts back the registers its callers keep,
  but in memory, so it is taken to change them: `EntityStartDeath` hands back ebx, ebp, esi and edi, its 86
  callers lose the types of theirs, and it takes five words where it reads four (the 75 arguments above).
  Its machine code says what it keeps (`recompiled.py`). M.
- **Calls the recompiled way**: 6,052 of the 7,963 `x86_call` are to functions written by hand, which could
  be called as they are (M), 1,110 to the game's recompiled code and 801 to libraries. The
  `ignored = g_ecx` reads are for nothing (8,884): S.
- **A call's arguments as variables set before it**, not written in the call: some 36,000 lines do nothing
  else (by the text; a few cannot move). M-L in the core, as an option: other games share it. (old 579-583)
- Stack slots named by their place or the register they save: 20,036. L. (old 2225)
- **Memory at a computed address**: 54,395. L-XL (old 2159-2168). The memory report's #5 and #6 (a
  table's field at a computed record; typed tables and strides): S-M (old 846-848). Its #3, #8 and #10 to
  #13, and `infer_param_structs` again now that the stack is lifted: L (old 2159-2163). `local ... STRUCT`,
  and a structure handed to a callee and back: M (old 2086-2087).
- Floats named by their depth in the x87 (f0...): 10,151. L. (old 646) Floats carried as their bits: 7,038,
  127 of them a constant stored as its bits: M (old 2111-2117).
- The CPU's flags as variables, 1,472: the borrow idioms, and flags another block or a call sets. S-M.
  (old 570-571)
- Parameters with no name: 507 of 6,280 on the stack and 1,741 of 2,773 in registers before round 1, whose
  44 functions bring more (its ten state machines have theirs named): L (old 1938-1945).
  Parameters read as pointers with no type: 479 before 144 became handles, not counted again: L
  (old 2072-2079).
- Bytes of structures no field names: 98,705 of 624,255, most of them in `AIPool` (entries described
  elsewhere), `vcPhysiqueManager`, `vcTerrain`, `vcMultiSub` and `BuildingModel`: L (old 1962-1964). Reads at
  a named place no field names: 1,166, the last 18 not looked at: M (old 2111).

## For the first release

The port's own work: it does not hold up its start.

### Video (`docs/d3d.md` has the map)

1. **Fog drawn by a vertex program, and on pre-transformed vertices**: the bridge runs vertex programs on
   the CPU and hands the layer screen positions, which it fogs not at all (nor any XYZRHW draw: the
   layer's depth for them is 0); a program's oFog is dropped. The table fog of the fixed pipeline is
   right since 28-10-2026. With `ROBOTECH_VP_GPU=1` the program's oFog is in the shader
   (`vertex_program_hlsl.c`, `finish`), dropped the same way, where it could go to the layer's fog.
2. **Vertex programs run on the CPU by default** (the bridge, with xboxrecomp's NV2A interpreter), which
   drew the Valkyrie whole in the menu and in the mission; **on the GPU with `ROBOTECH_VP_GPU=1`**
   (29-10-2026, `src/vertex_program_hlsl.c`): every program of the nine scenarios on the GPU, the frames
   as the CPU's but for a pixel here and there (0.0002 of 255 apart at most), each scenario within its
   limit against the original. Measured in Goodbye Graystone, unpaced (`ROBOTECH_FPS=0`, the virtual
   clock, 3,600 frames): the run in 48.0 s on the CPU, 42.1 s on the GPU (75.0 and 85.6 frames a
   second); the two-second windows' median 47.5 and 61.5 fps, the heavy stretch 41 to 44 and 48 to 54
   fps. Timed in the bridge (a QueryPerformanceCounter around each part, not kept): the vertex programs
   from 4 to 5 ms a frame to 0.6 in that stretch; paced at 60, the scenario's worst windows went from
   18.6, 33.2 and 36.7 fps to 27.8, 55.5 and 55.5. The programs were not what made the frame long (4).
   Left: the GPU path as the default; vertices behind the eye are not clipped (pre-transformed); the
   coordinates' z and w are dropped (two floats a set: the layer reads the FVF's texture size field
   otherwise than the XDK, 1 = 3 floats, 2 = 4, 3 = 1). **Pixel shaders**: `SetPixelShader` is counted,
   0 draws with one so far.
3. The states with no layer state (`BLENDCOLOR`, `TWOSIDEDLIGHTING`,
   `BACKFILLMODE`, `ZBIAS`, `LOGICOP`, multisample), texture ops approximated (`BLENDTEXTUREALPHAPM`,
   `MODULATE*_ADD*`, `BUMPENVMAP*`). Render targets: a texture's first level only, and a projective
   sampling only of a square one the game draws to (a cube's face, `bridge_make_cube`); texture
   transforms on pre-transformed vertices (the layer leaves them out). The camera-space normal the
   layer gives `TCI_CAMERASPACENORMAL` and `REFLECTIONVECTOR` still turns the wrong way on a rotated
   object (the bridge mends the world normals only).
4. **The indexed draws without a program are what makes a heavy frame long**: Goodbye Graystone's heavy
   stretch, 17 to 20 ms a frame with the programs on the GPU, spends 13 to 17 of them in
   `D3DDevice_DrawIndexedVertices`, some 1,150 calls a frame of an FVF (about 12 us each; the programs'
   draws 0.6 ms, the pushed ones and `DrawVertices` 0.2, `Present` 0.7; 29-10-2026, timed in the bridge).
   Each goes to the layer's `DrawIndexedPrimitiveUP`, which makes an immutable vertex buffer and index
   buffer a draw and prepares its shaders' constants (three maps) again; a ring of the bridge's own, as
   the GPU path's vertices have, would leave the layer only its preparation.
5. **After the decompilation** (Sebas, 29-10-2026: the decompiled C first, a clean project to work on):
   options off by default, so that the scenarios' frames stay the original's: 16× anisotropic filtering
   (the sampler where the game asks for linear or mipmapped filtering), FXAA, SMAA (iryoku/smaa, MIT, three
   passes before Present), as the Colin McRae Rally 2005 port on XboxXBERecomp has them; the reverb and
   the other effects of the Xbox's DSP, with xemu's DSP56300 interpreter (GPL: the build would be GPL
   too, Sebas's call).

Their sizes: 1 is M (old 29-33); 2 is M (old 34-46), and the clipping behind the eye may be there already,
since the layer puts the signed w back: to be tried first; its pixel shaders are L (old 46-47), and the only
use of one found so far is the credits', which the counter of draws with one would show over every mission;
3 is M for the states and the texture operations (old 48-50) and M for the render targets and the normals
(old 50-54); 4 is M (old 55-61). The layer leaves out more of what it is told (levels of detail, lit vertex
colours, flat shading, lights past the eighth), and nobody has measured what of it the game uses: M.

- **The window**: no full screen, no resizing nor aspect kept, no DPI awareness, the cursor shown; its
  1280x960 does not fit a screen 768 or 800 lines high. Resolutions and WIDE (16:10, 16:9, 20:9; the camera
  and the HUD). L-XL. VSYNC is always on over a 60 Hz timer, uneven at 144 Hz: S-M. A device that cannot be
  made or is lost is not handled: M. Goodbye Graystone's heavy stretch runs at 38 to 48 fps, and the NV2A
  thread's loop may take most of a core: M each.

### Sound

- **The 3D is a distance and a pan, not the console's HRTF.** The distance's fade is the XDK's own
  (`-2000 log10(d / min)` hundredths of a decibel, held from the maximum distance; the emulated APU shows
  the volume it programs for a voice close by, 1.56 dB, the one computed here). The side is a pan that
  keeps the power, where the console filters each 3D voice with a pair of impulse responses chosen by
  the azimuth: the XDK's light HRTF table is in the XBE (0x170140, 61 azimuths every 3 degrees, per ear
  31 coefficients of 8 bits and a delay byte, written to the APU as they are). Their sign looks
  sign-and-magnitude (as two's complement the responses jump from 10 to -120 halfway), which the
  emulated APU reads as two's complement; neither is confirmed. That a 3D voice also loses its mixbin's
  6 dB of headroom is measured, not read (the mission as loud as on the emulated APU with it, 6 dB
  louder without).
- **The effects image is not run**: `dsstdfx.bin` is taken and nothing of it plays, so the I3DL2 reverb
  (each 3D voice's send, `SetI3DL2Source`) and the DSP's effects are not heard. Of the mixbins, the
  fronts (0, 1) and the 3D ones (6 to 9) are mixed to the two sides; the centre, the LFE and the rears
  are not (only Bink sends to them, copies of its two channels).
- **Bink's sound is mixed but not compared**: Bink plays its movies' sound through DirectSound too (PCM,
  written with `Lock` into a buffer it owns), which the mixer reads; the intro's sound is in the mixer's
  output (26-10-2026), not yet set against the emulated APU's.
- **With `ROBOTECH_VIRTUAL_CLOCK` the sound follows the frames presented**, so what is heard can stutter
  while they come unevenly (a load), and the clock passes the game's waits at once (the 5 s legal screen);
  the scenarios' runs sound so. What is mixed, and so what is recorded of it, does not depend on that. A game played runs on the host's clock: Sebas's session (26-10-2026),
  movies skipped, menu at 60 frames a second, the game's time exact, no XAudio2 underrun.
- Of those, the centre, the LFE and the rears are for the release: S (old 82-84). The rest is under (a).
- It has no volume, device nor latency to set, and does not carry on when the output changes or goes away.
  S to M.

### Controls

- Rumble reaches Windows (30-11-2026, `tools/check_pads.py rumble`: the motors' speeds as a match starts),
  but only for a pad put in while the game runs ((a), above). It has not been felt on a real pad.
- In runs nobody plays, with the movies, the game mostly never opened the pad (no `XInputOpen`, even
  70 s into the menu; 26-10-2026, 7 of 11 runs), so a pad script did not reach it. That was with XAPI's
  USB stack finding the pad on the emulated host controller; the port answers `XGetDevices` itself
  since 29-11-2026 (port 0 always there), and it has not been run with the movies since.
- A pad put in or taken out while the game runs is told to the game, a port with none looked at once a
  second (checked with a stand-in for XInput; not with a real pad). S. (old 102-103)
- No remapping, only XInput's pads, no database of pads. L. The first port's pad never disconnects, and pads
  act with the window in the background. S.

### Saves

- Memory units are not modelled: saves go to the hard disk only. The menu's Save Game works there
  (25-10-2026: a profile saved with its name, date and screenshot thumbnail, and overwritten after the
  game's own prompt). Saving in a mission not tried yet.
- A user folder with an accent in its name gives the saves' wrong path. S. The saves' folder looks like
  4.9 GB for 178 KB used, and a copy may take it all. S-M. Closing the window can cut a save short. S. The
  original's "dashboard" choice, when there is no room, ends the game without a word. S.

### The player's side

- **Settings**: 30 environment variables, 12 of them in no document, and neither a file nor a menu. L.
- **The first run**: the assets from the player's own disc or image, with no Python; today it takes a folder
  already extracted, and another edition's XBE is not told apart. L.
- **Errors**: a crash writes to stderr only, a trap of a library ends the game without a word, and no file
  but the XBE is missed with a message. M. The diagnostics that are on by default, off.
- **The package**: an icon, the licences, the runtime's DLLs, an optimized build by default. M.
- **CI, releases and the port's README**: L. While the build needs the player's XBE, CI cannot build the game.
- **The original and the enhanced game from the same C** (as TMNT's `console/replaced.txt`): the decompiler
  has no such list here, and `NAME_port` does not reach the calls from one C function to another. M.
- **The other platforms**, each L-XL, with a renderer of their own: XL.

## Beside the port

- **Its structures in the host's memory**, below.
- Real types, `bool`, enums, masks, names for types and messages, and readable floats. L-XL. Today every
  local and parameter is a `uint32_t` or a `double`.
- The registers as parameters and results, the repeated blocks, the nesting, the long declarations. M-L.
- **`verify_c.py`'s runs of the ones by hand all come out now, and nearly all the same** (1-12-2026). 0.7.0's
  thirty had 209 vectors and 0 different. Of 0.9.0's thirty, 29 had 209 and **one had 210**, 0 different
  in all: in that one, a vector that the original could not be called with could be. Which one was not
  kept. 94 more runs of 24 copies of the harness all had 209 (`build/ronda3/vector_probe.py`). 0.10.0's
  thirty all had 209 and 0 different; the one of 210 is too rare for that to show that filling the
  stack was what it needed. S. That they come out says nothing
  of whether what it tells of the decompiled C is right: 0.7.0's did too, and it was wrong (see "Against the
  original"). On 30-11-2026, of eleven
  runs on one build, nine compared 209 vectors with no difference, one could not map the XBE's code, and **one
  told 32 differences** (176 vectors; `vcRandom`, `vcRandomCosmetic` and `vcTextSetFont`, with three functions
  more whose vectors all faulted), and one of round 1's 29 told the same 32. The harness could write the XBE
  over memory of Windows', which was shown; that those 32 came from that was not. Of the runs that could not
  map the code, some never could with that file, as Windows put the harness there: now a copy of it is
  run after five tries, and 30 of 30 runs came out (22 of 30 before). The save scenario
  ends before the list of saves, whose dates are the host's; `save_name` covers the Load Game list:
  S (old 335). Checks for the 100 functions by hand it does not take: M-L.
- The GPU's vertex programs were run in a match of two players and in the video's checks (30-11-2026), but
  not in the scenarios since the bridge went behind `video.h`. S. (old 35-43)
- The handles lane's audit of the 355 functions it changed was not done. S. (old 2310-2311)
- Control flags: 150, to explain in the README. S. (old 787-789)
- A build in under 10 minutes: the later fresh ones took 11 to 17 minutes. M. (old 1002-1025)
- What every x86 game could share is still in `decompile.py` (`Typing`, `param_flow`, the calls' counts, the
  rounds), and the XBE's reader in `x86/`; the branch they waited for is in. S-M. (old 2283-2287)
- The four `param` lines the build refuses (`analysis/param_structs_refused.txt`). S. (old 2254-2257)
- The last names: Node 22, the one type of 370 without one, and 9 functions. S. (old 1746) The flags the
  sub-screens share have no true name, and `StorageDeviceSavedGames` and `Stats` are only words: S
  (old 1842-1846).
- Three leads: a new game clearing the cheats, the comments where a state is compared with 2 or 3, and the
  other versus rows' flags. S. (old 1494-1495) The 15 names `audit_names.py` flagged: S (old 2017-2018).
- Ghidra's C with today's names. S. (old 975-979)
- Why the recompiled C's counts fell in a naming round, with as many functions as before. S. (old 316-317)
- The public repository: `.cranker/brief.md`, and `/game` in `.gitignore` (Cygwin's git takes the junction
  for a file). S. Backups, checked, of what is in no git: the disc's image, the XBE, the recorded targets,
  the disassembly, the notes. S, and better soon.

### The Xbox's memory left behind

- **The Xbox's memory left behind as the functions are decompiled** (28-10-2026, Sebas): the game keeps
  its state in a copy of the Xbox's 64 MB, its pointers 32-bit addresses into it and its variables at
  fixed places, read through `MEM32` and `symbols.h`'s accessors; in readable C that is noise like the
  rest, and the port never goes back to an Xbox. A structure goes over to the host's memory, with real
  pointers and its variables plain C ones, once every function that touches it is C by hand or
  decompiled: by subsystem, not all at the end, since the recompiled code reads the Xbox's layout until
  then. What it opens: fields added to the game's structures (a network id, a skin's palette, a team),
  more than one world in a process (the server and the client of a quick match, replays), sizes that
  grow, ARM (Switch, Android, Mac) without translating addresses, a debugger that shows the objects by
  their fields. What it takes: a reader wherever a structure comes from disk as it is laid out in memory
  (the `VC2` objects' chunk readers to be looked at for it), and the saves' format kept, with a reader of
  its own, so the saves made before still open. The game's behaviour stays the original's: the engine's
  fixed limits (objects, missiles, particles), which decide what is drawn, are a change of their own.

That is three things: the structures (XL, old 2312-2319), the readers of what is on disk as it lies in
memory, the saves' among them (L, old 2320-2322), and, later, what they open (L, old 2317-2324).

## Later

- Filters, off by default, once the C is clean (Video, 5; old 62-65), and a shader writer in GLSL, needed
  with the first system that has no Direct3D (old 128). M each.
- Memory units (old 107), surround sound, higher frame rates, DLSS, network play. The console's own saves:
  xboxrecomp's key is all zeros, so they would probably show as damaged.
- The names of the `AIGroup` functions rest on the code alone: as it was read, no group runs in this build.
  S. (old 1838-1841)
- The recompiled C does not set the x87's precision bit (0x20). For xboxrecomp; not looked at on v0.17.0.
  S. (old 486-489)
- Whether the core's change for floats was run later on SegaSonic and OutRunners (it was not at the time).
  S. (old 663-665)

## The game's own bugs, to fix in the port

Found while reading the code; the decompiled C keeps them as the game has them (it must give the same frames),
the port fixes them behind a setting that is on by default. The ones fixed are in `src/port_fixes.c`, each
with its setting and its scenario (`README.md`, "Changing the decompilation").

None is agreed on and waiting. These have not been decided ("To decide", 10):
- `vcSceneObjectInsertHitBounds`: with a radius under a ten-thousandth it moves the entry to a centre it
  never worked out, whatever its stack held. Still recompiled, since C cannot hold the same. (old 434-439)
- The two oddities of the sounds in `tools/assets/README.md`, "Found on the way, for the port": eight
  effects recorded at 44,100 Hz and played at 48,000, and a silence in stereo played as mono.

Found in round 2, and not decided either. All are in the decompiled C; what else shows them is told in each:
- **The sticks' own buttons are never "just pressed"**: `vcPadUpdate` (0x00111410) takes them through the axes'
  loop (six controls, 0x0011155D) but gives only the four axes their centre, 0x80. Let go, they are -1, and
  `pressed_left_thumb` and `pressed_right_thumb` look for a byte of 0x80 before. Seen in the machine code, and
  the -1 in the game (`tools/check_pads.py`, `script_buttons`).
- **With one player, the shots of the units no player controls count as player 2's**: `WeaponFire` compares their
  controller, 0, with `Players[1]`, 0 too. Seen in the recorded state: 65 in mission1.
- **A walker made leaning is skewed as it first turns**: `OrientationBuildFromDirectionAndAngle` makes its side
  from (0, 1, 0) and the forward, and nothing makes that one long. In goodbye_graystone, a PodStandardWarrior
  has a side of 0.871 in pictures 2229 to 2400. **The original on xemu has the same one**, with the same
  lengths, at the same times, so it is not the port's. Not seen on a console.
- **Three fields of the sniper's recoil start with what was there before**: nothing sets them as its view
  starts. They start at 0 in `combat_battloid`, the only scenario with it: no effect was seen.
- **The versus setup's menu can use values that nothing sets** (read in both codes, not seen in play).
  Called again before its step's 0x18 has gone by, `VersusSetupScreenReadPad` goes on with up and down
  as its stack has them (0 in the C) and the screen's address for left and right, so it asks for the cursor's
  sound and hands them all to the row's handler. Whether the game ever calls it that soon is not known.
- A voice cut to 0.1 s is a lead, not one of these yet ("Faults that no scenario sees").

## Dead hypotheses

- **"The game links D3DX8 or XGraphics"** (they leave no version in the XBE header). Matched against
  the XDK's `d3dx8.lib` (2,622 functions) and `xgraphics.lib` (3,096): none by bytes, none 85 % alike by
  instructions anywhere in `.text`. The engine does its own maths and texture work.
- **"Some of the game is C++"** (Sebas asked: C++ or C#). The XBE links no C++ runtime (no LIBCPMT), and
  the game's code has no `operator new`/`delete`, no C++ exception handling, no `type_info`, no
  `_purecall`; its objects are handles with tables of functions, C-style. Only Microsoft's D3D8 and
  DirectSound are C++. The decompilation is in C.
- **"Robotech: Invasion (Xbox, 2004, Vicious Cycle's next game) shares the engine's code and names
  some of it"** (27-10-2026, the USA disc). Its XBE is a retail build (XDK 5849, built 17-08-2004) with
  no symbols, no RTTI, no assert or source-file strings but Havok's, and not even the engine's class
  names (`vcTexture`, `vcSound`: one string with `vc` in it). The two XBEs share 224 strings, nearly
  all the C runtime's and XAPI's. Matched function by function (xboxrecomp's disassembly of both, each
  function's instructions with the image's addresses and the calls' targets masked, then the mnemonics
  alone, then the callees of the pairs): 223 pairs of Battlecry's 5,500 functions in `.text` and
  Invasion's 10,881, 221 of them the C runtime's and XAPI's and 2 of the game's; by each function's set
  of distinctive constants and floats, for the same source built by another compiler: 32, all the
  runtime's. Invasion's engine is another one (Havok, files by hashed names, Xbox Live); nothing in it
  names Battlecry's code.

- **"The logos and the intro do not skip because the pad does not reach the game."** Measured: the pad
  is enumerated and every scripted press is delivered; the movies play whole. They are not skippable.
- **"The menu's text draws as rectangles because its texture is sampled wrong."** The trace showed
  swizzled textures with normalised coordinates; the cause was the simple render states (blending, alpha
  test), which the pure-device build never stores in its array.
- **"The mission's opening scene waits for a sound to finish."** Traced every buffer's status: none stays
  playing; the scene is drawn and moves under a fade quad that stays at 98 %.
- **"The mission voice `079.WAV.vo` stops after 656 ms"** (measured on the emulated APU). Natively it
  streams through the game's 73,728-byte ring (read, a play region, `Play` looping, the game refilling it
  behind the play cursor) from frame 1081 to 1260 of the mission scenario, where the script's A skips
  the briefing and the game stops it.
- **"With native sound the menu ignores the pad until the title music's first section ends"** (it took
  the A of frame 360 on the emulated APU and not natively). An A at frame 600, after the section ended at
  501, was ignored too: the pad was not reaching the game. Without the XDK's DirectSound taking 7.7 MB of
  contiguous memory first, the USB's HCCA came
  back at physical 0x00082000, inside the XBE's image, and xboxrecomp's USB model read the game's code
  for it. `src/main.c` keeps the image's pages out of the contiguous arena, as the console's kernel
  does.
- **"The menu's Valkyrie is skinned by the fixed pipeline's vertex blending."** `VERTEXBLEND` is 0 for
  all its draws: each part's matrix goes to a vertex program, in c0-c3.
- **"The layer combines the world matrix wrongly"** (the Valkyrie's parts floated apart while the
  terrain, drawn with an identity world, was right). The layer multiplies world, view and projection in
  the right order; the parts had no world matrix of their own: the bridge drew vertex-program draws
  through the fixed pipeline, with the last `SetTransform`.
