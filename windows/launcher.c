// Console launcher for the relocatable Windows package. No shell or system Python.
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static wchar_t home[32768], python[32768], command[32768];

int wmain(void) {
    DWORD len = GetModuleFileNameW(NULL, home, 32768);
    if (!len || len >= 32000) return 2;
    wchar_t *end = wcsrchr(home, L'\\');
    if (!end) return 2;
    *end = 0;
    swprintf(python, 32768, L"%ls\\runtime\\python.exe", home);
    // Retain the original argument quoting from ShellExecute or subprocess.
    const wchar_t *tail = GetCommandLineW();
    int quoted = 0;
    while (*tail && (quoted || (*tail != ' ' && *tail != '\t'))) {
        if (*tail == '"') quoted = !quoted;
        tail++;
    }
    if (wcslen(tail) + 2 * len + 100 >= 32768) return 2;
    swprintf(command, 32768, L"\"%ls\" -I -B -X utf8 -u \"%ls\\app\\windows\\boot.py\"%ls", python, home, tail);
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    DWORD code = 1;
    if (CreateProcessW(python, command, NULL, NULL, TRUE, 0, NULL, home, &si, &pi)) {
        CloseHandle(pi.hThread);
        WaitForSingleObject(pi.hProcess, INFINITE);
        GetExitCodeProcess(pi.hProcess, &code);
        CloseHandle(pi.hProcess);
    } else {
        fwprintf(stderr,L"Cannot start the packaged Python runtime (Windows error %lu). Extract the entire ZIP first.\n", GetLastError());
    }
    if (code && !*tail) {
        fputs("\nMosaic Prep stopped. Press Enter to exit.\n",stderr);
        getchar();
    }
    return (int)code;
}
