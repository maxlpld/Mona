// 0.26: what is on a board, drawn on a canvas: handwriting with pressure, highlighter, shapes, text and pictures. The
// same drawing makes the screen and the picture that Mona sees.
const outlines = new WeakMap();
const images = new Map();
export const PAPER = '#ffffff';
export const INK = { auto: '#141414', red: '#c8372d', orange: '#d9822b', green: '#2e8b57', blue: '#2b62c4', violet: '#7a45b8', paper: PAPER };        // paper: what Mona fills a shape with to hide what is behind it
const NIGHT = { auto: '#f2f0ec', red: '#f2857c', orange: '#f0ad66', green: '#7fd0a0', blue: '#8fb4f5', violet: '#c39bea', paper: '#1b1a19' };
export const ink = (c, dark) => (dark ? NIGHT : INK)[c] || c;

// a stroke as one filled shape: its width follows the pressure of the pen (pts: x, y, pressure, x, y, pressure …)
export function outline(it) {
  let p = outlines.get(it);
  if (p) return p;
  p = new Path2D();
  const a = it.pts, n = a.length / 3;
  const marker = it.tool === 'marker';
  const r = (i) => (marker ? it.size * 2.6 : it.size * (0.35 + 0.95 * a[i * 3 + 2]) / 2 + 0.25);
  // the points between, on a curve through the middles
  const q = [];
  const add = (x, y, w) => q.push(x, y, w);
  if (n < 3) for (let i = 0; i < n; i++) add(a[i * 3], a[i * 3 + 1], r(i));
  else {
    add(a[0], a[1], r(0));
    for (let i = 1; i < n - 1; i++) {
      const x0 = i === 1 ? a[0] : (a[i * 3 - 3] + a[i * 3]) / 2, y0 = i === 1 ? a[1] : (a[i * 3 - 2] + a[i * 3 + 1]) / 2;
      const x2 = i === n - 2 ? a[i * 3 + 3] : (a[i * 3] + a[i * 3 + 3]) / 2, y2 = i === n - 2 ? a[i * 3 + 4] : (a[i * 3 + 1] + a[i * 3 + 4]) / 2;
      const w0 = r(i - 1), w2 = r(i + 1), steps = Math.max(2, Math.min(8, Math.ceil(Math.hypot(x2 - x0, y2 - y0) / 3)));
      for (let k = 1; k <= steps; k++) { const t = k / steps, u = 1 - t; add(u * u * x0 + 2 * u * t * a[i * 3] + t * t * x2, u * u * y0 + 2 * u * t * a[i * 3 + 1] + t * t * y2, (w0 * u + w2 * t + r(i)) / 2); }
    }
  }
  const m = q.length / 3;
  for (let i = 0; i < m; i++) {
    const x = q[i * 3], y = q[i * 3 + 1], w = q[i * 3 + 2];
    p.moveTo(x + w, y); p.arc(x, y, w, 0, Math.PI * 2);
    if (i + 1 < m) {                                   // a quad to the next circle, always turning the same way (one shape, no holes)
      const X = q[i * 3 + 3], Y = q[i * 3 + 4], W = q[i * 3 + 5], d = Math.hypot(X - x, Y - y);
      if (d < 1e-6) continue;
      const nx = -(Y - y) / d, ny = (X - x) / d;
      p.moveTo(x - nx * w, y - ny * w); p.lineTo(X - nx * W, Y - ny * W); p.lineTo(X + nx * W, Y + ny * W); p.lineTo(x + nx * w, y + ny * w); p.closePath();
    }
  }
  outlines.set(it, p);
  return p;
}

export function bounds(it) {
  if (it.type === 'pen') {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < it.pts.length; i += 3) { x0 = Math.min(x0, it.pts[i]); x1 = Math.max(x1, it.pts[i]); y0 = Math.min(y0, it.pts[i + 1]); y1 = Math.max(y1, it.pts[i + 1]); }
    const w = it.tool === 'marker' ? it.size * 2.6 : it.size;
    return [x0 - w, y0 - w, x1 + w, y1 + w];
  }
  if (it.type === 'text') { const [w, hh] = textSize(it); return [it.x, it.y, it.x + w, it.y + hh]; }
  if (it.type === 'image') return [it.x, it.y, it.x + it.w, it.y + it.h];
  const s = it.size + (it.type === 'arrow' ? 8 : 0);
  return [Math.min(it.x1, it.x2) - s, Math.min(it.y1, it.y2) - s, Math.max(it.x1, it.x2) + s, Math.max(it.y1, it.y2) + s];
}

