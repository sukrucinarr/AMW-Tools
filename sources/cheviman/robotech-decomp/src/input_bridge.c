/**
 *    Name:        input_bridge.c
 *    Description: the game's pads and memory units answered on the host: the ten entries of XAPI's USB
 *                 side it calls, from the host's controllers and keyboard
 *    Version:     0.4.0
 *    Created:     25-10-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The game's XAPI is statically linked and finds its pads and memory units with a USB stack of its
 *    own, driving the console's host controller. That library is out of the port (CMakeLists.txt,
 *    ROBOTECH_XDK_OUT, xapi_usb): the ten entries the game calls (recomp_manual.c) are answered here.
 *    A pad is a port of xboxrecomp's input layer -- the host's XInput pads, and the keyboard on port 0,
 *    which is always there; its handle is the port's number in a word of the port's own. No memory unit
 *    is ever present (PENDING, Saves: the saves go to the hard disk).
 *
 *    ROBOTECH_PAD_SCRIPT="<ms>:[p<port>.]<control>[+<control>...][:<hold ms>],..." plays the pads at times
 *    counted from the game's first read, for runs nobody plays. A control is a button (a b x y black white
 *    lt rt up down left right start back lthumb rthumb), or a stick's axis and how far it goes in percent
 *    (lx=-100 is the left stick all the way left, ly=100 all the way up; rx and ry the right one's), held
 *    150 ms by default. The port is 0 to 3, 0 when there is none: f900:p1.a+ly=100:60 is the second pad's.
 *    Where two steps move an axis at once, the one written last does. A time written f<n> is the n-th
 *    frame the game presents instead, its hold in frames too (9 by default): a press then lands on the same
 *    frame however long the loading took, which runs compared frame for frame need (tools/scenario.py).
 *    With a script the pads are port 0's and the ports' it names, from the start, and only the script
 *    plays them: the host's pads and keyboard are not read, so that such a run is the same whatever is
 *    plugged into the machine and whoever types on it. A script with a step that is not one of these ends
 *    the game at once, with exit code 2: a step left out would be a run that tries less than it says.
 *
 *    tools/check_pads.py checks which pads the game opens, on this file as it was built.
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <xbox/xboxrecomp.h>

#include "input_bridge.h"
#include "d3d11_bridge.h"

extern RECOMP_TLS uint32_t g_esp, g_eax;
extern ptrdiff_t g_xbox_mem_offset;

#define SCRIPT_MAX    512

/* XDEVICE_TYPE_GAMEPAD: the address of XAPI's record of the type, which the game passes */
#define DEVICE_TYPE_GAMEPAD 0x00187114u
/* a pad's handle: the port, 0 to 3, in the low byte */
#define HANDLE_BASE         0x58490000u
#define PORTS               4
/* how often a port with no pad is looked at */
#define EMPTY_PORT_MS       1000u

/* the ports with a pad the game was last told of (XGetDevices, XGetDeviceChanges) */
static uint32_t s_reported;

/* A step of the script: what it holds on a port's pad, and when. */
typedef struct {
    DWORD at, hold;
    int frames;                 /* both are frames, not milliseconds */
    uint32_t port;
    WORD buttons;
    BYTE analog[8];
    SHORT axis[4];              /* left x and y, right x and y */
    uint32_t moved;             /* a bit for each axis it moves */
} ScriptStep;

static ScriptStep s_script[SCRIPT_MAX];
static uint32_t s_script_ports; /* a bit for each port the script has a pad in */
static int s_script_len = -1;
static DWORD s_script_t0;

static uint32_t guest32(uint32_t va)
{
    return *(const volatile uint32_t *)((uintptr_t)va + g_xbox_mem_offset);
}

static uint32_t arg(int i)
{
    return guest32(g_esp + 4u + 4u * (uint32_t)i);
}

/* The stdcall's return: the value, the return address and the arguments popped. */
static void ret(uint32_t value, unsigned args)
{
    g_eax = value;
    g_esp += 4 + 4 * args;
}

static void guest_write32(uint32_t va, uint32_t value)
{
    memcpy((uint8_t *)((uintptr_t)va + g_xbox_mem_offset), &value, 4);
}

static void script_load(void);

