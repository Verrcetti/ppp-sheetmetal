"""Tube frames: straight tubes (cut list) and sleeve connectors (arms, angles, node) + their sheets."""
import math, numpy as np
import geo
from draw import Sheet, PV, pick_scale, fmt, tw, AREA, DT, LT, VT

STOCK, KERF = 6000.0, 3.0
WORLD = np.array([[1., 0, 0], [0, 0, -1.], [0, 1., 0]])      # frame x = X, y = -Z, z = Y (SolidWorks Y up)

def _axes(b):
    """cylinder faces grouped by axis line -> [dict(d, p, radii, fids, P)]"""
    G = []
    for f in b.F:
        s = f['surf']
        if s['type'] != 'CYLINDRICAL': continue
        d = s['z'] / np.linalg.norm(s['z']); o = s['o']
        P = np.vstack([e[0] for L in f['loops'] for e in L['edges']])
        for g in G:
            if abs(abs(g['d'] @ d) - 1) < 1e-4:
                v = o - g['p']; dist = np.linalg.norm(v - (v @ g['d']) * g['d'])
                if dist < 0.05: g['radii'].add(round(s['r'], 3)); g['fids'].append(f['id']); g['P'].append(P); break
        else: G.append(dict(d=d, p=o, radii={round(s['r'], 3)}, fids=[f['id']], P=[P]))
    for g in G: g['P'] = np.vstack(g['P'])
    return G

def classify(b):
    """tube: one axis, two radii (outer/inner) · conn: 2+ axes meeting at a node · else None"""
    G = [g for g in _axes(b) if len(g['radii']) >= 1]
    if not G: return None
    if len(G) == 1:
        g = G[0]; r = sorted(g['radii'])
        if len(r) != 2: return None
        d = g['d']; t = (b.V - g['p']) @ d; L = float(t.max() - t.min())
        ends = []
        for f in b.F:                                  # end planes: cut angle against the axis
            if f['surf']['type'] == 'PLANE':
                ends.append(round(math.degrees(math.acos(min(1, abs(f['surf']['n'] @ d)))), 1))
        mid = g['p'] + d * ((t.max() + t.min()) / 2 - 0)
        p0 = g['p'] + d * t.min(); p1 = g['p'] + d * t.max()
        return dict(k='tube', OD=2 * r[1], ID=2 * r[0], wall=r[1] - r[0], L=L, ends=sorted(ends)[:2] or [0, 0], p0=p0, p1=p1, d=d)
    # connector: least-squares meeting point of the arm axes
    A = np.zeros((3, 3)); bb = np.zeros(3)
    for g in G:
        M = np.eye(3) - np.outer(g['d'], g['d']); A += M; bb += M @ g['p']
    try: node = np.linalg.solve(A, bb)
    except np.linalg.LinAlgError: return None
    miss = max(np.linalg.norm((node - g['p']) - ((node - g['p']) @ g['d']) * g['d']) for g in G)
    if miss > 0.5: return None
    arms = []
    for g in G:
        t = (g['P'] - node) @ g['d']; s = 1 if t.mean() > 0 else -1; d = g['d'] * s
        L = float(((g['P'] - node) @ d).max()); r = sorted(g['radii'])
        arms.append(dict(d=d, L=L, OD=2 * r[-1], ID=2 * r[0]))
    return dict(k='conn', node=node, arms=arms)

def _ang(a, b): return math.degrees(math.acos(max(-1, min(1, a @ b))))

def conn_sig(c):
    A = c['arms']; ang = sorted(round(_ang(a['d'], b['d'])) for i, a in enumerate(A) for b in A[i + 1:])
    return (len(A), tuple(ang), tuple(sorted(round(a['L'], 1) for a in A)), round(max(a['OD'] for a in A), 2))

