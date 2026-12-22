// 0.26: a picture of a model without a screen (for Mona and the start screen): a small z-buffer renderer.
const DIRS = { iso: [1, -1, 0.8], front: [0, -1, 0], back: [0, 1, 0], top: [0, 0, 1], right: [1, 0, 0], left: [-1, 0, 0], bottom: [0, 0, -1] };
/** bodies: [{vertices, triangles, color}] → {width, height, data: RGB bytes} */
export function draw(bodies, view = 'iso', width = 640, height = 480, background = [250, 250, 250]) {
  const S = 2; const W = width * S; const H = height * S;
  const norm = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const d = norm(DIRS[view] || DIRS.iso);
  const right = norm(cross(Math.abs(d[2]) > 0.99 ? [0, d[2] > 0 ? 1 : -1, 0] : [0, 0, 1], d)); const up = cross(d, right);
  let [x0, x1, y0, y1] = [Infinity, -Infinity, Infinity, -Infinity];
  const pts = bodies.map((b) => { const n = b.vertices.length / 3; const p = new Float32Array(n * 3); for (let i = 0; i < n; i++) { const v = [b.vertices[i * 3], b.vertices[i * 3 + 1], b.vertices[i * 3 + 2]]; const f = (a) => a[0] * v[0] + a[1] * v[1] + a[2] * v[2]; const x = f(right); const y = f(up); p[i * 3] = x; p[i * 3 + 1] = y; p[i * 3 + 2] = f(d); x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); } return p; });
  const k = 0.86 * Math.min(W / Math.max(1e-6, x1 - x0), H / Math.max(1e-6, y1 - y0));
  const cx = (x0 + x1) / 2; const cy = (y0 + y1) / 2;
  const z = new Float32Array(W * H).fill(-Infinity); const rgb = new Float32Array(W * H * 3);
  for (let i = 0; i < W * H; i++) for (let c = 0; c < 3; c++) rgb[i * 3 + c] = background[c];
  const light = norm([-0.35, 0.55, 0.75]);
  bodies.forEach((b, bi) => {
    const p = pts[bi]; const col = /^#[0-9a-f]{6}$/i.test(b.color || '') ? [1, 3, 5].map((i) => parseInt(b.color.slice(i, i + 2), 16)) : [196, 196, 200];
    for (let i = 0; i < b.triangles.length; i += 3) {
      const v = [0, 1, 2].map((q) => { const j = b.triangles[i + q] * 3; return [(p[j] - cx) * k + W / 2, H / 2 - (p[j + 1] - cy) * k, p[j + 2] * k]; });
      const u = v[1].map((x, q) => x - v[0][q]); const w = v[2].map((x, q) => x - v[0][q]);
      const n = norm(cross(u, w)).map((x, q) => (q === 0 ? x : q === 1 ? -x : x)); if (n[2] === 0) continue;
      const s = n[2] < 0 ? -1 : 1; const shade = 0.42 + 0.62 * Math.max(0, s * (n[0] * light[0] + n[1] * light[1] + n[2] * light[2]));
      const a = u[0] * w[1] - u[1] * w[0]; if (Math.abs(a) < 1e-9) continue;
      const xa = Math.max(0, Math.floor(Math.min(v[0][0], v[1][0], v[2][0]))); const xb = Math.min(W - 1, Math.ceil(Math.max(v[0][0], v[1][0], v[2][0])));
      const ya = Math.max(0, Math.floor(Math.min(v[0][1], v[1][1], v[2][1]))); const yb = Math.min(H - 1, Math.ceil(Math.max(v[0][1], v[1][1], v[2][1])));
      for (let y = ya; y <= yb; y++) for (let x = xa; x <= xb; x++) {
        const qx = x + 0.5 - v[0][0]; const qy = y + 0.5 - v[0][1];
        const s1 = (qx * w[1] - qy * w[0]) / a; const s2 = (qy * u[0] - qx * u[1]) / a; if (s1 < 0 || s2 < 0 || s1 + s2 > 1) continue;
        const zz = v[0][2] + s1 * u[2] + s2 * w[2]; const at = y * W + x; if (zz <= z[at]) continue;
        z[at] = zz; for (let c = 0; c < 3; c++) rgb[at * 3 + c] = Math.min(255, 14 + col[c] * shade);
      }
    }
  });
  const data = new Uint8Array(width * height * 3);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) for (let c = 0; c < 3; c++) { let s = 0; for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) s += rgb[((y * S + j) * W + x * S + i) * 3 + c]; data[(y * width + x) * 3 + c] = s / (S * S); }
  return { width, height, data };
}
