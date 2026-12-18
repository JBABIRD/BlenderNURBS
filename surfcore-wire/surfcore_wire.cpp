// SPDX-License-Identifier: Apache-2.0
//
// surfcore_wire: a small command-line program between Alias .wire files and Surfcore's plain text exchange format.
//
//   surfcore_wire read  <in.wire> <out.scw>     the file's surfaces, curves, meshes, groups, layers, colours as text
//   surfcore_wire check <in.wire>               as read, and compares the geometry with Alias' own evaluation
//   surfcore_wire write <in.scw>  <out.wire>    the other way round
//
// It uses Autodesk's OpenModel interface, documented in the ODS folder of every Alias, and needs an installed Alias with
// its licence: libalias_api.dll is loaded from that installation and is not part of Surfcore. The product key and version
// of the installed product come in the variables ALIAS_PRODUCT_KEY and ALIAS_PRODUCT_VERSION, as in Autodesk's examples;
// Alias' licensing decides whether the program may run.
//
// Text format (one record per line, strings with %XX for everything but letters, digits and _.-):
//   SCW 1
//   UNIT mm
//   LAYER id parent folder visible symmetric ox oy oz nx ny nz hascolour r g b name state   (parents first, in the order of
//        Alias' layer bar; state 0 pickable, 1 reference, 2 inactive)
//   SHADER id r g b name                                        (0 to 1)
//   GROUP id parent visible layer name
//   SURF id group layer visible opposite shader shell name      then  D du dv nu nv / KU / KV / CV x y z w ... (u runs
//        first slowest: CV[iu][iv]) / TRIM n, followed by n lines LOOP u v u v ...
//   CURVE id group layer visible name                           then  D deg n / K / CV
//   MESH id group layer visible shader name                     then  V x y z ... / T a b c ...
//   SHELL id name
//   WARN text
//   END
// Control points are ordinary points with their weight (x y z not multiplied by w).

#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include <AlUniverse.h>
#include <AlAccessTypes.h>
#include <AlColor.h>
#include <AlCurve.h>
#include <AlCurveNode.h>
#include <AlCurveOnSurface.h>
#include <AlDagNode.h>
#include <AlGroupNode.h>
#include <AlLayer.h>
#include <AlMesh.h>
#include <AlMeshNode.h>
#include <AlRetrieveOptions.h>
#include <AlShader.h>
#include <AlShell.h>
#include <AlShellNode.h>
#include <AlSurface.h>
#include <AlSurfaceNode.h>
#include <AlTM.h>
#include <AlTrimBoundary.h>
#include <AlTrimCurve.h>
#include <AlTrimRegion.h>

static const double CM_TO_MM = 10.0;          // the interface works in centimetres whatever the file's unit

typedef std::vector<double> Vec;

// ------------------------------------------------------------------------------------------------ text

static std::string enc(const char* s)
{
    std::string out;
    for (const unsigned char* p = (const unsigned char*)(s ? s : ""); *p; ++p) {
        if (isalnum(*p) || *p == '_' || *p == '.' || *p == '-')
            out += (char)*p;
        else {
            char b[8];
            snprintf(b, sizeof b, "%%%02X", *p);
            out += b;
        }
    }
    return out.empty() ? "%00" : out;
}

static std::string dec(const std::string& s)
{
    std::string out;
    for (size_t i = 0; i < s.size(); ++i)
        if (s[i] == '%' && i + 2 < s.size() + 0 + 1 && i + 2 <= s.size() - 1) {
            int c = (int)strtol(s.substr(i + 1, 2).c_str(), nullptr, 16);
            if (c)
                out += (char)c;
            i += 2;
        } else
            out += s[i];
    return out;
}

static void nums(FILE* f, const char* tag, const double* v, size_t n)
{
    fputs(tag, f);
    for (size_t i = 0; i < n; ++i)
        fprintf(f, " %.17g", v[i]);
    fputc('\n', f);
}

// ------------------------------------------------------------------------------------------------ splines

// Full knot vector (n + p + 1) from the interface's "real" one (n + p - 1: without the two outermost knots, which have
// no influence) or from one that is already full.
static Vec fullKnots(const Vec& k, int n, int p)
{
    if ((int)k.size() == n + p + 1)
        return k;
    Vec out;
    out.push_back(k.front());
    out.insert(out.end(), k.begin(), k.end());
    out.push_back(k.back());
    return out;
}

static bool clamped(const Vec& k, int n, int p)
{
    for (int i = 0; i <= p; ++i)
        if (k[i] != k[p] || k[n + i] != k[n])
            return false;
    return true;
}

// Boehm's knot insertion of t into a curve of homogeneous points (dimension d, n points, full knots).
static void insertKnot(Vec& k, Vec& P, int& n, int p, int d, double t)
{
    int s = p;
    while (s < n - 1 && t >= k[s + 1])
        ++s;                                   // k[s] <= t < k[s+1]  (at the domain's end: the last span)
    if (t >= k[n])
        for (s = n; s < (int)k.size() - 1 && k[s + 1] <= t; ++s) {}
    Vec Q((n + 1) * d);
    for (int i = 0; i <= n; ++i) {
        double a;
        if (i <= s - p)
            a = 1.0;
        else if (i > s)
            a = 0.0;
        else {
            double h = k[i + p] - k[i];
            a = h > 0 ? (t - k[i]) / h : 1.0;
        }
        for (int c = 0; c < d; ++c) {
            double q = 0;
            if (a != 0.0 && i < n)
                q += a * P[i * d + c];
            if (a != 1.0 && i > 0)
                q += (1 - a) * P[(i - 1) * d + c];
            Q[i * d + c] = q;
        }
    }
    k.insert(k.begin() + s + 1, t);
    P.swap(Q);
    ++n;
}

