"""Sheets (A4 landscape, company drawing standard) as JSON items in paper mm. The app renders them as SVG
and lets the user drag any dimension / note. Text never sits on a line: an occupancy grid checks every text box."""
import math, numpy as np
import geo, feat

W, H = 297.0, 210.0
AREA = (11.0, 11.0, 286.0, 168.0)              # drawing area above the notes / title strip
DT, LT, VT = 3.0, 2.8, 3.5
SCALES = [(2, '2:1'), (1, '1:1'), (0.8, '1:1.25'), (0.5, '1:2'), (0.4, '1:2.5'), (0.2, '1:5'), (0.1, '1:10'), (0.05, '1:20'), (0.02, '1:50')]

def tw(s, size):
    return sum(0.62 if ord(c) < 0x0E00 else (0.0 if c in 'ัิีึืุูู่้๊๋็์ํ' else 0.6) for c in str(s)) * size

def fmt(v):
    v = round(float(v), 2)
    if abs(v - round(v)) < 0.005: return f'{v:.0f}'
    if abs(v * 10 - round(v * 10)) < 0.05: return f'{v:.1f}'
    return f'{v:.2f}'

class Occ:
    """occupancy grid (0.5 mm) of everything drawn, to place text in empty space"""
    R = 0.5
    def __init__(self):
        self.g = np.zeros((int(H / self.R) + 1, int(W / self.R) + 1), bool)
        self.t = np.zeros_like(self.g)                    # text boxes only (leaders may cross lines, never text)
    def _ij(self, x, y): return int(y / self.R), int(x / self.R)
    def line(self, P, pad=0.3):
        P = np.asarray(P, float)
        if len(P) == 1: P = np.vstack([P, P])
        for a, b in zip(P[:-1], P[1:]):
            n = max(1, int(np.linalg.norm(b - a) / 0.25))
            for t in np.linspace(0, 1, n + 1):
                x, y = a + (b - a) * t; self.rect(x - pad, y - pad, x + pad, y + pad)
    def rect(self, x0, y0, x1, y1, text=False):
        i0, j0 = self._ij(max(0, x0), max(0, y0)); i1, j1 = self._ij(min(W, x1), min(H, y1))
        self.g[i0:i1 + 1, j0:j1 + 1] = True
        if text: self.t[i0:i1 + 1, j0:j1 + 1] = True
    def free(self, x0, y0, x1, y1):
        if x0 < AREA[0] or y0 < AREA[1] or x1 > AREA[2] or y1 > AREA[3]: return False
        i0, j0 = self._ij(x0, y0); i1, j1 = self._ij(x1, y1)
        return not self.g[i0:i1 + 1, j0:j1 + 1].any()

def tbox(x, y, s, size, anchor):
    w = tw(s, size); x0 = x - w / 2 if anchor == 'middle' else (x - w if anchor == 'end' else x)
    return x0 - 0.4, y - size * 0.85, x0 + w + 0.4, y + size * 0.3

