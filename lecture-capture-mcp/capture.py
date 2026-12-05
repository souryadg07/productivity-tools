"""Lecture capture engine: system audio -> local Whisper transcript, plus deduplicated screenshots.

Standalone:  python capture.py --name "L07 interfaces" --window Chrome      (Ctrl+C to stop)
Via MCP:     launched hidden by mcp_server.py with --folder; stopped by a STOP file.

Requirement tags in [brackets] refer to req.md; tools/trace.py builds TRACEABILITY.md from them.
[NFR-4] Everything runs on this machine: no network code here; the only download is faster-whisper's
one-time model fetch from Hugging Face on first use.
"""
import argparse
import datetime as dt
import json
import logging
import math
import msvcrt
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

import winfind

HERE = Path(__file__).resolve().parent
SESSIONS = HERE / "sessions"
LOCK_NAME = ".capture.lock"
TARGET_SR = 16000            # [FR-A4]
MIN_FINAL_CHUNK_S = 2.0      # [FR-M4] last partial chunk is transcribed only if longer than this
GAP_FLUSH_S = 2.0            # [FR-A3] no audio for this long = paused; flush what is buffered
SILENCE_PEAK = 1e-4          # [FR-A3] chunks quieter than this are digital silence, never sent to Whisper
PIXEL_THRESH = 25            # [FR-S5] [NFR-5] with --min-change 0.005: frames only on real screen changes
THUMB_W = 480                # [FR-S5]
PROMPT_TAIL_CHARS = 200      # [FR-T4]
# [FR-T7] Decoding window. Whisper stops after the first sentence on dense 2x speech in a full 30 s
# window (measured: 7 of 134 words), and sequential decoding then re-encodes once per sentence
# (35-49 s per 30 s chunk on CPU). VAD-split windows of <=12 s decoded as one batch give the full
# text at RTF ~0.36 on CPU (BUILD_LOG.md, defect F2).
WHISPER_WINDOW_S = 12
WHISPER_BATCH = 8
BEAM = 5                     # normal beam width
BEAM_BEHIND = 1              # [FR-T7] greedy while the backlog exceeds one chunk, to catch up
CREATE_NO_WINDOW = 0x08000000

# [FR-T4] Kept short: Whisper keeps only the last ~223 prompt tokens, and the previous-chunk tail goes after it.
GLOSSARY = (
    "SystemVerilog lecture. module, logic, always_ff, always_comb, always_latch, posedge, negedge, "
    "interface, modport, clocking block, program, package, typedef, enum, struct, packed, "
    "dynamic array, associative array, queue, class, extends, virtual, rand, randc, constraint, "
    "randomize, mailbox, semaphore, fork, join_any, join_none, covergroup, coverpoint, bins, "
    "assert property, sequence, UVM, testbench, DUT, $display, non-blocking."
)


# ----------------------------------------------------------------------------- pure helpers

def fmt_ts(seconds, sep=":"):
    """[FR-T6] [FR-S6] Session-relative time as HH:MM:SS (sep='-' for file names)."""
    s = max(0, int(seconds))
    return f"{s // 3600:02d}{sep}{s % 3600 // 60:02d}{sep}{s % 60:02d}"


def session_folder_name(name, now):
    """[FR-M1] <YYYY-MM-DD_HHMMSS>_<name>, name made filesystem-safe."""
    safe = re.sub(r"[^\w\-]+", "_", name).strip("_") or "lecture"
    return f"{now:%Y-%m-%d_%H%M%S}_{safe}"


