"""Live Win32 + screen tests. Open a small topmost Tk window (no sound)."""
import ctypes
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

import capture as C
import winfind

req = pytest.mark.req
HELPER = Path(__file__).parent / "helpers" / "tkwin.py"


def open_win(*args, life=20):
    title = f"LCAP-TEST-{uuid.uuid4().hex[:8]}"
    p = subprocess.Popen([sys.executable, str(HELPER), title, "--life", str(life), *args])
    for _ in range(100):
        h = winfind.find_window(title)
        if h:
            time.sleep(0.5)  # let it paint
            return p, title, h
        time.sleep(0.1)
    p.kill()
    pytest.fail("test window did not appear")


@pytest.fixture(autouse=True)
def _dpi():
    winfind.set_dpi_aware()


@req("FR-S7")
def test_FR_S7_process_becomes_per_monitor_dpi_aware():
    code = ("import ctypes, winfind; m = winfind.set_dpi_aware(); u = ctypes.windll.user32; "
            "u.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p; "
            "print(m, u.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(u.GetThreadDpiAwarenessContext())))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=str(C.HERE), check=True).stdout.split()
    assert out == ["per-monitor-v2", "2"]   # 2 = PROCESS_PER_MONITOR_DPI_AWARE


@req("FR-S2", "MCP-1")
def test_FR_S2_list_and_find_by_partial_title_case_insensitive():
    p, title, h = open_win()
    try:
        assert title in [t for _, t in winfind.list_windows()]
        assert winfind.find_window(title.lower()[5:]) == h
        assert winfind.find_window("zz-no-such-window-zz") is None
    finally:
        p.kill()


@req("FR-S3", "FR-S7")
def test_FR_S3_handle_survives_title_change_and_rect_is_reread():
    p, title, h = open_win("--rename-after", "1", "--move-after", "1")
    try:
        r1 = winfind.window_rect(h)
        time.sleep(2.0)
        assert winfind.window_title(h).endswith("renamed tab")   # like switching browser tabs
        assert winfind.is_window(h)
        r2 = winfind.window_rect(h)
        assert r1 != r2 and r2[2] > r1[2]                        # moved + resized, picked up
    finally:
        p.kill()


@req("FR-S4")
def test_FR_S4_minimized_window_is_skipped(tmp_path):
    p, title, h = open_win("--minimize-after", "1")
    try:
        time.sleep(2.0)
        assert winfind.is_minimized(h)
        import mss
        w = C.ScreenWorker(tmp_path, C.Clock(), threading.Event(), 1.0, 0.005, False, h, None)
        with mss.mss() as sct:
            assert w.tick(sct) is None
        assert w.skipped_min == 1 and not list(tmp_path.iterdir())
    finally:
        p.kill()


@req("FR-S1", "FR-S5", "FR-S6", "FR-S3", "AC-3")
def test_FR_S1_live_window_capture_with_dedupe(tmp_path):
    """Window changes once (slide one -> slide two) during ~6 s of 0.5 s grabs: exactly 2 PNGs."""
    p, title, h = open_win("--color-after", "3")
    try:
        stop = threading.Event()
        w = C.ScreenWorker(tmp_path, C.Clock(), stop, 0.5, 0.005, False, h,
                           __import__("logging").getLogger("t"))
        w.start()
        time.sleep(6.0)
        stop.set()
        w.join(5)
        pngs = sorted(x.name for x in tmp_path.glob("*.png"))
        assert w.grabbed >= 10                                   # FR-S1 interval honoured
        assert len(pngs) == 2, pngs                              # FR-S5 dedupe; AC-3 both slides kept
        assert all(len(n) in (12, 14) and n[2] == "-" for n in pngs)   # FR-S6 HH-MM-SS.png
        from PIL import Image
        im = Image.open(tmp_path / pngs[0])
        assert im.format == "PNG"
        r = winfind.window_rect(h)
        assert w.mode == "screen"                                # uncovered -> on-screen grab (FR-S8)
        assert abs(im.size[0] - r[2]) <= 2 and abs(im.size[1] - r[3]) <= 2   # FR-S7 physical pixels
    finally:
        p.kill()


def _mostly(img, rgb, frac=0.9):
    px = img.convert("RGB").resize((64, 40)).getdata()
    return sum(1 for p in px if all(abs(a - b) < 40 for a, b in zip(p, rgb))) / len(px) >= frac


@req("FR-S8", "FR-S7")
def test_FR_S8_covered_window_is_captured_from_its_own_content(tmp_path):
    """A red window opened on top fully covers the white target. The on-screen region is red,
    but the saved frame must show the target's own white content."""
    p, title, h = open_win()
    cover = subprocess.Popen([sys.executable, str(HELPER), "LCAP-COVER", "--bg", "red", "--text", " ",
                              "--geometry", "900x600+40+40", "--life", "20"])
    try:
        for _ in range(50):
            if winfind.find_window("LCAP-COVER"):
                break
            time.sleep(0.1)
        time.sleep(0.8)
        import mss
        from PIL import Image
        w = C.ScreenWorker(tmp_path, C.Clock(), threading.Event(), 1.0, 0.005, False, h,
                           __import__("logging").getLogger("t"))
        with mss.mss() as sct:
            shot = sct.grab(w.region(sct))
            on_screen = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            assert _mostly(on_screen, (255, 0, 0)), "precondition: target is covered by the red window"
            saved = w.tick(sct)
        assert saved is not None and w.mode == "window" and w.screen_fallbacks == 0
        frame = Image.open(saved)
        r, s = winfind.window_rect(h), winfind.render_scale(h)   # Tk is DPI-unaware: drawn at r / s
        assert abs(frame.size[0] - r[2] / s) <= 2 and abs(frame.size[1] - r[3] / s) <= 2   # no black border
        assert _mostly(frame.crop((0, 40, frame.size[0], frame.size[1])), (255, 255, 255), 0.9)
    finally:
        cover.kill()
        p.kill()


@req("FR-S8")
def test_FR_S8_uncovered_window_uses_on_screen_grab(tmp_path):
    """Nothing on top, or only a small widget (like a floating vendor button): the on-screen grab is
    used, because it includes GPU video overlays that window content capture shows as blank."""
    p, title, h = open_win()
    small = None
    try:
        import mss
        w = C.ScreenWorker(tmp_path, C.Clock(), threading.Event(), 1.0, 0.005, True, h,
                           __import__("logging").getLogger("t"))
        assert winfind.covered_fraction(h) < C.COVERED
        with mss.mss() as sct:
            assert w.tick(sct) is not None
        assert w.mode == "screen"
        small = subprocess.Popen([sys.executable, str(HELPER), "LCAP-SMALL", "--bg", "red", "--text", " ",
                                  "--geometry", "60x40+120+150", "--life", "20"])
        for _ in range(50):
            if winfind.find_window("LCAP-SMALL"):
                break
            time.sleep(0.1)
        time.sleep(0.5)
        assert 0 < winfind.covered_fraction(h) < C.COVERED
        with mss.mss() as sct:
            w.tick(sct)
        assert w.mode == "screen" and w.screen_fallbacks == 0
    finally:
        if small:
            small.kill()
        p.kill()


@req("FR-S5")
def test_FR_S5_keep_all_saves_every_grab(tmp_path):
    p, title, h = open_win()
    try:
        stop = threading.Event()
        w = C.ScreenWorker(tmp_path, C.Clock(), stop, 0.5, 0.005, True, h, None)
        w.start()
        time.sleep(3.0)
        stop.set()
        w.join(5)
        assert w.saved == w.grabbed >= 5
    finally:
        p.kill()


@req("FR-T7")
def test_FR_T7_power_throttling_opt_out_succeeds():
    code = "import winfind; print(winfind.disable_power_throttling())"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=str(C.HERE), check=True).stdout.strip()
    assert out == "True"


@req("FR-M5")
def test_FR_M5_pid_alive():
    import os
    assert winfind.pid_alive(os.getpid())
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert not winfind.pid_alive(p.pid)
    assert not winfind.pid_alive(None)
