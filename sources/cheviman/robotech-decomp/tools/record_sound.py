"""
Name:        record_sound.py
Description: reads the recording of a run's sound and compares it with another one: what the game asked of its
             sound, what each voice played and how loud each side of the mix was
Version:     0.1.0
Created:     30-11-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

    py -3.14 -B tools/record_sound.py RUN_A RUN_B       # two run folders
    py -3.14 -B tools/record_sound.py --show RUN        # what a run's recording has

It exits with 0 when the two are the same, 1 when they are apart and 2 when one cannot be read.

For tools/scenario.py: settings(), read(), compare(), save() and EXTENSION. It compares the port with the
port's own earlier results, so it says whether anything changed. **It does not say that the sound is the
original's**: that is another comparison, with xemu, which this does not make.

## What is recorded

ROBOTECH_RECORD_SOUND=<file> turns it on (src/sound_mixer.c, src/dsound_bridge.c); without it nothing is
kept or measured. The file is text, one thing a line, kept in memory and written once as the run ends. A run
that is cut off (a crash, the watchdog, its window closed) leaves none; one that leaves early through exit()
leaves what it had, whole but of fewer pictures, which read() refuses for a scenario (two folders compared by
hand go by the pictures they say). In it:

    robotech-sound 1 virtual RATE WINDOW PACKET FIRST   the first line: the version, the clock ("real" is
                        refused here), 48000, 800, 512 and the frame the mix starts at
    f FRAME CLOCK       before the first line of a frame. FRAME is how many pictures had been presented
                        (d3d11_FrameCount), which is the number of the one being made, as the dumps are
                        numbered: what comes after "f 60" was asked while f00060.bmp was being made, with
                        f00000 to f00059 shown. CLOCK is how far the sound's own clock is, in frames of the
                        mix, at the frame's first line
    <call> ...          the calls, in the order the game made them (CALLS, below)
    h SOUND PACKET FROM TO BLOCKS HASH WHY      what a voice has played (below)
    w WINDOW FRAMES PEAK PEAK SQUARES SQUARES ZEROS ZEROS   how loud the mix is (below)
    end FRAMES CLOCK TARGET MIXED CALLS PACKETS WINDOWS HASH    the last line: the pictures presented, the
                        frames of the mix the clock asks for by then, how far the game's calls had taken
                        it, how many were mixed (the larger of the two, or the recording is refused), how
                        many lines there are of each kind, and the FNV-1a of all that is before this line

"Frame" is a picture in f and end, and a moment of the mix (48,000 a second, two samples each) anywhere else.

**A sound's name** is its number: the buffers count from 1 in the order the game creates them, whichever of
the two entries it uses. 0 is a buffer the port does not know (none, or one released). No address is recorded. Its
format is in its "new" line, and its data in the hashes; a message gives all three.

**When the data is hashed**, which is FNV-1a of 64 bits, of the bytes as they are in the game's memory:
  - at each Play that starts a voice: the first packet, PACKET blocks or up to the play region's end, from
    where the voice starts. That is what names a sound. Not when the buffer is given its data, which the game
    may fill later, and not all of it, since what is past what is played may be anything;
  - **as the voice plays**, block by block, when it gets to each one: 64 frames, one ADPCM block a channel, or as
    many frames of PCM. "h" lines have them together, PACKET blocks at most (some 0.7 s at 44,100 Hz). It is
    the rule for streamed sound: the game refills a buffer that is playing with no call at all (it reads the
    file, or copies, straight into its memory), so the data is hashed when it is heard, whatever call came
    or did not. A sound that is played once and whole, shorter than a packet, has in its "h" its Play's hash;
  - at Unlock: the bytes written, which only Bink's movies do.
An "h" says why it ends: "on" a whole packet, with more to come, "ended" by itself, "stopped" by a call (a Stop,
other data, a Release), "moved" to another place or started again, "left" playing as the run ended. PACKET
counts them from 0 each time the voice starts. FROM is where its first block was got to; TO, where it was said.

**How loud.** Windows of 800 frames of the mix, a sixtieth of a second, from the mix's frame 0 and tied to
nothing else: window N is from 800 x N. They are measured on the samples (16 bits, after the mix is cut to them) before
they go to the device, whose gaps are not in them. Of each side, the left first: the largest sample, the sum of
the squares (the loudness is its root mean, so no rounding is recorded) and how many samples are exactly 0
(all of them is silence). The last one may be short. 800 is one picture's time, and what is in a window adds up (the
largest of the peaks, the sum of the rest), so longer ones can be made of these. Shorter ones would tell more
apart, but with the calls they do not fit: the windows of four runs (10,500 pictures) took 147 KB of references
at 800 frames, 285 KB at 400 and 553 KB at 200, and all eleven scenarios' references were to be under some 2 MB.

## The entries

The 29 the game and its Bink call, all of them recorded. "Answer" is what it is told back, where it may go by it.

    open            DirectSoundCreate                       how many times it has been opened
    new             DirectSoundCreateBuffer, IDirectSound_CreateSoundBuffer     answer, and the descriptor
    close           IDirectSound_Release                    answer: the count left
    effects         IDirectSound_DownloadEffectsImage       size, hash of the image, the place of its reverb
                    and crosstalk. The image is not run, so nothing of it is in the mix
    listener_at     IDirectSound_SetPosition                three floats, apply (0 now, 1 at the commit)
    listener_faces  IDirectSound_SetOrientation             the front and the top, six floats, apply
    commit          IDirectSound_CommitDeferredSettings
    light_hrtf      DirectSoundUseLightHRTF                 the HRTF is not done, so nothing of it is in the mix
    work            DirectSoundDoWork                       changes nothing but how far the mix is
    release         IDirectSoundBuffer_Release              answer: the count left; whether it was playing
    play            IDirectSoundBuffer_Play                 flags, where it starts, the region, the hash; "on"
                    when it was playing and goes on, "nothing" when there is nothing to play
    stop            IDirectSoundBuffer_Stop
    status          IDirectSoundBuffer_GetStatus            answer. The game frees a voice, ends a stream and goes
                    from a piece of music to the next by it
    position        IDirectSoundBuffer_GetCurrentPosition   answer: play and write ("-", no pointer for it). The
                    game refills its streams by the first; nothing of the game's reads the second, Bink's may
    seek            IDirectSoundBuffer_SetCurrentPosition
    data            IDirectSoundBuffer_SetBufferData        size, whose memory ("game", "own" DirectSound's,
                    "none"), answer, which the game goes by
    region          IDirectSoundBuffer_SetPlayRegion        start, length, answer
    lock, unlock    IDirectSoundBuffer_Lock, _Unlock        offset, size, flags, size of the first piece; sizes and
                    hashes of the pieces written
    volume          IDirectSoundBuffer_SetVolume            hundredths of a decibel
    headroom        IDirectSoundBuffer_SetHeadroom          hundredths of a decibel
    frequency       IDirectSoundBuffer_SetFrequency         Hz (the pitch); 0, as recorded
    bins            IDirectSoundBuffer_SetMixBins           each mixbin and its volume; "-", the defaults
    bin_volumes     IDirectSoundBuffer_SetMixBinVolumes_8   the same
    near, far       IDirectSoundBuffer_SetMinDistance, _SetMaxDistance      a float, apply
    at              IDirectSoundBuffer_SetPosition          three floats, apply
    reverb          IDirectSoundBuffer_SetI3DL2Source       its nine words, apply. Not heard either

The answer of every other one is whether the buffer is known, which number 0 says. A float is its 32 bits in
hexadecimal: what the game sent and nothing rounded; a message says its value too. Queries are recorded like
everything else, with their answers: each one of them also moves the sound's clock (src/sound_mixer.h), so
one more or one less is a difference in itself.

## What is compared, and what can go unseen

All of it, exactly, with no tolerance: the calls and their order in each frame, the sound's clock at each
frame, what each voice played and when, and every window. It holds only with the virtual clock
(ROBOTECH_VIRTUAL_CLOCK=1), with which only the game's thread mixes: at its sound calls, as each picture is
presented (mixer_Presented, which src/d3d11_bridge.c calls) and as the run ends. A second thread used to mix too,
and which came first could change how long a volume's ramp was (src/sound_mixer.c). Nothing is left out.
What compare() names first is the earliest, by the picture being made; of what can be one thing's cause and
its effect, the cause (the calls, then the sound's clock, then what is played, then how loud it is). A
packet or a window is a stretch, so what is apart in it may be anywhere in its pictures.

A window has only six numbers of 1,600 samples, so a fault that leaves all six as they were is not seen in
the windows: both or one side upside down, samples in another order within a window, a whole sound later or
earlier by less than a window inside silence at both ends (its "h" line has the frame, so that one is seen),
or a change of tone that keeps each window's sum of squares, peak and zeros to the last digit, which is
not to be expected by chance. The device itself, what it loses or plays late, and what is done to the
samples after the mix are not in any of it. Nor is what the port does not do: the HRTF, the reverb and the
DSP's effects.

## For a recording of the original's, on xemu (not made, and not tried)

The same lines, each with what the game gives and is given at the XDK's 29 entries. What depends on the time
there, since xemu's sound follows the host's clock: CLOCK in f, status's and position's answers (and with
them which frame a refill, an end of a piece or a freed voice comes in, and all the calls that follow from
it), FROM and TO in h, and the start of the windows. What should not, and only while the two games go the same
way: the calls that do not follow from those answers, their order and their values (a volume that fades or a
position is the game's own time and state, so it is the same only if those are), a sound's number, its
Play's hash, and the hashes and blocks of the packets of a sound left to play, by PACKET from its start. h's
bytes are the ones the voice gets to, which over there would have to be read from the game's memory just before
its play cursor gets to them. The windows would have to be matched by what is heard before they can be compared.
The first call that is not the same may be anyone's fault, the time's included. **Whether the two can be lined
up at all has not been tried**, so nothing here says they can, nor how near the port's sound is to the original's.
"""
import bisect
import collections
import lzma
import math
import os
import struct
import sys

