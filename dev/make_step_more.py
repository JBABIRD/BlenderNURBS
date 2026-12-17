# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_more.stp and data_units.stp: the rarer STEP geometry at places that can be computed by hand.

data_more.stp (mm, plane angles in degrees):
    CONE2    quarter of a cone, radius 10 at z 0, semi-angle 2 (degrees), z 0..20, at x 300
    EDGES    plane face; edges: a polyline with a corner, a composite curve of two trimmed lines, a trimmed circle (half,
             radius 5), a line: area 120 + 12.5 pi
    PARAB    plane face between y = x^2 / 4 (PARABOLA) and y = 4 at x 40: area 64 / 3
    HYPER    plane face between x^2/4 - y^2/9 = 1 (HYPERBOLA) and x = 2 sqrt 2, y -3..3, at x 60: area 6 sqrt 2 - 6 asinh 1
    BEZ      FACE_SURFACE on a BEZIER_SURFACE 1 x 2 (x 80..90, y 0..10, z = 0.02 y (10 - y)), no bounds
  in a geometric set:
    RTSCYL   RECTANGULAR_TRIMMED_SURFACE of a cylinder, radius 7 about z at x 100, 30..120 degrees, z 5..15
    RTSBSP   the same of a B-spline plane 0..100 on 0..1: u 0.25..0.75, v 0..0.5 (y + 200)
    DISC     CURVE_BOUNDED_SURFACE: plane z 3 bounded by a circle of radius 3 about (120, 0)
    ELL      TRIMMED_CURVE of an ellipse 6 x 3 about (140, 0): from angle 0 to the point (140, 3)
    BACK     TRIMMED_CURVE of a circle of radius 4 about (160, 0) against its sense, from 90 to 0 degrees
    COMP     COMPOSITE_CURVE: line (180, 0)-(190, 0), then the line (190, 10)-(190, 0) run backwards
    QUN      QUASI_UNIFORM_CURVE, degree 2, 4 points (200, 0) (205, 5) (210, 5) (215, 0)
    PNT      a point (220, 1, 2)
  DISC and ELL are red through their styles, the layer "K\\X2\\00F6\\X0\\rper" holds RTSCYL and RTSBSP, RTSBSP is blanked
  a mapped copy of a 10 x 10 square (SQ) by an operator: scale 2, mirrored (axis 2 = -y), at (500, 0, 0)
data_units.stp: a 1 x 1 inch square in an assembly in inches (its file names the millimetre first, as the base of the
    inch) and a 10 x 10 mm square placed at 2 inches: x 0..25.4 and 50.8..60.8 mm

    python dev/make_step_more.py