// Periodic (unclamped) to clamped ends, the same curve.
static void clampEnds(Vec& k, Vec& P, int& n, int p, int d)
{
    if (clamped(k, n, p))
        return;
    double a = k[p], b = k[n];
    int ma = 0, mb = 0;
    for (double x : k) {
        ma += x == a;
        mb += x == b;
    }
    for (; ma < p; ++ma)
        insertKnot(k, P, n, p, d, a);
    for (; mb < p; ++mb)
        insertKnot(k, P, n, p, d, b);
    // keep the part between the last p-fold a and the first p-fold b
    int i0 = 0, i1 = (int)k.size() - 1;
    while (k[i0] < a) ++i0;
    while (k[i1] > b) --i1;
    int la = i0;
    while (k[la + 1] == a) ++la;
    int fb = i1;
    while (k[fb - 1] == b) --fb;
    Vec nk(p + 1, a);
    nk.insert(nk.end(), k.begin() + la + 1, k.begin() + fb);
    nk.insert(nk.end(), p + 1, b);
    int nn = (int)nk.size() - p - 1, first = la - p;
    Vec Q(P.begin() + first * d, P.begin() + (first + nn) * d);
    k.swap(nk);
    P.swap(Q);
    n = nn;
}

static int spanOf(const Vec& k, int n, int p, double t)
{
    int s = p;
    while (s < n - 1 && t >= k[s + 1])
        ++s;
    return s;
}

static void deBoor(const Vec& k, const double* P, int n, int p, int d, double t, double* out, int stride = 0)
{
    if (!stride)
        stride = d;
    int s = spanOf(k, n, p, t);
    std::vector<double> D((p + 1) * d);
    for (int j = 0; j <= p; ++j)
        for (int c = 0; c < d; ++c)
            D[j * d + c] = P[(s - p + j) * stride + c];
    for (int r = 1; r <= p; ++r)
        for (int j = p; j >= r; --j) {
            int i = s - p + j;
            double h = k[i + p - r + 1] - k[i], a = h > 0 ? (t - k[i]) / h : 0.0;
            for (int c = 0; c < d; ++c)
                D[j * d + c] = (1 - a) * D[(j - 1) * d + c] + a * D[j * d + c];
        }
    for (int c = 0; c < d; ++c)
        out[c] = D[p * d + c];
}

// Alias keeps a control point as the plain point and its weight; the sums above need x y z times the weight.
static void weigh(Vec& P)
{
    for (size_t i = 0; i + 3 < P.size(); i += 4)
        for (int c = 0; c < 3; ++c)
            P[i + c] *= P[i + 3];
}

struct Surf {
    int du = 0, dv = 0, nu = 0, nv = 0;
    Vec ku, kv, P;                             // P: x y z w, homogeneous while reading, [iu][iv]

    void eval(double u, double v, double xyz[3]) const
    {
        Vec row(nu * 4);
        for (int i = 0; i < nu; ++i)
            deBoor(kv, &P[i * nv * 4], nv, dv, 4, v, &row[i * 4]);
        double h[4];
        deBoor(ku, row.data(), nu, du, 4, u, h);
        for (int c = 0; c < 3; ++c)
            xyz[c] = h[c] / h[3];
    }

    void clamp()
    {
        if (!clamped(kv, nv, dv)) {
            Vec all, k0 = kv;
            int n0 = nv;
            for (int i = 0; i < nu; ++i) {
                Vec k = k0, row(P.begin() + i * n0 * 4, P.begin() + (i + 1) * n0 * 4);
                int n = n0;
                clampEnds(k, row, n, dv, 4);
                all.insert(all.end(), row.begin(), row.end());
                kv = k;
                nv = n;
            }
            P.swap(all);
        }
        if (!clamped(ku, nu, du))
            clampEnds(ku, P, nu, du, nv * 4);
    }
};

// ------------------------------------------------------------------------------------------------ reading

struct Reader {
    FILE* f = nullptr;
    bool check = false;
    int ids = 0, nsurf = 0, ncurve = 0, nmesh = 0, nshell = 0, skipped = 0, cosLeft = 0;
    double worst = 0, worstTrim = 0;
    std::string worstName;
    std::map<std::string, int> shaders, skippedTypes;
    std::set<int> layersDone;

    void line(const char* fmt, ...)
    {
        if (!f)
            return;
        va_list a;
        va_start(a, fmt);
        vfprintf(f, fmt, a);
        va_end(a);
        fputc('\n', f);
    }
    void warn(const std::string& s) { line("WARN %s", enc(s.c_str()).c_str()); }

    int shaderOf(AlShader* s)
    {
        if (!s)
            return -1;
        std::unique_ptr<AlShader> own(s);
        const char* nm = s->name();
        auto it = shaders.find(nm ? nm : "");
        return it == shaders.end() ? -1 : it->second;
    }

    void allShaders()
    {
        AlShader* s = AlUniverse::firstShader();
        while (s) {
            AlColorRgb c;
            s->getColor(c);
            int id = ++ids;
            const char* nm = s->name();
            shaders[nm ? nm : ""] = id;
            line("SHADER %d %.6g %.6g %.6g %s", id, (double)c.r, (double)c.g, (double)c.b, enc(nm).c_str());
            AlShader* n = AlUniverse::nextShader(s);
            delete s;
            s = n;
        }
    }

