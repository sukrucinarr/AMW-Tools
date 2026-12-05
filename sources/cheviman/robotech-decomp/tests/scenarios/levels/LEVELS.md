# Which scenario covers each level

The game's 57 levels, from its own tables: 46 of the story, 3 of the training and 8 versus arenas. The
executable's Levels has 75 rows; the other 18 are hidden in the menu (their flag 4) and none has a level
file of its own on the disc: four name m501 or m502, which are not there, three none, three `cmdline`,
`filler` and `demo`, and eight, after each arena, m101.
A level's scenario here loads it and starts its play, for some seconds: none of them plays a mission. Its
reference is the port's own and says that nothing changed, not that it is as the original. The ones of
`tests/scenarios/` are from before, and are the default run's; run one of these by its name
(`py -3.14 tools/scenario.py levels/m102`). Two more, after the table, lose a mission.

In the menu: the chapter (R goes on to the next), the presses to its picture, and X for the second of a
picture's two missions. With the code WEWILLWIN every story level can be chosen from the start; without
it, "Opens after" has to be won first. The second missions need no more than that: none of them has to be
reached by playing the first one through.

| | Level | Title | In the menu | Opens after | Scenario |
|---|---|---|---|---|---|
| 0 | m101 | Boobytrap | chapter 1 | open | `mission1` |
| 1 | m102 | Countdown | chapter 1: X | m101 | `levels/m102` |
| 2 | m103 | Bursting Point | chapter 1: right | m102 | `levels/m103` |
| 4 | m104 | Force of Arms | chapter 1: left | the rest of its chapter | `force_of_arms` |
| 6 | m201 | Ambush Hills | chapter 2 | m104 | `ambush_hills` |
| 7 | m202 | Trouble in Graystone | chapter 2: X | m201 | `levels/m202` |
| 8 | m301 | Special Delivery | chapter 2: right | m104 | `levels/m301` |
| 9 | m302 | Destroids in Danger | chapter 2: right, X | m301 | `levels/m302` |
| 10 | m401 | Unwanted Guests | chapter 2: left | m104 | `levels/m401` |
| 11 | m402 | Dark Skies | chapter 2: left, X | m401 | `levels/m402` |
| 14 | m601 | Flood City | chapter 2: right, down | m302 and m402 | `levels/m601` |
| 15 | m602 | Knife's Edge | chapter 2: right, down, X | the rest of its chapter | `levels/m602` |
| 16 | m701 | Rebel Revenge | chapter 3 | m602 | `rebel_revenge` |
| 17 | m702 | Sabotage | chapter 3: X | m701 | `levels/m702` |
| 18 | m801 | Call to Arms | chapter 3: right | m602 | `levels/m801` |
| 19 | m802 | Power Struggle | chapter 3: right, X | m801 | `levels/m802` |
| 20 | m901 | Cat Scan | chapter 3: left | m702 | `levels/m901` |
| 21 | m902 | Trial By Fire | chapter 3: left, X | m901 | `levels/m902` |
| 22 | m1001 | Hostage Crisis | chapter 3: down | m702 | `levels/m1001` |
| 23 | m1002 | Daring Rescue | chapter 3: down, X | m1001 | `levels/m1002` |
| 24 | m1101 | Party Crashers | chapter 3: down, right | m802 | `levels/m1101` |
| 25 | m1102 | The Road to Ruin | chapter 3: down, right, X | m1101 | `levels/m1102` |
| 26 | m1201 | Deadly Storm | chapter 3: down, left | m902 and m1002 | `levels/m1201` |
| 27 | m1202 | Graveyard | chapter 3: down, left, X | m1201 | `levels/m1202` |
| 28 | m1301 | Little Mesa Massacre | chapter 3: up | m1002 and m1102 | `levels/m1301` |
| 29 | m1302 | The Enemy Within | chapter 3: up, X | the rest of its chapter | `levels/m1302` |
| 30 | m1401 | Goodbye Graystone | chapter 4 | m1302 | `goodbye_graystone` |
| 31 | m1402 | Narrow Escape | chapter 4: X | m1401 | `levels/m1402` |
| 32 | m1501 | Burning Bridges | chapter 4: right | m1302 | `levels/m1501` |
| 33 | m1502 | Double Agent | chapter 4: right, X | m1501 | `levels/m1502` |
| 34 | m1601 | Hidden Agenda | chapter 4: left | m1302 | `levels/m1601` |
| 35 | m1602 | Mutiny | chapter 4: left, X | m1601 | `levels/m1602` |
| 36 | m1701 | Backlash | chapter 4: down | m1402 | `levels/m1701` |
| 37 | m1702 | Lightning Strike | chapter 4: down, X | m1701 | `levels/m1702` |
| 38 | m1801 | None Shall Pass | chapter 4: down, right | m1502 | `levels/m1801` |
| 39 | m1802 | Vengeance | chapter 4: down, right, X | m1801 | `levels/m1802` |
| 40 | m1901 | Cat and Mouse | chapter 4: down, left | m1502 and m1602 | `levels/m1901` |
| 41 | m1902 | Stormy Friendship | chapter 4: down, left, X | m1901 | `levels/m1902` |
| 42 | m2001 | Defiance | chapter 4: up | m1702 and m1802 | `levels/m2001` |
| 43 | m2002 | Attrition | chapter 4: up, X | m2001 | `levels/m2002` |
| 44 | m2101 | Besieged | chapter 5 | m2002 | `besieged` |
| 45 | m2102 | Showdown | chapter 5: X | m2101 | `levels/m2102` |
| 46 | m2301 | No Escape | chapter 5: right | m2102 | `levels/m2301` |
| 47 | m2302 | Warpath | chapter 5: right, X | m2301 | `levels/m2302` |
| 48 | m2401 | Welcome to Zen City | chapter 5: left | m2302 | `levels/m2401` |
| 49 | m2402 | To the Death | chapter 5: left, X | the rest of its chapter | `levels/m2402` |
| 50 | tr01 | PRACTICE | Training | open | `training` |
| 52 | tr02 | PRACTICE | Training: right | open | `levels/tr02` |
| 54 | tr03 | PRACTICE | Training: left | open | `levels/tr03` |
| 59 | v1302 | TRAIN DEPOT | Versus Mode, with two pads | open | `levels/v1302` |
| 61 | v602 | FLOOD CITY | Versus Mode, with two pads: right | a rank of award 4 | `levels/v602` |
| 63 | v103 | BURSTING POINT | Versus Mode, with two pads: left | m1101 won, with award 17's count | `levels/v103` |
| 65 | v1202 | GRAVEYARD | Versus Mode, with two pads: down | m1202 won with the second Veritech choice | `levels/v1202` |
| 67 | v202 | GRAYSTONE | Versus Mode, with two pads: down, right | m2002 won | `levels/v202` |
| 69 | v1802 | FACTORY | Versus Mode, with two pads: down, left | awards 6, 7 and 8 at their top rank | `levels/v1802` |
| 71 | v1601 | DEBRIS FIELD | Versus Mode, with two pads: up | award 2 at its top rank | `levels/v1601` |
| 73 | v2402 | CITY IN SPACE | Versus Mode, with two pads: up, right | m1802 won, with award 12 at its top rank | `levels/v2402` |

