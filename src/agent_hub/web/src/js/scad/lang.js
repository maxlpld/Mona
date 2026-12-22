// 0.26: the model language — reading. Models written by Mona (or by you, or imported .scad files) are small programs
// in the well-known solid-modelling language of .scad files: shapes, moves, unions and cuts, with parameters on top.
// This file turns the text into a tree (parse) and finds the parameters with their sliders (parameters).
// Written from the language's public description; it can only build shapes: no files, no network, no page.

export class ModelError extends Error {
  constructor(message, line) { super(line ? `line ${line}: ${message}` : message); this.line = line || 0; }
}

const PUNCT = ['<<', '>>', '<=', '>=', '==', '!=', '&&', '||', '+', '-', '*', '/', '%', '^', '<', '>', '!', '?', ':', '=', ',', ';', '.', '(', ')', '[', ']', '{', '}', '#', '~', '&', '|'];

export function tokenize(src) {
  const out = [];
  let i = 0;
  let line = 1;
  const n = src.length;
  while (i < n) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (c === ' ' || c === '\t' || c === '\r' || c === '\uFEFF' || c === '\u00A0') { i++; continue; }
    if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
    if (c === '/' && src[i + 1] === '*') {
      const end = src.indexOf('*/', i + 2);
      const stop = end < 0 ? n : end + 2;
      for (let k = i; k < stop; k++) if (src[k] === '\n') line++;
      i = stop;
      continue;
    }
    if (c === '"') {
      let s = '';
      const at = line;
      i++;
      while (i < n && src[i] !== '"') {
        if (src[i] === '\\') {
          const e = src[++i];
          if (e === 'n') s += '\n'; else if (e === 't') s += '\t'; else if (e === 'r') s += '\r';
          else if (e === 'x') { s += String.fromCharCode(parseInt(src.slice(i + 1, i + 3), 16)); i += 2; }
          else if (e === 'u') { s += String.fromCodePoint(parseInt(src.slice(i + 1, i + 5), 16)); i += 4; }
          else if (e === 'U') { s += String.fromCodePoint(parseInt(src.slice(i + 1, i + 7), 16)); i += 6; }
          else s += e;
          i++;
          continue;
        }
        if (src[i] === '\n') line++;
        s += src[i++];
      }
      if (i >= n) throw new ModelError('a text in quotes is not closed', at);
      i++;
      out.push({ t: 'str', v: s, line: at });
      continue;
    }
    const num = /^(?:0x[0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)/.exec(src.slice(i, i + 64));
    if (num && /[0-9.]/.test(c)) {
      const after = src.slice(i + num[0].length).match(/^[A-Za-z_]\w*/);
      if (!after) { out.push({ t: 'num', v: Number(num[0]), line }); i += num[0].length; continue; }
    }
    const id = /^[A-Za-z_$0-9][A-Za-z0-9_]*/.exec(src.slice(i, i + 256));
    if (id) { out.push({ t: 'id', v: id[0], line }); i += id[0].length; continue; }
    const p = PUNCT.find((x) => src.startsWith(x, i));
    if (!p) throw new ModelError(`unexpected character ${JSON.stringify(c)}`, line);
    out.push({ t: 'p', v: p, line });
    i += p.length;
  }
  out.push({ t: 'end', v: '', line });
  return out;
}

