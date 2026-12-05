# Lecture Capture MCP - Requirements and Design

## 1. Purpose

A local tool for Claude Code that captures a lecture while it plays in the browser and produces study notes after the lecture ends. The user watches the video (at 1x-2x speed) without taking notes by hand. Initial use case: Namaste FPGA SystemVerilog lectures, which come without notes.

## 2. Scope

In scope:
- Capture of system audio (whatever plays through the default speakers/headphones)
- Live speech-to-text on the local machine
- Periodic screenshots of the browser window (or primary monitor)
- MCP tools in Claude Code to start, monitor and stop a capture
- A Claude Code skill that turns a capture session into structured Markdown notes

Out of scope (v1):
- Downloading videos or captions from the course platform
- Live notes during playback (would need a paid Claude API key)
- macOS / Linux support
- Microphone capture or speaker separation

## 3. Platform and constraints

| Item | Requirement |
|---|---|
| OS | Windows 10/11 |
| Python | 3.9+ |
| Claude | Claude Code with MCP support (existing plan; no API key needed) |
| Cost | Zero beyond the existing Claude plan; transcription runs locally |
| GPU | Optional. NVIDIA GPU makes larger Whisper models real-time; CPU works with small.en |
| Network | Only for first-time model download |

## 4. Functional requirements

### 4.1 Audio capture
- FR-A1: Capture system audio through WASAPI loopback of the default output device.
- FR-A2: No microphone input; room noise must not be captured.
- FR-A3: Handle paused playback (loopback goes silent) without errors or empty chunks.
- FR-A4: Downmix to mono and resample to 16 kHz for Whisper.

### 4.2 Transcription
- FR-T1: Transcribe locally with faster-whisper in 30 s chunks while the lecture plays.
- FR-T2: Default model small.en; selectable (tiny.en to large-v3).
- FR-T3: Device auto-selection: try CUDA (float16), fall back to CPU (int8) if CUDA libraries are missing.
- FR-T4: Pass an initial prompt with a SystemVerilog glossary plus the tail of the previous chunk, to improve recognition of terms (always_ff, mailbox, covergroup, ...).
- FR-T5: Use voice activity detection to skip silence.
- FR-T6: Write each chunk to transcript.txt as `[HH:MM:SS] text` and flush immediately, so a crash does not lose earlier text.
- FR-T7: Must keep up with 2x playback using small.en on CPU.

### 4.3 Screenshots
- FR-S1: Grab a screenshot every 2 s (configurable `--interval`).
- FR-S2: Target a window by partial title match (e.g. "Chrome"); default to the primary monitor.
- FR-S3: Track the window handle, not the title, so tab changes do not break capture; re-read the window position every frame.
- FR-S4: Skip frames while the window is minimized.
- FR-S5: Save a frame only when the screen changed: grayscale 480 px thumbnail, pixel diff > 25, changed fraction > `--min-change` (default 0.5%). `--keep-all` disables dedupe.
- FR-S6: Save as PNG (lossless, for readable code) named `HH-MM-SS.png` on the same clock as the transcript.
- FR-S7: DPI-aware coordinates so capture is correct on 125%/150% scaled displays.
- FR-S8: Frames must be correct whether or not other windows cover the target. While the target is uncovered (less than 5% of its area hidden), use the on-screen grab, which includes GPU video overlays. While it is covered, capture the window's own content (PrintWindow with PW_RENDERFULLCONTENT). If Windows cannot render it (call fails or the picture is all black), fall back to the on-screen grab, log a warning, and count the fallbacks in DONE (`screen_fallbacks`).

### 4.4 Session management
- FR-M1: One session folder per lecture: `sessions/<YYYY-MM-DD_HHMMSS>_<name>/`.
- FR-M2: Only one capture runs at a time.
- FR-M3: Stop by Ctrl+C (standalone) or by a `STOP` file in the session folder (MCP).
- FR-M4: On stop, flush the last partial audio chunk (if > 2 s), finish pending transcription, then write a `DONE` marker.
- FR-M5: Session state lives on disk (STOP / DONE files), so restarting Claude Code does not lose a running capture.
- FR-M6: Capture process output goes to capture.log, never to the MCP stdio channel.