const FONT = 'system-ui, -apple-system, "Segoe UI", Inter, sans-serif';
let pencil = null;
export function textSize(it) {
  pencil ||= document.createElement('canvas').getContext('2d');
  pencil.font = `${it.size}px ${FONT}`;
  const lines = String(it.text).split('\n');
  return [Math.max(20, ...lines.map((l) => pencil.measureText(l).width)) + 4, lines.length * it.size * 1.35 + 4];
}

export function moved(it, dx, dy) {
  if (it.type === 'pen') return { ...it, pts: it.pts.map((v, i) => (i % 3 === 0 ? +(v + dx).toFixed(1) : i % 3 === 1 ? +(v + dy).toFixed(1) : v)) };
  if (it.type === 'text' || it.type === 'image') return { ...it, x: it.x + dx, y: it.y + dy };
  return { ...it, x1: it.x1 + dx, y1: it.y1 + dy, x2: it.x2 + dx, y2: it.y2 + dy };
}
export function scaled(it, ox, oy, k) {
  const f = (v, o) => +(o + (v - o) * k).toFixed(1);
  if (it.type === 'pen') return { ...it, size: it.size * k, pts: it.pts.map((v, i) => (i % 3 === 0 ? f(v, ox) : i % 3 === 1 ? f(v, oy) : v)) };
  if (it.type === 'text') return { ...it, x: f(it.x, ox), y: f(it.y, oy), size: it.size * k };
  if (it.type === 'image') return { ...it, x: f(it.x, ox), y: f(it.y, oy), w: it.w * k, h: it.h * k };
  return { ...it, x1: f(it.x1, ox), y1: f(it.y1, oy), x2: f(it.x2, ox), y2: f(it.y2, oy) };
}

// is the point (in board units) on this thing, within ``r``
export function hit(it, x, y, r) {
  const b = bounds(it);
  if (x < b[0] - r || x > b[2] + r || y < b[1] - r || y > b[3] + r) return false;
  const seg = (ax, ay, bx, by) => { const dx = bx - ax, dy = by - ay, t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) || 1))); return Math.hypot(x - ax - t * dx, y - ay - t * dy); };
  if (it.type === 'pen') { const p = it.pts, w = r + (it.tool === 'marker' ? it.size * 2.6 : it.size / 2); if (p.length === 3) return Math.hypot(x - p[0], y - p[1]) <= w; for (let i = 0; i + 5 < p.length; i += 3) if (seg(p[i], p[i + 1], p[i + 3], p[i + 4]) <= w) return true; return false; }
  if (it.type === 'line' || it.type === 'arrow') return seg(it.x1, it.y1, it.x2, it.y2) <= r + it.size;
  if (it.type === 'rect') { const { x1, y1, x2, y2 } = it; return Math.min(seg(x1, y1, x2, y1), seg(x2, y1, x2, y2), seg(x2, y2, x1, y2), seg(x1, y2, x1, y1)) <= r + it.size; }
  if (it.type === 'ellipse') { const cx = (it.x1 + it.x2) / 2, cy = (it.y1 + it.y2) / 2, rx = Math.abs(it.x2 - it.x1) / 2 || 1, ry = Math.abs(it.y2 - it.y1) / 2 || 1; return Math.abs(Math.hypot((x - cx) / rx, (y - cy) / ry) - 1) * Math.min(rx, ry) <= r + it.size; }
  return true;
}

export function picture(src, ready) {
  let im = images.get(src);
  if (!im) { im = new Image(); im.src = src; images.set(src, im); im.addEventListener('load', () => im.waiting.forEach((f) => f())); im.waiting = []; }
  if (!im.complete && ready) im.waiting.push(ready);
  return im;
}