EXTENSION = ".sound"            # a reference's, beside its scenario's .frames
RECORDING = "sound.txt"         # a run's, in its folder
VERSION = 1
RATE, WINDOW, PACKET = 48000, 800, 512
SIDES = ("left", "right")

# The console's counter and a picture's share of it, as src/clock_bridge.c has them
COUNTER_HZ = 733333333
FRAME_TICKS = COUNTER_HZ // 60

# A call's line: the entry, and its fields after the name, each with what it is:
#   s a sound's number   u a whole number   d one with a sign   x hexadecimal, as it is   v hundredths of a dB
#   f a float's bits     h a hash           t text
APPLY = ("apply", "u")
CALLS = {
    "open": ("DirectSoundCreate", [("times opened", "u")]),
    "new": ("CreateSoundBuffer", [
        ("number", "s"), ("answer", "x"), ("flags", "x"), ("size", "u"), ("input mixbin", "u"), ("format", "x"),
        ("channels", "u"), ("rate", "u"), ("bytes a second", "u"), ("block", "u"), ("bits", "u"), ("mixbins", "t")]),
    "close": ("IDirectSound_Release", [("count left", "u")]),
    "effects": ("DownloadEffectsImage", [
        ("size", "u"), ("image", "h"), ("reverb's place", "x"), ("crosstalk's place", "x")]),
    "listener_at": ("the listener's SetPosition", [("x", "f"), ("y", "f"), ("z", "f"), APPLY]),
    "listener_faces": ("the listener's SetOrientation", [
        ("front x", "f"), ("front y", "f"), ("front z", "f"), ("top x", "f"), ("top y", "f"), ("top z", "f"), APPLY]),
    "commit": ("CommitDeferredSettings", []),
    "light_hrtf": ("DirectSoundUseLightHRTF", []),
    "work": ("DirectSoundDoWork", []),
    "release": ("Release", [("sound", "s"), ("count left", "u"), ("state", "t")]),
    "play": ("Play", [
        ("sound", "s"), ("flags", "x"), ("start", "u"), ("region's start", "u"), ("region's length", "u"),
        ("data", "h")]),
    "stop": ("Stop", [("sound", "s")]),
    "status": ("GetStatus", [("sound", "s"), ("answer", "x")]),
    "position": ("GetCurrentPosition", [("sound", "s"), ("play cursor", "t"), ("write cursor", "t")]),
    "seek": ("SetCurrentPosition", [("sound", "s"), ("position", "u")]),
    "data": ("SetBufferData", [("sound", "s"), ("size", "u"), ("memory", "t"), ("answer", "x")]),
    "region": ("SetPlayRegion", [("sound", "s"), ("start", "u"), ("length", "u"), ("answer", "x")]),
    "lock": ("Lock", [("sound", "s"), ("offset", "u"), ("size", "u"), ("flags", "x"), ("first piece", "u")]),
    "unlock": ("Unlock", [
        ("sound", "s"), ("first piece's size", "u"), ("first piece", "h"), ("second piece's size", "u"),
        ("second piece", "h")]),
    "volume": ("SetVolume", [("sound", "s"), ("volume", "v")]),
    "headroom": ("SetHeadroom", [("sound", "s"), ("headroom", "v")]),
    "frequency": ("SetFrequency", [("sound", "s"), ("frequency", "u")]),
    "bins": ("SetMixBins", [("sound", "s"), ("mixbins", "t")]),
    "bin_volumes": ("SetMixBinVolumes", [("sound", "s"), ("mixbins", "t")]),
    "near": ("SetMinDistance", [("sound", "s"), ("distance", "f"), APPLY]),
    "far": ("SetMaxDistance", [("sound", "s"), ("distance", "f"), APPLY]),
    "at": ("SetPosition", [("sound", "s"), ("x", "f"), ("y", "f"), ("z", "f"), APPLY]),
    "reverb": ("SetI3DL2Source", [("sound", "s")] + [("word %d" % n, "x") for n in range(1, 10)] + [APPLY]),
}
# The same, when the call has less to say: by its name and how many fields it has
SHORT = {
    ("new", 2): [("number", "s"), ("answer", "x")],
    ("play", 3): [("sound", "s"), ("flags", "x"), ("what", "t")],
    ("reverb", 3): [("sound", "s"), ("words", "t"), APPLY],
}
TEXTS = {("play", "what"): ("on", "nothing"), ("release", "state"): ("playing", "stopped"),
         ("data", "memory"): ("game", "own", "none"), ("reverb", "words"): ("-",)}
