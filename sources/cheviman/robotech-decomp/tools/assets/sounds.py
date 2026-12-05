"""The game's sounds as plain 16-bit PCM WAV files, and back to the game's bytes.

    py -3.14 tools/assets/sounds.py            extract everything to assets/voices, assets/music, assets/sounds
    py -3.14 tools/assets/sounds.py --check    rebuild the game's bytes from the WAVs and the texts, and compare
    (a kind after either: voices, music, effects, banks)

Every sound of the game is Xbox ADPCM (IMA ADPCM, wFormatTag 0x69). A mono block is 36 bytes: the
predictor (s16, a sample), the step index (u8), a 0, and 64 nibbles, low one first. A stereo block is 72:
the two headers, left then right, and eight runs of 4 bytes left, 4 bytes right. A block is 64 frames: the
header's sample and 63 of the 64 nibbles, as src/sound_mixer.c decodes it.

What the encoder that made the game's files did, found on the bytes and what `--check` relies on:
    - the header's predictor is the block's first sample (of the source, not a decoded one);
    - the next 63 samples are the standard IMA quantiser's nibbles (sign, then step, step/2, step/4);
    - the 64th nibble, which nothing plays, is 0;
    - the header's step index is the one the previous block ended with, after its 63 nibbles; the first
      block's is whatever the encoder had, so it is kept in the text beside the WAV.
So a WAV re-encodes to the game's bytes. A block that would not is written in the text as an exception:
`index`, a header index that is not the carried one, or `block`, the block's own bytes.

The four kinds:

voices   Media/Sounds/XBOX/<name>.vo: mono, 44100 Hz, no header. assets/voices/<name>.wav, voices.txt.
         (5SecSilence.wav.vo has the size of a stereo music chunk; the game plays it as a voice, mono.)

music    Media/Sounds/XBOX/<set>_full_set.moo and <set>_full_set0..2.moo: stereo, 44100 Hz. The first is
         a header of 48 u32 (head_size[3 parts][4], head_offset[12] from 0xC0, stream_size[3][4],
         virtual_offset[12] from that file's size on, over the stream sizes) and the 12 heads; file <p>
         is part p's 4 chunks back to back, no header. The game plays head k of a part once, then loops
         the part's file from chunk k on. assets/music/<set>/part<p>_head<k>.wav, part<p>_chunk<k>.wav,
         assets/music/music.txt; assets/music/levels.txt is the vcMusic record (class 0x1B) of each
         level: only its name, the set, and an empty chunk of version 4.

effects  the vcSnd records (class 0x0F, version 1) of the .pak and .lvl files:
             u32 flags; chunk "VC \\x1a", 1, end; WAVEFORMATEX of 0x12 bytes (0x69, channels, rate,
             rate * block / 64, block, 4 bits, cbSize 2 with no bytes after it); u32 size; data; 2 zeros
         assets/sounds/<container>/<name>, sounds.txt (per WAV) and headers.txt (per record). The game
         plays them all at 48000 Hz; the WAV and the text keep the file's own rate.

banks    the vcSFXBank records (class 0x31, version 1), one per level. It holds no sound, only names:
             u32 count; u32 size (what the game allocates: the next multiple of 0x80); u32 bytes;
             u32 offset[count] of each name; the names, each with its 0 (`bytes` of them);
             chunk "VC \\x1a", 1, end; zeros to a multiple of 4
         assets/sounds/<container>/sfxbank.txt.
"""
import glob, hashlib, os, struct, sys, time, wave

import numpy as np

import vc2

STEP = np.array([
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80,
    88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598,
    658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
    3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289,
    16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767], dtype=np.int32)
MOVE = np.array([-1, -1, -1, -1, 2, 4, 6, 8] * 2)
HALF, QUARTER = STEP >> 1, STEP >> 2
# DELTA[index, nibble]: what the nibble adds to the predictor; NEXT[index, nibble]: the index after it.
_n = np.arange(16)
DELTA = ((STEP[:, None] >> 3) + STEP[:, None] * (_n >> 2 & 1) + HALF[:, None] * (_n >> 1 & 1) +
         QUARTER[:, None] * (_n & 1)) * np.where(_n & 8, -1, 1)