export function draw(ctx, it, dark, { skipMath = null, ready = null } = {}) {
  const c = ink(it.color || 'auto', dark);
  ctx.fillStyle = c; ctx.strokeStyle = c;
  if (it.type === 'pen') {
    if (it.tool === 'marker') { ctx.save(); ctx.globalAlpha = 0.32; ctx.globalCompositeOperation = dark ? 'screen' : 'multiply'; ctx.fill(outline(it)); ctx.restore(); } else {
      if (it.fill) { ctx.fillStyle = ink(it.fill, dark); ctx.beginPath(); for (let i = 0; i < it.pts.length; i += 3) ctx.lineTo(it.pts[i], it.pts[i + 1]); ctx.closePath(); ctx.fill(); ctx.fillStyle = c; }
      if (it.size > 0) ctx.fill(outline(it));
    }
    return;
  }
  if (it.type === 'text') {
    if (skipMath && skipMath(it)) return;
    ctx.font = `${it.size}px ${FONT}`; ctx.textBaseline = 'top';
    String(it.text).split('\n').forEach((l, i) => ctx.fillText(l, it.x, it.y + 2 + i * it.size * 1.35));
    return;
  }
  if (it.type === 'image') { const im = picture(it.src, ready); if (im.complete && im.naturalWidth) ctx.drawImage(im, it.x, it.y, it.w, it.h); return; }
  ctx.lineWidth = it.size; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  ctx.beginPath();
  if (it.type === 'rect') ctx.roundRect(Math.min(it.x1, it.x2), Math.min(it.y1, it.y2), Math.abs(it.x2 - it.x1), Math.abs(it.y2 - it.y1), Math.min(6, Math.abs(it.x2 - it.x1) / 4, Math.abs(it.y2 - it.y1) / 4));
  else if (it.type === 'ellipse') ctx.ellipse((it.x1 + it.x2) / 2, (it.y1 + it.y2) / 2, Math.abs(it.x2 - it.x1) / 2, Math.abs(it.y2 - it.y1) / 2, 0, 0, Math.PI * 2);
  else {
    ctx.moveTo(it.x1, it.y1); ctx.lineTo(it.x2, it.y2);
    if (it.type === 'arrow') { const a = Math.atan2(it.y2 - it.y1, it.x2 - it.x1), L = 8 + it.size * 2.5; for (const s of [-0.45, 0.45]) { ctx.moveTo(it.x2, it.y2); ctx.lineTo(it.x2 - L * Math.cos(a + s), it.y2 - L * Math.sin(a + s)); } }
  }
  if (it.fill && (it.type === 'rect' || it.type === 'ellipse')) { ctx.fillStyle = ink(it.fill, dark); ctx.fill(); }
  if (it.size > 0) ctx.stroke();
}

/** Everything (or some of it) as a PNG on white, for Mona and for the start screen; null when there is nothing. */
export async function toPng(items, side = 2000) {
  if (!items.length) return null;
  await Promise.all(items.filter((i) => i.type === 'image').map((i) => { const im = picture(i.src); return im.decode ? im.decode().catch(() => {}) : null; }));
  const bs = items.map(bounds);
  const b = [Math.min(...bs.map((x) => x[0])) - 24, Math.min(...bs.map((x) => x[1])) - 24, Math.max(...bs.map((x) => x[2])) + 24, Math.max(...bs.map((x) => x[3])) + 24];
  const w = b[2] - b[0], hh = b[3] - b[1], k = Math.min(2, side / Math.max(w, hh));
  const cv = document.createElement('canvas');
  cv.width = Math.max(1, Math.round(w * k)); cv.height = Math.max(1, Math.round(hh * k));
  const ctx = cv.getContext('2d');
  ctx.fillStyle = PAPER; ctx.fillRect(0, 0, cv.width, cv.height);
  ctx.setTransform(k, 0, 0, k, -b[0] * k, -b[1] * k);
  for (const it of items) draw(ctx, it, false);
  const png = await new Promise((r) => cv.toBlob(r, 'image/png'));
  if (png) png.box = b;                                  // the part of the board it shows
  return png;
}