DIGITS = {"f": (8,), "h": (16,)}
WHYS = ("on", "ended", "stopped", "moved", "left")

Heard = collections.namedtuple("Heard", "sound packet start end blocks hash why")
Window = collections.namedtuple("Window", "number frames peaks squares zeros")


class Recording:
    """A run's sound: 'calls', [(the picture, the line)]; 'clocks', {picture: the sound's clock at its first
    line}; 'heard' and 'windows'; 'first' and 'mixed', the frames of the mix it starts and ends at; 'target',
    how far the game's calls took it; and 'frames', the pictures presented."""

    def __init__(self):
        self.first = self.frames = self.target = self.mixed = 0
        self.calls, self.clocks, self.heard, self.windows = [], {}, [], []

    def text(self):
        """All of it as text: the same for the same recording, whatever order the packets were said in."""
        out = ["robotech-sound %d virtual %d %d %d %d" % (VERSION, RATE, WINDOW, PACKET, self.first)]
        at = 0
        for frame, clock in self.clocks.items():
            out.append("f %d %d" % (frame, clock))
            while at < len(self.calls) and self.calls[at][0] == frame:
                out.append(self.calls[at][1])
                at += 1
        out += ["h %d %d %d %d %d %s %s" % it for it in self.heard]
        out += ["w %d %d %d %d %d %d %d %d" % ((it.number, it.frames) + it.peaks + it.squares + it.zeros)
                for it in self.windows]
        out.append("end %d %d %d %d %d %d %d" % (
            self.frames, clock_of(self.frames), self.target, self.mixed, len(self.calls), len(self.heard),
            len(self.windows)))
        return "\n".join(out) + "\n"


