/**
 *    Name:        port_fixes.c
 *    Description: the port's fixes of the game's own bugs, each behind a setting that is on by default
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The decompiled C keeps the game's bugs as the game has them: with the fixes off it gives the
 *    original's frames. A fix lives here, in the port's own C, and takes one of two places:
 *      - NAME_port, the entry of a decompiled function: tools/hand_functions.py hands it to the recompiler
 *        in NAME_entry's place, so what calls the function by its address (the recompiled code, a
 *        callback) comes here first. A decompiled function that calls NAME in C does not: a fix that
 *        needs those calls too is not for this way.
 *      - a wrapper of a function still recompiled, in recomp_manual.c, which calls here.
 */
#include <stdlib.h>
#include <string.h>

#include "decompiled.h"
#include "port_fixes.h"

/* ── The settings ────────────────────────────────────────────────────────────────────────────────── */

static const char *const s_setting[PORT_FIX_COUNT] = {
    "ROBOTECH_FIX_LOADING_PROGRESS",
    "ROBOTECH_FIX_SAVE_NAME",
};

int port_FixOn(enum port_fix fix)
{
    static int s_on[PORT_FIX_COUNT], s_read;

    if (!s_read) {
        const char *all = getenv("ROBOTECH_FIXES");
        int i;

        for (i = 0; i < PORT_FIX_COUNT; i++) {
            const char *own = getenv(s_setting[i]);

            s_on[i] = own ? atoi(own) != 0 : !all || atoi(all) != 0;
        }
        s_read = 1;
    }
    return s_on[fix];
}

/* ── The loading screen's disks ──────────────────────────────────────────────────────────────────── */

/* LoadingProgressUpdate (0x000341A0), the function vcPak_Load and vcPak_Reload call every eighth object
 * with the object's number and the pak's count, works the progress out as done / total, 0 to 1, and
 * compares it with 90.0 (the float at 0x0018F53C, read at 0x000341B6): a percentage against a fraction,
 * so its last piece (LoadingProgressUpdateFinish, 0x000341CE) never runs. That piece sets
 * LoadingScreenFinished and shows the screen's "continue" prompt before the screen is drawn; in the
 * original only GameMain does it (LoadingScreenSetVisible(1) at 0x00012AA9), once the whole level is
 * loaded and the players are set up, so the disks turn and "LOADING" stays until then.
 *
 * The fix compares with 0.9, and from there runs what that piece runs, which is what
 * LoadingScreenSetVisible(1) does too: the flag set and the prompt shown. The game's function then
 * stores the progress and draws the screen, as it always did.
 *
 * What changes for the player (the loading_disks scenario, the first mission): the disks stop, "LOADING"
 * goes and the prompt shows about a hundred drawn frames sooner, at 90 per cent of the level's pak
 * (frame 920 against 1020). A or START pressed from then on is taken (PadConfirmFlagSet wants the flag),
 * and the mission starts when GameMain is done loading, as before; the frames after it are the same. */
#define LOADING_FINISHED_FROM   0.9f

void LoadingProgressUpdate_port(void)
{
    int32_t done = (int32_t)ARG32(0), total = (int32_t)ARG32(1);

    if (port_FixOn(PORT_FIX_LOADING_PROGRESS) && total > 0 && (float)done / (float)total >= LOADING_FINISHED_FROM)
        LoadingScreenSetVisible(1u);
    LoadingProgressUpdate_entry();
}

/* ── A save's record and its profile name ────────────────────────────────────────────────────────── */

/* SavedGamesListRefresh (0x000BB840) copies each saved game's profile name (SavedGame.name, 32 bytes of
 * the record at SavedGameSlot +0x8C) into a buffer of 0x7C bytes on its stack up to the name's
 * terminator, with no count (the loop at 0x000BB9E6): a record whose name has none runs over the
 * function's locals and, 0x1FC bytes from the buffer, its return address. That is what robohaxx's save
 * does on a console, when Load Game lists the saves. The record gets into memory in one place,
 * StorageDeviceReadSaveGame (0x0012E4B0), which reads as many bytes as the save's file holds after its
 * header (StorageDeviceScanSaveGames: the file's size less 0x18) into the slot's 0x2E4, so a longer file
 * runs over the slots after it as well; the signature it checks is no guard, anybody can work it out.
 *
 * The fix is there, where the save comes in, so every copy of the name after it is of 31 characters at
 * most: a record longer than a SavedGame is not read, and one whose name does not end within its 32
 * bytes is not taken. Both are answered as the game answers a read that failed (vcStorageEvent 0xE, the
 * result 0), which SavedGamesTaskUpdate shows as the game's own "Damaged Game" (text 0x7EF), a slot
 * with no level that cannot be loaded. */
#define SAVED_GAME_NAME_BYTES   32u     /* SavedGame.name */
#define STORAGE_EVENT_READ_FAILED 0xEu

static uint32_t save_read_failed(uint32_t device)
{
    vcStorageEventDevice = device;
    vcStorageEventResult = 0;
    vcStorageEvent = STORAGE_EVENT_READ_FAILED;
    return 0u;
}

void port_StorageDeviceReadSaveGame(void (*read)(void))
{
    uint32_t device = ARG32(0), record = ARG32(2), size = ARG32(3);

    if (!port_FixOn(PORT_FIX_SAVE_NAME)) {
        read();
        return;
    }
    if (size > SavedGame_SIZE) {
        g_eax = save_read_failed(device);
        g_esp += 4u;                    /* the return address, as the game's function pops it */
        return;
    }
    read();
    if (g_eax != 0u && !memchr((const void *)XBOX_PTR(SavedGame_name_VA(record)), 0, SAVED_GAME_NAME_BYTES))
        g_eax = save_read_failed(device);
}