With a reference: story 46 of 46, training 3 of 3, versus 8 of 8.
That is 57 of the 57. Each reference of this folder says in its first lines which executable it is from.

Those of m902, m1202 and v1202 are from a later build (a4d29324) than those of this folder's other 47 levels
(a967a3e7). It has the two entries of fmod's table that no function started at (`src/crt_math.c`). On a967a3e7,
of all the levels, only these three skipped one of them, 0x0014ABC8: 449, 419 and 1,018 times a run. None of
their runs on a4d29324, two each, skips a call. Between the two builds, 6 of m902's 41 frames change (dark
streaks go away on the left, and others, mostly rust-coloured, appear on the right), none of m1202's 41, and
2 of v1202's 46, three pixels in all. None of them was set against the original.

## A mission lost

Two more scenarios lose m301 (Special Delivery): nothing is pressed once its play starts, and one of the
two Sea Sergeants it has to protect is destroyed. Each takes one choice of the failure screen. They are no
level of their own, so neither the table nor its counts have them. Run each by its name too
(`py -3.14 tools/scenario.py levels/m301_lost_quit`). Each takes nearly three minutes, so neither is in the
default run. Their references are the port's own as well, of one frame in 60, with neither the state nor
the sound.

| Scenario | What it takes of the failure screen | Reference |
|---|---|---|
| `levels/m301_lost_restart` | RESTART MISSION: the same level is loaded again, and played for some seconds | 162 frames |
| `levels/m301_lost_quit` | QUIT: the game goes back to the Story Mode's choice of missions | 156 frames |
