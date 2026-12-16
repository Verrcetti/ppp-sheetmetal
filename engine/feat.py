"""Features for automatic dimensions: side profile (segments, bends, outer virtual sharps), holes/slots/cut-outs
seen in a view, hole-to-edge checks, and the flat pattern with a K-factor."""
import math, numpy as np
from shapely.geometry import Polygon, Point, LineString
import geo, unroll as UR

def _e2(b, pts, info, to2):
    """frame-transformed 2-D edge record"""
    P = to2(b.tf(pts))
    if info[0] == 'arc':
        c = to2(b.tf(info[1][None]))[0]; r = float(info[5])
        full = np.linalg.norm(P[0] - P[-1]) < 1e-6
        return dict(k='arc', c=c, r=r, p0=P[0], p1=P[-1], pts=P, full=full)
    if info[0] == 'line': return dict(k='line', p0=P[0], p1=P[-1], pts=P)
    return dict(k='poly', p0=P[0], p1=P[-1], pts=P)

# ---------------------------------------------------------------- side profile of a bent part
def profile(b):
    """side view (look from +X), 2-D = (y, z), built from the sheet faces themselves (planes parallel to X and
    bend cylinders along X), so it also works when the part ends are cut back."""
    t = b.t; L = []; A = []
    for f in b.F:
        s = f['surf']; P = b.tf(np.vstack([e[0] for Lp in f['loops'] for e in Lp['edges']])); q = P[:, 1:]
        if s['type'] == 'PLANE':
            n = b.tfd(s['n'])
            if abs(n[0]) > 1e-3: continue
            n2 = n[1:] / np.linalg.norm(n[1:]); d2 = np.array([-n2[1], n2[0]])
            pr = q @ d2; off = float(np.mean(q @ n2))
            L.append(dict(n=n2, d=d2, off=off, a=float(pr.min()), b=float(pr.max())))
        elif s['type'] == 'CYLINDRICAL':
            ax = b.tfd(s['z'])
            if abs(abs(ax[0]) - 1) > 1e-4: continue
            c = b.tf(s['o'][None])[0][1:]; r = s['r']
            ang = np.unwrap(np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0]))
            a0, a1 = float(ang.min()), float(ang.max())
            if a1 - a0 > 2 * math.pi - 0.05: continue
            A.append(dict(c=c, r=r, a0=a0, a1=a1, p0=c + r * np.array([math.cos(a0), math.sin(a0)]), p1=c + r * np.array([math.cos(a1), math.sin(a1)])))
    # merge collinear pieces
    M = []
    for l in sorted(L, key=lambda l: (round(l['n'][0], 3), round(l['n'][1], 3), round(l['off'], 2), l['a'])):
        m = M[-1] if M else None
        if m and np.allclose(m['n'], l['n'], atol=1e-3) and abs(m['off'] - l['off']) < 0.01 and l['a'] <= m['b'] + 0.01:
            m['b'] = max(m['b'], l['b'])
        else: M.append(dict(l))
    E = []
    for l in M:
        if l['b'] - l['a'] < 1.2 * t: continue
        p0 = l['n'] * l['off'] + l['d'] * l['a']; p1 = l['n'] * l['off'] + l['d'] * l['b']
        E.append(dict(k='line', p0=p0, p1=p1, pts=np.array([p0, p1]), n=l['n']))
    segs = []; used = set()
    def ldir(e): d = e['p1'] - e['p0']; return d / np.linalg.norm(d)
    for i in range(len(E)):
        if i in used: continue
        best = None
        for j in range(len(E)):
            if j == i or j in used: continue
            di, dj = ldir(E[i]), ldir(E[j])
            if abs(di[0] * dj[1] - di[1] * dj[0]) > 0.01: continue
            nrm = np.array([-di[1], di[0]]); dist = abs((E[j]['p0'] - E[i]['p0']) @ nrm)
            if abs(dist - t) > max(0.05, 0.03 * t): continue
            a_ = sorted([E[i]['p0'] @ di, E[i]['p1'] @ di]); c_ = sorted([E[j]['p0'] @ di, E[j]['p1'] @ di])
            ov = min(a_[1], c_[1]) - max(a_[0], c_[0])
            if ov > 0 and (best is None or ov > best[0]): best = (ov, j)
        if best: used |= {i, best[1]}; segs.append(dict(l=(i, best[1]), d=ldir(E[i])))
    if not segs: return None
    seg_of = {}
    for k, sg in enumerate(segs):
        for i in sg['l']: seg_of[i] = k
    def touching(p):
        out = []
        for i, e in enumerate(E):
            if i not in seg_of: continue
            if min(np.linalg.norm(e['p0'] - p), np.linalg.norm(e['p1'] - p)) < 0.05: out.append(i)
        return out
    bends = {}
    for ar in A:
        t0, t1 = touching(ar['p0']), touching(ar['p1'])
        if not t0 or not t1: continue
        i0, i1 = t0[0], t1[0]; a_, c_ = seg_of[i0], seg_of[i1]
        if a_ == c_: continue
        bends.setdefault(tuple(sorted((a_, c_))), []).append((ar, i0, i1))
    B = []
    for (a_, c_), arcs in bends.items():
        arcs = sorted(arcs, key=lambda x: x[0]['r'])
        ii, oo = arcs[0], arcs[-1]
        if len(arcs) == 1:                                  # partner arc not tangent to the flats (inconsistent model)
            cands = [ar for ar in A if ar is not oo[0] and np.linalg.norm(ar['c'] - oo[0]['c']) < oo[0]['r'] + t + 0.5 and abs(ar['r'] - oo[0]['r']) > 1e-3]
            if cands:
                ar = min(cands, key=lambda ar: abs(abs(ar['r'] - oo[0]['r']) - t) + np.linalg.norm(ar['c'] - oo[0]['c']))
                if ar['r'] < oo[0]['r']: ii = (ar, oo[1], oo[2]); arcs = [ii, oo]
                else: ii = oo; oo = (ar, oo[1], oo[2]); arcs = [ii, oo]
        ri, ro = ii[0]['r'], oo[0]['r']
        l1, l2 = E[oo[1]], E[oo[2]]
        P = _isect(l1['p0'], l1['p1'], l2['p0'], l2['p1'])
        u1 = segs[a_]['d']; u2 = segs[c_]['d']
        defl = math.degrees(math.acos(max(-1, min(1, abs(u1 @ u2)))))
        # deflection is the turn between the flats: use directions pointing away from the sharp
        e1 = _away(E[oo[1]], P); e2 = _away(E[oo[2]], P)
        incl = math.degrees(math.acos(max(-1, min(1, e1 @ e2))))
        B.append(dict(segs=(a_, c_), ri=ri, ro=ro, sharp=P, incl=incl, defl=180 - incl, outer_lines=(oo[1], oo[2]),
                      cin=ii[0]['c'], cout=oo[0]['c'], arc_in=ii[0], dirs=(e1, e2), ok=abs(ro - ri - t) < 0.05 if len(arcs) > 1 else False))
    deg = {k: [] for k in range(len(segs))}
    for j, bd in enumerate(B):
        a_, c_ = bd['segs']; deg[a_].append(j); deg[c_].append(j)
    starts = [k for k in deg if len(deg[k]) <= 1] or [0]
    order = []; seen = set(); cur = starts[0]
    while cur is not None and cur not in seen:
        seen.add(cur); order.append(cur); nxt = None
        for j in deg[cur]:
            o = [x for x in B[j]['segs'] if x != cur][0]
            if o not in seen: nxt = o
        cur = nxt
    out = []
    for k in order:
        sg = segs[k]; d = sg['d']; bj = deg[k]
        pts = [('sharp', B[j]['sharp'], j) for j in bj]
        cand = np.vstack([E[i]['pts'] for i in sg['l']])
        if len(bj) == 1:
            P0 = B[bj[0]]['sharp']; pr = (cand - P0) @ d; m = int(np.argmax(np.abs(pr)))
            ol = [i for i in sg['l'] if i in B[bj[0]]['outer_lines']]
            L0 = E[ol[0]] if ol else E[sg['l'][0]]
            q = P0 + d * pr[m]; nrm = np.array([-d[1], d[0]]); q = q - nrm * ((q - L0['p0']) @ nrm)
            pts.append(('free', q, None))
        elif not bj:
            pr = cand @ d; pts = [('free', cand[np.argmin(pr)], None), ('free', cand[np.argmax(pr)], None)]
        outer = None
        if bj:
            ol = [i for i in sg['l'] if i in B[bj[0]]['outer_lines']]
            if ol: outer = E[ol[0]]
        out.append(dict(seg=k, d=d, ends=pts[:2], lines=[E[i] for i in sg['l']], outer=outer))
    return dict(segs=out, bends=B, edges=E)

