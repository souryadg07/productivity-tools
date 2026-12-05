"""Fast tests: no audio hardware, no Whisper download. Fake models stand in for faster-whisper."""
import asyncio
import datetime as dt
import json
import os
import queue
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

import capture as C
import mcp_server as M

req = pytest.mark.req


# ----------------------------------------------------------------------------- helpers

class FakeModel:
    """Records transcribe() kwargs; returns one segment saying `reply` (or a counter)."""

    def __init__(self, reply=None):
        self.calls = []
        self.reply = reply

    def transcribe(self, audio, **kw):
        self.calls.append(SimpleNamespace(audio=audio, **kw))
        text = self.reply if self.reply is not None else f"chunk {len(self.calls)}"
        return iter([SimpleNamespace(text=" " + text)]), None


class FakeClock:
    def __init__(self, t=0.0):
        self.t = t

    def elapsed(self):
        return self.t


def tone(seconds, rate=48000, channels=2, freq=440.0, amp=0.3):
    t = np.arange(int(seconds * rate)) / rate
    mono = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return np.repeat(mono, channels)  # interleaved


def make_worker(tmp_path, model=None, chunk_s=30, clock=None, rate=48000, channels=2):
    q = queue.Queue()
    w = C.TranscribeWorker(q, tmp_path / "transcript.txt", channels, rate, clock or FakeClock(),
                           lambda: (model or FakeModel(), "cpu", "int8"), chunk_s,
                           __import__("logging").getLogger("test"))
    w.model = model or FakeModel()
    return w, q


def feed(q, seconds, t_start=0.0, block_s=0.1, rate=48000, channels=2, silent=False):
    n = int(round(seconds / block_s))
    for i in range(n):
        b = tone(block_s, rate, channels)
        q.put((t_start + i * block_s, b * 0 if silent else b))


# ----------------------------------------------------------------------------- audio / transcript

@req("FR-A4")
def test_FR_A4_downmix_and_resample_48k_stereo():
    x = tone(1.0, 48000, 2, freq=1000)
    y = C.to_mono_16k(x, 2, 48000)
    assert y.dtype == np.float32 and y.ndim == 1 and len(y) == 16000
    peak_hz = np.argmax(np.abs(np.fft.rfft(y))) * 16000 / len(y)
    assert abs(peak_hz - 1000) < 5


@req("FR-A4")
def test_FR_A4_resample_44k1_and_multichannel():
    x = tone(2.0, 44100, 6)
    y = C.to_mono_16k(x, 6, 44100)
    assert len(y) == 32000


@req("FR-T4")
def test_FR_T4_prompt_has_glossary_and_previous_tail():
    p0 = C.build_prompt("")
    for term in ("always_ff", "mailbox", "covergroup", "modport", "randomize"):
        assert term in p0
    prev = " ".join(f"word{i}" for i in range(200))
    p = C.build_prompt(prev)
    assert p.startswith(C.GLOSSARY) and p.endswith("word199")
    tail = p[len(C.GLOSSARY):].strip()
    assert len(tail) <= C.PROMPT_TAIL_CHARS and tail.startswith("word")   # cut at a word boundary


@req("FR-T6", "FR-S6")
def test_FR_T6_timestamp_format():
    assert C.fmt_ts(0) == "00:00:00"
    assert C.fmt_ts(3725.9) == "01:02:05"
    assert C.fmt_ts(3725, "-") == "01-02-05"


@req("FR-T6", "NFR-3", "FR-T5", "FR-T4")
def test_FR_T6_line_written_and_flushed_immediately(tmp_path):
    model = FakeModel("the mailbox connects generator and driver")
    w, _ = make_worker(tmp_path, model)
    w.prev_text = "previous sentence"
    line = w.transcribe_chunk(65.0, np.full(16000 * 5, 0.1, np.float32))
    assert line == "[00:01:05] the mailbox connects generator and driver\n"
    # readable by another handle while the worker is still alive (flushed + fsynced)
    assert (tmp_path / "transcript.txt").read_text(encoding="utf-8") == line
    kw = model.calls[0]
    assert kw.vad_filter is True                                    # FR-T5
    assert kw.initial_prompt.endswith("previous sentence")          # FR-T4
    assert kw.language == "en"
    assert (kw.chunk_length, kw.batch_size, kw.beam_size) == (C.WHISPER_WINDOW_S, 8, 5)   # FR-T7
    assert w.prev_text == "the mailbox connects generator and driver"


@req("FR-T7")
def test_FR_T7_greedy_while_behind_then_back_to_beam5(tmp_path):
    model = FakeModel("x")
    w, q = make_worker(tmp_path, model, chunk_s=30)
    for i in range(400):                       # 40 s of audio waiting in the queue = behind
        q.put((i * 0.1, np.zeros(9600, np.float32)))
    w.transcribe_chunk(0, np.full(16000, 0.1, np.float32))
    while not q.empty():
        q.get()
    w.transcribe_chunk(30, np.full(16000, 0.1, np.float32))
    assert [c.beam_size for c in model.calls] == [C.BEAM_BEHIND, C.BEAM] == [1, 5]