def fnv(data):
    value = 0xCBF29CE484222325
    for byte in data:
        value = (value ^ byte) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return value


def clock_of(frames):
    """The frames of the mix that the virtual clock asks for once so many pictures are presented
    (clock_FramesTime, src/clock_bridge.c: the ticks are rounded down, so one short of 800 a picture)."""
    ticks = frames * FRAME_TICKS
    return ticks // COUNTER_HZ * RATE + ticks % COUNTER_HZ * RATE // COUNTER_HZ


def whole(text):
    if not (text.isascii() and text.isdigit()) or (len(text) > 1 and text[0] == "0"):
        raise ValueError("%r is not a number" % text)
    return int(text)


def fields_of(line):
    """A call's line as [(the field, what it is, its text)]; ValueError if it is not one."""
    name, *values = line.split(" ")
    if name not in CALLS:
        raise ValueError("no call is called %r" % name[:40])
    fields = CALLS[name][1]
    if len(values) != len(fields):
        fields = SHORT.get((name, len(values)))
        if fields is None:
            raise ValueError("%s with %d values" % (name, len(values)))
    out = []
    for (field, kind), value in zip(fields, values):
        if kind in "su":
            whole(value)
        elif kind in "dv":
            whole(value[1:] if value.startswith("-") and value != "-0" else value)
        elif kind in "xfh":
            if len(value) not in DIGITS.get(kind, range(1, 9)) or value.strip("0123456789ABCDEF"):
                raise ValueError("%s's %s is %r" % (name, field, value[:40]))
        elif not value or value not in TEXTS.get((name, field), (value,)):
            raise ValueError("%s's %s is %r" % (name, field, value[:40]))
        out.append((field, kind, value))
    return out


