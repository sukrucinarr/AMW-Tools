/**
 *    Name:        xapi_bridge.c
 *    Description: the entries of the XDK's XAPI the game calls, answered on the port's system
 *                 interface (sys/sys.h): files, the overlapped reads' events, the last error, strings,
 *                 dates, the disk
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The game's XAPI is statically linked, and under it sits the console's kernel, which xboxrecomp
 *    answers. The entries here leave both out: each reads its arguments from the guest stack, does the
 *    work through the port's interface and returns what the XDK's function returns on that path -- the
 *    value in eax, the arguments popped, what is written through each pointer, the last error. The
 *    contracts were read from the recompiled XAPI (src/recomp/gen/xdk/xapi.c), not taken from the PC's
 *    functions of the same names.
 *
 *    Handles. A file the port opens has a handle of the port's, 0x5846xxxx, and an event 0x5845xxxx:
 *    ranges no handle of xboxrecomp's kernel layer falls in (its tokens are 0x48xxxxxx, its synthetic
 *    ones 0xDEAD0001, 0xBEEF00xx and 0xDECD0001). The kernel layer's own table is private to it, so the
 *    two kinds never mix: what CreateFileA gives goes to ReadFile, WriteFile, SetFilePointer, the sizes,
 *    GetFileTime, CancelIo, GetOverlappedResult and CloseHandle, all here. Two of those still meet
 *    handles of the kernel's and pass them to the XDK's body (recomp_manual.c): CloseHandle (the movie
 *    player's threads, events and mutexes, XAPI's own directory searches) and WriteFile (the
 *    SaveMeta.xbx that the XDK's XCreateSaveGame opens with NtCreateFile itself).
 *
 *    Overlapped reads. The game streams its music and its level files with an OVERLAPPED and an event,
 *    and asks GetOverlappedResult whether each read is done. Here a read is done when ReadFile returns:
 *    the OVERLAPPED holds the result, the event is set and ReadFile returns TRUE, never
 *    ERROR_IO_PENDING. That is also what xboxrecomp's kernel layer did under the XDK's ReadFile (its
 *    NtReadFile reads at once unless RECOMP_ASYNC_IO is set), so a load ends on the frame it ended on.
 *    The game waits on these events through GetOverlappedResult only, so an event is a record here and
 *    no object of the host's; the movie player's event, which its thread waits on, stays the kernel's.
 *
 *    ROBOTECH_TRACE_FILES=1 logs each open and close.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <xbox/xboxrecomp.h>

#include "xapi_bridge.h"
#include "clock_bridge.h"
#include "sys/sys.h"

extern RECOMP_TLS uint32_t g_esp, g_eax;
extern ptrdiff_t g_xbox_mem_offset;

/* the Win32 errors XAPI leaves, as RtlNtStatusToDosError gives them for the kernel's statuses */
#define ERROR_SUCCESS_               0u
#define ERROR_FILE_NOT_FOUND_        2u
#define ERROR_PATH_NOT_FOUND_        3u
#define ERROR_TOO_MANY_OPEN_FILES_   4u
#define ERROR_ACCESS_DENIED_         5u
#define ERROR_INVALID_HANDLE_        6u
#define ERROR_INVALID_DRIVE_         15u
#define ERROR_GEN_FAILURE_           31u
#define ERROR_SHARING_VIOLATION_     32u
#define ERROR_HANDLE_EOF_            38u
#define ERROR_FILE_EXISTS_           80u
#define ERROR_INVALID_PARAMETER_     87u
#define ERROR_DISK_FULL_             112u
#define ERROR_NEGATIVE_SEEK_         131u
#define ERROR_ALREADY_EXISTS_        183u
#define ERROR_MR_MID_NOT_FOUND_      317u
#define ERROR_IO_INCOMPLETE_         996u
#define ERROR_NOACCESS_              998u

/* the kernel's statuses an OVERLAPPED's Internal holds */
#define STATUS_SUCCESS_              0x00000000u
#define STATUS_PENDING_              0x00000103u
#define STATUS_UNSUCCESSFUL_         0xC0000001u
#define STATUS_ACCESS_VIOLATION_     0xC0000005u
#define STATUS_INVALID_HANDLE_       0xC0000008u
#define STATUS_END_OF_FILE_          0xC0000011u
#define STATUS_DISK_FULL_            0xC000007Fu

/* CreateFileA's arguments */
#define GENERIC_READ_                0x80000000u
#define GENERIC_WRITE_               0x40000000u
#define GENERIC_ALL_                 0x10000000u
#define FILE_READ_DATA_              0x00000001u
#define FILE_WRITE_DATA_             0x00000002u
#define FILE_APPEND_DATA_            0x00000004u
#define FILE_SHARE_READ_             0x00000001u
#define FILE_SHARE_WRITE_            0x00000002u
#define FILE_FLAG_DELETE_ON_CLOSE_   0x04000000u
#define FILE_FLAG_BACKUP_SEMANTICS_  0x02000000u
#define INVALID_HANDLE_VALUE_        0xFFFFFFFFu

/* OVERLAPPED: Internal (the status), InternalHigh (the bytes moved), Offset, OffsetHigh, hEvent */
#define OVERLAPPED_INTERNAL          0u
#define OVERLAPPED_INTERNAL_HIGH     4u
#define OVERLAPPED_OFFSET            8u
#define OVERLAPPED_EVENT             16u

