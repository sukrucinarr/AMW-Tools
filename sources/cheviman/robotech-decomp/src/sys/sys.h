/**
 *    Name:        sys.h
 *    Description: what the port needs of the system it runs on -- files, the disk, the date, a lock --
 *                 as an interface of its own, with one backend a platform under it
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The port's answers to the console's libraries (xapi_bridge.c for XAPI's files, clock_bridge.c for
 *    the date) do not call the host's system: they call this, as Doom's game code calls i_system, and a
 *    backend a platform implements it (sys_win32.c is the first; the Anbernic, Mac and Linux get
 *    theirs). Nothing here is the console's: no guest address, no NT status, no Win32 name. A path is
 *    the game's own, as it gives it ("D:\media\x.vo", "U:\"): the backend finds the host's file for it.
 *    A date is a count of 100 ns units since 1601-01-01 UTC, the unit the game stores its dates in.
 */
#ifndef SYS_H
#define SYS_H

#include <stddef.h>
#include <stdint.h>

/* Why a call failed. What the console's library would have told the game for it is the bridge's to
 * say, not the backend's. */
typedef enum {
    SYS_OK = 0,
    SYS_ERR_NOT_FOUND,          /* the directory is there, the file is not */
    SYS_ERR_PATH_NOT_FOUND,     /* a directory of the path is not there */
    SYS_ERR_ACCESS,             /* the host refuses: read-only, no permission */
    SYS_ERR_EXISTS,             /* asked to create a file that is there */
    SYS_ERR_IS_DIRECTORY,       /* the name is a directory's */
    SYS_ERR_SHARING,            /* open elsewhere in a way that forbids this open */
    SYS_ERR_TOO_MANY,           /* no more files can be open */
    SYS_ERR_DISK_FULL,
    SYS_ERR_INVALID,            /* an argument the interface does not take */
    SYS_ERR_FAILED              /* anything else */
} sys_error;

/* ── Files ───────────────────────────────────────────────────────────────────────────────────────── */

typedef struct sys_file sys_file;

/* How a file is opened: what will be done with it, and what another open of it may do meanwhile
 * (a backend whose system has no such thing ignores the last two). Neither SYS_FILE_READ nor
 * SYS_FILE_WRITE opens it to ask about it only (its size, its dates, whether it is there). */
enum {
    SYS_FILE_READ        = 1 << 0,
    SYS_FILE_WRITE       = 1 << 1,
    SYS_FILE_SHARE_READ  = 1 << 2,
    SYS_FILE_SHARE_WRITE = 1 << 3
};

typedef enum {
    SYS_OPEN_EXISTING,          /* fails when it is not there */
    SYS_OPEN_ALWAYS,            /* opens it, or creates it empty */
    SYS_CREATE_NEW,             /* fails when it is there */
    SYS_CREATE_ALWAYS,          /* creates it empty, or empties the one there */
    SYS_TRUNCATE_EXISTING       /* empties the one there; fails when it is not */
} sys_open_mode;

/* Opens the file of a game path. *existed, when given, says whether it was there before the call. */
sys_error sys_file_open(const char *game_path, unsigned flags, sys_open_mode mode, sys_file **file,
                        int *existed);
void      sys_file_close(sys_file *file);

/* Read and write at the file's position, which moves by what was moved. A read at the end of the
 * file is SYS_OK with *got 0. */
sys_error sys_file_read(sys_file *file, void *buffer, size_t size, size_t *got);
sys_error sys_file_write(sys_file *file, const void *buffer, size_t size, size_t *put);

/* The position, from the file's start. It may be set past the end. */
sys_error sys_file_seek(sys_file *file, int64_t position);
sys_error sys_file_tell(sys_file *file, int64_t *position);
sys_error sys_file_size(sys_file *file, int64_t *size);

/* When the file was created, last read and last written; any of the three may be NULL. */
sys_error sys_file_times(sys_file *file, uint64_t *created, uint64_t *accessed, uint64_t *written);

/* ── Paths and the disk ──────────────────────────────────────────────────────────────────────────── */

/* 1 when the game path names a directory that is there. */
int       sys_dir_exists(const char *game_path);

/* Sets when the file or directory of a game path was last written. */
sys_error sys_path_set_written(const char *game_path, uint64_t written);

/* The bytes free and in all on the disk that holds a game path. */
sys_error sys_disk_space(const char *game_path, uint64_t *free_bytes, uint64_t *total_bytes);

/* ── The date ────────────────────────────────────────────────────────────────────────────────────── */

/* Now, in 100 ns units since 1601-01-01 UTC. */
uint64_t  sys_time_now(void);

/* What to add to a date in UTC to have the host's local time, as the host's time zone stands now
 * (its daylight time counted when it is in force), in 100 ns units; negative west of Greenwich. */
int64_t   sys_time_local_offset(void);

/* ── A lock ──────────────────────────────────────────────────────────────────────────────────────── */

/* The port's one lock for the short tables its bridges keep (the game's movie player reads its file
 * from a thread of its own). Not recursive. */
void      sys_lock(void);
void      sys_unlock(void);

#endif
