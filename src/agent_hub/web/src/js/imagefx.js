// 0.32.1: the rest of the Colours and Filters menus of the picture editor, as in a paint program: colorize, channel
// mixer, shadows and highlights, equalize, white balance, gradient map, components, dither…; motion and zoom blur,
// selective blur, high pass, red eyes, lens distortion, ripple, waves, whirl and pinch, polar coordinates, spherize,
// kaleidoscope, newsprint, long shadow, lens flare, noise of every kind, Laplace, difference of Gaussians, neon,
// convolution matrix, dilate, erode, cartoon, oil paint, photocopy, soft glow, border, round corners, tile, and the
// Render filters (checkerboard, grid, plasma, solid colour). Each entry: [key, title, params, fn(ImageData, p), menu].
// A parameter is [name, label, min, max, step, default], or [name, label, 'colour', '#rrggbb'], or
// [name, label, 'choice', [[value, label], …], default].
import { blur, clamp, hexRgb } from './imagetools.js';

const lum = (r, g, b) => 0.299 * r + 0.587 * g + 0.114 * b;
const copy = (img) => new ImageData(new Uint8ClampedArray(img.data), img.width, img.height);

function rgb2hsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  if (mx === mn) return [0, 0, l];
  const d = mx - mn, s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  const h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h / 6, s, l];
}
function hsl2rgb(h, s, l) {
  if (!s) return [l * 255, l * 255, l * 255];
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
  const f = (t) => { t = (t + 1) % 1; return t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p; };
  return [f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255];
}

// a picture moved pixel by pixel: fn(x, y) → where to take the colour from
function displace(img, fn) {
  const { width: w, height: hh } = img, src = new Uint8ClampedArray(img.data), d = img.data;
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
    const [sx, sy] = fn(x, y);
    const o = (y * w + x) * 4;
    if (!(sx >= 0 && sy >= 0 && sx <= w - 1 && sy <= hh - 1)) { d[o + 3] = 0; continue; }
    const x0 = Math.floor(sx), y0 = Math.floor(sy), x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(hh - 1, y0 + 1), ax = sx - x0, ay = sy - y0;
    for (let c = 0; c < 4; c += 1) {
      d[o + c] = (src[(y0 * w + x0) * 4 + c] * (1 - ax) + src[(y0 * w + x1) * 4 + c] * ax) * (1 - ay) + (src[(y1 * w + x0) * 4 + c] * (1 - ax) + src[(y1 * w + x1) * 4 + c] * ax) * ay;
    }
  }
  return img;
}

function convolve(img, k, divisor = 1, offset = 0) {
  const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), side = Math.round(Math.sqrt(k.length)), half = side >> 1;
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
    let r = 0, g = 0, b = 0;
    for (let ky = 0; ky < side; ky += 1) {
      const yy = clamp(y + ky - half, 0, hh - 1);
      for (let kx = 0; kx < side; kx += 1) { const o = (yy * w + clamp(x + kx - half, 0, w - 1)) * 4, wt = k[ky * side + kx]; r += src[o] * wt; g += src[o + 1] * wt; b += src[o + 2] * wt; }
    }
    const o = (y * w + x) * 4;
    data[o] = r / divisor + offset; data[o + 1] = g / divisor + offset; data[o + 2] = b / divisor + offset;
  }
  return img;
}

function morph(img, r, max) {
  const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data);
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
    const o = (y * w + x) * 4;
    for (let c = 0; c < 4; c += 1) {
      let v = max ? 0 : 255;
      for (let dy = -r; dy <= r; dy += 1) for (let dx = -r; dx <= r; dx += 1) {
        if (dx * dx + dy * dy > r * r) continue;
        const q = src[(clamp(y + dy, 0, hh - 1) * w + clamp(x + dx, 0, w - 1)) * 4 + c];
        v = max ? Math.max(v, q) : Math.min(v, q);
      }
      data[o + c] = v;
    }
  }
  return img;
}

function median(img, r) {
  const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), buf = [];
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) for (let c = 0; c < 3; c += 1) {
    buf.length = 0;
    for (let dy = -r; dy <= r; dy += 1) for (let dx = -r; dx <= r; dx += 1) buf.push(src[(clamp(y + dy, 0, hh - 1) * w + clamp(x + dx, 0, w - 1)) * 4 + c]);
    buf.sort((a, b) => a - b);
    data[(y * w + x) * 4 + c] = buf[buf.length >> 1];
  }
  return img;
}

