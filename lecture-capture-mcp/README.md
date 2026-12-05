# Lecture Capture MCP

Captures a lecture playing in the browser (system audio → local Whisper transcript, plus deduplicated
screenshots) and turns it into study notes inside Claude Code. Spec: [req.md](req.md).
Traceability: [TRACEABILITY.md](TRACEABILITY.md) · decisions and deviations: [BUILD_LOG.md](BUILD_LOG.md).

## Files

| File | Role |
|---|---|
| `mcp_server.py` | MCP server (stdio): `list_windows`, `start_capture`, `capture_status`, `stop_capture` |
| `capture.py` | Capture engine (WASAPI loopback + faster-whisper + mss screenshots); also runs standalone |
| `winfind.py` | Win32 helpers: window list/lookup/rect, DPI awareness, PID liveness |
| `SKILL.md` | Claude Code skill `lecture-notes`: session folder → `notes.md` + `sessions/index.md` |
| `requirements.txt` / `requirements.lock.txt` | Dependencies / exact versions used for the verified build |
| `requirements-gpu.txt` | Optional CUDA 12 libraries for GPU transcription |
| `tests/` | pytest suite; each test is tagged `@req("FR-..")` |
| `tools/trace.py` | Regenerates `TRACEABILITY.md` from tags + test results |
| `evidence/` | JUnit results and measured evidence (JSON) referenced by the matrix |

## Setup (this machine)

Requires Windows (WASAPI loopback) and Python 3.10+ (verified on 3.14). From this folder (`lecture-capture-mcp`):

```powershell
py -3 -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Register with Claude Code (user scope, so it works from any folder). Run from this folder:

```powershell
claude mcp add --scope user lecture-capture -- $PWD\.venv\Scripts\python.exe $PWD\mcp_server.py
```

Install the skill:

```powershell
New-Item -ItemType Directory -Force $HOME\.claude\skills\lecture-notes; Copy-Item .\SKILL.md $HOME\.claude\skills\lecture-notes\SKILL.md
```

Optional GPU (NVIDIA): `pip install -r requirements-gpu.txt` adds the cuBLAS/cuDNN DLLs that
ctranslate2 needs; `capture.py` finds them automatically and `--device auto` then picks CUDA.

## Where notes go

Capture output is written to `sessions/<date>_<name>/` (audio transcript, `frames/`, `notes.md`) and is
**git-ignored**: it can be large and often contains screenshots of third-party course material.
Copy finished `notes.md` files (with their referenced frames) wherever you keep your notes.

## Use

1. Open the lecture in the browser.
2. In Claude Code: *"start capture for L07 interfaces, window Chrome"*.
3. Watch at any speed. Optional: *"capture status"*.
4. *"stop capture and make notes"* → `sessions/<folder>/notes.md` and `sessions/index.md`.

Keep other audio (music, other videos, notifications) off while capturing: the loopback records
everything the speakers play, and a second voice in the same moment can push lecture speech out of
the transcript (observed in testing, BUILD_LOG.md E1).

Standalone (no Claude): `.\.venv\Scripts\python.exe capture.py --name "L07" --window Chrome`, Ctrl+C to stop.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not live"
```
```powershell
.\.venv\Scripts\python.exe -m pytest -m live --junitxml=evidence/junit_live.xml
```
```powershell
.\.venv\Scripts\python.exe tools\trace.py
```
The live tests play short sentences through the speakers with the Windows voice.
