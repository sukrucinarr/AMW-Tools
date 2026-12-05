/**
 *    Name:        scripts_xemu.c
 *    Description: xemu's reader of pad scripts, run without xemu: what it hands the game
 *    Version:     0.1.0
 *    Created:     01-12-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    Built and run by check_scripts.py beside this file, with the xemu checkout's ui/ in its include path:
 *    it takes the reader in whole (xemu-reference-script.c), as it is built in xemu. That file is xemu's, and
 *    GPL-2.0-or-later, so what is built from this is for this check alone: it is no part of the port, and is
 *    not kept in the repository. It reads and writes the same lines as scripts_port.c.
 */
#define XEMU_REFERENCE_SCRIPT_ALONE
#include "xemu-reference-script.c"

static int nibble(char c)
{
    return c >= '0' && c <= '9' ? c - '0' : c - 'a' + 10;
}

int main(void)
{
    static char line[262144], text[65536];
    static XemuReferenceScript script;
    char error[256];

    while (fgets(line, sizeof(line), stdin)) {
        char *hex = strchr(line, '\t'), *frames = hex ? strchr(hex + 1, '\t') : NULL, *c;
        XemuReferenceTold told = { 0 };
        size_t n = 0;

        if (!frames) {
            return 3;
        }
        *hex++ = 0;
        *frames++ = 0;
        for (; hex[0] && hex[1] && n + 1 < sizeof(text); hex += 2) {
            text[n++] = (char)(nibble(hex[0]) << 4 | nibble(hex[1]));
        }
        text[n] = 0;
        if (!xemu_reference_script_read(&script, text, error, sizeof(error))) {
            printf("%s\tREFUSED\t%s\n", line, error);
            continue;
        }
        if (!script.count) {
            printf("%s\tNONE\t\n", line);
            continue;
        }
        printf("%s\tOK\t", line);
        for (c = strtok(frames, ",\r\n"); c; c = strtok(NULL, ",\r\n")) {
            uint8_t state[4 + XEMU_REFERENCE_GAMEPAD];

            xemu_reference_script_state(&script, (uint32_t)strtoull(c, NULL, 10), &told, state);
            for (size_t i = 0; i < sizeof(state); i++) {
                printf("%02x", state[i]);
            }
            printf(";");
        }
        printf("\n");
    }
    return 0;
}