def to_mono_16k(raw, channels, rate):
    """[FR-A4] Interleaved float32 at the device rate -> mono float32 at 16 kHz."""
    from scipy.signal import resample_poly
    x = np.asarray(raw, dtype=np.float32)
    if channels > 1:
        x = x[: len(x) - len(x) % channels].reshape(-1, channels).mean(axis=1)
    if rate != TARGET_SR:
        g = math.gcd(int(rate), TARGET_SR)
        x = resample_poly(x, TARGET_SR // g, int(rate) // g)
    return x.astype(np.float32, copy=False)


def build_prompt(prev_text):
    """[FR-T4] Glossary plus the tail of the previous chunk (cut at a word boundary)."""
    tail = (prev_text or "").strip()
    if len(tail) > PROMPT_TAIL_CHARS:
        tail = tail[-PROMPT_TAIL_CHARS:]
        tail = tail[tail.find(" ") + 1:] if " " in tail else tail
    return f"{GLOSSARY} {tail}".strip()


def make_thumb(img):
    """[FR-S5] Grayscale thumbnail 480 px wide as int16 (so differences do not wrap)."""
    from PIL import Image
    w, h = img.size
    th = max(1, round(h * THUMB_W / w))
    return np.asarray(img.convert("L").resize((THUMB_W, th), Image.BILINEAR), dtype=np.int16)


def frame_changed(prev, cur, min_change):
    """[FR-S5] Returns (changed, fraction). A pixel counts as changed if |diff| > 25;
    the frame counts as changed if that fraction exceeds min_change. First frame or a
    size change (window resized) always counts."""
    if prev is None or prev.shape != cur.shape:
        return True, 1.0
    frac = float((np.abs(cur - prev) > PIXEL_THRESH).mean())
    return frac > min_change, frac


def frame_path(frames_dir, elapsed):
    """[FR-S6] frames/HH-MM-SS.png on the transcript clock; suffix _1, _2.. if a second repeats."""
    base = fmt_ts(elapsed, "-")
    p = Path(frames_dir) / f"{base}.png"
    i = 1
    while p.exists():
        p = Path(frames_dir) / f"{base}_{i}.png"
        i += 1
    return p


class Clock:
    """One monotonic clock shared by transcript lines and frame names [FR-S6]."""

    def __init__(self):
        self.t0 = time.monotonic()

    def elapsed(self):
        return time.monotonic() - self.t0


# ----------------------------------------------------------------------------- audio

class LoopbackSource:
    """[FR-A1] [FR-A2] WASAPI loopback of the default output device. Only a device flagged
    isLoopbackDevice is opened, so microphones are never captured.
    [FR-A3] Callback mode: when playback pauses Windows delivers no buffers, the callback simply
    is not called, and nothing blocks or errors."""

    def __init__(self, out_q, clock, log):
        self.q, self.clock, self.log = out_q, clock, log
        self.pa = self.stream = self.device = None
        self.channels = self.rate = None

    def start(self):
        import pyaudiowpatch as pyaudio
        self.pa = pyaudio.PyAudio()
        wasapi = self.pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        spk = self.pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not spk.get("isLoopbackDevice"):
            for lb in self.pa.get_loopback_device_info_generator():
                if spk["name"] in lb["name"]:
                    spk = lb
                    break
            else:
                raise RuntimeError(f"No WASAPI loopback device for default output '{spk['name']}'")
        if not spk.get("isLoopbackDevice"):  # [FR-A2] hard guarantee
            raise RuntimeError(f"Refusing non-loopback device '{spk['name']}'")
        self.device = spk
        self.channels = int(spk["maxInputChannels"])
        self.rate = int(spk["defaultSampleRate"])
        self._continue = pyaudio.paContinue
        self.stream = self.pa.open(format=pyaudio.paFloat32, channels=self.channels, rate=self.rate,
                                   input=True, input_device_index=spk["index"],
                                   frames_per_buffer=int(self.rate * 0.1),
                                   stream_callback=self._cb)
        self.stream.start_stream()
        self.log.info("Audio: loopback '%s' %d Hz %d ch", spk["name"], self.rate, self.channels)

    def _cb(self, in_data, frame_count, time_info, status):
        self.q.put((self.clock.elapsed(), np.frombuffer(in_data, dtype=np.float32).copy()))
        return (None, self._continue)

    def stop(self):
        try:
            if self.stream is not None:
                self.stream.stop_stream()
                self.stream.close()
        finally:
            if self.pa is not None:
                self.pa.terminate()


# ----------------------------------------------------------------------------- whisper

def _add_nvidia_dll_dirs():
    """Let ctranslate2 find cuBLAS/cuDNN DLLs installed via pip (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    for sp in sys.path:
        nv = Path(sp) / "nvidia"
        if nv.is_dir():
            for b in nv.glob("*/bin"):
                os.add_dll_directory(str(b))
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


def probe_cuda(model_name):
    """Child-process body for --probe-cuda: exit 0 only if a real CUDA inference works."""
    _add_nvidia_dll_dirs()
    from faster_whisper import WhisperModel
    m = WhisperModel(model_name, device="cuda", compute_type="float16")
    segs, _ = m.transcribe(np.zeros(TARGET_SR, np.float32), language="en")
    list(segs)
    return 0


def cuda_usable(model_name, log):
    """[FR-T3] Missing CUDA DLLs can kill the process outright (not just raise), so the CUDA
    attempt runs in a throw-away child process first."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() == 0:
            log.info("CUDA: no CUDA device visible to ctranslate2")
            return False
    except Exception as e:
        log.info("CUDA: ctranslate2 check failed: %s", e)
        return False
    try:
        r = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--probe-cuda", "--model", model_name],
                           capture_output=True, text=True, timeout=900, creationflags=CREATE_NO_WINDOW)
    except Exception as e:
        log.warning("CUDA probe could not run: %s", e)
        return False
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        log.warning("CUDA probe failed (exit %s): %s", r.returncode, " | ".join(tail))
        return False
    return True