/* the port's handles: the kind in the high word, the slot (from 1) in the low one */
#define HANDLE_FILE                  0x58460000u       /* 'XF' */
#define HANDLE_EVENT                 0x58450000u       /* 'XE' */
#define HANDLE_KIND                  0xFFFF0000u
#define FILES_MAX                    64
#define EVENTS_MAX                   64

/* the movie player's code in the XBE (symbols/symbols.txt: bink/bink to xdk/xapi_usb) */
#define BINK_START                   0x00171C40u
#define BINK_END                     0x001871F4u

/* FATX's cluster on the console's hard disk: 32 sectors of 512 bytes */
#define DISK_CLUSTER                 16384u

static sys_file *s_files[FILES_MAX];
static struct { int used, set; } s_events[EVENTS_MAX];

/* The calling thread's last error. XAPI keeps it in the thread's TLS block; nothing reads it there
 * but GetLastError and SetLastError, which are both here, so it is a variable of the host thread. */
static RECOMP_TLS uint32_t s_last_error;

/* ── The guest's memory and stack ────────────────────────────────────────────────────────────────── */

static void *host(uint32_t va)
{
    return (void *)((uintptr_t)va + g_xbox_mem_offset);
}

static uint32_t guest32(uint32_t va)
{
    uint32_t value;

    memcpy(&value, host(va), 4);
    return value;
}

static void guest_write32(uint32_t va, uint32_t value)
{
    memcpy(host(va), &value, 4);
}

static void guest_write16(uint32_t va, uint32_t value)
{
    uint16_t word = (uint16_t)value;

    memcpy(host(va), &word, 2);
}

static uint64_t guest64(uint32_t va)
{
    uint64_t value;

    memcpy(&value, host(va), 8);
    return value;
}

