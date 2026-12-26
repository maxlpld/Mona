// 0.28: formulas of Purrsuit's curves, read by a small parser of our own — a reply never runs JavaScript. Numbers,
// variables (x, t and the plot's parameters), + - * / ^ % and parentheses, implicit products (2x, 3(x+1), (a)(b)),
// the constants pi, e and tau, and the functions below. compile() gives a function of an object of values.
const FUNCS = {
  sin: Math.sin, cos: Math.cos, tan: Math.tan, asin: Math.asin, acos: Math.acos, atan: Math.atan, atan2: Math.atan2,
  sinh: Math.sinh, cosh: Math.cosh, tanh: Math.tanh, asinh: Math.asinh, acosh: Math.acosh, atanh: Math.atanh,
  exp: Math.exp, log: Math.log, ln: Math.log, log10: Math.log10, log2: Math.log2, sqrt: Math.sqrt, cbrt: Math.cbrt,
  abs: Math.abs, floor: Math.floor, ceil: Math.ceil, round: Math.round, sign: Math.sign, min: Math.min, max: Math.max,
  pow: Math.pow, hypot: Math.hypot, mod: (a, b) => ((a % b) + b) % b, step: (a) => (a >= 0 ? 1 : 0),
  sec: (a) => 1 / Math.cos(a), csc: (a) => 1 / Math.sin(a), cot: (a) => 1 / Math.tan(a),
  sinc: (a) => (a === 0 ? 1 : Math.sin(a) / a), clamp: (a, lo, hi) => Math.min(Math.max(a, lo), hi),
  gauss: (a, m = 0, s = 1) => Math.exp(-0.5 * ((a - m) / s) ** 2) / (s * Math.sqrt(2 * Math.PI)),
};
const CONSTS = { pi: Math.PI, e: Math.E, tau: 2 * Math.PI, inf: Infinity };

export class FormulaError extends Error {}

function tokens(src) {
  const out = [];
  const s = String(src || '').replace(/\*\*/g, '^').replace(/[·×]/g, '*').replace(/−/g, '-').replace(/π/g, 'pi');
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (/\s/.test(c)) { i += 1; continue; }
    const num = /^(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/.exec(s.slice(i));
    if (num) { out.push({ k: 'n', v: parseFloat(num[0]) }); i += num[0].length; continue; }
    const id = /^[A-Za-z_][A-Za-z0-9_]*/.exec(s.slice(i));
    if (id) { out.push({ k: 'id', v: id[0] }); i += id[0].length; continue; }
    if ('+-*/^%(),'.includes(c)) { out.push({ k: c }); i += 1; continue; }
    throw new FormulaError(`“${c}” is not allowed in a formula`);
  }
  // implicit products: 2x, 2(…), )(, )x, x(… only when x is not a function
  const res = [];
  for (let j = 0; j < out.length; j += 1) {
    const a = res[res.length - 1], b = out[j];
    const endsValue = a && (a.k === 'n' || a.k === ')' || (a.k === 'id' && !FUNCS[a.v]));
    const startsValue = b.k === 'n' || b.k === 'id' || b.k === '(';
    if (endsValue && startsValue && !(a.k === 'n' && b.k === 'n')) res.push({ k: '*' });
    res.push(b);
  }
  return res;
}

// recursive descent: sum → product → unary → power → atom
function parser(list) {
  let i = 0;
  const peek = () => list[i];
  const take = (k) => { const t = list[i]; if (!t || (k && t.k !== k)) throw new FormulaError(k ? `“${k}” expected` : 'the formula ends too early'); i += 1; return t; };
  function sum() {
    let left = product();
    while (peek() && (peek().k === '+' || peek().k === '-')) {
      const op = take().k, right = product(), l = left;
      left = op === '+' ? (v) => l(v) + right(v) : (v) => l(v) - right(v);
    }
    return left;
  }
  function product() {
    let left = unary();
    while (peek() && '*/%'.includes(peek().k)) {
      const op = take().k, right = unary(), l = left;
      left = op === '*' ? (v) => l(v) * right(v) : op === '/' ? (v) => l(v) / right(v) : (v) => l(v) % right(v);
    }
    return left;
  }
  function unary() {
    if (peek() && peek().k === '-') { take(); const u = unary(); return (v) => -u(v); }
    if (peek() && peek().k === '+') { take(); return unary(); }
    return power();
  }
  function power() {
    const base = atom();
    if (peek() && peek().k === '^') { take(); const ex = unary(); return (v) => base(v) ** ex(v); }    // right-associative
    return base;
  }
  function atom() {
    const t = take();
    if (t.k === 'n') return () => t.v;
    if (t.k === '(') { const inner = sum(); take(')'); return inner; }
    if (t.k === 'id') {
      if (FUNCS[t.v] && peek() && peek().k === '(') {
        take('(');
        const args = [];
        if (peek() && peek().k !== ')') { args.push(sum()); while (peek() && peek().k === ',') { take(); args.push(sum()); } }
        take(')');
        const f = FUNCS[t.v];
        return (v) => f(...args.map((a) => a(v)));
      }
      if (Object.prototype.hasOwnProperty.call(CONSTS, t.v)) return () => CONSTS[t.v];
      names.add(t.v);
      return (v) => v[t.v];
    }
    throw new FormulaError(`“${t.k}” is not expected here`);
  }
  const names = new Set();
  const fn = sum();
  if (i < list.length) throw new FormulaError(`unexpected “${list[i].v ?? list[i].k}”`);
  return { fn, names };
}

// compile('a*sin(b*x)', ['x', 'a', 'b']) → (values) => number. Throws FormulaError when it cannot be read or
// uses a name that is not allowed.
export function compile(src, allowed) {
  const { fn, names } = parser(tokens(src));
  const unknown = [...names].filter((n) => !allowed.includes(n) && !Object.prototype.hasOwnProperty.call(FUNCS, n));
  if (unknown.length) throw new FormulaError(`unknown name${unknown.length > 1 ? 's' : ''}: ${unknown.join(', ')}`);
  const bad = [...names].filter((n) => Object.prototype.hasOwnProperty.call(FUNCS, n));
  if (bad.length) throw new FormulaError(`${bad[0]} needs parentheses: ${bad[0]}(…)`);
  return (values) => { const r = fn(values); return typeof r === 'number' ? r : NaN; };
}

export const FUNCTION_NAMES = Object.keys(FUNCS);