    // A layer, after the folders it lies in (firstLayer / nextLayer leave the folders out).
    void oneLayer(AlLayer* l)
    {
        if (!layersDone.insert(l->number()).second)
            return;
        std::unique_ptr<AlLayer> up(l->parentLayer());
        if (up)
            oneLayer(up.get());
        double o[3] = {0, 0, 0}, n[3] = {0, 1, 0};
        l->symmetricOrigin(o[0], o[1], o[2]);
        l->symmetricNormal(n[0], n[1], n[2]);
        unsigned char r = 0, g = 0, b = 0, a = 0;
        bool own = l->customColor(r, g, b, a) == sSuccess;
        AlLayer::AlLayerPickType pick = AlLayer::kLayerPickable;
        l->pickability(pick);
        line("LAYER %d %d %d %d %d %.17g %.17g %.17g %.17g %.17g %.17g %d %d %d %d %s %d", l->number(),
             up ? up->number() : -1, l->isFolder() ? 1 : 0, l->invisible() ? 0 : 1, l->isSymmetric() ? 1 : 0,
             o[0] * CM_TO_MM, o[1] * CM_TO_MM, o[2] * CM_TO_MM, n[0], n[1], n[2], own ? 1 : 0, r, g, b,
             enc(l->name()).c_str(), pick == AlLayer::kLayerReference ? 1 : pick == AlLayer::kLayerInactive ? 2 : 0);
    }

    // A layer or folder, what lies in it, then its neighbours to the right: the only way to empty folders.
    void layerTree(AlLayer* l, int depth)
    {
        std::set<int> met;                             // (never round in circles)
        while (l && met.insert(l->number()).second) {
            oneLayer(l);
            if (l->isFolder() && depth < 200)
                layerTree(l->childLayer(), depth + 1);
            AlLayer* nx = l->nextLayer();
            delete l;
            l = nx;
        }
        delete l;
    }

    void allLayers()
    {
        AlLayer* t = AlUniverse::firstLayer();
        for (int i = 0; t && i < 100000; ++i) {        // up and to the left as far as it goes
            AlLayer* b = t->parentLayer();
            if (!b)
                b = t->prevLayer();
            if (!b)
                break;
            delete t;
            t = b;
        }
        layerTree(t, 0);
        AlLayer* l = AlUniverse::firstLayer();
        while (l) {
            oneLayer(l);
            AlLayer* nx = AlUniverse::nextLayer(l);
            delete l;
            l = nx;
        }
    }

    static int layerOf(AlDagNode* n)
    {
        std::unique_ptr<AlLayer> l(n->layer());
        return l ? l->number() : 0;
    }

    void geometry(const Surf& s)
    {
        line("D %d %d %d %d", s.du, s.dv, s.nu, s.nv);
        nums(f, "KU", s.ku.data(), s.ku.size());
        nums(f, "KV", s.kv.data(), s.kv.size());
        Vec out(s.P);
        for (size_t i = 0; i + 3 < out.size(); i += 4)
            for (int c = 0; c < 3; ++c)
                out[i + c] = out[i + c] / out[i + 3] * CM_TO_MM;
        nums(f, "CV", out.data(), out.size());
    }

    // T: AlSurface or AlTrimRegion (the same names in both)
    template <class T> bool take(T* s, const AlTM& tm, Surf& o)
    {
        o.du = s->uDegree();
        o.dv = s->vDegree();
        o.nu = s->uNumberOfCVsInclMultiples();
        o.nv = s->vNumberOfCVsInclMultiples();
        if (o.du < 1 || o.dv < 1 || o.nu < 2 || o.nv < 2)
            return false;
        o.ku.resize(s->realuNumberOfKnots());
        o.kv.resize(s->realvNumberOfKnots());
        o.P.resize((size_t)o.nu * o.nv * 4);
        if (s->realuKnotVector(o.ku.data()) != sSuccess || s->realvKnotVector(o.kv.data()) != sSuccess
            || s->CVsAffectedPositionInclMultiples(tm, o.P.data()) != sSuccess)
            return false;
        o.ku = fullKnots(o.ku, o.nu, o.du);
        o.kv = fullKnots(o.kv, o.nv, o.dv);
        weigh(o.P);
        if ((int)o.ku.size() != o.nu + o.du + 1 || (int)o.kv.size() != o.nv + o.dv + 1)
            return false;
        o.clamp();
        return true;
    }

    void compare(const Surf& s, AlSurface* a, const char* name)
    {
        if (!check)
            return;
        double u0 = s.ku.front(), u1 = s.ku.back(), v0 = s.kv.front(), v1 = s.kv.back();
        for (int i = 0; i <= 12; ++i)
            for (int j = 0; j <= 12; ++j) {
                double u = u0 + (u1 - u0) * i / 12, v = v0 + (v1 - v0) * j / 12, A[3], B[3];
                if (a->eval(u, v, TRUE, A) != sSuccess)
                    continue;
                s.eval(u, v, B);
                double e = sqrt((A[0] - B[0]) * (A[0] - B[0]) + (A[1] - B[1]) * (A[1] - B[1]) + (A[2] - B[2]) * (A[2] - B[2]));
                if (!(e <= worst)) {
                    worst = e;
                    worstName = name ? name : "";
                }
            }
    }

