/* PPP.SheetMetal — draws one A4 sheet (JSON from the engine) as SVG, following the company drawing standard.
   Every dimension / note is a <g data-id> the user can drag; edits = {id: [dx, dy]} are applied here. */
(function (G) {
  const W = 297, H = 210, O = 5, I = 10, TBW = 122, TBH = 30, TBX = W - I - TBW, TBY = H - I - TBH;
  const INK = '#111', THIN = 0.18, FONT = "'Plex Thai', 'IBM Plex Sans Thai', sans-serif";
  let FS = 1, DT = 3.0;                                    /* text scale chosen in the app (frame text is not scaled) */
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const f3 = v => (+v).toFixed(3);
  function tw(s, z) { let w = 0; for (const c of String(s)) { const o = c.codePointAt(0); w += o < 0x0E00 ? 0.62 : ('ัิีึืุูู่้๊๋็์ํ'.includes(c) ? 0 : 0.6); } return w * z; }
  function path(P, w = 0.35, c = INK, d = null) {
    if (P.length < 4) return '';
    let s = 'M' + f3(P[0]) + ',' + f3(P[1]);
    for (let i = 2; i < P.length; i += 2) s += ' L' + f3(P[i]) + ',' + f3(P[i + 1]);
    return `<path d="${s}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"${d ? ` stroke-dasharray="${d}"` : ''}/>`;
  }
  const line = (a, b, w = THIN, c = INK, d = null) => path([a[0], a[1], b[0], b[1]], w, c, d);
  function text(x, y, s, z = DT, a = 'middle', wt = 400, c = INK, rot = 0, halo = true) {
    if (halo) z = z * FS;
    const tr = rot ? ` transform="rotate(${rot} ${f3(x)} ${f3(y)})"` : '';
    const hl = halo ? ' stroke="#fff" stroke-width="0.9" paint-order="stroke" stroke-linejoin="round"' : '';
    return `<text x="${f3(x)}" y="${f3(y)}" font-size="${z}" font-family="${FONT}" font-weight="${wt}" text-anchor="${a}" fill="${c}"${hl}${tr}>${esc(s)}</text>`;
  }
  function arrow(tip, d, z = 2.0) {
    const L = Math.hypot(d[0], d[1]) || 1, u = [d[0] / L, d[1] / L], n = [-u[1], u[0]];
    const a = [tip[0] - u[0] * z + n[0] * z * .3, tip[1] - u[1] * z + n[1] * z * .3], b = [tip[0] - u[0] * z - n[0] * z * .3, tip[1] - u[1] * z - n[1] * z * .3];
    return `<path d="M${f3(tip[0])},${f3(tip[1])} L${f3(a[0])},${f3(a[1])} L${f3(b[0])},${f3(b[1])} Z" fill="${INK}"/>`;
  }
  /* dragging a dimension moves its dimension line (extension lines follow); the number stays on the line */
  function hdim(it, dx, dy, tt) {
    const A = it.A, B = it.B, yl = it.y + dy; let o = '';
    for (const p of [A, B]) { const s = yl > p[1] ? 1 : -1; o += line([p[0], p[1] + s * .8], [p[0], yl + s * 1.5]); }
    const lo = Math.min(A[0], B[0]), hi = Math.max(A[0], B[0]), w = tw(it.s, DT * FS), fit = hi - lo > w + 0.8;
    if (fit) o += line([lo, yl], [hi, yl]) + arrow([lo, yl], [-1, 0]) + arrow([hi, yl], [1, 0]);
    else o += line([lo - 4.5, yl], [hi + 4.5, yl]) + arrow([lo, yl], [1, 0]) + arrow([hi, yl], [-1, 0]);
    let tx = (lo + hi) / 2;
    if (!fit) tx = (it.tx != null && Math.abs(it.tx - (lo + hi) / 2) > 0.5) ? it.tx : hi + 3 + w / 2;
    tx += (tt || [0, 0])[0];
    const xa = Math.min(lo, tx - w / 2 - 0.5), xb = Math.max(hi, tx + w / 2 + 0.5);
    if (xa < lo - 0.1 && fit) o += line([xa, yl], [lo, yl]);           /* number slid outside: extend the line under it */
    if (xb > hi + 0.1 && fit) o += line([hi, yl], [xb, yl]);
    return o + text(tx, yl - .9, it.s);
  }
  function vdim(it, dx, dy, tt) {
    const A = it.A, B = it.B, xl = it.x + dx; let o = '';
    for (const p of [A, B]) { const s = xl > p[0] ? 1 : -1; o += line([p[0] + s * .8, p[1]], [xl + s * 1.5, p[1]]); }
    const lo = Math.min(A[1], B[1]), hi = Math.max(A[1], B[1]), w = tw(it.s, DT * FS);
    if (hi - lo > 6.5) o += line([xl, lo], [xl, hi]) + arrow([xl, lo], [0, -1]) + arrow([xl, hi], [0, 1]);
    else o += line([xl, lo - 4.5], [xl, hi + 4.5]) + arrow([xl, lo], [0, 1]) + arrow([xl, hi], [0, -1]);
    const sy = (tt || [0, 0])[1];
    if (hi - lo > w + 2) {
      const cy = (lo + hi) / 2 + sy, ya = Math.min(lo, cy - w / 2 - 0.5), yb = Math.max(hi, cy + w / 2 + 0.5);
      if (ya < lo - 0.1) o += line([xl, ya], [xl, lo]); if (yb > hi + 0.1) o += line([xl, hi], [xl, yb]);
      o += text(xl - .9, cy, it.s, DT, 'middle', 400, INK, -90);
    } else { const right = it.a === 'start'; o += text(right ? xl + 1.6 : xl - 1.2, (lo + hi) / 2 + 1.05 + sy, it.s, DT, right ? 'start' : 'end'); }
    return o;
  }
  function adim(it, dx, dy, tt) {
    const A = it.A, B = it.B, L = Math.hypot(B[0] - A[0], B[1] - A[1]), d = [(B[0] - A[0]) / L, (B[1] - A[1]) / L], n = [-d[1], d[0]];
    const off = it.o + dx * n[0] + dy * n[1], s = Math.sign(off) || 1;
    const a = [A[0] + n[0] * off, A[1] + n[1] * off], b = [B[0] + n[0] * off, B[1] + n[1] * off];
    let o = line([A[0] + n[0] * .8 * s, A[1] + n[1] * .8 * s], [a[0] + n[0] * 1.5 * s, a[1] + n[1] * 1.5 * s]) +
      line([B[0] + n[0] * .8 * s, B[1] + n[1] * .8 * s], [b[0] + n[0] * 1.5 * s, b[1] + n[1] * 1.5 * s]) + line(a, b) + arrow(a, [-d[0], -d[1]]) + arrow(b, d);
    let ang = Math.atan2(d[1], d[0]) * 180 / Math.PI; if (ang > 90) ang -= 180; if (ang < -90) ang += 180;
    const sl = tt ? tt[0] * d[0] + tt[1] * d[1] : 0;
    const m = [(a[0] + b[0]) / 2 + d[0] * sl + n[0] * s * (s > 0 ? 2.6 : 1), (a[1] + b[1]) / 2 + d[1] * sl + n[1] * s * (s > 0 ? 2.6 : 1)];
    return o + text(m[0], m[1], it.s, DT, 'middle', 400, INK, ang);
  }
  function angle(it, dx, dy) {
    const C = it.C; let a1 = Math.atan2(it.d1[1], it.d1[0]), a2 = Math.atan2(it.d2[1], it.d2[0]);
    const bx = it.d1[0] + it.d2[0], by = it.d1[1] + it.d2[1], bl = Math.hypot(bx, by) || 1;
    const r = Math.max(2, it.r + (dx * bx + dy * by) / bl); dx = 0; dy = 0;
    let da = ((a2 - a1) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI); if (da > Math.PI) { [a1, a2] = [a2, a1]; da = 2 * Math.PI - da; }
    const P = []; for (let i = 0; i <= 40; i++) { const t = a1 + da * i / 40; P.push(C[0] + r * Math.cos(t), C[1] + r * Math.sin(t)); }
    const am = a1 + da / 2, n = P.length;
    return path(P, THIN) + arrow([P[0], P[1]], [P[0] - P[2], P[1] - P[3]], 1.6) + arrow([P[n - 2], P[n - 1]], [P[n - 2] - P[n - 4], P[n - 1] - P[n - 3]], 1.6) +
      text(C[0] + (r + 3.5) * Math.cos(am) + dx, C[1] + (r + 3.5) * Math.sin(am) + 1 + dy, it.s);
  }
  function leader(it, dx, dy) {
    const A = it.A, B = [it.B[0] + dx, it.B[1] + dy], z = it.z || 2.8, lines = it.s;
    const L = Math.max(...lines.map(s => tw(s, z * FS))) + 1.5, sh = it.a === 'start' ? L : -L;
    let o = path([A[0], A[1], B[0], B[1], B[0] + sh, B[1]], THIN) + arrow(A, [A[0] - B[0], A[1] - B[1]], 1.7);
    const x0 = B[0] + (it.a === 'start' ? .6 : -.6);
    lines.slice().reverse().forEach((s, i) => { o += text(x0, B[1] - .9 - i * (z * FS + 1), s, z, it.a); });
    return o;
  }
  function balloon(it, dx, dy) {
    const P = it.P, C = [it.C[0] + dx, it.C[1] + dy], L = Math.hypot(P[0] - C[0], P[1] - C[1]) || 1, d = [(P[0] - C[0]) / L, (P[1] - C[1]) / L];
    return line([C[0] + d[0] * 3.4, C[1] + d[1] * 3.4], P, THIN) + `<circle cx="${f3(P[0])}" cy="${f3(P[1])}" r="0.6" fill="${INK}"/>` +
      `<circle cx="${f3(C[0])}" cy="${f3(C[1])}" r="3.4" fill="#fff" stroke="${INK}" stroke-width="0.3"/>` + text(C[0], C[1] + 1.05, it.s, 2.9, 'middle', 600, INK, 0, false);
  }
  function table(it, dx, dy) {
    const x = it.x + dx, y = it.y + dy, rh = it.rh; let o = '', xx = x;
    for (const [h, w] of it.cols) { o += `<rect x="${f3(xx)}" y="${f3(y)}" width="${w}" height="${rh}" fill="#eee" stroke="${INK}" stroke-width="${THIN}"/>` + text(xx + w / 2, y + rh - 1.5, h, 2.6, 'middle', 500, INK, 0, false); xx += w; }
    it.rows.forEach((r, j) => { xx = x; it.cols.forEach(([h, w], k) => { o += `<rect x="${f3(xx)}" y="${f3(y + rh * (j + 1))}" width="${w}" height="${rh}" fill="#fff" stroke="${INK}" stroke-width="${THIN}"/>` + text(xx + w / 2, y + rh * (j + 2) - 1.5, r[k], 2.7, 'middle', 400, INK, 0, false); xx += w; }); });
    return o;
  }
  function frame(sh, meta) {
    let o = `<rect x="${O}" y="${O}" width="${W - 2 * O}" height="${H - 2 * O}" fill="none" stroke="${INK}" stroke-width="0.3"/>` +
      `<rect x="${I}" y="${I}" width="${W - 2 * I}" height="${H - 2 * I}" fill="none" stroke="${INK}" stroke-width="0.6"/>`;
    const nc = 6, nr = 4, cw = (W - 2 * I) / nc, rh = (H - 2 * I) / nr;
    for (let k = 0; k < nc; k++) { const x0 = I + k * cw; for (const [ya, yb, yt] of [[O, I, (O + I) / 2 + 1.3], [H - I, H - O, H - (O + I) / 2 + 1.3]]) { if (k) o += line([x0, ya], [x0, yb], .3); o += text(x0 + cw / 2, yt, nc - k, 3.4, 'middle', 500, INK, 0, false); } }
    for (let k = 0; k < nr; k++) { const y0 = I + k * rh; for (const [xa, xb, xt] of [[O, I, (O + I) / 2], [W - I, W - O, W - (O + I) / 2]]) { if (k) o += line([xa, y0], [xb, y0], .3); o += text(xt, y0 + rh / 2 + 1.2, 'DCBA'[k], 3.4, 'middle', 500, INK, 0, false); } }
    const x = TBX, y = TBY;
    o += `<rect x="${x}" y="${y}" width="${TBW}" height="${TBH}" fill="#fff" stroke="${INK}" stroke-width="0.5"/>` +
      line([x, y + 11], [x + TBW, y + 11]) + line([x, y + 20.5], [x + TBW, y + 20.5]) + line([x + 74, y + 11], [x + 74, y + TBH]) + line([x + 98, y + 11], [x + 98, y + TBH]);
    o += text(x + 2.5, y + 4.8, 'พิพัฒนพงศ์การช่าง', 3.6, 'start', 600, INK, 0, false) + text(x + 2.5, y + 9.3, sh.title, 2.9, 'start', 500, INK, 0, false) +
      text(x + TBW - 2.5, y + 4.8, 'งาน ' + (meta.job || ''), 2.9, 'end', 500, INK, 0, false) + text(x + TBW - 2.5, y + 9.3, sh.sub || '', 2.5, 'end', 400, '#333', 0, false);
    const cell = (cx, cy, k, v) => `<text x="${f3(cx)}" y="${f3(cy)}" font-size="2.6" font-family="${FONT}"><tspan fill="#666" font-size="2.2">${esc(k)}</tspan> ${esc(v)}</text>`;
    const mat = String(sh.mat || ''), mz = tw(mat, 2.6) > 62 ? 2.1 : 2.6;
    o += `<text x="${x + 2}" y="${y + 16.8}" font-size="${mz}" font-family="${FONT}"><tspan fill="#666" font-size="2.2">วัสดุ</tspan> ${esc(mat)}</text>` +
      cell(x + 2, y + 26.3, 'จำนวน', sh.qty) + cell(x + 76, y + 16.8, 'มาตราส่วน', sh.scale) + cell(x + 76, y + 26.3, 'หน่วย', 'มม.') +
      cell(x + 100, y + 16.8, 'แผ่น', sh.no || '') + cell(x + 100, y + 26.3, 'วันที่', meta.date || '');
    const notes = sh.notes || [];
    if (notes.length) {
      const bw = TBX - I - 3;
      o += `<rect x="${I}" y="${TBY}" width="${bw}" height="${TBH}" fill="#fff" stroke="${INK}" stroke-width="0.35"/>` + text(I + 2.5, TBY + 4.6, 'หมายเหตุ', 3.0, 'start', 600, INK, 0, false);
      const two = notes.length > 5, half = Math.ceil(notes.length / 2);
      notes.forEach((n, i) => {
        const c2 = two && i >= half, cx = I + 2.5 + (c2 ? bw / 2 : 0), ri = c2 ? i - half : i;
        const z = two ? 2.4 : 2.8, warn = n.startsWith('⚠');
        o += text(cx, TBY + 9.6 + ri * (two ? 4.0 : 4.6), `${i + 1}. ${n}`, z, 'start', warn ? 500 : 400, warn ? '#c1121f' : INK, 0, false);
      });
    }
    return o;
  }
  function renderSheet(sh, meta, edits) {
    edits = edits || {}; FS = (meta && meta.fs) || 1; const sel = meta && meta.sel != null ? String(meta.sel) : null;
    let o = `<svg xmlns="http://www.w3.org/2000/svg" class="sheet" width="${W}mm" height="${H}mm" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" fill="#fff"/>`;
    const one = it => {
      if (it.t === 'pl') return path(it.p, it.w, it.c, it.d);
      const [dx, dy] = edits[it.id] || [0, 0];
      if (it.t === 'tx') { const t = text(it.x + dx, it.y + dy, it.s, it.z, it.a, it.wt, it.c, it.r); return it.id ? `<g class="ann" data-id="${it.id}">${t}</g>` : t; }
      const fn = { hd: hdim, vd: vdim, ad: adim, an: angle, ld: leader, bl: balloon, tb: table }[it.t];
      const tt = edits[it.id + ':t'] || [0, 0], so = edits[it.id + ':s'];
      const it2 = so ? Object.assign({}, it, { s: so }) : it;
      return fn ? `<g class="ann${sel === String(it.id) ? ' sel' : ''}" data-id="${it.id}" data-t="${it.t}">${fn(it2, dx, dy, tt)}</g>` : '';
    };
    const V = sh.views || [], groups = V.map(() => []), rest = [], del = new Set((edits.del || []).map(String));
    for (const it of sh.items.concat(edits.add || [])) { if (it.id != null && del.has(String(it.id))) continue; (it.v != null && groups[it.v] ? groups[it.v] : rest).push(it); }
    V.forEach((b, k) => {
      const [vx, vy] = edits['v' + k] || [0, 0];
      o += `<g class="vw" data-v="${k}" transform="translate(${f3(vx)} ${f3(vy)})"><rect class="vhit" x="${f3(b[0])}" y="${f3(b[1])}" width="${f3(b[2] - b[0])}" height="${f3(b[3] - b[1])}" fill="#fff" fill-opacity="0"/>` +
        groups[k].map(one).join('') + '</g>';
    });
    o += rest.map(one).join('');
    FS = 1;
    return o + frame(sh, meta) + '</svg>';
  }
  G.PPPSM = { renderSheet, tw, fmt: v => { v = Math.round(v * 100) / 100; return Math.abs(v - Math.round(v)) < 0.005 ? String(Math.round(v)) : (Math.abs(v * 10 - Math.round(v * 10)) < 0.05 ? v.toFixed(1) : v.toFixed(2)); } };
})(typeof self !== 'undefined' ? self : this);