/* Whether the host has a pad at a port. The layer's own answer (xbox_InputIsConnected) is what its last
 * read of the port found, and the game reads only the pads it was told of, so a port is read here.
 * Reading one with no pad makes Windows look for new ones each time (XInputGetState's documentation asks
 * for a few seconds in between), and the game asks once a frame: an empty port is read once a second. */
static int pad_there(uint32_t port)
{
    static ULONGLONG next[PORTS];
    ULONGLONG now = GetTickCount64();
    XBOX_INPUT_STATE st;

    if (!xbox_InputIsConnected(port)) {
        if (now < next[port])
            return 0;
        next[port] = now + EMPTY_PORT_MS;
    }
    return xbox_InputGetState(port, &st) == ERROR_SUCCESS;
}

/* The ports with a pad: the script's when one plays; else 0 always (the keyboard plays there), and the
 * others when the host has one. */
static uint32_t pads_present(void)
{
    uint32_t mask = 1, port;

    if (s_script_len < 0)
        script_load();
    if (s_script_len)
        return s_script_ports;
    for (port = 1; port < PORTS; port++)
        if (pad_there(port))
            mask |= 1u << port;
    return mask;
}

/* The port of a handle XInputOpen gave; 0 for any other. */
static uint32_t port_of(uint32_t handle)
{
    return (handle & 0xFFFFFF00u) == HANDLE_BASE && (handle & 0xFF) < PORTS ? handle & 0xFF : 0;
}

/* XInitDevices(dwPreallocTypeCount, PreallocTypes): XAPI started its USB stack here; there is none
 * to start. */
void input_XInitDevices(void)
{
    g_esp += 4 + 8;
}

/* The memory unit driver's static constructor (0x00188766), which the C runtime's start-up calls from
 * its table (0x001AE734): cdecl, no arguments, nothing to construct. */
void input_StaticConstructor(void)
{
    g_esp += 4;
}

/* XGetDevices(DeviceType): the ports with a device of the type now, which becomes the state
 * XGetDeviceChanges counts from. */
void input_XGetDevices(void)
{
    uint32_t mask = 0;

    if (arg(0) == DEVICE_TYPE_GAMEPAD)
        mask = s_reported = pads_present();
    ret(mask, 1);
}

/* XGetDeviceChanges(DeviceType, pdwInsertions, pdwRemovals): the ports put in and taken out since the
 * last answer, and TRUE when there is any. */
void input_XGetDeviceChanges(void)
{
    uint32_t inserted = 0, removed = 0, now;

    if (arg(0) == DEVICE_TYPE_GAMEPAD) {
        now = pads_present();
        inserted = now & ~s_reported;
        removed = s_reported & ~now;
        s_reported = now;
    }
    if (arg(1))
        guest_write32(arg(1), inserted);
    if (arg(2))
        guest_write32(arg(2), removed);
    ret(inserted || removed, 3);
}

/* XInputOpen(DeviceType, dwPort, dwSlot, pPollingParameters): the pad's handle, or 0 where there is
 * none (the game looks at the handle only, not at the last error). */
void input_XInputOpen(void)
{
    uint32_t port = arg(1), handle = 0;

    if (arg(0) == DEVICE_TYPE_GAMEPAD && port < PORTS && (pads_present() >> port & 1))
        handle = HANDLE_BASE | port;
    fprintf(stderr, "[INPUT] XInputOpen: port %u -> handle 0x%08X\n", port, handle);
    ret(handle, 4);
}

/* XInputClose(hDevice): nothing is kept for a handle. */
void input_XInputClose(void)
{
    g_esp += 4 + 4;
}

/* XInputGetCapabilities(hDevice, pCapabilities): the 25 bytes of XINPUT_CAPABILITIES, packed to 1, as
 * the console's own pad fills them: its subtype (1, a gamepad), then in In.Gamepad and Out.Rumble a
 * set bit for each thing it has: the eight digital buttons, the eight analog ones, the four axes and
 * the two motors. The game reads the motors (PadQueryCapabilities). */
void input_XInputGetCapabilities(void)
{
    uint8_t *caps;

    if (arg(1)) {
        caps = (uint8_t *)((uintptr_t)arg(1) + g_xbox_mem_offset);
        memset(caps, 0xFF, 25);
        caps[0] = 1;                      /* SubType: XINPUT_DEVSUBTYPE_GC_GAMEPAD */
        caps[1] = caps[2] = 0;            /* Reserved */
        caps[4] = 0;                      /* wButtons: 0x00FF */
    }
    ret(ERROR_SUCCESS, 2);
}

