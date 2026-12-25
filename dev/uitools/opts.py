# SPDX-License-Identifier: GPL-3.0-or-later
"""The option window of a tool, by posted messages."""
import bg, post, ctypes, time, sys
u=bg.u
VK={'.':0xBE,'\n':0x0D,'-':0xBD}
def win(title):
    for t in bg.tops():
        if t[1]==title: return t[0],t[3]
def key(h,vk):
    sc=u.MapVirtualKeyW(vk,0)<<16
    u.PostMessageW(h,0x100,vk,1|sc); time.sleep(0.02); u.PostMessageW(h,0x101,vk,0xC0000001|sc); time.sleep(0.02)
def cl(h,r,x,y): post.click(h,r[0]+x,r[1]+y); time.sleep(0.1)
def dbl(h,r,x,y):
    l=post.lp(h,r[0]+x,r[1]+y)
    for m,w in ((0x200,0),(0x201,1),(0x202,0),(0x203,1),(0x202,0)): u.PostMessageW(h,m,w,l); time.sleep(0.03)
def field(h,r,x,y,val):
    dbl(h,r,x,y); time.sleep(0.15)
    key(h,0x23)                                   # End, then delete backwards
    for _ in range(12): key(h,0x08)
    for c in str(val): key(h,VK.get(c) or ord(c))
    key(h,0x0D); time.sleep(0.15)
DEG={1:64,2:100,3:136,5:172,7:208}
def sketch(deg=None,tol=None,spans=None,go=True):
    h,r=win('New Sketch Curve Options')
    if deg: cl(h,r,222,DEG[deg])
    if tol: field(h,r,248,243,tol)
    if spans: field(h,r,248,281,spans)
    if go: cl(h,r,350,522)
    return h
if __name__=="__main__":
    h=sketch(1,1,8,False); time.sleep(0.4); bg.cap(h,"opt.png")
