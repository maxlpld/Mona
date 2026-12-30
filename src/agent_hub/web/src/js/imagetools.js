// 0.32: the pixel work of the picture editor (imageedit.js): adjustments, filters, flood fill and selection by
// colour, healing (a region filled from what is around it), colour to transparency, and the SVG path helpers of the
// node tool. Plain functions on ImageData and canvases, no library, the same on every browser (Safari too: no canvas
// filter is needed).

export function canvas(w, hh) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(hh)); return c; }
export function copyCanvas(src) { const c = canvas(src.width, src.height); c.getContext('2d').drawImage(src, 0, 0); return c; }
export const clamp = (v, a = 0, b = 255) => (v < a ? a : v > b ? b : v);

export function hexRgb(hex) {
  const s = String(hex || '#000000').replace('#', '');
  const f = s.length === 3 ? s.split('').map((c) => c + c).join('') : s.padEnd(6, '0');
  return [parseInt(f.slice(0, 2), 16) || 0, parseInt(f.slice(2, 4), 16) || 0, parseInt(f.slice(4, 6), 16) || 0];
}
export function rgbHex(r, g, b) { return '#' + [r, g, b].map((v) => clamp(Math.round(v)).toString(16).padStart(2, '0')).join(''); }

// ------------------------------------------------------------------ adjustments
// Every adjustment of the Adjust panel: [key, title, params [[name, label, min, max, step, default]], fn(data, p)]
const lum = (r, g, b) => 0.299 * r + 0.587 * g + 0.114 * b;

function lutApply(d, lr, lg = lr, lb = lr) {
  for (let i = 0; i < d.length; i += 4) { d[i] = lr[d[i]]; d[i + 1] = lg[d[i + 1]]; d[i + 2] = lb[d[i + 2]]; }
}
function lut(fn) { const t = new Uint8ClampedArray(256); for (let v = 0; v < 256; v += 1) t[v] = fn(v); return t; }