NEXT = np.clip(np.arange(89)[:, None] + MOVE[None, :], 0, 88)

CLASS_SND, CLASS_MUSIC, CLASS_BANK = 0x0F, 0x1B, 0x31
VOICE_RATE = MUSIC_RATE = 44100
GUESS = 24      # samples at a block's end the first guess of its last index is made from


# ---- the codec, over the blocks of one channel at once: (n, 36) bytes <-> (n, 64) samples ----------

def decode(blocks):
    """The blocks' samples (n, 64) and the step index each block ends with, after its 63 nibbles."""
    n = len(blocks)
    pcm = np.empty((n, 64), np.int16)
    predictor = blocks[:, 0:2].copy().view("<i2")[:, 0].astype(np.int32)
    index = np.minimum(blocks[:, 2], 88).astype(np.intp)
    pcm[:, 0] = predictor
    for k in range(63):
        nibble = (blocks[:, 4 + (k >> 1)] >> ((k & 1) * 4)) & 15
        predictor = np.clip(predictor + DELTA[index, nibble], -32768, 32767)
        index = NEXT[index, nibble]
        pcm[:, k + 1] = predictor
    return pcm, index


def _quantise(pcm, index, first):
    """The nibbles (n, 63 - first) of the samples after `first`, the predictor being that sample, and
    the index at the end."""
    predictor = pcm[:, first].astype(np.int32)
    index = index.astype(np.intp)
    nibbles = np.empty((len(pcm), 63 - first), np.uint8)
    for k in range(first + 1, 64):
        step = STEP[index]
        d = pcm[:, k] - predictor
        nibble = (d < 0) * 8
        d = np.abs(d)
        m = d >= step
        nibble += m * 4
        d -= m * step
        half = HALF[index]
        m = d >= half
        nibble += m * 2
        d -= m * half
        nibble += d >= QUARTER[index]
        nibbles[:, k - first - 1] = nibble
        predictor = np.clip(predictor + DELTA[index, nibble], -32768, 32767)
        index = NEXT[index, nibble]
    return nibbles, index


def encode(pcm, index):
    """The blocks (n, 36) of the samples (n, 64), each with its header index given, and the index each
    ends with."""
    n = len(pcm)
    blocks = np.zeros((n, 36), np.uint8)
    blocks[:, 0:2] = pcm[:, 0].astype("<i2").reshape(n, 1).view(np.uint8)
    blocks[:, 2] = index
    nibbles, last = _quantise(pcm, np.minimum(index, 88), 0)
    blocks[:, 4:35] = nibbles[:, 0:62:2] | nibbles[:, 1:62:2] << 4
    blocks[:, 35] = nibbles[:, 62]
    return blocks, last


def encode_carried(pcm, pinned):
    """The blocks of one channel's samples, every header index carried from the block before, except
    the ones `pinned` {block: index} gives (block 0 always). The blocks are encoded all at once from a
    guess of each one's index (the last samples of the block before, quantised from index 0), then
    again the ones whose index turned out to be another, until none is. Returns (blocks, how many
    blocks were encoded again)."""
    n = len(pcm)
    if n == 0:
        return np.zeros((0, 36), np.uint8), 0
    start = np.zeros(n, np.intp)
    start[1:] = _quantise(pcm[:-1], start[:-1], 63 - GUESS)[1]
    fixed = np.zeros(n + 1, bool)
    for b, i in pinned.items():
        start[b], fixed[b] = i, True
    fixed[n] = True
    blocks = np.empty((n, 36), np.uint8)
    active, again = np.arange(n), -n
    while len(active):
        again += len(active)
        blocks[active], last = encode(pcm[active], start[active])
        after = active + 1
        free = ~fixed[after]
        after, last = after[free], last[free]
        changed = start[after] != last
        start[after[changed]] = last[changed]
        active = after[changed]
    return blocks, again