    // A trim boundary as (u, v) polyline whose image on the surface stays within 0.0005 mm of the trim curves'.
    void loopOf(AlTrimBoundary* b, const Surf& s, Vec& uv)
    {
        AlTrimCurve* c = b->firstCurve();
        while (c) {
            int p = c->degree(), n = c->numberOfCVs();
            Vec k(std::max(0, c->realNumberOfKnots())), P((size_t)n * 3), sk(std::max(1, c->numberOfKnots()));
            c->realKnotVector(k.data());
            c->CVsUVPosition(sk.data(), (double(*)[3])P.data());
            if (c->form() == kPeriodic && (int)k.size() != n + p - 1 && (int)k.size() > n) {
                // CVsUVPosition gives the points once: repeat the overlapping ones
                int full = (int)k.size() - p + 1;
                for (int i = n; i < full; ++i)
                    for (int d = 0; d < 3; ++d)
                        P.push_back(P[(i - n) * 3 + d]);
                n = full;
            }
            k = fullKnots(k, n, p);
            if ((int)k.size() == n + p + 1 && n > p) {
                std::vector<double> ts;
                for (int i = p; i <= n; ++i)
                    if (ts.empty() || k[i] > ts.back())
                        ts.push_back(k[i]);
                auto at = [&](double t, double* q) {
                    double h[3];
                    deBoor(k, P.data(), n, p, 3, t, h);
                    q[0] = h[0] / h[2];
                    q[1] = h[1] / h[2];
                };
                if (check)
                    for (int i = 0; i <= 20; ++i) {
                        double t = ts.front() + (ts.back() - ts.front()) * i / 20, q[2], A[3] = {0, 0, 0}, D1[3], D2[3];
                        if (c->eval(t, A, D1, D2) != sSuccess)
                            continue;
                        at(t, q);
                        worstTrim = std::max(worstTrim, hypot(A[0] - q[0], A[1] - q[1]));
                    }
                Vec pts;
                for (size_t i = 0; i + 1 < ts.size(); ++i)
                    segment(at, s, ts[i], ts[i + 1], p, pts);
                double q[2];
                at(ts.back(), q);
                pts.push_back(q[0]);
                pts.push_back(q[1]);
                if (uv.size() >= 2) {          // the curves are stored end to start: one point less
                    uv.pop_back();
                    uv.pop_back();
                }
                uv.insert(uv.end(), pts.begin(), pts.end());
            }
            AlTrimCurve* nx = c->nextCurve();
            delete c;
            c = nx;
        }
        if (uv.size() > 4 && fabs(uv[0] - uv[uv.size() - 2]) < 1e-12 && fabs(uv[1] - uv[uv.size() - 1]) < 1e-12) {
            uv.pop_back();
            uv.pop_back();
        }
    }

    template <class F> void segment(F& at, const Surf& s, double a, double b, int p, Vec& out)
    {
        struct Piece { double a, b; int depth; };
        std::vector<Piece> todo;
        int first = p == 1 ? 1 : 2;
        for (int i = first - 1; i >= 0; --i)
            todo.push_back({a + (b - a) * i / first, a + (b - a) * (i + 1) / first, 0});
        while (!todo.empty()) {
            Piece t = todo.back();
            todo.pop_back();
            double A[2], B[2], XA[3], XB[3];
            at(t.a, A);
            at(t.b, B);
            s.eval(A[0], A[1], XA);
            s.eval(B[0], B[1], XB);
            double err = 0;
            for (double w : {0.27, 0.5, 0.73}) {   // distance from the trim curve to the straight (u, v) step's image
                double M[2], L[2] = {A[0] + (B[0] - A[0]) * w, A[1] + (B[1] - A[1]) * w}, XM[3], XL[3];
                at(t.a + (t.b - t.a) * w, M);
                // the nearest point of the step, not the one at the same parameter
                double dx = B[0] - A[0], dy = B[1] - A[1], l2 = dx * dx + dy * dy;
                double g = l2 > 0 ? ((M[0] - A[0]) * dx + (M[1] - A[1]) * dy) / l2 : 0;
                g = std::min(1.0, std::max(0.0, g));
                L[0] = A[0] + dx * g;
                L[1] = A[1] + dy * g;
                s.eval(M[0], M[1], XM);
                s.eval(L[0], L[1], XL);
                err = std::max(err, sqrt(pow(XM[0] - XL[0], 2) + pow(XM[1] - XL[1], 2) + pow(XM[2] - XL[2], 2)));
            }
            if (err > 5e-5 && t.depth < 10) {
                double m = 0.5 * (t.a + t.b);
                todo.push_back({m, t.b, t.depth + 1});
                todo.push_back({t.a, m, t.depth + 1});
            } else {
                out.push_back(A[0]);
                out.push_back(A[1]);
            }
        }
    }

    void trims(AlTrimRegion* r, const Surf& s, std::vector<Vec>& loops, bool all)
    {
        while (r) {
            AlTrimBoundary* b = r->firstBoundary();
            while (b) {
                Vec uv;
                loopOf(b, s, uv);
                if (uv.size() >= 6)
                    loops.push_back(uv);
                AlTrimBoundary* nb = b->nextBoundary();
                delete b;
                b = nb;
            }
            AlTrimRegion* nr = all ? r->nextRegion() : nullptr;
            if (all)
                delete r;
            r = nr;
        }
    }

    void writeSurf(const Surf& s, const std::vector<Vec>& loops)
    {
        if (!f)
            return;
        geometry(s);
        line("TRIM %d", (int)loops.size());
        for (const Vec& l : loops)
            nums(f, "LOOP", l.data(), l.size());
    }

