"""PPP.SheetMetal geometry: STEP body -> faces/edges in a part frame, z-buffer views with hidden-line removal.
Uses stepread (pure Python) so it runs in Pyodide. Frame: Z = sheet normal (flanges go +Z), X = bend axis
(or the longest straight edge), Y = Z x X; origin at the bounding-box minimum."""
import math, numpy as np
import shapely
from shapely.geometry import Polygon
import stepread

def surf_raw(M, fid):
    t, v = M.get(M.get(('#', fid))[1][2])
    if t in ('CYLINDRICAL_SURFACE', 'CONICAL_SURFACE'):
        o, x, y, z = M.axis2(v[1]); r = v[2] * M.scale
        d = dict(type=t.split('_')[0], o=o, x=x, y=y, z=z, r=r)
        if t == 'CONICAL_SURFACE': d['semi'] = float(v[3])            # radians (SolidWorks STEP)
        return d
    return None

class Body:
    def __init__(self, M, sb):
        self.name = sb['name']; self.color = sb['color']; self.sid = sb['id']
        self.F = [M.face(('#', f)) for f in sb['face_ids']]
        for f in self.F:
            if f['surf']['type'] in ('CYLINDRICAL', 'CONICAL'):
                f['surf'].update(surf_raw(M, f['id']))
        self.byid = {f['id']: f for f in self.F}
        for f in self.F:                                 # STEP writers that use FACE_BOUND only: largest loop is outer
            if f['loops'] and not any(L['outer'] for L in f['loops']):
                def size(L):
                    P = np.vstack([e[0] for e in L['edges']]); return float(np.ptp(P, 0) @ np.ptp(P, 0))
                max(f['loops'], key=size)['outer'] = True
        self.E = {}                                      # eid -> dict(pts, info, faces)
        for f in self.F:
            for L in f['loops']:
                for pts, info, eid in L['edges']:
                    e = self.E.setdefault(eid, dict(pts=pts, info=info, faces=[]))
                    e['faces'].append(f['id'])
        self.V = np.vstack([e['pts'] for e in self.E.values()])

    # ---------------------------------------------------------------- frame
    def plane_area(self, f):
        s = f['surf']; n = s['n']; U, V = _basis(n); o = s['o']; a = 0.0
        for L in f['loops']:
            P = np.vstack([e[0][:-1] for e in L['edges']]); q = np.c_[(P - o) @ U, (P - o) @ V]
            a += abs(stepread.poly_area(q)) * (1 if L['outer'] else -1)
        return a

    def setup(self):
        PL = [f for f in self.F if f['surf']['type'] == 'PLANE']
        for f in PL: f['area'] = self.plane_area(f)
        self.kind = 'other'; self.t = None
        if PL:
            base = max(PL, key=lambda f: f['area']); n = base['surf']['n']; d0 = n @ base['surf']['o']
            opp = [f for f in PL if f['surf']['n'] @ n < -0.999]
            if opp:
                ob = max(opp, key=lambda f: f['area']); t = abs(d0 - n @ ob['surf']['o'])
                if 0.2 <= t <= 25 and ob['area'] > 0.3 * base['area']:
                    self.t = float(t)
        n_ax = {}
        if self.t:
            t = self.t; n = base['surf']['n']
            cyl = [f for f in self.F if f['surf']['type'] == 'CYLINDRICAL']
            # bend cylinders: axis perpendicular to the sheet normal of some flat, long along the axis
            for f in cyl:
                a = f['surf']['z']; P = np.vstack([e[0] for L in f['loops'] for e in L['edges']])
                ext = float(np.ptp(P @ a)); f['ext'] = ext
                if ext > 2 * t and f['surf']['r'] < 20 * t + 50:
                    key = tuple(np.round(np.abs(a), 3)); n_ax.setdefault(key, []).append((ext, a, f['id']))
            self.bend_faces = []
            if n_ax:
                k = max(n_ax, key=lambda k: sum(e for e, _, _ in n_ax[k]))
                X = n_ax[k][0][1]; self.bend_faces = [fid for _, _, fid in n_ax[k]]
                self.kind = 'bent'
            h = self.V @ n - d0
            if not self.bend_faces:
                self.kind = 'flat' if (h.min() > -t - 0.02 and h.max() < 0.02) else 'other'
            Z = n.copy()
            if self.kind == 'bent' and h.max() < -(h.min() + t): Z = -Z       # flanges rise on the side of Z
            if self.kind == 'flat':
                best = None
                for L in base['loops']:
                    if not L['outer']: continue
                    for pts, info, eid in L['edges']:
                        if info[0] == 'line':
                            d = pts[-1] - pts[0]
                            if best is None or np.linalg.norm(d) > np.linalg.norm(best): best = d
                X = best if best is not None else _basis(Z)[0]
            X = X - (X @ Z) * Z; X /= np.linalg.norm(X); Y = np.cross(Z, X)
            if self.kind == 'bent':
                hz = self.V @ Z - (self.V @ Z).min()
                fl = self.V[hz > 2 * t]
                if len(fl) and (fl.mean(0) @ Y) > (self.V.mean(0) @ Y): Y = -Y; X = -X
        if self.kind == 'other':                         # SolidWorks world: X right, Y up, Z toward the viewer
            X = np.array([1., 0, 0]); Z = np.array([0, 1., 0]); Y = np.array([0, 0, -1.])
        self.R = np.array([X, Y, Z])
        self.o = (self.V @ self.R.T).min(0)
        self.ext = (self.V @ self.R.T).max(0) - self.o
        return self

    def tf(self, P): return np.asarray(P) @ self.R.T - self.o
    def tfd(self, d): return self.R @ np.asarray(d)

    # ---------------------------------------------------------------- samples for the z-buffer
    def samples(self, h):
        out = []
        for f in self.F:
            s = f['surf']; t = s['type']
            loops = [(L['outer'], np.vstack([e[0] for e in L['edges']])) for L in f['loops']]
            try:
                if t == 'PLANE':
                    U, V = _basis(s['n']); o = s['o']
                    P2 = lambda P: np.c_[(P - o) @ U, (P - o) @ V]
                    poly = _poly([(ou, P2(P)) for ou, P in loops])
                    if poly is None: continue
                    g = _grid(poly, h)
                    out.append(o + g[:, :1] * U + g[:, 1:] * V)
                elif t in ('CYLINDRICAL', 'CONICAL'):
                    o, x, y, z, r = s['o'], s['x'], s['y'], s['z'], s['r']
                    allP = np.vstack([P for _, P in loops])
                    w = (allP - o) @ z; rho = np.linalg.norm((allP - o) - np.outer(w, z), axis=1)
                    if t == 'CONICAL':
                        A = np.c_[np.ones_like(w), w]; cf = np.linalg.lstsq(A, rho, rcond=None)[0]
                    else: cf = np.array([r, 0.0])
                    rm = max(float(rho.mean()), 1e-3)
                    def P2(P):
                        ww = (P - o) @ z; th = np.unwrap(np.arctan2((P - o) @ y, (P - o) @ x)); return np.c_[th * rm, ww]
                    pl = [(ou, P2(P)) for ou, P in loops]
                    span = max(np.ptp(q[:, 0]) for _, q in pl)
                    poly = _poly(pl) if span < 2 * math.pi * rm * 0.98 else None
                    if poly is None or poly.area < 1e-6:
                        q = np.vstack([q for _, q in pl]); poly = shapely.box(q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max())
                    g = _grid(poly, h)
                    th = g[:, 0] / rm; ww = g[:, 1]; rr = cf[0] + cf[1] * ww
                    out.append(o + np.outer(ww, z) + (rr * np.cos(th))[:, None] * x + (rr * np.sin(th))[:, None] * y)
                    f['_p2'] = (poly, rm, cf)
            except Exception:
                continue
        return np.vstack(out) if out else np.zeros((0, 3))

    def silhouettes(self, v_world, h):
        """generator lines of cylinders/cones where the surface turns away from the viewer (world coords)"""
        out = []
        for f in self.F:
            s = f['surf']
            if s['type'] not in ('CYLINDRICAL', 'CONICAL') or '_p2' not in f: continue
            o, x, y, z = s['o'], s['x'], s['y'], s['z']
            if abs(v_world @ z) > 0.999: continue
            poly, rm, cf = f['_p2']
            a, b = v_world @ x, v_world @ y
            for th0 in (math.atan2(-a, b), math.atan2(-a, b) + math.pi):
                lo, hi = poly.bounds[1], poly.bounds[3]
                ws = np.linspace(lo, hi, max(3, int((hi - lo) / h) + 2))
                for k in range(-2, 3):
                    th = th0 + 2 * math.pi * k
                    ok = shapely.contains_xy(poly.buffer(1e-6), np.full_like(ws, th * rm), ws)
                    if ok.sum() < 2: continue
                    rr = cf[0] + cf[1] * ws
                    P = o + np.outer(ws, z) + (rr * math.cos(th))[:, None] * x + (rr * math.sin(th))[:, None] * y
                    for run in _runs(ok): out.append(P[run[0]:run[1]])
        return out

    def edge_kind(self, eid):
        e = self.E[eid]; fs = e['faces']
        if len(fs) == 2 and fs[0] == fs[1]: return 'seam'
        if len(set(fs)) == 2:
            a, b = (self.byid[i]['surf'] for i in fs)
            p = e['pts'][len(e['pts']) // 2]
            na, nb = _normal(a, p), _normal(b, p)
            if na is not None and nb is not None and abs(na @ nb) > 0.999: return 'tangent'
        return 'edge'

def _normal(s, p):
    if s['type'] == 'PLANE': return s['n']
    if s['type'] == 'CYLINDRICAL':
        d = p - s['o']; d = d - (d @ s['z']) * s['z']; n = np.linalg.norm(d); return d / n if n > 1e-9 else None
    return None

def _basis(n):
    U = np.cross(n, [1, 0, 0])
    if np.linalg.norm(U) < .1: U = np.cross(n, [0, 1, 0])
    U = U / np.linalg.norm(U); return U, np.cross(n, U)

def _poly(loops):
    outs = [Polygon(q).buffer(0) for o, q in loops if o and len(q) >= 3]
    if not outs: return None
    P = shapely.union_all(outs)
    for o, q in loops:
        if not o and len(q) >= 3: P = P.difference(Polygon(q).buffer(0))
    return P if not P.is_empty else None

def _grid(poly, h):
    x0, y0, x1, y1 = poly.bounds
    nx = int((x1 - x0) / h) + 2; ny = int((y1 - y0) / h) + 2
    while nx * ny > 400000: h *= 1.3; nx = int((x1 - x0) / h) + 2; ny = int((y1 - y0) / h) + 2
    xs = np.linspace(x0, x1, nx); ys = np.linspace(y0, y1, ny)
    X, Y = np.meshgrid(xs, ys); X = X.ravel(); Y = Y.ravel()
    ok = shapely.contains_xy(poly, X, Y)
    return np.c_[X[ok], Y[ok]]

def _runs(mask):
    out = []; i = 0; n = len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]: j += 1
            out.append((i, j)); i = j
        else: i += 1
    return out