# ---- a stream: the ADPCM of one sound, 1 or 2 channels ----------------------------------------------

def split(data, channels):
    """A stream's bytes as (channels, n, 36) mono blocks, and the bytes after the last whole block."""
    size = 36 * channels
    n = len(data) // size
    b = np.frombuffer(data, np.uint8, n * size).reshape(n, size)
    if channels == 1:
        return b[None], data[n * size:]
    mono = np.empty((2, n, 36), np.uint8)
    runs = b[:, 8:].reshape(n, 8, 2, 4)
    for c in range(2):
        mono[c, :, :4] = b[:, 4 * c:4 * c + 4]
        mono[c, :, 4:] = runs[:, :, c, :].reshape(n, 32)
    return mono, data[n * size:]


def join(mono, tail=b""):
    """The stream's bytes from its mono blocks (channels, n, 36)."""
    if len(mono) == 1:
        return mono[0].tobytes() + tail
    n = mono.shape[1]
    b = np.empty((n, 72), np.uint8)
    runs = b[:, 8:].reshape(n, 8, 2, 4)
    for c in range(2):
        b[:, 4 * c:4 * c + 4] = mono[c, :, :4]
        runs[:, :, c, :] = mono[c, :, 4:].reshape(n, 8, 4)
    return b.tobytes() + tail


class Stats:
    """What the extraction or the check counts for one kind."""

    def __init__(self):
        self.blocks = self.index = self.raw = self.again = self.bytes = 0

    def line(self):
        return "%d mono blocks (%d bytes): %d header indexes not the carried one, %d blocks kept as bytes" % (
            self.blocks, self.bytes, self.index, self.raw)


def stream_decode(data, channels, stats):
    """A stream as (frames (n * 64, channels) int16, the lines that with the frames rebuild it):
    `index <channel> <i>` the first block's index, then the exceptions `index <block> <channel> <i>`,
    `block <block> <channel> <hex>` and `tail <hex>`."""
    mono, tail = split(data, channels)
    n = mono.shape[1]
    frames = np.empty((n * 64, channels), np.int16)
    start, exceptions = [], []
    for c in range(channels):
        blocks = mono[c]
        pcm, last = decode(blocks)
        frames[:, c] = pcm.reshape(-1)
        start.append(int(blocks[0, 2]) if n else 0)
        for b in np.nonzero(blocks[1:, 2] != last[:-1])[0] + 1:
            exceptions.append((int(b), 0, "index\t%d\t%d\t%d" % (b, c, blocks[b, 2])))
            stats.index += 1
        again = encode(pcm, blocks[:, 2])[0]
        for b in np.nonzero((again != blocks).any(1))[0]:
            exceptions.append((int(b), 1, "block\t%d\t%d\t%s" % (b, c, blocks[b].tobytes().hex())))
            stats.raw += 1
    stats.blocks += n * channels
    stats.bytes += len(data)
    lines = ["start\t" + "\t".join(str(i) for i in start)] + [e[2] for e in sorted(exceptions)]
    if tail:
        lines.append("tail\t" + tail.hex())
    return frames, lines


def stream_encode(frames, lines, stats):
    """The stream's bytes from its frames (n * 64, channels) and the lines stream_decode gave."""
    channels = frames.shape[1]
    n = len(frames) // 64
    pinned, raw, tail = [{} for c in range(channels)], [{} for c in range(channels)], b""
    for line in lines:
        f = line.split("\t")
        if f[0] == "start":
            for c in range(channels):
                pinned[c][0] = int(f[1 + c])
        elif f[0] == "index":
            pinned[int(f[2])][int(f[1])] = int(f[3])
        elif f[0] == "block":
            raw[int(f[2])][int(f[1])] = np.frombuffer(bytes.fromhex(f[3]), np.uint8)
        elif f[0] == "tail":
            tail = bytes.fromhex(f[1])
    mono = np.empty((channels, n, 36), np.uint8)
    for c in range(channels):
        # A block kept as bytes hands the next one the index its own nibbles end with.
        for b, block in raw[c].items():
            if b + 1 < n and b + 1 not in pinned[c]:
                pinned[c][b + 1] = int(decode(block[None])[1][0])
        pcm = np.ascontiguousarray(frames[:n * 64, c]).reshape(n, 64)
        mono[c], again = encode_carried(pcm, pinned[c])
        for b, block in raw[c].items():
            mono[c, b] = block
        stats.again += again
    stats.blocks += n * channels
    return join(mono, tail)