    void node(AlDagNode* n, int group, const AlTM& above, bool visible)
    {
        AlTM tm(1, 1, 1, 1);
        n->affectedTransformationMatrix(above, tm);
        bool shown = visible && !n->isDisplayModeSet(kDisplayModeInvisible);
        std::string name = enc(n->name());
        int layer = layerOf(n);
        if (AlGroupNode* g = n->asGroupNodePtr()) {
            int id = ++ids;
            line("GROUP %d %d %d %d %s", id, group, shown ? 1 : 0, layer, name.c_str());
            AlDagNode* c = g->childNode();
            while (c) {
                node(c, id, tm, shown);
                AlDagNode* nx = c->nextNode();
                delete c;
                c = nx;
            }
            return;
        }
        if (AlSurfaceNode* sn = n->asSurfaceNodePtr()) {
            std::unique_ptr<AlSurface> s(sn->surface());
            Surf o;
            if (!s || !take(s.get(), tm, o)) {
                warn(std::string("surface ") + (n->name() ? n->name() : "") + " could not be read");
                return;
            }
            compare(o, s.get(), n->name());
            std::vector<Vec> loops;
            if (s->trimmed())
                trims(s->firstTrimRegion(), o, loops, true);
            API_BOOLEAN flip = FALSE;
            n->getSurfaceOrientation(flip);
            line("SURF %d %d %d %d %d %d -1 %s", ++ids, group, layer, shown ? 1 : 0, flip ? 1 : 0,
                 shaderOf(s->firstShader()), name.c_str());
            writeSurf(o, loops);
            AlCurveOnSurface* c = s->firstCurveOnSurface();
            while (c) {
                cosLeft += !c->inTrim();
                AlCurveOnSurface* nx = c->nextCurveOnSurface();
                delete c;
                c = nx;
            }
            ++nsurf;
            return;
        }
        if (AlShellNode* hn = n->asShellNodePtr()) {
            std::unique_ptr<AlShell> h(hn->shell());
            int id = ++ids, k = 0, sh = h ? shaderOf(h->firstShader()) : -1;
            line("SHELL %d %s", id, name.c_str());
            AlTrimRegion* r = h ? h->firstTrimRegion() : nullptr;
            while (r) {
                Surf o;
                if (take(r, tm, o)) {
                    std::vector<Vec> loops;
                    trims(r, o, loops, false);
                    std::string part = (n->name() ? std::string(n->name()) : "shell") + "_" + std::to_string(++k);
                    line("SURF %d %d %d %d 0 %d %d %s", ++ids, group, layer, shown ? 1 : 0, sh, id, enc(part.c_str()).c_str());
                    writeSurf(o, loops);
                    ++nsurf;
                }
                AlTrimRegion* nx = r->nextRegion();
                delete r;
                r = nx;
            }
            ++nshell;
            return;
        }
        if (AlCurveNode* cn = n->asCurveNodePtr()) {
            std::unique_ptr<AlCurve> c(cn->curve());
            int p = c ? c->degree() : 0, m = c ? c->numberOfCVsInclMultiples() : 0;
            if (p >= 1 && m >= 2) {
                Vec k(c->realNumberOfKnots()), P((size_t)m * 4);
                if (c->realKnotVector(k.data()) == sSuccess
                    && c->CVsAffectedPositionInclMultiples(tm, (double(*)[4])P.data()) == sSuccess) {
                    k = fullKnots(k, m, p);
                    weigh(P);
                    clampEnds(k, P, m, p, 4);
                    if (check)
                        for (int i = 0; i <= 40; ++i) {
                            double t = k.front() + (k.back() - k.front()) * i / 40, A[3], h[4];
                            if (c->eval(t, TRUE, A) != sSuccess)
                                continue;
                            deBoor(k, P.data(), m, p, 4, t, h);
                            double e = sqrt(pow(A[0] - h[0] / h[3], 2) + pow(A[1] - h[1] / h[3], 2) + pow(A[2] - h[2] / h[3], 2));
                            if (!(e <= worst)) {
                                worst = e;
                                worstName = n->name() ? n->name() : "";
                            }
                        }
                    for (size_t i = 0; i + 3 < P.size(); i += 4)
                        for (int d = 0; d < 3; ++d)
                            P[i + d] = P[i + d] / P[i + 3] * CM_TO_MM;
                    line("CURVE %d %d %d %d %s", ++ids, group, layer, shown ? 1 : 0, name.c_str());
                    line("D %d %d", p, m);
                    if (f) {
                        nums(f, "K", k.data(), k.size());
                        nums(f, "CV", P.data(), P.size());
                    }
                    ++ncurve;
                    return;
                }
            }
            warn(std::string("curve ") + (n->name() ? n->name() : "") + " could not be read");
            return;
        }
        if (AlMeshNode* mn = n->asMeshNodePtr()) {
            std::unique_ptr<AlMesh> m(mn->mesh());
            if (m && m->numberOfTriangles() > 0) {
                const float* v = m->vertices();
                const int* t = m->triangles();
                int nv = m->numberOfVertices(), nt = m->numberOfTriangles();
                line("MESH %d %d %d %d %d %s", ++ids, group, layer, shown ? 1 : 0, shaderOf(m->firstShader()), name.c_str());
                if (f) {
                    fputs("V", f);
                    for (int i = 0; i < nv; ++i)
                        for (int c = 0; c < 3; ++c) {          // row vectors: x' = x M
                            double q = tm[3][c];
                            for (int d = 0; d < 3; ++d)
                                q += v[i * 3 + d] * tm[d][c];
                            fprintf(f, " %.9g", q * CM_TO_MM);
                        }
                    fputs("\nT", f);
                    for (int i = 0; i < nt * 3; ++i)
                        fprintf(f, " %d", t[i]);
                    fputc('\n', f);
                }
                ++nmesh;
            }
            return;
        }
        ++skipped;
        ++skippedTypes["type " + std::to_string((int)n->type())];
    }