### 4.5 MCP tools

| Tool | Inputs | Behaviour |
|---|---|---|
| list_windows | - | Lists visible window titles to choose the target window |
| start_capture | name, window="", interval=2.0, model="small.en" | Creates session folder, launches capture.py as a hidden background process, returns immediately |
| capture_status | - | State (RUNNING/FINISHED), frame count, transcript line count, last line, log tail |
| stop_capture | wait_seconds=90 | Writes STOP, waits for DONE; if transcription is still running at timeout, returns and asks to poll capture_status |

### 4.6 Notes generation (skill)
- FR-N1: Triggered after stop_capture or via /lecture-notes <session folder>.
- FR-N2: Read the full transcript and the frames in time order: all frames up to ~40; above that, at least one frame every ~10 s plus every frame whose file size changes by more than ~15% (a new slide or drawing), skipping near-duplicates that differ only by subtitles or cursor.
- FR-N3: Align speech and screen by timestamp.
- FR-N4: Correct transcription errors using frames and domain knowledge; do not invent topics not covered.
- FR-N5: Code on screen is the source of truth and is copied exactly. Code rebuilt from speech only is marked `// reconstructed from audio - verify against video`.
- FR-N6: Output notes.md with sections: mind map, summary, key concepts (with timestamps and links to key frames), syntax and code, gotchas, recall sheet, added context (kept separate from lecture content), self-test (5 questions with answers).
- FR-N7: Mark unclear passages as `> [unclear ~HH:MM:SS]` instead of guessing.
- FR-N8: Maintain sessions/index.md: date, title, link, 3-5 keywords per lecture.
- FR-N9 (optional): Lint synthesizable snippets with Verilator / Icarus; mark class, randomization and coverage code as "check on EDA Playground".
- FR-N10: Notes are written for later recall: an ASCII mind map of the whole lecture at the top; every key concept has a one-line summary, at least one ASCII diagram (in a `text` block), a plain-language explanation and a memory hook; a recall sheet (cue / answer table, 5-10 rows) before the self-test.

## 5. Non-functional requirements
- NFR-1: Starting a capture returns within ~3 s; the model loads in the background (10-30 s), and screenshots start immediately.
- NFR-2: Recording must not affect video playback (low CPU for screenshots; transcription in a separate thread).
- NFR-3: Transcript and frames are written incrementally; an unexpected exit keeps everything captured up to that point.
- NFR-4: Everything stays on the local machine; recordings and notes are for personal study only.
- NFR-5: Storage target: tens to a few hundred PNG frames per hour-long lecture with default dedupe.

## 6. Architecture

```
Claude Code
   |  MCP (stdio)
   v
mcp_server.py  --spawns-->  capture.py (background, hidden window)
   | reads STOP/DONE,           |-- audio thread: WASAPI loopback -> queue
   | frames, transcript         |-- whisper thread: 30 s chunks -> transcript.txt
   v                            |-- screen thread: mss grab every 2 s -> diff -> frames/*.png
sessions/<session>/  <----------+
   |
   v
lecture-notes skill (Claude reads transcript + frames) -> notes.md, ../index.md
```

## 7. Files

| File | Role |
|---|---|
| mcp_server.py | FastMCP server: list_windows, start_capture, capture_status, stop_capture |
| capture.py | Capture engine (audio + Whisper + screenshots); also runs standalone |
| winfind.py | Win32 window lookup via ctypes: list, find by title, window rect, DPI awareness |
| SKILL.md | Claude Code skill for writing notes from a session |
| requirements.txt | PyAudioWPatch, faster-whisper, numpy, scipy, mss, Pillow, mcp |
| req.md | This document |

