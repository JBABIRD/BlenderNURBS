# SPDX-License-Identifier: GPL-3.0-or-later
"""Guarded Alias driver. Every action checks first that Alias is the foreground window and that the
mouse is where the previous action left it (otherwise the user is using the computer: abort, exit 3).
Usage: python al.py <cmd> args   (commands as ui.py: front, shot out.png [scale], click x y [btn] [mods],
dclick, drag x1 y1 x2 y2 [btn] [mods], move x y, type text, key name [mods])
Coordinates are screen pixels. `shot` saves a screenshot of the Alias window (half size by default) and
prints the window origin and the scale so that image pixel (ix, iy) = screen (ox + ix / s, oy + iy / s)."""
import ctypes
import ctypes.wintypes as W
import json
import os
import sys
import time

import ui

u32 = ui.u32
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "al_state.json")


def _exe(hwnd):
    """The file name of the process owning a window (lower case), or ""."""
    pid = W.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = W.DWORD(1024)
        if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return ""
        return os.path.basename(buf.value).lower()
    finally:
        k32.CloseHandle(h)


def alias_window():
    """Alias' main window: the largest window titled with "Alias" that belongs to the Alias process (not a
    terminal tab named after the Alias connection, 2026-12-06, nor a browser page whose title mentions Alias,
    2026-12-12: both matched by title alone; never drive those)."""
    ws = [w for w in ui.windows("Alias") if "claude" not in w[1].lower() and not w[1].lstrip().startswith(("◐", "◑"))
          and _exe(w[0]) == "alias.exe"]
    ws.sort(key=lambda w: -(w[2][2] - w[2][0]) * (w[2][3] - w[2][1]))
    return ws[0] if ws else None


def fg_title():
    h = u32.GetForegroundWindow()
    n = u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, b, n + 1)
    return b.value


def fg_is_alias():
    """The foreground window belongs to the Alias process (main window or one of its dialogs)."""
    w = alias_window()
    if w is None:
        return False
    pa, pf = W.DWORD(), W.DWORD()
    u32.GetWindowThreadProcessId(w[0], ctypes.byref(pa))
    u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pf))
    return pa.value == pf.value


def idle():
    class LII(ctypes.Structure):
        _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]
    li = LII()
    li.cbSize = ctypes.sizeof(LII)
    u32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0


def cursor():
    p = W.POINT()
    u32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def save(**kw):
    st = load()
    st.update(kw)
    st["t"] = time.time()
    json.dump(st, open(STATE, "w"))


def guard(need_alias=True):
    st = load()
    last = st.get("cursor")
    fresh = time.time() - st.get("t", 0) < 600
    if last is not None and fresh and tuple(last) != cursor() and idle() < 5:
        print("ABORT: the mouse moved (user active)")
        sys.exit(3)
    if (last is None or not fresh) and idle() < 5:
        print("ABORT: user input in the last 5 s")
        sys.exit(3)
    if need_alias and not fg_is_alias():
        print("ABORT: foreground is not Alias")
        sys.exit(3)


def done():
    save(cursor=list(cursor()))


if __name__ == "__main__":
    a = sys.argv[1:]
    c = a[0]
    if c == "shot":
        if not fg_is_alias():
            # the grab takes the screen area, not the window: with another window in front it would capture the
            # user's screen (happened twice). Never save it.
            print("ABORT: Alias is not in front; no screenshot taken")
            sys.exit(2)
        w = alias_window()
        l, t, r, b = w[2]
        l, t = max(l, 0), max(t, 0)
        s = float(a[2]) if len(a) > 2 else 0.5
        from PIL import ImageGrab
        im = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True)
        if len(a) > 3:              # crop: x y w h in screen pixels
            x, y, ww, hh = (int(v) for v in a[3:7])
            im = im.crop((x - l, y - t, x - l + ww, y - t + hh))
            l, t = x, y
        im = im.resize((int(im.width * s), int(im.height * s)))
        im.save(a[1])
        print(a[1], im.size, "origin", l, t, "scale", s, "fg", "Alias" if fg_is_alias() else "other")
        sys.exit(0)
    if c == "front":
        guard(need_alias=False)
        w = alias_window()
        ui._send(ui._key(0xA4))
        ui._send(ui._key(0xA4, True))
        u32.BringWindowToTop(w[0])
        print(u32.SetForegroundWindow(w[0]), "Alias" in fg_title())
        done()
        sys.exit(0)
    guard()
    if c in ("click", "dclick", "drag", "move", "wheel"):
        # every point must lie on a window of the Alias process (2026-12-21: after Alias' window was restored to a smaller size, a
        # click meant for its Go button fell on the user's Blender window behind it)
        for x, y in zip(a[1::2][:2], a[2::2][:2]):
            try:
                pt = W.POINT(int(x), int(y))
            except ValueError:
                continue
            h = u32.GetAncestor(u32.WindowFromPoint(pt), 2)
            if not h or _exe(h) != "alias.exe":
                print(f"ABORT: ({x}, {y}) is not on an Alias window")
                sys.exit(3)
    if c == "click":
        ui.click(int(a[1]), int(a[2]), a[3] if len(a) > 3 else "l", a[4] if len(a) > 4 else "")
    elif c == "dclick":
        ui.click(int(a[1]), int(a[2]))
        ui.click(int(a[1]), int(a[2]))
    elif c == "drag":
        ui.drag(int(a[1]), int(a[2]), int(a[3]), int(a[4]), a[5] if len(a) > 5 else "l", a[6] if len(a) > 6 else "")
    elif c == "move":
        ui.move(int(a[1]), int(a[2]))
    elif c == "wheel":                      # wheel x y clicks (negative: down)
        ui.move(int(a[1]), int(a[2]))
        i = ui.INPUT(type=ui.INPUT_MOUSE)
        i.u.mi = ui.MI(0, 0, ctypes.c_ulong(120 * int(a[3]) & 0xFFFFFFFF).value, 0x0800, 0, None)
        ui._send(i)
        time.sleep(0.2)
    elif c == "type":
        ui.type_text(" ".join(a[1:]))
    elif c == "key":
        ui.key(a[1], a[2] if len(a) > 2 else "")
    done()
    print("ok", c)