    void run()
    {
        line("SCW 1");
        line("UNIT mm");
        allLayers();
        allShaders();
        AlTM one(1, 1, 1, 1);
        AlDagNode* n = AlUniverse::firstDagNode();
        while (n) {
            node(n, -1, one, true);
            AlDagNode* nx = n->nextNode();
            delete n;
            n = nx;
        }
        if (cosLeft)
            warn(std::to_string(cosLeft) + " curves on surface that trim nothing were left out");
        for (auto& t : skippedTypes)
            warn(std::to_string(t.second) + " objects of " + t.first + " (camera, light, subdivision ...) were left out");
        line("END");
        printf("surfaces %d curves %d meshes %d shells %d skipped %d\n", nsurf, ncurve, nmesh, nshell, skipped);
        if (check)
            printf("largest difference to Alias' evaluation %.3g mm %s, trim curves %.3g in (u, v)\n", worst * CM_TO_MM,
                   worstName.c_str(), worstTrim);
    }
};

// ------------------------------------------------------------------------------------------------ writing

struct Line {
    std::string tag;
    std::vector<std::string> a;
    Vec v;                                     // the numbers of K, CV, LOOP, V, T
};

struct Writer {
    std::ifstream in;
    std::map<int, int> layerNo;                // the text's layer id -> Alias' number
    std::map<int, AlShader*> shader;
    std::map<int, AlGroupNode*> group;
    int nsurf = 0, ntrim = 0, ncurve = 0, nmesh = 0, failed = 0;

    bool next(Line& l)
    {
        std::string s;
        while (std::getline(in, s)) {
            if (s.empty())
                continue;
            size_t e = s.find(' ');
            l.tag = s.substr(0, e);
            l.a.clear();
            l.v.clear();
            if (e == std::string::npos)
                return true;
            const char* p = s.c_str() + e;
            if (l.tag == "KU" || l.tag == "KV" || l.tag == "K" || l.tag == "CV" || l.tag == "LOOP" || l.tag == "V" || l.tag == "T") {
                char* q;
                for (;;) {
                    double x = strtod(p, &q);
                    if (q == p)
                        break;
                    l.v.push_back(x);
                    p = q;
                }
            } else {
                std::istringstream w(p);
                std::string t;
                while (w >> t)
                    l.a.push_back(t);
            }
            return true;
        }
        return false;
    }

    void fail(const std::string& what)
    {
        ++failed;
        printf("FAILED %s\n", enc(what.c_str()).c_str());
    }

    static Vec toAlias(const Vec& cv)                 // mm to cm
    {
        Vec P(cv);
        for (size_t i = 0; i + 3 < P.size(); i += 4)
            for (int c = 0; c < 3; ++c)
                P[i + c] = P[i + c] / CM_TO_MM;
        return P;
    }

    static bool same(const double* a, const double* b)
    {
        for (int c = 0; c < 4; ++c)
            if (fabs(a[c] - b[c]) > 1e-9)
                return false;
        return true;
    }

    AlShader* newShader(double r, double g, double b, const char* name)
    {
        AlShader* s = new AlShader;
        if (s->create() != sSuccess) {
            fail("shader");
            delete s;
            return nullptr;
        }
        AlColorRgb c;
        c.r = r; c.g = g; c.b = b;
        s->setColor(c);
        s->setName(name);
        return s;
    }

    // The shader of an object; without one it gets Alias' DefaultShader, written as the first (objects that are not
    // assigned one take the first shader of the file, whatever it is).
    AlShader* shaderFor(int id)
    {
        auto d = shader.find(-1);
        if (d == shader.end()) {
            AlShader* s = AlUniverse::firstShader();           // Alias makes it itself with the first surface
            while (s && std::string(s->name() ? s->name() : "") != "DefaultShader") {
                AlShader* nx = AlUniverse::nextShader(s);
                delete s;
                s = nx;
            }
            d = shader.emplace(-1, s ? s : newShader(0.57, 0.57502, 0.6, "DefaultShader")).first;
        }
        auto s = shader.find(id);
        return s != shader.end() ? s->second : d->second;
    }

    void finish(AlDagNode* n, int grp, int layer, bool visible, const std::string& name)
    {
        if (!name.empty())
            n->setName(name.c_str());
        auto g = group.find(grp);
        if (g != group.end() && g->second)
            g->second->addChildNode(n);
        auto l = layerNo.find(layer);
        n->setLayer(l != layerNo.end() && l->second > 0 ? l->second : 0);    // (0: a new layer becomes the current one, new
                                                                             // objects would go there)
        if (!visible)
            n->setDisplayMode(kDisplayModeInvisible, TRUE);
    }

    static bool ints(const Line& l, size_t n) { return l.a.size() >= n; }
    static int I(const Line& l, size_t i) { return atoi(l.a[i].c_str()); }
    static double F(const Line& l, size_t i) { return atof(l.a[i].c_str()); }

