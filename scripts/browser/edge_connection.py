"""Conservative Edge routing for an upstream CLI without Edge profile discovery.

Only a single live native host is accepted. The active registry supplies its
socket and PID; the Windows parent process chain must identify msedge.exe.
Browser profile files, cookies, and extension storage are not inspected.
"""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import tempfile

from .install import BINARY, ROOT


class EdgeNotConnected(RuntimeError):
    pass


def process_ancestry(pid):
    if os.name != "nt":
        raise RuntimeError("Edge routing currently supports Windows only.")

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.windll.kernel32
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError()
    processes = {}
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        valid = kernel.Process32FirstW(handle, ctypes.byref(entry))
        while valid:
            processes[entry.th32ProcessID] = (entry.szExeFile, entry.th32ParentProcessID)
            valid = kernel.Process32NextW(handle, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(handle)
    chain = []
    seen = set()
    while pid in processes and pid not in seen and len(chain) < 16:
        seen.add(pid)
        name, parent = processes[pid]
        chain.append({"pid": pid, "executable": name})
        pid = parent
    return chain


def edge_selector():
    directory = Path(tempfile.gettempdir()) / "open-browser-use"
    registry = directory / "active.json"
    if not registry.is_file():
        raise EdgeNotConnected("No native host is connected. Load Open Browser Use in the intended Edge profile first.")
    record = json.loads(registry.read_text(encoding="utf-8"))
    path = Path(record["socketPath"])
    if path.resolve().parent != directory.resolve() or path.suffix != ".sock":
        raise RuntimeError("Unexpected native host socket location; refusing automatic routing.")
    live = []
    for candidate in directory.glob("*.sock"):
        try:
            # CPython on Windows may not expose AF_UNIX even though the Go CLI
            # and Windows support these sockets. Use the actual upstream transport.
            result = subprocess.run([
                str(BINARY), "ping", "--socket", str(candidate),
                "--session-id", "webrobot-edge-discovery", "--timeout", "1s",
            ], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=5)
            if result.returncode == 0 and json.loads(result.stdout).get("result") == "pong":
                live.append(candidate)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    if len(live) != 1 or live[0].resolve() != path.resolve():
        raise RuntimeError("Edge routing requires exactly one live Open Browser Use host matching active.json; multiple hosts are not auto-selected.")
    chain = process_ancestry(int(record["pid"]))
    if not chain or chain[0]["executable"].lower() != "open-browser-use.exe":
        raise RuntimeError("The active registry PID is not the expected native host.")
    browser = next((item for item in chain[1:] if item["executable"].lower() in
                    ("msedge.exe", "chrome.exe", "firefox.exe")), None)
    if not browser or browser["executable"].lower() != "msedge.exe":
        raise RuntimeError("The active native host was not verified as an Edge child; refusing fallback to another browser.")
    return ["--socket", str(path)], {
        "routing": "single_native_host_with_verified_edge_parent",
        "native_host_pid": int(record["pid"]), "browser_pid": browser["pid"],
        "profile_directory": "not_resolved",
    }
