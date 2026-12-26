# SPDX-License-Identifier: GPL-3.0-or-later
"""The test part of FDesign (dev/smoke_test.py, dev/events_fdesign.py): a grille of 52 surfaces with exact joints (a frame plate and corners that
are trimmed, 8 bars with rational fillets, trimmed ribs), a reference over it and the reference with another planshape, in mm times k."""
import math

import numpy as np


def K(*x):                      # Bezier knots of degree d
    d=x[0]; return [0.0]*(d+1)+[1.0]*(d+1)
def bez(du,dv,P,w=None,ku=None,kv=None):
    P=np.asarray(P,float); return (du,dv,ku or K(du),kv or K(dv),P.shape[0],P.shape[1],[tuple(map(float,q)) for q in P.reshape(-1,3)],None if w is None else [float(x) for x in np.asarray(w).ravel()])


ARCH = 18.0


def grille(k=1.0):
    """[(name, surface, loops)] in mm*k: 52 surfaces with exact joints. Front z0(x) an arch of degree 2, all walls straight down."""
    out=[]
    L,Hh=600.0,200.0
    def zc(a,b):                # Bezier z values of the arch between x=a and b: z = -ARCH*((x-300)/300)^2
        f=lambda x:-ARCH*((x-300)/300)**2
        m=-ARCH*((a-300)/300)*((b-300)/300)
        return [f(a),m,f(b)]
    x0,x1,y0,y1,r=40.0,560.0,25.0,175.0,15.0
    def line(a,b): return [a,(a+b)/2,b]
    # frame plate, trimmed: outer = its rectangle, hole with round corners
    X=line(0,L); Z=zc(0,L)
    plate=bez(2,1,[[(X[i],y,Z[i]) for y in (0,Hh)] for i in range(3)])
    hole=[]
    for cx,cy,a0 in ((x1-r,y1-r,0),(x0+r,y1-r,90),(x0+r,y0+r,180),(x1-r,y0+r,270)):
        for t in np.linspace(0,90,97):
            a=math.radians(a0+t); hole.append((cx+r*math.cos(a),cy+r*math.sin(a)))
    n=[]                        # the long straight parts with points between (the arch follows)
    for p,q in zip(hole,hole[1:]+hole[:1]):
        m=60 if math.dist(p,q)>50 else 1
        n+=[(p[0]+(q[0]-p[0])*i/m,p[1]+(q[1]-p[1])*i/m) for i in range(m)]
    out.append(("plate",plate,[[(0,0),(1,0),(1,1),(0,1)],[(x/L,y/Hh) for x,y in n]]))
    D=45.0
    # walls of the opening (x walls plane, y walls follow the arch), corners as rational quarter cylinders trimmed at the arch
    for nm,x in (("wall_x0",x0),("wall_x1",x1)):
        z=zc(x,x)[0]; out.append((nm,bez(1,1,[[(x,y,z),(x,y,z-D)] for y in (y0+r,y1-r)]),None))
    for nm,y in (("wall_y0",y0),("wall_y1",y1)):
        X=line(x0+r,x1-r); Z=zc(x0+r,x1-r); out.append((nm,bez(2,1,[[(X[i],y,Z[i]),(X[i],y,Z[i]-D)] for i in range(3)]),None))
    s=math.sqrt(.5)
    for i,(cx,cy,sx,sy) in enumerate(((x1-r,y1-r,1,1),(x0+r,y1-r,-1,1),(x0+r,y0+r,-1,-1),(x1-r,y0+r,1,-1))):
        A=[(cx+sx*r,cy),(cx+sx*r,cy+sy*r),(cx,cy+sy*r)]
        ztop,zbot=5.0,-70.0
        C=bez(2,1,[[(a[0],a[1],ztop),(a[0],a[1],zbot)] for a in A],[[1,1],[s,s],[1,1]])
        top=[]
        for t in np.linspace(0,1,97):
            B=np.array([(1-t)**2,2*t*(1-t)*s,t*t]); w=B.sum(); xx=(B@np.array([a[0] for a in A]))/w
            z=-ARCH*((xx-300)/300)**2; top.append((t,(ztop-z)/(ztop-zbot)))
        bot=[(t,v+D/(ztop-zbot)) for t,v in reversed(top)]
        out.append((f"corner{i}",C,[top+bot]))
    # bars: front, two fillets (rational), two sides
    X=line(x0,x1); Z=zc(x0,x1); rr=2.5
    ys=np.linspace(y0+r+8,y1-r-8,8)
    for i,yc in enumerate(ys):
        a,b=yc-5,yc+5; dz=-3.0
        out.append((f"bar{i}_front",bez(2,1,[[(X[j],y,Z[j]+dz) for y in (a+rr,b-rr)] for j in range(3)]),None))
        for nm,ye,sg in (("lo",a,-1),("hi",b,1)):
            q=[(ye-sg*rr,0.0),(ye,0.0),(ye,-rr)]
            out.append((f"bar{i}_fil_{nm}",bez(2,2,[[(X[j],y,Z[j]+dz+z) for y,z in q] for j in range(3)],[[1,s,1]]*3),None))
            out.append((f"bar{i}_side_{nm}",bez(2,1,[[(X[j],ye,Z[j]+dz+z) for z in (-rr,-25.0)] for j in range(3)]),None))
    # ribs behind the bars, larger planes trimmed between the y walls; ends on the walls
    for i,x in enumerate((170.0,300.0,430.0)):
        z=-ARCH*((x-300)/300)**2; P=bez(1,1,[[(x,y,zz) for zz in (-90.0,10.0)] for y in (0.0,Hh)])
        lo,hi=(z-44+90)/100,(z-28+90)/100
        out.append((f"rib{i}",P,[[(y0/Hh,lo),(y1/Hh,lo),(y1/Hh,hi),(y0/Hh,hi)]]))
    sc_=lambda g:(*g[:6],[tuple(c*k for c in p) for p in g[6]],g[7])
    return [(n,sc_(g),l) for n,g,l in out]


def references(k=1.0):
    """reference and modified reference, degree 5 x 3, the same CV structure: the planshape tapers to the sides and is swept, the middle bulges."""
    U,V=6,4
    a=[[(-25+650*i/(U-1),-25+250*j/(V-1),6-20*((i/(U-1)-.5)*2)**2) for j in range(V)] for i in range(U)]
    b=[]
    for i in range(U):
        s=i/(U-1)*2-1; row=[]
        for j in range(V):
            x,y,z=a[i][j]; t=j/(V-1)*2-1
            row.append((x+14*s*(1+.3*t), 100+(y-100)*(1.12-.34*s*s)+22*s*s-9*(1-t*t)*s, z-55*s*s*(1+.15*t)+6*(1-t*t)))
        b.append(row)
    kk=lambda P:bez(U-1,V-1,np.array(P)*k)
    return kk(a),kk(b)