def conn_txt(c):
    A = c['arms']; ang = sorted({round(_ang(a['d'], b['d'])) for i, a in enumerate(A) for b in A[i + 1:]})
    typ = 'ข้องอ 2 ทาง' if len(A) == 2 else f'{len(A)} ทาง'
    return typ, ' / '.join(f'{a}°' for a in ang)

def cut_plan(pieces):
    bars = []
    for L, tag in sorted(pieces, key=lambda x: -x[0]):
        for bar in bars:
            if bar['used'] + L + KERF <= STOCK: bar['p'].append((L, tag)); bar['used'] += L + KERF; break
        else: bars.append(dict(p=[(L, tag)], used=L + KERF))
    return bars

# ---------------------------------------------------------------- sheets
def frame_sheets(parts, allb, opt, sets):
    """parts: Part objects with .tk set; allb: every body (instances) for positions"""
    inst = [(b, classify(b)) for b in allb]
    tubes = [p for p in parts if p.tk and p.tk['k'] == 'tube']
    conns = [p for p in parts if p.tk and p.tk['k'] == 'conn']
    tubes.sort(key=lambda p: -p.tk['L']);
    for i, p in enumerate(tubes): p.letter = f'T{i + 1}'
    for i, p in enumerate(conns): p.letter = f'C{i + 1}'
    out = []
    OD = max((p.tk['OD'] for p in tubes), default=0); wall = max((p.tk['wall'] for p in tubes), default=0)
    msfx = f'ท่อกลม Ø{fmt(OD)} หนา {fmt(wall)}' if tubes else ''
    nodes = [c['node'] for b, c in inst if c and c['k'] == 'conn']
    o = (np.vstack([b.V for b in allb]) @ WORLD.T).min(0)
    F = lambda P: np.asarray(P) @ WORLD.T - o
    ext = np.ptp(np.vstack([b.V for b in allb]) @ WORLD.T, axis=0)
    # fit check: sleeve bore vs tube
    warn = []
    if tubes and conns:
        cid = min(a['ID'] for p in conns for a in p.tk['arms']); gap = cid - OD
        if gap > 0.5: warn.append(f'รูในข้อต่อ Ø{fmt(cid)} กับท่อ Ø{fmt(OD)} หลวม {fmt(gap)} → ยึดสกรู/รีเวท หรือเชื่อม')
        if gap < 0: warn.append(f'รูในข้อต่อ Ø{fmt(cid)} เล็กกว่าท่อ Ø{fmt(OD)} สวมไม่ได้')
    # ---- 1. assembly views with centre-line dimensions
    if nodes:
        NP = np.array([F(n) for n in nodes])
        Vf = geo.View(allb, 'front', frame=(WORLD, o)); Vs = geo.View(allb, 'side', frame=(WORLD, o))
        X, Y, Z = ext
        fit = lambda s: (24 + s * X + 30 + s * Y + 34 <= AREA[2]) and (26 + max(s * Z, s * Z) + 30 <= AREA[3])
        sc, stxt = pick_scale(fit)
        N0 = NP.min(0); N1 = NP.max(0)
        notes = [f'ขนาดวัดถึงแนวศูนย์กลางท่อ (จุดต่อ) · ขนาดนอกสุด {fmt(ext[0])} × {fmt(ext[2])} × {fmt(ext[1])}',
                 'ไม่ระบุพิกัด: ตัดท่อ ±0.5 · มุม ±1°', 'ลบคมปลายท่อ · ผิว/สี: ระบุตามงาน', 'ความยาวตัดและข้อต่อ ดูแผ่นถัดไป'] + ['⚠ ' + w for w in warn]
        S = Sheet('tubeasm', 'โครงท่อ · ภาพประกอบ', f'{fmt(N1[0] - N0[0])} × {fmt(N1[2] - N0[2])} × {fmt(N1[1] - N0[1])}', stxt, notes, msfx or 'ระบุวัสดุ', '1')
        S.d.update(kind='tubeasm', warn=warn, msfx=msfx)
        pf = PV(Vf, 30, 30, sc); pf.draw(S); ps = PV(Vs, 30 + pf.w + 34, 30, sc); ps.draw(S)
        pf.label(S, 'ภาพด้านหน้า', 22); ps.label(S, 'ภาพด้านข้าง', 22)
        _chain(S, pf, NP, 0, 2, below=True, right=False)
        _chain(S, ps, NP, 1, 2, below=False, right=True, total_below=True)
        # angles of oblique tubes in the views
        for pv, ia, ib in ((pf, 0, 2), (ps, 1, 2)):
            done = set()
            for b, c in inst:
                if not c or c['k'] != 'tube': continue
                d = WORLD @ c['d']; inpl = abs(d[ia]) + abs(d[ib]); other = 3 - ia - ib
                if abs(d[other]) > 0.05 or abs(d[ia]) < 0.05 or abs(d[ib]) < 0.05: continue
                a = round(math.degrees(math.atan2(abs(d[ib]), abs(d[ia]))), 1)
                if a in done: continue
                done.add(a)
                p0, p1 = F(c['p0']), F(c['p1'])
                lo, hi = (p0, p1) if p0[ib] < p1[ib] else (p1, p0)
                # lower node of this tube
                ln = NP[np.argmin(np.linalg.norm(NP - lo, axis=1))]
                C = pv.P(ln); U = pv.P(ln + (hi - lo) / np.linalg.norm(hi - lo) * 10) - C
                hd = np.array([np.sign(U[0]) or 1, 0.0])
                S.pl([C, C + hd * 16], 0.18, occ=False)
                S.angle(C, U / np.linalg.norm(U), hd, 11, f'({round(a)}°)')
        out.append(S.d)
    # ---- 2. ISO + cut list + connectors + cut plan
    notes = ['ท่อตัดตามความยาวในตาราง · ความยาวตัดวัดตามแนวแกนท่อ', f'แผนตัดเผื่อคลองเลื่อย {fmt(KERF)} มม. ต่อรอย จากท่อยาว {fmt(STOCK / 1000)} ม.',
             'ตรวจเช็คจำนวนก่อนประกอบ'] + (['ข้อต่อที่มุมต่างกัน ห้ามสลับ'] if len(conns) > 1 else [])
    S = Sheet('tubelist', 'โครงท่อ · รายการท่อและข้อต่อ', f'{len(allb)} ชิ้น', '—', notes, msfx or 'ระบุวัสดุ', '1')
    S.d.update(kind='tubelist', msfx=msfx)
    R = WORLD; V = geo.View(allb, 'iso', frame=(R, o))
    w, h = 132, 140; e2 = V.hi - V.lo; sc = min(w / e2[0], h / e2[1])
    pv = PV(V, 16 + (w - e2[0] * sc) / 2, 18 + (h - e2[1] * sc) / 2, sc); pv.draw(S)
    S.tx(16 + w / 2, AREA[3] - 2, 'ภาพ ISO · ไม่ตามมาตราส่วน', VT, wt=600)
    S.occ.rect(152, 12, AREA[2], AREA[3])
    for p in tubes + conns:
        b = next((b for b, c in inst if b.name == p.b.name and b.V.shape == p.b.V.shape), p.b)
        c = classify(b)
        P3 = F((c['p0'] + c['p1']) / 2) if c['k'] == 'tube' else F(c['node'])
        A = pv.P(P3); dv = A - np.array([pv.x + pv.w / 2, pv.y + pv.h / 2]); dv = dv / (np.linalg.norm(dv) or 1)
        Cc = None
        for k in range(14):
            for rot in (0, 25, -25, 50, -50, 80, -80, 120, -120, 180):
                r = math.radians(rot); d2 = np.array([dv[0] * math.cos(r) - dv[1] * math.sin(r), dv[0] * math.sin(r) + dv[1] * math.cos(r)])
                q = A + d2 * (9 + 3 * k)
                if S.occ.free(q[0] - 3.8, q[1] - 3.8, q[0] + 3.8, q[1] + 3.8): Cc = q; break
            if Cc is not None: break
        if Cc is None: Cc = A + np.array([6, -6])
        S.balloon(A, Cc, p.letter)
    tx = 156; y = 21
    if tubes:
        S.tx(tx, y - 2.5, f'รายการตัดท่อ ({msfx})', 3.2, 'start', 600)
        rows = []
        for p in tubes:
            e = p.tk['ends']; ct = 'ตรง 90°' if max(e) < 0.5 else ' / '.join('ตรง' if a < 0.5 else f'เฉียง {fmt(a)}°' for a in e)
            rows.append([p.letter, (', '.join(dict.fromkeys(p.names)) or '—')[:16], fmt(p.tk['L']), ct, str(p.count * sets)])
        y = S.table(tx, y, [['ป้าย', 10], ['ชื่อ', 34], ['ยาวตัด', 18], ['ปลาย', 32], ['จำนวน', 13]], rows) + 4
        tot = sum(p.tk['L'] * p.count * sets for p in tubes); n = sum(p.count * sets for p in tubes)
        S.tx(tx, y + 1.5, f'รวมความยาวท่อ {tot:,.1f} มม. ({n} ท่อน)', LT, 'start'); y += 9
    if conns:
        S.tx(tx, y + 1, 'ข้อต่อ', 3.2, 'start', 600)
        rows = []
        for p in conns:
            typ, ang = conn_txt(p.tk); a0 = p.tk['arms'][0]
            rows.append([p.letter, typ, ang, f"Ø{fmt(a0['OD'])}/Ø{fmt(a0['ID'])}", str(p.count * sets)])
        y = S.table(tx, y + 3.5, [['ป้าย', 10], ['ชนิด', 24], ['มุมแขน', 30], ['นอก/ใน', 30], ['จำนวน', 13]], rows) + 9
    if tubes:
        pieces = [(p.tk['L'], p.letter) for p in tubes for _ in range(p.count * sets)]
        bars = cut_plan(pieces)
        if y + 6 + 13 * min(len(bars), 6) < AREA[3]:
            S.tx(tx, y, f'แผนตัดจากท่อยาว {fmt(STOCK / 1000)} ม. · ใช้ {len(bars)} เส้น', 3.2, 'start', 600)
            bw = 104 / STOCK
            for k, bar in enumerate(bars[:6]):
                yy = y + 4 + k * 13; S.tx(tx, yy + 4.6, f'เส้น {k + 1}', 2.6, 'start')
                x0 = tx + 13
                S.items.append(dict(t='pl', p=[x0, yy, x0 + STOCK * bw, yy, x0 + STOCK * bw, yy + 6, x0, yy + 6, x0, yy], w=0.18, c='#111', d=None))
                xx = x0
                for L, tg in bar['p']:
                    w2 = L * bw
                    S.items.append(dict(t='pl', p=[xx, yy, xx + w2, yy, xx + w2, yy + 6, xx, yy + 6, xx, yy], w=0.25, c='#111', d=None))
                    if w2 > 5.5: S.tx(xx + w2 / 2, yy + 4.2, tg, 2.3, occ=False)
                    xx += w2 + KERF * bw
                S.tx(x0, yy + 9.3, f'ใช้ {bar["used"]:,.0f} · เหลือ {STOCK - bar["used"]:,.0f} มม.', 2.4, 'start', c='#555')
            if len(bars) > 6: S.tx(tx, y + 4 + 6 * 13 + 3, f'… อีก {len(bars) - 6} เส้น', 2.6, 'start')
    out.append(S.d)
    # ---- 3. connector details, 4 per sheet
    gaps = []
    if conns and tubes:
        NN = np.array([c['node'] for b, c in inst if c and c['k'] == 'conn'])
        for b, c in inst:
            if c and c['k'] == 'tube':
                for e in (c['p0'], c['p1']):
                    dd = np.linalg.norm(NN - e, axis=1); gaps.append(round(float(dd.min()), 1))
    gap = max(set(gaps), key=gaps.count) if gaps else None
    for k0 in range(0, len(conns), 4):
        grp = conns[k0:k0 + 4]
        arm = max(a['L'] for p in grp for a in p.tk['arms']); OD_c = max(a['OD'] for p in grp for a in p.tk['arms'])
        cell = 66
        ext = [_conn_ext(p) for p in grp]
        sc, stxt = pick_scale(lambda s: max(e[0] for e in ext) * s <= cell - 14 and max(e[1] for e in ext) * s <= 66)
        notes = ['แขนข้อต่อวัดจากจุดตัดแนวศูนย์กลาง (จุดต่อ)']
        if gap is not None: notes.append(f'ท่อสวมลึก {fmt(arm - gap)} · ปลายท่อห่างจุดต่อ {fmt(gap)}')
        notes += ['⚠ ' + w for w in warn] + ['ไม่ระบุพิกัด: ยาว ±0.5 · มุม ±1°']
        S = Sheet('tubeconn', 'โครงท่อ · ข้อต่อ ' + ', '.join(p.letter for p in grp), 'รายละเอียดข้อต่อ', stxt, notes,
                  f"ข้อต่อ Ø{fmt(OD_c)} (ระบุวัสดุ)", '1')
        S.d.update(kind='tubeconn', warn=warn if k0 == 0 else [], msfx=f'ข้อต่อ Ø{fmt(OD_c)}')
        for i, p in enumerate(grp):
            V = p._cv[0]; x, y, w, h = 16 + i * cell + 4, 24, cell - 8, 72
            pv = PV(V, 0, 0, sc); pv = PV(V, x + (w - pv.w) / 2, y + 6 + (h - 12 - pv.h) / 2, sc); pv.draw(S)
            S.occ.rect(pv.x, pv.y, pv.x + pv.w, pv.y + pv.h); p._pv = (pv, x, y, w, h)
        for i, p in enumerate(grp):
            _conn_view(S, p, *p._pv[1:], sc, sets)
        if gap is not None and tubes and k0 == 0:
            _joint(S, 30, 140, OD, OD - 2 * wall, OD_c, min(a['ID'] for a in grp[0].tk['arms']), arm, gap)
        out.append(S.d)
    return out