@req("FR-A3")
def test_FR_A3_silent_chunk_never_reaches_whisper(tmp_path):
    model = FakeModel()
    w, _ = make_worker(tmp_path, model)
    assert w.transcribe_chunk(0, np.zeros(16000 * 30, np.float32)) is None
    assert model.calls == [] and w.skipped_silent == 1
    assert not (tmp_path / "transcript.txt").exists()


@req("FR-A3")
def test_FR_A3_empty_text_writes_no_line(tmp_path):
    w, _ = make_worker(tmp_path, FakeModel(""))
    assert w.transcribe_chunk(0, np.full(16000 * 3, 0.1, np.float32)) is None
    assert not (tmp_path / "transcript.txt").exists()


@req("FR-A3")
def test_FR_A3_pause_gap_flushes_with_correct_timestamp(tmp_path):
    w, q = make_worker(tmp_path)
    feed(q, 5.0, t_start=10.0)            # 5 s of speech at 00:00:10
    feed(q, 3.0, t_start=100.0)           # resumes after a 85 s pause
    while not q.empty():
        w._push(*q.get())
    lines = (tmp_path / "transcript.txt").read_text(encoding="utf-8").splitlines()
    assert lines == ["[00:00:10] chunk 1"]  # flushed at the gap, not merged with later audio
    assert w._t0 == 100.0


@req("FR-T1", "FR-M4", "FR-T6")
def test_FR_T1_chunks_of_30s_and_final_partial(tmp_path):
    model = FakeModel()
    w, q = make_worker(tmp_path, model, chunk_s=30)
    feed(q, 65.0)                          # 30 + 30 + 5 s
    w.input_done.set()
    w.run()
    lines = (tmp_path / "transcript.txt").read_text(encoding="utf-8").splitlines()
    assert lines == ["[00:00:00] chunk 1", "[00:00:30] chunk 2", "[00:01:00] chunk 3"]
    assert [round(len(c.audio) / 16000, 1) for c in model.calls] == [30.0, 30.0, 5.0]


@req("FR-M4")
def test_FR_M4_final_partial_under_2s_dropped(tmp_path):
    model = FakeModel()
    w, q = make_worker(tmp_path, model)
    feed(q, 1.5)
    w.input_done.set()
    w.run()
    assert model.calls == []


@req("FR-T3")
def test_FR_T3_auto_falls_back_to_cpu_int8(monkeypatch):
    made = []

    class WM:
        def __init__(self, name, device, compute_type):
            made.append((name, device, compute_type))
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", SimpleNamespace(WhisperModel=WM, BatchedInferencePipeline=lambda model: model))
    monkeypatch.setattr(C, "cuda_usable", lambda m, log: False)
    _, dev, ct = C.load_model("small.en", "auto", __import__("logging").getLogger("t"))
    assert (dev, ct) == ("cpu", "int8") and made == [("small.en", "cpu", "int8")]


@req("FR-T3")
def test_FR_T3_cuda_float16_then_inprocess_failure_falls_back(monkeypatch):
    made = []

    class WM:
        def __init__(self, name, device, compute_type):
            made.append((device, compute_type))
            if device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found")
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", SimpleNamespace(WhisperModel=WM, BatchedInferencePipeline=lambda model: model))
    monkeypatch.setattr(C, "cuda_usable", lambda m, log: True)
    _, dev, ct = C.load_model("small.en", "auto", __import__("logging").getLogger("t"))
    assert made == [("cuda", "float16"), ("cpu", "int8")] and (dev, ct) == ("cpu", "int8")


@req("FR-T2", "SEC-8")
def test_SEC8_cli_defaults_match_spec():
    a = C.parse_args([])
    assert (a.name, a.folder, a.window, a.interval, a.min_change, a.keep_all, a.model, a.device, a.chunk) == \
        ("lecture", "", "", 2.0, 0.005, False, "small.en", "auto", 30.0)
    a = C.parse_args(["--model", "large-v3", "--device", "cuda", "--keep-all", "--min-change", "0.002"])
    assert (a.model, a.device, a.keep_all, a.min_change) == ("large-v3", "cuda", True, 0.002)


# ----------------------------------------------------------------------------- screenshots

def img(color=255, size=(1920, 1080), box=None, box_color=0):
    im = Image.new("RGB", size, (color, color, color))
    if box:
        im.paste((box_color,) * 3, box)
    return im


@req("FR-S5")
def test_FR_S5_thumbnail_is_gray_480():
    t = C.make_thumb(img(size=(1920, 1080)))
    assert t.shape == (270, 480) and t.dtype == np.int16