/* XMountMUA(dwPort, dwSlot, pchDrive) and XUnmountMU(dwPort, dwSlot): there is no memory unit. */
void input_XMountMUA(void)
{
    ret(ERROR_DEVICE_NOT_CONNECTED, 3);
}

void input_XUnmountMU(void)
{
    ret(ERROR_INVALID_DRIVE, 2);
}

/* A control of a step, "a" or "ly=-50": 0 when it is none. */
static int script_control(ScriptStep *step, const char *word)
{
    static const struct { const char *name; WORD bit; int analog; } names[] = {
        { "up", 0x0001, -1 }, { "down", 0x0002, -1 }, { "left", 0x0004, -1 }, { "right", 0x0008, -1 },
        { "start", 0x0010, -1 }, { "back", 0x0020, -1 }, { "lthumb", 0x0040, -1 }, { "rthumb", 0x0080, -1 },
        { "a", 0, 0 }, { "b", 0, 1 }, { "x", 0, 2 }, { "y", 0, 3 },
        { "black", 0, 4 }, { "white", 0, 5 }, { "lt", 0, 6 }, { "rt", 0, 7 },
    };
    static const char axes[4][4] = { "lx=", "ly=", "rx=", "ry=" };
    size_t k;

    for (k = 0; k < sizeof names / sizeof names[0]; k++)
        if (!strcmp(word, names[k].name)) {
            if (names[k].analog < 0)
                step->buttons |= names[k].bit;
            else
                step->analog[names[k].analog] = 0xFF;
            return 1;
        }
    for (k = 0; k < 4; k++)
        if (!strncmp(word, axes[k], 3)) {
            char *rest;
            long percent = strtol(word + 3, &rest, 10);

            if (rest == word + 3 || *rest || percent < -100 || percent > 100)
                return 0;
            step->axis[k] = (SHORT)(percent * (percent < 0 ? 32768 : 32767) / 100);
            step->moved |= 1u << k;
            return 1;
        }
    return 0;
}

/* A number of a step, up to what follows it: 0 when there is none. */
static int script_number(char **text, DWORD *value)
{
    char *rest;

    if (**text < '0' || **text > '9')
        return 0;
    *value = (DWORD)strtoul(*text, &rest, 10);
    *text = rest;
    return 1;
}

/* A step as the script writes it, cut up as it is read: 0 when it is not one. */
static int script_step(ScriptStep *step, char *text)
{
    char *control, *next;

    memset(step, 0, sizeof *step);
    step->frames = *text == 'f';
    text += step->frames;
    if (!script_number(&text, &step->at) || *text++ != ':')
        return 0;
    control = text;
    step->hold = step->frames ? 9 : 150;
    text = strchr(text, ':');
    if (text) {
        *text++ = 0;
        if (!script_number(&text, &step->hold) || *text)
            return 0;
    }
    if (control[0] == 'p' && control[1] >= '0' && control[1] < '0' + PORTS && control[2] == '.') {
        step->port = (uint32_t)(control[1] - '0');
        control += 3;
    }
    for (; control; control = next) {
        next = strchr(control, '+');
        if (next)
            *next++ = 0;
        if (!script_control(step, control))
            return 0;
    }
    return 1;
}

static void script_load(void)
{
    const char *spec = getenv("ROBOTECH_PAD_SCRIPT");
    char *buf, *entry, *ctx = NULL;
    char shown[80];

    s_script_len = 0;
    if (!spec || !*spec)
        return;
    s_script_ports = 1;
    buf = _strdup(spec);
    for (entry = strtok_s(buf, ",", &ctx); entry; entry = strtok_s(NULL, ",", &ctx)) {
        snprintf(shown, sizeof shown, "%s", entry);
        if (s_script_len == SCRIPT_MAX || !script_step(&s_script[s_script_len], entry)) {
            fprintf(stderr, "[INPUT] pad script: %s: %s\n",
                    s_script_len == SCRIPT_MAX ? "more steps than there is room for" : "not a step", shown);
            fflush(stderr);
            ExitProcess(2);
        }
        s_script_ports |= 1u << s_script[s_script_len++].port;
    }
    free(buf);
    fprintf(stderr, "[INPUT] pad script: %d step(s), pads in ports 0x%X\n", s_script_len, s_script_ports);
}

