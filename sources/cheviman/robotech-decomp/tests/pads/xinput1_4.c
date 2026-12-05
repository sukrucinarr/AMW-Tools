/**
 *    Name:        xinput1_4.c
 *    Description: a stand-in for Windows' XInput whose pads are scripted, for runs with more than one pad
 *    Version:     0.1.0
 *    Created:     30-11-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The game's executable takes XInput from XINPUT1_4.dll, which Windows looks for beside the executable
 *    first. tools/check_pads.py builds this one beside a copy of it, so that the port, as it was built,
 *    finds the pads a test says, plugged in and taken out when it says. Nothing of the port knows of it.
 *
 *    Time goes by the reads of pad 0, which the game makes whatever is plugged in: one every two frames
 *    in the menu, and fewer while it loads.
 *
 *    HOST_PADS         the pads there: "0,1" from the start, "1@300" from the 300th read of pad 0,
 *                      "1@300-900" until the 900th
 *    HOST_PADS_SCRIPT  "<pad>:<read>:<button>[+<button>...][:<reads held, 9>],...": a b x y lb rb lt rt
 *                      start back up down left right, and the left stick all the way, sup sdown sleft
 *                      sright
 *    HOST_PADS_LOG     a file that gets each pad the first time it is found and each change of its motors
 */
#include <windows.h>
#include <xinput.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define STEPS 512

static struct { unsigned from, to; } s_there[XUSER_MAX_COUNT];      /* from == to: never */
static struct { unsigned pad, at, hold; XINPUT_GAMEPAD held; } s_steps[STEPS];
static int s_count = -1;
static unsigned s_reads;

static void say(const char *what, DWORD pad, unsigned left, unsigned right)
{
    const char *path = getenv("HOST_PADS_LOG");
    FILE *f = path ? fopen(path, "a") : NULL;

    if (f) {
        fprintf(f, "read %u: pad %lu %s", s_reads, pad, what);
        if (left || right || !strcmp(what, "motors"))
            fprintf(f, " %u %u", left, right);
        fputc('\n', f);
        fclose(f);
    }
}

static void press(XINPUT_GAMEPAD *p, const char *name)
{
    static const struct { const char *name; WORD bit; } buttons[] = {
        { "up", XINPUT_GAMEPAD_DPAD_UP }, { "down", XINPUT_GAMEPAD_DPAD_DOWN },
        { "left", XINPUT_GAMEPAD_DPAD_LEFT }, { "right", XINPUT_GAMEPAD_DPAD_RIGHT },
        { "start", XINPUT_GAMEPAD_START }, { "back", XINPUT_GAMEPAD_BACK },
        { "lb", XINPUT_GAMEPAD_LEFT_SHOULDER }, { "rb", XINPUT_GAMEPAD_RIGHT_SHOULDER },
        { "a", XINPUT_GAMEPAD_A }, { "b", XINPUT_GAMEPAD_B },
        { "x", XINPUT_GAMEPAD_X }, { "y", XINPUT_GAMEPAD_Y },
    };
    size_t k;

    for (k = 0; k < sizeof buttons / sizeof buttons[0]; k++)
        if (!strcmp(name, buttons[k].name))
            p->wButtons |= buttons[k].bit;
    if (!strcmp(name, "lt"))     p->bLeftTrigger = 255;
    if (!strcmp(name, "rt"))     p->bRightTrigger = 255;
    if (!strcmp(name, "sup"))    p->sThumbLY = 32767;
    if (!strcmp(name, "sdown"))  p->sThumbLY = -32768;
    if (!strcmp(name, "sleft"))  p->sThumbLX = -32768;
    if (!strcmp(name, "sright")) p->sThumbLX = 32767;
}