Session folder contents: transcript.txt, frames/*.png, capture.log, STOP (on stop request), DONE (when finished), notes.md (after notes step).

## 8. Configuration (capture.py flags)

| Flag | Default | Notes |
|---|---|---|
| --name | lecture | Lecture name, used in folder name |
| --folder | auto | Set by the MCP server |
| --window | "" | Partial window title; empty = primary monitor |
| --interval | 2.0 | Seconds between screenshots |
| --min-change | 0.005 | Lower (0.002) to catch small code edits; raise if a face cam triggers constant saves |
| --keep-all | off | Save every screenshot |
| --model | small.en | medium.en / large-v3 with GPU for better jargon accuracy |
| --device | auto | auto / cuda / cpu |
| --chunk | 30 | Seconds of audio per transcription chunk |

## 9. Setup

1. Put all files in one folder, e.g. C:\tools\lecture-notes
2. pip install -r requirements.txt
3. claude mcp add lecture-capture -- python C:\tools\lecture-notes\mcp_server.py
4. Copy SKILL.md to .claude\skills\lecture-notes\SKILL.md

## 10. Usage

1. Open the lecture in the browser. If the browser will be fully covered by other windows, start Chrome with `--disable-features=CalculateNativeWinOcclusion --disable-backgrounding-occluded-windows` (section 11). The desktop shortcut "Chrome (lecture capture)" does this; it only takes effect when no Chrome process is already running.
2. In Claude Code: "start capture for L07 interfaces, window Chrome".
3. Watch at any speed. Optional: "capture status".
4. "stop capture and make notes" -> notes.md and updated index.md.

## 11. Known limitations and risks

| Item | Impact | Mitigation |
|---|---|---|
| DRM-protected video | Black screenshots | Disable browser hardware acceleration |
| Other system sounds | Appear in transcript | Mute notifications/music during capture |
| Window covered by another window | FR-S8 captures the window's own content. Tested 2026-12-05: a **fully** covered Chrome started normally stops repainting (native occlusion tracking) and shows a white video area, so frames freeze. Started with the flags below it keeps repainting and the video shows (30 s fully covered probe: every grab changed) | Start Chrome with `--disable-features=CalculateNativeWinOcclusion --disable-backgrounding-occluded-windows` (all Chrome windows and background processes closed first), or leave part of the browser visible |
| Window minimized | No frames (FR-S4) | Cover the browser instead of minimizing it |
| 2x playback | Lower Whisper accuracy on jargon | Glossary prompt; medium.en/large-v3 on GPU; correction from frames |
| Words split at 30 s chunk boundaries | Occasional garbled words | Corrected during notes step from context |
| Timestamps are wall-clock | Do not match video time at 2x | Frames and transcript share the clock, so alignment still works |
| Many frames | High Claude Code usage during notes step | Raise --min-change; skill batches frames |
| Long tail of transcription at stop | stop_capture may time out | Poll capture_status |
| Paid course terms | Recording may be restricted | Personal use only; check platform terms |

## 12. Future work
- Live incremental notes via Claude API (optional, paid)
- Crop region option to exclude face cam from change detection
- Chunk overlap with de-duplication to fix boundary words
- OCR pass (e.g. Tesseract) to pre-extract code text from frames and reduce image reading
- macOS (BlackHole) / Linux (PulseAudio monitor) audio backends
- Export notes to a combined course handbook (PDF/Doc)

## 13. Acceptance criteria
- AC-1: start_capture returns within 5 s and a session folder appears.
- AC-2: A 10-minute lecture at 2x produces a transcript with no gaps longer than one paused period.
- AC-3: Every distinct slide/code screen in the lecture has at least one saved frame.
- AC-4: stop_capture produces DONE within 90 s on CPU with small.en.
- AC-5: notes.md contains all required sections, timestamps, frame links, and correctly marks reconstructed code.
- AC-6: index.md lists the lecture with a working link.
