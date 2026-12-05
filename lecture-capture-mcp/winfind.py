"""Win32 helpers via ctypes: window listing/lookup, window rect, window content capture,
DPI awareness, process liveness.

Traceability: requirement tags in [brackets] refer to req.md.
"""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:  # pragma: no cover - dwmapi exists on all supported Windows versions
    dwmapi = None

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def set_dpi_aware():
    """[FR-S7] Make this process per-monitor DPI aware so window rects and mss grabs use
    physical pixels on 125%/150% scaled displays. Returns the method that succeeded."""
    try:  # Windows 10 1703+: per-monitor v2
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except AttributeError:
        pass
    try:  # Windows 8.1+
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    if user32.SetProcessDPIAware():
        return "system"
    # Already set (e.g. by mss or an earlier call): calls above fail with ACCESS_DENIED.
    return "already-set"


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _cloaked(hwnd):
    """Hidden UWP/virtual-desktop windows report visible but are cloaked."""
    if dwmapi is None:
        return False
    val = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED,
                                      ctypes.byref(val), ctypes.sizeof(val))
    return hr == 0 and val.value != 0


def list_windows():
    """[FR-S2] [MCP-1] Visible, titled, non-cloaked top-level windows as [(hwnd, title)]."""
    out = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not _cloaked(hwnd):
            t = _title(hwnd)
            if t.strip():
                out.append((hwnd, t))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return out


def find_window(partial):
    """[FR-S2] First visible window whose title contains `partial` (case-insensitive).
    Returns the hwnd; callers keep the handle, not the title [FR-S3]."""
    p = partial.lower()
    for hwnd, title in list_windows():
        if p in title.lower():
            return hwnd
    return None


def window_title(hwnd):
    return _title(hwnd)


def is_window(hwnd):
    return bool(user32.IsWindow(hwnd))


def is_minimized(hwnd):
    """[FR-S4]"""
    return bool(user32.IsIconic(hwnd))


def window_rect(hwnd):
    """[FR-S3] [FR-S7] Current on-screen rect (left, top, width, height) in physical pixels.
    Uses the DWM frame bounds (excludes the invisible resize border); falls back to GetWindowRect."""
    r = wintypes.RECT()
    ok = False
    if dwmapi is not None:
        ok = dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                          ctypes.byref(r), ctypes.sizeof(r)) == 0
    if not ok and not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
PW_RENDERFULLCONTENT = 0x2      # Windows 8.1+: include DirectComposition/GPU content (Chrome, Edge)
DIB_RGB_COLORS, BI_RGB = 0, 0

user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                            ctypes.POINTER(_BitmapInfoHeader), wintypes.UINT]


GW_HWNDPREV = 3
user32.GetWindow.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]


def covered_fraction(hwnd):
    """[FR-S8] Share of the window's area (0..1) hidden by visible windows above it in the z-order.
    Overlaps are summed, so two overlapping covers can over-count; the result is capped at 1."""
    r = window_rect(hwnd)
    if not r or r[2] <= 0 or r[3] <= 0:
        return 0.0
    hidden = 0
    above = user32.GetWindow(hwnd, GW_HWNDPREV)
    for _ in range(2000):                                  # guard against z-order changing under us
        if not above:
            break
        if user32.IsWindowVisible(above) and not user32.IsIconic(above) and not _cloaked(above):
            q = window_rect(above)
            if q:
                w = min(r[0] + r[2], q[0] + q[2]) - max(r[0], q[0])
                h = min(r[1] + r[3], q[1] + q[3]) - max(r[1], q[1])
                if w > 0 and h > 0:
                    hidden += w * h
        above = user32.GetWindow(above, GW_HWNDPREV)
    return min(hidden / (r[2] * r[3]), 1.0)


MONITOR_DEFAULTTONEAREST = 2
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.GetDpiForWindow.restype = wintypes.UINT


def render_scale(hwnd):
    """[FR-S7] [FR-S8] Monitor DPI / the DPI the window draws at. 1.0 for DPI-aware apps (Chrome);
    e.g. 1.25 for a DPI-unaware app on a 125% display, which PrintWindow renders at its smaller,
    unscaled size."""
    try:
        own = user32.GetDpiForWindow(hwnd)
        mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        x, y = wintypes.UINT(), wintypes.UINT()
        if own and ctypes.WinDLL("shcore").GetDpiForMonitor(mon, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            return x.value / own
    except (AttributeError, OSError):
        pass
    return 1.0


def capture_window(hwnd):
    """[FR-S8] Render the window's own content into a bitmap with PrintWindow(PW_RENDERFULLCONTENT),
    so the frame is correct even when other windows cover it. Returns (width, height, bgra_bytes, box),
    where box = (left, top, right, bottom) of the visible frame (DWM bounds) inside the bitmap, in the
    pixels the window actually drew (see render_scale), or None if Windows could not render the window."""
    wr = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(wr)):
        return None
    w, h = wr.right - wr.left, wr.bottom - wr.top
    if w < 16 or h < 16:
        return None
    vis = window_rect(hwnd) or (wr.left, wr.top, w, h)        # visible frame, excludes resize border
    s = render_scale(hwnd)
    box = (max(vis[0] - wr.left, 0), max(vis[1] - wr.top, 0),
           min(vis[0] - wr.left + vis[2], w), min(vis[1] - wr.top + vis[3], h))
    box = tuple(round(v / s) for v in box)
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bmp = gdi32.CreateCompatibleBitmap(screen_dc, w, h)
    old = gdi32.SelectObject(mem_dc, bmp)
    try:
        if not user32.PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT):
            return None
        bih = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), w, -h, 1, 32, BI_RGB, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.SelectObject(mem_dc, old)                        # GetDIBits needs the bitmap deselected
        old = None
        if gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bih), DIB_RGB_COLORS) != h:
            return None
        return w, h, buf.raw, box
    finally:
        if old is not None:
            gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


class _PowerThrottlingState(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
kernel32.SetProcessInformation.restype = wintypes.BOOL


def disable_power_throttling():
    """[FR-T7] Opt this process out of Windows 11 power throttling (EcoQoS). Windows throttles
    hidden background processes onto efficiency cores at low clocks; the MCP-launched capture
    is exactly such a process (measured RTF 1.1-1.2 throttled vs 0.19 unthrottled).
    Returns True on success."""
    PROCESS_POWER_THROTTLING = 4            # ProcessPowerThrottling
    EXECUTION_SPEED, IGNORE_TIMER_RESOLUTION = 0x1, 0x4
    s = _PowerThrottlingState(1, EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, 0)   # state 0 = never throttle
    return bool(kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), PROCESS_POWER_THROTTLING,
                                               ctypes.byref(s), ctypes.sizeof(s)))


def pid_alive(pid):
    """[FR-M5] True if a process with this PID is running (used to tell RUNNING from CRASHED)."""
    if not pid:
        return False
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(h)


if __name__ == "__main__":
    set_dpi_aware()
    for h, t in list_windows():
        print(h, window_rect(h), t)
