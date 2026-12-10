Recap — lecture capture for Claude Code / Codex (Windows)
========================================================

What's inside
  Recap.exe                    The MCP server (CPU-only, single file).
  connect.ps1                  Wires it into Claude Code and/or Codex.
  skills\lecture-notes\        The companion skill (installed for Claude Code).
  RELEASE_README.txt           This file.

Setup (one command)
  1. Keep all of these files together in one folder.
  2. Right-click connect.ps1 -> "Run with PowerShell", or in a terminal:
         powershell -ExecutionPolicy Bypass -File connect.ps1
  3. Restart Claude Code / Codex.

  Flags:  -ClaudeOnly   or   -CodexOnly   to set up just one.

What it does
  - Captures a lecture playing in your browser: system audio -> a local Whisper
    transcript, plus de-duplicated screenshots.
  - In Claude Code: use start_capture / stop_capture, then the "lecture-notes"
    skill turns the session into study notes.
  - In Codex: the same capture tools are available; the notes step is manual
    (Codex has no skills system).

Notes
  - The FIRST capture downloads the Whisper model from the internet once
    (a few seconds to a couple of minutes). After that it runs offline.
  - It runs on the CPU. No GPU or CUDA needed.
  - Capture sessions are saved in a "sessions" folder next to the exe.