def parse(text):
    """The Recording of its lines, its "end" included (without its hash, which read() checks); ValueError
    if anything in it is not as it has to be."""
    record = Recording()
    if not text.endswith("\n"):
        raise ValueError("it is cut short: its last line does not end")
    lines = text[:-1].split("\n")
    head, last = lines[0].split(" "), lines[-1].split(" ")
    if head[:2] != ["robotech-sound", str(VERSION)] or len(head) != 7:
        raise ValueError("it is not a recording of version %d (%.60r)" % (VERSION, lines[0]))
    if head[2] != "virtual":
        raise ValueError("it was not made with the virtual clock")
    if head[3:6] != [str(RATE), str(WINDOW), str(PACKET)]:
        raise ValueError("its rate, window and packet are %s" % " ".join(head[3:6]))
    if len(lines) < 2 or last[0] != "end" or len(last) != 8:
        raise ValueError("it is cut short: it has no whole end line")
    record.first = whole(head[6])
    record.frames, clock, record.target, record.mixed, calls, packets, windows = map(whole, last[1:])
    frame, sounds, part = None, 0, 0
    for number, line in enumerate(lines[1:-1], 2):
        try:
            name, *values = line.split(" ")
            # (they come all in this order in a reference; in a run, its packets come among its calls)
            if name == "w":
                part = 1
                n, frames, *rest = map(whole, values)
                if len(rest) != 6:
                    raise ValueError("a window with %d values" % len(values))
                record.windows.append(Window(n, frames, tuple(rest[:2]), tuple(rest[2:4]), tuple(rest[4:])))
            elif part:
                raise ValueError("%r after the windows" % name[:40])
            elif name == "f":
                at, when = map(whole, values)
                if frame is not None and (at <= frame or when < record.clocks[frame]):
                    raise ValueError("picture %d, at %d, after picture %d, at %d" % (
                        at, when, frame, record.clocks[frame]))
                frame = at
                record.clocks[frame] = when
            elif name == "h":
                *numbers, value, why = values
                if len(numbers) != 5 or len(value) != 16 or value.strip("0123456789ABCDEF") or why not in WHYS:
                    raise ValueError("not a packet: %.80r" % line)
                record.heard.append(Heard(*map(whole, numbers), value, why))
            else:
                if frame is None:
                    raise ValueError("a call before any picture's line")
                fields = fields_of(line)
                if name == "new" and fields[0][2] != "0":
                    sounds += 1
                    if int(fields[0][2]) != sounds:
                        raise ValueError("sound %s is created, not %d" % (fields[0][2], sounds))
                elif fields and fields[0][1] == "s" and int(fields[0][2]) > sounds:
                    raise ValueError("sound %s, of %d" % (fields[0][2], sounds))
                record.calls.append((frame, line))
        except ValueError as error:
            raise ValueError("line %d: %s" % (number, error)) from None
    for what, told, found in (("calls", calls, len(record.calls)), ("packets", packets, len(record.heard)),
                              ("windows", windows, len(record.windows))):
        if told != found:
            raise ValueError("it says it has %d %s, and has %d" % (told, what, found))
    if clock != clock_of(record.frames):
        raise ValueError("its clock ends at %d, and %d pictures are %d" % (
            clock, record.frames, clock_of(record.frames)))
    if record.mixed != max(clock, record.target):
        raise ValueError("%d frames were mixed, of the %d the clock asks for" % (
            record.mixed, max(clock, record.target)))
    if frame != record.frames:
        raise ValueError("its lines end in picture %s, of %d" % (frame, record.frames))
    check_windows(record)
    for it in record.heard:
        if not (1 <= it.sound <= sounds and record.first <= it.start <= it.end <= record.mixed
                and it.blocks <= PACKET and (it.why != "on" or it.blocks == PACKET)):
            raise ValueError("a packet of sound %d, of %d blocks, from %d to %d" % (
                it.sound, it.blocks, it.start, it.end))
    record.heard.sort(key=lambda it: (it.start, it.sound, it.packet, it.end))
    return record


def check_windows(record):
    """ValueError unless the windows have all of the mix, in order, and numbers that can be."""
    at = record.first
    for it in record.windows:
        size = min((it.number + 1) * WINDOW, record.mixed) - at
        if it.number != at // WINDOW or size <= 0 or it.frames != size:
            raise ValueError("window %d has %d frames where the mix is at %d of %d" % (
                it.number, it.frames, at, record.mixed))
        for peak, squares, zeros in zip(it.peaks, it.squares, it.zeros):
            loud = it.frames - zeros
            if peak > 32768 or loud < 0 or (peak == 0) != (loud == 0) or not (
                    (peak * peak + loud - 1 if loud else 0) <= squares <= loud * peak * peak):
                raise ValueError("window %d cannot be: peak %d, squares %d, zeros %d of %d" % (
                    it.number, peak, squares, zeros, it.frames))
        at += it.frames
    if at != record.mixed:
        raise ValueError("the windows end at %d, of the %d frames mixed" % (at, record.mixed))


# ── What tools/scenario.py calls ──────────────────────────────────


def settings(out, sc):
    """The environment that turns the recording on for a run in folder 'out'. It needs the virtual clock too,
    which scenario.py sets. The path is whole, since the game runs in another folder than the caller may."""
    return {"ROBOTECH_RECORD_SOUND": os.path.join(os.path.abspath(out), RECORDING)}


