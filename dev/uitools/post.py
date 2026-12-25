# SPDX-License-Identifier: GPL-3.0-or-later
import bg, ctypes, time, sys, json
import ctypes.wintypes as W
u=bg.u
def lp(h,x,y):
    p=W.POINT(int(round(x)),int(round(y))); u.ScreenToClient(h,ctypes.byref(p)); return ((p.y&0xffff)<<16)|(p.x&0xffff)
def stroke(h,pts,dt=0.03):
    """pts: screen pixels"""
    x,y=pts[0]
    u.PostMessageW(h,0x200,0,lp(h,x,y)); time.sleep(0.1)
    u.PostMessageW(h,0x201,1,lp(h,x,y)); time.sleep(dt)
    for x,y in pts[1:]:
        u.PostMessageW(h,0x200,1,lp(h,x,y)); time.sleep(dt)
    u.PostMessageW(h,0x202,0,lp(h,x,y)); time.sleep(0.1)
def click(h,x,y):
    stroke(h,[(x,y)])
if __name__=="__main__":
    try: u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception: pass
    a=json.loads(sys.argv[1]); stroke(bg.main(),a)