class Sheet:
    AUTO = 'basic'
    def __init__(self, kind, title, sub, scale_txt, notes, mat, qty='1'):
        self.d = dict(kind=kind, title=title, sub=sub, scale=scale_txt, notes=notes, mat=mat, qty=qty, items=[], warn=[], cnt=1, t=None, letter='', views=[], snaps=[])
        self.occ = Occ(); self.n = 0
        self.d['auto'] = Sheet.AUTO
    @property
    def items(self): return self.d['items']
    def id(self): self.n += 1; return self.n
    def pl(self, P, w=0.35, c='#111', dash=None, occ=True):
        P = np.asarray(P, float)
        if len(P) < 2: return
        self.items.append(dict(t='pl', p=np.round(P, 3).ravel().tolist(), w=w, c=c, d=dash))
        if occ: self.occ.line(P, 0.25)
    def add_view(self, box, i0, sc=None):
        """items from i0 on are the drawing of one view: the user can drag it with its dimensions"""
        k = len(self.d['views']); self.d['views'].append([round(v, 2) for v in box] + ([round(sc, 5)] if sc else []))
        for it in self.items[i0:]:
            if it['t'] == 'pl': it['v'] = k
    def tx(self, x, y, s, size=DT, anchor='middle', wt=400, c='#111', rot=0, occ=True):
        self.items.append(dict(t='tx', x=round(x, 3), y=round(y, 3), s=str(s), z=size, a=anchor, wt=wt, c=c, r=rot, id=self.id()))
        if occ and not rot: self.occ.rect(*tbox(x, y, s, size, anchor), text=True)
    # ---- dimensions (geometry only; the app draws arrows / extension lines the same way)
    def hdim(self, A, B, yl, s, paren=False):
        s = f'({s})' if paren else s
        lo, hi = sorted([A[0], B[0]]); w = tw(s, DT)
        tx = (lo + hi) / 2; ty = yl - 0.9
        if hi - lo < w + 0.8:                                # small: text beside the arrows
            for cand, dyy in ((hi + 3 + w / 2, 0), (lo - 3 - w / 2, 0), (hi + 7 + w, 0), (lo - 7 - w, 0)):
                if self.occ.free(*tbox(cand, ty + dyy, s, DT, 'middle')): tx = cand; ty += dyy; break
            else: tx = hi + 3 + w / 2
        self.items.append(dict(t='hd', A=_r(A), B=_r(B), y=round(yl, 3), s=s, tx=round(tx, 3), ty=round(ty, 3), id=self.id()))
        for p in (A, B): self.occ.line([(p[0], p[1]), (p[0], yl)], 0.2)
        self.occ.line([(lo - (4.5 if hi - lo < w + 2 else 0), yl), (hi + (4.5 if hi - lo < w + 2 else 0), yl)], 0.2)
        self.occ.rect(*tbox(tx, ty, s, DT, 'middle'), text=True)
    def vdim(self, A, B, xl, s, paren=False):
        s = f'({s})' if paren else s
        lo, hi = sorted([A[1], B[1]]); w = tw(s, DT)
        rot = hi - lo > w + 2
        it = dict(t='vd', A=_r(A), B=_r(B), x=round(xl, 3), s=s, id=self.id())
        if not rot:
            for tx_, ty_, an in ((xl - 1.2, (lo + hi) / 2 + 1.05, 'end'), (xl + 1.6, (lo + hi) / 2 + 1.05, 'start')):
                if self.occ.free(*tbox(tx_, ty_, s, DT, an)): break
            it.update(tx=round(tx_, 3), ty=round(ty_, 3), a=an)
        self.items.append(it)
        for p in (A, B): self.occ.line([(p[0], p[1]), (xl, p[1])], 0.2)
        self.occ.line([(xl, lo), (xl, hi)], 0.2)
        if rot: self.occ.rect(xl - 1.2 - DT, (lo + hi) / 2 - w / 2, xl - 0.2, (lo + hi) / 2 + w / 2, text=True)
        else: self.occ.rect(*tbox(it['tx'], it['ty'], s, DT, it['a']), text=True)
    def adim(self, A, B, off, s):
        A = np.asarray(A); B = np.asarray(B); d = (B - A) / np.linalg.norm(B - A); n = np.array([-d[1], d[0]])
        self.items.append(dict(t='ad', A=_r(A), B=_r(B), o=round(off, 3), s=s, id=self.id()))
        self.occ.line([A + n * off, B + n * off], 0.2); m = (A + B) / 2 + n * (off + np.sign(off) * 2)
        self.occ.rect(m[0] - 3, m[1] - 2, m[0] + 3, m[1] + 2, text=True)
    def angle(self, C, d1, d2, r, s):
        self.items.append(dict(t='an', C=_r(C), d1=_r(d1), d2=_r(d2), r=r, s=s, id=self.id()))
        bis = np.asarray(d1) + np.asarray(d2); bis = bis / (np.linalg.norm(bis) or 1); p = np.asarray(C) + bis * (r + 3.5)
        self.occ.rect(*tbox(p[0], p[1] + 1, s, DT, 'middle'), text=True)
    def leader(self, A, lines, prefer=(1, -1), rmin=6, rmax=60, size=LT):
        """leader from A to the nearest empty place; text sits above a horizontal shoulder.
        The text box must be empty; the leader line may cross drawing lines but never text."""
        lines = [lines] if isinstance(lines, str) else lines
        w = max(tw(s, size) for s in lines) + 1.5; h = len(lines) * (size + 1.0)
        A = np.asarray(A, float)
        dirs = [(prefer[0], prefer[1]), (-prefer[0], prefer[1]), (prefer[0], -prefer[1]), (-prefer[0], -prefer[1])]
        best = None
        for r in np.arange(rmin, rmax, 2.5):
            for k, (sx, sy) in enumerate(dirs):
                for ang in (45, 30, 60, 15, 75, 5):
                    a = math.radians(ang); Bp = A + np.array([sx * math.cos(a), sy * math.sin(a)]) * r
                    anchor = 'start' if sx > 0 else 'end'
                    x0 = Bp[0] if anchor == 'start' else Bp[0] - w
                    box = (x0 - 0.3, Bp[1] - h - 0.6, x0 + w + 0.3, Bp[1] + 0.6)
                    if not self.occ.free(*box): continue
                    seg = np.linspace(A, Bp, 40)[4:]
                    if any(self.occ.t[int(y / Occ.R), int(x / Occ.R)] for x, y in seg if 0 < x < W and 0 < y < H): continue
                    best = (Bp, anchor, box); break
                if best: break
            if best: break
        if best is None:
            Bp = A + np.array([8, -8]); best = (Bp, 'start', None)
        Bp, anchor, box = best
        self.items.append(dict(t='ld', A=_r(A), B=_r(Bp), s=lines, a=anchor, z=size, id=self.id()))
        if box: self.occ.rect(*box, text=True)
        self.occ.line([A, Bp], 0.15)
        return box is not None
    def balloon(self, P, C, s):
        self.items.append(dict(t='bl', P=_r(P), C=_r(C), s=s, id=self.id())); self.occ.rect(C[0] - 3.6, C[1] - 3.6, C[0] + 3.6, C[1] + 3.6)
    def table(self, x, y, cols, rows, rh=5.2):
        self.items.append(dict(t='tb', x=x, y=y, cols=cols, rows=rows, rh=rh, id=self.id()))
        self.occ.rect(x, y, x + sum(w for _, w in cols), y + rh * (len(rows) + 1))
        return y + rh * (len(rows) + 1)
    def cl(self, A, B): self.pl([A, B], 0.15, '#555', '6 1 1 1', occ=False)

