// 0.26: the model language — building. Walks the tree of lang.js and makes solids with the Manifold library (exact
// unions and cuts, fast enough to rebuild while a slider moves). Runs in a worker of the page and, for Mona, on the
// computer of the engine (cli.js): the same model everywhere. A model can only compute and build shapes.
import { ModelError, parse } from './lang.js';

const NAMED = 'aliceblue f0f8ff antiquewhite faebd7 aqua 00ffff aquamarine 7fffd4 azure f0ffff beige f5f5dc bisque ffe4c4 black 000000 blanchedalmond ffebcd blue 0000ff blueviolet 8a2be2 brown a52a2a burlywood deb887 cadetblue 5f9ea0 chartreuse 7fff00 chocolate d2691e coral ff7f50 cornflowerblue 6495ed cornsilk fff8dc crimson dc143c cyan 00ffff darkblue 00008b darkcyan 008b8b darkgoldenrod b8860b darkgray a9a9a9 darkgreen 006400 darkgrey a9a9a9 darkkhaki bdb76b darkmagenta 8b008b darkolivegreen 556b2f darkorange ff8c00 darkorchid 9932cc darkred 8b0000 darksalmon e9967a darkseagreen 8fbc8f darkslateblue 483d8b darkslategray 2f4f4f darkslategrey 2f4f4f darkturquoise 00ced1 darkviolet 9400d3 deeppink ff1493 deepskyblue 00bfff dimgray 696969 dimgrey 696969 dodgerblue 1e90ff firebrick b22222 floralwhite fffaf0 forestgreen 228b22 fuchsia ff00ff gainsboro dcdcdc ghostwhite f8f8ff gold ffd700 goldenrod daa520 gray 808080 green 008000 greenyellow adff2f grey 808080 honeydew f0fff0 hotpink ff69b4 indianred cd5c5c indigo 4b0082 ivory fffff0 khaki f0e68c lavender e6e6fa lavenderblush fff0f5 lawngreen 7cfc00 lemonchiffon fffacd lightblue add8e6 lightcoral f08080 lightcyan e0ffff lightgoldenrodyellow fafad2 lightgray d3d3d3 lightgreen 90ee90 lightgrey d3d3d3 lightpink ffb6c1 lightsalmon ffa07a lightseagreen 20b2aa lightskyblue 87cefa lightslategray 778899 lightslategrey 778899 lightsteelblue b0c4de lightyellow ffffe0 lime 00ff00 limegreen 32cd32 linen faf0e6 magenta ff00ff maroon 800000 mediumaquamarine 66cdaa mediumblue 0000cd mediumorchid ba55d3 mediumpurple 9370db mediumseagreen 3cb371 mediumslateblue 7b68ee mediumspringgreen 00fa9a mediumturquoise 48d1cc mediumvioletred c71585 midnightblue 191970 mintcream f5fffa mistyrose ffe4e1 moccasin ffe4b5 navajowhite ffdead navy 000080 oldlace fdf5e6 olive 808000 olivedrab 6b8e23 orange ffa500 orangered ff4500 orchid da70d6 palegoldenrod eee8aa palegreen 98fb98 paleturquoise afeeee palevioletred db7093 papayawhip ffefd5 peachpuff ffdab9 peru cd853f pink ffc0cb plum dda0dd powderblue b0e0e6 purple 800080 rebeccapurple 663399 red ff0000 rosybrown bc8f8f royalblue 4169e1 saddlebrown 8b4513 salmon fa8072 sandybrown f4a460 seagreen 2e8b57 seashell fff5ee sienna a0522d silver c0c0c0 skyblue 87ceeb slateblue 6a5acd slategray 708090 slategrey 708090 snow fffafa springgreen 00ff7f steelblue 4682b4 tan d2b48c teal 008080 thistle d8bfd8 tomato ff6347 turquoise 40e0d0 violet ee82ee wheat f5deb3 white ffffff whitesmoke f5f5f5 yellow ffff00 yellowgreen 9acd32';
let named = null;
export function colorHex(c) {
  if (Array.isArray(c)) return '#' + c.slice(0, 3).map((x) => Math.round(Math.max(0, Math.min(1, Number(x) || 0)) * 255).toString(16).padStart(2, '0')).join('');
  if (typeof c !== 'string') return null;
  const s = c.trim().toLowerCase();
  if (/^#[0-9a-f]{3,4}$/.test(s)) return '#' + [...s.slice(1, 4)].map((x) => x + x).join('');
  if (/^#[0-9a-f]{6}([0-9a-f]{2})?$/.test(s)) return s.slice(0, 7);
  if (!named) { named = {}; const w = NAMED.split(' '); for (let i = 0; i < w.length; i += 2) named[w[i]] = '#' + w[i + 1]; }
  return named[s] || null;
}

const RAD = Math.PI / 180;
const snap = (x) => { const r = Math.round(x * 2) / 2; return Math.abs(x - r) < 1e-15 ? r : x; };
const sind = (d) => { const m = ((d % 360) + 360) % 360; return m % 90 === 0 ? [0, 1, 0, -1][m / 90] : snap(Math.sin(m * RAD)); };
const cosd = (d) => sind(d + 90);
const isNum = (x) => typeof x === 'number';
const isVec = Array.isArray;
class Range { constructor(a, step, b) { this.a = a; this.s = step; this.b = b; } count() { if (![this.a, this.b, this.s].every(Number.isFinite) || this.s === 0) return 0; return Math.max(0, Math.floor((this.b - this.a) / this.s + 1e-9) + 1); } list() { const n = this.count(); if (n > 1000000) throw new ModelError('this range has too many values'); const o = new Array(n); for (let i = 0; i < n; i++) o[i] = this.a + i * this.s; return o; } }
class Fn { constructor(params, body, scope) { this.params = params; this.body = body; this.scope = scope; } }
const truthy = (v) => !(v === undefined || v === false || v === 0 || v === '' || (isVec(v) && !v.length));
function equal(a, b) {
  if (a === b) return true;
  if (isVec(a) && isVec(b)) return a.length === b.length && a.every((x, i) => equal(x, b[i]));
  if (a instanceof Range && b instanceof Range) return a.a === b.a && a.s === b.s && a.b === b.b;
  return false;
}
const numText = (n) => { if (Number.isNaN(n)) return 'nan'; if (!Number.isFinite(n)) return n > 0 ? 'inf' : '-inf'; if (n === 0) return '0'; const s = Number(n.toPrecision(6)); return Math.abs(s) >= 1e6 || Math.abs(s) < 1e-5 ? s.toExponential().replace(/e([+-])(\d)$/, 'e$10$2') : String(s); };
export function show(v, inner = false) {
  if (v === undefined) return 'undef';
  if (isNum(v)) return numText(v);
  if (typeof v === 'string') return inner ? `"${v}"` : v;
  if (isVec(v)) return '[' + v.map((x) => show(x, true)).join(', ') + ']';
  if (v instanceof Range) return `[${numText(v.a)} : ${numText(v.s)} : ${numText(v.b)}]`;
  if (v instanceof Fn) return 'function';
  return String(v);
}

class Scope {
  constructor(up) { this.vars = new Map(); this.fns = null; this.mods = null; this.up = up; }
  find(kind, name) { for (let s = this; s; s = s.up) { const m = s[kind]; if (m && m.has(name)) return { scope: s, value: m.get(name) }; } return null; }
}

// ---- 4 × 4 matrices, columns first
const I4 = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
const mul4 = (a, b) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
const trans4 = (x, y, z) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];
const scale4 = (x, y, z) => [x, 0, 0, 0, 0, y, 0, 0, 0, 0, z, 0, 0, 0, 0, 1];
function axis4(deg, v) {
  const l = Math.hypot(...v);
  if (!l) return I4;
  const [x, y, z] = v.map((e) => e / l);
  const c = cosd(deg); const s = sind(deg); const t = 1 - c;
  return [t * x * x + c, t * x * y + s * z, t * x * z - s * y, 0, t * x * y - s * z, t * y * y + c, t * y * z + s * x, 0, t * x * z + s * y, t * y * z - s * x, t * z * z + c, 0, 0, 0, 0, 1];
}
const mat3 = (m) => [m[0], m[1], 0, m[4], m[5], 0, m[12], m[13], 1];

/** Build a model. ``K`` is the ready Manifold module; ``files`` maps a file name to a mesh {vertices, triangles};
 *  ``font`` gives the outlines of a text; ``values`` replaces parameters of the same name. */
export function build(source, K, { values = {}, files = {}, sources = {}, font = null, seconds = 40, flatView = true } = {}) {
  const { Manifold, CrossSection, Mesh } = K;
  const arena = [];
  const keep = (g) => { arena.push(g); return g; };
  const log = [];
  const warnings = [];
  const warn = (text, line) => { const t = line ? `line ${line}: ${text}` : text; if (warnings.length < 60 && !warnings.includes(t)) warnings.push(t); };
  const t0 = Date.now();
  let steps = 0;
  const tick = () => { if ((++steps & 4095) === 0 && Date.now() - t0 > seconds * 1000) throw new ModelError(`stopped after ${seconds} s: this model takes too long (fewer segments or repeats?)`); };
  let rooted = null;
  const NONE = { dim: 0, items: [] };

  // ================================================================ values
  function ev(e, c) {
    tick();
    switch (e.k) {
      case 'lit': return e.v;
      case 'var': return lookup(e.name, c, e.line);
      case 'vec': { const o = []; for (const it of e.items) element(it, c, o); return o; }
      case 'range': { const a = ev(e.a, c); const b = ev(e.b, c); const s = e.step ? ev(e.step, c) : 1; return [a, b, s].every(isNum) ? new Range(a, s, b) : undefined; }
      case 'un': { const a = ev(e.a, c); if (e.op === '!') return !truthy(a); if (e.op === '~') return isNum(a) ? ~a : undefined; const neg = (x) => (isNum(x) ? (e.op === '-' ? -x : x) : isVec(x) ? x.map(neg) : undefined); return neg(a); }
      case 'bin': return binary(e, c);
      case 'if': return truthy(ev(e.c, c)) ? ev(e.a, c) : ev(e.b, c);
      case 'index': {
        const a = ev(e.a, c); const i = ev(e.i, c);
        if (!isNum(i) || a === undefined) return undefined;
        if (a instanceof Range) return [a.a, a.s, a.b][i];
        const k = Math.trunc(i);
        return typeof a === 'string' ? [...a][k] : isVec(a) ? a[k] : undefined;
      }
      case 'member': {
        const a = ev(e.a, c);
        if (a instanceof Range) return { begin: a.a, step: a.s, end: a.b }[e.name];
        if (!isVec(a)) return undefined;
        const at = (ch) => a[{ x: 0, y: 1, z: 2, w: 3, r: 0, g: 1, b: 2, a: 3 }[ch]];
        return e.name.length === 1 ? at(e.name) : [...e.name].map(at);
      }
      case 'call': return call(e, c);
      case 'let': return ev(e.body, letScope(e.args, c));
      case 'lambda': return new Fn(e.params, e.body, c.s);
      case 'assert': check(e, c); return e.body ? ev(e.body, c) : undefined;
      case 'echo': say(e, c); return e.body ? ev(e.body, c) : undefined;
      default: throw new ModelError('unknown expression ' + e.k, e.line);
    }
  }
  function lookup(name, c, line) {
    if (name[0] === '$') { for (let d = c.d; d; d = d.up) if (d.vars.has(name)) return d.vars.get(name); return undefined; }
    const f = c.s.find('vars', name);
    if (f) return f.value;
    if (name === 'PI') return Math.PI;
    if (name === 'INF' || name === 'inf') return Infinity;
    warn(`“${name}” is not defined`, line);
    return undefined;
  }
  function binary(e, c) {
    const a = ev(e.a, c);
    if (e.op === '&&') return truthy(a) && truthy(ev(e.b, c));
    if (e.op === '||') return truthy(a) || truthy(ev(e.b, c));
    const b = ev(e.b, c);
    const add = (x, y, s) => (isNum(x) && isNum(y) ? x + s * y : isVec(x) && isVec(y) ? x.slice(0, Math.min(x.length, y.length)).map((v, i) => add(v, y[i], s)) : undefined);
    switch (e.op) {
      case '+': return add(a, b, 1);
      case '-': return add(a, b, -1);
      case '*': return times(a, b);
      case '/': return isNum(a) && isNum(b) ? a / b : isVec(a) && isNum(b) ? times(a, 1 / b) : isNum(a) && isVec(b) ? b.map((x) => a / x) : undefined;
      case '%': return isNum(a) && isNum(b) ? a % b : undefined;
      case '^': return isNum(a) && isNum(b) ? a ** b : undefined;
      case '==': return equal(a, b);
      case '!=': return !equal(a, b);
      case '&': return a & b; case '|': return a | b; case '<<': return a << b; case '>>': return a >> b;
      default: {
        if ((isNum(a) && isNum(b)) || (typeof a === 'string' && typeof b === 'string') || (typeof a === 'boolean' && typeof b === 'boolean')) return e.op === '<' ? a < b : e.op === '>' ? a > b : e.op === '<=' ? a <= b : a >= b;
        return undefined;
      }
    }
  }
  function times(a, b) {
    if (isNum(a) && isNum(b)) return a * b;
    if (isNum(a) && isVec(b)) return b.map((x) => times(a, x));
    if (isVec(a) && isNum(b)) return a.map((x) => times(x, b));
    if (isVec(a) && isVec(b)) {
      const dot = (x, y) => x.reduce((s, v, i) => s + v * y[i], 0);
      if (isVec(a[0]) && isVec(b[0])) return a.map((r) => b[0].map((_, j) => dot(r, b.map((q) => q[j]))));
      if (isVec(a[0])) return a.map((r) => dot(r, b));
      if (isVec(b[0])) return b[0].map((_, j) => dot(a, b.map((q) => q[j])));
      return a.length === b.length ? dot(a, b) : undefined;
    }
    return undefined;
  }
  const each = (v, line) => { if (v instanceof Range) return v.list(); if (isVec(v)) return v; if (typeof v === 'string') return [...v]; if (v === undefined) { warn('a loop over an undefined value does nothing', line); return []; } return [v]; };
  function element(it, c, o) {
    tick();
    switch (it.k) {
      case 'lcfor': {
        const go = (i, cx) => { if (i === it.args.length) { element(it.body, cx, o); return; } const a = it.args[i]; for (const v of each(ev(a.value, cx), it.line)) go(i + 1, withVar(cx, a.name, v)); };
        go(0, c); break;
      }
      case 'lcforc': {
        let cx = c;
        for (const a of it.init) cx = withVar(cx, a.name, ev(a.value, cx));
        let n = 0;
        while (truthy(ev(it.cond, cx))) { element(it.body, cx, o); if (++n > 1000000) throw new ModelError('a loop does not end', it.line); const old = cx; let nx = c; for (const a of it.init) nx = withVar(nx, a.name, lookup(a.name, old)); for (const a of it.step) nx = withVar(nx, a.name, ev(a.value, old)); cx = nx; }
        break;
      }
      case 'lcif': if (truthy(ev(it.c, c))) element(it.a, c, o); else if (it.b) element(it.b, c, o); break;
      case 'lceach': { const inner = []; element(it.a, c, inner); for (const v of inner) for (const x of each(v, it.line)) o.push(x); break; }
      case 'lclet': element(it.body, letScope(it.args, c), o); break;
      default: o.push(ev(it, c));
    }
  }
  function withVar(c, name, v) {
    if (name && name[0] === '$') { const d = { vars: new Map([[name, v]]), up: c.d }; return { ...c, d }; }
    const s = new Scope(c.s); s.vars.set(name, v); return { ...c, s };
  }
  function letScope(args, c) { let cx = c; for (const a of args) if (a.name) cx = withVar(cx, a.name, ev(a.value, cx)); return cx; }
  function check(e, c) { const v = e.args.map((a) => ev(a.value, c)); if (!truthy(v[0])) throw new ModelError(v[1] !== undefined ? show(v[1]) : 'an assert of the model does not hold', e.line); }
  function say(e, c) { if (log.length < 200) log.push(e.args.map((a) => (a.name ? a.name + ' = ' : '') + show(ev(a.value, c), true)).join(', ')); }

  // bind arguments to parameters: a scope for the body, and the special ($) variables given
  function bind(params, args, c, def) {
    const s = new Scope(def);
    let d = c.d;
    const dyn = (n, v) => { d = { vars: new Map([[n, v]]), up: d }; };
    const given = new Map();
    let pos = 0;
    for (const a of args) {
      const v = ev(a.value, c);
      if (a.name) { if (a.name[0] === '$') dyn(a.name, v); else given.set(a.name, v); }
      else { while (pos < params.length && given.has(params[pos].name)) pos++; if (pos < params.length) given.set(params[pos++].name, v); }
    }
    const cx = { s, d, ch: c.ch, mod: c.mod };
    for (const p of params) { const v = given.has(p.name) ? given.get(p.name) : p.def ? ev(p.def, { ...cx, s: new Scope(def) }) : undefined; if (p.name[0] === '$') { dyn(p.name, v); cx.d = d; } else s.vars.set(p.name, v); }
    for (const [n, v] of given) if (!s.vars.has(n)) s.vars.set(n, v);
    cx.d = d;
    return cx;
  }
  let depth = 0;
  function call(e, c) {
    let f = null;
    if (e.f.k === 'var') {
      const user = e.f.name[0] !== '$' ? c.s.find('fns', e.f.name) : null;
      if (user) f = new Fn(user.value.params, user.value.body, user.scope);
      else { const v = c.s.find('vars', e.f.name) || (e.f.name[0] === '$' ? { value: lookup(e.f.name, c) } : null); if (v && v.value instanceof Fn) f = v.value; }
      if (!f) {
        const b = BUILTIN[e.f.name];
        if (!b) { warn(`there is no function “${e.f.name}”`, e.line); return undefined; }
        return b(e.args.map((a) => ev(a.value, c)), c);
      }
    } else { f = ev(e.f, c); if (!(f instanceof Fn)) return undefined; }
    if (++depth > 3000) throw new ModelError('a function calls itself without end', e.line);
    // the last call of a function repeats here, so long recursions do not fill the stack
    let args = e.args; let cx = c;
    try {
      for (;;) {
        const b = bind(f.params, args, cx, f.scope);
        let body = f.body; let env = b;
        for (;;) {
          tick();
          if (body.k === 'if') body = truthy(ev(body.c, env)) ? body.a : body.b;
          else if (body.k === 'let') { env = letScope(body.args, env); body = body.body; }
          else if ((body.k === 'assert' || body.k === 'echo') && body.body) { (body.k === 'assert' ? check : say)(body, env); body = body.body; }
          else break;
        }
        if (body.k === 'call' && body.f.k === 'var' && !BUILTIN[body.f.name]) {
          const u = env.s.find('fns', body.f.name);
          if (u) { f = new Fn(u.value.params, u.value.body, u.scope); args = body.args; cx = env; continue; }
        }
        return ev(body, env);
      }
    } finally { depth--; }
  }
  let seed = 1;
  const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const n1 = (fn) => ([x]) => (isNum(x) ? fn(x) : undefined);
  const flat = (a) => (a.length === 1 && isVec(a[0]) ? a[0] : a);
  const BUILTIN = {
    abs: n1(Math.abs), sign: n1(Math.sign), sin: n1(sind), cos: n1(cosd), tan: n1((x) => sind(x) / cosd(x)),
    asin: n1((x) => Math.asin(x) / RAD), acos: n1((x) => Math.acos(x) / RAD), atan: n1((x) => Math.atan(x) / RAD),
    atan2: ([y, x]) => Math.atan2(y, x) / RAD, floor: n1(Math.floor), ceil: n1(Math.ceil), round: n1((x) => Math.sign(x) * Math.round(Math.abs(x))),
    ln: n1(Math.log), exp: n1(Math.exp), log: ([a, b]) => (b === undefined ? Math.log10(a) : Math.log(b) / Math.log(a)), pow: ([a, b]) => a ** b, sqrt: n1(Math.sqrt),
    min: (a) => { const v = flat(a); return v.length && v.every(isNum) ? Math.min(...v) : undefined; }, max: (a) => { const v = flat(a); return v.length && v.every(isNum) ? Math.max(...v) : undefined; },
    len: ([v]) => (isVec(v) ? v.length : typeof v === 'string' ? [...v].length : undefined),
    norm: ([v]) => (isVec(v) ? Math.hypot(...v) : undefined),
    cross: ([a, b]) => (a && b && a.length === 2 ? a[0] * b[1] - a[1] * b[0] : a && b ? [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]] : undefined),
    concat: (a) => a.flatMap((x) => (isVec(x) ? x : [x])), str: (a) => a.map((x) => show(x)).join(''),
    chr: (a) => a.flat().flatMap((x) => (x instanceof Range ? x.list() : [x])).map((x) => String.fromCodePoint(x)).join(''), ord: ([s]) => (typeof s === 'string' && s ? s.codePointAt(0) : undefined),
    lookup: ([k, t]) => { if (!isVec(t) || !t.length) return undefined; const s = t.slice().sort((a, b) => a[0] - b[0]); if (k <= s[0][0]) return s[0][1]; for (let i = 1; i < s.length; i++) if (k <= s[i][0]) { const [a, b] = [s[i - 1], s[i]]; return a[1] + (b[1] - a[1]) * (k - a[0]) / (b[0] - a[0]); } return s[s.length - 1][1]; },
    search: ([what, where, count = 1, col = 0]) => {
      const list = typeof where === 'string' ? [...where] : isVec(where) ? where.map((r) => (isVec(r) ? r[col] : r)) : [];
      const find = (x) => { const o = []; list.forEach((y, i) => { if (equal(x, y) && (count === 0 || o.length < count)) o.push(i); }); return o; };
      if (isNum(what)) return find(what);
      const w = typeof what === 'string' ? [...what] : what || [];
      return w.map((x) => { const r = find(x); return count === 1 ? (r.length ? r[0] : []) : r; });
    },
    rands: ([lo, hi, n, s]) => { if (s !== undefined) seed = Math.abs(Math.round(s * 1000)) + 1; return Array.from({ length: Math.min(100000, Math.max(0, n | 0)) }, () => lo + (hi - lo) * random()); },
    is_undef: ([x]) => x === undefined, is_bool: ([x]) => typeof x === 'boolean', is_num: ([x]) => isNum(x) && !Number.isNaN(x), is_string: ([x]) => typeof x === 'string', is_list: ([x]) => isVec(x), is_function: ([x]) => x instanceof Fn,
    version: () => [2026, 1, 1], version_num: () => 20260101, parent_module: () => '',
  };

  // ================================================================ solids
  const FN = (c) => ({ fn: lookup('$fn', c), fa: lookup('$fa', c), fs: lookup('$fs', c) });
  function segments(r, c) {
    const { fn, fa, fs } = FN(c);
    if (isNum(fn) && fn > 0) return Math.max(3, Math.min(2000, Math.floor(fn)));
    return Math.max(5, Math.ceil(Math.min(360 / Math.max(0.01, isNum(fa) ? fa : 12), Math.abs(r) * 2 * Math.PI / Math.max(0.01, isNum(fs) ? fs : 2))));
  }
  const solid = (m, color = null) => (m.isEmpty() ? NONE : { dim: 3, items: [{ g: m, color }] });
  const shape = (g, color = null) => (g.isEmpty() ? NONE : { dim: 2, items: [{ g, color }] });
  function join(list) {
    const parts = list.filter((g) => g && g.items.length);
    if (!parts.length) return NONE;
    const dim = Math.max(...parts.map((p) => p.dim));
    if (parts.some((p) => p.dim !== dim)) warn('flat shapes next to solids are left out: give them a height with linear_extrude');
    return { dim, items: parts.filter((p) => p.dim === dim).flatMap((p) => p.items) };
  }
  const lib = (dim) => (dim === 3 ? Manifold : CrossSection);
  const merged = (g) => (g.items.length === 1 ? g.items[0].g : keep(lib(g.dim).union(g.items.map((i) => i.g))));
  // one item per colour, so a many-coloured model stays small
  function tidy(g) {
    if (g.items.length < 2) return g;
    const by = new Map();
    for (const it of g.items) { const k = it.color || ''; if (!by.has(k)) by.set(k, []); by.get(k).push(it); }
    return { dim: g.dim, items: [...by.values()].map((l) => (l.length === 1 ? l[0] : { g: keep(lib(g.dim).union(l.map((i) => i.g))), color: l[0].color })) };
  }
  const first = (g) => (g.items.find((i) => i.color) || g.items[0] || {}).color || null;
  function move(g, m) {
    if (!m.every(Number.isFinite)) { warn('a move or size is not a number: the shape is left as it is'); return g; }
    if (g.dim === 3) return { dim: 3, items: g.items.map((i) => ({ ...i, g: keep(i.g.transform(m)) })) };
    if (g.dim === 2) return { dim: 2, items: g.items.map((i) => ({ ...i, g: keep(i.g.transform(mat3(m))) })) };
    return g;
  }
  function bounds(g) {
    const lo = [Infinity, Infinity, Infinity]; const hi = [-Infinity, -Infinity, -Infinity];
    for (const it of g.items) { const b = g.dim === 3 ? it.g.boundingBox() : it.g.bounds(); b.min.forEach((v, i) => { lo[i] = Math.min(lo[i], v); hi[i] = Math.max(hi[i], b.max[i]); }); }
    return { lo, hi };
  }
  const v3 = (v, fill) => (isNum(v) ? [v, v, v] : isVec(v) ? [0, 1, 2].map((i) => (isNum(v[i]) ? v[i] : fill)) : null);

  // ---- the shapes and operations of the language. a = arguments by name, kids() = the children joined
  const SIG = {
    cube: ['size', 'center'], sphere: ['r', 'd'], cylinder: ['h', 'r1', 'r2', 'center', 'r', 'd', 'd1', 'd2'], polyhedron: ['points', 'faces', 'convexity', 'triangles'],
    square: ['size', 'center'], circle: ['r', 'd'], polygon: ['points', 'paths', 'convexity'], text: ['text', 'size', 'font', 'halign', 'valign', 'spacing', 'direction', 'language', 'script'], import: ['file', 'convexity', 'layer', 'center'],
    translate: ['v'], rotate: ['a', 'v'], scale: ['v'], mirror: ['v'], multmatrix: ['m'], resize: ['newsize', 'auto', 'convexity'], color: ['c', 'alpha'], offset: ['r', 'delta', 'chamfer'],
    linear_extrude: ['height', 'v', 'center', 'convexity', 'twist', 'slices', 'scale', 'segments', 'h'], rotate_extrude: ['angle', 'start', 'convexity', 'method'], projection: ['cut', 'convexity'],
    children: ['index'], render: ['convexity'], minkowski: ['convexity'],
  };
  const MODULES = {
    cube(a) { const s = a.size === undefined ? [1, 1, 1] : v3(a.size, 0); return s && s.every((x) => x > 0 && Number.isFinite(x)) ? solid(keep(Manifold.cube(s, truthy(a.center)))) : NONE; },
    sphere(a, c) { const r = isNum(a.d) ? a.d / 2 : isNum(a.r) ? a.r : 1; return r > 0 ? solid(keep(Manifold.sphere(r, Math.max(8, segments(r, c))))) : NONE; },
    cylinder(a, c) {
      const h = isNum(a.h) ? a.h : 1;
      const pick = (d, r) => (isNum(d) ? d / 2 : isNum(r) ? r : isNum(a.d) ? a.d / 2 : isNum(a.r) ? a.r : 1);
      const r1 = pick(a.d1, a.r1); const r2 = pick(a.d2, a.r2);
      if (!(h > 0) || r1 < 0 || r2 < 0 || (r1 === 0 && r2 === 0)) return NONE;
      const n = segments(Math.max(r1, r2), c);
      const mid = truthy(a.center);
      if (r1 > 0) return solid(keep(Manifold.cylinder(h, r1, r2, n, mid)));
      const up = keep(Manifold.cylinder(h, r2, 0, n, mid));                    // a point at the bottom: turned over
      return solid(keep(up.transform([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, -1, 0, 0, 0, mid ? 0 : h, 1])));
    },
    polyhedron(a, c, _, line) {
      const faces = a.faces || a.triangles;
      if (!isVec(a.points) || !isVec(faces)) throw new ModelError('polyhedron needs points and faces', line);
      const tri = [];
      for (const f of faces) for (let i = 2; i < f.length; i++) tri.push(f[0], f[i], f[i - 1]);
      return meshSolid({ vertices: Float32Array.from(a.points.flat()), triangles: Uint32Array.from(tri) }, line, 'this polyhedron');
    },
    square(a) { const s = isNum(a.size) ? [a.size, a.size] : isVec(a.size) ? a.size : [1, 1]; return s[0] > 0 && s[1] > 0 ? shape(keep(CrossSection.square(s.slice(0, 2), truthy(a.center)))) : NONE; },
    circle(a, c) { const r = isNum(a.d) ? a.d / 2 : isNum(a.r) ? a.r : 1; return r > 0 ? shape(keep(CrossSection.circle(r, segments(r, c)))) : NONE; },
    polygon(a, c, _, line) {
      if (!isVec(a.points) || a.points.some((p) => !isVec(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1]))) throw new ModelError('polygon needs a list of [x, y] points', line);
      const pts = a.points.map((p) => [p[0], p[1]]);
      const paths = isVec(a.paths) ? (isVec(a.paths[0]) ? a.paths : [a.paths]).map((p) => p.map((i) => pts[i]).filter(Boolean)) : [pts];
      return shape(keep(CrossSection.evenOdd(paths)));
    },
    text(a, c, _, line) {
      if (!font) { warn('the letters are not loaded: this text is left out', line); return NONE; }
      const size = isNum(a.size) ? a.size : 10;
      const { fn } = FN(c);
      const o = font(show(a.text === undefined ? '' : a.text), { size, bold: /bold/i.test(a.font || ''), spacing: isNum(a.spacing) ? a.spacing : 1, halign: a.halign || 'left', valign: a.valign || 'baseline', steps: Math.max(3, Math.min(24, Math.round((fn > 0 ? fn : 24) / 4))) });
      return o.length ? shape(keep(CrossSection.nonZero(o))) : NONE;
    },
    import(a, c, _, line) {
      const name = String(a.file || '');
      const mesh = files[name] || files[name.split('/').pop()];
      if (!mesh) throw new ModelError(`the file “${name}” is not in this model`, line);
      const g = meshSolid(mesh, line, `“${name}”`);
      if (!truthy(a.center) || !g.items.length) return g;
      const { lo, hi } = bounds(g);
      return move(g, trans4(...lo.map((v, i) => -(v + hi[i]) / 2)));
    },
    translate(a, c, kids) { const v = v3(a.v, 0); return v && isVec(a.v) ? move(kids(), trans4(...v)) : kids(); },
    rotate(a, c, kids) {
      if (isVec(a.a)) { const [x, y, z] = v3(a.a, 0); return move(kids(), mul4(axis4(z, [0, 0, 1]), mul4(axis4(y, [0, 1, 0]), axis4(x, [1, 0, 0])))); }
      return isNum(a.a) ? move(kids(), axis4(a.a, isVec(a.v) ? v3(a.v, 0) : [0, 0, 1])) : kids();
    },
    scale(a, c, kids) { const v = v3(a.v, 1) || [1, 1, 1]; if (v.some((x) => x === 0)) return NONE; return move(kids(), scale4(...v)); },
    mirror(a, c, kids) { const v = v3(a.v, 0) || [1, 0, 0]; const l = Math.hypot(...v); if (!l) return kids(); const [x, y, z] = v.map((e) => e / l); return move(kids(), [1 - 2 * x * x, -2 * x * y, -2 * x * z, 0, -2 * x * y, 1 - 2 * y * y, -2 * y * z, 0, -2 * x * z, -2 * y * z, 1 - 2 * z * z, 0, 0, 0, 0, 1]); },
    multmatrix(a, c, kids) { const m = a.m; if (!isVec(m)) return kids(); const o = I4.slice(); for (let r = 0; r < 3; r++) for (let k = 0; k < 4; k++) if (m[r] && isNum(m[r][k])) o[k * 4 + r] = m[r][k]; return move(kids(), o); },
    resize(a, c, kids) {
      const g = kids(); if (!g.items.length) return g;
      const { lo, hi } = bounds(g);
      const want = v3(a.newsize, 0) || [0, 0, 0];
      const auto = isVec(a.auto) ? a.auto : [a.auto, a.auto, a.auto];
      const f = [0, 1, 2].map((i) => (want[i] > 0 && i < g.dim ? want[i] / (hi[i] - lo[i]) : 0));
      const any = Math.max(...f);
      return move(g, scale4(...f.map((x, i) => x || (truthy(auto[i]) && any ? any : 1))));
    },
    color(a, c, kids) {
      const hex = colorHex(a.c);
      if (!hex && a.c !== undefined) warn(`the colour ${show(a.c, true)} is not known`);
      const g = kids();
      return hex ? tidy({ dim: g.dim, items: g.items.map((i) => ({ ...i, color: hex })) }) : g;      // the outer colour wins
    },
    offset(a, c, kids, line) {
      const g = kids(); if (g.dim !== 2) { if (g.dim === 3) warn('offset works on flat shapes only', line); return g.dim === 3 ? NONE : g; }
      const round = isNum(a.r) || a.delta === undefined;
      const d = isNum(a.r) ? a.r : isNum(a.delta) ? a.delta : 1;
      return shape(keep(merged(g).offset(d, round ? 'Round' : truthy(a.chamfer) ? 'Bevel' : 'Miter', 1000, segments(d, c))), first(g));
    },
    linear_extrude(a, c, kids) {
      const g = tidy(kids()); if (g.dim !== 2) return g.dim === 3 ? (warn('linear_extrude needs a flat shape'), NONE) : g;
      const vec = isVec(a.v) ? a.v : isVec(a.height) ? a.height : null;
      const h = isNum(a.height) ? a.height : isNum(a.h) ? a.h : vec ? Math.hypot(...vec) : 100;
      if (!(h > 0)) return NONE;
      const tw = isNum(a.twist) ? a.twist : 0;
      const s = a.scale === undefined ? [1, 1] : isNum(a.scale) ? [a.scale, a.scale] : a.scale;
      const b = bounds(g); const r = Math.hypot(Math.max(Math.abs(b.lo[0]), Math.abs(b.hi[0])), Math.max(Math.abs(b.lo[1]), Math.abs(b.hi[1])));
      const slices = isNum(a.slices) ? Math.max(1, Math.round(a.slices)) : tw ? Math.max(1, Math.ceil(Math.abs(tw) / 360 * segments(r, c))) : s[0] !== s[1] ? 10 : 1;
      let out = { dim: 3, items: g.items.map((i) => ({ color: i.color, g: keep(i.g.extrude(h, Math.min(2000, slices) - 1, -tw, [Math.max(0, s[0]), Math.max(0, s[1])], truthy(a.center))) })) };
      if (vec && (vec[0] || vec[1])) out = move(out, [1, 0, 0, 0, 0, 1, 0, 0, vec[0] / h, vec[1] / h, vec[2] / h, 0, 0, 0, 0, 1]);
      return out;
    },
    rotate_extrude(a, c, kids) {
      const g = tidy(kids()); if (g.dim !== 2) return NONE;
      const ang = isNum(a.angle) ? Math.max(-360, Math.min(360, a.angle)) : 360;
      if (!ang) return NONE;
      const b = bounds(g);
      const flip = b.hi[0] <= 0;
      const r = Math.max(Math.abs(b.lo[0]), Math.abs(b.hi[0]));
      let out = { dim: 3, items: g.items.map((i) => ({ color: i.color, g: keep((flip ? keep(i.g.transform([-1, 0, 0, 0, 1, 0, 0, 0, 1])) : i.g).revolve(segments(r, c), ang)) })) };
      const start = isNum(a.start) ? a.start : flip ? 180 : 0;
      if (start) out = move(out, axis4(start, [0, 0, 1]));
      return out;
    },
    projection(a, c, kids) { const g = kids(); if (g.dim !== 3) return NONE; const m = merged(g); return shape(keep(truthy(a.cut) ? m.slice(0) : m.project()), first(g)); },
    render(a, c, kids) { return kids(); }, union(a, c, kids) { return tidy(kids()); }, group(a, c, kids) { return kids(); },
    children(a, c) { return children(a, c); },
  };
  // operations that treat each child on its own
  const LISTS = {
    difference(list) {
      const [base, ...cut] = list;
      if (!base || !base.items.length) return NONE;
      const away = cut.filter((g) => g.dim === base.dim).flatMap((g) => g.items.map((i) => i.g));
      if (!away.length) return base;
      return clean({ dim: base.dim, items: tidy(base).items.map((i) => ({ ...i, g: keep(lib(base.dim).difference([i.g, ...away])) })) });
    },
    intersection(list) {
      if (!list.length || list.some((g) => !g.items.length)) return NONE;
      let g = tidy(list[0]);
      for (const o of list.slice(1)) { const m = merged(o); g = { dim: g.dim, items: g.items.map((i) => ({ ...i, g: keep(i.g.intersect(m)) })) }; }
      return clean(g);
    },
    hull(list) { const g = join(list); if (!g.items.length) return NONE; const all = g.items.map((i) => i.g); return g.dim === 3 ? solid(keep(Manifold.hull(all)), first(g)) : shape(keep(CrossSection.hull(all)), first(g)); },
    minkowski(list) {
      const parts = list.filter((g) => g.items.length); if (!parts.length) return NONE;
      const dim = parts[0].dim;
      let m = merged(parts[0]);
      for (const p of parts.slice(1)) m = dim === 3 ? keep(m.minkowskiSum(merged(p))) : flatSum(m, merged(p));
      return dim === 3 ? solid(m, first(parts[0])) : shape(m, first(parts[0]));
    },
  };
  const clean = (g) => { const items = g.items.filter((i) => !i.g.isEmpty()); return items.length ? { dim: g.dim, items } : NONE; };
  // 2D: the outline of A swept by B (exact when B has no hollows, the usual rounding circle)
  function flatSum(a, b) {
    const bp = b.toPolygons().flat(); const out = [];
    for (const ring of a.toPolygons()) for (let i = 0; i < ring.length; i++) { const p = ring[i]; const q = ring[(i + 1) % ring.length]; out.push(keep(CrossSection.hull([bp.flatMap((v) => [[v[0] + p[0], v[1] + p[1]], [v[0] + q[0], v[1] + q[1]]])]))); }
    if (bp.length) out.push(keep(a.translate(bp[0])));
    return keep(CrossSection.union(out));
  }
  function meshSolid(mesh, line, what) {
    let g;
    try {
      let m = new Mesh({ numProp: 3, vertProperties: Float32Array.from(mesh.vertices), triVerts: Uint32Array.from(mesh.triangles) });
      m = m.merge();
      g = keep(new Manifold(m));
      if (g.volume() < 0) { const t = Uint32Array.from(mesh.triangles); for (let i = 0; i < t.length; i += 3) { const x = t[i + 1]; t[i + 1] = t[i + 2]; t[i + 2] = x; } g = keep(new Manifold(new Mesh({ numProp: 3, vertProperties: Float32Array.from(mesh.vertices), triVerts: t }).merge())); }
    } catch (e) {
      throw new ModelError(`${what} is not a closed solid (it has holes or crossing faces), so it cannot be cut or joined${e && e.code ? ' — ' + e.code : ''}`, line);
    }
    return solid(g);
  }

  // ================================================================ running
  const isShape = (s) => ['call', 'ifm', 'group'].includes(s.k);
  function children(a, c) {
    const ch = c.ch;
    if (!ch) return NONE;
    const list = ch.body.filter(isShape);
    let which = null;
    if (a.index !== undefined) { const i = a.index; which = (i instanceof Range ? i.list() : isVec(i) ? i : [i]).map((x) => list[x]).filter(Boolean); if (!which.length) return NONE; }
    const run = (stmts) => block(stmts, { s: ch.c.s, d: c.d, ch: ch.c.ch, mod: ch.c.mod });
    if (!which) return join(run(ch.body));
    const rest = ch.body.filter((s) => !isShape(s));
    return join(which.flatMap((s) => run([...rest, s])));
  }
  // a { … } block: definitions first, then the values (the last value given to a name counts), then the shapes
  function block(stmts, c, over = null) {
    const s = new Scope(c.s);
    const cx = { ...c, s };
    const last = new Map();
    for (const st of stmts) {
      if (st.k === 'function') (s.fns ||= new Map()).set(st.name, st);
      else if (st.k === 'module') (s.mods ||= new Map()).set(st.name, st);
      else if (st.k === 'assign') last.set(st.name, st);
    }
    for (const [name, st] of last) {
      const v = over && Object.prototype.hasOwnProperty.call(over, name) ? over[name] : ev(st.value, cx);
      if (name[0] === '$') cx.d = { vars: new Map([[name, v]]), up: cx.d }; else s.vars.set(name, v);
    }
    const out = [];
    for (const st of stmts) if (isShape(st)) out.push(make(st, cx));
    return out;
  }
  function make(st, c) {
    tick();
    const mods = st.mods || [];
    if (mods.includes('*') || mods.includes('%')) return NONE;
    let g;
    if (st.k === 'group') g = join(block(st.body, c));
    else if (st.k === 'ifm') g = join(block(truthy(ev(st.c, c)) ? st.a : st.b, c));
    else g = instance(st, c);
    if (mods.includes('!')) rooted = rooted ? join([rooted, g]) : g;
    return g;
  }
  function instance(st, c) {
    const user = c.s.find('mods', st.name);
    if (user) {
      const m = user.value;
      if (++depth > 400) throw new ModelError(`the module “${st.name}” uses itself without end`, st.line);
      try {
        const cx = bind(m.params, st.args, c, user.scope);
        cx.ch = { body: st.body, c };
        cx.d = { vars: new Map([['$children', st.body.filter(isShape).length]]), up: cx.d };
        return join(block(m.body, cx));
      } finally { depth--; }
    }
    const loop = st.name === 'for' || st.name === 'intersection_for';
    if (loop) {
      const parts = [];
      const go = (i, cx) => { if (i === st.args.length) { parts.push(join(block(st.body, cx))); return; } const a = st.args[i]; for (const v of each(ev(a.value, cx), st.line)) go(i + 1, withVar(cx, a.name, v)); };
      go(0, c);
      return st.name === 'for' ? tidy(join(parts)) : LISTS.intersection(parts);
    }
    if (st.name === 'let') return join(block(st.body, letScope(st.args, c)));
    if (st.name === 'echo') { say(st, c); return join(block(st.body, c)); }
    if (st.name === 'assert') { check(st, c); return join(block(st.body, c)); }
    if (LISTS[st.name]) { const cx = specials(st, c); return LISTS[st.name](block(st.body, cx)); }
    const fn = Object.prototype.hasOwnProperty.call(MODULES, st.name) ? MODULES[st.name] : null;
    if (!fn) { warn(`there is no shape or module “${st.name}”`, st.line); return NONE; }
    const cx = specials(st, c);
    const a = {};
    let pos = 0;
    const sig = SIG[st.name] || [];
    for (const x of st.args) { const v = ev(x.value, c); if (x.name) { if (x.name[0] !== '$') a[x.name] = v; } else { while (pos < sig.length && sig[pos] in a) pos++; if (pos < sig.length) a[sig[pos++]] = v; } }
    try { return fn(a, cx, () => join(block(st.body, cx)), st.line); }
    catch (e) { if (e instanceof ModelError || e instanceof RangeError) throw e; throw new ModelError(`${st.name}: ${(e && e.message) || e}`, st.line); }
  }
  function specials(st, c) { let d = c.d; for (const x of st.args) if (x.name && x.name[0] === '$') d = { vars: new Map([[x.name, ev(x.value, c)]]), up: d }; return d === c.d ? c : { ...c, d }; }

  // ================================================================ the whole model
  try {
    const tree = parse(source);
    const seen = new Set();
    const pull = (t) => {
      const out = [];
      for (const u of t.uses) {
        const text = sources[u.file] ?? sources[u.file.split('/').pop()];
        if (text === undefined) { warn(`<${u.file}> is not in this model’s folder: what it defines is missing`); continue; }
        if (seen.has(u.file)) continue;
        seen.add(u.file);
        const sub = parse(text);
        out.push(...pull(sub), ...(u.how === 'use' ? sub.body.filter((s) => s.k === 'module' || s.k === 'function') : sub.body));
      }
      return out;
    };
    const body = [...pull(tree), ...tree.body];
    const dyn = { vars: new Map([['$fn', 0], ['$fa', 12], ['$fs', 2], ['$t', 0], ['$preview', false], ['$children', 0]]), up: null };
    let top = join(block(body, { s: null, d: dyn, ch: null }, values));
    if (rooted) top = rooted;
    if (top.dim === 2) {
      warn('the model is flat: it is shown 0.4 mm thick. Give it a height with linear_extrude');
      top = flatView ? { dim: 3, items: top.items.map((i) => ({ ...i, g: keep(i.g.extrude(0.4)) })) } : NONE;
    }
    top = tidy(top);
    // colours never overlap: where two meet, the later one keeps the place (as it will be printed)
    const items = top.items.map((i, k) => { const later = top.items.slice(k + 1).map((x) => x.g); return later.length ? { ...i, g: keep(Manifold.difference([i.g, ...later])) } : i; }).filter((i) => !i.g.isEmpty());
    const bodies = items.map((i, k) => { const m = i.g.getMesh(); const b = i.g.boundingBox(); return { name: items.length > 1 ? `Colour ${k + 1}` : 'Model', color: i.color, vertices: plainVerts(m), triangles: Uint32Array.from(m.triVerts), volume: i.g.volume(), area: i.g.surfaceArea(), min: b.min, max: b.max }; });
    const all = items.length ? bounds({ dim: 3, items }) : null;
    return { bodies, bounds: all ? [all.lo, all.hi] : null, log, warnings, ms: Date.now() - t0 };
  } catch (e) {
    if (e instanceof RangeError && /call stack/i.test(e.message)) throw new ModelError('the model repeats itself too deeply');
    throw e;
  } finally { for (const g of arena) { try { g.delete(); } catch {} } }
}

function plainVerts(m) {
  if (m.numProp === 3) return Float32Array.from(m.vertProperties);
  const n = m.vertProperties.length / m.numProp; const o = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) for (let k = 0; k < 3; k++) o[i * 3 + k] = m.vertProperties[i * m.numProp + k];
  return o;
}
