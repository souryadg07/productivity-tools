# Build log - Lecture Capture MCP

Chronological record of what was built, with which versions, every decision not dictated by
[req.md](req.md), every deviation from it, and every defect found during verification.
Requirement-level status lives in [TRACEABILITY.md](TRACEABILITY.md) (generated).

## 1. Environment

| Item | Value |
|---|---|
| Build date | 2026-12-04 / 05 |
| OS | Windows 11 Home 10.0.26300 |
| CPU / GPU | Intel Core 7 240H (10 cores / 16 threads) / NVIDIA RTX 4050 Laptop |
| Python | 3.14.5 (venv `.venv`) |
| Key packages | faster-whisper 1.2.1, ctranslate2 4.9.2, PyAudioWPatch 0.2.12.9, mss 10.2.0, Pillow 13.0.0, numpy 2.5.5, scipy 1.18.1, mcp 2.3.0, pytest 9.2.0 |
| Full pin list | [requirements.lock.txt](requirements.lock.txt) |
| Whisper model | `small.en` (Systran/faster-whisper-small.en, HF cache) |

## 2. Files produced

| File | Implements |
|---|---|
| `winfind.py` | FR-S2, FR-S3, FR-S4, FR-S7, MCP-1, PID liveness for FR-M5 |
| `capture.py` | FR-A*, FR-T*, FR-S*, FR-M1..M4, FR-M6, NFR-1..5, SEC-8 |
| `mcp_server.py` | MCP-1..4, FR-M2, FR-M5, FR-M6 |
| `SKILL.md` | FR-N1..N9 |
| `tests/*.py` | verification, one `@req(...)` marker per test |
| `tools/trace.py` | generates TRACEABILITY.md, fails on GAP/FAILED |

## 3. Design decisions (not fixed by req.md)

| # | Decision | Why | Req |
|---|---|---|---|
| D1 | Loopback stream in **callback mode** | A blocking `read()` on a WASAPI loopback stream hangs while nothing plays; with callbacks a pause just means no callbacks | FR-A3 |
| D2 | Hard check `isLoopbackDevice` before opening | Guarantees a microphone is never opened | FR-A2 |
| D3 | Resample whole chunks (`resample_poly`), not per callback block | Better quality, no block-edge artefacts | FR-A4 |
| D4 | Flush the buffer when audio stops arriving for > 2 s (pause) | Keeps transcript timestamps next to the frames of that moment; no 30 s chunk spanning a long pause | FR-A3, FR-N3 |
| D5 | Chunks with peak < 1e-4 are never sent to Whisper; empty results write no line | "No empty chunks" | FR-A3 |
| D6 | `condition_on_previous_text=False`; previous text is passed explicitly via `initial_prompt` tail | Prompt content is under our control (glossary + tail) and cannot run away | FR-T4 |
| D7 | Glossary kept short (~70 tokens) | Whisper keeps only the last ~223 prompt tokens; the tail comes after the glossary | FR-T4 |
| D8 | CUDA tried in a **throw-away child process** (`--probe-cuda`) before use | Missing cuDNN can kill a process outright; missing cuBLAS only shows at first inference (observed: model loads, `encode` fails with `cublas64_12.dll not found`) | FR-T3 |
| D9 | Dedupe compares with the **last saved** frame, not the last grabbed one | Slow cumulative changes (typing code char by char) would otherwise never cross the threshold | FR-S5, AC-3 |
| D10 | Window rect from `DWMWA_EXTENDED_FRAME_BOUNDS` | `GetWindowRect` includes the invisible 7-8 px resize border on Windows 10/11 | FR-S3, FR-S7 |
| D11 | Single-instance via OS byte-range lock (`msvcrt.locking`) on `sessions/.capture.lock` | Released automatically if the process dies, so a crash never leaves a stale lock | FR-M2 |
| D12 | Extra on-disk files `launch.json` (MCP launch record) and `session.json` (args, pid, start time); `DONE` holds a JSON summary | Status needs a PID to tell RUNNING from CRASHED; DONE summary is audit evidence | FR-M5 |
| D13 | States beyond RUNNING/FINISHED: STOPPING, FAILED, CRASHED | A dead process without DONE must not be reported as RUNNING | FR-M5, MCP-3 |
| D14 | `start_capture` validates model and window name before creating a folder | Fail fast with the list of valid choices | FR-T2, FR-S2 |
| D15 | Frame-name collision suffix `_1`, `_2` | `--interval` < 1 s would otherwise overwrite frames | FR-S6 |
| D16 | All transcripts use `language="en"` | Lectures are English; avoids language-detection errors on multilingual models | FR-T2 |