export function parse(src) {
  // include / use lines: their files are resolved by the caller (parse gives the list)
  const uses = [];
  const text = String(src).replace(/^([ \t]*)(include|use)[ \t]*<([^>\n]*)>[ \t]*;?/gm, (all, sp, how, file) => { uses.push({ how, file: file.trim() }); return ' '.repeat(all.length); });
  const toks = tokenize(text);
  let k = 0;
  const peek = (o = 0) => toks[Math.min(k + o, toks.length - 1)];
  const is = (v, o = 0) => { const t = peek(o); return t.t === 'p' && t.v === v; };
  const isId = (v, o = 0) => { const t = peek(o); return t.t === 'id' && t.v === v; };
  const next = () => toks[k++];
  const show = (t) => (t.t === 'end' ? 'the end of the file' : `“${t.v}”`);
  const expect = (v) => { if (!is(v)) throw new ModelError(`expected “${v}” but found ${show(peek())}`, peek().line); return next(); };
  const name = () => { const t = next(); if (t.t !== 'id') throw new ModelError(`expected a name but found ${show(t)}`, t.line); return t.v; };

  function paramList() {
    expect('(');
    const out = [];
    while (!is(')')) {
      if (is(',')) { next(); continue; }
      const p = { name: name(), def: null };
      if (is('=')) { next(); p.def = expr(); }
      out.push(p);
      if (!is(')')) expect(',');
    }
    next();
    return out;
  }
  function args() {
    expect('(');
    const out = [];
    while (!is(')')) {
      if (is(',')) { next(); continue; }
      if (peek().t === 'id' && is('=', 1)) { const n = name(); next(); out.push({ name: n, value: expr() }); }
      else out.push({ name: null, value: expr() });
      if (!is(')')) expect(',');
    }
    next();
    return out;
  }

  // ---- expressions, lowest precedence first
  function expr() {
    const line = peek().line;
    if (isId('let') && is('(', 1)) { next(); const a = args(); return { k: 'let', args: a, body: expr(), line }; }
    if (isId('assert') && is('(', 1)) { next(); const a = args(); return { k: 'assert', args: a, body: startsExpr() ? expr() : null, line }; }
    if (isId('echo') && is('(', 1)) { next(); const a = args(); return { k: 'echo', args: a, body: startsExpr() ? expr() : null, line }; }
    if (isId('function') && is('(', 1)) { next(); const p = paramList(); return { k: 'lambda', params: p, body: expr(), line }; }
    const c = binary(0);
    if (is('?')) { next(); const a = expr(); expect(':'); return { k: 'if', c, a, b: expr(), line }; }
    return c;
  }
  const startsExpr = () => { const t = peek(); return t.t === 'num' || t.t === 'str' || t.t === 'id' || (t.t === 'p' && ['(', '[', '-', '+', '!', '~'].includes(t.v)); };
  const LEVELS = [['||'], ['&&'], ['==', '!='], ['<', '>', '<=', '>='], ['|'], ['&'], ['<<', '>>'], ['+', '-'], ['*', '/', '%']];
  function binary(level) {
    if (level === LEVELS.length) return unary();
    let a = binary(level + 1);
    while (peek().t === 'p' && LEVELS[level].includes(peek().v)) { const t = next(); a = { k: 'bin', op: t.v, a, b: binary(level + 1), line: t.line }; }
    return a;
  }
  function unary() {
    const t = peek();
    if (t.t === 'p' && ['-', '+', '!', '~'].includes(t.v)) { next(); return { k: 'un', op: t.v, a: unary(), line: t.line }; }
    const base = postfix(primary());
    if (is('^')) { const o = next(); return { k: 'bin', op: '^', a: base, b: unary(), line: o.line }; }
    return base;
  }
  function postfix(a) {
    for (;;) {
      const line = peek().line;
      if (is('[')) { next(); const i = expr(); expect(']'); a = { k: 'index', a, i, line }; }
      else if (is('.')) { next(); a = { k: 'member', a, name: name(), line }; }
      else if (is('(')) a = { k: 'call', f: a, args: args(), line };
      else return a;
    }
  }
  function primary() {
    const t = next();
    if (t.t === 'num' || t.t === 'str') return { k: 'lit', v: t.v, line: t.line };
    if (t.t === 'id') {
      if (t.v === 'true') return { k: 'lit', v: true };
      if (t.v === 'false') return { k: 'lit', v: false };
      if (t.v === 'undef') return { k: 'lit', v: undefined };
      return { k: 'var', name: t.v, line: t.line };
    }
    if (t.t === 'p' && t.v === '(') { const e = expr(); expect(')'); return e; }
    if (t.t === 'p' && t.v === '[') {
      if (is(']')) { next(); return { k: 'vec', items: [], line: t.line }; }
      const first = element();
      if (is(':')) {
        next();
        const b = expr();
        let c = null;
        if (is(':')) { next(); c = expr(); }
        expect(']');
        return { k: 'range', a: first, b: c ? c : b, step: c ? b : null, line: t.line };
      }
      const items = [first];
      while (is(',')) { next(); if (is(']')) break; items.push(element()); }
      expect(']');
      return { k: 'vec', items, line: t.line };
    }
    throw new ModelError(`did not expect ${show(t)} here`, t.line);
  }
  // an element of a list, with the list-comprehension words
  function element() {
    const line = peek().line;
    if (is('(') && (isId('for', 1) || isId('each', 1) || (isId('if', 1) && is('(', 2)) || (isId('let', 1) && is('(', 2)))) {
      const back = k;
      next();
      const e = element();
      if (is(')')) { next(); return e; }
      k = back;
    }
    if (isId('for') && is('(', 1)) {
      next();
      // for (a = …; condition; a = …) or for (a = range)
      const back = k;
      const init = forArgs();
      if (init.c) return { k: 'lcforc', init: init.init, cond: init.c, step: init.step, body: element(), line };
      k = back;
      return { k: 'lcfor', args: args(), body: element(), line };
    }
    if (isId('if') && is('(', 1)) {
      next(); expect('('); const c = expr(); expect(')');
      const a = element();
      let b = null;
      if (isId('else')) { next(); b = element(); }
      return { k: 'lcif', c, a, b, line };
    }
    if (isId('each')) { next(); return { k: 'lceach', a: element(), line }; }
    if (isId('let') && is('(', 1)) {
      const back = k;
      next();
      const a = args();
      if (isId('for') || isId('if') || isId('each') || isId('let') || is('(')) return { k: 'lclet', args: a, body: element(), line };
      k = back;
    }
    return expr();
  }
  function forArgs() {
    expect('(');
    const list = () => { const o = []; while (!is(';') && !is(')')) { if (is(',')) { next(); continue; } if (!(peek().t === 'id' && is('=', 1))) return null; const n = name(); next(); o.push({ name: n, value: expr() }); } return o; };
    const init = list();
    if (!init || !is(';')) return {};
    next();
    const c = expr();
    expect(';');
    const step = list() || [];
    expect(')');
    return { init, c, step };
  }

  // ---- statements
  function block() {
    if (is('{')) { next(); const out = []; while (!is('}')) { if (peek().t === 'end') throw new ModelError('a “{” is not closed', peek().line); const s = statement(); if (s) out.push(s); } next(); return out; }
    const s = statement();
    return s ? [s] : [];
  }
  function statement() {
    const t = peek();
    if (is(';')) { next(); return null; }
    if (is('{')) return { k: 'group', body: block(), line: t.line };
    if (isId('module')) { next(); const n = name(); const p = paramList(); return { k: 'module', name: n, params: p, body: block(), line: t.line }; }
    if (isId('function') && peek(1).t === 'id') { next(); const n = name(); const p = paramList(); expect('='); const e = expr(); expect(';'); return { k: 'function', name: n, params: p, body: e, line: t.line }; }
    if (t.t === 'id' && is('=', 1)) { const n = name(); next(); const e = expr(); if (!is(';')) throw new ModelError(`expected “;” after ${n} = …`, toks[Math.max(0, k - 1)].line); next(); return { k: 'assign', name: n, value: e, line: t.line }; }
    return instance();
  }
  function instance() {
    const t = peek();
    const mods = [];
    while (peek().t === 'p' && ['!', '#', '%', '*'].includes(peek().v)) mods.push(next().v);
    if (isId('if')) {
      next(); expect('('); const c = expr(); expect(')');
      const a = block();
      let b = [];
      if (isId('else')) { next(); b = block(); }
      return { k: 'ifm', c, a, b, mods, line: t.line };
    }
    if (is('{')) return { k: 'group', body: block(), mods, line: t.line };
    const n = name();
    if (!is('(')) throw new ModelError(`expected “(” after ${n}`, peek().line);
    const a = args();
    let body = [];
    if (is(';')) next(); else body = is('{') ? block() : (() => { const s = statement(); return s ? [s] : []; })();
    return { k: 'call', name: n, args: a, body, mods, line: t.line };
  }

  const body = [];
  while (peek().t !== 'end') { const s = statement(); if (s) body.push(s); }
  return { body, uses };
}

