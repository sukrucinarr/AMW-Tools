/**
 *    Name:        sound_mixer.h
 *    Description: the host's mixer of the game's sounds: voices read from guest memory, mixed to 48 kHz stereo
 *    Version:     0.2.0
 *    Created:     26-10-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 */
#ifndef SOUND_MIXER_H
#define SOUND_MIXER_H

#include <stdint.h>

#define MIXER_RATE              48000u
#define MIXER_ADPCM_BLOCK       64u     /* frames in an Xbox ADPCM block, per channel */
#define MIXER_WINDOW            800u    /* the recording: frames of the mix measured at a time */
#define MIXER_PACKET            512u    /* the recording: most blocks of a sound's data hashed together */

typedef enum {
    MIXER_PCM8,
    MIXER_PCM16,
    MIXER_XBOX_ADPCM,
} MixerEncoding;

/* One sound read from the guest's memory. The owner fills the source and the
 * gains, always holding mixer_Lock; the mixer moves the cursor and says when
 * a voice that does not loop has ended (playing back to 0). */
typedef struct MixerVoice {
    /* the source */
    MixerEncoding encoding;
    unsigned channels;          /* 1 or 2 */
    unsigned rate;              /* frames per second the data was recorded at */
    unsigned block_align;       /* bytes of a frame (PCM) or of a block (ADPCM) */
    uint32_t data;              /* guest address of the samples */
    uint32_t start, end;        /* the frames played, [start, end) from the data's first */
    int looping;                /* from end back to start, until stopped */
    double ratio;               /* the frequency asked for over rate: 1 plays as recorded */
    float gain[2][2];           /* gain[channel][side]: side 0 the left, 1 the right */
    unsigned number;            /* which sound it is, for the recording */

    /* the mixer's */
    int playing;
    uint64_t cursor;            /* frames from the data's first, 32.32 fixed point */
    float gain_now[2][2];       /* where the last period's gains ended */
    int32_t cached[2];          /* the ADPCM blocks decoded (-1: none) */
    int16_t block[2][2][MIXER_ADPCM_BLOCK];     /* [cache][channel][frame] */
    struct {                    /* the recording's: what the voice has played of its data */
        uint64_t hash, from;    /* of the packet so far, and the frame of the mix it starts at */
        uint32_t block;         /* the block the voice is in (~0: none yet) */
        unsigned blocks, packets;   /* blocks in the packet, and whole packets before it */
    } heard;
    struct MixerVoice *next;    /* the voices playing */
} MixerVoice;

typedef struct MixerCounts {
    uint64_t frames;            /* frames mixed */
    unsigned starts;            /* voices started */
    unsigned ended;             /* voices that reached their end */
    unsigned playing_max;       /* most voices playing at once */
} MixerCounts;

void mixer_Init(void);
void mixer_Lock(void);
void mixer_Unlock(void);

/* With the clock tied to the frames (ROBOTECH_VIRTUAL_CLOCK=1), the sound
 * follows that clock too, so what the game reads of it is the same run after
 * run: mixer_Sync brings the mix up to the time the game has read
 * (clock_VirtualTime), and a poll (a status or a position read) moves the
 * sound a hundredth of a frame on, so a game waiting on a sound and reading
 * nothing else gets there in a bounded number of reads. Without it, the mix
 * follows the device and mixer_Sync does nothing. Called holding the lock. */
void mixer_Sync(int poll);

/* A frame has been presented: with a virtual clock the mix is brought up to
 * it, never further than the game's next call would. With it, and mixer_Sync,
 * only the game's thread mixes then, and the mix comes out the same run after
 * run. Without a virtual clock it does nothing. Called without the lock. */
void mixer_Presented(void);

void mixer_Play(MixerVoice *v, uint32_t frame);     /* from frame, of the data */
void mixer_Stop(MixerVoice *v);
uint32_t mixer_Frame(const MixerVoice *v);           /* the frame the voice is at */

MixerCounts mixer_Counts(void);

/* The recording of what the game asks of its sound and of how loud the mix is
 * (ROBOTECH_RECORD_SOUND=<file>, read by tools/record_sound.py, which has the
 * format). Off, which is how the game is played, mixer_Recording is 0 and
 * nothing is kept or measured. mixer_Record and mixer_Hash are called holding
 * the lock; mixer_Recording, either way. */
int mixer_Recording(void);
void mixer_Record(const char *format, ...);     /* a line of what the game asked */
uint64_t mixer_Hash(uint32_t data, uint32_t bytes);     /* FNV-1a of guest memory, 64 bits */

/* As the run ends: with a virtual clock the mix is brought up to the last
 * frame presented, and the recording is written. */
void mixer_Finish(void);

#endif