    // One closed curve on surface of degree 1 through the loop's points. Points closer than `eu`, `ev` count as one: Alias
    // refuses a trim with an edge of (nearly) no length.
    AlCurveOnSurface* cos(const Vec& uv, double eu, double ev)
    {
        Vec P;
        auto add = [&](double u, double v) {
            size_t n = P.size();
            if (n && fabs(P[n - 4] - u) < eu && fabs(P[n - 3] - v) < ev)
                return;
            P.insert(P.end(), {u, v, 0.0, 1.0});
        };
        for (size_t i = 0; i + 1 < uv.size(); i += 2)
            add(uv[i], uv[i + 1]);
        while (P.size() >= 8 && fabs(P[0] - P[P.size() - 4]) < eu && fabs(P[1] - P[P.size() - 3]) < ev)
            P.resize(P.size() - 4);
        if (P.size() < 12)
            return nullptr;
        P.insert(P.end(), P.begin(), P.begin() + 4);
        int n = (int)P.size() / 4;
        Vec k(n);
        for (int i = 1; i < n; ++i)
            k[i] = k[i - 1] + hypot(P[i * 4] - P[i * 4 - 4], P[i * 4 + 1] - P[i * 4 - 3]);
        AlCurveOnSurface* c = new AlCurveOnSurface;
        if (c->create(1, kClosed, n, k.data(), n, (const double(*)[4])P.data()) != sSuccess) {
            delete c;
            return nullptr;
        }
        return c;
    }

    void surface(const Line& h, Line& l)
    {
        int grp = I(h, 1), layer = I(h, 2), vis = I(h, 3), flip = I(h, 4), sh = I(h, 5);
        std::string name = dec(h.a[7]);
        Surf s;
        Vec cv;
        std::vector<Vec> loops;
        next(l);
        s.du = I(l, 0); s.dv = I(l, 1); s.nu = I(l, 2); s.nv = I(l, 3);
        next(l); s.ku = l.v;
        next(l); s.kv = l.v;
        next(l); cv = l.v;
        next(l);
        for (int i = 0, n = I(l, 0); i < n; ++i) {
            Line q;
            next(q);
            loops.push_back(q.v);
        }
        if ((int)s.ku.size() != s.nu + s.du + 1 || (int)s.kv.size() != s.nv + s.dv + 1 || (int)cv.size() != s.nu * s.nv * 4)
            return fail(name + ": numbers do not fit together");
        s.P = toAlias(cv);
        bool cu = true, cvv = true;
        for (int j = 0; j < s.nv; ++j)
            cu = cu && same(&s.P[j * 4], &s.P[((s.nu - 1) * s.nv + j) * 4]);
        for (int i = 0; i < s.nu; ++i)
            cvv = cvv && same(&s.P[i * s.nv * 4], &s.P[(i * s.nv + s.nv - 1) * 4]);
        std::unique_ptr<AlSurface> a(new AlSurface);
        if (a->create(s.du, s.dv, cu ? kClosed : kOpen, cvv ? kClosed : kOpen, s.ku.data(), s.kv.data(), s.nu, s.nv,
                      s.P.data()) != sSuccess)
            return fail(name + ": Alias did not take the surface");
        std::unique_ptr<AlSurfaceNode> n(new AlSurfaceNode);
        if (n->create(a.get()) != sSuccess)
            return fail(name + ": no surface node");
        finish(n.get(), grp, layer, vis != 0, name);
        a->assignShader(shaderFor(sh));
        if (flip)
            n->setSurfaceOrientation(TRUE);
        if (!loops.empty()) {
            std::vector<const AlCurveOnSurface*> cs;
            std::vector<int> per;
            double eu = 1e-8 * (s.ku[s.nu] - s.ku[s.du]), ev = 1e-8 * (s.kv[s.nv] - s.kv[s.dv]);
            for (const Vec& uv : loops)
                if (AlCurveOnSurface* c = cos(uv, eu, ev)) {   // (trim() puts them on the surface; adding them before that as well
                    cs.push_back(c);                   // made files that crashed the reader now and then)
                    per.push_back(1);
                }
            statusCode st = cs.empty() ? sFailure : a->trim((int)cs.size(), per.data(), cs.data());
            if (st != sSuccess)
                st = cs.empty() ? sFailure : a->trim((int)cs.size(), cs.data(), TRUE);
            if (st == sSuccess)
                ++ntrim;
            else
                fail(name + ": Alias did not take the trim, the surface is written untrimmed");
        }
        ++nsurf;
    }

    void curve(const Line& h, Line& l)
    {
        std::string name = dec(h.a[4]);
        next(l);
        int p = I(l, 0), n = I(l, 1);
        next(l);
        Vec k = l.v;
        next(l);
        Vec P = toAlias(l.v);
        if ((int)k.size() != n + p + 1 || (int)P.size() != n * 4)
            return fail(name + ": numbers do not fit together");
        std::unique_ptr<AlCurve> c(new AlCurve);
        if (c->create(p, same(&P[0], &P[(n - 1) * 4]) ? kClosed : kOpen, k.data(), n, (const double(*)[4])P.data()) != sSuccess)
            return fail(name + ": Alias did not take the curve");
        std::unique_ptr<AlCurveNode> cn(new AlCurveNode);
        if (cn->create(c.get()) != sSuccess)
            return fail(name + ": no curve node");
        finish(cn.get(), I(h, 1), I(h, 2), I(h, 3) != 0, name);
        ++ncurve;
    }

    void mesh(const Line& h, Line& l)
    {
        std::string name = dec(h.a[5]);
        next(l);
        std::vector<float> v;
        for (double x : l.v)
            v.push_back((float)(x / CM_TO_MM));
        next(l);
        std::vector<int> t;
        for (double x : l.v)
            t.push_back((int)x);
        if (v.size() < 9 || t.size() < 3)
            return fail(name + ": empty mesh");
        std::unique_ptr<AlMesh> m(new AlMesh);
        if (m->create((int)v.size() / 3, v.data(), (int)t.size() / 3, t.data()) != sSuccess)
            return fail(name + ": Alias did not take the mesh");
        std::unique_ptr<AlMeshNode> n(m->meshNode());
        if (!n)
            return fail(name + ": no mesh node");
        finish(n.get(), I(h, 1), I(h, 2), I(h, 3) != 0, name);
        m->assignShader(shaderFor(I(h, 4)));
        ++nmesh;
    }