## 4. Deviations from req.md

| # | req.md says | Built | Reason |
|---|---|---|---|
| V1 | "FastMCP server" | `mcp.server.mcpserver.MCPServer` | mcp 2.x renamed FastMCP to MCPServer (same decorator API); `mcp.server.fastmcp` now raises on import |
| V2 | Setup step 3: `python ...\mcp_server.py` | Use the venv's python: `.venv\Scripts\python.exe` | Dependencies are in the venv, not the global Python 3.14 |
| V3 | Folder `C:\tools\lecture-notes` (example) | `<repo>` | User's choice |
| V4 | Section 4.5 tools have no requirement IDs | Assigned MCP-1..MCP-4; section 8 flags = SEC-8 | Needed for traceability |

## 5. Defects found by verification and how they were fixed

| # | Found by | Symptom (evidence) | Root cause | Fix | Req |
|---|---|---|---|---|---|
| F1 | live run 1, `test_E2E_capture_over_mcp_survives_server_restart` | Capture process dead right after the MCP server exited | MCP clients on Windows put the server in a job object and kill the whole tree on exit; `CREATE_BREAKAWAY_FROM_JOB` is not allowed by that job | Launch through WMI `Win32_Process.Create` (parented to the WMI service, outside job and tree), hidden console; Popen kept as reported fallback | FR-M5 |
| F2 | live run 1, `test_FR_T7_...` (evidence: 36.5 s for 30 s, recall 0.135) | CPU far slower than real time **and** text truncated | Profiled (sec. 7): Whisper emits end-of-text after the first sentence of dense 2x speech in a full 30 s window. With timestamps the decoder then re-encodes the window once per sentence (11-16 encoder passes, 35-49 s); without timestamps the rest of the window is lost (7 of 134 words). Not the prompt, not power state, not EcoQoS | `BatchedInferencePipeline`, VAD-split windows <= 12 s, batch 8, beam 5 (beam 1 while behind by > 1 chunk). Measured RTF 0.19-0.36 on CPU with full text | FR-T7, FR-T1 |
| F3 | live run 2, E2E | `capture.py exited immediately`, traceback in `setup_logging` | cmd.exe `>>` redirect holds capture.log without write sharing, so Python's FileHandler cannot open it | Hidden flag `--log-stderr` (set by the MCP server): log to stderr, which the launcher already redirects into capture.log | FR-M6 |
| F4 | live run 2, MCP server stderr | `Win32 exception occurred releasing IUnknown` | COM objects released after `CoUninitialize` | COM work moved into an inner function so objects die before uninitialize | MCP-2 |
| F5 | demo run 1 (`evidence/demo_run1_throttled_capture.log`) | MCP-launched capture transcribed at RTF 1.12-1.21; the same code in a terminal ran at RTF 0.19 | Windows 11 power throttling (EcoQoS) moves hidden background processes to efficiency cores at low clocks. The WMI-launched capture has no visible window, so it is throttled. The earlier throttling check ran in a visible terminal and showed nothing; that check also had a ctypes handle bug (error 6) | `winfind.disable_power_throttling()` (SetProcessInformation, ProcessPowerThrottling, state 0) called at capture start and logged. Demo run 2: RTF 0.20-0.25 | FR-T7 |
| E1 | live run 3, E2E (evidence `E2E_mcp_capture_run2_foreign_audio.json`, `junit_live_run2.xml.txt`) | First transcript line was unrelated speech ("…run a data center…"); test sentence A missing | **Environmental**: other audio was playing on the PC during the test; loopback records all system audio (req.md sec. 11 risk "Other system sounds"). Foreign speech and sentence A shared one decoding window and Whisper kept only the first speaker | None in code. Re-run on a quiet system passed with recall 1.0 / 1.0 (`E2E_mcp_capture.json`). Usage note added to README | FR-A1 |
| T1 | live run 2, FR-T7 test (recall 0.62) | Start of each repeated sentence missing | **Test defect**: warm-up used the same audio, so the "previous chunk" prompt contained the exact upcoming sentence and Whisper skipped it as already transcribed | Warm-up on unrelated audio, unrelated previous text. Known Whisper prompt behaviour, see limitation L2 | - |

