"""Build the drawing set for one STEP file: assembly sheet, formed + flat sheet per bent part, plate sheet, other."""
import math, numpy as np
import geo, feat
from draw import Sheet, PV, pick_scale, dim_view, fmt, tw, dfm, hole_text, groups, AREA, DT, LT, VT

GEN = 'ไม่ระบุพิกัด: ตัด ±0.2 · พับ ±0.5 · มุม ±1° · รู +0.1/−0'
DEBURR = 'ลบคมทุกขอบและทุกรู · ผิว/สี: ระบุตามงาน'

from draw import SCALES

def _scale(S_key, fit, opt):
    """user's scale for this sheet (if chosen) else the largest standard scale that fits"""
    auto = pick_scale(fit)
    want = (opt.get('scales') or {}).get(S_key)
    for sc, txt in SCALES:
        if txt == want: return sc, txt, auto[1]
    return auto[0], auto[1], auto[1]

class Part:
    def __init__(self, M, sb, b):
        self.M, self.sb, self.b = M, sb, b; self.views = {}; self.count = 1; self.names = [b.name] if b.name and b.name.upper() != 'NONE' else []
        self.letter = '?'; self.flat = None; self.tk = None; self.flat_err = None; self.prof = None; self.feats = {}
    def view(self, name):
        if name not in self.views: self.views[name] = geo.View([self.b], name, frame=(self.b.R, self.b.o))
        return self.views[name]
    def prep(self, K):
        b = self.b
        if b.kind == 'bent':
            try: self.prof = feat.profile(b)
            except Exception: self.prof = None
            try: self.flat = feat.flat_pattern(self.M, self.sb, b, K); self.flat_err = None
            except Exception as e: self.flat = None; self.flat_err = str(e)
        if b.kind in ('bent', 'flat'):
            for vn, v in (('top', (0, 0, 1.)), ('front', (0, -1., 0))):
                if b.kind == 'flat' and vn == 'front': continue
                V = self.view(vn); self.feats[vn] = feat.features(b, np.array(v), V.p2)
    @property
    def kind_txt(self):
        if self.tk: return {'tube': 'ท่อ', 'conn': 'ข้อต่อ'}[self.tk['k']]
        return {'bent': 'ชิ้นพับ', 'flat': 'แผ่นเรียบ', 'other': 'ชิ้นอื่น'}[self.b.kind]
    @property
    def kind(self): return self.tk['k'] if self.tk else self.b.kind
    def mat(self, opt):
        if opt.get('mat'): return opt['mat'] + (f' หนา {fmt(self.b.t)} มม.' if self.b.t and 'หนา' not in opt['mat'] else '')
        return f'เหล็กแผ่น หนา {fmt(self.b.t)} มม. (ระบุเกรด)' if self.b.t else 'ระบุวัสดุ'