def _away(e, P):
    a, b = e['p0'], e['p1']
    far = a if np.linalg.norm(a - P) > np.linalg.norm(b - P) else b
    d = far - P; return d / (np.linalg.norm(d) or 1)

def _isect(a0, a1, b0, b1):
    d1 = a1 - a0; d2 = b1 - b0; A = np.array([d1, -d2]).T
    try: t = np.linalg.solve(A, b0 - a0)
    except np.linalg.LinAlgError: return (a1 + b0) / 2
    return a0 + d1 * t[0]

# ---------------------------------------------------------------- holes / slots / cut-outs on faces facing a view
def features(b, v_frame, to2):
    """features on planar faces whose outward normal points at the viewer (frame direction v_frame)"""
    out = []; seen = []
    fac = [f for f in b.F if f['surf']['type'] == 'PLANE' and b.tfd(f['surf']['n']) @ v_frame >= 0.999]
    for f in fac:
        if f.get('area') is None: f['area'] = b.plane_area(f)
    amax = max((f['area'] for f in fac), default=0)
    for f in b.F:
        if f['surf']['type'] != 'PLANE': continue
        n = b.tfd(f['surf']['n'])
        if n @ v_frame < 0.999: continue
        main = f['area'] >= 0.2 * amax
        outer = next((L for L in f['loops'] if L['outer']), None)
        for L in f['loops']:
            if L['outer']: continue
            E = [_e2(b, pts, info, to2) for pts, info, eid in L['edges']]
            eids = [eid for _, _, eid in L['edges']]
            ft = classify(E)
            if ft is None: continue
            c = ft['c']
            if any(np.linalg.norm(c - s) < 0.01 for s in seen): continue
            seen.append(c)
            if ft['k'] == 'hole':                             # countersink: the circle edge borders a cone
                for eid in eids:
                    for g in b.E[eid]['faces']:
                        if g == f['id']: continue
                        s = b.byid[g]['surf']
                        if s['type'] == 'CONICAL':
                            ft['csk'] = dict(D=ft['d'], ang=round(2 * math.degrees(s['semi'])))
                            d = _cone_inner(b, g, ft['d'])
                            if d >= ft['d'] - 1e-3:            # cone runs through the sheet: hole at the far face
                                d = round(ft['d'] - 2 * b.t * math.tan(s['semi']), 2); ft['csk']['knife'] = True
                            ft['d'] = d
            ft['face'] = f['id']; ft['edge_d'] = _edge_dist(b, f, outer, ft, to2)
            out.append(ft)
            if ft['k'] == 'cut' and main: out += _outline(b, f, L, to2)
        if outer is not None and main: out += _outline(b, f, outer, to2)
    # one entry per coordinate / radius / chamfer
    seen_k = set(); res = []
    for ft in out:
        if ft['k'] in ('kx', 'ky'):
            key = (ft['k'], round(ft['v'], 2))
            if key in seen_k: continue
            seen_k.add(key)
        res.append(ft)
    return res