def _r(p): return [round(float(p[0]), 3), round(float(p[1]), 3)]

# ---------------------------------------------------------------- placing a view on paper
class PV:
    def __init__(self, V, x, y, sc):
        self.V = V; self.x = x; self.y = y; self.sc = sc
        self.w = (V.hi[0] - V.lo[0]) * sc; self.h = (V.hi[1] - V.lo[1]) * sc
    def m(self, q):
        q = np.atleast_2d(q); return np.c_[self.x + (q[:, 0] - self.V.lo[0]) * self.sc, self.y + (self.V.hi[1] - q[:, 1]) * self.sc]
    def P(self, P3): return self.m(self.V.p2(np.atleast_2d(P3)))[0]
    def q(self, q2): return self.m(np.atleast_2d(q2))[0]
    def draw(self, S, hidden=False):
        i0 = len(S.items); self._draw(S, hidden); S.add_view((self.x, self.y, self.x + self.w, self.y + self.h), i0, self.sc)
        k = len(S.d['views']) - 1
        for s in getattr(self.V, 'snaps', []):
            if s['k'] == 'l': S.d['snaps'].append(dict(v=k, k='l', a=_r(self.q(s['a'])), b=_r(self.q(s['b']))))
            else: S.d['snaps'].append(dict(v=k, k='c', c=_r(self.q(s['c'])), r=round(s['r'] * self.sc, 3), R=round(s['r'], 3), full=s['full'],
                                           a=_r(self.q(s['a'])), b=_r(self.q(s['b'])), m=_r(self.q(s['m']))))
    def _draw(self, S, hidden=False):
        for p in self.V.vis: S.pl(self.m(geo.simplify(p, 0.02 / max(self.sc, 0.05))), 0.35)
        for p in self.V.thin: S.pl(self.m(geo.simplify(p, 0.02 / max(self.sc, 0.05))), 0.2, '#333')
        if hidden:
            for p in self.V.hid: S.pl(self.m(p), 0.18, '#777', '1.2 0.8', occ=False)
    def label(self, S, s, dy=7, sub=None):
        S.tx(self.x + self.w / 2, self.y + self.h + dy, s, VT, wt=600)
        if sub: S.tx(self.x + self.w / 2, self.y + self.h + dy + 4, sub, LT, c='#555')

