"""Process-wide resident memory and monotonic timing for local task status."""
import ctypes
import os
from pathlib import Path
import sys
import time


if os.name == "nt":
    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("working", ctypes.c_size_t),
                    ("other", ctypes.c_size_t * 6)]


def resident_mib():
    """Sample the entire server. Do not substitute a lifetime peak for current RSS."""
    try:
        if os.name == "nt":
            counters = Counters()
            counters.size = ctypes.sizeof(counters)
            if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), counters.size):
                return round(counters.working / 2**20, 1)
        elif sys.platform.startswith("linux"):
            pages = int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1])
            return round(pages * os.sysconf("SC_PAGE_SIZE") / 2**20, 1)
    except (AttributeError, OSError, IndexError, ValueError):
        pass
    return None


class TaskMeter:
    def __init__(self):
        self.started = time.monotonic()
        self.final = None

    def sample(self):
        if self.final is not None:
            return self.final
        return {"elapsed_ms": int((time.monotonic() - self.started) * 1000), "server_rss_mib": resident_mib()}

    def finish(self):
        self.final = self.sample()
        return self.final