def group_parts(M, bodies):
    parts = []
    for sb in bodies:
        b = geo.Body(M, sb).setup()
        sig = (b.kind, round(b.t or 0, 2), tuple(np.round(sorted(b.ext), 1)), len(b.F))
        for p in parts:
            if p.sig == sig:
                p.count += 1
                if b.name and b.name.upper() != 'NONE': p.names.append(b.name)
                break
        else:
            p = Part(M, sb, b); p.sig = sig; parts.append(p)
    import tube
    for p in parts:
        if p.b.kind == 'other': p.tk = tube.classify(p.b)
    L = [c for c in 'ADEFGHJKLMNPQRUVWXYZ']; i = 0
    tb = sorted([p for p in parts if p.tk and p.tk['k'] == 'tube'], key=lambda p: -p.tk['L'])
    for k, p in enumerate(tb): p.letter = f'T{k + 1}'
    for k, p in enumerate([p for p in parts if p.tk and p.tk['k'] == 'conn']): p.letter = f'C{k + 1}'
    for p in parts:
        if p.tk: continue
        p.letter = L[i % len(L)] + ('' if i < len(L) else str(i // len(L))); i += 1
    return parts

# ---------------------------------------------------------------- formed (after bending) sheet
def formed_sheet(p, opt, sets):
    b = p.b; t = b.t
    FV, TV, SV = p.view('front'), p.view('top'), p.view('side')
    X, Y, Z = b.ext
    yT = 24; xL = 22
    fit = lambda s: (xL + s * X + 32 + s * Y + 26 <= AREA[2]) and (yT + s * Z + 30 + s * Y + 26 <= AREA[3])
    sc, stxt, sauto = _scale(f'{p.letter}:formed', fit, opt)
    warn = dfm(b, p.feats.get('top', []) + p.feats.get('front', []), p.prof)
    notes = ['ระยะพับวัดถึงจุดตัดเสมือนของผิวนอก (virtual sharp)', GEN, DEBURR] + ['⚠ ' + w for w in warn]
    S = Sheet('formed', f'ชิ้น {p.letter} · ภาพหลังพับ', (', '.join(dict.fromkeys(p.names)) or p.letter)[:40], stxt, notes[:8], p.mat(opt), str(p.count * sets))
    S.d['warn'] = warn; S.d['t_'] = t; S.d.update(key=f'{p.letter}:formed', sauto=sauto)
    pf = PV(FV, xL, yT, sc); pt = PV(TV, xL, yT + pf.h + 30, sc)
    ps = PV(SV, xL + pf.w + 32, yT, sc)
    for v in (pf, pt, ps): v.draw(S, opt.get('hidden')); S.occ.rect(v.x, v.y, v.x + v.w, v.y + v.h)
    ff, ft = p.feats.get('front', []), p.feats.get('top', [])
    for f in ff:
        if f.get('csk'): f['csk']['side'] = 'ด้านหน้า'
    for f in ft:
        if f.get('csk'): f['csk']['side'] = 'ด้านบน'
    # front: X chain below (with the overall length), Z chain right only when there are features
    nfx = 2 if len(ff) else 1
    pf.label(S, 'ภาพด้านหน้า', 6 + 7 * nfx + 4)
    pt.label(S, 'ภาพด้านบน', 6 + 7 * (1 if ft else 0) + 5)
    nb = sum(1 for sg in (p.prof or {}).get('segs', []) if abs(sg['d'][0]) > 0.999)
    ps.label(S, 'ภาพด้านข้าง', 6 + 7 * max(1, nb) + 5)
    side_dims(S, ps, p.prof, t)
    _dims(S, pf, ff, 'below', 'right', xtotal=True, ychain=bool(ff), callout=(1, -1))
    _dims(S, pt, ft, 'below', 'right', xtotal=False, ychain=bool(ft), xchain=bool(ft), callout=(1, 1))
    # ISO (not to scale) in the space right of the top view
    x0 = ps.x - 4; y0 = max(pt.y - 4, ps.y + ps.h + 26); w = AREA[2] - x0 - 2; h = AREA[3] - y0 - 12
    _iso(S, p, x0, y0, w, h)
    return S

def _dims(S, pv, feats, xs, ys, xtotal=True, ychain=True, xchain=True, callout=(1, -1), ytotal=False):
    from draw import chains
    mode = S.d.get('auto', 'basic')
    if mode == 'none': return
    if mode == 'basic': feats = [f for f in feats if f['k'] not in ('kx', 'ky', 'ang', 'cham')]
    if not any(f['k'] in ('hole', 'slot', 'rect') for f in feats) and mode == 'basic':
        ychain = ychain and ytotal
    V = pv.V; lo, hi = V.lo + 2 * V.px, V.hi - 2 * V.px
    P = lambda a, b: pv.q((a, b))
    cx = chains(feats, 0, lo[0], hi[0], S.d.get('t_')) if xchain else [lo[0], hi[0]]
    cy = chains(feats, 1, lo[1], hi[1], S.d.get('t_')) if ychain else [lo[1], hi[1]]
    yb = pv.y + pv.h + 6; xr = pv.x + pv.w + 6
    xc = xchain and len(cx) > 2; yc = ychain and len(cy) > 2
    # overall sizes first (outer tier), then the chains find room for small numbers around them
    if xtotal: S.hdim(P(cx[0], lo[1]), P(cx[-1], lo[1]), yb + 7 * xc, fmt(cx[-1] - cx[0]))
    if ytotal: S.vdim(P(hi[0], cy[0]), P(hi[0], cy[-1]), xr + 8 * yc, fmt(cy[-1] - cy[0]))
    if xc:
        for a, c in zip(cx[:-1], cx[1:]): S.hdim(P(a, lo[1]), P(c, lo[1]), yb, fmt(c - a))
    if yc:
        for a, c in zip(cy[:-1], cy[1:]): S.vdim(P(hi[0], a), P(hi[0], c), xr, fmt(c - a))
    _angles(S, pv, feats)
    for f in feats:
        if f['k'] in ('hole', 'slot'):
            c = P(*f['c']); r = ((f.get('csk') or {}).get('D') or f.get('d') or f.get('w')) / 2 * pv.sc + 1.5
            if f['k'] == 'slot':
                dv = np.array([f['dir'][0], -f['dir'][1]]); e = f['L'] / 2 * pv.sc + 1.5; nv = np.array([-dv[1], dv[0]])
                S.cl(c - dv * e, c + dv * e); S.cl(c - nv * r, c + nv * r)
            else: S.cl(c - [r, 0], c + [r, 0]); S.cl(c - [0, r], c + [0, r])
    for grp in groups(feats):
        txt = hole_text(grp[0], len(grp))
        if not txt: continue
        f = max(grp, key=lambda q: (q['c'][1], q['c'][0])); c = P(*f['c'])
        rad = ((f.get('csk') or {}).get('D') or f.get('d') or f.get('w') or 0) / 2 * pv.sc
        S.leader(c + np.array([rad * 0.707, -rad * 0.707]), txt, prefer=callout)
    _shape_callouts(S, pv, feats)

def _angles(S, pv, feats):
    """angle of each oblique outline edge against the straight edge it meets (one arc per different angle)"""
    done = set(); k = 0
    for f in feats:
        if f['k'] != 'ang' or k >= 6: continue
        key = round(f['a'], 1)
        if key in done: continue
        done.add(key); k += 1
        C = pv.q(f['p']); d1 = np.array([f['d1'][0], -f['d1'][1]]); d2 = np.array([f['d2'][0], -f['d2'][1]])
        a = f['a']; S.angle(C, d1, d2, 8, f'{round(a)}°' if abs(a - round(a)) < 0.05 else f'{a:.1f}°')

def _shape_callouts(S, pv, feats):
    """R of every arc (grouped by size) and chamfers of the outline"""
    P = lambda q: pv.q(q)
    rg = {}
    for f in feats:
        if f['k'] == 'arc': rg.setdefault(f['r'], []).append(f)
    for r, L in sorted(rg.items()):
        f = L[0]; A = P(f['p']); o = np.asarray(f['p']) - np.asarray(f['c']); sx = 1 if o[0] >= 0 else -1; sy = -1 if o[1] >= 0 else 1
        S.leader(A, f'R{fmt(r)}' + (f' ×{len(L)}' if len(L) > 1 else ''), prefer=(sx, sy), rmin=5)
    cg = {}
    for f in feats:
        if f['k'] == 'cham': cg.setdefault(f['s'], []).append(f)
    for txt, L in cg.items():
        f = L[0]; A = P(f['p']); nv = f['nrm']
        S.leader(A, ('ลบมุม ' + txt) + (f' ×{len(L)}' if len(L) > 1 else ''), prefer=(1 if nv[0] >= 0 else -1, -1 if nv[1] >= 0 else 1), rmin=5)

def side_dims(S, ps, prof, t):
    if not prof or S.d.get('auto') == 'none':
        return
    lo = ps.V.lo; hi = ps.V.hi
    below = above = left = right = 0
    cen = np.mean([ps.q(e[1]) for s in prof['segs'] for e in s['ends']], axis=0)
    for s in prof['segs']:
        if len(s['ends']) < 2: continue
        A = ps.q(s['ends'][0][1]); B = ps.q(s['ends'][1][1]); d = s['d']
        L = abs((s['ends'][1][1] - s['ends'][0][1]) @ d)
        if L < 0.05: continue
        txt = fmt(L)
        on = s['outer']['n'] if s.get('outer') is not None and 'n' in s['outer'] else None
        mid = (A + B) / 2
        if abs(d[0]) > 0.999:                     # horizontal in the side view
            down = (on[1] < 0) if on is not None else (mid[1] > cen[1])
            if down: S.hdim(A, B, ps.y + ps.h + 6 + 7 * below, txt); below += 1
            else: S.hdim(A, B, ps.y - 6 - 7 * above, txt); above += 1
        elif abs(d[1]) > 0.999:
            rt = (on[0] > 0) if on is not None else (mid[0] > cen[0])
            if rt: S.vdim(A, B, ps.x + ps.w + 6 + 8 * right, txt); right += 1
            else: S.vdim(A, B, ps.x - 6 - 8 * left, txt); left += 1
        else:
            nv = np.array([-(B - A)[1], (B - A)[0]]); nv /= np.linalg.norm(nv)
            out = np.array([on[0], -on[1]]) if on is not None else (mid - cen)
            S.adim(A, B, 8 if nv @ out > 0 else -8, txt)
    for bd in prof['bends']:
        C = ps.q(bd['sharp']); d1 = np.array([bd['dirs'][0][0], -bd['dirs'][0][1]]); d2 = np.array([bd['dirs'][1][0], -bd['dirs'][1][1]])
        r = max(5.0, min(9.0, 0.3 * min(ps.w, ps.h)))
        a = bd['incl']; S.angle(C, d1, d2, r, (f'{round(a)}°' if abs(a - round(a)) < 0.3 else f'{a:.1f}°'))
    radii = sorted({round(bd['ri'], 2) for bd in prof['bends']})
    if prof['bends']:
        bd = prof['bends'][0]; ar = bd['arc_in']; am = (ar['a0'] + ar['a1']) / 2
        P2 = ar['c'] + ar['r'] * np.array([math.cos(am), math.sin(am)])
        txt = (f'R ใน {fmt(radii[0])} ทุกพับ' if len(prof['bends']) > 1 else f'R ใน {fmt(radii[0])}') if len(radii) == 1 else 'R ใน ' + ' / '.join(fmt(r) for r in radii)
        S.leader(ps.q(P2), [txt, f'หนา {fmt(t)}'], prefer=(1, -1), rmin=10)

def _iso(S, p, x0, y0, w, h, bodies=None, balloons=None):
    if w < 30 or h < 30: return None
    b = p.b if p else None
    if bodies is None: V = p.view('iso')
    else: V = geo.View([q.b for q in bodies], 'iso', frame=(bodies[0].b.R, bodies[0].b.o)) if False else None
    ext = V.hi - V.lo; sc = min(w / ext[0], h / ext[1])
    pv = PV(V, x0 + (w - ext[0] * sc) / 2, y0 + (h - ext[1] * sc) / 2, sc); pv.draw(S)
    S.tx(pv.x + pv.w / 2, pv.y + pv.h + 6, 'ภาพ ISO', VT, wt=600); S.tx(pv.x + pv.w / 2, pv.y + pv.h + 10, 'ไม่ตามมาตราส่วน', LT, c='#555')
    return pv

# ---------------------------------------------------------------- flat pattern sheet
def flat_sheet(p, opt, sets):
    fp = p.flat; t = p.b.t; K = fp['K']
    Wf, Hf = fp['size']
    fp['feats'].sort(key=lambda f: (round(float(f['c'][1]), 1), float(f['c'][0])))
    tags = _tags(fp['feats'], p)
    rows = []
    for f, tg in zip(fp['feats'], tags):
        typ = {'hole': 'ทะลุ', 'slot': 'ร่อง ทะลุ', 'rect': 'ช่อง ทะลุ', 'cut': 'ช่องเจาะ (DXF)'}[f['k']]
        size = {'hole': lambda: f"Ø{fmt(f['d'])}", 'slot': lambda: f"{fmt(f['L'])} × {fmt(f['w'])}", 'rect': lambda: f"{fmt(f['L'])} × {fmt(f['w'])}", 'cut': lambda: '—'}[f['k']]()
        if tg.startswith('K'): typ = f"CSK Ø{fmt(f['csk']['D'])}×{f['csk']['ang']}°"
        rows.append([tg, fmt(f['c'][0]), fmt(f['c'][1]), size, typ])
    rows.sort(key=lambda r: (r[0][0], int(r[0][1:]) if r[0][1:].isdigit() else 0))
    nb = len(fp['bends'])
    th = max((len(rows) + 1) * 5.2 if rows else 0, (nb + 1) * 5.2) + 8
    fitR = lambda s: (28 + s * Wf + 60 <= 205) and (22 + s * Hf + 24 <= AREA[3])
    fitB = lambda s: (30 + s * Wf + 48 <= AREA[2]) and (22 + s * Hf + 26 + th <= AREA[3])
    sR = pick_scale(fitR)[0]; sB = pick_scale(fitB)[0]
    below = sB > sR
    sc, stxt, sauto = _scale(f'{p.letter}:flat', fitB if below else fitR, opt)
    radii = sorted({round(bd['rin'], 2) for bd in fp['bends']})
    notes = ['ภาพคลี่ใช้อ้างอิง ยึดขนาดหลังพับเป็นหลัก · ช่างพับปรับระยะคลี่ตามเครื่องได้',
             f"คลี่จาก K = {K} · R ใน {' / '.join(fmt(r) for r in radii)} · หนา {fmt(t)}",
             'ตำแหน่งรูวัดจากมุมล่างซ้าย (0,0) ของแผ่นคลี่', 'ตัดเลเซอร์จากไฟล์ DXF ภาพคลี่']
    if any(not bd['ok'] for bd in fp['bends']): notes.append('⚠ รัศมีพับในโมเดลไม่สัมพันธ์ — ใช้ R ใน + ความหนาคำนวณ')
    S = Sheet('flat', f'ชิ้น {p.letter} · ภาพคลี่ + ตารางรู', (', '.join(dict.fromkeys(p.names)) or p.letter)[:40], stxt, notes, p.mat(opt), str(p.count * sets))
    S.d.update(key=f'{p.letter}:flat', sauto=sauto)
    ox = 30; oy = 22 + Hf * sc
    q = lambda x, y: np.array([ox + x * sc, oy - y * sc])
    i0 = len(S.items)
    for L in fp['loops']: S.pl(np.c_[ox + L[:, 0] * sc, oy - L[:, 1] * sc], 0.35)
    # labels for holes
    for f, tg in zip(fp['feats'], tags):
        c = q(*f['c'])
        if f['k'] == 'hole':
            r = f['d'] / 2 * sc + 1.6; S.cl(c - [r, 0], c + [r, 0]); S.cl(c - [0, r], c + [0, r])
            rr = f['d'] / 2 * sc
        else: rr = (f.get('L') or 4) / 2 * sc if f['k'] == 'slot' else 2
        S.tx(c[0] + rr + 1.0, c[1] - (f['w'] / 2 * sc if f['k'] == 'slot' else rr) - 0.5, tg, 2.6, 'start', 600)
    # bend lines
    for i, bd in enumerate(fp['bends']):
        y = q(0, bd['y'])[1]
        S.pl([(ox - 2, y), (ox + Wf * sc + 2, y)], 0.35, '#c1121f', '4 1.2 0.8 1.2', occ=False)
        S.occ.line([(ox, y), (ox + Wf * sc, y)], 0.2)
        d = 'ขึ้น (UP)' if bd['up'] else 'ลง (DOWN)'
        S.pl([(ox + Wf * sc + 3, y), (ox + Wf * sc + 9, y)], 0.2, '#c1121f')
        S.tx(ox + Wf * sc + 10, y + 1.1, f"B{i + 1} พับ{d} {round(180 - bd['ang']) if False else round(bd['ang'])}°", 3.0, 'start', 600, '#c1121f')
        S.tx(ox + Wf * sc + 10, y + 5.0, f"R ใน {fmt(bd['rin'])}", 2.8, 'start', 400, '#c1121f')
    S.add_view((ox, oy - Hf * sc, ox + Wf * sc, oy), i0)
    S.hdim(q(0, 0), q(Wf, 0), oy + 8, fmt(Wf), paren=True)
    ys = [0] + [bd['y'] for bd in sorted(fp['bends'], key=lambda b: b['y'])] + [Hf]
    if len(ys) > 2:
        for a, c in zip(ys[:-1], ys[1:]): S.vdim(q(0, a), q(0, c), ox - 6, fmt(c - a), paren=True)
    S.vdim(q(0, 0), q(0, Hf), ox - 6 - (8 if len(ys) > 2 else 0), fmt(Hf), paren=True)
    S.tx(ox + Wf * sc / 2, oy + 18, 'ภาพคลี่ — อ้างอิง · มองจากด้านในของมุมพับ', VT, wt=600)
    # tables: to the right, or under the flat when that gives a bigger scale
    if below: tx = 30; y = oy + 28
    else: tx = max(ox + Wf * sc + 40, 196); tx = min(tx, 206); y = 21
    if rows:
        S.tx(tx, y - 2.5, 'ตารางรู (วัดจาก 0,0 มุมล่างซ้าย)', 3.2, 'start', 600)
        maxr = max(1, int((AREA[3] - (8 if below else 40) - y) / 5.2) - 1)
        yb = S.table(tx, y, [['รู', 9], ['X', 13], ['Y', 13], ['ขนาด', 16], ['ชนิด', 26]], rows[:maxr]) + 8
        if len(rows) > maxr: S.d['warn'].append(f'รูมากเกินตาราง ({len(rows)} รู) — ดูตำแหน่งใน DXF')
        if below: tx = 30 + 77 + 10
        else: y = yb
    S.tx(tx, y - 2.5, 'ตารางพับ', 3.2, 'start', 600)
    S.table(tx, y, [['พับ', 9], ['ทิศ', 17], ['มุม', 10], ['R ใน', 10], ['Y (อ้างอิง)', 20]],
            [[f'B{i + 1}', 'ขึ้น (UP)' if bd['up'] else 'ลง (DOWN)', f"{round(bd['ang'])}°", fmt(bd['rin']), f"({fmt(bd['y'])})"] for i, bd in enumerate(fp['bends'])])
    return S

def _tags(feats, p):
    csk = [f for v in p.feats.values() for f in v if f.get('csk')]
    seq = {'hole': iter('ACDEFGHJLMN'), 'slot': iter('S'), 'rect': iter('P'), 'cut': iter('X')}
    gkey = {}; cnt = {}; out = []
    for f in feats:
        if f['k'] == 'hole' and any(abs(c['d'] - f['d']) < 0.05 for c in csk):
            f['csk'] = next(c['csk'] for c in csk if abs(c['d'] - f['d']) < 0.05); key = ('K', f['d']); letter = 'K'
        else:
            key = (f['k'], f.get('d'), f.get('w'), f.get('L'))
            if key not in gkey:
                try: gkey[key] = next(seq[f['k']])
                except StopIteration: gkey[key] = 'Z'
            letter = gkey[key]
        cnt[letter] = cnt.get(letter, 0) + 1; out.append(f'{letter}{cnt[letter]}')
    return out

# ---------------------------------------------------------------- flat plate / other parts
def plate_sheet(p, opt, sets):
    b = p.b; t = b.t; X, Y, Z = b.ext
    TV, SV = p.view('top'), p.view('front')
    fit = lambda s: (22 + s * X + 30 <= 200) and (24 + s * Y + 22 + max(s * t, 2) + 22 <= AREA[3])
    sc, stxt, sauto = _scale(f'{p.letter}:plate', fit, opt)
    ft = p.feats.get('top', [])
    warn = dfm(b, ft, None)
    S = Sheet('plate', f'ชิ้น {p.letter} · แผ่นเรียบ', (', '.join(dict.fromkeys(p.names)) or p.letter)[:40], stxt,
              [GEN, DEBURR, 'ตัดเลเซอร์จากไฟล์ DXF'] + ['⚠ ' + w for w in warn], p.mat(opt), str(p.count * sets))
    S.d['warn'] = warn; S.d.update(key=f'{p.letter}:plate', sauto=sauto)
    pt = PV(TV, 22, 24, sc); pt.draw(S, opt.get('hidden')); S.occ.rect(pt.x, pt.y, pt.x + pt.w, pt.y + pt.h)
    for f in ft:
        if f.get('csk'): f['csk']['side'] = 'ด้านบน'
    pt.label(S, 'ภาพด้านบน', 6 + 7 * (2 if len(ft) else 1) + 4)
    _dims(S, pt, ft, 'below', 'right', xtotal=True, ychain=True, callout=(1, -1), ytotal=True)
    V = pt.V; lo, hi = V.lo + 2 * V.px, V.hi - 2 * V.px
    ps = PV(SV, 22, pt.y + pt.h + 6 + 7 * 2 + 14, sc); ps.draw(S); ps.label(S, 'ภาพด้านหน้า', 10)
    S.leader(ps.q((V.lo[0] + (hi[0] - lo[0]) * 0.7, t / 2)), f'หนา {fmt(t)}', prefer=(1, 1), rmin=6)
    _iso(S, p, 205, 24, AREA[2] - 205, 110)
    return S

def other_sheet(p, opt, sets):
    b = p.b; X, Y, Z = b.ext
    FV, TV, SV = p.view('front'), p.view('top'), p.view('side')
    fit = lambda s: (22 + s * X + 26 + s * Y + 22 <= AREA[2]) and (24 + s * Z + 26 + s * Y + 22 <= AREA[3])
    sc, stxt, sauto = _scale(f'{p.letter}:other', fit, opt)
    S = Sheet('other', f'ชิ้น {p.letter} · {p.kind_txt}', (', '.join(dict.fromkeys(p.names)) or p.letter)[:40], stxt,
              ['ไม่ใช่ชิ้นแผ่นพับ — ใส่ขนาดรวมเท่านั้น ตรวจและเพิ่มรายละเอียดเอง', GEN], p.mat(opt), str(p.count * sets))
    S.d.update(key=f'{p.letter}:other', sauto=sauto)
    pf = PV(FV, 22, 24, sc); pt = PV(TV, 22, 24 + pf.h + 26, sc); ps = PV(SV, 22 + pf.w + 26, 24, sc)
    for v in (pf, pt, ps): v.draw(S, opt.get('hidden'))
    for pv, nm, ax in ((pf, 'ภาพด้านหน้า', 'xz'), (pt, 'ภาพด้านบน', 'xy'), (ps, 'ภาพด้านข้าง', 'yz')):
        lo, hi = pv.V.lo + 2 * pv.V.px, pv.V.hi - 2 * pv.V.px
        if pv is not pt or True:
            S.hdim(pv.q((lo[0], lo[1])), pv.q((hi[0], lo[1])), pv.y + pv.h + 6, fmt(hi[0] - lo[0]))
        if pv is not pt:
            S.vdim(pv.q((hi[0], lo[1])), pv.q((hi[0], hi[1])), pv.x + pv.w + 6, fmt(hi[1] - lo[1]))
        pv.label(S, nm, 14)
    _iso(S, p, ps.x, ps.y + ps.h + 24, AREA[2] - ps.x, AREA[3] - ps.y - ps.h - 36)
    return S

# ---------------------------------------------------------------- assembly
def assembly_sheet(parts, all_bodies, opt, sets):
    rows = []
    for p in parts:
        if p.tk:
            if p.tk['k'] == 'tube': size = f"Ø{fmt(p.tk['OD'])}×{fmt(p.tk['wall'])} ยาว {fmt(p.tk['L'])}"
            else:
                import tube as _t; size = ' '.join(_t.conn_txt(p.tk))
            rows.append([p.letter, (', '.join(dict.fromkeys(p.names)) or '—')[:18], p.kind_txt, '—', size, str(p.count * sets)]); continue
        size = (f"{fmt(p.flat['size'][0])} × {fmt(p.flat['size'][1])}" if p.flat is not None else
                (f"{fmt(p.b.ext[0])} × {fmt(p.b.ext[1])}" if p.b.kind == 'flat' else ' × '.join(f'{v:.0f}' for v in sorted(p.b.ext, reverse=True))))
        rows.append([p.letter, (', '.join(dict.fromkeys(p.names)) or '—')[:18], p.kind_txt, fmt(p.b.t) if p.b.t else '—', size, str(p.count * sets)])
    S = Sheet('asm', 'ภาพรวมชุด + รายการชิ้น', f'{len(all_bodies)} ชิ้น · {len(parts)} แบบ', '—',
              ['ขนาดคลี่ในตารางเป็นค่าอ้างอิง (K-factor ' + str(opt.get('K', 0.44)) + ')', 'รายละเอียดแต่ละชิ้นดูแผ่นถัดไป'], opt.get('mat') or 'ตามตารางรายการชิ้น', str(sets) + ' ชุด')
    world = (np.array([[1., 0, 0], [0, 0, -1.], [0, 1., 0]]), None)
    R = world[0]; allV = np.vstack([q.V for q in all_bodies]); o = (allV @ R.T).min(0)
    V = geo.View(all_bodies, 'iso', frame=(R, o))
    x0, y0, w, h = 14, 16, 165, 140
    ext = V.hi - V.lo; sc = min(w / ext[0], h / ext[1])
    pv = PV(V, x0 + (w - ext[0] * sc) / 2, y0 + (h - ext[1] * sc) / 2, sc); pv.draw(S)
    S.tx(pv.x + pv.w / 2, AREA[3] - 2, 'ภาพ ISO · ไม่ตามมาตราส่วน', VT, wt=600)
    taken = []
    for p in parts:
        bb = next((q for q in all_bodies if q.sid == p.b.sid), p.b)
        best = geo.anchor(V, bb, (R, o), taken, mind=12 / pv.sc); taken.append(best)
        A = pv.q(best); d = A - np.array([pv.x + pv.w / 2, pv.y + pv.h / 2]); d = d / (np.linalg.norm(d) or 1)
        for k in range(12):
            C = A + d * (10 + 3 * k)
            if S.occ.free(C[0] - 3.6, C[1] - 3.6, C[0] + 3.6, C[1] + 3.6): break
        S.balloon(A, C, p.letter)
    S.tx(186, 19, 'รายการชิ้น', 3.2, 'start', 600)
    S.table(186, 22, [['ชิ้น', 8], ['ชื่อ', 27], ['ชนิด', 15], ['หนา', 8], ['ขนาด / คลี่', 31], ['จำนวน', 11]], rows[:24])
    return S