def _outline(b, f, L, to2):
    """shape of a face boundary: coordinates of straight edges, arc extremes, oblique ends; R and chamfer callouts"""
    bend = set(getattr(b, 'bend_faces', []))
    E = []
    for pts, info, eid in L['edges']:
        e = _e2(b, pts, info, to2); others = [g for g in b.E[eid]['faces'] if g != f['id']]
        e['skip'] = any(g in bend for g in others) or b.edge_kind(eid) == 'tangent'
        E.append(e)
    out = []; n = len(E)
    def axis_line(e):
        d = e['p1'] - e['p0']; Lg = np.linalg.norm(d)
        if e['k'] != 'line' or Lg < 1e-6: return None
        if abs(d[0]) < 0.01 * Lg: return 'v'
        if abs(d[1]) < 0.01 * Lg: return 'h'
        return 'o'
    def end_pt(i, which):
        """line end, or the virtual sharp when that end runs into a fillet arc followed by another line"""
        e = E[i]; j = (i + 1) % n if which == 1 else (i - 1) % n; a = E[j]
        p = e['p1'] if which == 1 else e['p0']
        if a['k'] == 'arc' and not a['full']:
            k = (j + 1) % n if which == 1 else (j - 1) % n; l2 = E[k]
            if l2['k'] == 'line':
                d1 = e['p1'] - e['p0']; d2 = l2['p1'] - l2['p0']
                if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-6 * np.linalg.norm(d1) * np.linalg.norm(d2):
                    return _isect(e['p0'], e['p1'], l2['p0'], l2['p1'])
        return p
    for i, e in enumerate(E):
        if e['skip']: continue
        if e['k'] == 'line':
            a = axis_line(e)
            if a == 'v': out.append(dict(k='kx', v=float(e['p0'][0])))
            elif a == 'h': out.append(dict(k='ky', v=float(e['p0'][1])))
            elif a == 'o':
                pv, nx = E[(i - 1) % n], E[(i + 1) % n]
                d = np.abs(e['p1'] - e['p0'])
                small = np.linalg.norm(d) < 0.3 * max(np.ptp(np.vstack([q['pts'] for q in E]), axis=0).max(), 1)
                if small and axis_line(pv) in ('v', 'h') and axis_line(nx) in ('v', 'h') and axis_line(pv) != axis_line(nx):
                    txt = f'{_f(d[0])} × 45°' if abs(d[0] - d[1]) < 0.05 else f'{_f(d[0])} × {_f(d[1])}'
                    out.append(dict(k='cham', s=txt, p=(e['p0'] + e['p1']) / 2, nrm=_onrm(e, E)))
                    continue
                for w_, p in ((0, end_pt(i, 0)), (1, end_pt(i, 1))):
                    out.append(dict(k='kx', v=float(p[0]))); out.append(dict(k='ky', v=float(p[1])))
                    # angle against the straight edge on that side (through a fillet if there is one)
                    j = (i + 1) % n if w_ else (i - 1) % n
                    if E[j]['k'] == 'arc' and not E[j]['full']: j = (j + 1) % n if w_ else (j - 1) % n
                    o2 = E[j]
                    if o2['k'] == 'line' and axis_line(o2) in ('v', 'h') and not o2['skip']:
                        far1 = e['p0'] if w_ else e['p1']; d1 = far1 - p; d1 = d1 / np.linalg.norm(d1)
                        q0, q1 = o2['p0'], o2['p1']; far2 = q0 if np.linalg.norm(q0 - p) > np.linalg.norm(q1 - p) else q1
                        d2 = far2 - p; d2 = d2 / (np.linalg.norm(d2) or 1)
                        a = math.degrees(math.acos(max(-1, min(1, d1 @ d2))))
                        if 1 < a < 179: out.append(dict(k='ang', p=p, d1=d1, d2=d2, a=a))
        elif e['k'] == 'arc' and not e['full']:
            P = e['pts']; c = e['c']; r = e['r']
            sweep = abs(np.unwrap(np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0]))[-1] - np.unwrap(np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0]))[0])
            if sweep > math.radians(150):              # half-round end: its extreme is an edge of the shape
                for ax, kk in ((0, 'kx'), (1, 'ky')):
                    for j in (int(np.argmin(P[:, ax])), int(np.argmax(P[:, ax]))):
                        if 0 < j < len(P) - 1 and abs(P[j, ax] - P[0, ax]) > 0.05 and abs(P[j, ax] - P[-1, ax]) > 0.05:
                            out.append(dict(k=kk, v=float(P[j, ax])))
            m = P[len(P) // 2]
            out.append(dict(k='arc', r=round(r, 2), p=m, c=c))
        elif e['k'] == 'poly':
            P = e['pts']
            for p in (P[0], P[-1]):
                out.append(dict(k='kx', v=float(p[0]))); out.append(dict(k='ky', v=float(p[1])))
    return out

def _f(v):
    v = round(float(v), 2)
    return f'{v:.0f}' if abs(v - round(v)) < 0.005 else (f'{v:.1f}' if abs(v * 10 - round(v * 10)) < 0.05 else f'{v:.2f}')

def _onrm(e, E):
    d = e['p1'] - e['p0']; nrm = np.array([-d[1], d[0]]) / np.linalg.norm(d)
    cen = np.vstack([q['pts'] for q in E]).mean(0)
    return nrm if nrm @ ((e['p0'] + e['p1']) / 2 - cen) > 0 else -nrm

def _cone_inner(b, gid, D):
    best = D
    for e in b.E.values():
        if gid in e['faces']:
            for h in e['faces']:
                s = b.byid[h]['surf']
                if h != gid and s['type'] == 'CYLINDRICAL': best = min(best, 2 * s['r'])
    return round(best, 3)

def classify(E):
    arcs = [e for e in E if e['k'] == 'arc']; lines = [e for e in E if e['k'] == 'line']
    P = np.vstack([e['pts'] for e in E])
    if arcs and not lines and len(arcs) == len(E):
        c = arcs[0]['c']; r = arcs[0]['r']
        if all(np.linalg.norm(a['c'] - c) < 0.01 and abs(a['r'] - r) < 0.01 for a in arcs):
            return dict(k='hole', c=c, d=round(2 * r, 3))
    if len(arcs) == 2 and len(lines) == 2 and abs(arcs[0]['r'] - arcs[1]['r']) < 0.01:
        c1, c2 = arcs[0]['c'], arcs[1]['c']; r = arcs[0]['r']; d = c2 - c1; L = np.linalg.norm(d)
        if L > 0.01:
            return dict(k='slot', c=(c1 + c2) / 2, w=round(2 * r, 3), L=round(L + 2 * r, 3), dir=d / L, c1=c1, c2=c2)
    lo, hi = P.min(0), P.max(0)
    if len(lines) == 4 and len(E) == 4 and all(min(abs(np.ptp(e['pts'][:, 0])), abs(np.ptp(e['pts'][:, 1]))) < 0.01 for e in lines):
        return dict(k='rect', c=(lo + hi) / 2, lo=lo, hi=hi)
    return dict(k='cut', c=(lo + hi) / 2, lo=lo, hi=hi)

def _edge_dist(b, f, outer, ft, to2):
    if outer is None: return None
    best = None
    rad = ft.get('d', ft.get('w', 0)) / 2 if ft['k'] in ('hole', 'slot') else 0
    for pts, info, eid in outer['edges']:
        q = to2(b.tf(pts)); ls = LineString(q) if len(q) > 1 else None
        if ls is None: continue
        if ft['k'] == 'slot': dd = min(LineString([ft['c1'], ft['c2']]).distance(ls) - rad, 1e9)
        else: dd = ls.distance(Point(ft['c'])) - rad
        bend = any(g in getattr(b, 'bend_faces', []) for g in b.E[eid]['faces'] if g != f['id'])
        if best is None or dd < best[0]: best = (float(dd), bend)
    return best

def _snap(v):
    r = round(v * 10) / 10
    return r if abs(r - v) < 0.03 else round(v, 2)

def classify2(P):
    """flat-pattern loop given as points"""
    pg = Polygon(P).buffer(0); c = np.array(pg.centroid.coords[0])
    A = np.c_[2 * P, np.ones(len(P))]; sol = np.linalg.lstsq(A, (P ** 2).sum(1), rcond=None)[0]
    cc = sol[:2]; r = math.sqrt(max(sol[2] + cc @ cc, 0)); rr = np.linalg.norm(P - cc, axis=1)
    if len(P) > 8 and np.abs(rr - r).max() < max(0.08, 0.02 * r): return dict(k='hole', c=cc, d=round(2 * r, 2))
    mrr = pg.minimum_rotated_rectangle; q = np.array(mrr.exterior.coords)[:4]
    e1, e2 = np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[1])
    W, Lg = min(e1, e2), max(e1, e2)
    if Lg > W + 0.05 and abs(pg.area - ((Lg - W) * W + math.pi * W * W / 4)) < 0.01 * pg.area:
        return dict(k='slot', c=c, w=_snap(W), L=_snap(Lg))
    lo, hi = P.min(0), P.max(0)
    if abs(pg.area - W * Lg) < 0.005 * pg.area: return dict(k='rect', c=c, lo=lo, hi=hi, w=_snap(W), L=_snap(Lg))
    return dict(k='cut', c=c, lo=lo, hi=hi)

