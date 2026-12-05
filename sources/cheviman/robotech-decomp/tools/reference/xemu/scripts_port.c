/**
 *    Name:        scripts_port.c
 *    Description: the port's own reader of pad scripts, run without the game: what it hands the game
 *    Version:     0.1.0
 *    Created:     01-12-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    Built and run by check_scripts.py beside this file. It takes src/input_bridge.c in whole, as it is, and
 *    calls its XInputGetState as the game does, for the frames it is asked of; what it calls of the rest of
 *    the port is answered here. Each line it reads is a script's number, the script in hexadecimal and the
 *    frames, with tabs between them; each it writes is the number and OK and the XINPUT_STATE of pad 0 of
 *    each frame, in hexadecimal, or REFUSED and what the port said as it ended, or NONE when there is no
 *    step.
 */
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static jmp_buf t_ended;
static char t_said[256];
static char t_text[65536];
static unsigned t_frame;

/* What would end the game ends the script instead. */
static void test_exit(unsigned code)
{
    longjmp(t_ended, code ? (int)code : -1);
}

static char *test_getenv(const char *name)
{
    return strcmp(name, "ROBOTECH_PAD_SCRIPT") ? NULL : t_text;
}

static int test_say(FILE *to, const char *format, ...)
{
    va_list args;
    int n;

    (void)to;
    va_start(args, format);
    n = vsnprintf(t_said, sizeof t_said, format, args);
    va_end(args);
    return n;
}

#define ExitProcess test_exit
#define getenv      test_getenv
#define fprintf     test_say
#include "../../../src/input_bridge.c"
#undef fprintf
#undef getenv
#undef ExitProcess

/* ---- what it calls of the rest of the port ---- */

RECOMP_TLS uint32_t g_esp, g_eax;
ptrdiff_t g_xbox_mem_offset;

unsigned d3d11_FrameCount(void)
{
    return t_frame;
}

/* (with a script the host's pads are never read; without one this is the pad let go) */
DWORD xbox_InputGetState(DWORD port, XBOX_INPUT_STATE *state)
{
    (void)port;
    (void)state;
    return ERROR_DEVICE_NOT_CONNECTED;
}

DWORD xbox_InputSetState(DWORD port, const XBOX_VIBRATION *vibration)
{
    (void)port;
    (void)vibration;
    return ERROR_DEVICE_NOT_CONNECTED;
}

BOOL xbox_InputIsConnected(DWORD port)
{
    (void)port;
    return FALSE;
}

/* ---- the scripts ---- */

#define STACK_VA 0x10000u       /* where the guest's stack is, and after it the XINPUT_STATE */
#define STATE_AT 32             /* the word of t_memory that state starts at */

static uint32_t t_memory[64];

static int nibble(char c)
{
    return c >= '0' && c <= '9' ? c - '0' : c - 'a' + 10;
}

/* XInputGetState(pad 0, the state), called as the game does at a frame: the packet number it tells. */
static uint32_t ask(unsigned frame)
{
    t_frame = frame;
    memset(t_memory, 0, sizeof t_memory);
    g_esp = STACK_VA;
    t_memory[1] = HANDLE_BASE;
    t_memory[2] = STACK_VA + STATE_AT * 4;
    input_XInputGetState();
    if (g_eax != ERROR_SUCCESS || g_esp != STACK_VA + 12u)
        exit(4);
    return t_memory[STATE_AT];
}

/* Reads the script again as the game starts: 0 when the port refused it. */
static int read_again(void)
{
    s_script_len = -1;
    s_script_ports = 0;
    s_script_t0 = 0;
    t_said[0] = 0;
    if (setjmp(t_ended))
        return 0;
    script_load();
    return 1;
}

int main(void)
{
    static char line[262144];

    g_xbox_mem_offset = (ptrdiff_t)((uintptr_t)t_memory - STACK_VA);
    while (fgets(line, sizeof line, stdin)) {
        char *hex = strchr(line, '\t'), *frames = hex ? strchr(hex + 1, '\t') : NULL, *c;
        size_t n = 0;
        uint32_t packets;

        if (!frames)
            return 3;
        *hex++ = 0;
        *frames++ = 0;
        for (; hex[0] && hex[1] && n + 1 < sizeof t_text; hex += 2)
            t_text[n++] = (char)(nibble(hex[0]) << 4 | nibble(hex[1]));
        t_text[n] = 0;

        /* what XInputGetState keeps of its last answer, as it is when the game starts: the pad let go, and
         * the packets counted from here */
        s_script_len = 0;
        packets = ask(0);
        if (!read_again()) {
            t_said[strcspn(t_said, "\r\n")] = 0;
            printf("%s\tREFUSED\t%s\n", line, t_said);
            continue;
        }
        if (!s_script_len) {
            printf("%s\tNONE\t\n", line);
            continue;
        }
        printf("%s\tOK\t", line);
        for (c = strtok(frames, ",\r\n"); c; c = strtok(NULL, ",\r\n")) {
            uint32_t packet = ask((unsigned)strtoul(c, NULL, 10)) - packets;
            uint8_t state[22];
            int i;

            memcpy(state, &t_memory[STATE_AT], sizeof state);
            memcpy(state, &packet, 4);
            for (i = 0; i < 22; i++)
                printf("%02x", state[i]);
            printf(";");
        }
        printf("\n");
    }
    return 0;
}