function noise2(seed) {          // a smooth value noise, for plasma and clouds
  const perm = new Uint8Array(512);
  let s = seed || 1;
  const rnd = () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
  const p = Array.from({ length: 256 }, (_, i) => i);
  for (let i = 255; i > 0; i -= 1) { const j = Math.floor(rnd() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; }
  for (let i = 0; i < 512; i += 1) perm[i] = p[i & 255];
  const val = (x, y) => perm[(perm[x & 255] + y) & 511] / 255;
  return (x, y) => {
    const x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0, sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
    const a = val(x0, y0), b = val(x0 + 1, y0), c = val(x0, y0 + 1), d = val(x0 + 1, y0 + 1);
    return (a + (b - a) * sx) * (1 - sy) + (c + (d - c) * sx) * sy;
  };
}

export const MORE_ADJUSTMENTS = [
  ['colorize', 'Colorize', [['hue', 'Hue', 0, 360, 1, 200], ['saturation', 'Saturation', 0, 100, 1, 50], ['lightness', 'Lightness', -100, 100, 1, 0]], (d, p) => {
    for (let i = 0; i < d.length; i += 4) {
      let l = lum(d[i], d[i + 1], d[i + 2]) / 255;
      l = p.lightness > 0 ? l + (1 - l) * p.lightness / 100 : l * (1 + p.lightness / 100);
      const [r, g, b] = hsl2rgb(p.hue / 360, p.saturation / 100, l);
      d[i] = r; d[i + 1] = g; d[i + 2] = b;
    }
  }, 'Colours'],
  ['saturation', 'Saturation', [['scale', 'Scale', 0, 300, 1, 130]], (d, p) => {
    const k = p.scale / 100;
    for (let i = 0; i < d.length; i += 4) { const y = lum(d[i], d[i + 1], d[i + 2]); d[i] = y + (d[i] - y) * k; d[i + 1] = y + (d[i + 1] - y) * k; d[i + 2] = y + (d[i + 2] - y) * k; }
  }, 'Colours'],
  ['shadows', 'Shadows and highlights', [['shadows', 'Shadows', -100, 100, 1, 40], ['highlights', 'Highlights', -100, 100, 1, -30], ['range', 'Tonal width', 10, 100, 1, 50]], (d, p) => {
    const wdt = p.range / 100, as = p.shadows / 100, ah = p.highlights / 100;
    for (let i = 0; i < d.length; i += 4) {
      const l = lum(d[i], d[i + 1], d[i + 2]) / 255;
      const sh = clamp(1 - l / wdt, 0, 1), hi = clamp((l - (1 - wdt)) / wdt, 0, 1);
      for (let c = 0; c < 3; c += 1) {
        let v = d[i + c];
        v += as > 0 ? (255 - v) * as * sh * 0.8 : v * as * sh * 0.8;
        v += ah > 0 ? (255 - v) * ah * hi * 0.5 : v * ah * hi * 0.6;
        d[i + c] = v;
      }
    }
  }, 'Colours'],
  ['temperature', 'Colour temperature', [['original', 'Original (K)', 1500, 12000, 50, 6500], ['intended', 'Intended (K)', 1500, 12000, 50, 5000]], (d, p) => {
    const rgbOf = (k) => { const t = k / 100; const r = t <= 66 ? 255 : 329.7 * Math.pow(t - 60, -0.1332); const g = t <= 66 ? 99.47 * Math.log(t) - 161.1 : 288.1 * Math.pow(t - 60, -0.0755); const b = t >= 66 ? 255 : t <= 19 ? 0 : 138.5 * Math.log(t - 10) - 305.04; return [clamp(r), clamp(g), clamp(b)]; };
    const a = rgbOf(p.original), b = rgbOf(p.intended), k = [b[0] / a[0], b[1] / a[1], b[2] / a[2]];
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) d[i + c] *= k[c];
  }, 'Colours'],
  ['mixer', 'Channel mixer', [['rr', 'Red ← red', -200, 200, 1, 100], ['rg', 'Red ← green', -200, 200, 1, 0], ['rb', 'Red ← blue', -200, 200, 1, 0],
    ['gr', 'Green ← red', -200, 200, 1, 0], ['gg', 'Green ← green', -200, 200, 1, 100], ['gb', 'Green ← blue', -200, 200, 1, 0],
    ['br', 'Blue ← red', -200, 200, 1, 0], ['bg', 'Blue ← green', -200, 200, 1, 0], ['bb', 'Blue ← blue', -200, 200, 1, 100], ['mono', 'Monochrome (0 / 1)', 0, 1, 1, 0]], (d, p) => {
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2];
      const R = (r * p.rr + g * p.rg + b * p.rb) / 100, G = (r * p.gr + g * p.gg + b * p.gb) / 100, Bv = (r * p.br + g * p.bg + b * p.bb) / 100;
      if (p.mono) { d[i] = d[i + 1] = d[i + 2] = R; } else { d[i] = R; d[i + 1] = G; d[i + 2] = Bv; }
    }
  }, 'Colours › Components'],
  ['extract', 'Extract a component', [['which', 'Component', 'choice', [['r', 'Red'], ['g', 'Green'], ['b', 'Blue'], ['h', 'Hue'], ['s', 'Saturation'], ['l', 'Lightness'], ['a', 'Alpha']], 'l']], (d, p) => {
    for (let i = 0; i < d.length; i += 4) {
      let v;
      if ('rgb'.includes(p.which)) v = d[i + 'rgb'.indexOf(p.which)];
      else if (p.which === 'a') v = d[i + 3];
      else { const hsl = rgb2hsl(d[i], d[i + 1], d[i + 2]); v = hsl['hsl'.indexOf(p.which)] * 255; }
      d[i] = d[i + 1] = d[i + 2] = v; d[i + 3] = 255;
    }
  }, 'Colours › Components'],
  ['equalize', 'Equalize', [], (d) => {
    const hist = new Float64Array(256); let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i + 3]) { hist[Math.round(lum(d[i], d[i + 1], d[i + 2]))] += 1; n += 1; }
    const cdf = new Float64Array(256); let acc = 0;
    for (let v = 0; v < 256; v += 1) { acc += hist[v]; cdf[v] = acc / Math.max(1, n); }
    for (let i = 0; i < d.length; i += 4) {
      const y = lum(d[i], d[i + 1], d[i + 2]), k = y > 0 ? cdf[Math.round(y)] * 255 / y : 1;
      d[i] *= k; d[i + 1] *= k; d[i + 2] *= k;
    }
  }, 'Colours › Auto'],
  ['whitebalance', 'White balance', [['clip', 'Clipping (%)', 0, 5, 0.05, 0.5]], (d, p) => {
    for (let ch = 0; ch < 3; ch += 1) {
      const hist = new Uint32Array(256); let n = 0;
      for (let i = ch; i < d.length; i += 4) { hist[d[i]] += 1; n += 1; }
      const cut = n * p.clip / 100; let lo = 0, hi = 255, s = 0;
      while (lo < 254 && (s += hist[lo]) <= cut) lo += 1;
      s = 0; while (hi > lo + 1 && (s += hist[hi]) <= cut) hi -= 1;
      for (let i = ch; i < d.length; i += 4) d[i] = (d[i] - lo) * 255 / (hi - lo);
    }
  }, 'Colours › Auto'],
  ['enhance', 'Colour enhance', [['amount', 'Amount', 0, 100, 1, 50]], (d, p) => {
    for (let i = 0; i < d.length; i += 4) {
      const [h, s, l] = rgb2hsl(d[i], d[i + 1], d[i + 2]);
      const [r, g, b] = hsl2rgb(h, Math.min(1, s + (1 - s) * s * p.amount / 100), l);
      d[i] = r; d[i + 1] = g; d[i + 2] = b;
    }
  }, 'Colours › Auto'],
  ['gradientmap', 'Gradient map', [['from', 'Darkest becomes', 'colour', '#10153a'], ['to', 'Lightest becomes', 'colour', '#ffd166']], (d, p) => {
    const a = hexRgb(p.from), b = hexRgb(p.to);
    for (let i = 0; i < d.length; i += 4) { const t = lum(d[i], d[i + 1], d[i + 2]) / 255; for (let c = 0; c < 3; c += 1) d[i + c] = a[c] + (b[c] - a[c]) * t; }
  }, 'Colours › Map'],
  ['linearinvert', 'Linear invert', [], (d) => {
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) d[i + c] = 255 * Math.pow(1 - Math.pow(d[i + c] / 255, 2.2), 1 / 2.2);
  }, 'Colours'],
  ['valueinvert', 'Value invert', [], (d) => {
    for (let i = 0; i < d.length; i += 4) {
      const mx = Math.max(d[i], d[i + 1], d[i + 2]);
      if (!mx) { d[i] = d[i + 1] = d[i + 2] = 255; continue; }
      const k = (255 - mx) / mx;
      for (let c = 0; c < 3; c += 1) d[i + c] *= k;
    }
  }, 'Colours'],
  ['dither', 'Dither', [['levels', 'Levels per channel', 2, 16, 1, 4]], (d, p, img) => {
    const w = img ? img.width : Math.sqrt(d.length / 4), n = p.levels - 1, buf = Float32Array.from(d);
    for (let i = 0; i < buf.length; i += 4) {
      const x = (i / 4) % w;
      for (let c = 0; c < 3; c += 1) {
        const old = buf[i + c], nv = Math.round(clamp(old) / 255 * n) / n * 255, e = old - nv;
        buf[i + c] = nv;
        if (x + 1 < w) buf[i + 4 + c] += e * 7 / 16;
        if (i + w * 4 < buf.length) { if (x > 0) buf[i + w * 4 - 4 + c] += e * 3 / 16; buf[i + w * 4 + c] += e * 5 / 16; if (x + 1 < w) buf[i + w * 4 + 4 + c] += e / 16; }
      }
    }
    for (let i = 0; i < d.length; i += 1) d[i] = buf[i];
  }, 'Colours'],
  ['alphathreshold', 'Threshold the transparency', [['level', 'Level', 0, 255, 1, 128]], (d, p) => { for (let i = 3; i < d.length; i += 4) d[i] = d[i] >= p.level ? 255 : 0; }, 'Layer › Transparency'],
  ['removealpha', 'Remove the transparency', [['colour', 'Background', 'colour', '#ffffff']], (d, p) => {
    const bg = hexRgb(p.colour);
    for (let i = 0; i < d.length; i += 4) { const a = d[i + 3] / 255; for (let c = 0; c < 3; c += 1) d[i + c] = d[i + c] * a + bg[c] * (1 - a); d[i + 3] = 255; }
  }, 'Layer › Transparency'],
];