@req("FR-S5")
def test_FR_S5_dedupe_thresholds():
    base = C.make_thumb(img())
    assert C.frame_changed(None, base, 0.005)[0] is True                       # first frame
    assert C.frame_changed(base, C.make_thumb(img()), 0.005)[0] is False       # identical
    assert C.frame_changed(base, C.make_thumb(img(240)), 0.005)[0] is False    # diff 15 <= 25 everywhere
    small = C.make_thumb(img(box=(0, 0, 40, 40)))                              # ~0.08% of pixels
    assert C.frame_changed(base, small, 0.005)[0] is False
    assert C.frame_changed(base, small, 0.0002)[0] is True                     # lower --min-change catches it
    big = C.make_thumb(img(box=(0, 0, 400, 200)))                              # ~3.9%
    changed, frac = C.frame_changed(base, big, 0.005)
    assert changed and 0.03 < frac < 0.05
    assert C.frame_changed(base, C.make_thumb(img(size=(1280, 1024))), 0.005)[0] is True  # resized


@req("FR-S6")
def test_FR_S6_frame_names_and_collisions(tmp_path):
    p = C.frame_path(tmp_path, 3725.4)
    assert p.name == "01-02-05.png"
    p.write_bytes(b"x")
    assert C.frame_path(tmp_path, 3725.9).name == "01-02-05_1.png"


@req("FR-S5", "FR-S6")
def test_FR_S5_worker_saves_only_on_change(tmp_path):
    frames = [img(), img(), img(box=(0, 0, 600, 400)), img(box=(0, 0, 600, 400))]

    class FakeShot:
        def __init__(self, im):
            self.size = im.size
            self.bgra = im.convert("RGBA").tobytes("raw", "BGRA")

    class FakeSct:
        monitors = [None, {"left": 0, "top": 0, "width": 1920, "height": 1080}]

        def grab(self, region):
            return FakeShot(frames.pop(0))
    clock = FakeClock(0)
    w = C.ScreenWorker(tmp_path, clock, threading.Event(), 2.0, 0.005, False, None, None)
    saved = []
    for t in (0, 2, 4, 6):
        clock.t = t
        saved.append(w.tick(FakeSct()))
    assert [p.name if p else None for p in saved] == ["00-00-00.png", None, "00-00-04.png", None]
    assert w.saved == 2 and w.grabbed == 4
    # --keep-all
    frames[:] = [img(), img()]
    w2 = C.ScreenWorker(tmp_path / "k", clock, threading.Event(), 2.0, 0.005, True, None, None)
    (tmp_path / "k").mkdir()
    clock.t = 10
    w2.tick(FakeSct()); clock.t = 12; w2.tick(FakeSct())
    assert w2.saved == 2


# ----------------------------------------------------------------------------- session management

@req("FR-M1")
def test_FR_M1_session_folder_name():
    now = dt.datetime(2026, 12, 4, 21, 5, 9)
    assert C.session_folder_name("L07 interfaces", now) == "2026-12-04_210509_L07_interfaces"
    assert C.session_folder_name("a/b:c?", now) == "2026-12-04_210509_a_b_c"
    assert C.session_folder_name("  ", now) == "2026-12-04_210509_lecture"


@req("FR-M2")
def test_FR_M2_os_lock_allows_one_capture(tmp_path):
    a = C.acquire_lock(tmp_path)
    assert a is not None
    assert C.acquire_lock(tmp_path) is None        # second capture refused
    a.close()                                       # released on exit / crash
    b = C.acquire_lock(tmp_path)
    assert b is not None
    b.close()


def _mk_session(root, name, pid=None, done=None, stop=False):
    d = root / name
    (d / "frames").mkdir(parents=True)
    if pid is not None:
        (d / "session.json").write_text(json.dumps({"pid": pid, "name": name}))
    if done is not None:
        (d / "DONE").write_text(json.dumps(done))
    if stop:
        (d / "STOP").write_text("x")
    return d


DEAD_PID = 4194300  # above the Windows PID range in practice


@req("FR-M5", "MCP-3")
def test_FR_M5_state_is_read_from_disk(tmp_path):
    fin = _mk_session(tmp_path, "2026-01-01_000000_a", pid=DEAD_PID, done={"status": "ok"})
    bad = _mk_session(tmp_path, "2026-01-01_000001_b", pid=DEAD_PID, done={"status": "error"})
    run = _mk_session(tmp_path, "2026-01-01_000002_c", pid=os.getpid())
    stp = _mk_session(tmp_path, "2026-01-01_000003_d", pid=os.getpid(), stop=True)
    dead = _mk_session(tmp_path, "2026-01-01_000004_e", pid=DEAD_PID)
    assert [M.session_state(d) for d in (fin, bad, run, stp, dead)] == \
        ["FINISHED", "FAILED", "RUNNING", "STOPPING", "CRASHED"]
    assert M.active_session(tmp_path) == stp