export function curveLut(points) {
  const pts = [...points].sort((a, b) => a[0] - b[0]);
  if (!pts.length || pts[0][0] > 0) pts.unshift([0, pts.length ? pts[0][1] : 0]);
  if (pts[pts.length - 1][0] < 255) pts.push([255, pts[pts.length - 1][1]]);
  // monotone cubic (Fritsch–Carlson) through the points
  const n = pts.length, dx = [], dy = [], m = [];
  for (let i = 0; i < n - 1; i += 1) { dx.push(pts[i + 1][0] - pts[i][0] || 1); dy.push((pts[i + 1][1] - pts[i][1]) / (pts[i + 1][0] - pts[i][0] || 1)); }
  m.push(dy[0]);
  for (let i = 1; i < n - 1; i += 1) m.push(dy[i - 1] * dy[i] <= 0 ? 0 : (dy[i - 1] + dy[i]) / 2);
  m.push(dy[n - 2]);
  for (let i = 0; i < n - 1; i += 1) {
    if (dy[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i] / dy[i], b = m[i + 1] / dy[i], s = a * a + b * b;
    if (s > 9) { const t = 3 / Math.sqrt(s); m[i] = t * a * dy[i]; m[i + 1] = t * b * dy[i]; }
  }
  return lut((v) => {
    let i = 0;
    while (i < n - 2 && v > pts[i + 1][0]) i += 1;
    const h_ = dx[i], t = (v - pts[i][0]) / h_, t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * pts[i][1] + (t3 - 2 * t2 + t) * h_ * m[i] + (-2 * t3 + 3 * t2) * pts[i + 1][1] + (t3 - t2) * h_ * m[i + 1];
  });
}

export const ADJUSTMENTS = [
  ['brightness', 'Brightness and contrast', [['brightness', 'Brightness', -100, 100, 1, 0], ['contrast', 'Contrast', -100, 100, 1, 0]], (d, p) => {
    const b = p.brightness * 1.28, c = p.contrast / 100, f = c > 0 ? 1 / Math.max(0.01, 1 - c) : 1 + c;
    lutApply(d, lut((v) => (v + b - 128) * f + 128));
  }],
  ['levels', 'Levels', [['black', 'Black point', 0, 254, 1, 0], ['white', 'White point', 1, 255, 1, 255], ['gamma', 'Midtones', 0.1, 5, 0.01, 1],
    ['out_black', 'Darkest output', 0, 255, 1, 0], ['out_white', 'Lightest output', 0, 255, 1, 255]], (d, p) => {
    const lo = Math.min(p.black, p.white - 1);
    lutApply(d, lut((v) => p.out_black + (p.out_white - p.out_black) * Math.pow(clamp((v - lo) / (p.white - lo), 0, 1), 1 / p.gamma)));
  }],
  ['curves', 'Curves', [['shadows', 'Shadows', -100, 100, 1, 0], ['midtones', 'Midtones', -100, 100, 1, 0], ['highlights', 'Highlights', -100, 100, 1, 0]], (d, p) => {
    const pts = p.points && p.points.length ? p.points : [[0, 0], [64, 64 + p.shadows * 0.6], [128, 128 + p.midtones * 0.6], [192, 192 + p.highlights * 0.6], [255, 255]];
    lutApply(d, curveLut(pts.map(([x, y]) => [x, clamp(y)])));
  }],
  ['hsl', 'Hue and saturation', [['hue', 'Hue', -180, 180, 1, 0], ['saturation', 'Saturation', -100, 100, 1, 0], ['lightness', 'Lightness', -100, 100, 1, 0],
    ['vibrance', 'Vibrance', -100, 100, 1, 0]], (d, p) => {
    const t = p.hue * Math.PI / 180, c = Math.cos(t), s = Math.sin(t);
    const m = [0.299 + 0.701 * c + 0.168 * s, 0.587 - 0.587 * c + 0.330 * s, 0.114 - 0.114 * c - 0.497 * s,
      0.299 - 0.299 * c - 0.328 * s, 0.587 + 0.413 * c + 0.035 * s, 0.114 - 0.114 * c + 0.292 * s,
      0.299 - 0.300 * c + 1.250 * s, 0.587 - 0.588 * c - 1.050 * s, 0.114 + 0.886 * c - 0.203 * s];
    const sat = 1 + p.saturation / 100, light = p.lightness / 100, vib = p.vibrance / 100;
    for (let i = 0; i < d.length; i += 4) {
      let r = d[i], g = d[i + 1], b = d[i + 2];
      if (p.hue) { const r2 = m[0] * r + m[1] * g + m[2] * b, g2 = m[3] * r + m[4] * g + m[5] * b, b2 = m[6] * r + m[7] * g + m[8] * b; r = r2; g = g2; b = b2; }
      const y = lum(r, g, b);
      let k = sat;
      if (vib) { const mx = Math.max(r, g, b), mn = Math.min(r, g, b); k *= 1 + vib * (1 - (mx - mn) / 255); }
      r = y + (r - y) * k; g = y + (g - y) * k; b = y + (b - y) * k;
      if (light > 0) { r += (255 - r) * light; g += (255 - g) * light; b += (255 - b) * light; } else if (light < 0) { r *= 1 + light; g *= 1 + light; b *= 1 + light; }
      d[i] = r; d[i + 1] = g; d[i + 2] = b;
    }
  }],
  ['balance', 'Colour balance', [['temperature', 'Temperature (cool ↔ warm)', -100, 100, 1, 0], ['tint', 'Tint (green ↔ magenta)', -100, 100, 1, 0],
    ['red', 'Cyan ↔ red', -100, 100, 1, 0], ['green', 'Magenta ↔ green', -100, 100, 1, 0], ['blue', 'Yellow ↔ blue', -100, 100, 1, 0]], (d, p) => {
    const kr = 1 + p.temperature / 400 + p.red / 250, kg = 1 - p.tint / 400 + p.green / 250, kb = 1 - p.temperature / 400 + p.blue / 250;
    lutApply(d, lut((v) => v * kr), lut((v) => v * kg), lut((v) => v * kb));
  }],
  ['exposure', 'Exposure', [['exposure', 'Exposure (stops)', -3, 3, 0.01, 0], ['offset', 'Offset', -50, 50, 1, 0]], (d, p) => {
    const k = Math.pow(2, p.exposure);
    lutApply(d, lut((v) => 255 * Math.pow(Math.pow(v / 255, 2.2) * k, 1 / 2.2) + p.offset));
  }],
  ['threshold', 'Threshold (black and white)', [['level', 'Level', 0, 255, 1, 128]], (d, p) => {
    for (let i = 0; i < d.length; i += 4) { const v = lum(d[i], d[i + 1], d[i + 2]) >= p.level ? 255 : 0; d[i] = d[i + 1] = d[i + 2] = v; }
  }],
  ['posterize', 'Posterize', [['levels', 'Levels', 2, 32, 1, 6]], (d, p) => {
    const n = p.levels - 1; lutApply(d, lut((v) => Math.round(v / 255 * n) / n * 255));
  }],
  ['desaturate', 'Black and white', [['amount', 'Amount', 0, 100, 1, 100], ['red', 'Reds', 0, 200, 1, 30], ['green', 'Greens', 0, 200, 1, 59], ['blue', 'Blues', 0, 200, 1, 11]], (d, p) => {
    const t = (p.red + p.green + p.blue) || 1, a = p.amount / 100;
    for (let i = 0; i < d.length; i += 4) {
      const v = (d[i] * p.red + d[i + 1] * p.green + d[i + 2] * p.blue) / t;
      d[i] += (v - d[i]) * a; d[i + 1] += (v - d[i + 1]) * a; d[i + 2] += (v - d[i + 2]) * a;
    }
  }],
  ['sepia', 'Sepia', [['amount', 'Amount', 0, 100, 1, 80]], (d, p) => {
    const a = p.amount / 100;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2];
      d[i] = r + ((0.393 * r + 0.769 * g + 0.189 * b) - r) * a; d[i + 1] = g + ((0.349 * r + 0.686 * g + 0.168 * b) - g) * a; d[i + 2] = b + ((0.272 * r + 0.534 * g + 0.131 * b) - b) * a;
    }
  }],
  ['invert', 'Invert colours', [], (d) => { lutApply(d, lut((v) => 255 - v)); }],
  ['auto', 'Auto levels', [['clip', 'Clipping (%)', 0, 5, 0.1, 0.5]], (d, p) => {
    for (let ch = 0; ch < 3; ch += 1) {
      const hist = new Uint32Array(256); let n = 0;
      for (let i = ch; i < d.length; i += 4) if (d[i - ch + 3]) { hist[d[i]] += 1; n += 1; }
      const cut = n * p.clip / 100; let lo = 0, hi = 255, s = 0;
      while (lo < 254 && (s += hist[lo]) <= cut) lo += 1;
      s = 0; while (hi > lo + 1 && (s += hist[hi]) <= cut) hi -= 1;
      const t = lut((v) => (v - lo) * 255 / (hi - lo));
      for (let i = ch; i < d.length; i += 4) d[i] = t[d[i]];
    }
  }],
  ['tocolour', 'Colour to transparency', [['tolerance', 'Tolerance', 0, 100, 1, 12], ['softness', 'Soft edge', 0, 100, 1, 20]], (d, p) => {
    // p.colour: the colour that becomes transparent (white by default: a figure on a white page)
    const [cr, cg, cb] = hexRgb(p.colour || '#ffffff');
    const t = p.tolerance * 4.42, soft = Math.max(1, p.softness * 4.42);
    for (let i = 0; i < d.length; i += 4) {
      const dist = Math.sqrt((d[i] - cr) ** 2 + (d[i + 1] - cg) ** 2 + (d[i + 2] - cb) ** 2);
      if (dist <= t) d[i + 3] = 0;
      else if (dist < t + soft) d[i + 3] = d[i + 3] * (dist - t) / soft;
    }
  }],
];