export const MORE_FILTERS = [
  // ---- blur
  ['motionblur', 'Motion blur', [['length', 'Length (px)', 1, 200, 1, 20], ['angle', 'Angle', -180, 180, 1, 0]], (img, p) => {
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), n = Math.max(1, Math.round(p.length)), a = p.angle * Math.PI / 180, dx = Math.cos(a), dy = Math.sin(a);
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const acc = [0, 0, 0, 0];
      for (let i = 0; i < n; i += 1) { const t = i - n / 2, xx = clamp(Math.round(x + dx * t), 0, w - 1), yy = clamp(Math.round(y + dy * t), 0, hh - 1), o = (yy * w + xx) * 4; for (let c = 0; c < 4; c += 1) acc[c] += src[o + c]; }
      const o = (y * w + x) * 4; for (let c = 0; c < 4; c += 1) data[o + c] = acc[c] / n;
    }
    return img;
  }, 'Filters › Blur'],
  ['zoomblur', 'Zoom blur', [['amount', 'Amount', 1, 60, 1, 15], ['x', 'Centre x (%)', 0, 100, 1, 50], ['y', 'Centre y (%)', 0, 100, 1, 50]], (img, p) => {
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), cx = w * p.x / 100, cy = hh * p.y / 100, n = 12, k = p.amount / 100;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const acc = [0, 0, 0, 0];
      for (let i = 0; i < n; i += 1) { const t = 1 - k * i / n, xx = clamp(Math.round(cx + (x - cx) * t), 0, w - 1), yy = clamp(Math.round(cy + (y - cy) * t), 0, hh - 1), o = (yy * w + xx) * 4; for (let c = 0; c < 4; c += 1) acc[c] += src[o + c]; }
      const o = (y * w + x) * 4; for (let c = 0; c < 4; c += 1) data[o + c] = acc[c] / n;
    }
    return img;
  }, 'Filters › Blur'],
  ['selective', 'Selective blur (keeps the edges)', [['radius', 'Radius', 1, 10, 1, 3], ['delta', 'Colour difference', 1, 100, 1, 30]], (img, p) => {
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), r = p.radius, dl = p.delta;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const o = (y * w + x) * 4;
      for (let c = 0; c < 3; c += 1) {
        let s = 0, n = 0; const v0 = src[o + c];
        for (let dy = -r; dy <= r; dy += 1) for (let dx = -r; dx <= r; dx += 1) { const v = src[(clamp(y + dy, 0, hh - 1) * w + clamp(x + dx, 0, w - 1)) * 4 + c]; if (Math.abs(v - v0) <= dl) { s += v; n += 1; } }
        data[o + c] = s / n;
      }
    }
    return img;
  }, 'Filters › Blur'],
  ['median', 'Median', [['radius', 'Radius', 1, 5, 1, 2]], (img, p) => median(img, p.radius), 'Filters › Blur'],
  // ---- enhance
  ['highpass', 'High pass', [['radius', 'Radius', 1, 50, 0.5, 4], ['contrast', 'Contrast', 0.1, 5, 0.1, 1]], (img, p) => {
    const b = blur(copy(img), p.radius).data, d = img.data;
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) d[i + c] = 128 + (d[i + c] - b[i + c]) * p.contrast;
    return img;
  }, 'Filters › Enhance'],
  ['despeckle', 'Despeckle', [['radius', 'Radius', 1, 4, 1, 1]], (img, p) => median(img, p.radius), 'Filters › Enhance'],
  ['redeye', 'Red eye removal (in the selection)', [['threshold', 'Threshold', 0, 100, 1, 40]], (img, p) => {
    const d = img.data;
    for (let i = 0; i < d.length; i += 4) { const r = d[i], g = d[i + 1], b = d[i + 2]; if (r > (g + b) / 2 * (1 + p.threshold / 100)) d[i] = (g + b) / 2; }
    return img;
  }, 'Filters › Enhance'],
  ['deinterlace', 'Deinterlace', [['keep', 'Keep', 'choice', [['even', 'Even lines'], ['odd', 'Odd lines']], 'even']], (img, p) => {
    const { width: w, height: hh, data } = img, k = p.keep === 'odd' ? 1 : 0;
    for (let y = 0; y < hh; y += 1) if (y % 2 !== k) { const a = clamp(y - 1, 0, hh - 1), b = clamp(y + 1, 0, hh - 1); for (let x = 0; x < w * 4; x += 1) data[y * w * 4 + x] = (data[a * w * 4 + x] + data[b * w * 4 + x]) / 2; }
    return img;
  }, 'Filters › Enhance'],
  // ---- distorts
  ['lens', 'Lens distortion', [['main', 'Main', -100, 100, 1, 20], ['edge', 'Edge', -100, 100, 1, 0], ['zoom', 'Zoom', -100, 100, 1, 0]], (img, p) => {
    const w = img.width, hh = img.height, cx = w / 2, cy = hh / 2, R = Math.hypot(cx, cy), z = 1 - p.zoom / 200;
    return displace(img, (x, y) => { const dx = (x - cx) / R, dy = (y - cy) / R, r2 = dx * dx + dy * dy, k = (1 + p.main / 100 * r2 + p.edge / 100 * r2 * r2) * z; return [cx + dx * k * R, cy + dy * k * R]; });
  }, 'Filters › Distorts'],
  ['ripple', 'Ripple', [['amplitude', 'Amplitude', 0, 100, 1, 8], ['period', 'Period', 2, 400, 1, 40], ['vertical', 'Vertical (0 / 1)', 0, 1, 1, 0]], (img, p) => displace(img, (x, y) => (p.vertical
    ? [x, y + p.amplitude * Math.sin(2 * Math.PI * x / p.period)] : [x + p.amplitude * Math.sin(2 * Math.PI * y / p.period), y])), 'Filters › Distorts'],
  ['waves', 'Waves', [['amplitude', 'Amplitude', 0, 100, 1, 10], ['wavelength', 'Wavelength', 2, 400, 1, 30]], (img, p) => {
    const cx = img.width / 2, cy = img.height / 2;
    return displace(img, (x, y) => { const dx = x - cx, dy = y - cy, d = Math.hypot(dx, dy) || 1, s = p.amplitude * Math.sin(2 * Math.PI * d / p.wavelength); return [x + dx / d * s, y + dy / d * s]; });
  }, 'Filters › Distorts'],
  ['whirl', 'Whirl and pinch', [['whirl', 'Whirl (degrees)', -720, 720, 1, 90], ['pinch', 'Pinch', -100, 100, 1, 0], ['radius', 'Radius (%)', 1, 100, 1, 80]], (img, p) => {
    const cx = img.width / 2, cy = img.height / 2, R = Math.min(cx, cy) * p.radius / 100 * 1.4;
    return displace(img, (x, y) => {
      const dx = x - cx, dy = y - cy, d = Math.hypot(dx, dy);
      if (d >= R) return [x, y];
      const t = 1 - d / R, a = p.whirl * Math.PI / 180 * t * t, k = Math.pow(Math.sin(Math.PI / 2 * d / R), -p.pinch / 100) || 1;
      const sx = (dx * Math.cos(a) - dy * Math.sin(a)) * k, sy = (dx * Math.sin(a) + dy * Math.cos(a)) * k;
      return [cx + sx, cy + sy];
    });
  }, 'Filters › Distorts'],
  ['polar', 'Polar coordinates', [['to', 'Direction', 'choice', [['polar', 'To polar'], ['rect', 'From polar']], 'polar']], (img, p) => {
    const w = img.width, hh = img.height, cx = w / 2, cy = hh / 2, R = Math.min(cx, cy);
    return displace(img, p.to === 'polar' ? (x, y) => { const dx = x - cx, dy = y - cy, a = (Math.atan2(dy, dx) + Math.PI) / (2 * Math.PI), r = Math.hypot(dx, dy) / R; return [a * (w - 1), r * (hh - 1)]; }
      : (x, y) => { const a = x / w * 2 * Math.PI - Math.PI, r = y / hh * R; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
  }, 'Filters › Distorts'],
  ['spherize', 'Spherize', [['amount', 'Amount', -100, 100, 1, 50]], (img, p) => {
    const cx = img.width / 2, cy = img.height / 2, R = Math.min(cx, cy);
    return displace(img, (x, y) => { const dx = (x - cx) / R, dy = (y - cy) / R, r = Math.hypot(dx, dy); if (r >= 1 || !r) return [x, y]; const nr = Math.pow(r, 1 + p.amount / 100); return [cx + dx / r * nr * R, cy + dy / r * nr * R]; });
  }, 'Filters › Distorts'],
  ['kaleidoscope', 'Kaleidoscope', [['segments', 'Mirrors', 2, 24, 1, 6], ['angle', 'Angle', 0, 360, 1, 0]], (img, p) => {
    const cx = img.width / 2, cy = img.height / 2, seg = 2 * Math.PI / p.segments, a0 = p.angle * Math.PI / 180;
    return displace(img, (x, y) => { const dx = x - cx, dy = y - cy, r = Math.hypot(dx, dy); let a = Math.atan2(dy, dx) - a0; a = ((a % seg) + seg) % seg; if (a > seg / 2) a = seg - a; return [cx + r * Math.cos(a + a0), cy + r * Math.sin(a + a0)]; });
  }, 'Filters › Distorts'],
  ['shift', 'Shift (random lines)', [['amount', 'Amount (px)', 1, 100, 1, 6], ['vertical', 'Columns (0 / 1)', 0, 1, 1, 0]], (img, p) => {
    const offs = Array.from({ length: Math.max(img.width, img.height) }, () => (Math.random() - 0.5) * 2 * p.amount);
    return displace(img, (x, y) => (p.vertical ? [x, clamp(y + offs[x], 0, img.height - 1)] : [clamp(x + offs[y], 0, img.width - 1), y]));
  }, 'Filters › Distorts'],
  ['newsprint', 'Newsprint (halftone)', [['size', 'Dot size (px)', 3, 40, 1, 8], ['angle', 'Angle', 0, 90, 1, 45]], (img, p) => {
    const { width: w, height: hh, data } = img, a = p.angle * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a), s = p.size;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const o = (y * w + x) * 4, u = (x * ca + y * sa) / s, v = (-x * sa + y * ca) / s, fu = u - Math.floor(u) - 0.5, fv = v - Math.floor(v) - 0.5;
      const dark = 1 - lum(data[o], data[o + 1], data[o + 2]) / 255, rr = Math.sqrt(dark) * 0.7, ink = Math.hypot(fu, fv) < rr ? 0 : 255;
      data[o] = data[o + 1] = data[o + 2] = ink;
    }
    return img;
  }, 'Filters › Distorts'],
  ['engrave', 'Engrave', [['height', 'Line height (px)', 2, 30, 1, 6]], (img, p) => {
    const { width: w, height: hh, data } = img, hgt = p.height;
    for (let y0 = 0; y0 < hh; y0 += hgt) for (let x = 0; x < w; x += 1) {
      let s = 0, n = 0;
      for (let y = y0; y < Math.min(hh, y0 + hgt); y += 1) { const o = (y * w + x) * 4; s += lum(data[o], data[o + 1], data[o + 2]); n += 1; }
      const ink = Math.round((1 - s / n / 255) * hgt);
      for (let y = y0; y < Math.min(hh, y0 + hgt); y += 1) { const o = (y * w + x) * 4; data[o] = data[o + 1] = data[o + 2] = y - y0 < ink ? 0 : 255; }
    }
    return img;
  }, 'Filters › Distorts'],
  ['tileglass', 'Glass tiles', [['size', 'Tile (px)', 4, 120, 1, 24]], (img, p) => displace(img, (x, y) => { const s = p.size, tx = x % s, ty = y % s; return [x + (tx - s / 2) * 0.6, y + (ty - s / 2) * 0.6]; }), 'Filters › Distorts'],
  // ---- light and shadow
  ['longshadow', 'Long shadow', [['length', 'Length (px)', 1, 400, 1, 60], ['angle', 'Angle', -180, 180, 1, 45], ['colour', 'Colour', 'colour', '#000000'], ['opacity', 'Opacity (%)', 0, 100, 1, 50]], (img, p) => {
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), a = p.angle * Math.PI / 180, dx = Math.cos(a), dy = Math.sin(a), col = hexRgb(p.colour), sh = new Float32Array(w * hh);
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      let m = 0;
      for (let t = 1; t <= p.length; t += 1) { const xx = Math.round(x - dx * t), yy = Math.round(y - dy * t); if (xx < 0 || yy < 0 || xx >= w || yy >= hh) break; m = Math.max(m, src[(yy * w + xx) * 4 + 3]); if (m >= 255) break; }
      sh[y * w + x] = m / 255 * p.opacity / 100;
    }
    for (let j = 0, i = 0; j < sh.length; j += 1, i += 4) {
      const a1 = src[i + 3] / 255, a2 = sh[j] * (1 - a1), oa = a1 + a2;
      if (oa > 0) for (let c = 0; c < 3; c += 1) data[i + c] = (src[i + c] * a1 + col[c] * a2) / oa;
      data[i + 3] = oa * 255;
    }
    return img;
  }, 'Filters › Light and shadow'],
  ['flare', 'Lens flare', [['x', 'x (%)', 0, 100, 1, 70], ['y', 'y (%)', 0, 100, 1, 30], ['size', 'Size (%)', 1, 100, 1, 25]], (img, p) => {
    const { width: w, height: hh, data } = img, cx = w * p.x / 100, cy = hh * p.y / 100, R = Math.min(w, hh) * p.size / 100;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const d = Math.hypot(x - cx, y - cy) / R, glow = Math.exp(-d * d * 3) + 0.25 * Math.exp(-Math.pow(d - 1.2, 2) * 60), o = (y * w + x) * 4;
      data[o] += 255 * glow; data[o + 1] += 240 * glow; data[o + 2] += 200 * glow;
    }
    return img;
  }, 'Filters › Light and shadow'],
  ['softglow', 'Soft glow', [['radius', 'Radius', 1, 50, 1, 10], ['brightness', 'Brightness', 0, 100, 1, 60]], (img, p) => {
    const b = blur(copy(img), p.radius).data, d = img.data, k = p.brightness / 100;
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) d[i + c] = 255 - (255 - d[i + c]) * (255 - b[i + c] * k) / 255;
    return img;
  }, 'Filters › Light and shadow'],
  // ---- noise
  ['hsvnoise', 'HSV noise', [['hue', 'Hue', 0, 180, 1, 10], ['saturation', 'Saturation', 0, 100, 1, 10], ['value', 'Value', 0, 100, 1, 10]], (img, p) => {
    const d = img.data;
    for (let i = 0; i < d.length; i += 4) {
      const [h, s, l] = rgb2hsl(d[i], d[i + 1], d[i + 2]);
      const [r, g, b] = hsl2rgb((h + (Math.random() - 0.5) * p.hue / 180 + 1) % 1, clamp(s + (Math.random() - 0.5) * p.saturation / 50, 0, 1), clamp(l + (Math.random() - 0.5) * p.value / 50, 0, 1));
      d[i] = r; d[i + 1] = g; d[i + 2] = b;
    }
    return img;
  }, 'Filters › Noise'],
  ['hurl', 'Hurl (random pixels)', [['amount', 'Amount (%)', 1, 100, 1, 10]], (img, p) => {
    const d = img.data;
    for (let i = 0; i < d.length; i += 4) if (Math.random() * 100 < p.amount) { d[i] = Math.random() * 255; d[i + 1] = Math.random() * 255; d[i + 2] = Math.random() * 255; }
    return img;
  }, 'Filters › Noise'],
  ['spread', 'Spread', [['amount', 'Amount (px)', 1, 50, 1, 5]], (img, p) => displace(img, (x, y) => [clamp(x + (Math.random() - 0.5) * 2 * p.amount, 0, img.width - 1), clamp(y + (Math.random() - 0.5) * 2 * p.amount, 0, img.height - 1)]), 'Filters › Noise'],
  ['slur', 'Slur', [['amount', 'Amount (%)', 1, 100, 1, 20]], (img, p) => displace(img, (x, y) => (Math.random() * 100 < p.amount ? [clamp(x + Math.round(Math.random() * 2 - 1), 0, img.width - 1), Math.max(0, y - 1)] : [x, y])), 'Filters › Noise'],
  // ---- edges
  ['laplace', 'Laplace', [], (img) => convolve(img, [0, 1, 0, 1, -4, 1, 0, 1, 0], 1, 128), 'Filters › Edge detect'],
  ['dog', 'Difference of Gaussians', [['r1', 'Radius 1', 0.5, 20, 0.5, 1], ['r2', 'Radius 2', 1, 40, 0.5, 3], ['invert', 'Dark lines (0 / 1)', 0, 1, 1, 1]], (img, p) => {
    const a = blur(copy(img), p.r1).data, b = blur(copy(img), p.r2).data, d = img.data;
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) { const v = clamp((a[i + c] - b[i + c]) * 4 + (p.invert ? 0 : 0)); d[i + c] = p.invert ? 255 - v : v; }
    return img;
  }, 'Filters › Edge detect'],
  ['neon', 'Neon', [['radius', 'Radius', 0.5, 10, 0.5, 2], ['amount', 'Intensity', 1, 10, 0.5, 3]], (img, p) => {
    const b = blur(copy(img), p.radius).data, d = img.data;
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c += 1) d[i + c] = Math.abs(d[i + c] - b[i + c]) * p.amount * 4;
    return img;
  }, 'Filters › Edge detect'],
  // ---- generic
  ['convolution', 'Convolution matrix', [['k1', 'k₁', -10, 10, 0.1, 0], ['k2', 'k₂', -10, 10, 0.1, -1], ['k3', 'k₃', -10, 10, 0.1, 0], ['k4', 'k₄', -10, 10, 0.1, -1], ['k5', 'k₅ (centre)', -10, 10, 0.1, 5],
    ['k6', 'k₆', -10, 10, 0.1, -1], ['k7', 'k₇', -10, 10, 0.1, 0], ['k8', 'k₈', -10, 10, 0.1, -1], ['k9', 'k₉', -10, 10, 0.1, 0], ['divisor', 'Divisor', -20, 20, 0.1, 1], ['offset', 'Offset', -255, 255, 1, 0]], (img, p) =>
    convolve(img, [p.k1, p.k2, p.k3, p.k4, p.k5, p.k6, p.k7, p.k8, p.k9], p.divisor || 1, p.offset), 'Filters › Generic'],
  ['dilate', 'Dilate (lighter grows)', [['radius', 'Radius', 1, 10, 1, 1]], (img, p) => morph(img, p.radius, true), 'Filters › Generic'],
  ['erode', 'Erode (darker grows)', [['radius', 'Radius', 1, 10, 1, 1]], (img, p) => morph(img, p.radius, false), 'Filters › Generic'],
  // ---- artistic
  ['cartoon', 'Cartoon', [['radius', 'Line size', 1, 20, 0.5, 4], ['darkness', 'Darkness', 0, 100, 1, 40], ['levels', 'Colour levels', 2, 12, 1, 6]], (img, p) => {
    const b = blur(copy(img), p.radius).data, d = img.data, n = p.levels - 1;
    for (let i = 0; i < d.length; i += 4) {
      const y = lum(d[i], d[i + 1], d[i + 2]), yb = lum(b[i], b[i + 1], b[i + 2]), edge = y < yb * (1 - p.darkness / 400) ? 0.15 : 1;
      for (let c = 0; c < 3; c += 1) d[i + c] = Math.round(d[i + c] / 255 * n) / n * 255 * edge;
    }
    return img;
  }, 'Filters › Artistic'],
  ['oilify', 'Oil painting', [['radius', 'Brush size', 1, 8, 1, 3], ['levels', 'Intensities', 4, 64, 1, 20]], (img, p) => {
    const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), r = p.radius, L = p.levels;
    const cnt = new Uint32Array(L), sum = new Float64Array(L * 3);
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      cnt.fill(0); sum.fill(0);
      for (let dy = -r; dy <= r; dy += 1) for (let dx = -r; dx <= r; dx += 1) {
        const o = (clamp(y + dy, 0, hh - 1) * w + clamp(x + dx, 0, w - 1)) * 4, k = Math.min(L - 1, Math.floor(lum(src[o], src[o + 1], src[o + 2]) / 256 * L));
        cnt[k] += 1; sum[k * 3] += src[o]; sum[k * 3 + 1] += src[o + 1]; sum[k * 3 + 2] += src[o + 2];
      }
      let best = 0; for (let k = 1; k < L; k += 1) if (cnt[k] > cnt[best]) best = k;
      const o = (y * w + x) * 4; data[o] = sum[best * 3] / cnt[best]; data[o + 1] = sum[best * 3 + 1] / cnt[best]; data[o + 2] = sum[best * 3 + 2] / cnt[best];
    }
    return img;
  }, 'Filters › Artistic'],
  ['photocopy', 'Photocopy', [['radius', 'Sharpness', 1, 30, 0.5, 8], ['threshold', 'Threshold', 0.5, 1, 0.01, 0.92]], (img, p) => {
    const b = blur(copy(img), p.radius).data, d = img.data;
    for (let i = 0; i < d.length; i += 4) { const v = lum(d[i], d[i + 1], d[i + 2]) < lum(b[i], b[i + 1], b[i + 2]) * p.threshold ? 0 : 255; d[i] = d[i + 1] = d[i + 2] = v; }
    return img;
  }, 'Filters › Artistic'],
  ['pencilsketch', 'Pencil drawing', [['radius', 'Radius', 1, 30, 0.5, 6]], (img, p) => {
    const d = img.data, inv = copy(img);
    for (let i = 0; i < d.length; i += 4) { const y = lum(d[i], d[i + 1], d[i + 2]); d[i] = d[i + 1] = d[i + 2] = y; inv.data[i] = inv.data[i + 1] = inv.data[i + 2] = 255 - y; }
    blur(inv, p.radius);
    for (let i = 0; i < d.length; i += 4) { const v = Math.min(255, d[i] * 255 / Math.max(1, 255 - inv.data[i])); d[i] = d[i + 1] = d[i + 2] = v; }
    return img;
  }, 'Filters › Artistic'],
  // ---- decor and map
  ['border', 'Border', [['size', 'Width (px)', 1, 200, 1, 12], ['colour', 'Colour', 'colour', '#000000']], (img, p) => {
    const { width: w, height: hh, data } = img, c = hexRgb(p.colour), s = p.size;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) if (x < s || y < s || x >= w - s || y >= hh - s) { const o = (y * w + x) * 4; data[o] = c[0]; data[o + 1] = c[1]; data[o + 2] = c[2]; data[o + 3] = 255; }
    return img;
  }, 'Filters › Decor'],
  ['roundcorners', 'Round corners', [['radius', 'Radius (px)', 1, 400, 1, 24]], (img, p) => {
    const { width: w, height: hh, data } = img, r = p.radius;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const cx = x < r ? r : x >= w - r ? w - r - 1 : x, cy = y < r ? r : y >= hh - r ? hh - r - 1 : y, d = Math.hypot(x - cx, y - cy);
      if (d > r) data[(y * w + x) * 4 + 3] *= Math.max(0, 1 - (d - r));
    }
    return img;
  }, 'Filters › Decor'],
  ['tile', 'Tile', [['nx', 'Across', 1, 12, 1, 2], ['ny', 'Down', 1, 12, 1, 2]], (img, p) => displace(img, (x, y) => [(x * p.nx) % img.width, (y * p.ny) % img.height]), 'Filters › Map'],
  ['mirror', 'Mirror half', [['side', 'Keep', 'choice', [['left', 'Left half'], ['right', 'Right half'], ['top', 'Top half'], ['bottom', 'Bottom half']], 'left']], (img, p) => {
    const w = img.width, hh = img.height;
    return displace(img, (x, y) => ({ left: [x < w / 2 ? x : w - 1 - x, y], right: [x >= w / 2 ? x : w - 1 - x, y], top: [x, y < hh / 2 ? y : hh - 1 - y], bottom: [x, y >= hh / 2 ? y : hh - 1 - y] }[p.side]));
  }, 'Filters › Map'],
  // ---- render (replace the layer, or the selection)
  ['checker', 'Checkerboard', [['size', 'Square (px)', 2, 400, 1, 32], ['a', 'Colour 1', 'colour', '#ffffff'], ['b', 'Colour 2', 'colour', '#000000']], (img, p) => {
    const { width: w, height: hh, data } = img, A = hexRgb(p.a), Bc = hexRgb(p.b);
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) { const c = (Math.floor(x / p.size) + Math.floor(y / p.size)) % 2 ? Bc : A, o = (y * w + x) * 4; data[o] = c[0]; data[o + 1] = c[1]; data[o + 2] = c[2]; data[o + 3] = 255; }
    return img;
  }, 'Filters › Render'],
  ['grid', 'Grid', [['spacing', 'Spacing (px)', 4, 400, 1, 40], ['width', 'Line width', 1, 20, 1, 1], ['colour', 'Colour', 'colour', '#000000']], (img, p) => {
    const { width: w, height: hh, data } = img, c = hexRgb(p.colour);
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) if (x % p.spacing < p.width || y % p.spacing < p.width) { const o = (y * w + x) * 4; data[o] = c[0]; data[o + 1] = c[1]; data[o + 2] = c[2]; data[o + 3] = 255; }
    return img;
  }, 'Filters › Render'],
  ['plasma', 'Plasma (clouds)', [['scale', 'Size', 4, 400, 1, 80], ['seed', 'Seed', 1, 999, 1, 7], ['colour', 'In colour (0 / 1)', 0, 1, 1, 1]], (img, p) => {
    const { width: w, height: hh, data } = img, n = [noise2(p.seed), noise2(p.seed + 11), noise2(p.seed + 23)];
    const fbm = (f, x, y) => { let v = 0, a = 0.5, s = 1; for (let o = 0; o < 5; o += 1) { v += a * f(x * s, y * s); a /= 2; s *= 2; } return v; };
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const o = (y * w + x) * 4, X = x / p.scale, Y = y / p.scale;
      if (p.colour) for (let c = 0; c < 3; c += 1) data[o + c] = fbm(n[c], X, Y) * 255 * 1.1;
      else data[o] = data[o + 1] = data[o + 2] = fbm(n[0], X, Y) * 255 * 1.1;
      data[o + 3] = 255;
    }
    return img;
  }, 'Filters › Render'],
  ['solid', 'Fill with a colour', [['colour', 'Colour', 'colour', '#ffffff']], (img, p) => {
    const d = img.data, c = hexRgb(p.colour);
    for (let i = 0; i < d.length; i += 4) { d[i] = c[0]; d[i + 1] = c[1]; d[i + 2] = c[2]; d[i + 3] = 255; }
    return img;
  }, 'Filters › Render'],
];