"""
import math
import os


class Step:
    def __init__(self):
        self.lines, self.n = [], 0

    def add(self, text):
        self.n += 1
        self.lines.append(f"#{self.n}={text};")
        return f"#{self.n}"

    def p(self, *c, name=""):
        return self.add(f"CARTESIAN_POINT('{name}',({','.join(repr(float(x)) for x in c)}))")

    def d(self, *c):
        return self.add(f"DIRECTION('',({','.join(repr(float(x)) for x in c)}))")

    def frame(self, o, z=(0, 0, 1), x=(1, 0, 0)):
        return self.add(f"AXIS2_PLACEMENT_3D('',{self.p(*o)},{self.d(*z)},{self.d(*x)})")

    def line(self, a, b):
        v = [q - p for p, q in zip(a, b)]
        n = math.sqrt(sum(x * x for x in v))
        p, d = self.p(*a), self.d(*v)
        vec = self.add(f"VECTOR('',{d},{n!r})")
        return self.add(f"LINE('',{p},{vec})")

    def vertex(self, q):
        return self.add(f"VERTEX_POINT('',{self.p(*q)})")

    def loop(self, edges):
        """edges: (from, to, curve or None for a line, same sense)"""
        v = {}
        oe = []
        for a, b, c, same in edges:
            for q in (a, b):
                if q not in v:
                    v[q] = self.vertex(q)
            e = self.add(f"EDGE_CURVE('',{v[a]},{v[b]},{c or self.line(a, b)},.{'T' if same else 'F'}.)")
            oe.append(self.add(f"ORIENTED_EDGE('',*,*,{e},.T.)"))
        return self.add(f"EDGE_LOOP('',({','.join(oe)}))")

    def face(self, name, srf, edges, kind="ADVANCED_FACE"):
        b = self.add(f"FACE_OUTER_BOUND('',{self.loop(edges)},.T.)")
        return self.add(f"{kind}('{name}',({b}),{srf},.T.)")

    def write(self, path, title):
        head = ["ISO-10303-21;", "HEADER;", f"FILE_DESCRIPTION(('{title}'),'2;1');",
                f"FILE_NAME('{os.path.basename(path)}','2026-12-16',(''),(''),'','','');",
                "FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));", "ENDSEC;", "DATA;"]
        with open(path, "w", newline="\n") as f:
            f.write("\n".join(head + self.lines + ["ENDSEC;", "END-ISO-10303-21;"]) + "\n")
        print(os.path.basename(path), self.n, "entities")


def context(s, inch=False, degrees=True):
    mm = s.add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    length = mm
    if inch:
        m = s.add(f"LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),{mm})")
        length = s.add(f"(CONVERSION_BASED_UNIT('INCH',{m})LENGTH_UNIT()NAMED_UNIT(*))")
    ang = s.add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    if degrees:
        m = s.add(f"PLANE_ANGLE_MEASURE_WITH_UNIT(PLANE_ANGLE_MEASURE(0.017453292519943295),{ang})")
        ang = s.add(f"(CONVERSION_BASED_UNIT('DEGREE',{m})NAMED_UNIT(*)PLANE_ANGLE_UNIT())")
    return s.add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNIT_ASSIGNED_CONTEXT(({length},{ang}))REPRESENTATION_CONTEXT('',''))")


def square(s, name, size):
    q = [(0., 0., 0.), (size, 0., 0.), (size, size, 0.), (0., size, 0.)]
    pl = s.add(f"PLANE('',{s.frame((0, 0, 0))})")
    f = s.face(name, pl, [(q[k], q[(k + 1) % 4], None, True) for k in range(4)])
    shell = s.add(f"OPEN_SHELL('',({f}))")
    return s.add(f"SHELL_BASED_SURFACE_MODEL('',({shell}))")


here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "surfcore", "tests")
s = Step()
ctx = context(s)
plane = s.add(f"PLANE('',{s.frame((0, 0, 0))})")
faces = []

r1 = 10 + 20 * math.tan(math.radians(2))
cone = s.add(f"CONICAL_SURFACE('',{s.frame((300, 0, 0))},10.,2.)")
c0 = s.add(f"CIRCLE('',{s.frame((300, 0, 0))},10.)")
c1 = s.add(f"CIRCLE('',{s.frame((300, 0, 20))},{r1!r})")
a, b, c, d = (310., 0., 0.), (300., 10., 0.), (300., r1, 20.), (300. + r1, 0., 20.)
faces.append(s.face("CONE2", cone, [(a, b, c0, True), (b, c, None, True), (c, d, c1, False), (d, a, None, True)]))

pol = s.add(f"POLYLINE('',({s.p(0, 0, 0)},{s.p(5, -2, 0)},{s.p(10, 0, 0)}))")


def trimmed_line(a, b, sense=True):
    ln = s.line(a, b)
    return s.add(f"TRIMMED_CURVE('',{ln},(PARAMETER_VALUE(0.)),(PARAMETER_VALUE(1.)),.T.,.PARAMETER.)")


def seg(c, sense=True):
    return s.add(f"COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.{'T' if sense else 'F'}.,{c})")


comp = s.add(f"COMPOSITE_CURVE('',({seg(trimmed_line((10, 0, 0), (12, 5, 0)))},{seg(trimmed_line((12, 5, 0), (10, 10, 0)))}),.F.)")
circ = s.add(f"CIRCLE('',{s.frame((5, 10, 0))},5.)")
half = s.add(f"TRIMMED_CURVE('',{circ},(PARAMETER_VALUE(0.)),(PARAMETER_VALUE(180.)),.T.,.PARAMETER.)")
q = [(0., 0., 0.), (10., 0., 0.), (10., 10., 0.), (0., 10., 0.)]
faces.append(s.face("EDGES", plane, [(q[0], q[1], pol, True), (q[1], q[2], comp, True), (q[2], q[3], half, True), (q[3], q[0], None, True)]))

par = s.add(f"PARABOLA('',{s.frame((40, 0, 0), x=(0, 1, 0))},1.)")      # axis along +y, so y = -x there: mirrored, still y = x^2/4
faces.append(s.face("PARAB", plane, [((36., 4., 0.), (44., 4., 0.), par, True), ((44., 4., 0.), (36., 4., 0.), None, True)]))
hyp = s.add(f"HYPERBOLA('',{s.frame((60, 0, 0))},2.,3.)")
x = 60 + 2 * math.sqrt(2)
faces.append(s.face("HYPER", plane, [((x, 3., 0.), (x, -3., 0.), hyp, False), ((x, -3., 0.), (x, 3., 0.), None, True)]))
rows = ",".join("(" + ",".join(s.p(x, y, z) for y, z in ((0, 0), (5, 1), (10, 0))) + ")" for x in (80, 90))
bez = s.add(f"BEZIER_SURFACE('',1,2,({rows}),.UNSPECIFIED.,.F.,.F.,.F.)")
faces.append(s.add(f"FACE_SURFACE('BEZ',(),{bez},.T.)"))
shell = s.add(f"OPEN_SHELL('',({','.join(faces)}))")
model = s.add(f"SHELL_BASED_SURFACE_MODEL('',({shell}))")

cyl = s.add(f"CYLINDRICAL_SURFACE('',{s.frame((100, 0, 0))},7.)")
rcyl = s.add(f"RECTANGULAR_TRIMMED_SURFACE('RTSCYL',{cyl},30.,120.,5.,15.,.T.,.T.)")
net = ",".join("(" + ",".join(s.p(x, y, 0) for y in (200, 300)) + ")" for x in (0, 100))
bsp = s.add(f"B_SPLINE_SURFACE_WITH_KNOTS('',1,1,({net}),.UNSPECIFIED.,.F.,.F.,.F.,(2,2),(2,2),(0.,1.),(0.,1.),.UNSPECIFIED.)")
rbsp = s.add(f"RECTANGULAR_TRIMMED_SURFACE('RTSBSP',{bsp},0.25,0.75,0.,0.5,.T.,.T.)")
disc_c = s.add(f"CIRCLE('',{s.frame((120, 0, 3))},3.)")
bound = s.add(f"OUTER_BOUNDARY_CURVE('',({seg(disc_c)}),.F.)")
disc_p = s.add(f"PLANE('',{s.frame((120, 0, 3))})")
disc = s.add(f"CURVE_BOUNDED_SURFACE('DISC',{disc_p},({bound}),.F.)")
el = s.add(f"ELLIPSE('',{s.frame((140, 0, 0))},6.,3.)")
ell = s.add(f"TRIMMED_CURVE('ELL',{el},(PARAMETER_VALUE(0.)),({s.p(140, 3, 0)}),.T.,.UNSPECIFIED.)")
ci = s.add(f"CIRCLE('',{s.frame((160, 0, 0))},4.)")
back = s.add(f"TRIMMED_CURVE('BACK',{ci},(PARAMETER_VALUE(90.)),(PARAMETER_VALUE(0.)),.F.,.PARAMETER.)")
cmp2 = s.add(f"COMPOSITE_CURVE('COMP',({seg(trimmed_line((180, 0, 0), (190, 0, 0)))},{seg(trimmed_line((190, 10, 0), (190, 0, 0)), False)}),.F.)")
qpts = ",".join(s.p(*c, 0) for c in ((200, 0), (205, 5), (210, 5), (215, 0)))
qun = s.add(f"QUASI_UNIFORM_CURVE('QUN',2,({qpts}),.UNSPECIFIED.,.F.,.F.)")
pnt = s.p(220, 1, 2, name="PNT")
gset = s.add(f"GEOMETRIC_SET('',({','.join((rcyl, rbsp, disc, ell, back, cmp2, qun, pnt))}))")

red = s.add("COLOUR_RGB('Signal red',1.,0.,0.)")
fc = s.add(f"FILL_AREA_STYLE_COLOUR('',{red})")
fa = s.add(f"FILL_AREA_STYLE('',({fc}))")
sf = s.add(f"SURFACE_STYLE_FILL_AREA({fa})")
ss = s.add(f"SURFACE_SIDE_STYLE('',({sf}))")
su = s.add(f"SURFACE_STYLE_USAGE(.BOTH.,{ss})")
pa = s.add(f"PRESENTATION_STYLE_ASSIGNMENT(({su}))")
s.add(f"STYLED_ITEM('',({pa}),{disc})")
cs = s.add(f"CURVE_STYLE('',$,POSITIVE_LENGTH_MEASURE(0.1),{red})")
pa = s.add(f"PRESENTATION_STYLE_ASSIGNMENT(({cs}))")
s.add(f"STYLED_ITEM('',({pa}),{ell})")
layer = "K\\X2\\00F6\\X0\\rper"
s.add(f"PRESENTATION_LAYER_ASSIGNMENT('{layer}','it''s /* no comment */ here',({rcyl},{rbsp}))")
s.add(f"INVISIBILITY(({rbsp}))")

sq = square(s, "SQ", 10.)
o0 = s.frame((0, 0, 0))
part = s.add(f"MANIFOLD_SURFACE_SHAPE_REPRESENTATION('square',({o0},{sq}),{ctx})")
op = s.add(f"CARTESIAN_TRANSFORMATION_OPERATOR_3D('','','',{s.d(1, 0, 0)},{s.d(0, -1, 0)},{s.p(500, 0, 0)},2.,{s.d(0, 0, 1)})")
rm = s.add(f"REPRESENTATION_MAP({o0},{part})")
mi = s.add(f"MAPPED_ITEM('Twice',{rm},{op})")
s.add(f"SHAPE_REPRESENTATION('root',({model},{gset},{mi}),{ctx})")
s.write(os.path.join(here, "data_more.stp"), "surfcore test: curves, trimmed surfaces and sets")

s = Step()
ci = context(s, inch=True)
cm = context(s)
a = s.frame((0, 0, 0))
part = s.add(f"MANIFOLD_SURFACE_SHAPE_REPRESENTATION('mm part',({a},{square(s, 'MM', 10.)}),{cm})")
at = s.frame((2, 0, 0))
root = s.add(f"MANIFOLD_SURFACE_SHAPE_REPRESENTATION('root',({at},{square(s, 'IN', 1.)}),{ci})")
t = s.add(f"ITEM_DEFINED_TRANSFORMATION('','',{a},{at})")
s.add(f"(REPRESENTATION_RELATIONSHIP('','',{part},{root})REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION({t})SHAPE_REPRESENTATION_RELATIONSHIP())")
s.write(os.path.join(here, "data_units.stp"), "surfcore test: a millimetre part in an inch assembly")
