"""MCP server (stdio) for Claude Code: list_windows, start_capture, capture_status, stop_capture.

All session state lives on disk in sessions/<folder>/ (launch.json, session.json, STOP, DONE), so
restarting Claude Code does not lose a running capture [FR-M5].
Requirement tags in [brackets] refer to req.md. MCP-1..MCP-4 = the four tools of req.md section 4.5.

Note: req.md says FastMCP; in mcp>=2 the class is MCPServer (same decorator API).
"""
import asyncio
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from mcp.server.mcpserver import MCPServer

import winfind
from capture import fmt_ts, session_folder_name

HERE = Path(__file__).resolve().parent
CAPTURE = HERE / "capture.py"
FROZEN = getattr(sys, "frozen", False)
# When frozen (PyInstaller onefile), __file__ lives in a temp bundle that is
# wiped on exit, so keep sessions next to the exe instead.
_BASE = Path(sys.executable).resolve().parent if FROZEN else HERE
SESSIONS = Path(os.environ.get("LECTURE_SESSIONS_DIR", _BASE / "sessions"))

# [FR-T2] tiny.en .. large-v3 (plus the multilingual and turbo variants faster-whisper ships)
MODELS = {"tiny.en", "tiny", "base.en", "base", "small.en", "small", "medium.en", "medium",
          "large-v1", "large-v2", "large-v3", "large-v3-turbo", "turbo",
          "distil-small.en", "distil-medium.en", "distil-large-v2", "distil-large-v3"}

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
START_CHECK_S = 2.5          # [NFR-1] how long start_capture waits to catch an immediate failure

mcp = MCPServer("lecture-capture", instructions=(
    "Capture a lecture playing in the browser: system-audio transcript + screenshots. "
    "start_capture -> (watch) -> stop_capture, then write notes with the lecture-notes skill "
    "on the returned session folder."))
_children = []   # keep Popen objects referenced while this server lives


# ----------------------------------------------------------------------------- disk state

def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def session_dirs(root=None):
    root = Path(root or SESSIONS)
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))


def session_state(folder):
    """[FR-M5] State from disk only: FINISHED / FAILED (DONE written), RUNNING / STOPPING
    (process alive), CRASHED (no DONE and process gone)."""
    folder = Path(folder)
    done = _read_json(folder / "DONE")
    if (folder / "DONE").exists():
        return "FAILED" if done and done.get("status") == "error" else "FINISHED"
    launch = _read_json(folder / "launch.json") or {}
    meta = _read_json(folder / "session.json") or {}
    pid = meta.get("pid") or launch.get("pid")
    if winfind.pid_alive(pid):
        return "STOPPING" if (folder / "STOP").exists() else "RUNNING"
    return "CRASHED"


def active_session(root=None):
    """[FR-M2] Newest session whose capture process is still alive, else None."""
    for d in reversed(session_dirs(root)):
        if session_state(d) in ("RUNNING", "STOPPING"):
            return d
    return None


def _tail(path, n):
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-n:]


def session_report(folder, log_lines=8):
    """[MCP-3] Summary of one session folder."""
    folder = Path(folder)
    frames = list((folder / "frames").glob("*.png"))
    transcript = _tail(folder / "transcript.txt", 10**9)
    meta = _read_json(folder / "session.json") or {}
    rep = {
        "state": session_state(folder),
        "folder": str(folder),
        "name": meta.get("name"),
        "started": meta.get("started"),
        "frames": len(frames),
        "transcript_lines": len(transcript),
        "last_line": transcript[-1] if transcript else "",
        "log_tail": _tail(folder / "capture.log", log_lines),
    }
    if meta.get("started"):
        try:
            rep["elapsed"] = fmt_ts((dt.datetime.now() - dt.datetime.fromisoformat(meta["started"])).total_seconds())
        except ValueError:
            pass
    done = _read_json(folder / "DONE")
    if done:
        rep["done"] = done
    return rep


# ----------------------------------------------------------------------------- spawning

