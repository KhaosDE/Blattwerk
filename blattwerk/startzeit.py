"""Zeit seit dem Start des Programms, gemessen ab dem Anlegen des Prozesses."""

import sys
import time


def sekunden_seit_start():
    """None, wenn das Betriebssystem den Startzeitpunkt nicht verrät."""
    try:
        return _windows() if sys.platform == "win32" else _linux()
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def _windows():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    zeiten = [wintypes.FILETIME() for _ in range(4)]
    if not kernel.GetProcessTimes(kernel.GetCurrentProcess(), *map(ctypes.byref, zeiten)):
        return None
    start = (zeiten[0].dwHighDateTime << 32 | zeiten[0].dwLowDateTime) / 1e7 - 11644473600
    return time.time() - start


def _linux():
    import os

    with open("/proc/self/stat", encoding="utf-8") as datei:
        takte = int(datei.read().rsplit(")", 1)[1].split()[19])
    return time.clock_gettime(time.CLOCK_BOOTTIME) - takte / os.sysconf("SC_CLK_TCK")
