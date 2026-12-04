"""Sample the native desktop process tree while verify-windows.mjs changes phases."""
from ctypes import Structure, WinDLL, byref, c_byte, c_size_t, c_void_p, sizeof
from ctypes import wintypes as win
import json
from pathlib import Path
import re
import sys
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stage2d_benchmark import CounterItem, DedicatedMemory, ProcessMemory


class Entry(Structure):
    _fields_ = [("size", win.DWORD), ("usage", win.DWORD), ("pid", win.DWORD), ("heap", c_size_t),
                ("module", win.DWORD), ("threads", win.DWORD), ("parent", win.DWORD),
                ("priority", win.LONG), ("flags", win.DWORD), ("name", win.WCHAR * 260)]


class Processes:
    def __init__(self):
        self.kernel = WinDLL("kernel32")
        self.kernel.CreateToolhelp32Snapshot.argtypes = (win.DWORD, win.DWORD)
        self.kernel.CreateToolhelp32Snapshot.restype = win.HANDLE
        self.kernel.Process32FirstW.argtypes = (win.HANDLE, c_void_p)
        self.kernel.Process32NextW.argtypes = (win.HANDLE, c_void_p)
        self.kernel.CloseHandle.argtypes = (win.HANDLE,)
        self.kernel.OpenProcess.argtypes = (win.DWORD, win.BOOL, win.DWORD)
        self.kernel.OpenProcess.restype = win.HANDLE
        self.memory = WinDLL("psapi").GetProcessMemoryInfo
        self.memory.argtypes = (win.HANDLE, c_void_p, win.DWORD)

    def tree(self, root):
        snapshot = self.kernel.CreateToolhelp32Snapshot(2, 0)
        if snapshot == c_void_p(-1).value:
            return {}
        entry = Entry()
        entry.size = sizeof(entry)
        all_processes = {}
        try:
            active = self.kernel.Process32FirstW(snapshot, byref(entry))
            while active:
                all_processes[entry.pid] = (entry.parent, entry.name.lower())
                active = self.kernel.Process32NextW(snapshot, byref(entry))
        finally:
            self.kernel.CloseHandle(snapshot)
        if root not in all_processes:
            return {}
        tree = {root: all_processes[root][1]}
        while True:
            descendants = {pid: name for pid, (parent, name) in all_processes.items() if parent in tree and pid not in tree}
            if not descendants:
                return tree
            tree.update(descendants)

    def resident(self, pid):
        handle = self.kernel.OpenProcess(0x1010, False, pid)
        if not handle:
            return 0
        try:
            usage = ProcessMemory()
            usage.size = sizeof(usage)
            return (usage.working_set or 0) if self.memory(handle, byref(usage), usage.size) else 0
        finally:
            self.kernel.CloseHandle(handle)


def dedicated(gpu, pids):
    if gpu is None or gpu.pdh.PdhCollectQueryData(gpu.query):
        return None
    size, count = win.DWORD(), win.DWORD()
    gpu.pdh.PdhGetFormattedCounterArrayW(gpu.counter, 0x400, byref(size), byref(count), None)
    if not size.value:
        return None
    buffer = (c_byte * size.value)()
    if gpu.pdh.PdhGetFormattedCounterArrayW(gpu.counter, 0x400, byref(size), byref(count), buffer):
        return None
    values = []
    for item in (CounterItem * count.value).from_buffer(buffer):
        match = re.match(r"pid_(\d+)_", item.name)
        if match and int(match[1]) in pids and item.data.status <= 1:
            values.append(item.data.value.large)
    return sum(values)


def bytes_in(folder):
    size = 0
    if folder.exists():
        for path in folder.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink():
                    size += path.stat().st_size
            except FileNotFoundError:
                continue
    return size


def main():
    root, directory = int(sys.argv[1]), Path(sys.argv[2])
    processes = Processes()
    try:
        gpu = DedicatedMemory()
    except OSError:
        gpu = None
    started = monotonic()
    try:
        with (directory / "performance.jsonl").open("w", encoding="utf-8") as output:
            while tree := processes.tree(root):
                try:
                    phase = (directory / "phase.txt").read_text().strip()
                except FileNotFoundError:
                    phase = "startup"
                resident = {}
                for pid, name in tree.items():
                    resident[name] = resident.get(name, 0) + processes.resident(pid)
                sample = {"seconds": monotonic() - started, "phase": phase, "working_sets": resident,
                          "dedicated_gpu": dedicated(gpu, tree),
                          "temporary_bytes": bytes_in(directory / "temp")}
                output.write(json.dumps(sample) + "\n")
                output.flush()
                sleep(.2)
    finally:
        if gpu is not None:
            gpu.close()


if __name__ == "__main__":
    main()