def _spawn_wmi(cmd, log_path):
    """[FR-M5] [MCP-2] Launch through WMI (Win32_Process.Create). The new process is parented to the
    WMI service, outside this server's job object and process tree, so it survives Claude Code
    killing or restarting the MCP server (MCP clients kill the whole tree on Windows).
    [FR-M6] cmd.exe redirects all output, including early import errors, to capture.log; the
    console is hidden (ShowWindow=0). Returns the PID of the hidden cmd.exe, which lives exactly
    as long as capture.py."""
    import pythoncom
    import win32com.client

    def create():  # all COM objects are locals here, so they are released before CoUninitialize
        wmi = win32com.client.GetObject(r"winmgmts:\\.\root\cimv2")
        startup = wmi.Get("Win32_ProcessStartup").SpawnInstance_()
        startup.ShowWindow = 0
        proc_cls = wmi.Get("Win32_Process")
        inp = proc_cls.Methods_("Create").InParameters.SpawnInstance_()
        inp.CommandLine = f'cmd.exe /s /c "{subprocess.list2cmdline(cmd)} >> "{log_path}" 2>&1"'
        inp.CurrentDirectory = str(HERE)
        inp.ProcessStartupInformation = startup
        out = proc_cls.ExecMethod_("Create", inp)
        return int(out.ReturnValue), int(out.ProcessId or 0)

    pythoncom.CoInitialize()
    try:
        rc, pid = create()
    finally:
        pythoncom.CoUninitialize()
    if rc != 0:
        raise OSError(f"Win32_Process.Create returned {rc}")
    return pid


def _spawn_popen(cmd, log_path):
    """Fallback if WMI is unavailable: a hidden child process. [FR-M6] output to capture.log.
    It tries to break away from the job object; if Claude Code's job forbids that, the capture
    stops when Claude Code exits."""
    log = open(log_path, "ab")
    base = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        for flags in (base | CREATE_BREAKAWAY_FROM_JOB, base):
            try:
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     cwd=str(HERE), creationflags=flags, close_fds=True)
                _children.append(p)
                return p.pid
            except OSError:
                if flags == base:
                    raise
    finally:
        log.close()


def _spawn(cmd, log_path):
    """Returns (pid, method)."""
    try:
        return _spawn_wmi(cmd, log_path), "wmi"
    except Exception as e:  # noqa: BLE001 - any WMI/COM failure -> fallback, reported to the caller
        return _spawn_popen(cmd, log_path), f"popen (WMI failed: {e}; capture ends if Claude Code exits)"


def do_start_capture(name, window="", interval=2.0, model="small.en", root=None, extra_args=()):
    root = Path(root or SESSIONS)
    act = active_session(root)
    if act:                                                            # [FR-M2]
        return {"ok": False, "error": f"A capture is already running: {act}. Call stop_capture first."}
    if model not in MODELS:                                            # [FR-T2]
        return {"ok": False, "error": f"Unknown model '{model}'. Choose one of {sorted(MODELS)}."}
    if not interval or interval <= 0:
        return {"ok": False, "error": "interval must be > 0 seconds"}
    if window:
        winfind.set_dpi_aware()
        if not winfind.find_window(window):                            # [FR-S2] fail fast with choices
            return {"ok": False, "error": f"No visible window title contains '{window}'.",
                    "windows": [t for _, t in winfind.list_windows()]}
    folder = root / session_folder_name(name or "lecture", dt.datetime.now())   # [FR-M1]
    (folder / "frames").mkdir(parents=True, exist_ok=True)
    # Unfrozen: run "python capture.py ...". Frozen: re-run this exe with the
    # hidden --capture-proc switch so the one binary serves both roles.
    launcher = [sys.executable, "--capture-proc"] if FROZEN else [sys.executable, str(CAPTURE)]
    cmd = [*launcher, "--name", name or "lecture", "--folder", str(folder),
           "--interval", str(interval), "--model", model, "--log-stderr", *extra_args]
    if window:
        cmd += ["--window", window]
    pid, method = _spawn(cmd, folder / "capture.log")                  # [MCP-2] hidden background process
    (folder / "launch.json").write_text(json.dumps(
        {"pid": pid, "method": method, "cmd": cmd,
         "launched": dt.datetime.now().isoformat(timespec="seconds")}, indent=2), encoding="utf-8")
    deadline = time.monotonic() + START_CHECK_S                        # [NFR-1] return within ~3 s
    while time.monotonic() < deadline:
        if not winfind.pid_alive(pid):
            return {"ok": False, "error": "capture.py exited immediately", "folder": str(folder),
                    "log_tail": _tail(folder / "capture.log", 15)}
        time.sleep(0.1)
    res = {"ok": True, "folder": str(folder), "pid": pid, "launch": method,
           "message": "Capture started. Screenshots begin now; the Whisper model loads in the background "
                      "(10-30 s, longer on first download). Play the lecture; call stop_capture when done."}
    return res