def read(out, sc):
    """The Recording of the run in folder 'out' of a scenario, which has its "frames". ValueError if there is
    none, it is cut short or damaged, or does not have the whole run. With None for the scenario (two
    folders compared by hand), as many pictures as the recording says will do."""
    path = os.path.join(out, RECORDING)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as error:
        raise ValueError("no recording of the sound: %s" % error) from None
    try:
        at = data.rfind(b"\nend ") + 1
        line = data[at:].decode("ascii")
        if not at or not line.endswith("\n") or line.count("\n") != 1 or line.count(" ") != 8:
            raise ValueError("it is cut short: it has no whole end line")
        line, told = line[:-1].rsplit(" ", 1)
        if told != "%016X" % fnv(data[:at]):
            raise ValueError("it is damaged: its hash is not its lines'")
        record = parse(data[:at].decode("ascii") + line + "\n")
    except ValueError as error:     # (UnicodeDecodeError too)
        raise ValueError("the recording of the sound (%s): %s" % (path, error)) from None
    if sc is not None and record.frames != sc["frames"]:
        raise ValueError("the recording of the sound (%s) has %d pictures, not %d" % (
            path, record.frames, sc["frames"]))
    return record


def save(record, reference_path):
    """Writes a recording as the reference: its text() in XZ, with XZ's own check (CRC-64) and no date or
    name in it, so the same recording gives the same bytes (with the same version of Python's lzma; what
    compare() looks at is what they hold, so another version's bytes do as well)."""
    data = lzma.compress(record.text().encode("ascii"), format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64,
                         preset=9 | lzma.PRESET_EXTREME)
    with open(reference_path, "wb") as f:
        f.write(data)


def load_reference(path):
    """A reference's Recording; ValueError if it cannot be read whole."""
    try:
        with open(path, "rb") as f:
            return parse(lzma.decompress(f.read(), format=lzma.FORMAT_XZ).decode("ascii"))
    except (OSError, lzma.LZMAError, EOFError, ValueError) as error:
        raise ValueError("the sound's reference (%s) cannot be read: %s" % (path, error)) from None


def compare(record, reference_path):
    """None if the recording is as the reference, or what is apart first: the picture, the sound and the
    property, with both values. A reference that is missing or cannot be read is a difference too."""
    try:
        reference = load_reference(reference_path)
    except ValueError as error:
        return str(error)
    return difference(record, reference)


# ── What is apart ─────────────────────────────────────────────────


def number_text(kind, value):
    """A field's value for a message: as recorded and, where it is another thing, what it means."""
    if kind == "f":
        return "%r (%s)" % (struct.unpack(">f", bytes.fromhex(value))[0], value)
    if kind == "v":
        return "%s (%.2f dB)" % (value, int(value) / 100)
    return "0x" + value if kind == "x" else value


def decibels(squares, frames):
    return "%.2f dB" % (10 * math.log10(squares / frames / 32768 ** 2)) if squares else "silence"


def sound_name(record, sound, upto=None):
    """A sound by its number, its format and the data of its last Play, of the calls before 'upto'."""
    if not sound:
        return "no known sound"
    form, data = "", ""
    for _, line in record.calls[:upto]:
        if line.startswith("new %d " % sound):
            it = {field: value for field, _, value in fields_of(line)}
            form = "%s of %s bits, %s channel%s, %s Hz" % (
                {"0069": "ADPCM", "0001": "PCM"}.get(it["format"], "format " + it["format"]), it["bits"],
                it["channels"], "" if it["channels"] == "1" else "s", it["rate"])
        elif line.startswith("play %d " % sound) and len(line.split(" ")) == 7:
            data = line.rsplit(" ", 1)[1]
    return "sound %d (%s%s)" % (sound, form or "not created yet", ", data " + data if data else ", not played yet")


def sound_of(line):
    """The number of the sound a call is of, or None when it is of none."""
    fields = fields_of(line)
    return int(fields[0][2]) if fields and fields[0][1] == "s" else None


def call_text(record, index):
    line = record.calls[index][1]
    name = CALLS[line.split(" ")[0]][0]
    sound = sound_of(line)
    rest = ", ".join("%s %s" % (field, number_text(kind, value)) for field, kind, value in fields_of(line)
                     if kind != "s")
    of = "" if sound is None else " of " + sound_name(record, sound, index + 1)
    return name + of + (": " + rest if rest else "")


def same_again(a, b, i, j):
    """Whether the calls of a from i on and of b from j on go together for two calls, or to the end (a call
    has its picture here, so two in a row are no chance)."""
    ra, rb = a[i:i + 2], b[j:j + 2]
    return bool(ra or rb) and ra == rb


# Each of these four gives (the first and the last picture it can be of, what is apart) of what comes
# first, or None