# ---------------------------------------------------------------- views
VIEWS = {'front': ((0, -1, 0), (0, 0, 1)), 'top': ((0, 0, 1), (0, 1, 0)), 'side': ((1, 0, 0), (0, 0, 1)),
         'iso': ((1, -1, 1), (0, 0, 1)), 'iso2': ((1, -0.8, 1.25), (0, 0, 1))}

def basis(v, up):
    v = np.asarray(v, float); v /= np.linalg.norm(v); r = np.cross(up, v); r /= np.linalg.norm(r); u = np.cross(v, r)
    return v, r, u

class View:
    """hidden-line view of bodies in a shared frame; .vis/.thin/.hid polylines in view mm (a=right, b=up)"""
    def __init__(self, bodies, name, hidden=False, frame=None):
        v, up = VIEWS[name] if isinstance(name, str) else name
        self.v, self.r, self.u = basis(v, up)
        R, o = frame                                       # frame: world -> part coordinates
        ext = max(float(np.ptp(np.vstack([b.V for b in bodies]) @ R.T, axis=0).max()), 1.0)
        self.px = min(max(ext / 900.0, 0.08), 3.0)
        h = self.px * 0.7
        S = [b.samples(h) for b in bodies]
        S = np.vstack([s for s in S if len(s)]) @ R.T - o if any(len(s) for s in S) else np.zeros((0, 3))
        A = np.c_[S @ self.r, S @ self.u]; D = S @ self.v
        allp = np.vstack([b.V for b in bodies]) @ R.T - o
        q = np.c_[allp @ self.r, allp @ self.u]
        self.lo = q.min(0) - 2 * self.px; self.hi = q.max(0) + 2 * self.px
        nx = int((self.hi[0] - self.lo[0]) / self.px) + 3; ny = int((self.hi[1] - self.lo[1]) / self.px) + 3
        buf = np.full(nx * ny, -np.inf)
        ix = ((A[:, 0] - self.lo[0]) / self.px).astype(int); iy = ((A[:, 1] - self.lo[1]) / self.px).astype(int)
        np.maximum.at(buf, iy * nx + ix, D)
        self.buf = buf.reshape(ny, nx); self.nx, self.ny = nx, ny
        # 3x3 minimum over filled pixels (a point is visible if any neighbour pixel does not cover it)
        B = np.where(np.isfinite(self.buf), self.buf, -np.inf)
        P = np.pad(B, 1, constant_values=-np.inf); mn = np.full_like(B, np.inf)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                mn = np.minimum(mn, P[dy:dy + ny, dx:dx + nx])
        self.bmin = mn
        self.vis, self.thin, self.hid = [], [], []; self.snaps = []
        vw = R.T @ self.v                                  # view direction in world coords
        for b in bodies:
            for eid, e in b.E.items():
                k = b.edge_kind(eid)
                if k == 'seam': continue
                fr = self._add(e['pts'] @ R.T - o, thin=(k == 'tangent'), hidden=hidden)
                if fr > 0.5 and k != 'tangent': self._snap(e, R, o)
            for P in b.silhouettes(vw, h * 2):
                self._add(P @ R.T - o, thin=False, hidden=hidden)
        self.merge_circles()

    def p2(self, P):
        P = np.atleast_2d(P); return np.c_[P @ self.r, P @ self.u]

    def visible(self, P):
        a = self.p2(P); d = P @ self.v
        ix = np.clip(((a[:, 0] - self.lo[0]) / self.px).astype(int), 0, self.nx - 1)
        iy = np.clip(((a[:, 1] - self.lo[1]) / self.px).astype(int), 0, self.ny - 1)
        return d >= self.bmin[iy, ix] - max(0.08, 1.2 * self.px)

    def _snap(self, e, R, o):
        """pickable entity for the manual dimension tool: straight edge, or circle/arc seen face-on"""
        info = e['info']; P = e['pts'] @ R.T - o
        if info[0] == 'line':
            a, b = self.p2(P[[0, -1]])
            if np.linalg.norm(b - a) > 0.2: self.snaps.append(dict(k='l', a=a, b=b))
        elif info[0] == 'arc':
            ax = R @ info[4]
            if abs(ax @ self.v) > 0.999:
                c = self.p2((R @ info[1] - o)[None])[0]; q = self.p2(P)
                full = np.linalg.norm(P[0] - P[-1]) < 1e-6
                ang = np.unwrap(np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0])); sw = abs(float(ang[-1] - ang[0])) if not full else 2 * math.pi
                self.snaps.append(dict(k='c', c=c, r=float(info[5]), full=bool(full), a=q[0], b=q[-1], m=q[len(q) // 2], sw=sw))
    def merge_circles(self):
        """SolidWorks writes a round hole as two half arcs: arcs on one centre and radius that add up to 360° are a circle"""
        C = [s for s in self.snaps if s['k'] == 'c' and not s['full']]
        for s in C:
            same = [t for t in C if np.linalg.norm(t['c'] - s['c']) < 1e-3 and abs(t['r'] - s['r']) < 1e-3]
            if sum(t['sw'] for t in same) > 2 * math.pi - 0.05: s['full'] = True
    def _add(self, P, thin=False, hidden=False):
        P = _densify(P, self.px * 1.5)
        m = self.visible(P); q = self.p2(P)
        for i, j in _runs(m):
            if j - i >= 2: (self.thin if thin else self.vis).append(q[i:j])
            elif j - i == 1 and len(P) == 1: pass
        if hidden:
            for i, j in _runs(~m):
                if j - i >= 2: self.hid.append(q[max(0, i - 1):j + 1])
        return float(m.mean()) if len(m) else 0.0

def _densify(P, step):
    P = np.asarray(P, float)
    if len(P) < 2: return P
    out = [P[:1]]
    for a, b in zip(P[:-1], P[1:]):
        L = np.linalg.norm(b - a); n = max(1, int(L / step))
        t = np.linspace(0, 1, n + 1)[1:]; out.append(a + np.outer(t, b - a))
    return np.vstack(out)

def simplify(pl, tol=0.02):
    from shapely.geometry import LineString
    if len(pl) < 3: return pl
    return np.asarray(LineString(pl).simplify(tol).coords)


def anchor(V, b, frame, taken=(), mind=0.0):
    """a visible point on body b in view V (view mm), near the middle of b, away from points in taken"""
    R, o = frame; best = None
    P = np.vstack([_densify(e['pts'], 2 * V.px) for e in b.E.values()]) @ R.T - o
    vis = V.visible(P); q = V.p2(P)
    if vis.any(): q = q[vis]
    c = q.mean(0); dd = np.linalg.norm(q - c, axis=1)
    for i in np.argsort(dd):
        if all(np.linalg.norm(q[i] - t) >= mind for t in taken): return q[i]
    return q[np.argmin(dd)]
