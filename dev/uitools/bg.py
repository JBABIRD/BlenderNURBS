# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias' own windows in the background: list, capture (PrintWindow: only that window's content), posted mouse messages. No focus, no cursor."""
import ctypes, ctypes.wintypes as W, sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui, al
u=ctypes.windll.user32; g=ctypes.windll.gdi32
u.SendMessageW.restype=ctypes.c_ssize_t
def pid(h):
    p=W.DWORD(); u.GetWindowThreadProcessId(h,ctypes.byref(p)); return p.value
def main(): return al.alias_window()[0]
def tops():
    P=pid(main()); out=[]
    @ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    def f(h,l):
        if u.IsWindowVisible(h) and pid(h)==P:
            r=W.RECT(); u.GetWindowRect(h,ctypes.byref(r)); n=ctypes.create_unicode_buffer(200); u.GetWindowTextW(h,n,200); c=ctypes.create_unicode_buffer(200); u.GetClassNameW(h,c,200)
            out.append((h,n.value,c.value,(r.left,r.top,r.right,r.bottom)))
        return True
    u.EnumWindows(f,0); return out
def kids(h):
    out=[]
    @ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    def f(x,l):
        r=W.RECT(); u.GetWindowRect(x,ctypes.byref(r)); c=ctypes.create_unicode_buffer(200); u.GetClassNameW(x,c,200); n=ctypes.create_unicode_buffer(200); u.GetWindowTextW(x,n,200)
        out.append((x,n.value,c.value,(r.left,r.top,r.right,r.bottom),bool(u.IsWindowVisible(x)))); return True
    u.EnumChildWindows(h,f,0); return out
def cap(h,path,scale=0.5):
    from PIL import Image
    r=W.RECT(); u.GetWindowRect(h,ctypes.byref(r)); w,hh=r.right-r.left,r.bottom-r.top
    dc=u.GetWindowDC(h); m=g.CreateCompatibleDC(dc); b=g.CreateCompatibleBitmap(dc,w,hh); g.SelectObject(m,b)
    ok=u.PrintWindow(h,m,2)
    class BI(ctypes.Structure): _fields_=[('s',W.DWORD),('w',W.LONG),('h',W.LONG),('p',W.WORD),('bc',W.WORD),('c',W.DWORD),('si',W.DWORD),('x',W.LONG),('y',W.LONG),('cu',W.DWORD),('ci',W.DWORD)]
    bi=BI(40,w,-hh,1,32,0,0,0,0,0,0); buf=ctypes.create_string_buffer(w*hh*4)
    g.GetDIBits(m,b,0,hh,buf,ctypes.byref(bi),0)
    im=Image.frombuffer('RGB',(w,hh),buf,'raw','BGRX',0,1)
    if scale!=1: im=im.resize((int(w*scale),int(hh*scale)))
    im.save(path); g.DeleteObject(b); g.DeleteDC(m); u.ReleaseDC(h,dc); print(ok,(r.left,r.top),(w,hh))
if __name__=="__main__":
    try: u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception: pass
    if sys.argv[1]=="list":
        for t in tops(): print(t)
        for k in kids(main()): print('  ',k)
    else: cap(int(sys.argv[2]) if len(sys.argv)>3 else main(),sys.argv[-1])
