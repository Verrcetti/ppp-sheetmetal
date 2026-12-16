"""PPP.SheetMetal entry points (Pyodide worker or CPython)."""
import json, io, zipfile, math, datetime, traceback
import numpy as np
import stepread, geo, feat, sheets as SH, dxfw, tube

_S = {}

def _j(o): return json.dumps(o, ensure_ascii=False, separators=(',', ':'), default=_d)
def _d(o):
    if isinstance(o, np.generic): return o.item()
    if isinstance(o, np.ndarray): return o.tolist()
    return str(o)

def open_step(data, fname):
    try:
        text = bytes(data).decode('latin-1')
        if 'ISO-10303-21' not in text[:200]: return _j(dict(ok=False, error='ไม่ใช่ไฟล์ STEP'))
        M = stepread.Model(text); B = M.solids()
        if not B: return _j(dict(ok=False, error='ไม่พบชิ้นงาน (solid) ในไฟล์'))
        parts = SH.group_parts(M, B)
        bodies = []
        for p in parts: bodies.append(p.b)
        allb = [geo.Body(M, sb).setup() for sb in B] if len(B) > 1 else [parts[0].b]
        _S.clear(); _S.update(M=M, parts=parts, all=allb, name=fname.rsplit('.', 1)[0])
        return _j(dict(ok=True, name=_S['name'], bodies=len(B), parts=[dict(letter=p.letter, name=', '.join(dict.fromkeys(p.names)),
                   kind=p.kind, kind_txt=p.kind_txt, t=p.b.t, ext=np.round(p.b.ext, 2), count=p.count) for p in parts]))
    except Exception as e:
        return _j(dict(ok=False, error='อ่านไฟล์ไม่ได้: ' + str(e), tb=traceback.format_exc()[-800:]))

def build(opt_json):
    opt = json.loads(opt_json) if isinstance(opt_json, str) else dict(opt_json)
    K = float(opt.get('K', 0.44)); sets = max(1, int(opt.get('sets', 1)))
    import draw as _d0; _d0.Sheet.AUTO = opt.get('auto', 'basic')
    parts = _S['parts']; out = []; errs = []
    for p in parts:
        if getattr(p, '_K', None) != K: p.prep(K); p._K = K
    tparts = [p for p in parts if p.tk]
    if len(_S['all']) > 1 and len(tparts) < len(parts):
        try: out.append(SH.assembly_sheet(parts, _S['all'], opt, sets).d)
        except Exception as e: errs.append('ภาพรวมชุด: ' + str(e))
    if tparts:
        try:
            for d in tube.frame_sheets(tparts, _S['all'], opt, sets):
                d.update(cnt=1, t=None, letter='', parts=[p.letter for p in tparts]); out.append(d)
        except Exception as e: errs.append('โครงท่อ: ' + str(e)); traceback.print_exc()
    for p in parts:
        if p.tk: continue
        try:
            got = []
            if p.b.kind == 'bent':
                got.append(SH.formed_sheet(p, opt, sets).d)
                if p.flat is not None: got.append(SH.flat_sheet(p, opt, sets).d)
                else: errs.append(f'ชิ้น {p.letter}: คลี่ไม่ได้ ({p.flat_err})')
            elif p.b.kind == 'flat': got.append(SH.plate_sheet(p, opt, sets).d)
            else: got.append(SH.other_sheet(p, opt, sets).d)
            for g in got: g.update(cnt=p.count, t=p.b.t, letter=p.letter)
            out += got
        except Exception as e:
            errs.append(f'ชิ้น {p.letter}: ' + str(e)); traceback.print_exc()
    import draw as _dr
    for i, s in enumerate(out): s['no'] = f'{i + 1}/{len(out)}'; _dr.finish(s)
    return _j(dict(ok=True, sheets=out, errors=errs, job=opt.get('job') or _S['name']))

def dxf_zip():
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in _S['parts']:
            loops = None
            if p.flat is not None: loops = p.flat['loops']; bl = [(bd['y'], p.flat['size'][0]) for bd in p.flat['bends']]
            elif p.b.kind == 'flat':
                V = p.view('top'); f = max((f for f in p.b.F if f['surf']['type'] == 'PLANE'), key=lambda f: f.get('area') or 0)
                loops = []
                for L in f['loops']:
                    P = V.p2(p.b.tf(np.vstack([e[0] for e in L['edges']]))); loops.append(P)
                mn = np.vstack(loops).min(0); loops = [L - mn for L in loops]; bl = []
            if loops is None: continue
            d = dxfw.DXF(); d.layer('CUT', '#000000')
            for L in loops:
                ft = feat.classify2(L) if len(L) > 8 else None
                if ft and ft['k'] == 'hole' and L is not loops[0]: d.circle(ft['c'], ft['d'] / 2, 'CUT'); continue
                for a, b in zip(L[:-1], L[1:]): d.line(a, b, 'CUT')
            if bl:
                d.layer('BEND', '#FF0000')
                for y, w in bl: d.line((0, y), (w, y), 'BEND')
            nm = ''.join(c for c in (p.names[0] if p.names else '') if c.isalnum() or c in ' -_') or p.letter
            z.writestr(f"{_S['name']}_{p.letter}_{nm}_FLAT.dxf", d.text())
    return bio.getvalue()