async def do_stop_capture(wait_seconds=90, root=None, poll=1.0):
    """[MCP-4] [FR-M3] Write STOP, wait for DONE (or the process to exit)."""
    root = Path(root or SESSIONS)
    folder = active_session(root)
    if folder is None:
        dirs = session_dirs(root)
        if not dirs:
            return {"ok": False, "error": "No capture session found."}
        rep = session_report(dirs[-1])
        rep.update(ok=rep["state"] == "FINISHED", note="No capture was running; this is the latest session.")
        return rep
    (folder / "STOP").write_text(dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    deadline = time.monotonic() + max(0, wait_seconds)
    while time.monotonic() < deadline:
        if session_state(folder) not in ("RUNNING", "STOPPING"):
            break
        await asyncio.sleep(poll)
    rep = session_report(folder)
    if rep["state"] == "STOPPING":
        rep.update(ok=False, note=f"Still finishing transcription after {wait_seconds}s. "
                                  "Call capture_status until state is FINISHED, then make notes.")
    else:
        rep.update(ok=rep["state"] == "FINISHED",
                   note="Stopped. Next: run the lecture-notes skill on this folder." if rep["state"] == "FINISHED"
                   else "Capture ended abnormally; see log_tail.")
    return rep


# ----------------------------------------------------------------------------- MCP tools

@mcp.tool()
def list_windows() -> list[str]:
    """[MCP-1] List visible window titles, to pick the `window` argument of start_capture."""
    winfind.set_dpi_aware()
    return [t for _, t in winfind.list_windows()]


@mcp.tool()
def start_capture(name: str, window: str = "", interval: float = 2.0, model: str = "small.en") -> dict:
    """[MCP-2] Start capturing a lecture. name: lecture name (used in the folder name).
    window: part of the browser window title (e.g. "Chrome"); empty = primary monitor.
    interval: seconds between screenshots. model: Whisper model (tiny.en .. large-v3).
    Returns immediately; the capture keeps running in the background."""
    return do_start_capture(name, window, interval, model)


@mcp.tool()
def capture_status() -> dict:
    """[MCP-3] State (RUNNING / STOPPING / FINISHED / FAILED / CRASHED), frame count, transcript
    line count, last transcript line and log tail of the running (or latest) session."""
    folder = active_session() or (session_dirs()[-1] if session_dirs() else None)
    if folder is None:
        return {"state": "NONE", "note": "No capture session yet."}
    return session_report(folder)


@mcp.tool()
async def stop_capture(wait_seconds: int = 90) -> dict:
    """[MCP-4] Stop the running capture and wait up to wait_seconds for transcription to finish.
    If it is still transcribing at the timeout, poll capture_status."""
    return await do_stop_capture(wait_seconds)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()   # safe no-op unfrozen; needed in the exe
    # Hidden role switch: the frozen exe re-runs itself as the capture process.
    if len(sys.argv) > 1 and sys.argv[1] == "--capture-proc":
        import capture
        sys.exit(capture.main(sys.argv[2:]))
    mcp.run()   # stdio