@req("FR-M2", "MCP-2")
def test_FR_M2_start_refused_while_running(tmp_path):
    _mk_session(tmp_path, "2026-01-01_000000_x", pid=os.getpid())
    r = M.do_start_capture("y", root=tmp_path)
    assert r["ok"] is False and "already running" in r["error"]


@req("FR-T2", "MCP-2")
def test_FR_T2_model_choices_validated(tmp_path):
    for m in ("tiny.en", "base.en", "small.en", "medium.en", "large-v3"):
        assert m in M.MODELS
    r = M.do_start_capture("x", model="huge.en", root=tmp_path)
    assert r["ok"] is False and "Unknown model" in r["error"]
    assert not any(tmp_path.iterdir())             # no folder created on rejection


@req("FR-S2", "MCP-2")
def test_FR_S2_unknown_window_rejected_with_choices(tmp_path):
    r = M.do_start_capture("x", window="no-such-window-zz9", root=tmp_path)
    assert r["ok"] is False and isinstance(r["windows"], list)


@req("MCP-3")
def test_MCP3_report_counts(tmp_path):
    d = _mk_session(tmp_path, "2026-01-01_000000_r", pid=DEAD_PID, done={"status": "ok", "frames": 2})
    (d / "frames" / "00-00-00.png").write_bytes(b"")
    (d / "frames" / "00-00-04.png").write_bytes(b"")
    (d / "transcript.txt").write_text("[00:00:00] a\n[00:00:30] b\n", encoding="utf-8")
    (d / "capture.log").write_text("l1\nl2\n", encoding="utf-8")
    r = M.session_report(d)
    assert (r["state"], r["frames"], r["transcript_lines"], r["last_line"], r["log_tail"]) == \
        ("FINISHED", 2, 2, "[00:00:30] b", ["l1", "l2"])


@req("MCP-4", "FR-M3")
def test_MCP4_stop_writes_stop_and_times_out_while_transcribing(tmp_path):
    d = _mk_session(tmp_path, "2026-01-01_000000_s", pid=os.getpid())   # "alive", never writes DONE
    r = asyncio.run(M.do_stop_capture(wait_seconds=1, root=tmp_path, poll=0.2))
    assert (d / "STOP").exists()
    assert r["state"] == "STOPPING" and r["ok"] is False and "capture_status" in r["note"]


@req("MCP-4")
def test_MCP4_stop_returns_when_done_appears(tmp_path):
    d = _mk_session(tmp_path, "2026-01-01_000000_s", pid=os.getpid())

    def finish():
        (d / "DONE").write_text(json.dumps({"status": "ok"}))
    threading.Timer(0.5, finish).start()
    r = asyncio.run(M.do_stop_capture(wait_seconds=10, root=tmp_path, poll=0.1))
    assert r["state"] == "FINISHED" and r["ok"] is True


@req("NFR-4")
def test_NFR4_no_network_code_in_sources():
    """Only faster-whisper's model download touches the network; our code has no network calls."""
    import re as _re
    for f in ("capture.py", "mcp_server.py", "winfind.py"):
        src = (Path(C.HERE) / f).read_text(encoding="utf-8")
        assert not _re.search(r"\b(import (socket|requests|urllib|http)|from (socket|requests|urllib|http)\b|https?://)",
                              src), f


# ----------------------------------------------------------------------------- skill

@req("FR-N1", "FR-N2", "FR-N3", "FR-N4", "FR-N5", "FR-N6", "FR-N7", "FR-N8", "FR-N9", "FR-N10")
def test_FR_N_skill_covers_every_rule():
    s = (Path(C.HERE) / "SKILL.md").read_text(encoding="utf-8")
    assert s.startswith("---\nname: lecture-notes\n")
    heads = ["## Mind map", "## Summary", "## Key concepts", "## Syntax and code", "## Gotchas",
             "## Recall sheet", "## Added context", "## Self-test"]
    pos = [s.find(h) for h in heads]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), "template sections missing or out of order"
    for marker in ("// reconstructed from audio - verify against video", "> [unclear ~HH:MM:SS]",
                   "sessions/index.md", "~40", "~15%", "/lecture-notes", "verilator --lint-only",
                   "EDA Playground", "Do not add topics",
                   "**In one line:**", "**How it works:**", "**Remember:**", "```text", "~70 characters"):
        assert marker in s, marker
    for tag in ("FR-N1", "FR-N2", "FR-N3", "FR-N4", "FR-N5", "FR-N6", "FR-N7", "FR-N8", "FR-N9", "FR-N10"):
        assert f"[{tag}]" in s or f"{tag}]" in s, tag