## 6. Known limitations found during the build

| # | Limitation | Impact | Mitigation |
|---|---|---|---|
| L1 | CUDA libraries (cuBLAS 12, cuDNN 9) are not part of the pip wheels | `--device auto` uses CPU on this machine (probe log: `cublas64_12.dll is not found`) | `pip install -r requirements-gpu.txt`; capture.py adds their DLL folders automatically |
| L2 | Whisper may skip a sentence that is identical to the previous chunk's tail (it is in the prompt) | A lecturer repeating the exact same sentence across a chunk boundary may lose the repeat | Rare in practice; the notes step reads frames too |
| L3 | One prompt (glossary + previous tail) is applied to all 12 s windows of a 30 s chunk | Later windows get slightly older context | None needed; measured recall unaffected |

## 7. Profiling record for F2 (small.en, CPU int8, 30 s of SAPI speech at ~2x)

| Configuration | Time | Words out (of 134) |
|---|---|---|
| sequential, timestamps, threads 0/4/8, with/without prompt, with/without VAD | 32-49 s | 133-145 (complete) |
| sequential, `without_timestamps=True` | 1.3-2.5 s | 7-9 (truncated) |
| batched, window 30 s | 2.3-2.6 s | 7 (truncated) |
| batched, window 4 / 6 / 8 s, beam 1 | 23.8 / 12.7 / 11.3 s | 134 |
| **batched, window 12 s, beam 5** | **10.7 s** | **134** |
| batched, window 12 s, beam 1 | 7.5 s | 134 |
| 1x speech, batched window 30 s | 3.5-5.3 s | complete (problem is specific to dense speech) |

## 8. Final verification (2026-12-05)

| Item | Result |
|---|---|
| Full suite `pytest` (unit + Windows + live + notes output) | **43 passed, 0 failed** in 81 s (`evidence/junit.xml`) |
| `python tools/trace.py` | **49 requirements: 43 VERIFIED, 6 PARTIAL, 0 GAP/FAILED/NOT RUN** (`TRACEABILITY.md`) |
| E2E over the MCP protocol | start 2.6 s, server exit survived, stop -> DONE 12.2 s, transcript recall 1.0 / 1.0 |
| Demo lecture (3 slides, narrated ~1.4x) | 3 frames for 3 slides, 3 transcript lines, RTF 0.20-0.25, notes.md + index.md written by following SKILL.md |
| Defects found and fixed | F1-F5 (code), T1 (test), E1 (environment); all closed with evidence |

### Still open (PARTIAL in the matrix), each needing a real lecture or extra tools

| Req | What is missing |
|---|---|
| AC-2 | A real 10-minute lecture at 2x in the browser (only 55-69 s synthetic lectures so far) |
| NFR-2 | Watching real video during capture to confirm playback is not affected |
| NFR-5 | Frame count for a real hour-long lecture |
| FR-N7 | A lecture with a genuinely unclear passage, to exercise the `[unclear]` marker |
| FR-T3 | CUDA success path (needs `requirements-gpu.txt`, ~1.2 GB) |
| FR-N9 | Optional lint step (needs Verilator or Icarus on PATH) |

## 9. Installation into Claude Code (2026-12-05, approved by the user)

| Step | Done | Verified |
|---|---|---|
| Register MCP server `lecture-capture` (user scope) | Added to `mcpServers` in `%USERPROFILE%\.claude.json` (the `claude` CLI is not on PATH, so the file was edited directly with a parse check before replacing). Backup: `%USERPROFILE%\.claude.json.bak-before-lecture-capture` | Launched exactly as registered: server `lecture-capture`, tools `list_windows, start_capture, capture_status, stop_capture`, `capture_status` returned the demo session |
| Install skill | `SKILL.md` copied to `%USERPROFILE%\.claude\skills\lecture-notes\SKILL.md` | Claude Code lists the `lecture-notes` skill |

Registered command: `<repo>\.venv\Scripts\python.exe <repo>\mcp_server.py`.
The tools appear in Claude Code sessions started after this change. If SKILL.md is edited, copy it again.