def load_model(model_name, device, log):
    """[FR-T2] [FR-T3] Returns (pipeline, device, compute_type). auto = CUDA float16, else CPU int8.
    The model is wrapped in faster-whisper's BatchedInferencePipeline [FR-T7]."""
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    if device in ("auto", "cuda"):
        _add_nvidia_dll_dirs()
    if device == "auto":
        device = "cuda" if cuda_usable(model_name, log) else "cpu"
    compute = "float16" if device == "cuda" else "int8"
    try:
        model = WhisperModel(model_name, device=device, compute_type=compute)
    except Exception:
        if device != "cuda":
            raise
        log.exception("CUDA model load failed in-process; falling back to CPU int8")
        device, compute = "cpu", "int8"
        model = WhisperModel(model_name, device=device, compute_type=compute)
    log.info("Whisper: model=%s device=%s compute=%s batched window=%ss", model_name, device, compute,
             WHISPER_WINDOW_S)
    return BatchedInferencePipeline(model=model), device, compute


class TranscribeWorker(threading.Thread):
    """[FR-T1] Collects loopback audio into chunks and transcribes them while playback continues.
    Model loading happens inside this thread [NFR-1]; audio queues up meanwhile."""

    def __init__(self, audio_q, transcript_path, channels, rate, clock, loader, chunk_s, log):
        super().__init__(name="whisper", daemon=True)
        self.q, self.path, self.channels, self.rate = audio_q, Path(transcript_path), channels, rate
        self.clock, self.loader, self.chunk_s, self.log = clock, loader, chunk_s, log
        self.input_done = threading.Event()   # set when audio capture has stopped [FR-M4]
        self.model = self.device = None
        self.beam = BEAM
        self.prev_text = ""
        self.lines = self.chunks = self.skipped_silent = self.errors = 0
        self.failed = None
        self._buf, self._n, self._t0, self._last_t = [], 0, None, None

    # -- buffer management
    def _buffered_s(self):
        return self._n / self.channels / self.rate

    def _take(self):
        raw = np.concatenate(self._buf) if self._buf else np.zeros(0, np.float32)
        t0 = self._t0
        self._buf, self._n, self._t0 = [], 0, None
        return t0, raw

    def _push(self, t, block):
        # [FR-A3] a gap in delivery means playback paused: flush what we have so the
        # timestamp stays close to when it was said.
        if self._last_t is not None and t - self._last_t > GAP_FLUSH_S and self._buffered_s() >= MIN_FINAL_CHUNK_S:
            self._flush()
        if self._t0 is None:
            self._t0 = t
        self._buf.append(block)
        self._n += len(block)
        self._last_t = t

    def _flush(self):
        t0, raw = self._take()
        if len(raw) == 0:
            return
        audio = to_mono_16k(raw, self.channels, self.rate)
        self.transcribe_chunk(t0, audio)

    # -- transcription
    def transcribe_chunk(self, t0, audio):
        """[FR-T1] [FR-T4] [FR-T5] [FR-T6] Transcribe one 16 kHz mono chunk and append one line."""
        if audio.size == 0 or float(np.abs(audio).max()) < SILENCE_PEAK:   # [FR-A3] no empty chunks
            self.skipped_silent += 1
            return None
        start = time.monotonic()
        beam = self.beam if self.backlog_s() <= self.chunk_s else BEAM_BEHIND   # [FR-T7] catch up
        try:
            segments, _ = self.model.transcribe(
                audio, language="en", beam_size=beam,
                initial_prompt=build_prompt(self.prev_text),               # [FR-T4]
                vad_filter=True,                                           # [FR-T5]
                chunk_length=WHISPER_WINDOW_S, batch_size=WHISPER_BATCH,   # [FR-T7]
                condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception:
            self.errors += 1
            self.log.exception("Transcription failed for chunk at %s", fmt_ts(t0))
            return None
        took = time.monotonic() - start
        dur = audio.size / TARGET_SR
        self.chunks += 1
        # [FR-T7] evidence: real-time factor per chunk and current backlog
        self.log.info("chunk %s audio=%.1fs took=%.1fs rtf=%.2f beam=%d backlog=%.1fs words=%d",
                      fmt_ts(t0), dur, took, took / max(dur, 1e-6), beam, self.backlog_s(), len(text.split()))
        if not text:
            return None
        line = f"[{fmt_ts(t0)}] {text}\n"
        with open(self.path, "a", encoding="utf-8") as f:                 # [FR-T6] [NFR-3]
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        self.lines += 1
        self.prev_text = text
        return line

    def backlog_s(self):
        return self._buffered_s() + self.q.qsize() * 0.1  # callback blocks are ~0.1 s each

    def run(self):
        try:
            self.model, self.device, _ = self.loader()
        except Exception as e:
            self.failed = f"model load failed: {e}"
            self.log.exception("Whisper model load failed")
            return
        while True:
            try:
                t, block = self.q.get(timeout=0.25)
                self._push(t, block)
            except queue.Empty:
                if self.input_done.is_set():
                    break
                # [FR-A3] paused: nothing arriving
                if self._buf and self.clock.elapsed() - self._last_t > GAP_FLUSH_S \
                        and self._buffered_s() >= MIN_FINAL_CHUNK_S:
                    self._flush()
                continue
            if self._buffered_s() >= self.chunk_s:
                self._flush()
        # [FR-M4] last partial chunk
        if self._buffered_s() > MIN_FINAL_CHUNK_S:
            self._flush()
        else:
            self._take()


# ----------------------------------------------------------------------------- screen

COVERED = 0.05   # [FR-S8] share of the window hidden before switching to window content capture
                 # (ignores small always-on-top widgets such as a floating vendor button)


class ScreenWorker(threading.Thread):
    """[FR-S1]..[FR-S8] Periodic grabs of one window (tracked by handle) or the primary monitor;
    a covered window is rendered from its own content, so other windows on top do not leak into frames;
    a PNG is written only when the picture changed versus the last *saved* frame, so slow
    cumulative changes (typing code) still trigger a save."""

    def __init__(self, frames_dir, clock, stop_event, interval, min_change, keep_all, hwnd, log):
        super().__init__(name="screen", daemon=True)
        self.dir, self.clock, self.stop_event = Path(frames_dir), clock, stop_event
        self.interval, self.min_change, self.keep_all = interval, min_change, keep_all
        self.hwnd, self.log = hwnd, log
        self.prev = None
        self.saved = self.grabbed = self.skipped_min = self.screen_fallbacks = 0
        self.mode = None
        self._lost_logged = False

    def region(self, sct):
        if not self.hwnd:
            return sct.monitors[1]                         # [FR-S2] default: primary monitor
        if not winfind.is_window(self.hwnd):
            if not self._lost_logged:
                self.log.error("Target window closed; no more frames will be saved")
                self._lost_logged = True
            return None
        if winfind.is_minimized(self.hwnd):                # [FR-S4]
            self.skipped_min += 1
            return None
        r = winfind.window_rect(self.hwnd)                 # [FR-S3] re-read every frame
        if r is None:
            return None
        v = sct.monitors[0]                                # clip to the virtual desktop
        left, top = max(r[0], v["left"]), max(r[1], v["top"])
        right = min(r[0] + r[2], v["left"] + v["width"])
        bottom = min(r[1] + r[3], v["top"] + v["height"])
        if right - left < 16 or bottom - top < 16:
            return None
        return {"left": left, "top": top, "width": right - left, "height": bottom - top}

    def grab_window(self):
        """[FR-S8] The window's own pixels (correct even when covered), or None if Windows could
        not render it or returned an all-black picture; the caller then falls back to the screen."""
        from PIL import Image
        got = winfind.capture_window(self.hwnd)
        if got is None:
            return None
        w, h, bgra, box = got
        img = Image.frombytes("RGB", (w, h), bgra, "raw", "BGRX").crop(box)
        if img.getextrema() == ((0, 0), (0, 0), (0, 0)):
            return None
        return img

    MESSAGES = {
        "screen": "Frames: on-screen grab (target window is not covered)",
        "window": "Frames: target window is covered; capturing its own content",
        "fallback": "Frames: target window is covered but its content could not be captured; using the "
                    "on-screen grab, so the covering windows will show in frames",
    }

    def _set_mode(self, mode):
        if mode != self.mode and self.log:
            (self.log.warning if mode == "fallback" else self.log.info)(self.MESSAGES[mode])
        self.mode = mode

    def tick(self, sct):
        """[FR-S8] Uncovered window: on-screen grab, which includes GPU video overlays that
        PrintWindow misses (playing video comes out blank). Covered by more than COVERED of its
        area: the window's own content, which is right even when other windows are on top."""
        from PIL import Image
        reg = self.region(sct)
        if reg is None:
            return None
        t = self.clock.elapsed()
        img = None
        if self.hwnd and winfind.covered_fraction(self.hwnd) >= COVERED:
            img = self.grab_window()
            self._set_mode("window" if img is not None else "fallback")
            self.screen_fallbacks += img is None
        elif self.hwnd:
            self._set_mode("screen")
        if img is None:
            shot = sct.grab(reg)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        self.grabbed += 1
        thumb = make_thumb(img)
        changed, frac = frame_changed(self.prev, thumb, self.min_change)
        if not (self.keep_all or changed):                 # [FR-S5] dedupe, --keep-all disables
            return None
        p = frame_path(self.dir, t)                        # [FR-S6]
        img.save(p, "PNG")                                # [FR-S6] lossless; [NFR-3] written as captured
        self.prev = thumb
        self.saved += 1
        return p

    def run(self):
        import mss
        with mss.mss() as sct:
            nxt = time.monotonic()
            while not self.stop_event.is_set():
                try:
                    self.tick(sct)
                except Exception:
                    self.log.exception("Screenshot failed")
                nxt += self.interval                       # [FR-S1]
                wait = nxt - time.monotonic()
                if wait < 0:
                    nxt, wait = time.monotonic(), 0
                self.stop_event.wait(wait)


# ----------------------------------------------------------------------------- session

def parse_args(argv=None):
    """[SEC-8] Section 8 flags and defaults."""
    p = argparse.ArgumentParser(description="Capture a lecture: system audio transcript + screenshots.")
    p.add_argument("--name", default="lecture")
    p.add_argument("--folder", default="", help="session folder (set by the MCP server); default auto")
    p.add_argument("--window", default="", help="partial window title; empty = primary monitor")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--min-change", type=float, default=0.005)
    p.add_argument("--keep-all", action="store_true")
    p.add_argument("--model", default="small.en")
    p.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    p.add_argument("--chunk", type=float, default=30.0)
    p.add_argument("--probe-cuda", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--log-stderr", action="store_true", help=argparse.SUPPRESS)  # set by mcp_server.py
    return p.parse_args(argv)


def acquire_lock(sessions_dir):
    """[FR-M2] One capture at a time: an OS byte-range lock, released automatically if the
    process dies, so a crash never leaves a stale lock."""
    Path(sessions_dir).mkdir(parents=True, exist_ok=True)
    f = open(Path(sessions_dir) / LOCK_NAME, "a+")
    f.seek(0)
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        return None
    return f


def setup_logging(folder, to_stderr=False):
    """[FR-M6] All output to capture.log; console only when run interactively.
    to_stderr (set by the MCP server): stderr is already redirected into capture.log by the launcher,
    which holds the file open, so log there instead of opening the file a second time."""
    log = logging.getLogger("capture")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s", "%H:%M:%S")
    if to_stderr:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        log.addHandler(sh)
        return log
    fh = logging.FileHandler(Path(folder) / "capture.log", encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if sys.stderr is not None and sys.stderr.isatty():
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        log.addHandler(sh)
    return log


def write_json(path, data):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def run(args):
    winfind.set_dpi_aware()                                            # [FR-S7]
    folder = Path(args.folder) if args.folder else SESSIONS / session_folder_name(args.name, dt.datetime.now())
    (folder / "frames").mkdir(parents=True, exist_ok=True)              # [FR-M1]
    log = setup_logging(folder, args.log_stderr)
    log.info("Power throttling opt-out: %s", "ok" if winfind.disable_power_throttling() else "FAILED")  # [FR-T7]
    lock = acquire_lock(folder.parent)
    if lock is None:
        log.error("Another capture is already running (lock %s). Exiting.", folder.parent / LOCK_NAME)
        write_json(folder / "DONE", {"status": "error", "reason": "another capture is running"})
        return 4

    hwnd = None
    if args.window:
        hwnd = winfind.find_window(args.window)
        if not hwnd:
            log.error("No visible window title contains '%s'. Open windows: %s", args.window,
                      [t for _, t in winfind.list_windows()])
            write_json(folder / "DONE", {"status": "error", "reason": f"window '{args.window}' not found"})
            return 2
        log.info("Window: hwnd=%s title='%s'", hwnd, winfind.window_title(hwnd))
    else:
        log.info("Window: primary monitor")

    meta = {"name": args.name, "pid": os.getpid(), "started": dt.datetime.now().isoformat(timespec="seconds"),
            "args": {k: v for k, v in vars(args).items() if k != "probe_cuda"}, "window_hwnd": hwnd}
    write_json(folder / "session.json", meta)

    clock, stop = Clock(), threading.Event()
    screen = ScreenWorker(folder / "frames", clock, stop, args.interval, args.min_change, args.keep_all, hwnd, log)
    screen.start()                                                       # [NFR-1] screenshots start immediately

    audio_q = queue.Queue()
    source = LoopbackSource(audio_q, clock, log)
    try:
        source.start()
    except Exception as e:
        log.exception("Audio capture could not start")
        stop.set()
        screen.join(5)
        write_json(folder / "DONE", {"status": "error", "reason": f"audio: {e}", "frames": screen.saved})
        return 3

    worker = TranscribeWorker(audio_q, folder / "transcript.txt", source.channels, source.rate, clock,
                              lambda: load_model(args.model, args.device, log), args.chunk, log)
    worker.start()                                                       # [NFR-2] separate thread
    log.info("Capture running in %s", folder)

    reason, status = "STOP file", "ok"
    try:
        while True:                                                      # [FR-M3]
            if (folder / "STOP").exists():
                break
            if not worker.is_alive():
                reason, status = worker.failed or "transcriber stopped", "error"
                log.error("Stopping: %s", reason)
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        reason = "Ctrl+C"
    log.info("Stopping (%s): finishing screenshots and audio", reason)
    stop.set()
    screen.join(10)
    source.stop()
    worker.input_done.set()
    log.info("Finishing pending transcription (backlog %.0fs)", worker.backlog_s())
    worker.join()                                                        # [FR-M4] finish pending work
    summary = {"status": status, "reason": reason, "ended": dt.datetime.now().isoformat(timespec="seconds"),
               "duration": fmt_ts(clock.elapsed()), "frames": screen.saved, "screens_grabbed": screen.grabbed,
               "screen_fallbacks": screen.screen_fallbacks, "transcript_lines": worker.lines, "chunks": worker.chunks,
               "silent_chunks_skipped": worker.skipped_silent, "transcription_errors": worker.errors,
               "device": worker.device}
    write_json(folder / "DONE", summary)                                 # [FR-M4] [FR-M5]
    log.info("DONE %s", json.dumps(summary))
    lock.close()
    return 0 if status == "ok" else 1


def main(argv=None):
    args = parse_args(argv)
    if args.probe_cuda:
        return probe_cuda(args.model)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