def pick_scale(need):
    """need(sc) -> True if it fits; largest standard scale that fits"""
    for sc, txt in SCALES:
        if need(sc): return sc, txt
    return SCALES[-1]

# ---------------------------------------------------------------- dimensioning helpers
def chains(feats, ax, lo, hi, t=None):
    """positions along axis ax (0 = paper-x direction of the view, 1 = up) for a chain from edge to edge"""
    xs = [lo, hi]
    for f in feats:
        if f['k'] in ('hole', 'slot'): xs.append(float(f['c'][ax]))
        elif f['k'] == 'rect': xs += [float(f['lo'][ax]), float(f['hi'][ax])]
        elif f['k'] == ('kx', 'ky')[ax]: xs.append(float(f['v']))
    xs = [min(max(x, lo), hi) for x in xs]
    if t: xs = [x for x in xs if not (abs(x - lo - t) < 0.05 or abs(hi - x - t) < 0.05)]   # sheet thickness seen edge-on
    xs = sorted(xs); out = [xs[0]]
    for v in xs[1:]:
        if v - out[-1] > 0.3: out.append(v)
    if hi - out[-1] < 0.3 and len(out) > 1: out[-1] = hi
    return out

def hole_text(f, n):
    pre = f'{n}× ' if n > 1 else ''
    if f['k'] == 'hole':
        if f.get('csk'): return [f"{pre}Ø{fmt(f['d'])} ทะลุ", f"เคาเตอร์ซิงค์ Ø{fmt(f['csk']['D'])} × {f['csk']['ang']}° {f['csk'].get('side', '')}".strip()]
        return [f"{pre}Ø{fmt(f['d'])} ทะลุ"]
    if f['k'] == 'slot': return [f"{pre}ร่อง {fmt(f['L'])} × {fmt(f['w'])} ทะลุ", '(ปลายมนเต็ม)']
    if f['k'] == 'rect':
        w, h = f['hi'] - f['lo']; return [f"{pre}ช่อง {fmt(w)} × {fmt(h)} ทะลุ"]
    return None

def groups(feats):
    g = {}
    for f in feats:
        if f['k'] not in ('hole', 'slot', 'rect', 'cut'): continue
        key = (f['k'], f.get('d'), f.get('w'), f.get('L'), (f.get('csk') or {}).get('D'),
               tuple(np.round(f['hi'] - f['lo'], 2)) if f['k'] == 'rect' else None)
        if f['k'] == 'cut': key = ('cut', id(f))
        g.setdefault(key, []).append(f)
    return list(g.values())

def dim_view(S, pv, feats, place, total=(True, True), callout_pref=(1, -1)):
    """chain dimensions for one view. place = (x side: 'below'|'above', y side: 'right'|'left')"""
    V = pv.V; lo, hi = V.lo + 2 * V.px, V.hi - 2 * V.px
    xs = chains(feats, 0, lo[0], hi[0]); ys = chains(feats, 1, lo[1], hi[1])
    P = lambda a, b: pv.q((a, b))
    yb = (pv.y + pv.h + 6) if place[0] == 'below' else (pv.y - 6)
    step = 7 if place[0] == 'below' else -7
    edge_y = lo[1] if place[0] == 'below' else hi[1]
    tiers = 0
    if len(xs) > 2:
        for a, b in zip(xs[:-1], xs[1:]): S.hdim(P(a, edge_y), P(b, edge_y), yb, fmt(b - a))
        tiers = 1
    if total[0] or len(xs) <= 2:
        S.hdim(P(xs[0], edge_y), P(xs[-1], edge_y), yb + step * tiers, fmt(xs[-1] - xs[0])); tiers += 1
    xside = (pv.x + pv.w + 6) if place[1] == 'right' else (pv.x - 6)
    st = 8 if place[1] == 'right' else -8
    edge_x = hi[0] if place[1] == 'right' else lo[0]
    t2 = 0
    if len(ys) > 2:
        for a, b in zip(ys[:-1], ys[1:]): S.vdim(P(edge_x, a), P(edge_x, b), xside, fmt(b - a))
        t2 = 1
    if total[1] or len(ys) <= 2:
        S.vdim(P(edge_x, ys[0]), P(edge_x, ys[-1]), xside + st * t2, fmt(ys[-1] - ys[0])); t2 += 1
    # centre lines through hole rows / columns, then the callouts
    for f in feats:
        if f['k'] in ('hole', 'slot'):
            c = P(*f['c']); r = (f.get('d') or f.get('w')) / 2 * pv.sc + 1.5
            if f['k'] == 'slot':
                e = (f['L'] / 2) * pv.sc + 1.5; dx = np.array([f['dir'][0], -f['dir'][1]]) if 'dir' in f else np.array([1, 0])
                S.cl(c - dx * e, c + dx * e); nrm = np.array([-dx[1], dx[0]]); S.cl(c - nrm * r, c + nrm * r)
            else:
                S.cl(c - [r, 0], c + [r, 0]); S.cl(c - [0, r], c + [0, r])
    for grp in groups(feats):
        f = grp[0]; txt = hole_text(f, len(grp))
        if not txt: continue
        f = max(grp, key=lambda q: (q['c'][1], q['c'][0]))
        c = P(*f['c'])
        rad = ((f.get('csk') or {}).get('D') or f.get('d') or f.get('w') or 0) / 2 * pv.sc
        if f['k'] == 'slot': rad = f['w'] / 2 * pv.sc
        A = c + np.array([rad * 0.707, -rad * 0.707])
        S.leader(A, txt, prefer=callout_pref)
    return tiers, t2