export function adjust(key, data, params) {
  const a = ADJUSTMENTS.find((x) => x[0] === key);
  if (a) a[3](data.data, params, data);
  return data;
}

// ------------------------------------------------------------------ filters (each on ImageData, in place)
function boxBlurH(src, dst, w, hh, r) {
  const iarr = 1 / (r + r + 1);
  for (let y = 0; y < hh; y += 1) {
    for (let c = 0; c < 4; c += 1) {
      let ti = y * w * 4 + c, li = ti, ri = ti + r * 4;
      const fv = src[ti], lv = src[ti + (w - 1) * 4];
      let val = (r + 1) * fv;
      for (let j = 0; j < r; j += 1) val += src[ti + Math.min(j, w - 1) * 4];
      for (let x = 0; x < w; x += 1) {
        val += (x + r < w ? src[ri] : lv) - (x - r - 1 >= 0 ? src[li] : fv);
        dst[ti] = val * iarr;
        if (x + r < w) ri += 4;
        if (x - r - 1 >= 0) li += 4;
        ti += 4;
      }
    }
  }
}
function boxBlurV(src, dst, w, hh, r) {
  const iarr = 1 / (r + r + 1);
  for (let x = 0; x < w; x += 1) {
    for (let c = 0; c < 4; c += 1) {
      let ti = x * 4 + c, li = ti, ri = ti + r * w * 4;
      const fv = src[ti], lv = src[ti + w * (hh - 1) * 4];
      let val = (r + 1) * fv;
      for (let j = 0; j < r; j += 1) val += src[ti + Math.min(j, hh - 1) * w * 4];
      for (let y = 0; y < hh; y += 1) {
        val += (y + r < hh ? src[ri] : lv) - (y - r - 1 >= 0 ? src[li] : fv);
        dst[ti] = val * iarr;
        if (y + r < hh) ri += w * 4;
        if (y - r - 1 >= 0) li += w * 4;
        ti += w * 4;
      }
    }
  }
}

// Gaussian blur by three box blurs; alpha-weighted so transparent edges do not turn dark
export function blur(img, radius) {
  const { width: w, height: hh, data } = img;
  if (radius < 0.5) return img;
  const sizes = boxes(radius, 3);
  const a = new Float32Array(data.length), b = new Float32Array(data.length);
  for (let i = 0; i < data.length; i += 4) { const al = data[i + 3] / 255; a[i] = data[i] * al; a[i + 1] = data[i + 1] * al; a[i + 2] = data[i + 2] * al; a[i + 3] = data[i + 3]; }
  for (const s of sizes) { const r = (s - 1) / 2; boxBlurH(a, b, w, hh, r); boxBlurV(b, a, w, hh, r); }
  for (let i = 0; i < data.length; i += 4) { const al = a[i + 3] / 255; data[i + 3] = a[i + 3]; if (al > 0.001) { data[i] = a[i] / al; data[i + 1] = a[i + 1] / al; data[i + 2] = a[i + 2] / al; } }
  return img;
}
function boxes(sigma, n) {
  const wIdeal = Math.sqrt((12 * sigma * sigma / n) + 1);
  let wl = Math.floor(wIdeal); if (wl % 2 === 0) wl -= 1;
  const wu = wl + 2, mIdeal = (12 * sigma * sigma - n * wl * wl - 4 * n * wl - 3 * n) / (-4 * wl - 4), m = Math.round(mIdeal);
  return Array.from({ length: n }, (_, i) => (i < m ? wl : wu));
}

