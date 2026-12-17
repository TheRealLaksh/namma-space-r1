"""Run a command at full processor speed while nobody is at the laptop.

Usage: python pipeline/full_speed.py <program> [arguments ...]

Windows slows down programs without a visible window when the laptop is idle. This asks for normal speed and above-normal
priority for this one command and the programs it starts. No power plan or system setting is changed.
"""
import ctypes
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

kernel = ctypes.WinDLL("kernel32", use_last_error=True)


class Throttling(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


def unthrottle(handle) -> None:
    state = Throttling(1, 1, 0)                                          # execution speed: controlled, throttling off
    kernel.SetProcessInformation(handle, 4, ctypes.byref(state), ctypes.sizeof(state))


class Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("base", ctypes.c_long), ("flags", wintypes.DWORD), ("exe", ctypes.c_char * 260)]


def family(root: int) -> set[int]:
    """The process and everything it has started."""
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot, entry, parents = kernel.CreateToolhelp32Snapshot(2, 0), Entry(), {}
    entry.dwSize = ctypes.sizeof(Entry)
    more = kernel.Process32First(wintypes.HANDLE(snapshot), ctypes.byref(entry))
    while more:
        parents[entry.pid] = entry.parent
        more = kernel.Process32Next(wintypes.HANDLE(snapshot), ctypes.byref(entry))
    kernel.CloseHandle(wintypes.HANDLE(snapshot))
    found, grown = {root}, True
    while grown:
        new = {p for p, q in parents.items() if q in found} - found
        grown = bool(new)
        found |= new
    return found


if __name__ == "__main__":
    kernel.SetThreadExecutionState(0x80000001)                           # the laptop stays awake while this runs
    kernel.OpenProcess.restype = wintypes.HANDLE
    unthrottle(wintypes.HANDLE(-1))
    command = [str(Path(sys.argv[1]).resolve()) if Path(sys.argv[1]).exists() else sys.argv[1], *sys.argv[2:]]
    child = subprocess.Popen(command, creationflags=subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
    done = set()
    while True:
        for pid in family(child.pid) - done:                             # a venv's python starts another python
            handle = kernel.OpenProcess(0x0200, False, pid)
            if handle:
                unthrottle(wintypes.HANDLE(handle))
                kernel.CloseHandle(wintypes.HANDLE(handle))
            done.add(pid)
        try:
            sys.exit(child.wait(timeout=0.5 if len(done) < 4 else 3))
        except subprocess.TimeoutExpired:
            pass
