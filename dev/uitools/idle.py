# SPDX-License-Identifier: GPL-3.0-or-later
import ctypes, ctypes.wintypes as W
class LII(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]
l = LII(); l.cbSize = ctypes.sizeof(LII)
ctypes.windll.user32.GetLastInputInfo(ctypes.byref(l))
idle = (ctypes.windll.kernel32.GetTickCount() - l.dwTime) / 1000.0
u32 = ctypes.windll.user32
h = u32.GetForegroundWindow(); n = u32.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u32.GetWindowTextW(h, b, n + 1)
# do not print the title of non-Blender/Alias windows
t = b.value
kind = "Blender" if "Blender" in t else ("Alias" if "Alias" in t else "other")
print(f"idle {idle:.0f} s, foreground: {kind}")