static void guest_write64(uint32_t va, uint64_t value)
{
    memcpy(host(va), &value, 8);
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

static int tracing(void)
{
    static int on = -1;

    if (on < 0) {
        const char *e = getenv("ROBOTECH_TRACE_FILES");
        on = e && *e == '1';
    }
    return on;
}

/* ── The handles ─────────────────────────────────────────────────────────────────────────────────── */

/* The slot of a handle of the given kind, from 0; -1 for any other handle. */
static int slot_of(uint32_t handle, uint32_t kind, int slots)
{
    uint32_t slot = handle & ~HANDLE_KIND;

    return (handle & HANDLE_KIND) == kind && slot >= 1 && slot <= (uint32_t)slots ? (int)slot - 1 : -1;
}

static sys_file *file_of(uint32_t handle)
{
    int slot = slot_of(handle, HANDLE_FILE, FILES_MAX);

    return slot < 0 ? NULL : s_files[slot];
}

/* The handle of a file just opened; 0 when every slot is taken. */
static uint32_t file_handle_new(sys_file *file)
{
    uint32_t handle = 0;
    int slot;

    sys_lock();
    for (slot = 0; slot < FILES_MAX && !handle; slot++)
        if (!s_files[slot]) {
            s_files[slot] = file;
            handle = HANDLE_FILE | (uint32_t)(slot + 1);
        }
    sys_unlock();
    return handle;
}

/* Sets the event of a handle, when it is one of the port's: a request that named it is done. */
static void event_set(uint32_t handle)
{
    int slot = slot_of(handle, HANDLE_EVENT, EVENTS_MAX);

    if (slot >= 0 && s_events[slot].used)
        s_events[slot].set = 1;
}

int xapi_PortHandle(void)
{
    uint32_t kind = arg(0) & HANDLE_KIND;

    return kind == HANDLE_FILE || kind == HANDLE_EVENT;
}

int xapi_KernelEvent(void)
{
    uint32_t return_address = guest32(g_esp);

    return (return_address >= BINK_START && return_address < BINK_END) || arg(3) != 0;
}

/* ── The last error ──────────────────────────────────────────────────────────────────────────────── */

/* The Win32 error of one of the port's own failures, as XAPI would have left it: the error
 * RtlNtStatusToDosError gives for the status the console's kernel answers in that case. */
static uint32_t error_of(sys_error error)
{
    switch (error) {
        case SYS_OK:                 return ERROR_SUCCESS_;
        case SYS_ERR_NOT_FOUND:      return ERROR_FILE_NOT_FOUND_;
        case SYS_ERR_PATH_NOT_FOUND: return ERROR_PATH_NOT_FOUND_;
        case SYS_ERR_ACCESS:         return ERROR_ACCESS_DENIED_;
        case SYS_ERR_EXISTS:         return ERROR_ALREADY_EXISTS_;
        case SYS_ERR_IS_DIRECTORY:   return ERROR_ACCESS_DENIED_;
        case SYS_ERR_SHARING:        return ERROR_SHARING_VIOLATION_;
        case SYS_ERR_TOO_MANY:       return ERROR_TOO_MANY_OPEN_FILES_;
        case SYS_ERR_DISK_FULL:      return ERROR_DISK_FULL_;
        case SYS_ERR_INVALID:        return ERROR_INVALID_PARAMETER_;
        default:                     return ERROR_GEN_FAILURE_;
    }
}

/* The status a failed read or write leaves in its OVERLAPPED. */
static uint32_t status_of(sys_error error)
{
    return error == SYS_OK ? STATUS_SUCCESS_ : error == SYS_ERR_DISK_FULL ? STATUS_DISK_FULL_
                                                                          : STATUS_UNSUCCESSFUL_;
}

/* RtlNtStatusToDosError, for the statuses this file puts in an OVERLAPPED; the kernel's own answer
 * for a status it has no error for is ERROR_MR_MID_NOT_FOUND. */
static uint32_t error_of_status(uint32_t status)
{
    switch (status) {
        case STATUS_SUCCESS_:          return ERROR_SUCCESS_;
        case STATUS_UNSUCCESSFUL_:     return ERROR_GEN_FAILURE_;
        case STATUS_ACCESS_VIOLATION_: return ERROR_NOACCESS_;
        case STATUS_INVALID_HANDLE_:   return ERROR_INVALID_HANDLE_;
        case STATUS_END_OF_FILE_:      return ERROR_HANDLE_EOF_;
        case STATUS_DISK_FULL_:        return ERROR_DISK_FULL_;
        default:                       return ERROR_MR_MID_NOT_FOUND_;
    }
}

/* GetLastError(): no argument. */
void xapi_bridge_GetLastError(void)
{
    ret(s_last_error, 0);
}

/* SetLastError(dwErrCode): one argument; eax is not a result (the XDK's own callers set it after). */
void xapi_bridge_SetLastError(void)
{
    s_last_error = arg(0);
    g_esp += 4 + 4;
}

/* ── Files ───────────────────────────────────────────────────────────────────────────────────────── */

/* CreateFileA(lpFileName, dwDesiredAccess, dwShareMode, lpSecurityAttributes, dwCreationDisposition,
 * dwFlagsAndAttributes, hTemplateFile): seven arguments. The handle, with the last error
 * ERROR_ALREADY_EXISTS when CREATE_ALWAYS or OPEN_ALWAYS found the file and 0 otherwise; or
 * INVALID_HANDLE_VALUE with the last error set: ERROR_INVALID_PARAMETER for a disposition that is none
 * (or TRUNCATE_EXISTING without GENERIC_WRITE), ERROR_FILE_EXISTS for CREATE_NEW of a file that is
 * there, and for a directory's name ERROR_PATH_NOT_FOUND when it ends in a backslash and
 * ERROR_ACCESS_DENIED when not. The caching flags (FILE_FLAG_NO_BUFFERING, SEQUENTIAL_SCAN...) and
 * FILE_FLAG_OVERLAPPED ask nothing of the port: every read is done when it returns. */
void xapi_bridge_CreateFileA(void)
{
    static const sys_open_mode modes[] = { SYS_CREATE_NEW, SYS_CREATE_ALWAYS, SYS_OPEN_EXISTING,
                                           SYS_OPEN_ALWAYS, SYS_TRUNCATE_EXISTING };
    uint32_t name = arg(0), access = arg(1), share = arg(2), creation = arg(4), attributes = arg(5);
    uint32_t handle = 0;
    const char *path;
    unsigned flags = 0;
    sys_file *file;
    sys_error error;
    size_t length;
    int existed;

    if (creation < 1 || creation > 5 || (creation == 5 && !(access & GENERIC_WRITE_))) {
        s_last_error = ERROR_INVALID_PARAMETER_;
        ret(INVALID_HANDLE_VALUE_, 7);
        return;
    }
    if (!name) {
        s_last_error = ERROR_PATH_NOT_FOUND_;
        ret(INVALID_HANDLE_VALUE_, 7);
        return;
    }
    path = host(name);
    if (attributes & (FILE_FLAG_DELETE_ON_CLOSE_ | FILE_FLAG_BACKUP_SEMANTICS_)) {
        /* a directory opened as a file, or a file deleted at its close: nothing of the game or of
         * its movie player asks for either, and the port's files have neither */
        fprintf(stderr, "[XAPI] CreateFileA(%s): flags 0x%08X not answered\n", path, attributes);
        s_last_error = ERROR_INVALID_PARAMETER_;
        ret(INVALID_HANDLE_VALUE_, 7);
        return;
    }
    if (access & (GENERIC_READ_ | GENERIC_ALL_ | FILE_READ_DATA_))
        flags |= SYS_FILE_READ;
    if (access & (GENERIC_WRITE_ | GENERIC_ALL_ | FILE_WRITE_DATA_ | FILE_APPEND_DATA_))
        flags |= SYS_FILE_WRITE;
    if (share & FILE_SHARE_READ_)
        flags |= SYS_FILE_SHARE_READ;
    if (share & FILE_SHARE_WRITE_)
        flags |= SYS_FILE_SHARE_WRITE;

    error = sys_file_open(path, flags, modes[creation - 1], &file, &existed);
    if (error == SYS_OK) {
        handle = file_handle_new(file);
        if (!handle) {
            sys_file_close(file);
            error = SYS_ERR_TOO_MANY;
        }
    }
    if (tracing())
        fprintf(stderr, "[XAPI] CreateFileA(%s, access 0x%08X, disposition %u) -> %s\n", path, access,
                creation, error == SYS_OK ? "open" : "failed");
    if (error != SYS_OK) {
        length = strlen(path);
        if (error == SYS_ERR_EXISTS)
            s_last_error = ERROR_FILE_EXISTS_;
        else if (error == SYS_ERR_IS_DIRECTORY)
            s_last_error = length && path[length - 1] == '\\' ? ERROR_PATH_NOT_FOUND_
                                                              : ERROR_ACCESS_DENIED_;
        else
            s_last_error = error_of(error);
        ret(INVALID_HANDLE_VALUE_, 7);
        return;
    }
    s_last_error = (creation == 2 || creation == 4) && existed ? ERROR_ALREADY_EXISTS_ : ERROR_SUCCESS_;
    ret(handle, 7);
}

/* The transfer both ReadFile and WriteFile make: at the OVERLAPPED's offset when one is given and
 * the offset is not negative (the position then follows it, as on a handle opened for synchronous
 * use), else at the file's position. The status the kernel would return, and the bytes moved. */
static uint32_t transfer(sys_file *file, int write, uint32_t buffer, uint32_t size, uint32_t overlapped,
                         uint32_t *moved)
{
    sys_error error = SYS_OK;
    size_t count = 0;
    int64_t offset;

    *moved = 0;
    if (size && !buffer)
        return STATUS_ACCESS_VIOLATION_;
    if (overlapped) {
        offset = (int64_t)guest64(overlapped + OVERLAPPED_OFFSET);
        if (offset >= 0)
            error = sys_file_seek(file, offset);
    }
    if (error == SYS_OK)
        error = write ? sys_file_write(file, host(buffer), size, &count)
                      : sys_file_read(file, host(buffer), size, &count);
    if (error != SYS_OK)
        return status_of(error);
    *moved = (uint32_t)count;
    return !write && !count && size ? STATUS_END_OF_FILE_ : STATUS_SUCCESS_;
}

/* ReadFile(hFile, lpBuffer, nNumberOfBytesToRead, lpNumberOfBytesRead, lpOverlapped): five
 * arguments. *lpNumberOfBytesRead is zeroed first, when given.
 * Without an OVERLAPPED: TRUE with the bytes read, which are 0 at the end of the file; FALSE with the
 * last error for a failure.
 * With one: its Internal becomes the status and its InternalHigh the bytes, its event is set, and TRUE
 * with the bytes read -- but at the end of the file FALSE with ERROR_HANDLE_EOF and 0 bytes, as the
 * XDK's does there. */
void xapi_bridge_ReadFile(void)
{
    uint32_t buffer = arg(1), size = arg(2), read_out = arg(3), overlapped = arg(4);
    sys_file *file = file_of(arg(0));
    uint32_t status, moved;

    if (read_out)
        guest_write32(read_out, 0);
    if (overlapped)
        guest_write32(overlapped + OVERLAPPED_INTERNAL, STATUS_PENDING_);
    if (!file) {
        s_last_error = ERROR_INVALID_HANDLE_;
        ret(0, 5);
        return;
    }
    status = transfer(file, 0, buffer, size, overlapped, &moved);
    if (overlapped) {
        guest_write32(overlapped + OVERLAPPED_INTERNAL, status);
        guest_write32(overlapped + OVERLAPPED_INTERNAL_HIGH, moved);
        event_set(guest32(overlapped + OVERLAPPED_EVENT));
        if (status != STATUS_SUCCESS_) {
            s_last_error = error_of_status(status);
            ret(0, 5);
            return;
        }
    } else if (status != STATUS_SUCCESS_ && status != STATUS_END_OF_FILE_) {
        s_last_error = error_of_status(status);
        ret(0, 5);
        return;
    }
    if (read_out)
        guest_write32(read_out, moved);
    ret(1, 5);
}

/* WriteFile(hFile, lpBuffer, nNumberOfBytesToWrite, lpNumberOfBytesWritten, lpOverlapped): five
 * arguments, as ReadFile's; TRUE with the bytes written, FALSE with the last error. For a handle of
 * the port's only: recomp_manual.c hands the kernel's to the XDK's body. */
void xapi_bridge_WriteFile(void)
{
    uint32_t buffer = arg(1), size = arg(2), written_out = arg(3), overlapped = arg(4);
    sys_file *file = file_of(arg(0));
    uint32_t status, moved;

    if (written_out)
        guest_write32(written_out, 0);
    if (overlapped)
        guest_write32(overlapped + OVERLAPPED_INTERNAL, STATUS_PENDING_);
    if (!file) {
        s_last_error = ERROR_INVALID_HANDLE_;
        ret(0, 5);
        return;
    }
    status = transfer(file, 1, buffer, size, overlapped, &moved);
    if (overlapped) {
        guest_write32(overlapped + OVERLAPPED_INTERNAL, status);
        guest_write32(overlapped + OVERLAPPED_INTERNAL_HIGH, moved);
        event_set(guest32(overlapped + OVERLAPPED_EVENT));
    }
    if (status != STATUS_SUCCESS_) {
        s_last_error = error_of_status(status);
        ret(0, 5);
        return;
    }
    if (written_out)
        guest_write32(written_out, moved);
    ret(1, 5);
}

/* SetFilePointer(hFile, lDistanceToMove, lpDistanceToMoveHigh, dwMoveMethod): four arguments. The
 * distance is 64 bits when the high pointer is given, else the low word sign-extended; it is counted
 * from the start (FILE_BEGIN, 0), the end (FILE_END, 2) or the position (any other method, as the
 * XDK's does). The new position's low word, its high word through the pointer; the last error is
 * cleared when that low word is 0xFFFFFFFF. Or INVALID_SET_FILE_POINTER: ERROR_NEGATIVE_SEEK for a
 * position before the start, ERROR_INVALID_PARAMETER for one of 4 GB or more with no high pointer
 * (neither writes the high word), and for a failure the high word is set to 0xFFFFFFFF too. */
void xapi_bridge_SetFilePointer(void)
{
    uint32_t low = arg(1), high_ptr = arg(2), method = arg(3);
    sys_file *file = file_of(arg(0));
    int64_t distance, from = 0, position;
    sys_error error = SYS_OK;

    distance = high_ptr ? (int64_t)((uint64_t)guest32(high_ptr) << 32 | low) : (int64_t)(int32_t)low;
    if (!file)
        error = SYS_ERR_INVALID;
    else if (method == 2)
        error = sys_file_size(file, &from);
    else if (method != 0)
        error = sys_file_tell(file, &from);
    if (error != SYS_OK) {
        /* the position or the size could not be asked: the high word is left as it was */
        s_last_error = file ? error_of(error) : ERROR_INVALID_HANDLE_;
        ret(0xFFFFFFFFu, 4);
        return;
    }
    position = (int64_t)((uint64_t)from + (uint64_t)distance);
    if (position < 0) {
        s_last_error = ERROR_NEGATIVE_SEEK_;
        ret(0xFFFFFFFFu, 4);
        return;
    }
    if (!high_ptr && (position >> 32)) {
        s_last_error = ERROR_INVALID_PARAMETER_;
        ret(0xFFFFFFFFu, 4);
        return;
    }
    error = sys_file_seek(file, position);
    if (error != SYS_OK) {
        s_last_error = error_of(error);
        if (high_ptr)
            guest_write32(high_ptr, 0xFFFFFFFFu);
        ret(0xFFFFFFFFu, 4);
        return;
    }
    if (high_ptr)
        guest_write32(high_ptr, (uint32_t)(position >> 32));
    if ((uint32_t)position == 0xFFFFFFFFu)
        s_last_error = ERROR_SUCCESS_;
    ret((uint32_t)position, 4);
}

/* The size of the file of a handle; 0 with the last error set when it cannot be asked. */
static int size_of(uint32_t handle, int64_t *size)
{
    sys_file *file = file_of(handle);
    sys_error error = file ? sys_file_size(file, size) : SYS_ERR_INVALID;

    if (error != SYS_OK)
        s_last_error = file ? error_of(error) : ERROR_INVALID_HANDLE_;
    return error == SYS_OK;
}

/* GetFileSizeEx(hFile, lpFileSize): two arguments; TRUE with the 64-bit size written, or FALSE. */
void xapi_bridge_GetFileSizeEx(void)
{
    int64_t size;

    if (!size_of(arg(0), &size)) {
        ret(0, 2);
        return;
    }
    guest_write64(arg(1), (uint64_t)size);
    ret(1, 2);
}

/* GetFileSize(hFile, lpFileSizeHigh): two arguments; the size's low word, its high word through the
 * pointer when given, the last error cleared when the low word is 0xFFFFFFFF; or INVALID_FILE_SIZE. */
void xapi_bridge_GetFileSize(void)
{
    uint32_t high_ptr = arg(1);
    int64_t size;

    if (!size_of(arg(0), &size)) {
        ret(0xFFFFFFFFu, 2);
        return;
    }
    if (high_ptr)
        guest_write32(high_ptr, (uint32_t)((uint64_t)size >> 32));
    if ((uint32_t)size == 0xFFFFFFFFu)
        s_last_error = ERROR_SUCCESS_;
    ret((uint32_t)size, 2);
}

/* GetFileTime(hFile, lpCreationTime, lpLastAccessTime, lpLastWriteTime): four arguments; TRUE with
 * each date written where a pointer is given, or FALSE with the last error. */
void xapi_bridge_GetFileTime(void)
{
    sys_file *file = file_of(arg(0));
    uint64_t dates[3];
    sys_error error;
    int i;

    error = file ? sys_file_times(file, &dates[0], &dates[1], &dates[2]) : SYS_ERR_INVALID;
    if (error != SYS_OK) {
        s_last_error = file ? error_of(error) : ERROR_INVALID_HANDLE_;
        ret(0, 4);
        return;
    }
    for (i = 0; i < 3; i++)
        if (arg(1 + i))
            guest_write64(arg(1 + i), dates[i]);
    ret(1, 4);
}

/* CancelIo(hFile): one argument. The XDK's takes the file's requests not yet started off the disk's
 * queue; here none is ever waiting, so there is nothing to take. TRUE for a file, FALSE with the last
 * error for any other handle. */
void xapi_bridge_CancelIo(void)
{
    if (!file_of(arg(0))) {
        s_last_error = ERROR_INVALID_HANDLE_;
        ret(0, 1);
        return;
    }
    ret(1, 1);
}

/* GetOverlappedResult(hFile, lpOverlapped, lpNumberOfBytesTransferred, bWait): four arguments. A
 * request still pending is FALSE with ERROR_IO_INCOMPLETE; a done one writes the bytes moved and is
 * TRUE, or FALSE with the request's error when its status is one (ERROR_HANDLE_EOF for a read at the
 * end of the file). The file handle is not looked at, as in the XDK's. No request of the port's stays
 * pending, so one found pending was never started (its ReadFile failed, or the game filled the
 * OVERLAPPED itself): asked to wait, the XDK's would wait for ever on the event; this says incomplete
 * and logs it. */
void xapi_bridge_GetOverlappedResult(void)
{
    uint32_t overlapped = arg(1), moved_out = arg(2), wait = arg(3);
    uint32_t status = guest32(overlapped + OVERLAPPED_INTERNAL);
    static int logged;

    if (status == STATUS_PENDING_) {
        if (wait && !logged++)
            fprintf(stderr, "[XAPI] GetOverlappedResult: asked to wait for a request that was never"
                    " started (file 0x%08X)\n", arg(0));
        s_last_error = ERROR_IO_INCOMPLETE_;
        ret(0, 4);
        return;
    }
    guest_write32(moved_out, guest32(overlapped + OVERLAPPED_INTERNAL_HIGH));
    if ((int32_t)status < 0) {
        s_last_error = error_of_status(status);
        ret(0, 4);
        return;
    }
    ret(1, 4);
}

/* CreateEventA(lpEventAttributes, bManualReset, bInitialState, lpName): four arguments; the event's
 * handle with the last error cleared, or 0 with the last error set. For the game's nameless events,
 * which it puts in the OVERLAPPED of its reads and never waits on itself: recomp_manual.c hands the
 * movie player's, and any named one, to the XDK's body (xapi_KernelEvent). */
void xapi_bridge_CreateEventA(void)
{
    uint32_t handle = 0;
    int slot;

    sys_lock();
    for (slot = 0; slot < EVENTS_MAX && !handle; slot++)
        if (!s_events[slot].used) {
            s_events[slot].used = 1;
            s_events[slot].set = arg(2) != 0;
            handle = HANDLE_EVENT | (uint32_t)(slot + 1);
        }
    sys_unlock();
    if (!handle)
        fprintf(stderr, "[XAPI] CreateEventA: the %d events of the port are all taken\n", EVENTS_MAX);
    s_last_error = handle ? ERROR_SUCCESS_ : ERROR_TOO_MANY_OPEN_FILES_;
    ret(handle, 4);
}

/* CloseHandle(hObject): one argument; TRUE, or FALSE with the last error. For a handle of the
 * port's only: recomp_manual.c hands the kernel's to the XDK's body. */
void xapi_bridge_CloseHandle(void)
{
    uint32_t handle = arg(0);
    int slot = slot_of(handle, HANDLE_FILE, FILES_MAX);
    sys_file *file = NULL;
    int closed = 0;

    sys_lock();
    if (slot >= 0) {
        file = s_files[slot];
        s_files[slot] = NULL;
        closed = file != NULL;
    } else {
        slot = slot_of(handle, HANDLE_EVENT, EVENTS_MAX);
        if (slot >= 0 && s_events[slot].used) {
            s_events[slot].used = 0;
            closed = 1;
        }
    }
    sys_unlock();
    if (file)
        sys_file_close(file);
    if (tracing())
        fprintf(stderr, "[XAPI] CloseHandle(0x%08X)%s\n", handle, closed ? "" : " -> not open");
    if (!closed)
        s_last_error = ERROR_INVALID_HANDLE_;
    ret((uint32_t)closed, 1);
}

/* XAPI's XapiTouchDirectoryTimestamp(lpDirectory), which its XCreateSaveGame calls for a save game
 * opened again: one argument; sets the directory's last write date to now. The XDK's opens the
 * directory with CreateFileA and sets the date with the kernel on that handle, which a handle of the
 * port's cannot be given to; so the port answers the function itself. eax is what the XDK's leaves:
 * CloseHandle's TRUE, or the INVALID_HANDLE_VALUE of the open that failed. */
void xapi_bridge_TouchDirectoryTimestamp(void)
{
    const char *path = host(arg(0));

    if (!arg(0) || !sys_dir_exists(path)) {
        s_last_error = ERROR_PATH_NOT_FOUND_;
        ret(INVALID_HANDLE_VALUE_, 1);
        return;
    }
    sys_path_set_written(path, clock_SystemTime());
    s_last_error = ERROR_SUCCESS_;
    ret(1, 1);
}

/* ── Strings ─────────────────────────────────────────────────────────────────────────────────────── */

/* lstrcpyA(lpString1, lpString2): two arguments; copies the string and its terminator, returns the
 * destination. The XDK's returns NULL when the copy faults; a null pointer is the fault met here. */
void xapi_bridge_lstrcpyA(void)
{
    uint32_t to = arg(0), from = arg(1);

    if (!to || !from) {
        ret(0, 2);
        return;
    }
    memmove(host(to), host(from), strlen(host(from)) + 1);
    ret(to, 2);
}

/* lstrcpynA(lpString1, lpString2, iMaxLength): three arguments; copies at most iMaxLength - 1
 * characters and always ends them with a terminator; nothing is written when iMaxLength is 0.
 * Returns the destination. */
void xapi_bridge_lstrcpynA(void)
{
    uint32_t to = arg(0), from = arg(1), count = arg(2);
    const char *src;
    char *dst;

    if (!to || !from) {
        ret(0, 3);
        return;
    }
    src = host(from);
    dst = host(to);
    if (count) {
        while (count && *src) {
            *dst++ = *src++;
            count--;
        }
        if (!count)
            dst--;                        /* the buffer is full: the last character gives way */
        *dst = 0;
    }
    ret(to, 3);
}

/* lstrcatA(lpString1, lpString2): two arguments; appends the second string, its terminator too.
 * Returns where it was appended, the first string's old end: that is what the XDK's leaves in eax,
 * not the destination the PC's returns. */
void xapi_bridge_lstrcatA(void)
{
    uint32_t to = arg(0), from = arg(1), end;

    if (!to || !from) {
        ret(0, 2);
        return;
    }
    end = to + (uint32_t)strlen(host(to));
    memmove(host(end), host(from), strlen(host(from)) + 1);
    ret(end, 2);
}

#define FORMAT_MAX 1024

static void put_wide(uint16_t *out, size_t *length, uint32_t character)
{
    if (*length < FORMAT_MAX - 1)
        out[(*length)++] = (uint16_t)character;
}

/* wsprintfW(lpOut, lpFmt, ...): cdecl, the caller pops; formats a wide string and returns its length
 * in characters. The XDK's hands it to the C runtime's vswprintf; the game passes it L"%hs " and
 * L"%d:" (the save games' names and dates). Answered: %d %i %u %x %X %c %s and %%, with the - and 0
 * flags, a width, a precision for a string, and the h, l and w sizes (%hs and %S a narrow string, %s
 * and %ls a wide one). Any other conversion is copied as it stands and logged. */
void xapi_bridge_wsprintfW(void)
{
    static const char digits_lower[] = "0123456789abcdef", digits_upper[] = "0123456789ABCDEF";
    uint32_t out_va = arg(0), args = g_esp + 4u + 8u;
    const uint8_t *format = host(arg(1));
    uint16_t out[FORMAT_MAX], field[FORMAT_MAX];
    size_t length = 0, count, i;

    for (;; format += 2) {
        uint32_t c = (uint32_t)format[0] | (uint32_t)format[1] << 8, value, base;
        int left = 0, zero = 0, narrow = 0, wide = 0, negative = 0, precision = -1;
        const uint8_t *start = format;
        const char *digits = digits_lower;
        size_t width = 0;

        if (!c)
            break;
        if (c != '%') {
            put_wide(out, &length, c);
            continue;
        }
#define NEXT() (format += 2, c = (uint32_t)format[0] | (uint32_t)format[1] << 8)
        for (NEXT(); c == '-' || c == '0'; NEXT())
            if (c == '-')
                left = 1;
            else
                zero = 1;
        for (; c >= '0' && c <= '9'; NEXT())
            width = width * 10 + (c - '0');
        if (c == '.')
            for (precision = 0, NEXT(); c >= '0' && c <= '9'; NEXT())
                precision = precision * 10 + (int)(c - '0');
        for (; c == 'h' || c == 'l' || c == 'w'; NEXT())
            if (c == 'h')
                narrow = 1;
            else
                wide = 1;
#undef NEXT
        count = 0;
        switch (c) {
            case '%':
                field[count++] = '%';
                break;
            case 'c':
            case 'C':
                value = guest32(args);
                args += 4;
                field[count++] = (uint16_t)(narrow || (c == 'C' && !wide) ? value & 0xFF : value);
                break;
            case 's':
            case 'S':
                value = guest32(args);
                args += 4;
                if (!value) {
                    static const char null[] = "(null)";
                    for (i = 0; null[i]; i++)
                        field[count++] = (uint16_t)null[i];
                } else if (narrow || (c == 'S' && !wide)) {
                    const uint8_t *s = host(value);
                    for (i = 0; s[i] && count < FORMAT_MAX - 1 && (precision < 0 || (int)i < precision); i++)
                        field[count++] = s[i];
                } else {
                    const uint8_t *s = host(value);
                    for (i = 0; (s[2 * i] || s[2 * i + 1]) && count < FORMAT_MAX - 1
                                && (precision < 0 || (int)i < precision); i++)
                        field[count++] = (uint16_t)(s[2 * i] | s[2 * i + 1] << 8);
                }
                zero = 0;
                break;
            case 'd':
            case 'i':
            case 'u':
            case 'x':
            case 'X': {
                uint16_t reversed[16];
                size_t n = 0;

                value = guest32(args);
                args += 4;
                if (narrow)
                    value = c == 'd' || c == 'i' ? (uint32_t)(int32_t)(int16_t)value : value & 0xFFFF;
                if ((c == 'd' || c == 'i') && (int32_t)value < 0) {
                    negative = 1;
                    value = 0u - value;
                }
                base = c == 'x' || c == 'X' ? 16 : 10;
                if (c == 'X')
                    digits = digits_upper;
                do {
                    reversed[n++] = (uint16_t)digits[value % base];
                    value /= base;
                } while (value);
                if (negative)
                    field[count++] = '-';
                if (zero && !left)
                    for (i = n + (size_t)negative; i < width && count < FORMAT_MAX - 16; i++)
                        field[count++] = '0';
                while (n)
                    field[count++] = reversed[--n];
                break;
            }
            default: {
                static int logged;

                if (!logged++)
                    fprintf(stderr, "[XAPI] wsprintfW: conversion '%c' not answered\n", (int)c);
                for (; start <= format && (start[0] || start[1]); start += 2)
                    field[count++] = (uint16_t)(start[0] | start[1] << 8);
                if (!c)
                    format -= 2;          /* the format ended inside the conversion */
                break;
            }
        }
        for (i = count; !left && i < width; i++)
            put_wide(out, &length, ' ');
        for (i = 0; i < count; i++)
            put_wide(out, &length, field[i]);
        for (i = count; left && i < width; i++)
            put_wide(out, &length, ' ');
    }
    out[length] = 0;
    memcpy(host(out_va), out, (length + 1) * 2);
    ret((uint32_t)length, 0);
}

/* ── Dates ───────────────────────────────────────────────────────────────────────────────────────── */

/* FileTimeToSystemTime(lpFileTime, lpSystemTime): two arguments; always TRUE. The date's 100 ns
 * units since 1601-01-01 as a SYSTEMTIME: wYear, wMonth, wDayOfWeek (0 is Sunday), wDay, wHour,
 * wMinute, wSecond, wMilliseconds. The XDK's asks the kernel's RtlTimeToTimeFields; this is the same
 * count, done here. 1601 opens a 400 year cycle of the calendar, so the years fall out by division. */
static void system_time_write(uint32_t out, uint64_t date)
{
    static const uint8_t month_days[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
    uint64_t in_day = date % 864000000000ull;
    uint32_t days = (uint32_t)(date / 864000000000ull), weekday = (days + 1) % 7;
    uint32_t cycles = days / 146097, centuries, fours, years, year, month, length;
    uint32_t milliseconds = (uint32_t)(in_day / 10000u);
    int leap;

    days %= 146097;
    centuries = days / 36524;
    if (centuries == 4)
        centuries = 3;                    /* the cycle's last day, the 366th of its last year */
    days -= centuries * 36524;
    fours = days / 1461;
    days %= 1461;
    years = days / 365;
    if (years == 4)
        years = 3;                        /* the leap year's last day */
    days -= years * 365;
    year = 1601 + cycles * 400 + centuries * 100 + fours * 4 + years;
    leap = years == 3 && (fours != 24 || centuries == 3);
    for (month = 0; month < 11; month++) {
        length = month_days[month] + (month == 1 && leap ? 1u : 0u);
        if (days < length)
            break;
        days -= length;
    }
    guest_write16(out + 0, year);
    guest_write16(out + 2, month + 1);
    guest_write16(out + 4, weekday);
    guest_write16(out + 6, days + 1);
    guest_write16(out + 8, milliseconds / 3600000u);
    guest_write16(out + 10, milliseconds / 60000u % 60u);
    guest_write16(out + 12, milliseconds / 1000u % 60u);
    guest_write16(out + 14, milliseconds % 1000u);
}

/* FileTimeToSystemTime itself: the count above, of the date it is handed. */
void xapi_bridge_FileTimeToSystemTime(void)
{
    system_time_write(arg(1), guest64(arg(0)));
    ret(1, 2);
}

/* GetLocalTime(lpSystemTime): one argument; the local date and time now as a SYSTEMTIME. The XDK's
 * takes the system time less the bias of the time zone in the console's settings; the port's local
 * time is the host's (Sebas, 29-11-2026: "del host"), which is also where xboxrecomp's kernel layer
 * took those settings from. eax is left the pointer, as the XDK's leaves it. */
void xapi_bridge_GetLocalTime(void)
{
    uint32_t out = arg(0);

    system_time_write(out, clock_SystemTime() + (uint64_t)sys_time_local_offset());
    ret(out, 1);
}

/* FileTimeToLocalFileTime(lpFileTime, lpLocalFileTime): two arguments; always TRUE. The date moved
 * by the local time's offset now, not by the one in force at that date, as the XDK's does. */
void xapi_bridge_FileTimeToLocalFileTime(void)
{
    guest_write64(arg(1), guest64(arg(0)) + (uint64_t)sys_time_local_offset());
    ret(1, 2);
}

/* ── The disk and the memory units ───────────────────────────────────────────────────────────────── */

/* XSetFileCacheSize(dwCacheSize): one argument; TRUE. The console's file system cache is no part of
 * the port: the host's caches its files. */
void xapi_bridge_XSetFileCacheSize(void)
{
    ret(1, 1);
}

/* XGetDiskClusterSizeA(lpRootPathName): one argument; the bytes of a cluster of the drive, FATX's
 * 16 KB, or 0 with ERROR_PATH_NOT_FOUND when the root is not there. */
void xapi_bridge_XGetDiskClusterSizeA(void)
{
    if (!arg(0) || !sys_dir_exists(host(arg(0)))) {
        s_last_error = ERROR_PATH_NOT_FOUND_;
        ret(0, 1);
        return;
    }
    ret(DISK_CLUSTER, 1);
}

/* GetDiskFreeSpaceExA(lpRootPathName, lpFreeBytesAvailableToCaller, lpTotalNumberOfBytes,
 * lpTotalNumberOfFreeBytes): four arguments; TRUE with each 64-bit count written where a pointer is
 * given, in whole clusters as the console counts them; FALSE with ERROR_PATH_NOT_FOUND when the root
 * is not there. The counts are the host disk's that holds the root. */
void xapi_bridge_GetDiskFreeSpaceExA(void)
{
    uint64_t free_bytes, total_bytes;
    sys_error error;

    if (!arg(0) || !sys_dir_exists(host(arg(0)))) {
        s_last_error = ERROR_PATH_NOT_FOUND_;
        ret(0, 4);
        return;
    }
    error = sys_disk_space(host(arg(0)), &free_bytes, &total_bytes);
    if (error != SYS_OK) {
        s_last_error = error_of(error);
        ret(0, 4);
        return;
    }
    free_bytes -= free_bytes % DISK_CLUSTER;
    total_bytes -= total_bytes % DISK_CLUSTER;
    if (arg(1))
        guest_write64(arg(1), free_bytes);
    if (arg(2))
        guest_write64(arg(2), total_bytes);
    if (arg(3))
        guest_write64(arg(3), free_bytes);
    ret(1, 4);
}

/* XMUNameFromDriveLetter(chDrive, lpName, cchName): three arguments; the Win32 error. The XDK's
 * answers ERROR_INVALID_DRIVE for a drive no memory unit is mounted on, and none ever is
 * (input_bridge.c: XMountMUA mounts nothing). */
void xapi_bridge_XMUNameFromDriveLetter(void)
{
    ret(ERROR_INVALID_DRIVE_, 3);
}