static void load(void)
{
    const char *there = getenv("HOST_PADS"), *script = getenv("HOST_PADS_SCRIPT");
    char *copy, *entry, *next = NULL, *name, *more, buttons[128];
    unsigned pad, from, to;
    int n;

    s_count = 0;
    copy = _strdup(there ? there : "");
    for (entry = strtok_s(copy, ",", &next); entry; entry = strtok_s(NULL, ",", &next)) {
        from = 0;
        to = ~0u;
        if (sscanf(entry, "%u@%u-%u", &pad, &from, &to) >= 1 && pad < XUSER_MAX_COUNT) {
            s_there[pad].from = from;
            s_there[pad].to = to;
        }
    }
    free(copy);
    copy = _strdup(script ? script : "");
    for (next = NULL, entry = strtok_s(copy, ",", &next); entry && s_count < STEPS;
         entry = strtok_s(NULL, ",", &next)) {
        s_steps[s_count].hold = 9;
        n = sscanf(entry, "%u:%u:%127[^:]:%u", &s_steps[s_count].pad, &s_steps[s_count].at, buttons,
                   &s_steps[s_count].hold);
        if (n < 3)
            continue;
        more = NULL;
        for (name = strtok_s(buttons, "+", &more); name; name = strtok_s(NULL, "+", &more))
            press(&s_steps[s_count].held, name);
        s_count++;
    }
    free(copy);
}

static int there(DWORD pad)
{
    if (s_count < 0)
        load();
    return pad < XUSER_MAX_COUNT && s_reads >= s_there[pad].from && s_reads < s_there[pad].to;
}

static void add(XINPUT_GAMEPAD *to, const XINPUT_GAMEPAD *p)
{
    to->wButtons |= p->wButtons;
    if (p->bLeftTrigger)  to->bLeftTrigger = p->bLeftTrigger;
    if (p->bRightTrigger) to->bRightTrigger = p->bRightTrigger;
    if (p->sThumbLX)      to->sThumbLX = p->sThumbLX;
    if (p->sThumbLY)      to->sThumbLY = p->sThumbLY;
}

DWORD WINAPI XInputGetState(DWORD pad, XINPUT_STATE *state)
{
    static XINPUT_GAMEPAD last[XUSER_MAX_COUNT];
    static DWORD packet[XUSER_MAX_COUNT];
    static int found[XUSER_MAX_COUNT];
    XINPUT_GAMEPAD now;
    int i;

    if (pad == 0)
        s_reads++;
    if (!there(pad)) {
        if (pad < XUSER_MAX_COUNT)
            found[pad] = 0;
        return ERROR_DEVICE_NOT_CONNECTED;
    }
    if (!found[pad]) {
        found[pad] = 1;
        say("found", pad, 0, 0);
    }
    memset(&now, 0, sizeof now);
    for (i = 0; i < s_count; i++)
        if (s_steps[i].pad == pad && s_reads >= s_steps[i].at && s_reads < s_steps[i].at + s_steps[i].hold)
            add(&now, &s_steps[i].held);
    if (memcmp(&now, &last[pad], sizeof now)) {
        last[pad] = now;
        packet[pad]++;
    }
    state->dwPacketNumber = packet[pad];
    state->Gamepad = now;
    return ERROR_SUCCESS;
}

DWORD WINAPI XInputSetState(DWORD pad, XINPUT_VIBRATION *motors)
{
    static XINPUT_VIBRATION last[XUSER_MAX_COUNT];
    static int told[XUSER_MAX_COUNT];

    if (!there(pad))
        return ERROR_DEVICE_NOT_CONNECTED;
    if (!told[pad] || memcmp(&last[pad], motors, sizeof *motors)) {
        told[pad] = 1;
        last[pad] = *motors;
        say("motors", pad, motors->wLeftMotorSpeed, motors->wRightMotorSpeed);
    }
    return ERROR_SUCCESS;
}

DWORD WINAPI XInputGetCapabilities(DWORD pad, DWORD flags, XINPUT_CAPABILITIES *caps)
{
    (void)flags;
    if (!there(pad))
        return ERROR_DEVICE_NOT_CONNECTED;
    memset(caps, 0, sizeof *caps);
    caps->Type = XINPUT_DEVTYPE_GAMEPAD;
    caps->SubType = XINPUT_DEVSUBTYPE_GAMEPAD;
    return ERROR_SUCCESS;
}