function convolve(img, k, divisor = 1, offset = 0, keepAlpha = true) {
  const { width: w, height: hh, data } = img;
  const src = new Uint8ClampedArray(data);
  const side = Math.round(Math.sqrt(k.length)), half = side >> 1;
  for (let y = 0; y < hh; y += 1) {
    for (let x = 0; x < w; x += 1) {
      let r = 0, g = 0, b = 0;
      for (let ky = 0; ky < side; ky += 1) {
        const yy = clamp(y + ky - half, 0, hh - 1);
        for (let kx = 0; kx < side; kx += 1) {
          const xx = clamp(x + kx - half, 0, w - 1), o = (yy * w + xx) * 4, wt = k[ky * side + kx];
          r += src[o] * wt; g += src[o + 1] * wt; b += src[o + 2] * wt;
        }
      }
      const o = (y * w + x) * 4;
      data[o] = r / divisor + offset; data[o + 1] = g / divisor + offset; data[o + 2] = b / divisor + offset;
      if (!keepAlpha) data[o + 3] = 255;
    }
  }
  return img;
}

export const FILTERS = [
  ['blur', 'Gaussian blur', [['radius', 'Radius (px)', 0.5, 60, 0.5, 3]], (img, p) => blur(img, p.radius)],
  ['sharpen', 'Sharpen (unsharp mask)', [['radius', 'Radius (px)', 0.5, 20, 0.5, 2], ['amount', 'Amount', 0, 300, 1, 80], ['threshold', 'Threshold', 0, 60, 1, 2]], (img, p) => {
    const b = blur(new ImageData(new Uint8ClampedArray(img.data), img.width, img.height), p.radius).data, d = img.data, a = p.amount / 100;
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) { const diff = d[i + c] - b[i + c]; if (Math.abs(diff) >= p.threshold) d[i + c] = d[i + c] + diff * a; }
    return img;
  }],
  ['denoise', 'Reduce noise', [['radius', 'Radius', 1, 3, 1, 1], ['strength', 'Strength', 0, 100, 1, 60]], (img, p) => {
    // a median of the neighbours, mixed with the picture
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), r = p.radius, k = p.strength / 100, buf = [[], [], []];
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      buf[0].length = buf[1].length = buf[2].length = 0;
      for (let dy = -r; dy <= r; dy += 1) for (let dx = -r; dx <= r; dx += 1) {
        const o = (clamp(y + dy, 0, hh - 1) * w + clamp(x + dx, 0, w - 1)) * 4; buf[0].push(src[o]); buf[1].push(src[o + 1]); buf[2].push(src[o + 2]);
      }
      const o = (y * w + x) * 4;
      for (let c = 0; c < 3; c += 1) { const s = buf[c].sort((u, v) => u - v); data[o + c] = src[o + c] + (s[s.length >> 1] - src[o + c]) * k; }
    }
    return img;
  }],
  ['noise', 'Add noise', [['amount', 'Amount', 0, 100, 1, 15], ['mono', 'Grey noise (0 / 1)', 0, 1, 1, 1]], (img, p) => {
    const d = img.data, a = p.amount * 1.28;
    for (let i = 0; i < d.length; i += 4) {
      const n = (Math.random() - 0.5) * 2 * a;
      d[i] += n; d[i + 1] += p.mono ? n : (Math.random() - 0.5) * 2 * a; d[i + 2] += p.mono ? n : (Math.random() - 0.5) * 2 * a;
    }
    return img;
  }],
  ['pixelate', 'Pixelate', [['size', 'Block size (px)', 2, 100, 1, 10]], (img, p) => {
    const { width: w, height: hh, data } = img, s = Math.round(p.size);
    for (let by = 0; by < hh; by += s) for (let bx = 0; bx < w; bx += s) {
      let r = 0, g = 0, b = 0, a = 0, n = 0;
      for (let y = by; y < Math.min(hh, by + s); y += 1) for (let x = bx; x < Math.min(w, bx + s); x += 1) { const o = (y * w + x) * 4; r += data[o]; g += data[o + 1]; b += data[o + 2]; a += data[o + 3]; n += 1; }
      for (let y = by; y < Math.min(hh, by + s); y += 1) for (let x = bx; x < Math.min(w, bx + s); x += 1) { const o = (y * w + x) * 4; data[o] = r / n; data[o + 1] = g / n; data[o + 2] = b / n; data[o + 3] = a / n; }
    }
    return img;
  }],
  ['edges', 'Find edges', [['strength', 'Strength', 10, 400, 1, 100]], (img, p) => {
    const { width: w, height: hh, data } = img, g = new Float32Array(w * hh);
    for (let i = 0, j = 0; i < data.length; i += 4, j += 1) g[j] = lum(data[i], data[i + 1], data[i + 2]);
    const at = (x, y) => g[clamp(y, 0, hh - 1) * w + clamp(x, 0, w - 1)];
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const gx = -at(x - 1, y - 1) - 2 * at(x - 1, y) - at(x - 1, y + 1) + at(x + 1, y - 1) + 2 * at(x + 1, y) + at(x + 1, y + 1);
      const gy = -at(x - 1, y - 1) - 2 * at(x, y - 1) - at(x + 1, y - 1) + at(x - 1, y + 1) + 2 * at(x, y + 1) + at(x + 1, y + 1);
      const v = 255 - clamp(Math.sqrt(gx * gx + gy * gy) * p.strength / 100), o = (y * w + x) * 4;
      data[o] = data[o + 1] = data[o + 2] = v;
    }
    return img;
  }],
  ['emboss', 'Emboss', [], (img) => convolve(img, [-2, -1, 0, -1, 1, 1, 0, 1, 2], 1, 0)],
  ['vignette', 'Vignette', [['amount', 'Amount', 0, 100, 1, 45], ['size', 'Size', 10, 150, 1, 80]], (img, p) => {
    const { width: w, height: hh, data } = img, a = p.amount / 100, s = p.size / 100;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const dx = (x - w / 2) / (w / 2), dy = (y - hh / 2) / (hh / 2), dist = Math.sqrt(dx * dx + dy * dy) / Math.SQRT2 / s;
      const k = 1 - a * Math.min(1, Math.max(0, dist)) ** 2, o = (y * w + x) * 4;
      data[o] *= k; data[o + 1] *= k; data[o + 2] *= k;
    }
    return img;
  }],
  ['shadow', 'Drop shadow', [['x', 'Offset x', -100, 100, 1, 8], ['y', 'Offset y', -100, 100, 1, 8], ['radius', 'Blur', 0, 50, 0.5, 8], ['opacity', 'Opacity', 0, 100, 1, 45]], (img, p) => {
    const { width: w, height: hh, data } = img, sh = new ImageData(w, hh), sd = sh.data;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const sx = x - p.x, sy = y - p.y;
      if (sx >= 0 && sy >= 0 && sx < w && sy < hh) sd[(y * w + x) * 4 + 3] = data[(sy * w + sx) * 4 + 3] * p.opacity / 100;
    }
    blur(sh, p.radius);
    for (let i = 0; i < data.length; i += 4) {             // the picture over its shadow
      const a = data[i + 3] / 255, sa = sd[i + 3] / 255, oa = a + sa * (1 - a);
      if (oa > 0) { data[i] = data[i] * a / oa; data[i + 1] = data[i + 1] * a / oa; data[i + 2] = data[i + 2] * a / oa; }
      data[i + 3] = oa * 255;
    }
    return img;
  }],
];