def dfm(b, feats_all, prof):
    t = b.t; out = []
    for f in feats_all:
        ed = f.get('edge_d')
        if not ed or f['k'] not in ('hole', 'slot'): continue
        d, bend = ed
        R = min((bd['ri'] for bd in (prof or {}).get('bends', [])), default=t)
        need = 2.5 * t + R if bend else 2 * t
        if d < need - 0.01:
            what = 'ถึงแนวพับ' if bend else 'ถึงขอบ'
            out.append(f"รู/ร่อง {what} {fmt(d)} < {fmt(need)} มม.")
        if f.get('csk', {}).get('knife'): out.append(f"เคาเตอร์ซิงค์ Ø{fmt(f['csk']['D'])} ลึกเกินความหนา {fmt(t)} (ขอบคมมีด)")
    if prof:
        for bd in prof['bends']:
            if not bd['ok']: out.append(f"รัศมีพับในโมเดลไม่สัมพันธ์ (นอก R{fmt(bd['ro'])} ≠ ใน R{fmt(bd['ri'])} + {fmt(t)})"); break
        for bd in prof['bends']:
            if bd['ri'] < 0.9 * t: out.append(f"R ใน {fmt(bd['ri'])} < ความหนา {fmt(t)} (เสี่ยงร้าว)"); break
        for s in prof['segs']:
            e = s['ends']
            if len(e) == 2 and any(k == 'free' for k, _, _ in e):
                L = abs((e[1][1] - e[0][1]) @ s['d'])
                if L < 2 * t: out.append(f"ปีกพับสั้น {fmt(L)} < {fmt(2 * t)} มม.")
    return list(dict.fromkeys(out))


def finish(d):
    """attach every dimension / note to the nearest view (within 30 mm) so it moves with that view"""
    V = d.get('views') or []
    if not V: return d
    def dist(p, b):
        dx = max(b[0] - p[0], 0, p[0] - b[2]); dy = max(b[1] - p[1], 0, p[1] - b[3]); return math.hypot(dx, dy)
    for it in d['items']:
        if 'v' in it or it['t'] == 'tb': continue
        if it['t'] == 'pl':
            P = np.array(it['p']).reshape(-1, 2); c = P.mean(0); k = min(range(len(V)), key=lambda i: dist(c, V[i]))
            if dist(c, V[k]) <= 10: it['v'] = k
            continue
        p = {'hd': lambda: it['A'], 'vd': lambda: it['A'], 'ad': lambda: it['A'], 'an': lambda: it['C'], 'ld': lambda: it['A'],
             'bl': lambda: it['P'], 'tx': lambda: (it['x'], it['y'])}.get(it['t'])
        if not p: continue
        p = p(); k = min(range(len(V)), key=lambda i: dist(p, V[i])); 
        if dist(p, V[k]) <= 30: it['v'] = k
    return d
