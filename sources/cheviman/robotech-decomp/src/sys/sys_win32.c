/**
 *    Name:        sys_win32.c
 *    Description: the port's system interface (sys.h) on Windows: files, the disk, the date and the
 *                 lock from Win32
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The only file of the interface that calls Windows. A game path becomes a host path through
 *    xboxrecomp's path layer (xbox_translate_path), the same that places the files the kernel layer
 *    opens: the disc under the game's folder, the saves under the save folder main.c hands
 *    xbox_path_init, the drive letters the title mapped for itself followed. So a file opened here and
 *    one opened by the console's own code are the same file on the host.
 *
 *    A date of the interface is a FILETIME's 64 bits, so dates pass as they are.
 */
#include <windows.h>
#include <stdlib.h>

#include "sys.h"

/* xboxrecomp's path layer (src/kernel/kernel.h, which is not on the port's include path): the host
 * path of a guest one, wide on Windows; FALSE when it has none. */
extern BOOL xbox_translate_path(const char *xbox_path, WCHAR *host_path_buf, DWORD buf_size);

struct sys_file {
    HANDLE handle;
};

static sys_error error_of(DWORD win32)
{
    switch (win32) {
        case ERROR_SUCCESS:             return SYS_OK;
        case ERROR_FILE_NOT_FOUND:      return SYS_ERR_NOT_FOUND;
        case ERROR_PATH_NOT_FOUND:
        case ERROR_INVALID_NAME:
        case ERROR_BAD_PATHNAME:        return SYS_ERR_PATH_NOT_FOUND;
        case ERROR_ACCESS_DENIED:
        case ERROR_WRITE_PROTECT:       return SYS_ERR_ACCESS;
        case ERROR_FILE_EXISTS:
        case ERROR_ALREADY_EXISTS:      return SYS_ERR_EXISTS;
        case ERROR_SHARING_VIOLATION:
        case ERROR_LOCK_VIOLATION:      return SYS_ERR_SHARING;
        case ERROR_TOO_MANY_OPEN_FILES: return SYS_ERR_TOO_MANY;
        case ERROR_DISK_FULL:
        case ERROR_HANDLE_DISK_FULL:    return SYS_ERR_DISK_FULL;
        case ERROR_INVALID_PARAMETER:   return SYS_ERR_INVALID;
        default:                        return SYS_ERR_FAILED;
    }
}

static int host_path(const char *game_path, WCHAR *path)
{
    return game_path && xbox_translate_path(game_path, path, MAX_PATH);
}

static uint64_t date_of(FILETIME time)
{
    return (uint64_t)time.dwHighDateTime << 32 | time.dwLowDateTime;
}

static FILETIME filetime_of(uint64_t date)
{
    FILETIME time;

    time.dwLowDateTime = (DWORD)date;
    time.dwHighDateTime = (DWORD)(date >> 32);
    return time;
}

/* ── Files ───────────────────────────────────────────────────────────────────────────────────────── */

sys_error sys_file_open(const char *game_path, unsigned flags, sys_open_mode mode, sys_file **file,
                        int *existed)
{
    static const DWORD creation[] = { OPEN_EXISTING, OPEN_ALWAYS, CREATE_NEW, CREATE_ALWAYS,
                                      TRUNCATE_EXISTING };
    WCHAR path[MAX_PATH];
    DWORD access = 0, share = 0, attributes, error;
    HANDLE handle;

    *file = NULL;
    if (existed)
        *existed = 0;
    if ((unsigned)mode >= sizeof creation / sizeof creation[0])
        return SYS_ERR_INVALID;
    if (!host_path(game_path, path))
        return SYS_ERR_PATH_NOT_FOUND;

    if (flags & SYS_FILE_READ)
        access |= GENERIC_READ;
    if (flags & SYS_FILE_WRITE)
        access |= GENERIC_WRITE;
    if (!access)
        access = FILE_READ_ATTRIBUTES;      /* asked about only: opens whatever else has it open */
    if (flags & SYS_FILE_SHARE_READ)
        share |= FILE_SHARE_READ;
    if (flags & SYS_FILE_SHARE_WRITE)
        share |= FILE_SHARE_WRITE;

    attributes = GetFileAttributesW(path);
    if (attributes != INVALID_FILE_ATTRIBUTES) {
        if (attributes & FILE_ATTRIBUTE_DIRECTORY)
            return SYS_ERR_IS_DIRECTORY;
        if (existed)
            *existed = 1;
    }
    handle = CreateFileW(path, access, share, NULL, creation[mode], FILE_ATTRIBUTE_NORMAL, NULL);
    if (handle == INVALID_HANDLE_VALUE) {
        error = GetLastError();
        return error_of(error);
    }
    *file = malloc(sizeof **file);
    if (!*file) {
        CloseHandle(handle);
        return SYS_ERR_FAILED;
    }
    (*file)->handle = handle;
    return SYS_OK;
}

void sys_file_close(sys_file *file)
{
    if (!file)
        return;
    CloseHandle(file->handle);
    free(file);
}