export function filter(key, img, params) {
  const f = FILTERS.find((x) => x[0] === key);
  return f ? f[3](img, params) || img : img;
}

// ------------------------------------------------------------------ selecting and filling by colour
// mask: Uint8Array w*h (255 = in). contiguous: flood from (x0, y0); else every pixel near that colour.
export function colourRegion(img, x0, y0, tolerance, contiguous = true) {
  const { width: w, height: hh, data } = img;
  const mask = new Uint8Array(w * hh);
  x0 = Math.floor(x0); y0 = Math.floor(y0);
  if (x0 < 0 || y0 < 0 || x0 >= w || y0 >= hh) return mask;
  const o0 = (y0 * w + x0) * 4, tr = data[o0], tg = data[o0 + 1], tb = data[o0 + 2], ta = data[o0 + 3];
  const t = tolerance * tolerance * 4;
  const near = (o) => { const dr = data[o] - tr, dg = data[o + 1] - tg, db = data[o + 2] - tb, da = data[o + 3] - ta; return dr * dr + dg * dg + db * db + da * da <= t; };
  if (!contiguous) {
    for (let i = 0, j = 0; i < data.length; i += 4, j += 1) if (near(i)) mask[j] = 255;
    return mask;
  }
  const stack = [x0, y0];
  while (stack.length) {
    const y = stack.pop(), x = stack.pop();
    let xl = x;
    while (xl >= 0 && !mask[y * w + xl] && near((y * w + xl) * 4)) xl -= 1;
    xl += 1;
    let xr = x;
    while (xr < w && !mask[y * w + xr] && near((y * w + xr) * 4)) xr += 1;
    for (let xx = xl; xx < xr; xx += 1) mask[y * w + xx] = 255;
    for (const ny of [y - 1, y + 1]) {
      if (ny < 0 || ny >= hh) continue;
      let inRun = false;
      for (let xx = xl; xx < xr; xx += 1) {
        const ok = !mask[ny * w + xx] && near((ny * w + xx) * 4);
        if (ok && !inRun) { stack.push(xx, ny); inRun = true; } else if (!ok) inRun = false;
      }
    }
  }
  return mask;
}

// a mask (Uint8Array) as a canvas whose alpha is the mask
export function maskCanvas(mask, w, hh) {
  const c = canvas(w, hh), ctx = c.getContext('2d'), img = ctx.createImageData(w, hh);
  for (let j = 0, i = 0; j < mask.length; j += 1, i += 4) { img.data[i + 3] = mask[j]; }
  ctx.putImageData(img, 0, 0);
  return c;
}