/* What the script holds on a port's pad now. */
static void script_apply(uint32_t port, XBOX_GAMEPAD *pad)
{
    SHORT *const axes[4] = { &pad->sThumbLX, &pad->sThumbLY, &pad->sThumbRX, &pad->sThumbRY };
    DWORD t, frame, now;
    int i, k;

    if (!s_script_t0)
        s_script_t0 = GetTickCount();
    t = GetTickCount() - s_script_t0;
    frame = d3d11_FrameCount();
    for (i = 0; i < s_script_len; i++) {
        const ScriptStep *step = &s_script[i];

        now = step->frames ? frame : t;
        if (step->port != port || now < step->at || now - step->at >= step->hold)
            continue;
        pad->wButtons |= step->buttons;
        for (k = 0; k < 8; k++)
            if (step->analog[k])
                pad->bAnalogButtons[k] = step->analog[k];
        for (k = 0; k < 4; k++)
            if (step->moved >> k & 1)
                *axes[k] = step->axis[k];
    }
}

/* XInputGetState(hDevice, pState), replacing the game's: stdcall, two
 * arguments. The packet number moves only when the state does, as the
 * console's does; games compare it to tell a new report. */
void input_XInputGetState(void)
{
    static XBOX_GAMEPAD last[4];
    static DWORD packet[4];
    uint32_t state_va = arg(1), port = port_of(arg(0));
    XBOX_INPUT_STATE st;
    uint8_t *dst;

    memset(&st, 0, sizeof st);
    if (s_script_len < 0)
        script_load();
    if (s_script_len)
        script_apply(port, &st.Gamepad);
    else
        xbox_InputGetState(port, &st);
    if (memcmp(&st.Gamepad, &last[port], sizeof st.Gamepad)) {
        last[port] = st.Gamepad;
        packet[port]++;
    }
    if (state_va) {
        dst = (uint8_t *)((uintptr_t)state_va + g_xbox_mem_offset);
        memcpy(dst, &packet[port], 4);
        memcpy(dst + 4, &st.Gamepad.wButtons, 2);
        memcpy(dst + 6, st.Gamepad.bAnalogButtons, 8);
        memcpy(dst + 14, &st.Gamepad.sThumbLX, 2);
        memcpy(dst + 16, &st.Gamepad.sThumbLY, 2);
        memcpy(dst + 18, &st.Gamepad.sThumbRX, 2);
        memcpy(dst + 20, &st.Gamepad.sThumbRY, 2);
    }
    g_eax = ERROR_SUCCESS;
    g_esp += 4 + 8;                       /* the return address, and two arguments */
}

/* XInputSetState(hDevice, pFeedback), replacing the game's: stdcall, two
 * arguments. XINPUT_FEEDBACK is packed to 1: dwStatus at 0, hEvent at 4, 58
 * reserved bytes, then the two motor speeds at 66 and 68. On the console
 * the request completes later (dwStatus ERROR_IO_PENDING until then, and the
 * game sends no other while it is); here it completes at once. The game
 * passes no event. ROBOTECH_TRACE_RUMBLE=1 logs each change of speeds. */
void input_XInputSetState(void)
{
    static XBOX_VIBRATION last[4];
    uint32_t fb = arg(1), port = port_of(arg(0));
    XBOX_VIBRATION vib;
    uint8_t *p;

    if (fb) {
        p = (uint8_t *)((uintptr_t)fb + g_xbox_mem_offset);
        memcpy(&vib.wLeftMotorSpeed, p + 66, 2);
        memcpy(&vib.wRightMotorSpeed, p + 68, 2);
        xbox_InputSetState(port, &vib);
        if (memcmp(&vib, &last[port], sizeof vib) && getenv("ROBOTECH_TRACE_RUMBLE"))
            fprintf(stderr, "[RUMBLE] port %u: left %u, right %u\n", port, vib.wLeftMotorSpeed,
                    vib.wRightMotorSpeed);
        last[port] = vib;
        memset(p, 0, 4);                  /* dwStatus: ERROR_SUCCESS, done */
    }
    g_eax = ERROR_SUCCESS;
    g_esp += 4 + 8;
}