def _chain(S, pv, NP, ia, ib, below=True, right=True, total_below=False):
    def uniq(v):
        v = sorted(v); out = [v[0]]
        for x in v[1:]:
            if x - out[-1] > 0.5: out.append(x)
        return out
    xs = uniq(NP[:, ia]); zs = uniq(NP[:, ib])
    lo = NP.min(0); hi = NP.max(0)
    def P(a, b):
        p = np.zeros(3); p[ia] = a; p[ib] = b; other = 3 - ia - ib; p[other] = lo[other]; return pv.P(p)
    # horizontal chain
    yb = pv.y + pv.h + 7 if below else pv.y - 7
    ez = zs[0] if below else zs[-1]
    if len(xs) > 2:
        for a, b in zip(xs[:-1], xs[1:]): S.hdim(P(a, ez), P(b, ez), yb, fmt(b - a))
    if len(xs) <= 2 or total_below:
        y2 = (pv.y + pv.h + 7) if (total_below or below) else yb
        if below and len(xs) > 2: y2 = yb + 8
        S.hdim(P(xs[0], zs[0]), P(xs[-1], zs[0]), y2, fmt(xs[-1] - xs[0]))
    xr = pv.x + pv.w + 7 if right else pv.x - 7; st = 9 if right else -9
    ex = xs[-1] if right else xs[0]
    if len(zs) > 2:
        for a, b in zip(zs[:-1], zs[1:]): S.vdim(P(ex, a), P(ex, b), xr, fmt(b - a))
        S.vdim(P(ex, zs[0]), P(ex, zs[-1]), xr + st, fmt(zs[-1] - zs[0]))
    else: S.vdim(P(ex, zs[0]), P(ex, zs[-1]), xr, fmt(zs[-1] - zs[0]))

