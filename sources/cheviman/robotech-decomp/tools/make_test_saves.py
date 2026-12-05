"""
Name:        make_test_saves.py
Description: writes the hard disk of the save_name scenario: saves whose record or profile name is too long
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

    py -3 tools/make_test_saves.py

The game's Load Game copies each save's profile name to its stack with no count (SavedGamesListRefresh,
0x000BB840; src/port_fixes.c tells it whole), which is what robohaxx
(github.com/InvoxiPlayGames/robohaxx) uses on a console. This writes two saves of that kind into
tests/scenarios/save_name_disk/, the hard disk the save_name scenario starts from:

    OVERFLOW A  a record of the game's own size (0x2E4 bytes) with no zero byte in it: the name the game
                copies is the 0x2DC bytes from the name's place to the record's end, 0xE0 past the return
                address that lies 0x1FC bytes from the buffer
    OVERFLOW B  a record of 0x2048 bytes, the size of robohaxx's, with no zero byte either: it runs over
                the slots after its own as it is read, too

Nothing in them is code: the bytes are the letter A. A save is a folder under UDATA/<title id>/ with
SaveMeta.xbx (the name the dashboard shows, UTF-16) and game.xsv: the record's size, its signature (20
bytes) and the record. The signature is the XDK's XCalculateSignature: an HMAC-SHA1 of the record with a
key made from the console's and the title's; in the port the console's key is sixteen zeros (xboxrecomp's
XboxSignatureKey), and what the game then signs with comes to sixteen zeros too (checked against the save
the `save` scenario writes), so these saves are the port's: on a console or in xemu the key is another.
"""
import hashlib
import hmac
import os
import shutil
import struct

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DISK = os.path.join(REPO, "tests", "scenarios", "save_name_disk")
TITLE = "544d0002"
SAVED_GAME_BYTES = 0x2E4
ROBOHAXX_BYTES = 0x2048
PORT_SIGNATURE_KEY = bytes(16)


def write_save(folder, name, record):
    path = os.path.join(DISK, "UDATA", TITLE, folder)
    os.makedirs(path)
    with open(os.path.join(path, "SaveMeta.xbx"), "wb") as f:
        f.write(("﻿Name=%s\r\n" % name).encode("utf-16-le"))
    signature = hmac.new(PORT_SIGNATURE_KEY, record, hashlib.sha1).digest()
    with open(os.path.join(path, "game.xsv"), "wb") as f:
        f.write(struct.pack("<I", len(record)) + signature + record)


def main():
    shutil.rmtree(DISK, ignore_errors=True)
    write_save("0000000000A1", "OVERFLOW A", b"A" * SAVED_GAME_BYTES)
    write_save("0000000000B2", "OVERFLOW B", b"A" * ROBOHAXX_BYTES)
    print("two saves in %s" % os.path.relpath(DISK, REPO))


if __name__ == "__main__":
    main()