// ---------------------------------------------------------------- parameters (the sliders)
const NUM = '-?(?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][+-]?\\d+)?';
const LITERAL = new RegExp(`^(?:${NUM}|true|false|"(?:[^"\\\\]|\\\\.)*"|\\[\\s*${NUM}(?:\\s*,\\s*${NUM})*\\s*\\])$`);
const literal = (s) => { const t = s.trim(); if (t === 'true') return true; if (t === 'false') return false; if (t[0] === '"') { try { return JSON.parse(t); } catch { return t.slice(1, -1); } } if (t[0] === '[') return t.slice(1, -1).split(',').map(Number); return Number(t); };
const nice = (n) => { const s = n.replace(/_/g, ' ').trim(); return s ? s[0].toUpperCase() + s.slice(1) : n; };

/** The parameters of a model: the values set at the top of the file (before the first module or function), with the
 *  comment above as their label, `// [min:max]`, `// [min:step:max]` or `// [a, b:Label]` after them as their range or
 *  choices, and `/* [Group] *\/` as headings (Hidden: not shown). */
export function parameters(src) {
  const out = [];
  let group = '';
  let above = '';
  for (const raw of String(src).split('\n')) {
    const line = raw.trim();
    if (!line) { above = ''; continue; }
    const g = /^\/\*\s*\[\s*([^\]]+?)\s*\]\s*\*\/$/.exec(line);
    if (g) { group = g[1]; above = ''; continue; }
    if (line.startsWith('//')) { above = line.replace(/^\/+\s*/, ''); continue; }
    if (/^(module|function)\b/.test(line) || /^[^"/]*\{/.test(line)) break;
    const m = new RegExp(`^([A-Za-z_]\\w*)\\s*=\\s*(${NUM}|true|false|"(?:[^"\\\\]|\\\\.)*"|\\[[^\\]]*\\])\\s*;\\s*(?://\\s*(.*))?$`).exec(line);
    if (!m || !LITERAL.test(m[2].trim())) { above = ''; continue; }
    const p = { name: m[1], value: literal(m[2]), group, label: above || nice(m[1]) };
    above = '';
    if (group.toLowerCase() === 'hidden') continue;
    let note = (m[3] || '').trim();
    const r = /^\[([^\]]*)\]\s*(.*)$/.exec(note);
    if (r) {
      note = r[2];
      const body = r[1].trim();
      const range = body.split(':').map((x) => x.trim());
      if (typeof p.value !== 'string' && range.every((x) => new RegExp(`^${NUM}$`).test(x)) && !body.includes(',') && range.length <= 3) {
        const v = range.map(Number);
        if (v.length === 1) Object.assign(p, { min: 0, max: v[0] }); else if (v.length === 2) Object.assign(p, { min: v[0], max: v[1] }); else Object.assign(p, { min: v[0], step: v[1], max: v[2] });
      } else if (body) p.options = body.split(',').map((x) => { const i = x.indexOf(':'); const v = (i < 0 ? x : x.slice(0, i)).trim().replace(/^"|"$/g, ''); return { value: typeof p.value === 'number' ? Number(v) : v, label: (i < 0 ? x : x.slice(i + 1)).trim().replace(/^"|"$/g, '') }; });
    }
    if (p.label === nice(p.name) && note) p.label = note;
    p.type = p.options ? 'choice' : Array.isArray(p.value) ? 'vector' : typeof p.value;
    if (p.type === 'number' && p.min === undefined) {                    // no range given: one around the value
      const a = Math.abs(p.value) || 10;
      Object.assign(p, { min: p.value < 0 ? -2 * a : 0, max: 2 * a, free: true });
    }
    if (p.type === 'number' && !p.step) {
      const whole = Number.isInteger(p.value) && Number.isInteger(p.min) && Number.isInteger(p.max);
      p.step = whole && p.max - p.min >= 8 ? 1 : (p.max - p.min) > 20 ? 0.5 : (p.max - p.min) > 2 ? 0.1 : 0.01;
    }
    out.push(p);
  }
  return out;
}
