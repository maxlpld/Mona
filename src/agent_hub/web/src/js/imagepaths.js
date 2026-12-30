// 0.32.1: the Path menu of the picture editor (as in a vector drawing program): union, difference, intersection,
// exclusion, division, combine, break apart, outset, inset, stroke to path, simplify, reverse; and the shapes drawn
// as paths (spiral, calligraphy). Shapes are turned into polygons (curves sampled finely), combined by
// polygon-clipping (vendor/polyclip), and written back as paths.
import { parsePath, shapeToPath } from './imagetools.js';

let lib = null;
export async function polyclip() {
  if (lib) return lib;
  if (!window.polygonClipping) {
    await new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = new URL('../vendor/polyclip/polygon-clipping.umd.min.js', import.meta.url).href;
      s.onload = res; s.onerror = () => rej(new Error('the shape tools could not be loaded'));
      document.head.append(s);
    });
  }
  lib = window.polygonClipping;
  return lib;
}

const apply = (m, x, y) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f];

// a path's subpaths as point lists, in the coordinates of the layer (its transform applied)
export function subpaths(d, m = new DOMMatrix(), step = 2) {
  const out = [];
  let cur = null, x = 0, y = 0, sx = 0, sy = 0;
  const push = (px, py) => cur.push(apply(m, px, py));
  for (const s of parsePath(d)) {
    if (s.c === 'M') { if (cur && cur.length) out.push({ pts: cur, closed: false }); cur = []; x = sx = s.p[0]; y = sy = s.p[1]; push(x, y); }
    else if (s.c === 'L') { x = s.p[0]; y = s.p[1]; push(x, y); }
    else if (s.c === 'C' || s.c === 'Q') {
      const n = Math.max(4, Math.ceil(Math.hypot(s.p[s.p.length - 2] - x, s.p[s.p.length - 1] - y) / step));
      for (let i = 1; i <= n; i += 1) {
        const t = i / n, u = 1 - t;
        let px, py;
        if (s.c === 'C') { px = u * u * u * x + 3 * u * u * t * s.p[0] + 3 * u * t * t * s.p[2] + t * t * t * s.p[4]; py = u * u * u * y + 3 * u * u * t * s.p[1] + 3 * u * t * t * s.p[3] + t * t * t * s.p[5]; }
        else { px = u * u * x + 2 * u * t * s.p[0] + t * t * s.p[2]; py = u * u * y + 2 * u * t * s.p[1] + t * t * s.p[3]; }
        push(px, py);
      }
      x = s.p[s.p.length - 2]; y = s.p[s.p.length - 1];
    } else if (s.c === 'Z') { if (cur) { out.push({ pts: cur, closed: true }); cur = null; } x = sx; y = sy; }
  }
  if (cur && cur.length) out.push({ pts: cur, closed: false });
  return out;
}

export function elementPath(el) {
  const tag = el.tagName.toLowerCase();
  if (tag === 'g') return [...el.children].map((c) => elementPath(c)).filter(Boolean).join(' ');
  return shapeToPath(el);
}

// an element (any shape, a group) → polygons for polygon-clipping: [[ring, …], …]
export function toPolygons(el, layerSvg) {
  const m = el.getCTM && layerSvg.getCTM ? layerSvg.getCTM().inverse().multiply(el.getCTM()) : new DOMMatrix();
  const parts = [];
  const walk = (node, mm) => {
    const tag = node.tagName.toLowerCase();
    if (tag === 'g') { for (const c of node.children) { const cm = c.getCTM && layerSvg.getCTM ? layerSvg.getCTM().inverse().multiply(c.getCTM()) : mm; walk(c, cm); } return; }
    const d = shapeToPath(node);
    if (d) for (const sp of subpaths(d, mm)) if (sp.pts.length > 2) parts.push(sp.pts);
  };
  walk(el, m);
  return parts.map((ring) => [close(ring)]);
}

const close = (ring) => { const r = ring.map((p) => [p[0], p[1]]); const a = r[0], b = r[r.length - 1]; if (a[0] !== b[0] || a[1] !== b[1]) r.push([a[0], a[1]]); return r; };
const round = (v) => Math.round(v * 100) / 100;

export function polygonsToPath(multi) {
  let d = '';
  for (const poly of multi) for (const ring of poly) {
    if (ring.length < 3) continue;
    d += 'M' + ring.slice(0, -1).map((p) => round(p[0]) + ' ' + round(p[1])).join(' L') + ' Z ';
  }
  return d.trim();
}

export async function boolean(op, els, layerSvg) {
  const pc = await polyclip();
  const polys = els.map((el) => { const p = toPolygons(el, layerSvg); return p.length ? p : null; }).filter(Boolean);
  if (polys.length < 2) throw new Error('pick two shapes or more');
  const first = polys[0], rest = polys.slice(1);
  // within one shape, its parts are first united (a path with holes keeps them: even-odd by xor)
  const one = (p) => (p.length > 1 ? pc.xor(...p) : p[0]);
  const a = one(first), others = rest.map(one);
  if (op === 'union') return pc.union(a, ...others);
  if (op === 'difference') return pc.difference(a, ...others);              // the bottom shape, less the ones over it
  if (op === 'intersection') return pc.intersection(a, ...others);
  if (op === 'exclusion') return pc.xor(a, ...others);
  throw new Error('unknown operation');
}

// the bottom shape cut by the top one: the parts inside and outside, each a shape of its own
export async function division(bottom, top, layerSvg) {
  const pc = await polyclip();
  const a = toPolygons(bottom, layerSvg), b = toPolygons(top, layerSvg);
  const A = a.length > 1 ? pc.xor(...a) : a[0], Bp = b.length > 1 ? pc.xor(...b) : b[0];
  return [pc.intersection(A, Bp), pc.difference(A, Bp)].filter((x) => x && x.length);
}

