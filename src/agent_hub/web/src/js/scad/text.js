// 0.26: the outlines of letters for text() in a model: Liberation Sans (regular and bold), read with opentype.js.
/** ``load(name)`` gives the bytes of a font file; returns font(text, options) → contours [[x, y] …] */
export async function makeFont(load, opentype) {
  const parse = async (n) => { const d = await load(n); return opentype.parse(d.buffer ? d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength) : d); };
  const regular = await parse('LiberationSans-Regular.ttf');
  const bold = await parse('LiberationSans-Bold.ttf').catch(() => regular);
  return (text, { size = 10, bold: b = false, spacing = 1, halign = 'left', valign = 'baseline', steps = 6 } = {}) => {
    const f = b ? bold : regular;
    const em = size * 100 / 72;
    const k = em / f.unitsPerEm;
    const rings = [];
    let x = 0;
    for (const g of f.stringToGlyphs(String(text))) {
      const path = g.getPath(0, 0, f.unitsPerEm);
      let ring = []; let px = 0; let py = 0;
      const at = (a, c) => ring.push([x + a * k, -c * k]);
      const end = () => { if (ring.length > 2) rings.push(ring); ring = []; };
      for (const c of path.commands) {
        if (c.type === 'M') { end(); at(c.x, c.y); }
        else if (c.type === 'L') at(c.x, c.y);
        else if (c.type === 'Q') for (let i = 1; i <= steps; i++) { const t = i / steps; const s = 1 - t; at(s * s * px + 2 * s * t * c.x1 + t * t * c.x, s * s * py + 2 * s * t * c.y1 + t * t * c.y); }
        else if (c.type === 'C') for (let i = 1; i <= steps; i++) { const t = i / steps; const s = 1 - t; at(s ** 3 * px + 3 * s * s * t * c.x1 + 3 * s * t * t * c.x2 + t ** 3 * c.x, s ** 3 * py + 3 * s * s * t * c.y1 + 3 * s * t * t * c.y2 + t ** 3 * c.y); }
        else if (c.type === 'Z') end();
        if (c.x !== undefined) { px = c.x; py = c.y; }
      }
      end();
      x += (g.advanceWidth || 0) * k * spacing;
    }
    const ys = rings.flat().map((p) => p[1]);
    const lo = Math.min(0, ...ys); const hi = Math.max(0, ...ys);
    const dx = halign === 'center' ? -x / 2 : halign === 'right' ? -x : 0;
    const dy = valign === 'top' ? -hi : valign === 'center' ? -(hi + lo) / 2 : valign === 'bottom' ? -lo : 0;
    // the outer rings turn one way and the holes the other; this makes the outer ones positive
    const area = (r) => r.reduce((s, p, i) => { const q = r[(i + 1) % r.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0);
    const big = rings.reduce((m, r) => (Math.abs(area(r)) > Math.abs(m) ? area(r) : m), 0);
    return rings.map((r) => (big < 0 ? r.slice().reverse() : r).map((p) => [p[0] + dx, p[1] + dy]));
  };
}
export const needsText = (src) => /\btext\s*\(/.test(src);