def _conn_frame(c):
    A = c['arms']; D = [a['d'] for a in A]
    # view normal: plane of the arms, or along the arm that is square to the others
    n = None
    if len(D) == 2:
        n = np.cross(D[0], D[1]); n = n / (np.linalg.norm(n) or 1)
    else:
        n0 = np.cross(D[0], D[1]); n0 = n0 / (np.linalg.norm(n0) or 1)
        if all(abs(d @ n0) < 0.05 for d in D): n = n0
        else:
            best = max(D, key=lambda a: min(np.linalg.norm(np.cross(a, d)) for d in D if d is not a)); n = best
    inpl = [a for a in A if abs(a['d'] @ n) < 0.1]
    up = inpl[0]['d'] if inpl else np.array([0, 1., 0])
    up = up - (up @ n) * n; up /= np.linalg.norm(up)
    return n, up, inpl

def _conn_ext(p):
    c = classify(p.b); n, up, inpl = _conn_frame(c)
    V = geo.View([p.b], (n, up), frame=(np.eye(3), np.zeros(3))); p._cv = (V, n, up, inpl, c)
    return V.hi - V.lo

def _conn_view(S, p, x, y, w, h, sc, sets):
    V, n, up, inpl, c = p._cv; node = c['node']; A = c['arms']
    pv = p._pv[0]
    typ, ang = conn_txt(c)
    S.tx(x + w / 2, y + h + 8, f'{p.letter} · {typ} ×{p.count * sets}', VT, wt=600)
    C = pv.P(node); cen = np.array([pv.x + pv.w / 2, pv.y + pv.h / 2])
    S.items.append(dict(t='pl', p=[C[0] - 0.8, C[1], C[0] + 0.8, C[1]], w=0.2, c='#555', d=None))
    S.items.append(dict(t='pl', p=[C[0], C[1] - 0.8, C[0], C[1] + 0.8], w=0.2, c='#555', d=None))
    dirs = []
    for a in inpl:
        E = pv.P(node + a['d'] * a['L']); S.cl(C, C + (E - C) * 1.12); u = E - C; dirs.append(u / np.linalg.norm(u))
        if abs(u[1]) < 0.05 * np.linalg.norm(u):
            yl = pv.y - 6 if C[1] - pv.y < pv.y + pv.h - C[1] else pv.y + pv.h + 6
            S.hdim(C, E, yl, fmt(a['L']))
        elif abs(u[0]) < 0.05 * np.linalg.norm(u):
            xl = pv.x - 6 if C[0] - pv.x > pv.x + pv.w - C[0] else pv.x + pv.w + 6
            S.vdim(C, E, xl, fmt(a['L']))
        else:
            nn = np.array([-u[1], u[0]]); s = 1 if nn @ ((C + E) / 2 - cen) > 0 else -1
            S.adim(C, E, 7 * s, fmt(a['L']))
    if len(dirs) >= 2:
        th = sorted((math.atan2(d[1], d[0]), d) for d in dirs)
        pairs = [(th[i][1], th[(i + 1) % len(th)][1], (th[(i + 1) % len(th)][0] - th[i][0]) % (2 * math.pi)) for i in range(len(th))]
        if len(pairs) > 2: pairs = [q for q in pairs if q[2] < math.pi + 1e-6]
        elif len(pairs) == 2: pairs = [min(pairs, key=lambda q: q[2])]
        for d1, d2, da in pairs:
            S.angle(C, d1, d2, 7, f'{round(_ang(np.array([d1[0], d1[1], 0.]), np.array([d2[0], d2[1], 0.])))}°')
    out_arm = [a for a in A if not any(a is q for q in inpl)]
    a0 = A[0]; lines = [f"Ø{fmt(a0['OD'])} · รูใน Ø{fmt(a0['ID'])}"]
    if out_arm:
        angs = sorted({round(_ang(out_arm[0]['d'], b['d'])) for b in inpl})
        lines.insert(0, 'แขนที่ ' + str(len(inpl) + 1) + ' ชี้เข้าหาภาพ' + (' (ตั้งฉาก)' if angs == [90] else ' (' + '/'.join(f'{q}°' for q in angs) + ')'))
    S.leader(C + np.array([a0['OD'] / 2 * sc * 0.7, a0['OD'] / 2 * sc * 0.7]), lines, prefer=(1, 1), rmin=8)

