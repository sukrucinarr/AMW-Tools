# The game's assets as editable files

`tools/assets/` reads the game's own files (`game/Media/`) and writes every asset to `assets/` in a
format common tools open: PNG, WAV, glTF and text. `assets/` is the game's content: git ignores it.

```
py -3 tools/assets/extract.py
```

```
py -3 tools/assets/extract.py --check
```

The first runs every extractor (80 s); the second builds the game's bytes again from `assets/` alone
and compares them with the game's files (3 minutes). Python 3.14 with numpy; no other package.

## What is extracted (29-11-2026)

| Extractor | From | To | Check |
|---|---|---|---|
| `strings.py` | main.pak's vcStringManager | `text/strings.txt`: 2,049 texts by number and name | the record, identical |
| `textures.py` | 7,917 vcTexture records | `textures/`: 1,110 textures as RGBA PNG (level 0, and the other levels in a `.mips.png`), 141 animations as lists of frames, `textures.txt` | 1,639 records identical byte for byte, 6,278 by their pixels |
| `meshes.py` | 8,596 vcMesh records | `meshes/`: 1,408 glTF 2.0 files | 8,596 identical |
| `models.py` | vcMultiSub, vcMotionFiles, vcObject, vcMultiSubObject, vcSceneExport, vcTerrain: 10,979 records | `models/`: a model's nodes, places and hit boxes, a motion's keys, a terrain's heights and texture numbers as two grey PNG, as text | 10,979 identical |
| `scene.py` | vcMaterial, vcLight, vcSpline, vcSplineObject, vcParticleSystem, vcRefObject, vcSkybox, vcWater, vcSpaceScene, vcLineEffect, vcSkyScene, vcLensFlare, vcVolumeObject, vcSound: 9,594 records | `scene/<container>/<class>.txt` | 9,594 identical |
| `sounds.py` | 879 `.vo`, 28 `.moo`, 1,526 vcSnd, 59 vcSFXBank, 58 vcMusic | `voices/` 879 WAV, `music/` 153 WAV in 7 sets, `sounds/` 61 WAV and each level's list of names | every file and record identical |
| `levels.py` | the 59 `.lvl` | `levels/<level>.txt`: the level's settings and its 29,208 game objects, 404,860 fields, every one named | the 59 files identical |
| `ai.py` | `aidata.spt` | `ai/aidata.txt`: 34 rules, 27 states, 9 behaviours, 10 themes | the file identical |

`vc2.py` is what they share: the container (`VC2\x1a`, a record's header, how records are found), the
game's paths, and the index of a kind (`assets/<kind>/index.txt`: a line per record of the game's
files with the file it went to; a record whose name and bytes another has shares its file, which is
why 7,917 texture records are 1,110 textures). Each module's docstring has its format as verified:
every record of its class is read to the offset its header ends at.

## What the files are

- **Textures.** DXT1, DXT3, DXT5 and swizzled A8R8G8B8 and X8R8G8B8, decoded. The 32-bit ones build
  back to the same bytes. A DXT one is the decoded picture, and the same blocks cannot be promised from
  a picture: the check compresses the PNG and decodes it again, the same pixels; 92.4% of the blocks
  (2,536,213 of 2,746,041) come out as the game's. The mip levels are extracted, not made again: in the
  32-bit textures they are a 2x2 box filter exactly, in the DXT ones they are not (3 of 682).
- **Sounds.** Xbox ADPCM decoded as `src/sound_mixer.c` decodes it, to PCM 16-bit WAV. The check
  encodes them again and every block is the game's (7.2 million, none kept apart): the original encoder
  writes a block's first sample as its header, quantises 63 samples, leaves the 64th nibble 0 and
  carries the step index after 63. A file's first index is a number in the text beside it.
  A music set is 3 parts, each with 4 heads (played once, 10 s) and 4 chunks (the part's loop, entered
  at the chunk of the head's number); `music/levels.txt` has which level plays which set.
  A vcSFXBank holds no sound: the names of the level's effects.
- **Meshes.** One self-contained glTF each (the buffer inside it, in base64), a scene per level of
  detail, a primitive per material slot. What glTF has no place for is in `extras.vcMesh`: the
  collision triangles, the skin tables, the morph frames, the boxes. Three kinds: 7,645 plain, 447
  skinned (one or two bones a vertex), 504 with morph frames.
- **Text.** Blocks of `field = value`; a float is the shortest decimal that gives the same 32 bits. A
  record's header (its 16 bytes and its stamp, an export time nothing reads) is kept in the text, since
  it differs between copies of the same asset.

## What is left

- **The files are not built from `assets/` alone yet.** A check builds its own records; the engine
  objects inside another's record (a model's meshes, a level's vcPak) are taken from the game's file
  at their place. What is missing is the last step: a `.pak`, a `.lvl` and a `.txr` assembled from the
  assets of every kind, and the vcPak's own list (88 records: a count and its objects).
- **The game does not load `assets/`**: it reads its own files, as before.
- **Movies**: the 20 `.bik` (1 GB, Bink, 640x448, one stereo track) are not touched. An open format is
  a lossy recompression; not decided.
- **A mesh's materials are "slot N"**: the mesh has only how many; their names are in the vcMultiSub
  or vcObject that draws it. A skinned mesh's positions are in each bone's space and the skeleton is in
  the model: the glTF shows them in the first bone's (the exact tables are in `extras`). No glTF was
  opened in Blender or run through a validator; 4 meshes have NaN texture coordinates, kept as they are.
- **Fields nothing names yet** (`word_<offset>`): about 30 in vcParticleSystem, vcLight's, a few in
  vcMaterial, vcTerrain, vcObject and the motions; the texture's flags 0x10, 0x1000 and 0x10000.
- **Grouped by container, not by subject**: `assets/<kind>/<pak or level>/`, the first file that has
  the asset.
- **The data inside the XBE** (the voices' chatter tables, the default font's widths) is the
  decompilation's, not these tools'.
- `dsstdfx.bin` is the XDK's stock effects image, not the game's: nothing to extract.
- Pillow does not load on this Python 3.14 (its build is the free-threaded one), so the PNG are
  written and read by the modules themselves.

## Found on the way, for the port

- **185 effect records (8 sounds) say 44,100 Hz and the game plays them at 48,000**: it creates its 64
  voices at 48,000 and never sets a buffer's frequency, so they sound 8.8% higher and shorter. The
  original's behaviour; the WAV keeps the file's own rate.
- `5SecSilence.wav.vo` is stereo data the game plays as mono, twice as long (10.98 s).