def wav_write(path, frames, rate):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(frames.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.astype("<i2").tobytes())


def wav_read(path):
    """(frames (n, channels) int16, rate)."""
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("%s: not 16-bit PCM" % path)
        frames = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels())
        return frames, w.getframerate()


def text_write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def text_read(path):
    """A text's lines without the comments (#) and the empty ones."""
    with open(path, encoding="utf-8") as f:
        return [line for line in f.read().split("\n") if line and not line.startswith("#")]


def entries(lines):
    """The lines of a text as [(fields of an entry's line, its stream lines)]: a stream's lines are the
    ones that start with a tab, under the entry they belong to."""
    out = []
    for line in lines:
        if line.startswith("\t"):
            out[-1][1].append(line[1:])
        else:
            out.append((line.split("\t"), []))
    return out


# ---- an engine object's record ----------------------------------------------------------------------

def record_header(d, r):
    """What of the record's header the text has to keep: the 16 bytes after the name, and the stamp."""
    if r.flags != 0 or d[r.payload - 12 - (-(r.at + 18 + len(r.name) + 1 + 16) % 4):r.payload - 12].strip(b"\0"):
        raise ValueError("record at 0x%X: flags or bytes after the name this tool does not keep" % r.at)
    return r.words.hex(), r.stamp


def record_build(at, cls, name, words, stamp, version, payload):
    """A record's bytes at offset `at` of its file. `payload(start)`: the bytes after the header, given
    the offset they start at (a chunk's end is an offset in the file)."""
    head = b"\x01\0\0\0\xff\xff\xff\xff" + struct.pack("<IIH", cls, 0, len(name) + 1) + \
        name.encode("ascii") + b"\0" + bytes.fromhex(words)
    head += b"\0" * (-(at + len(head)) % 4)
    start = at + len(head) + 12
    body = payload(start)
    return head + struct.pack("<III", int(stamp), version, start + len(body)) + body


class Game:
    """The game's VC2 files, read when asked for."""

    def __init__(self):
        self.paths, self.data = dict(vc2.game_files()), {}

    def __getitem__(self, container):
        if container not in self.data:
            if len(self.data) > 4:
                self.data.clear()
            with open(self.paths[container], "rb") as f:
                self.data[container] = f.read()
        return self.data[container]


class Check:
    """The comparisons of a kind: how many, and the first ones that fail."""

    def __init__(self, kind):
        self.kind, self.same, self.bytes, self.failed = kind, 0, 0, []

    def compare(self, what, built, original):
        if built == original:
            self.same += 1
            self.bytes += len(original)
        else:
            self.failed.append(what)
            if len(self.failed) <= 10:
                print("  DIFFERENT: %s (%d bytes built, %d in the game)" % (what, len(built), len(original)))

    def result(self, stats):
        print("%s: %d of %d byte-identical (%d bytes); %d mono blocks re-encoded, %d of them a second time" % (
            self.kind, self.same, self.same + len(self.failed), self.bytes, stats.blocks, stats.again))
        return not self.failed


# ---- voices -----------------------------------------------------------------------------------------

VOICES = os.path.join(vc2.ASSETS, "voices")