## 10. Change 2026-12-05: background window capture (FR-S8) and mind-map notes (FR-N10)

Requested by the user after a real lecture capture where every frame showed the Claude window covering Chrome.

| Item | Change | Verification |
|---|---|---|
| FR-S8 (new) | `winfind.capture_window()` renders the target window with `PrintWindow(PW_RENDERFULLCONTENT)` into a bitmap and crops it to the DWM frame bounds; `ScreenWorker.tick()` uses it first and falls back to the old on-screen `mss` grab only if the call fails or returns an all-black picture (warning logged, `screen_fallbacks` count added to DONE) | `test_FR_S8_covered_window_is_captured_from_its_own_content`: target fully covered by a red window, on-screen region is red, saved frame is the target's white content. Live MCP capture of Chrome: 3/3 frames from Chrome's own content, `screen_fallbacks` 0 |
| FR-S7 / FR-S8 | DPI-unaware windows (Tk) are drawn by PrintWindow at their unscaled size, which left a black border at 125% scaling. Added `winfind.render_scale()` (monitor DPI / window DPI) and crop at that scale. Chrome is DPI-aware (scale 1.0) | First run of the new test failed (frame 802x540 with the 640x400 content in the corner); fixed; test_FR_S1 size check updated to the same rule |
| FR-N2 (changed) | Frame reading rule: all frames up to ~40; above that, one per ~10 s plus every frame whose PNG size changes by >15%. The old rule (read all up to ~80) wasted reads on frames that differ only by burned-in subtitles | `test_FR_N_skill_covers_every_rule` |
| FR-N6 (changed), FR-N10 (new) | Notes template: `## Mind map` (ASCII tree) first, each key concept has **In one line** / ASCII diagram in a `text` block / **How it works** / **Remember**, contrast tables, `## Recall sheet` (cue/answer, 5-10 rows) before the self-test; ASCII diagram toolkit in SKILL.md | `test_FR_N10_notes_are_built_for_recall` on both sessions' notes; both notes.md rewritten in the new format (lecture content unchanged) |
| FR-N7, FR-N9 | Now VERIFIED from the real SystemVerilog lecture: a genuine `[unclear ~00:02:09]` marker; Icarus lint run (clean snippet, and the lecture's error case fails as stated) | `evidence/manual.json` |

Test run: `pytest -m "not live"` -> 43 passed (`evidence/junit_fr_s8_n10.xml`). The 4 live tests (play sound through the speakers) were not re-run because the user was playing media; the capture pipeline they cover was exercised by the live MCP capture above. `tools/trace.py` -> 51 requirements: 46 VERIFIED, 5 PARTIAL.

Still open for FR-S8: Chrome fully covered by another window during a real lecture. Chrome's occlusion tracking may stop repainting a fully covered window, which would freeze frames; mitigation listed in req.md section 11.
Skill installed by copying SKILL.md to `%USERPROFILE%\.claude\skills\lecture-notes\SKILL.md`.

## 11. Change 2026-12-05: real-lecture test of FR-S8, blank-video defect and hybrid fix

Real lecture captured by the user (`sessions/2026-12-05_005305_systemverilog_course_covered_test`, 1:48, 27 frames, `screen_fallbacks` 0).

| Item | Finding / change | Verification |
|---|---|---|
| FR-S8 covered | While the Claude window covered Chrome, frames showed the lecture whiteboard correctly, and Chrome kept repainting (no occlusion freeze) | Frames 00-00-14 .. 00-01-36 read during the notes step |
| FR-S8 defect | While Chrome was **in front and uncovered**, `PrintWindow` returned the page without the playing video: the video plays in a GPU overlay that window-content capture does not include. 4 frames were blank and ~16 s of whiteboard (00:28-00:44) was lost | Frames 00-00-00, 00-00-26, 00-01-06, 00-01-38 |
| FR-S8 fix | `winfind.covered_fraction()` sums the area of visible, non-cloaked, non-minimized windows above the target in the z-order. `ScreenWorker.tick()` uses the on-screen `mss` grab (includes GPU overlays) when less than 5% (`capture.COVERED`) is hidden, and window-content capture otherwise. The 5% threshold ignores small always-on-top widgets (a 63x63 vendor button sat above Chrome). `ScreenWorker.mode` records `screen` / `window` / `fallback`, and mode changes are logged | `test_FR_S8_covered_window_is_captured_from_its_own_content` (mode `window`), `test_FR_S8_uncovered_window_uses_on_screen_grab` (uncovered and 60x40 widget -> mode `screen`), `test_FR_S1` (uncovered -> `screen`, physical-pixel size) |
| req.md | FR-S8 rewritten for the hybrid rule | `tools/trace.py` |
| Notes | `notes.md` for the session in the FR-N10 format; index row added; reconstructed module lint clean with Icarus, the error case fails as the lecture says | `test_FR_N10_notes_are_built_for_recall` (now 3 sessions) |

Test run: `pytest -m "not live"` -> 46 passed (`evidence/junit_fr_s8_n10.xml`).

Still open for FR-S8: one live capture with Chrome in front while the video plays, to confirm the hybrid fix on a real GPU video overlay.

## 12. Live test 2026-12-05: Chrome in front (FR-S8 fix confirmed) and fully covered Chrome (frames freeze)

Session `sessions/2026-12-05_010812_FR-S8_chrome_in_front_lecture` (3:14, 41 frames, 95 grabs, `screen_fallbacks` 0). Mode log: screen 00:00:01, window 00:00:09, screen 00:01:09, window 00:03:05.

| Item | Result | Evidence |
|---|---|---|
| Chrome in front (mode `screen`) | **Fix confirmed.** The playing video is in every frame, also in fullscreen | 00-00-00 .. 00-00-06, 00-01-08 .. 00-03-04 |
| Chrome fully covered (mode `window`) | **New defect.** The window-content frame has a white video area and a caption that stays frozen; no frame changed for 60 s while the lecture played (transcript shows speech). Chrome stops repainting a fully covered window, so ~60 s of whiteboard was lost. In the first live test Chrome was only partly covered and kept repainting | 00-00-08, gap 00:00:10 .. 00:01:06 |
| req.md section 11 | Risk row updated with the observation and the Chrome flags to try (`--disable-features=CalculateNativeWinOcclusion --disable-backgrounding-occluded-windows`, not yet tested) | - |

FR-S8 stays PENDING until fully covered Chrome produces live frames.

Follow-up run with Chrome started as `chrome.exe --disable-features=CalculateNativeWinOcclusion --disable-backgrounding-occluded-windows` (`sessions/2026-12-05_012324_FR-S8_fully_covered_with_flags`, 3:43, 55 frames, `screen_fallbacks` 0). Chrome was uncovered for 00:00-03:35 (mode `screen`, video visible: in-front fix confirmed again) and covered only for the last ~4 s, with the video paused. The one covered frame (00-03-36) shows the video picture rather than a white area, but a paused video is no proof. Fully covered Chrome while the video plays is still untested.

Second run with the flags (`sessions/2026-12-05_012741_FR-S8_fully_covered_playing`, 0:40, 3 frames): Chrome fully covered from 00:00:06 to the stop (~22 s, mode `window`). The covered frame 00-00-06 shows the real video picture (code editor and mouse cursor), not the white area seen without the flags. No further frame was saved, but in that part of the lecture the code on screen did not change (the lecturer was talking over it), so this run cannot tell a frozen window from an unchanged one. Still open.

Covered-window probe with the flags (2026-12-05): a full-screen, always-on-top test window (`tests/helpers/tkwin.py`, gray) covered Chrome for 30 s while the lecture played. `covered_fraction` was 1.00 on all 12 grabs, and Chrome's own content (`winfind.capture_window`) changed on 11 of 11 grabs (0.2-7.9% of the video area). First and last grab (`evidence/fr_s8_covered_probe/c00.png`, `c11.png`) show the lecturer typing the mux code, from `always@(*) begin ... end` to `reg temp; if/else; assign y = temp;`. **With the flags, fully covered Chrome keeps repainting and the video shows.** FR-S8 set to VERIFIED with that condition; req.md section 10 (usage) and section 11 (risk row) updated.

Desktop shortcut created on the user's request: `<Desktop>\Chrome (lecture capture).lnk` -> `chrome.exe --disable-features=CalculateNativeWinOcclusion --disable-backgrounding-occluded-windows` (read back after saving: target and arguments as written). The flags only apply if no Chrome process is running when the shortcut is used. Noted in req.md section 10.