// the edge of a selection, for its marching ants: a small picture with the border pixels set
export function maskOutline(maskCanvasEl, maxSide = 1400) {
  const k = Math.min(1, maxSide / Math.max(maskCanvasEl.width, maskCanvasEl.height));
  const w = Math.max(1, Math.round(maskCanvasEl.width * k)), hh = Math.max(1, Math.round(maskCanvasEl.height * k));
  const small = canvas(w, hh), sc = small.getContext('2d');
  sc.drawImage(maskCanvasEl, 0, 0, w, hh);
  const src = sc.getImageData(0, 0, w, hh).data, out = sc.createImageData(w, hh), od = out.data;
  const inside = (x, y) => x >= 0 && y >= 0 && x < w && y < hh && src[(y * w + x) * 4 + 3] > 127;
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
    if (!inside(x, y)) continue;
    if (!inside(x - 1, y) || !inside(x + 1, y) || !inside(x, y - 1) || !inside(x, y + 1)) {
      const o = (y * w + x) * 4; const dark = ((x + y) >> 2) % 2 === 0;
      od[o] = od[o + 1] = od[o + 2] = dark ? 0 : 255; od[o + 3] = 255;
    }
  }
  sc.putImageData(out, 0, 0);
  return small;
}

export function floodFill(img, x0, y0, tolerance, rgba, contiguous = true, maskLimit = null) {
  const m = colourRegion(img, x0, y0, tolerance, contiguous), d = img.data;
  for (let j = 0, i = 0; j < m.length; j += 1, i += 4) {
    if (!m[j]) continue;
    const k = maskLimit ? maskLimit[i + 3] / 255 : 1;
    if (!k) continue;
    const a = rgba[3] / 255 * k;
    d[i] += (rgba[0] - d[i]) * a; d[i + 1] += (rgba[1] - d[i + 1]) * a; d[i + 2] += (rgba[2] - d[i + 2]) * a;
    d[i + 3] = d[i + 3] + (255 - d[i + 3]) * a;
  }
  return img;
}

// ------------------------------------------------------------------ healing: fill the masked pixels from around them
// img: ImageData of a region; mask: Float32/Uint8 per pixel (>0: to fill). A pyramid of averages, then smoothed.
export function heal(img, mask) {
  const { width: w, height: hh } = img;
  const levels = [];
  let cw = w, ch = hh;
  let col = new Float32Array(w * hh * 4), wt = new Float32Array(w * hh);
  for (let j = 0, i = 0; j < w * hh; j += 1, i += 4) {
    const k = mask[j] ? 0 : 1; wt[j] = k;
    col[i] = img.data[i] * k; col[i + 1] = img.data[i + 1] * k; col[i + 2] = img.data[i + 2] * k; col[i + 3] = img.data[i + 3] * k;
  }
  while (cw > 2 && ch > 2 && levels.length < 14) {
    levels.push({ col, wt, w: cw, h: ch });
    const nw = cw >> 1, nh = ch >> 1, ncol = new Float32Array(nw * nh * 4), nwt = new Float32Array(nw * nh);
    for (let y = 0; y < nh; y += 1) for (let x = 0; x < nw; x += 1) {
      let s0 = 0, s1 = 0, s2 = 0, s3 = 0, sw = 0;
      for (let dy = 0; dy < 2; dy += 1) for (let dx = 0; dx < 2; dx += 1) {
        const j = (y * 2 + dy) * cw + (x * 2 + dx), i = j * 4;
        s0 += col[i]; s1 += col[i + 1]; s2 += col[i + 2]; s3 += col[i + 3]; sw += wt[j];
      }
      const j = y * nw + x, i = j * 4; ncol[i] = s0; ncol[i + 1] = s1; ncol[i + 2] = s2; ncol[i + 3] = s3; nwt[j] = sw;
    }
    col = ncol; wt = nwt; cw = nw; ch = nh;
  }
  // the coarsest level: average what is known
  let filled = new Float32Array(cw * ch * 4);
  let tot = [0, 0, 0, 0], tw = 0;
  for (let j = 0; j < cw * ch; j += 1) { for (let c = 0; c < 4; c += 1) tot[c] += col[j * 4 + c]; tw += wt[j]; }
  tot = tot.map((v) => v / Math.max(tw, 1e-6));
  for (let j = 0; j < cw * ch; j += 1) for (let c = 0; c < 4; c += 1) filled[j * 4 + c] = wt[j] > 0 ? col[j * 4 + c] / wt[j] : tot[c];
  for (let L = levels.length - 1; L >= 0; L -= 1) {
    const { col: lc, wt: lw, w: lw_, h: lh } = levels[L], up = new Float32Array(lw_ * lh * 4), pw = lw_ >> 1, ph = lh >> 1;
    for (let y = 0; y < lh; y += 1) for (let x = 0; x < lw_; x += 1) {
      // bilinear from the coarser level
      const fx = Math.min(pw - 1, Math.max(0, (x - 0.5) / 2)), fy = Math.min(ph - 1, Math.max(0, (y - 0.5) / 2));
      const x0 = Math.floor(fx), y0 = Math.floor(fy), x1 = Math.min(pw - 1, x0 + 1), y1 = Math.min(ph - 1, y0 + 1), ax = fx - x0, ay = fy - y0;
      const j = y * lw_ + x;
      const k = Math.min(1, lw[j]);
      for (let c = 0; c < 4; c += 1) {
        const v = (filled[(y0 * pw + x0) * 4 + c] * (1 - ax) + filled[(y0 * pw + x1) * 4 + c] * ax) * (1 - ay)
          + (filled[(y1 * pw + x0) * 4 + c] * (1 - ax) + filled[(y1 * pw + x1) * 4 + c] * ax) * ay;
        up[j * 4 + c] = k > 0 ? (lc[j * 4 + c] / lw[j]) * k + v * (1 - k) : v;
      }
    }
    filled = up;
  }
  const d = img.data;
  for (let j = 0; j < w * hh; j += 1) if (mask[j]) for (let c = 0; c < 4; c += 1) d[j * 4 + c] = filled[j * 4 + c];
  // a few passes of smoothing inside the region, so no seam shows
  for (let pass = 0; pass < 6; pass += 1) {
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const j = y * w + x;
      if (!mask[j]) continue;
      for (let c = 0; c < 4; c += 1) {
        let s = 0, n = 0;
        for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
          const xx = x + dx, yy = y + dy;
          if (xx < 0 || yy < 0 || xx >= w || yy >= hh) continue;
          s += d[(yy * w + xx) * 4 + c]; n += 1;
        }
        d[j * 4 + c] = (d[j * 4 + c] + s) / (n + 1);
      }
    }
  }
  return img;
}

