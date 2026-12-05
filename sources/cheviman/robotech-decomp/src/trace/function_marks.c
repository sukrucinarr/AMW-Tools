/**
 *    Name:        function_marks.c
 *    Description: which functions ran: their marks, and the file they are written to as the program ends
 *    Version:     0.1.0
 *    Created:     30-11-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    Only in the build ROBOTECH_TRACE_FUNCTIONS=ON makes (src/trace/trace.cmake). penter.asm marks each
 *    function as it starts; tools/function_runs.py reads the file and tells the names by the linker's map.
 *
 *    ROBOTECH_FUNCTION_RUNS=<file> names the file; without it nothing is written. It is written once the
 *    program's other threads are gone: Windows calls the image's thread-local callbacks as the process
 *    ends, after exit() and its handlers, and when ExitProcess is called without them. Not when a fault or
 *    another program ends it: then there is no file, and the tool takes that run as failed. A run that
 *    ended before its last frame with ExitProcess does leave one, so the file alone does not say that the
 *    run was whole; that is scenario.py's to tell.
 *
 *    The file is text:
 *        function runs 1                      its version
 *        image <time stamp> <size>            of the executable's header, to tell it is the map's
 *        <offset in the image>                one a line: where the hook returns to, in a function that ran
 *        end <count>                          how many there are: without this line the file is cut short
 */
#include <windows.h>

/* Past the end of the code of the traced build (15 MB or so); what is not touched takes no memory. The
 * marks are part of the image, so they are there before any function runs. */
#define FUNCTION_MARKS  (64u << 20)

unsigned char function_marks[FUNCTION_MARKS];

extern IMAGE_DOS_HEADER __ImageBase;

static const IMAGE_NT_HEADERS *image_headers(void)
{
    return (const IMAGE_NT_HEADERS *)((const unsigned char *)&__ImageBase + __ImageBase.e_lfanew);
}

/* Where the image's code ends, as an offset in it. */
static DWORD code_end(void)
{
    const IMAGE_NT_HEADERS *headers = image_headers();
    const IMAGE_SECTION_HEADER *section = IMAGE_FIRST_SECTION(headers);
    DWORD end = 0;
    WORD n;

    for (n = 0; n < headers->FileHeader.NumberOfSections; n++, section++)
        if ((section->Characteristics & IMAGE_SCN_MEM_EXECUTE) != 0
            && section->VirtualAddress + section->Misc.VirtualSize > end)
            end = section->VirtualAddress + section->Misc.VirtualSize;
    return end;
}

/* ── The file ────────────────────────────────────────────────────────────────────────────────────── */

/* Written with Windows' own calls: by then the C library may have closed what it had open. */
static HANDLE s_file;
static char s_text[4096];
static DWORD s_used;
static BOOL s_failed;

static void flush_text(void)
{
    DWORD written;

    if (s_used && (!WriteFile(s_file, s_text, s_used, &written, NULL) || written != s_used))
        s_failed = TRUE;
    s_used = 0;
}

static void put_text(const char *text)
{
    while (*text) {
        if (s_used == sizeof s_text)
            flush_text();
        s_text[s_used++] = *text++;
    }
}

static void put_hex(DWORD value)
{
    char text[9];
    int n;

    for (n = 7; n >= 0; n--, value >>= 4)
        text[n] = "0123456789ABCDEF"[value & 15];
    text[8] = 0;
    put_text(text);
}

static void write_marks(void)
{
    static char path[32768];
    DWORD length = GetEnvironmentVariableA("ROBOTECH_FUNCTION_RUNS", path, sizeof path);
    const IMAGE_NT_HEADERS *headers = image_headers();
    DWORD end = code_end(), offset, count = 0;

    if (!length || length >= sizeof path)
        return;
    s_file = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (s_file == INVALID_HANDLE_VALUE)
        return;
    put_text("function runs 1\nimage ");
    put_hex(headers->FileHeader.TimeDateStamp);
    put_text(" ");
    put_hex(headers->OptionalHeader.SizeOfImage);
    put_text("\n");
    for (offset = 0; offset < end; offset++)
        if (function_marks[offset]) {
            put_hex(offset);
            put_text("\n");
            count++;
        }
    /* (a disk that filled up leaves the file without its last line) */
    flush_text();
    if (!s_failed) {
        put_text("end ");
        put_hex(count);
        put_text("\n");
        flush_text();
    }
    CloseHandle(s_file);
}

/* ── When ────────────────────────────────────────────────────────────────────────────────────────── */

static void NTAPI on_process(PVOID module, DWORD reason, PVOID reserved)
{
    (void)module;
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH && code_end() > FUNCTION_MARKS) {
        /* a mark past the last one would be written over something else */
        OutputDebugStringA("function_marks.c: the code is past the last mark, make FUNCTION_MARKS larger\n");
        TerminateProcess(GetCurrentProcess(), 3);
    }
    if (reason == DLL_PROCESS_DETACH)
        write_marks();
}

/* The image's list of thread-local callbacks: the linker takes its sections .CRT$XL? in order. The first
 * of these two makes it keep the list, and the second this entry. */
#pragma comment(linker, "/INCLUDE:_tls_used")
#pragma comment(linker, "/INCLUDE:function_marks_callback")
#pragma section(".CRT$XLF", long, read)
__declspec(allocate(".CRT$XLF")) extern const PIMAGE_TLS_CALLBACK function_marks_callback;
const PIMAGE_TLS_CALLBACK function_marks_callback = on_process;