def apart_calls(record, reference):
    a, b = record.calls, reference.calls
    if a == b:
        return None
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    changed = i < len(a) and i < len(b) and changed_call(record, reference, i)
    if changed and same_again(a, b, i + 1, i + 1):
        return a[i][0], a[i][0], changed
    for k in range(1, 400):
        if i + k <= len(b) and same_again(a, b, i, i + k):
            frame = b[i][0]
            text = "frame %d: the reference's %s is missing" % (frame, call_text(reference, i))
            return frame, frame, text + (" (and %d more after it)" % (k - 1) if k > 1 else "") + moved(a, b, i, b[i])
        if i + k <= len(a) and same_again(b, a, i, i + k):
            frame = a[i][0]
            text = "frame %d: %s is not in the reference" % (frame, call_text(record, i))
            return frame, frame, text + (" (nor %d more after it)" % (k - 1) if k > 1 else "")
    if i == len(a) or i == len(b):
        frame = (b if i == len(a) else a)[i][0]
        who, has = (reference, "missing") if i == len(a) else (record, "not in the reference")
        return frame, frame, "frame %d: %s is %s" % (frame, call_text(who, i), has)
    (fa, la), (fb, lb) = a[i], b[i]
    frame = min(fa, fb)
    if changed:
        return frame, frame, changed
    if la == lb:
        return frame, frame, "frame %d: %s; in the reference it is in frame %d" % (fa, call_text(record, i), fb)
    return frame, frame, "frame %d: %s; in the reference, frame %d: %s" % (
        fa, call_text(record, i), fb, call_text(reference, i))


def changed_call(record, reference, i):
    """What is apart of the i-th calls, when they are the same call of the same sound in the same picture
    with other values; None when they are not."""
    (fa, la), (fb, lb) = record.calls[i], reference.calls[i]
    xa, xb = fields_of(la), fields_of(lb)
    if fa != fb or la.split(" ")[0] != lb.split(" ")[0] or len(xa) != len(xb) or sound_of(la) != sound_of(lb):
        return None
    sound = sound_of(la)
    what = ["%s is %s, and %s in the reference" % (field, number_text(kind, va), number_text(kind, vb))
            for (field, kind, va), (_, _, vb) in zip(xa, xb) if va != vb]
    return "frame %d: %s%s: its %s" % (
        fa, CALLS[la.split(" ")[0]][0], "" if sound is None else " of " + sound_name(record, sound, i + 1),
        "; its ".join(what))


def moved(a, b, i, call):
    """When a missing call comes some frames later: what to say of it, or nothing."""
    frame, line = call
    late = [f for f, x in a[i:i + 4000] if x == line and frame < f <= frame + 60]
    there = [f for f, x in b[i:i + 4000] if x == line and frame < f <= frame + 60]
    return "; the same call comes in frame %d" % late[0] if len(late) > len(there) else ""


def picture_of(record, at):
    """The picture being made when the sound's clock is at a frame of the mix (the last one whose first
    call has the clock at it or before)."""
    frames, clocks = list(record.clocks), list(record.clocks.values())
    return frames[max(0, bisect.bisect_right(clocks, at) - 1)] if frames else 0


def apart_clocks(record, reference):
    if list(record.clocks.items()) == list(reference.clocks.items()):
        return None
    for frame in sorted(record.clocks.keys() | reference.clocks.keys()):
        x, y = record.clocks.get(frame), reference.clocks.get(frame)
        if x != y:
            return frame, frame, "frame %d: the sound's clock at its first call is %s, and %s in the reference" % (
                frame, "not there (no call)" if x is None else x, "not there (no call)" if y is None else y)
    return None


def heard_text(record, it):
    return "what %s played in its packet %d, from %d to %d of the mix," % (
        sound_name(record, it.sound, calls_before(record, it.start)), it.packet, it.start, it.end)


def calls_before(record, at):
    """How many of the calls come up to the end of the picture being made at a frame of the mix."""
    return bisect.bisect_right([frame for frame, _ in record.calls], picture_of(record, at))


def apart_heard(record, reference):
    a, b = record.heard, reference.heard
    if a == b:
        return None
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    x, y = a[i] if i < len(a) else None, b[i] if i < len(b) else None
    if x and y and (x.sound, x.packet) == (y.sound, y.packet):
        frame, last = picture_of(reference, min(x.start, y.start)), picture_of(reference, min(x.end, y.end))
        what = ["its %s is %s, and %s in the reference" % (name, getattr(x, field), getattr(y, field))
                for field, name in (("start", "start"), ("end", "end"), ("blocks", "number of blocks"),
                                    ("hash", "data"), ("why", "reason to end"))
                if getattr(x, field) != getattr(y, field)]
        return frame, last, "frames %d to %d: of %s %s" % (frame, last, heard_text(record, x), "; ".join(what))
    if y and (not x or b[i:].count(y) > a[i:].count(y)):
        frame, last = picture_of(reference, y.start), picture_of(reference, y.end)
        return frame, last, "frames %d to %d: %s is missing" % (frame, last, heard_text(reference, y))
    frame, last = picture_of(record, x.start), picture_of(record, x.end)
    return frame, last, "frames %d to %d: %s is not in the reference" % (frame, last, heard_text(record, x))