// ------------------------------------------------------------------ SVG paths (the node tool and the pen)
// "d" → absolute commands [{c: 'M'|'L'|'C'|'Q'|'Z', p: [x, y, …]}]
export function parsePath(d) {
  const toks = String(d || '').match(/[a-zA-Z]|-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/g) || [];
  const out = [];
  let i = 0, cmd = '', x = 0, y = 0, sx = 0, sy = 0, lastC = null;
  const num = () => parseFloat(toks[i++]);
  while (i < toks.length) {
    if (/[a-zA-Z]/.test(toks[i])) cmd = toks[i++];
    const rel = cmd === cmd.toLowerCase(), C = cmd.toUpperCase();
    const ox = rel ? x : 0, oy = rel ? y : 0;
    if (C === 'Z') { out.push({ c: 'Z', p: [] }); x = sx; y = sy; lastC = null; continue; }
    if (i >= toks.length) break;
    if (/[a-zA-Z]/.test(toks[i])) continue;             // a command without its numbers: the next one
    if (C === 'M') { x = ox + num(); y = oy + num(); sx = x; sy = y; out.push({ c: 'M', p: [x, y] }); cmd = rel ? 'l' : 'L'; lastC = null; }
    else if (C === 'L') { x = ox + num(); y = oy + num(); out.push({ c: 'L', p: [x, y] }); lastC = null; }
    else if (C === 'H') { x = (rel ? x : 0) + num(); out.push({ c: 'L', p: [x, y] }); lastC = null; }
    else if (C === 'V') { y = (rel ? y : 0) + num(); out.push({ c: 'L', p: [x, y] }); lastC = null; }
    else if (C === 'C') { const p = [ox + num(), oy + num(), ox + num(), oy + num(), ox + num(), oy + num()]; out.push({ c: 'C', p }); x = p[4]; y = p[5]; lastC = [p[2], p[3]]; }
    else if (C === 'S') { const c1 = lastC ? [2 * x - lastC[0], 2 * y - lastC[1]] : [x, y]; const p = [c1[0], c1[1], ox + num(), oy + num(), ox + num(), oy + num()]; out.push({ c: 'C', p }); x = p[4]; y = p[5]; lastC = [p[2], p[3]]; }
    else if (C === 'Q') { const p = [ox + num(), oy + num(), ox + num(), oy + num()]; out.push({ c: 'Q', p }); x = p[2]; y = p[3]; lastC = null; }
    else if (C === 'T') { const p = [x, y, ox + num(), oy + num()]; out.push({ c: 'Q', p }); x = p[2]; y = p[3]; lastC = null; }
    else if (C === 'A') {                 // an arc: kept as a straight line to its end (rare in figures)
      num(); num(); num(); num(); num(); x = ox + num(); y = oy + num(); out.push({ c: 'L', p: [x, y] }); lastC = null;
    } else i += 1;
  }
  return out;
}

export function pathString(cmds) {
  const r = (v) => Math.round(v * 100) / 100;
  return cmds.map((s) => s.c + (s.p.length ? s.p.map(r).join(' ') : '')).join(' ');
}