def voices_extract():
    stats, lines = Stats(), [
        "# The game's voices: Media/Sounds/XBOX/<wav>.vo, Xbox ADPCM, mono, 44100 Hz, no header.",
        "# <wav>\t<samples>, then what rebuilds the .vo with the WAV: the first block's step index and",
        "# the blocks that do not re-encode (tools/assets/sounds.py).",
        "# 5SecSilence.wav.vo has the size of a stereo music chunk; the game plays it as a voice, mono."]
    files = sorted(glob.glob(os.path.join(vc2.SOUNDS, "*.vo")))
    for path in files:
        name = os.path.basename(path)[:-3]
        with open(path, "rb") as f:
            frames, stream = stream_decode(f.read(), 1, stats)
        wav_write(os.path.join(VOICES, name + ("" if name.lower().endswith(".wav") else ".wav")), frames,
                  VOICE_RATE)
        lines.append("%s\t%d" % (name, len(frames)))
        lines += ["\t" + s for s in stream]
    text_write(os.path.join(VOICES, "voices.txt"), lines)
    print("voices: %d files, %d WAVs; %s" % (len(files), len(files), stats.line()))
    return stats


def voices_check():
    check, stats = Check("voices"), Stats()
    for (name, samples), stream in entries(text_read(os.path.join(VOICES, "voices.txt"))):
        frames, rate = wav_read(os.path.join(VOICES, name + ("" if name.lower().endswith(".wav") else ".wav")))
        with open(os.path.join(vc2.SOUNDS, name + ".vo"), "rb") as f:
            check.compare(name + ".vo", stream_encode(frames, stream, stats), f.read())
    return check.result(stats)


# ---- music ------------------------------------------------------------------------------------------

MUSIC = os.path.join(vc2.ASSETS, "music")


def music_sets():
    return sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(vc2.SOUNDS, "*_full_set.moo")))