def apart_windows(record, reference):
    a, b = record.windows, reference.windows
    if a == b:
        return None
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    both = sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))
    many = " (%d of %d windows are apart)" % (both, max(len(a), len(b)))
    if i == len(a) or i == len(b):
        it = (a if i == len(b) else b)[i]
        frame = picture_of(record, it.number * WINDOW)
        return frame, frame, "frame %d: the mix's window %d is %s%s" % (
            frame, it.number, "missing" if i == len(a) else "not in the reference", many)
    x, y = a[i], b[i]
    frame = picture_of(reference, y.number * WINDOW)
    last = picture_of(reference, y.number * WINDOW + y.frames - 1)
    what = []
    if x.number != y.number or x.frames != y.frames:
        what.append("it is window %d with %d frames, and window %d with %d in the reference" % (
            x.number, x.frames, y.number, y.frames))
    elif (x.peaks, x.squares, x.zeros) == (y.peaks[::-1], y.squares[::-1], y.zeros[::-1]):
        what.append("the two sides are the reference's, swapped")
    for side, name in enumerate(SIDES):
        if x.squares[side] != y.squares[side]:
            what.append("the %s side's loudness is %s (squares %d), and %s (%d) in the reference" % (
                name, decibels(x.squares[side], x.frames), x.squares[side],
                decibels(y.squares[side], y.frames), y.squares[side]))
        if x.peaks[side] != y.peaks[side]:
            what.append("the %s side's peak is %d, and %d" % (name, x.peaks[side], y.peaks[side]))
        if x.zeros[side] != y.zeros[side]:
            what.append("the %s side's samples at 0 are %d, and %d" % (name, x.zeros[side], y.zeros[side]))
    return frame, last, "frame %d: the mix's window %d, %.3f s of the sound: %s%s" % (
        last, x.number, x.number * WINDOW / RATE, "; ".join(what), many)


def difference(record, reference):
    """What is apart first of two Recordings, and what else is in a few words, or None."""
    # (in this order, from cause to effect)
    found = [(name, it) for name, it in (
        ("the calls", apart_calls(record, reference)), ("the sound's clock", apart_clocks(record, reference)),
        ("what is played", apart_heard(record, reference)), ("how loud it is", apart_windows(record, reference)))
        if it]
    if not found:
        ends = [(getattr(record, name), getattr(reference, name)) for name in ("first", "frames", "target", "mixed")]
        if all(x == y for x, y in ends):
            return None
        return "the start, pictures, target and end of the mix are %s, and %s in the reference" % (
            [x for x, _ in ends], [y for _, y in ends])
    # the first picture by which something is sure to be apart, and the first cause that can be by then
    sure = min(last for _, (_, last, _) in found)
    chosen = next(it for it in found if it[1][0] <= sure)
    name, (_, _, text) = chosen
    others = ["%s by frame %d" % (other, last) for other, (_, last, _) in found if other != name]
    return "the sound, %s: %s%s" % (name, text, "; also apart: " + ", ".join(others) if others else "")


def show(record):
    """What a recording has, for someone to read."""
    kinds = collections.Counter(line.split(" ")[0] for _, line in record.calls)
    print("%d pictures, %.3f s of sound (%d frames), %d calls, %d packets, %d windows" % (
        record.frames, (record.mixed - record.first) / RATE, record.mixed - record.first, len(record.calls),
        len(record.heard), len(record.windows)))
    print("calls: " + ", ".join("%s %d" % it for it in kinds.most_common()))
    print("never called: " + (", ".join(sorted(CALLS.keys() - kinds.keys())) or "none"))
    whys = collections.Counter(it.why for it in record.heard)
    print("packets: " + ", ".join("%s %d" % it for it in whys.most_common()))
    for side, name in enumerate(SIDES):
        loud = [it for it in record.windows if it.zeros[side] < it.frames]
        squares, frames = sum(it.squares[side] for it in loud), sum(it.frames for it in loud)
        print("%s: %d windows not silent, %s in them, peak %d" % (
            name, len(loud), decibels(squares, frames) if frames else "silence",
            max((it.peaks[side] for it in record.windows), default=0)))


def main():
    args = sys.argv[1:]
    try:
        if len(args) == 2 and args[0] == "--show":
            show(read(args[1], None))
        elif len(args) == 2 and not args[0].startswith("-"):
            told = difference(read(args[0], None), read(args[1], None))
            print(told or "the same: every call, packet and window")
            sys.exit(1 if told else 0)
        else:
            sys.exit(__doc__)
    except ValueError as error:
        print(error, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