def _hatch(S, x0, x1, ya, yb, step=1.4):
    y0, y1 = min(ya, yb), max(ya, yb)
    S.items.append(dict(t='pl', p=[x0, y0, x1, y0, x1, y1, x0, y1, x0, y0], w=0.3, c='#111', d=None))
    k = x0 - (y1 - y0)
    while k < x1:
        a = (max(x0, k), y1 - (max(x0, k) - k)); b = (min(x1, k + (y1 - y0)), y1 - (min(x1, k + (y1 - y0)) - k))
        if b[0] > a[0]: S.items.append(dict(t='pl', p=[a[0], a[1], b[0], b[1]], w=0.15, c='#444', d=None))
        k += step

def _joint(S, jx, jy, OD, ID, COD, CID, arm, gap):
    sc = 1.0 if gap + 70 < 230 and COD < 40 else 0.5
    S.tx(jx, jy - COD / 2 * sc - 8, f'ภาพตัดการสวมท่อ ({"1:1" if sc == 1 else "1:2"})', VT, 'start', 600)
    tl = 70
    for sg in (-1, 1):
        _hatch(S, jx, jx + arm * sc, jy + sg * COD / 2 * sc, jy + sg * CID / 2 * sc)
        _hatch(S, jx + gap * sc, jx + (gap + tl + (arm - gap)) * sc, jy + sg * OD / 2 * sc, jy + sg * ID / 2 * sc)
    S.pl([(jx, jy - COD / 2 * sc - 2), (jx, jy + COD / 2 * sc + 2)], 0.18, '#555', '1.2 0.8', occ=False)
    S.cl((jx - 4, jy), (jx + (arm + tl) * sc + 6, jy))
    S.tx(jx + 1.2, jy - COD / 2 * sc - 2.8, 'จุดต่อ', 2.5, 'start', c='#555')
    yb = jy + COD / 2 * sc + 8
    S.hdim((jx, jy + COD / 2 * sc), (jx + gap * sc, jy + OD / 2 * sc), yb, fmt(gap))
    S.hdim((jx + gap * sc, jy + OD / 2 * sc), (jx + arm * sc, jy + COD / 2 * sc), yb, fmt(arm - gap))
    S.tx(jx + (gap + (arm - gap) / 2) * sc, yb + 4.6, 'สวมลึก', 2.5, c='#555')
    xe = jx + (arm + tl) * sc
    S.vdim((xe, jy - OD / 2 * sc), (xe, jy + OD / 2 * sc), xe + 8, f'Ø{fmt(OD)}')
    S.leader((jx + (arm + 30) * sc, jy - ID / 2 * sc - (OD - ID) / 4 * sc), f'ท่อ Ø{fmt(OD)} หนา {fmt((OD - ID) / 2)}', prefer=(1, -1), rmin=6)
    S.leader((jx + arm * 0.4 * sc, jy - CID / 2 * sc - (COD - CID) / 4 * sc), f'ปลอก Ø{fmt(COD)} · รูใน Ø{fmt(CID)}', prefer=(-1, -1), rmin=6)
