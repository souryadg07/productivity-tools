"""Live tests: real WASAPI loopback, real faster-whisper, real MCP stdio protocol. PLAY SOUND.
Run:  pytest -m live      Evidence is written to evidence/*.json for TRACEABILITY.md."""
import asyncio
import json
import os
import queue
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

import capture as C
import winfind
from tests.tts import LECTURE_A, LECTURE_B, speak

pytestmark = pytest.mark.live
req = pytest.mark.req
EVIDENCE = C.HERE / "evidence"
EVIDENCE.mkdir(exist_ok=True)


def words(s):
    return re.findall(r"[a-z]+", s.lower())


def recall(ref, hyp):
    h = set(words(hyp))
    r = words(ref)
    return sum(w in h for w in r) / len(r)


def recall_spoken(ref, hyp):
    """Recall over the reference words up to as far as the hypothesis got (audio was cut at 30 s)."""
    r, h = words(ref), words(hyp)
    if not h:
        return 0.0
    last = max((i for i, w in enumerate(r) if w == h[-1]), default=len(r) - 1)
    hs = set(h)
    part = r[: last + 1]
    return sum(w in hs for w in part) / len(part)


def save_evidence(name, data):
    (EVIDENCE / f"{name}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


# ----------------------------------------------------------------------------- audio device

@req("FR-A1", "FR-A2")
def test_FR_A1_loopback_receives_system_audio():
    q = queue.Queue()
    src = C.LoopbackSource(q, C.Clock(), __import__("logging").getLogger("t"))
    src.start()
    try:
        assert src.device["isLoopbackDevice"] is True            # FR-A2: never a microphone
        speak("Testing loopback capture.")
        time.sleep(0.5)
    finally:
        src.stop()
    blocks = []
    while not q.empty():
        blocks.append(q.get()[1])
    peak = max((float(np.abs(b).max()) for b in blocks), default=0.0)
    save_evidence("FR-A1_loopback", {"device": src.device["name"], "rate": src.rate, "channels": src.channels,
                                     "blocks": len(blocks), "peak": peak})
    assert peak > 0.01


# ----------------------------------------------------------------------------- performance

@req("FR-T7", "FR-T4", "FR-T5")
def test_FR_T7_small_en_cpu_keeps_up_with_2x_speech(tmp_path):
    """30 s of ~2x-speed speech must transcribe in well under 30 s on CPU (int8)."""
    wav = tmp_path / "fast.wav"
    text = " ".join([LECTURE_A, LECTURE_B] * 3)
    speak(text, rate=6, wav=wav)                                  # SAPI rate 6 is roughly 2x
    from scipy.io import wavfile
    rate, data = wavfile.read(wav)
    data = data.astype(np.float32) / 32768.0
    ch = 1 if data.ndim == 1 else data.shape[1]
    audio = C.to_mono_16k(data.reshape(-1), ch, rate)[: 30 * C.TARGET_SR]
    log = __import__("logging").getLogger("t")
    model, dev, ct = C.load_model("small.en", "cpu", log)          # the production configuration
    w = C.TranscribeWorker(queue.Queue(), tmp_path / "t.txt", 1, 16000, C.Clock(), None, 30, log)
    w.model = model
    # warm-up (VAD + model lazy init) on unrelated audio, then a realistic, unrelated previous-chunk tail
    w.transcribe_chunk(0, (0.2 * np.sin(np.arange(16000 * 3) * 0.05)).astype(np.float32))
    w.prev_text = "In the last lecture we saw how always_ff and always_comb blocks differ."
    t = time.monotonic()
    line = w.transcribe_chunk(0, audio)
    took = time.monotonic() - t
    spoken = recall_spoken(text, line or "")
    save_evidence("FR-T7_cpu_rtf", {"model": "small.en", "device": f"{dev}/{ct}", "beam": C.BEAM,
                                   "window_s": C.WHISPER_WINDOW_S, "batch": C.WHISPER_BATCH,
                                   "audio_s": len(audio) / 16000, "took_s": round(took, 2),
                                   "rtf": round(took / (len(audio) / 16000), 3),
                                   "word_recall_of_spoken_prefix": round(spoken, 3),
                                   "cpu_count": os.cpu_count(), "text": line})
    assert took < 0.8 * len(audio) / 16000          # keeps up with margin for the browser
    assert spoken > 0.9                             # nothing dropped (defect F2 was 7 of 134 words)


# ----------------------------------------------------------------------------- end to end over MCP

def _result(res):
    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    if sc is not None:
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    return json.loads(res.content[0].text)


async def _call(sessions, tool, args=None):
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    params = StdioServerParameters(command=sys.executable, args=[str(C.HERE / "mcp_server.py")],
                                   env=dict(os.environ, LECTURE_SESSIONS_DIR=str(sessions)), cwd=str(C.HERE))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            t = time.monotonic()
            res = await s.call_tool(tool, args or {})
            return _result(res), time.monotonic() - t


def _wait_log(folder, pattern, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        log = (Path(folder) / "capture.log").read_text(encoding="utf-8", errors="replace") \
            if (Path(folder) / "capture.log").exists() else ""
        if pattern in log:
            return log
        time.sleep(0.5)
    pytest.fail(f"'{pattern}' not in capture.log after {timeout}s:\n{log[-2000:]}")


@req("AC-1", "AC-4", "MCP-2", "MCP-3", "MCP-4", "FR-M5", "FR-M6", "FR-M4", "FR-A3", "FR-T1", "FR-T6",
     "NFR-1", "FR-M1", "AC-2")
def test_E2E_capture_over_mcp_survives_server_restart(tmp_path):
    sessions = tmp_path / "sessions"
    # AC-1 / NFR-1: start returns fast and a session folder appears
    r, took_start = asyncio.run(_call(sessions, "start_capture", {"name": "E2E interfaces", "model": "small.en"}))
    assert r["ok"], r
    folder = Path(r["folder"])
    assert folder.is_dir() and took_start < 5
    # The MCP server process has now EXITED (client closed). Capture must still be running [FR-M5].
    pid = json.loads((folder / "launch.json").read_text())["pid"]
    assert winfind.pid_alive(pid)
    _wait_log(folder, "Whisper: model=", 180)
    # Lecture with a pause in the middle [FR-A3]
    speak(LECTURE_A)
    time.sleep(8)
    speak(LECTURE_B)
    time.sleep(1)
    status, _ = asyncio.run(_call(sessions, "capture_status"))      # a NEW server instance [FR-M5]
    assert status["state"] == "RUNNING" and status["folder"] == str(folder)
    t = time.monotonic()
    stopped, _ = asyncio.run(_call(sessions, "stop_capture", {"wait_seconds": 90}))
    took_stop = time.monotonic() - t
    assert stopped["state"] == "FINISHED" and stopped["ok"], stopped     # AC-4
    done = json.loads((folder / "DONE").read_text())
    lines = (folder / "transcript.txt").read_text(encoding="utf-8").splitlines()
    log = (folder / "capture.log").read_text(encoding="utf-8")
    save_evidence("E2E_mcp_capture", {"start_s": round(took_start, 2), "stop_s": round(took_stop, 2),
                                      "done": done, "transcript": lines, "frames": stopped["frames"],
                                      "folder_name": folder.name,
                                      "recall_A": round(recall(LECTURE_A, " ".join(lines)), 3),
                                      "recall_B": round(recall(LECTURE_B, " ".join(lines)), 3)})
    assert re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}_E2E_interfaces", folder.name)     # FR-M1
    assert took_stop < 90                                                          # AC-4
    assert done["status"] == "ok" and done["transcription_errors"] == 0
    assert all(re.match(r"\[\d\d:\d\d:\d\d\] \S", l) for l in lines)              # FR-T6
    assert len(lines) >= 2                       # pause split the speech into separate lines [FR-A3]
    ts = [int(l[1:3]) * 3600 + int(l[4:6]) * 60 + int(l[7:9]) for l in lines]
    assert ts == sorted(ts) and ts[-1] - ts[0] >= 8
    assert recall(LECTURE_A, " ".join(lines)) > 0.8 and recall(LECTURE_B, " ".join(lines)) > 0.8   # AC-2
    assert "mailbox" in " ".join(lines).lower() and "modport" in " ".join(lines).lower()
    assert stopped["frames"] >= 1 and (folder / "STOP").exists()
    assert "Audio: loopback" in log and "Traceback" not in log                     # FR-M6 output in log


@req("MCP-1", "MCP-3", "FR-M6")
def test_MCP_protocol_lists_four_tools(tmp_path):
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=[str(C.HERE / "mcp_server.py")],
                                       env=dict(os.environ, LECTURE_SESSIONS_DIR=str(tmp_path)), cwd=str(C.HERE))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = sorted(t.name for t in (await s.list_tools()).tools)
                wins = _result(await s.call_tool("list_windows", {}))
                st = _result(await s.call_tool("capture_status", {}))
                return tools, wins, st
    tools, wins, st = asyncio.run(go())
    assert tools == ["capture_status", "list_windows", "start_capture", "stop_capture"]
    assert isinstance(wins, list) and len(wins) > 0
    assert st["state"] == "NONE"
