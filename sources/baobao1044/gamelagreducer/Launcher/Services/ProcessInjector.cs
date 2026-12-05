using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;

namespace GameLagReducer.Services;

/// <summary>
/// Injects a DLL into a target process by:
/// 1. CreateProcess with CREATE_SUSPENDED (game starts paused)
/// 2. VirtualAllocEx a buffer in the target for the DLL path string
/// 3. WriteProcessMemory the DLL path into the buffer
/// 4. CreateRemoteThread calling LoadLibraryW with the buffer as argument
/// 5. Wait for the thread (LoadLibrary returns) — DLL is now loaded
/// 6. ResumeThread to let the game run with the hook active
///
/// This is the classic "LoadLibrary injection" technique. No external dependency.
/// </summary>
public static class ProcessInjector
{
    // ---- Win32 constants ----
    private const uint CREATE_SUSPENDED = 0x00000004;
    private const uint CREATE_UNICODE_ENVIRONMENT = 0x00000400;
    private const uint MEM_COMMIT = 0x00001000;
    private const uint MEM_RESERVE = 0x00002000;
    private const uint PAGE_READWRITE = 0x04;
    private const uint INFINITE = 0xFFFFFFFF;

    // ---- Win32 structs ----
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct STARTUPINFO
    {
        public int cb;
        public string lpReserved;
        public string lpDesktop;
        public string lpTitle;
        public uint dwX, dwY, dwXSize, dwYSize;
        public uint dwXCountChars, dwYCountChars;
        public uint dwFillAttribute;
        public uint dwFlags;
        public short wShowWindow;
        public short cbReserved2;
        public IntPtr lpReserved2;
        public IntPtr hStdInput, hStdOutput, hStdError;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct PROCESS_INFORMATION
    {
        public IntPtr hProcess;
        public IntPtr hThread;
        public uint dwProcessId;
        public uint dwThreadId;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct SECURITY_ATTRIBUTES
    {
        public int nLength;
        public IntPtr lpSecurityDescriptor;
        public bool bInheritHandle;
    }

    // ---- Win32 imports ----
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CreateProcessW(
        string lpApplicationName, string lpCommandLine, IntPtr lpProcessAttributes,
        IntPtr lpThreadAttributes, bool bInheritHandles, uint dwCreationFlags,
        IntPtr lpEnvironment, string lpCurrentDirectory,
        ref STARTUPINFO lpStartupInfo, out PROCESS_INFORMATION lpProcessInformation);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr VirtualAllocEx(IntPtr hProcess, IntPtr lpAddress,
        uint dwSize, uint flAllocationType, uint flProtect);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool VirtualFreeEx(IntPtr hProcess, IntPtr lpAddress,
        uint dwSize, uint dwFreeType);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool WriteProcessMemory(IntPtr hProcess, IntPtr lpBaseAddress,
        byte[] lpBuffer, uint nSize, out int lpNumberOfBytesWritten);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr GetProcAddress(IntPtr hModule, string lpProcName);

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr GetModuleHandleW(string lpModuleName);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr CreateRemoteThread(IntPtr hProcess, IntPtr lpThreadAttributes,
        uint dwStackSize, IntPtr lpStartAddress, IntPtr lpParameter,
        uint dwCreationFlags, out uint lpThreadId);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint WaitForSingleObject(IntPtr hHandle, uint dwMilliseconds);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint ResumeThread(IntPtr hThread);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool CloseHandle(IntPtr hObject);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetExitCodeThread(IntPtr hThread, out uint lpExitCode);

    // ---- Public API ----

    /// <summary>
    /// Result of an injection attempt. Carries the process id (for monitoring)
    /// and an error message if injection failed.
    /// </summary>
    public class InjectionResult
    {
        public bool Success { get; init; }
        public uint ProcessId { get; init; }
        public IntPtr ProcessHandle { get; init; }
        public string? Error { get; init; }

        public static InjectionResult Ok(uint pid, IntPtr hProcess) => new()
        {
            Success = true, ProcessId = pid, ProcessHandle = hProcess,
        };

        public static InjectionResult Fail(string error) => new() { Success = false, Error = error };
    }

    /// <summary>
    /// Launches a game with a DLL injected. The game starts suspended, the DLL is
    /// loaded via LoadLibrary in a remote thread, then the main thread is resumed.
    /// </summary>
    /// <param name="executablePath">Absolute path to the game .exe.</param>
    /// <param name="workingDirectory">Working directory for the game.</param>
    /// <param name="arguments">Extra command-line arguments (may be empty).</param>
    /// <param name="dllPath">Absolute path to the DLL to inject.</param>
    /// <returns>Injection result with process id + handle (for monitoring), or error.</returns>
    public static InjectionResult LaunchWithInjection(
        string executablePath, string workingDirectory, string arguments, string dllPath)
    {
        if (!File.Exists(executablePath))
            return InjectionResult.Fail($"Game executable not found: {executablePath}");
        if (!File.Exists(dllPath))
            return InjectionResult.Fail($"HookDll not found: {dllPath}. Build HookDll first (see README).");

        // Quote paths in the command line so spaces don't break parsing.
        var commandLine = $"\"{executablePath}\"";
        if (!string.IsNullOrWhiteSpace(arguments))
            commandLine += " " + arguments;

        var si = new STARTUPINFO { cb = Marshal.SizeOf<STARTUPINFO>() };

        // 1. Create the game process suspended so we can inject before it runs.
        if (!CreateProcessW(
            executablePath, commandLine, IntPtr.Zero, IntPtr.Zero, false,
            CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
            IntPtr.Zero, workingDirectory, ref si, out var pi))
        {
            var err = new Win32Exception(Marshal.GetLastWin32Error()).Message;
            return InjectionResult.Fail($"CreateProcess failed: {err}");
        }

        try
        {
            // 2. Allocate memory in the target process for the DLL path (UTF-16).
            var dllPathW = dllPath + "\0";
            var bytes = System.Text.Encoding.Unicode.GetBytes(dllPathW);
            var remoteBuf = VirtualAllocEx(pi.hProcess, IntPtr.Zero, (uint)bytes.Length,
                MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
            if (remoteBuf == IntPtr.Zero)
            {
                var err = new Win32Exception(Marshal.GetLastWin32Error()).Message;
                return InjectionResult.Fail($"VirtualAllocEx failed: {err}");
            }

            try
            {
                // 3. Write the DLL path into the target process memory.
                if (!WriteProcessMemory(pi.hProcess, remoteBuf, bytes, (uint)bytes.Length, out _))
                {
                    var err = new Win32Exception(Marshal.GetLastWin32Error()).Message;
                    return InjectionResult.Fail($"WriteProcessMemory failed: {err}");
                }

                // 4. Get LoadLibraryW address from kernel32 (same address in any process on modern Windows).
                var kernel32 = GetModuleHandleW("kernel32.dll");
                var loadLibraryAddr = GetProcAddress(kernel32, "LoadLibraryW");
                if (loadLibraryAddr == IntPtr.Zero)
                    return InjectionResult.Fail("GetProcAddress(LoadLibraryW) failed.");

                // 5. Create a remote thread that calls LoadLibraryW(dllPath).
                var hThread = CreateRemoteThread(pi.hProcess, IntPtr.Zero, 0,
                    loadLibraryAddr, remoteBuf, 0, out _);
                if (hThread == IntPtr.Zero)
                {
                    var err = new Win32Exception(Marshal.GetLastWin32Error()).Message;
                    return InjectionResult.Fail($"CreateRemoteThread failed: {err}");
                }

                try
                {
                    // 6. Wait for LoadLibrary to return (DLL is now loaded + DllMain called).
                    WaitForSingleObject(hThread, INFINITE);

                    // Check the exit code — LoadLibrary returns the module handle (non-zero on success).
                    if (!GetExitCodeThread(hThread, out var exitCode) || exitCode == 0)
                        return InjectionResult.Fail("LoadLibraryW returned 0 — DLL failed to load. Check hook.log.");
                }
                finally
                {
                    CloseHandle(hThread);
                }
            }
            finally
            {
                // Free the remote buffer regardless of success.
                VirtualFreeEx(pi.hProcess, remoteBuf, 0, 0x8000 /* MEM_RELEASE */);
            }

            // 7. Resume the main thread — game now runs with the hook active.
            ResumeThread(pi.hThread);

            // We keep the process handle open so the caller can wait for exit.
            // The caller is responsible for closing it.
            return InjectionResult.Ok(pi.dwProcessId, pi.hProcess);
        }
        catch (Exception ex)
        {
            // On any unexpected error, kill the suspended process to avoid a zombie.
            try { Process.GetProcessById((int)pi.dwProcessId)?.Kill(); } catch { }
            CloseHandle(pi.hThread);
            CloseHandle(pi.hProcess);
            return InjectionResult.Fail($"Injection exception: {ex.Message}");
        }
    }

    /// <summary>
    /// Waits for the injected process to exit. Returns true if it exited normally.
    /// </summary>
    public static bool WaitForExit(IntPtr processHandle, uint timeoutMs = INFINITE)
    {
        return WaitForSingleObject(processHandle, timeoutMs) == 0; // WAIT_OBJECT_0
    }

    /// <summary>
    /// Closes a process handle returned by LaunchWithInjection.
    /// </summary>
    public static void CloseProcessHandle(IntPtr processHandle)
    {
        if (processHandle != IntPtr.Zero) CloseHandle(processHandle);
    }
}