def music_extract(game):
    stats, written, shared = Stats(), 0, 0
    lines = [
        "# The game's music: Media/Sounds/XBOX/<set>.moo and <set>0.moo, <set>1.moo, <set>2.moo.",
        "# Xbox ADPCM, stereo, 44100 Hz. A set is 3 parts of 4 chunks, and a head for each chunk.",
        "# <set>.moo: 48 u32 (head sizes, head offsets, chunk sizes, chunk offsets counted from this",
        "# file's end on) and the 12 heads. <set><part>.moo: the part's 4 chunks, no header.",
        "# The game plays head k of a part once, then loops the part's file from chunk k on.",
        "#",
        "# set\t<set>",
        "# head|chunk\t<part>\t<k>\t<wav in assets/music/<set>/>\t<samples>",
        "# then what rebuilds the bytes with the WAV: each channel's first step index and the blocks",
        "# that do not re-encode (tools/assets/sounds.py). A sound whose bytes an earlier one of the",
        "# set has is not written again: its line names the earlier WAV and says `shared`."]
    sets = music_sets()
    for name in sets:
        with open(os.path.join(vc2.SOUNDS, name + ".moo"), "rb") as f:
            d = f.read()
        w = struct.unpack_from("<48I", d)
        head_size, head_offset, stream_size, virtual = w[0:12], w[12:24], w[24:36], w[36:48]
        sounds, p = [], 0xC0
        for i in range(12):
            if head_offset[i] != p:
                raise ValueError("%s: head %d is not where the sizes put it" % (name, i))
            sounds.append(("head", i // 4, i % 4, d[p:p + head_size[i]]))
            p += head_size[i]
        if p != len(d):
            raise ValueError("%s: bytes after the heads" % name)
        for i in range(12):
            if virtual[i] != p:
                raise ValueError("%s: chunk %d's offset is not the sum of the sizes" % (name, i))
            p += stream_size[i]
        for part in range(3):
            with open(os.path.join(vc2.SOUNDS, "%s%d.moo" % (name, part)), "rb") as f:
                s = f.read()
            if len(s) != sum(stream_size[part * 4:part * 4 + 4]):
                raise ValueError("%s%d.moo: its size is not its 4 chunks'" % (name, part))
            p = 0
            for k in range(4):
                sounds.append(("chunk", part, k, s[p:p + stream_size[part * 4 + k]]))
                p += stream_size[part * 4 + k]
        lines += ["", "set\t%s" % name,
                  "# %s.moo %d bytes; parts %s bytes" % (name, len(d), ", ".join(
                      str(sum(stream_size[q * 4:q * 4 + 4])) for q in range(3)))]
        by_bytes = {}
        for what, part, k, data in sorted(sounds, key=lambda s: (s[1], s[0] != "head", s[2])):
            wav = "part%d_%s%d.wav" % (part, what, k)
            key = hashlib.sha1(data).digest()
            seconds = len(data) // 72 * 64 / MUSIC_RATE
            if key in by_bytes:
                shared += 1
                lines.append("%s\t%d\t%d\t%s\t%d\tshared" % (what, part, k, by_bytes[key], len(data) // 72 * 64))
                lines.append("# %.2f s, the same bytes as %s" % (seconds, by_bytes[key]))
                continue
            by_bytes[key] = wav
            frames, stream = stream_decode(data, 2, stats)
            wav_write(os.path.join(MUSIC, name, wav), frames, MUSIC_RATE)
            written += 1
            lines.append("%s\t%d\t%d\t%s\t%d" % (what, part, k, wav, len(frames)))
            lines.append("# %.2f s" % seconds)
            lines += ["\t" + s for s in stream]
    text_write(os.path.join(MUSIC, "music.txt"), lines)

    lines = ["# The vcMusic record (class 0x1B, version 1) of each level: its name is the music set the",
             "# level plays (Media/Sounds/XBOX/<set>.moo); the record holds nothing else, only an empty",
             "# chunk of version 4. <file>\t<offset>\t<set>\t<16 bytes after the name>\t<stamp>"]
    count = 0
    for container in game.paths:
        d = game[container]
        for r in vc2.records(d, cls=CLASS_MUSIC):
            version, start, end = vc2.chunk(d, r.payload)
            if (r.version, version, start, end) != (1, 4, r.end, r.end):
                raise ValueError("%s: a vcMusic record that is not an empty chunk of version 4" % container)
            lines.append("%s\t0x%X\t%s\t%s\t%d" % ((container, r.at, r.name) + record_header(d, r)))
            count += 1
    text_write(os.path.join(MUSIC, "levels.txt"), lines)
    print("music: %d sets, %d files, %d sounds: %d WAVs, %d shared; %s; %d vcMusic records" % (
        len(sets), len(sets) * 4, len(sets) * 24, written, shared, stats.line(), count))
    return stats


def music_check(game):
    check, stats = Check("music"), Stats()
    sets, name = {}, None
    for fields, stream in entries(text_read(os.path.join(MUSIC, "music.txt"))):
        if fields[0] == "set":
            name = fields[1]
            sets[name] = {}
        else:
            sets[name][(fields[0], int(fields[1]), int(fields[2]))] = (fields[3], stream)
    for name, sounds in sets.items():
        built = {}
        for key, (wav, stream) in sounds.items():
            if wav not in built:
                frames, rate = wav_read(os.path.join(MUSIC, name, wav))
                built[wav] = stream_encode(frames, stream, stats)
        heads = [built[sounds[("head", i // 4, i % 4)][0]] for i in range(12)]
        chunks = [built[sounds[("chunk", i // 4, i % 4)][0]] for i in range(12)]
        words = [len(h) for h in heads]
        words += [0xC0 + sum(words[:i]) for i in range(12)]
        end = 0xC0 + sum(words[:12])
        words += [len(c) for c in chunks]
        words += [end + sum(words[24:24 + i]) for i in range(12)]
        files = {name + ".moo": struct.pack("<48I", *words) + b"".join(heads)}
        for part in range(3):
            files["%s%d.moo" % (name, part)] = b"".join(chunks[part * 4:part * 4 + 4])
        for file, data in files.items():
            with open(os.path.join(vc2.SOUNDS, file), "rb") as f:
                check.compare(file, data, f.read())
    for (container, at, name, words, stamp), none in entries(text_read(os.path.join(MUSIC, "levels.txt"))):
        at = int(at, 16)
        built = record_build(at, CLASS_MUSIC, name, words, stamp, 1,
                             lambda start: b"VC \x1a" + struct.pack("<II", 4, start + 12))
        check.compare("%s vcMusic" % container, built, game[container][at:at + len(built)])
    return check.result(stats)


# ---- effects ----------------------------------------------------------------------------------------

EFFECTS = os.path.join(vc2.ASSETS, "sounds")


def effect_payload(flags, channels, rate, data):
    """What vcSnd's Load reads, as a function of the offset it starts at."""
    block = 36 * channels
    body = struct.pack("<HHIIHHHI", 0x69, channels, rate, rate * block // 64, block, 4, 2, len(data)) + data
    body += b"\0" * (2 + -len(data) % 4)
    return lambda start: struct.pack("<I4sII", flags, b"VC \x1a", 1, start + 16 + len(body)) + body


def effects_extract(game):
    stats, index, records, names = Stats(), vc2.Index("sounds"), 0, set()
    lines = [
        "# The game's sound effects: the vcSnd records (class 0x0F, version 1) of the .pak and .lvl",
        "# files, Xbox ADPCM. <wav in assets/sounds/>\t<flags>\t<channels>\t<rate>\t<samples>, then",
        "# what rebuilds the record's data with the WAV: each channel's first step index and the",
        "# blocks that do not re-encode (tools/assets/sounds.py). The rate is the file's own: the game",
        "# plays every effect at 48000 Hz. index.txt: which record of the game each WAV is;",
        "# headers.txt: each record's header."]
    headers = ["# The header of each vcSnd record: <file>\t<offset>\t<16 bytes after the name>\t<stamp>"]
    for container in game.paths:
        d = game[container]
        for r in vc2.records(d, cls=CLASS_SND):
            flags, = struct.unpack_from("<I", d, r.payload)
            version, p, end = vc2.chunk(d, r.payload + 4)
            tag, channels, rate, average, block, bits, extra, size = struct.unpack_from("<HHIIHHHI", d, p)
            data = d[p + 22:p + 22 + size]
            raw = struct.pack("<III", flags, channels, rate) + data
            if r.version != 1 or effect_payload(flags, channels, rate, data)(r.payload) != d[r.payload:r.end]:
                raise ValueError("%s 0x%X %s: not the vcSnd record this tool knows" % (container, r.at, r.name))
            rel, new = index.place(container, r, raw, "" if r.name.lower().endswith(".wav") else ".wav")
            headers.append("%s\t0x%X\t%s\t%d" % ((container, r.at) + record_header(d, r)))
            records += 1
            names.add(r.name)
            if new:
                frames, stream = stream_decode(data, channels, stats)
                wav_write(index.path(rel), frames, rate)
                lines.append("%s\t%d\t%d\t%d\t%d" % (rel, flags, channels, rate, len(frames)))
                lines += ["\t" + s for s in stream]
    index.save()
    text_write(os.path.join(EFFECTS, "sounds.txt"), lines)
    text_write(os.path.join(EFFECTS, "headers.txt"), headers)
    wavs = len(index.by_content)
    print("effects: %d records, %d names: %d WAVs, %d shared; %s" % (
        records, len(names), wavs, records - wavs, stats.line()))
    return stats


def effects_check(game):
    check, stats, built = Check("effects"), Stats(), {}
    for (rel, flags, channels, rate, samples), stream in entries(text_read(os.path.join(EFFECTS, "sounds.txt"))):
        frames, wav_rate = wav_read(os.path.join(EFFECTS, *rel.split("/")))
        if (frames.shape[1], wav_rate) != (int(channels), int(rate)):
            raise ValueError("%s: its channels or rate are not the text's" % rel)
        built[rel] = (int(flags), int(channels), int(rate), stream_encode(frames, stream, stats))
    headers = {(c, int(at, 16)): (words, stamp)
               for (c, at, words, stamp), none in entries(text_read(os.path.join(EFFECTS, "headers.txt")))}
    for container, at, name, rel in vc2.Index.load("sounds"):
        words, stamp = headers[(container, at)]
        record = record_build(at, CLASS_SND, name, words, stamp, 1, effect_payload(*built[rel]))
        check.compare("%s 0x%X %s" % (container, at, name), record, game[container][at:at + len(record)])
    return check.result(stats)


# ---- the sound banks --------------------------------------------------------------------------------

def bank_payload(size, names):
    strings = b"".join(n.encode("ascii") + b"\0" for n in names)
    offsets = [sum(len(n) + 1 for n in names[:i]) for i in range(len(names))]
    body = struct.pack("<III%dI" % len(names), len(names), size, len(strings), *offsets) + strings
    pad = -(len(body) + 12) % 4
    return lambda start: body + b"VC \x1a" + struct.pack("<II", 1, start + len(body) + 12 + pad) + b"\0" * pad


def banks_extract(game):
    count, names_total, seen = 0, 0, set()
    for container in game.paths:
        d = game[container]
        for r in vc2.records(d, cls=CLASS_BANK):
            n, size, used = struct.unpack_from("<III", d, r.payload)
            strings = d[r.payload + 12 + 4 * n:r.payload + 12 + 4 * n + used]
            names = [s.decode("ascii") for s in strings.split(b"\0")[:-1]]
            if r.version != 1 or bank_payload(size, names)(r.payload) != d[r.payload:r.end] or \
                    size != (used + 0x7F & ~0x7F):
                raise ValueError("%s 0x%X: not the vcSFXBank record this tool knows" % (container, r.at))
            lines = ["# The level's vcSFXBank record (class 0x31): the names of the sounds it uses, in the",
                     "# bank's order. In the game's file each name has its offset in the block of names",
                     "# (the number before it here; the text is rebuilt from the names alone).",
                     "# record\t<file>\t<offset>\t<name>\t<16 bytes after the name>\t<stamp>",
                     "# size\t<bytes the game allocates for the names: the next multiple of 0x80>",
                     "record\t%s\t0x%X\t%s\t%s\t%d" % ((container, r.at, r.name) + record_header(d, r)),
                     "size\t%d" % size]
            p = 0
            for name in names:
                lines.append("%d\t%s" % (p, name))
                p += len(name) + 1
            path = os.path.join(EFFECTS, container.split("/")[-1], "sfxbank.txt")
            if container in seen:
                raise ValueError("%s: two vcSFXBank records" % container)
            seen.add(container)
            text_write(path, lines)
            count += 1
            names_total += len(names)
    print("banks: %d vcSFXBank records, %d names in all, no sound data: %d texts" % (count, names_total, count))


def banks_check(game):
    check = Check("banks")
    for path in sorted(glob.glob(os.path.join(EFFECTS, "*", "sfxbank.txt"))):
        lines = [line.split("\t") for line in text_read(path)]
        (kind, container, at, name, words, stamp), size = lines[0], int(lines[1][1])
        at = int(at, 16)
        built = record_build(at, CLASS_BANK, name, words, stamp, 1, bank_payload(size, [f[1] for f in lines[2:]]))
        check.compare("%s vcSFXBank" % container, built, game[container][at:at + len(built)])
    return check.result(Stats())


if __name__ == "__main__":
    args = sys.argv[1:]
    checking = "--check" in args
    kinds = [a for a in args if not a.startswith("--")] or ["voices", "music", "effects", "banks"]
    game, ok = Game(), True
    for kind in kinds:
        t = time.time()
        if checking:
            ok &= {"voices": voices_check, "music": lambda: music_check(game),
                   "effects": lambda: effects_check(game), "banks": lambda: banks_check(game)}[kind]()
        else:
            stats = {"voices": voices_extract, "music": lambda: music_extract(game),
                     "effects": lambda: effects_extract(game), "banks": lambda: banks_extract(game)}[kind]()
            if stats and (stats.index + stats.raw) * 50 > stats.blocks:
                print("  MORE THAN 2% OF THE BLOCKS ARE EXCEPTIONS: the encoder is not the one this tool takes")
                ok = False
        print("  %.0f s" % (time.time() - t))
    if checking:
        print("check: " + ("everything byte-identical" if ok else "DIFFERENCES"))
    sys.exit(0 if ok else 1)