// every other shape as a path (Object › To path, then the node tool)
export function shapeToPath(el) {
  const n = (k) => parseFloat(el.getAttribute(k) || '0');
  const tag = el.tagName.toLowerCase();
  if (tag === 'path') return el.getAttribute('d') || '';
  if (tag === 'rect') {
    const x = n('x'), y = n('y'), w = n('width'), hh = n('height'), rx = Math.min(n('rx') || n('ry'), w / 2, hh / 2);
    if (!rx) return `M${x} ${y} L${x + w} ${y} L${x + w} ${y + hh} L${x} ${y + hh} Z`;
    const k = rx * 0.5523;
    return `M${x + rx} ${y} L${x + w - rx} ${y} C${x + w - rx + k} ${y} ${x + w} ${y + rx - k} ${x + w} ${y + rx} L${x + w} ${y + hh - rx} C${x + w} ${y + hh - rx + k} ${x + w - rx + k} ${y + hh} ${x + w - rx} ${y + hh} L${x + rx} ${y + hh} C${x + rx - k} ${y + hh} ${x} ${y + hh - rx + k} ${x} ${y + hh - rx} L${x} ${y + rx} C${x} ${y + rx - k} ${x + rx - k} ${y} ${x + rx} ${y} Z`;
  }
  if (tag === 'circle' || tag === 'ellipse') {
    const cx = n('cx'), cy = n('cy'), rx = tag === 'circle' ? n('r') : n('rx'), ry = tag === 'circle' ? n('r') : n('ry'), kx = rx * 0.5523, ky = ry * 0.5523;
    return `M${cx + rx} ${cy} C${cx + rx} ${cy + ky} ${cx + kx} ${cy + ry} ${cx} ${cy + ry} C${cx - kx} ${cy + ry} ${cx - rx} ${cy + ky} ${cx - rx} ${cy} C${cx - rx} ${cy - ky} ${cx - kx} ${cy - ry} ${cx} ${cy - ry} C${cx + kx} ${cy - ry} ${cx + rx} ${cy - ky} ${cx + rx} ${cy} Z`;
  }
  if (tag === 'line') return `M${n('x1')} ${n('y1')} L${n('x2')} ${n('y2')}`;
  if (tag === 'polyline' || tag === 'polygon') {
    const pts = (el.getAttribute('points') || '').trim().split(/[\s,]+/).map(Number);
    let d = '';
    for (let i = 0; i + 1 < pts.length; i += 2) d += (i ? ' L' : 'M') + pts[i] + ' ' + pts[i + 1];
    return d + (tag === 'polygon' ? ' Z' : '');
  }
  return '';
}

// a stroke of the hand as a smooth path (points simplified, then curves through them)
export function smoothPath(points, tolerance = 1.2) {
  if (points.length < 2) return points.length ? `M${points[0][0]} ${points[0][1]} L${points[0][0] + 0.1} ${points[0][1]}` : '';
  const pts = simplify(points, tolerance);
  const r = (v) => Math.round(v * 10) / 10;
  if (pts.length < 3) return `M${r(pts[0][0])} ${r(pts[0][1])} L${r(pts[pts.length - 1][0])} ${r(pts[pts.length - 1][1])}`;
  let d = `M${r(pts[0][0])} ${r(pts[0][1])}`;
  for (let i = 0; i < pts.length - 1; i += 1) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${r(c1[0])} ${r(c1[1])} ${r(c2[0])} ${r(c2[1])} ${r(p2[0])} ${r(p2[1])}`;
  }
  return d;
}

function simplify(points, tol) {              // Ramer–Douglas–Peucker
  if (points.length < 3) return points;
  const keep = new Uint8Array(points.length); keep[0] = keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    let best = -1, bd = tol;
    const [ax, ay] = points[a], [bx, by] = points[b], len = Math.hypot(bx - ax, by - ay) || 1;
    for (let i = a + 1; i < b; i += 1) {
      const d = Math.abs((by - ay) * points[i][0] - (bx - ax) * points[i][1] + bx * ay - by * ax) / len;
      if (d > bd) { bd = d; best = i; }
    }
    if (best > 0) { keep[best] = 1; stack.push([a, best], [best, b]); }
  }
  return points.filter((_, i) => keep[i]);
}

export function polygonPoints(cx, cy, r, sides, star = false, inner = 0.5, rot = -Math.PI / 2) {
  const pts = [], n = star ? sides * 2 : sides;
  for (let i = 0; i < n; i += 1) {
    const rr = star && i % 2 ? r * inner : r, a = rot + i * 2 * Math.PI / n;
    pts.push([cx + rr * Math.cos(a), cy + rr * Math.sin(a)]);
  }
  return pts.map((p) => p.map((v) => Math.round(v * 100) / 100).join(',')).join(' ');
}

// an arrow: the line and its head, one group
export function arrowSvg(x1, y1, x2, y2, style, both = false) {
  const w = Math.max(1, +style.width || 3), head = Math.max(8, w * 4), a = Math.atan2(y2 - y1, x2 - x1);
  const tip = (x, y, ang) => {
    const l = [x - head * Math.cos(ang - 0.42), y - head * Math.sin(ang - 0.42)], r = [x - head * Math.cos(ang + 0.42), y - head * Math.sin(ang + 0.42)];
    return `<polygon points="${x.toFixed(1)},${y.toFixed(1)} ${l[0].toFixed(1)},${l[1].toFixed(1)} ${r[0].toFixed(1)},${r[1].toFixed(1)}" fill="${style.stroke}" stroke="none"/>`;
  };
  const back = head * 0.8;
  const ex = x2 - back * Math.cos(a), ey = y2 - back * Math.sin(a), sx = both ? x1 + back * Math.cos(a) : x1, sy = both ? y1 + back * Math.sin(a) : y1;
  return `<g data-kind="arrow" data-x1="${x1.toFixed(1)}" data-y1="${y1.toFixed(1)}" data-x2="${x2.toFixed(1)}" data-y2="${y2.toFixed(1)}"${both ? ' data-both="1"' : ''}${style.opacity < 1 ? ` opacity="${style.opacity}"` : ''}>`
    + `<line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="${style.stroke}" stroke-width="${w}" stroke-linecap="round"${style.dash ? ` stroke-dasharray="${style.dash}"` : ''}/>`
    + tip(x2, y2, a) + (both ? tip(x1, y1, a + Math.PI) : '') + '</g>';
}