sys_error sys_file_read(sys_file *file, void *buffer, size_t size, size_t *got)
{
    DWORD count = 0;

    *got = 0;
    if (size > 0xFFFFFFFFu)
        return SYS_ERR_INVALID;
    if (!ReadFile(file->handle, buffer, (DWORD)size, &count, NULL) && GetLastError() != ERROR_HANDLE_EOF)
        return error_of(GetLastError());
    *got = count;
    return SYS_OK;
}

sys_error sys_file_write(sys_file *file, const void *buffer, size_t size, size_t *put)
{
    DWORD count = 0;

    *put = 0;
    if (size > 0xFFFFFFFFu)
        return SYS_ERR_INVALID;
    if (!WriteFile(file->handle, buffer, (DWORD)size, &count, NULL))
        return error_of(GetLastError());
    *put = count;
    return SYS_OK;
}

sys_error sys_file_seek(sys_file *file, int64_t position)
{
    LARGE_INTEGER to;

    to.QuadPart = position;
    return SetFilePointerEx(file->handle, to, NULL, FILE_BEGIN) ? SYS_OK : error_of(GetLastError());
}

sys_error sys_file_tell(sys_file *file, int64_t *position)
{
    LARGE_INTEGER zero, at;

    zero.QuadPart = 0;
    if (!SetFilePointerEx(file->handle, zero, &at, FILE_CURRENT))
        return error_of(GetLastError());
    *position = at.QuadPart;
    return SYS_OK;
}

sys_error sys_file_size(sys_file *file, int64_t *size)
{
    LARGE_INTEGER end;

    if (!GetFileSizeEx(file->handle, &end))
        return error_of(GetLastError());
    *size = end.QuadPart;
    return SYS_OK;
}

sys_error sys_file_times(sys_file *file, uint64_t *created, uint64_t *accessed, uint64_t *written)
{
    FILETIME c, a, w;

    if (!GetFileTime(file->handle, &c, &a, &w))
        return error_of(GetLastError());
    if (created)
        *created = date_of(c);
    if (accessed)
        *accessed = date_of(a);
    if (written)
        *written = date_of(w);
    return SYS_OK;
}

/* ── Paths and the disk ──────────────────────────────────────────────────────────────────────────── */

int sys_dir_exists(const char *game_path)
{
    WCHAR path[MAX_PATH];
    DWORD attributes;

    if (!host_path(game_path, path))
        return 0;
    attributes = GetFileAttributesW(path);
    return attributes != INVALID_FILE_ATTRIBUTES && (attributes & FILE_ATTRIBUTE_DIRECTORY) != 0;
}

sys_error sys_path_set_written(const char *game_path, uint64_t written)
{
    WCHAR path[MAX_PATH];
    FILETIME time = filetime_of(written);
    HANDLE handle;
    sys_error error = SYS_OK;

    if (!host_path(game_path, path))
        return SYS_ERR_PATH_NOT_FOUND;
    /* FILE_FLAG_BACKUP_SEMANTICS: what lets Windows open a directory */
    handle = CreateFileW(path, FILE_WRITE_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                         NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (handle == INVALID_HANDLE_VALUE)
        return error_of(GetLastError());
    if (!SetFileTime(handle, NULL, NULL, &time))
        error = error_of(GetLastError());
    CloseHandle(handle);
    return error;
}

sys_error sys_disk_space(const char *game_path, uint64_t *free_bytes, uint64_t *total_bytes)
{
    WCHAR path[MAX_PATH];
    ULARGE_INTEGER available, total;

    if (!host_path(game_path, path))
        return SYS_ERR_PATH_NOT_FOUND;
    if (!GetDiskFreeSpaceExW(path, &available, &total, NULL))
        return error_of(GetLastError());
    *free_bytes = available.QuadPart;
    *total_bytes = total.QuadPart;
    return SYS_OK;
}

/* ── The date ────────────────────────────────────────────────────────────────────────────────────── */

uint64_t sys_time_now(void)
{
    FILETIME now;

    GetSystemTimeAsFileTime(&now);
    return date_of(now);
}

int64_t sys_time_local_offset(void)
{
    TIME_ZONE_INFORMATION zone;
    LONG minutes;

    switch (GetTimeZoneInformation(&zone)) {
        case TIME_ZONE_ID_STANDARD: minutes = zone.Bias + zone.StandardBias; break;
        case TIME_ZONE_ID_DAYLIGHT: minutes = zone.Bias + zone.DaylightBias; break;
        case TIME_ZONE_ID_UNKNOWN:  minutes = zone.Bias; break;
        default:                    minutes = 0; break;
    }
    return -(int64_t)minutes * 600000000ll;       /* Windows counts the bias from local to UTC */
}

/* ── A lock ──────────────────────────────────────────────────────────────────────────────────────── */

static SRWLOCK s_lock = SRWLOCK_INIT;

void sys_lock(void)
{
    AcquireSRWLockExclusive(&s_lock);
}

void sys_unlock(void)
{
    ReleaseSRWLockExclusive(&s_lock);
}