// the outline of a line drawn with a width: a capsule around each segment, all united
export async function strokeOutline(el, layerSvg, width) {
  const pc = await polyclip();
  const m = layerSvg.getCTM().inverse().multiply(el.getCTM());
  const sc = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
  const r = width * sc / 2;
  const caps = [];
  for (const sp of subpaths(elementPath(el), m, 3)) {
    const pts = sp.closed ? [...sp.pts, sp.pts[0]] : sp.pts;
    for (let i = 0; i + 1 < pts.length; i += 1) caps.push([capsule(pts[i], pts[i + 1], r)]);
  }
  if (!caps.length) throw new Error('this shape has no line');
  // in groups, so a long line stays quick
  let acc = null;
  for (let i = 0; i < caps.length; i += 60) {
    const part = pc.union(...caps.slice(i, i + 60));
    acc = acc ? pc.union(acc, part) : part;
  }
  return acc;
}

function capsule(a, b, r, n = 8) {
  const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), ring = [];
  for (let i = 0; i <= n; i += 1) { const t = ang + Math.PI / 2 + Math.PI * i / n; ring.push([b[0] + r * Math.cos(t - Math.PI), b[1] + r * Math.sin(t - Math.PI)]); }
  for (let i = 0; i <= n; i += 1) { const t = ang - Math.PI / 2 + Math.PI * i / n; ring.push([a[0] + r * Math.cos(t + Math.PI), a[1] + r * Math.sin(t + Math.PI)]); }
  ring.push(ring[0]);
  return ring;
}

// a shape grown (outset) or shrunk (inset) by a distance
export async function offset(el, layerSvg, dist) {
  const pc = await polyclip();
  const polys = toPolygons(el, layerSvg);
  const base = polys.length > 1 ? pc.xor(...polys) : polys[0];
  const caps = [];
  for (const poly of base) for (const ring of poly) for (let i = 0; i + 1 < ring.length; i += 1) caps.push([capsule(ring[i], ring[i + 1], Math.abs(dist))]);
  let band = null;
  for (let i = 0; i < caps.length; i += 60) { const part = pc.union(...caps.slice(i, i + 60)); band = band ? pc.union(band, part) : part; }
  return dist >= 0 ? pc.union(base, band) : pc.difference(base, band);
}

export function simplifyD(d, tol = 1.5) {
  let out = '';
  for (const sp of subpaths(d)) {
    const pts = rdp(sp.pts, tol);
    out += 'M' + pts.map((p) => round(p[0]) + ' ' + round(p[1])).join(' L') + (sp.closed ? ' Z ' : ' ');
  }
  return out.trim();
}

function rdp(points, tol) {
  if (points.length < 3) return points;
  const keep = new Uint8Array(points.length); keep[0] = keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    let best = -1, bd = tol;
    const [ax, ay] = points[a], [bx, by] = points[b], len = Math.hypot(bx - ax, by - ay) || 1;
    for (let i = a + 1; i < b; i += 1) { const dd = Math.abs((by - ay) * points[i][0] - (bx - ax) * points[i][1] + bx * ay - by * ax) / len; if (dd > bd) { bd = dd; best = i; } }
    if (best > 0) { keep[best] = 1; stack.push([a, best], [best, b]); }
  }
  return points.filter((_, i) => keep[i]);
}

export function reverseD(d) {
  return subpaths(d).map((sp) => { const p = [...sp.pts].reverse(); return 'M' + p.map((q) => round(q[0]) + ' ' + round(q[1])).join(' L') + (sp.closed ? ' Z' : ''); }).join(' ');
}

// a path's pieces, one path each (Break apart)
export function splitD(d) {
  return String(d || '').split(/(?=[Mm])/).map((x) => x.trim()).filter(Boolean);
}

export function spiralD(cx, cy, r, turns = 3, inner = 0) {
  const n = Math.max(24, Math.round(turns * 48));
  let d = '';
  for (let i = 0; i <= n; i += 1) {
    const t = i / n, a = t * turns * 2 * Math.PI, rr = inner + (r - inner) * t;
    d += (i ? ' L' : 'M') + round(cx + rr * Math.cos(a)) + ' ' + round(cy + rr * Math.sin(a));
  }
  return d;
}

// a calligraphy stroke: a filled outline whose width follows the pressure and the angle of the nib
export function calligraphyD(points, width, angleDeg = 30, thinning = 0.4) {
  if (points.length < 2) return '';
  const a = angleDeg * Math.PI / 180, nx = Math.cos(a), ny = Math.sin(a);
  const left = [], right = [];
  for (let i = 0; i < points.length; i += 1) {
    const [x, y, p = 1] = points[i];
    const prev = points[Math.max(0, i - 1)], next = points[Math.min(points.length - 1, i + 1)];
    const dx = next[0] - prev[0], dy = next[1] - prev[1], len = Math.hypot(dx, dy) || 1;
    // the nib is thin along its own direction, wide across it
    const across = Math.abs((dx / len) * ny - (dy / len) * nx);
    const w = width * (0.15 + 0.85 * across) * (1 - thinning + thinning * p) / 2;
    left.push([x + nx * w, y + ny * w]); right.push([x - nx * w, y - ny * w]);
  }
  const ring = [...left, ...right.reverse()];
  return 'M' + ring.map((q) => round(q[0]) + ' ' + round(q[1])).join(' L') + ' Z';
}