# ---------------------------------------------------------------- flat pattern with K-factor
def flat_pattern(M, sb, b, K=0.44):
    u = UR.unroll(M, sb, b.t)
    t = b.t; cyl = [f for f in b.F if f['surf']['type'] == 'CYLINDRICAL']
    bends = []
    for s0, s1, fids in sorted(u['bends']):
        f = b.byid[fids[0]]; rs = f['surf']['r']; ax = f['surf']['z']; o = f['surf']['o']
        best = None
        for g in cyl:
            if g['id'] in fids or abs(abs(g['surf']['z'] @ ax) - 1) > 1e-4: continue
            dv = g['surf']['o'] - o; dist = np.linalg.norm(dv - (dv @ ax) * ax)
            if dist > rs + t + 1: continue
            if abs(g['surf']['r'] - rs) < 1e-3: continue
            sc = abs(abs(g['surf']['r'] - rs) - t) + dist
            if best is None or sc < best[0]: best = (sc, g['surf']['r'])
        ro = best[1] if best else (rs - t if rs > t else rs + t)
        rin = min(rs, ro); outer = rs > ro
        th = (s1 - s0) / rs
        BA = th * (rin + K * t)
        if outer and abs(rs - (rin + t)) > 0.05:            # model's outer radius is not inner + t: correct the setback
            BA = max(0.1, BA - 2 * math.tan(th / 2) * (rin + t - rs))
        bends.append(dict(s0=s0, s1=s1, rs=rs, rin=rin, ang=math.degrees(th), BA=BA, up=outer, ok=abs(abs(ro - rs) - t) < 0.05))
    # compress each bend zone from the skin length to the neutral-line length
    def smap(s):
        out = s.copy()
        for bd in bends:
            L = bd['s1'] - bd['s0']; k = bd['BA'] / L
            inz = (s > bd['s0']) & (s < bd['s1']); above = s >= bd['s1']
            out = out - np.where(above, L - bd['BA'], 0) - np.where(inz, (s - bd['s0']) * (1 - k), 0)
        return out
    loops = [np.c_[L[:, 0], smap(L[:, 1])] for L in u['loops']]
    lines = []
    for bd in bends:
        sm = smap(np.array([(bd['s0'] + bd['s1']) / 2]))[0]; bd['y'] = float(sm)
    if sum(1 for bd in bends if not bd['up']) > sum(1 for bd in bends if bd['up']):      # look from the side where most bends rise
        loops = [np.c_[-L[:, 0], L[:, 1]] for L in loops]
        for bd in bends: bd['up'] = not bd['up']
    allp = np.vstack(loops); mn = allp.min(0); loops = [L - mn for L in loops]
    for bd in bends: bd['y'] -= mn[1]
    size = np.vstack(loops).max(0)
    snap = sorted({round(2 * f['surf']['r'], 3) for f in cyl if f['surf']['r'] < 60})
    feats = []
    for L in loops[1:]:
        ft = classify2(L)
        if ft['k'] == 'hole' and snap:
            d = min(snap, key=lambda x: abs(x - ft['d']))
            if abs(d - ft['d']) < 0.3: ft['d'] = d
        feats.append(ft)
    return dict(loops=loops, bends=bends, size=size, feats=feats, K=K, t=t)
