# SPDX-License-Identifier: GPL-3.0-or-later
"""UI driving helpers: windows, screenshots, SendInput mouse/keys (DPI aware).
Usage: python ui.py <cmd> args...
  wins [filter]                 list top-level windows (title, rect)
  shot <out.png> [x y w h]      screenshot (full virtual screen or region)
  shotwin <title-substr> <out>  screenshot of the largest window whose title contains substr
  click x y [btn] [mods]        btn l/m/r, mods e.g. ctrl+shift
  dclick x y
  drag x1 y1 x2 y2 [btn] [mods]
  move x y
  type <text>                   types with real VK codes (digits, letters, space, . - , etc.)
  key <name> [mods]             e.g. key enter ; key a ctrl ; key f5
  front <title-substr>          bring window to front
"""
import ctypes
import ctypes.wintypes as W
import sys
import time

ctypes.windll.shcore.SetProcessDpiAwareness(2)
u32 = ctypes.windll.user32

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYUP = 0x2
EXT = 0x1


class MI(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class KI(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _U(ctypes.Union):
    _fields_ = [("mi", MI), ("ki", KI), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("u", _U)]


def _send(*ins):
    arr = (INPUT * len(ins))(*ins)
    u32.SendInput(len(ins), arr, ctypes.sizeof(INPUT))


def _key(vk, up=False):
    sc = u32.MapVirtualKeyW(vk, 0)
    fl = KEYUP if up else 0
    if vk in (0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x21, 0x22, 0x23, 0x24):
        fl |= EXT
    i = INPUT(type=INPUT_KEYBOARD)
    i.u.ki = KI(vk, sc, fl, 0, None)
    return i


MODS = {"ctrl": 0xA2, "shift": 0xA0, "alt": 0xA4}
NAMED = {"num.": 0x6E, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "back": 0x08, "del": 0x2E,
         "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23}
for _i in range(1, 13):
    NAMED["f%d" % _i] = 0x6F + _i


def mods_down(mods):
    ms = [MODS[m] for m in mods.split("+") if m] if mods else []
    for m in ms:
        _send(_key(m))
        time.sleep(0.03)
    return ms


def mods_up(ms):
    for m in reversed(ms):
        _send(_key(m, True))
        time.sleep(0.03)


def move(x, y):
    u32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)


BTN = {"l": (0x2, 0x4), "r": (0x8, 0x10), "m": (0x20, 0x40)}


def _mouse(flag):
    i = INPUT(type=INPUT_MOUSE)
    i.u.mi = MI(0, 0, 0, flag, 0, None)
    _send(i)


def click(x, y, btn="l", mods=""):
    move(x, y)
    ms = mods_down(mods)
    d, u = BTN[btn]
    _mouse(d)
    time.sleep(0.06)
    _mouse(u)
    time.sleep(0.05)
    mods_up(ms)


def drag(x1, y1, x2, y2, btn="l", mods="", steps=20):
    move(x1, y1)
    ms = mods_down(mods)
    d, u = BTN[btn]
    _mouse(d)
    time.sleep(0.1)
    for s in range(1, steps + 1):
        move(x1 + (x2 - x1) * s / steps, y1 + (y2 - y1) * s / steps)
        time.sleep(0.02)
    time.sleep(0.1)
    _mouse(u)
    mods_up(ms)


def key(name, mods=""):
    vk = NAMED.get(name.lower())
    if vk is None:
        vk = u32.VkKeyScanW(ord(name)) & 0xFF
    ms = mods_down(mods)
    _send(_key(vk))
    time.sleep(0.03)
    _send(_key(vk, True))
    time.sleep(0.03)
    mods_up(ms)


def type_text(t):
    for ch in t:
        r = u32.VkKeyScanW(ord(ch))
        vk, sh = r & 0xFF, (r >> 8) & 0xFF
        ms = mods_down("+".join(m for b, m in ((1, "shift"), (2, "ctrl"), (4, "alt")) if sh & b))  # AltGr
        _send(_key(vk))
        time.sleep(0.02)
        _send(_key(vk, True))
        time.sleep(0.03)
        mods_up(ms)


def windows(filt=""):
    out = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        n = u32.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, b, n + 1)
        r = W.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if b.value and filt.lower() in b.value.lower():
            out.append((h, b.value, (r.left, r.top, r.right, r.bottom)))
        return True
    u32.EnumWindows(cb, 0)
    return out


def biggest(filt):
    ws = windows(filt)
    ws.sort(key=lambda w: -(w[2][2] - w[2][0]) * (w[2][3] - w[2][1]))
    return ws[0] if ws else None


def shot(out, box=None):
    from PIL import ImageGrab
    im = ImageGrab.grab(bbox=box, all_screens=True)
    im.save(out)
    print(out, im.size)


if __name__ == "__main__":
    a = sys.argv[1:]
    c = a[0]
    if c == "wins":
        for h, t, r in windows(a[1] if len(a) > 1 else ""):
            print(h, ascii(t), r)
    elif c == "shot":
        shot(a[1], tuple(int(v) for v in a[2:6]) if len(a) >= 6 else None)
    elif c == "shotwin":
        w = biggest(a[1])
        l, t, r, b = w[2]
        shot(a[2], (max(l, 0), max(t, 0), r, b))
        print("origin", max(l, 0), max(t, 0))
    elif c == "click":
        click(int(a[1]), int(a[2]), a[3] if len(a) > 3 else "l", a[4] if len(a) > 4 else "")
    elif c == "dclick":
        click(int(a[1]), int(a[2]))
        click(int(a[1]), int(a[2]))
    elif c == "drag":
        drag(int(a[1]), int(a[2]), int(a[3]), int(a[4]), a[5] if len(a) > 5 else "l", a[6] if len(a) > 6 else "")
    elif c == "move":
        move(int(a[1]), int(a[2]))
    elif c == "type":
        type_text(" ".join(a[1:]))
    elif c == "key":
        key(a[1], a[2] if len(a) > 2 else "")
    elif c == "front":
        w = biggest(a[1])
        _send(_key(0xA4)); _send(_key(0xA4, True))
        if u32.IsIconic(w[0]):
            u32.ShowWindow(w[0], 9)
        u32.BringWindowToTop(w[0])
        print(u32.SetForegroundWindow(w[0]), w[1].encode('ascii','replace').decode(), w[2])