    bool run(const char* path)
    {
        in.open(path, std::ios::binary);
        Line l;
        if (!in || !next(l) || l.tag != "SCW")
            return false;
        bool ended = false;
        while (!ended && next(l)) {
            Line h = l;
            if (h.tag == "END")
                ended = true;
            else if (h.tag == "LAYER" && ints(h, 16)) {
                int id = I(h, 0);
                std::string name = dec(h.a[15]);
                AlLayer* y = new AlLayer;
                int no = 0;
                bool folder = I(h, 2) != 0;
                if ((folder ? y->createFolder(no, name.c_str()) : y->create(no, name.c_str())) != sSuccess) {
                    fail("layer " + name);
                    delete y;
                    continue;
                }
                layerNo[id] = y->number();
                std::unique_ptr<AlLayer> first(AlUniverse::layerByNumber(0));
                if (first)
                    AlUniverse::setCreationLayer(first.get());
                auto up = layerNo.find(I(h, 1));
                if (up != layerNo.end() && up->second > 0)
                    y->assignParent(up->second);
                if (I(h, 4) && !folder) {
                    y->setSymmetric(TRUE);
                    y->setSymmetricOrigin(F(h, 5) / CM_TO_MM, F(h, 6) / CM_TO_MM, F(h, 7) / CM_TO_MM);
                    y->setSymmetricNormal(F(h, 8), F(h, 9), F(h, 10));
                }
                if (I(h, 11))
                    y->setCustomColor((unsigned char)I(h, 12), (unsigned char)I(h, 13), (unsigned char)I(h, 14), 255);
                if (!I(h, 3))
                    y->setInvisible(TRUE);
                if (h.a.size() > 16 && I(h, 16) && !folder)
                    y->setPickability(I(h, 16) == 1 ? AlLayer::kLayerReference : AlLayer::kLayerInactive);
                delete y;
            } else if (h.tag == "SHADER" && ints(h, 5)) {
                shaderFor(-1);
                if (AlShader* s = newShader(F(h, 1), F(h, 2), F(h, 3), dec(h.a[4]).c_str()))
                    shader[I(h, 0)] = s;
            } else if (h.tag == "GROUP" && ints(h, 5)) {
                AlGroupNode* g = new AlGroupNode;
                if (g->create() != sSuccess) {
                    fail("group");
                    delete g;
                    continue;
                }
                finish(g, I(h, 1), I(h, 3), I(h, 2) != 0, dec(h.a[4]));
                group[I(h, 0)] = g;
            } else if (h.tag == "SURF" && ints(h, 8))
                surface(h, l);
            else if (h.tag == "CURVE" && ints(h, 5))
                curve(h, l);
            else if (h.tag == "MESH" && ints(h, 6))
                mesh(h, l);
        }
        printf("surfaces %d trimmed %d curves %d meshes %d failed %d\n", nsurf, ntrim, ncurve, nmesh, failed);
        return ended;
    }
};

// ------------------------------------------------------------------------------------------------ main

int main(int argc, char** argv)
{
    std::string mode = argc > 1 ? argv[1] : "";
    if (!((mode == "read" && argc == 4) || (mode == "check" && argc == 3) || (mode == "write" && argc == 4))) {
        fprintf(stderr, "usage: surfcore_wire read in.wire out.scw | check in.wire | write in.scw out.wire\n");
        return 2;
    }
    const char *key = getenv("ALIAS_PRODUCT_KEY"), *ver = getenv("ALIAS_PRODUCT_VERSION");
    if (!key || !ver) {
        fprintf(stderr, "ALIAS_PRODUCT_KEY / ALIAS_PRODUCT_VERSION are not set\n");
        return 3;
    }
    AlUniverse::setLicenseInformation(key, ver);
    statusCode st = AlUniverse::initialize(kZUp);
    if (st != sSuccess) {
        fprintf(stderr, "Alias did not start (status %d%s)\n", (int)st, st == sInvalidLicense ? ": no valid licence" : "");
        return st == sInvalidLicense ? 4 : 5;
    }
    if (mode == "write") {
        Writer w;
        if (!w.run(argv[2])) {
            fprintf(stderr, "the exchange file is incomplete\n");
            return 6;
        }
        st = AlUniverse::store(argv[3]);
        if (st != sSuccess) {
            fprintf(stderr, "Alias could not write the file (status %d)\n", (int)st);
            return 7;
        }
        return 0;
    }
    char version[8] = {0};
    if (!AlUniverse::isWireFile(argv[2], version)) {
        fprintf(stderr, "not a wire file\n");
        return 8;
    }
    st = AlUniverse::retrieve(argv[2]);
    if (st != sSuccess) {
        fprintf(stderr, "Alias could not read the file (status %d)\n", (int)st);
        return 9;
    }
    Reader r;
    r.check = mode == "check";
    if (mode == "read" && !(r.f = fopen(argv[3], "wb"))) {
        fprintf(stderr, "cannot write the exchange file\n");
        return 10;
    }
    if (r.f)
        setvbuf(r.f, nullptr, _IOFBF, 1 << 20);
    r.run();
    if (r.f && fclose(r.f) != 0)
        return 10;
    return 0;
}
