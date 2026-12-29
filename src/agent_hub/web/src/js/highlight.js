// 0.13: syntax colouring for the Code page and the file previews, without any library. Each language is a few
// rules; strings and comments that span lines carry a state from one line to the next.
import { escapeHtml } from './ui.js';

const words = (s) => new Set(s.split(/\s+/).filter(Boolean));
const PY_KW = words(`False None True and as assert async await break class continue def del elif else except finally for
  from global if import in is lambda nonlocal not or pass raise return try while with yield match case type`);
const PY_BI = words(`print len range open int str float list dict set tuple bool type isinstance enumerate zip map filter
  sorted reversed sum min max abs round any all input super object property staticmethod classmethod self cls
  Exception ValueError TypeError KeyError IndexError RuntimeError OSError FileNotFoundError ImportError
  AttributeError NotImplementedError StopIteration hasattr getattr setattr iter next repr format id hash vars dir`);
const JS_KW = words(`break case catch class const continue debugger default delete do else export extends finally for
  function if import in instanceof let new return super switch this throw try typeof var void while with yield
  async await of static get set from as interface type enum implements private public protected readonly
  declare namespace abstract keyof never unknown any null undefined true false`);
const JS_BI = words(`console window document Math JSON Object Array String Number Boolean Promise Map Set Date RegExp Error
  parseInt parseFloat setTimeout clearTimeout fetch require module exports process globalThis Symbol`);
const C_KW = words(`auto break case char const continue default do double else enum extern float for goto if inline int
  long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while
  bool true false nullptr class namespace template typename public private protected virtual override new delete
  this using try catch throw operator friend constexpr noexcept import package func go defer chan select map
  range interface var type fn let mut impl trait pub use mod crate match loop where as dyn ref self Self Some None Ok
  Err final abstract extends implements instanceof synchronized throws boolean byte null super val fun when is in
  object companion data sealed lateinit guard struct protocol extension init deinit async await yield`);
const SH_KW = words(`if then else elif fi for while until do done case esac function in return exit export local readonly
  set unset source alias echo cd pwd true false shift break continue select time eval exec trap`);
const SQL_KW = words(`select from where and or not insert into values update set delete create table drop alter index
  join left right inner outer on group by order having limit offset as distinct union all null is in like between
  primary key foreign references default view if exists case when then else end asc desc count sum avg min max`);
const RB_KW = words(`def end if elsif else unless while until for in do return class module self nil true false and or
  not begin rescue ensure yield require local function then repeat break next lambda proc puts`);

// languages by file extension
const EXT = {
  py: 'python', pyw: 'python', pyi: 'python', js: 'js', mjs: 'js', cjs: 'js', jsx: 'js', ts: 'js', tsx: 'js',
  json: 'json', jsonc: 'json', ipynb: 'json', c: 'c', h: 'c', cpp: 'c', cc: 'c', cxx: 'c', hpp: 'c', cs: 'c',
  java: 'c', go: 'c', rs: 'c', swift: 'c', kt: 'c', kts: 'c', scala: 'c', dart: 'c', php: 'c', m: 'c',
  sh: 'shell', bash: 'shell', zsh: 'shell', fish: 'shell', ps1: 'shell', bat: 'shell', cmd: 'shell',
  html: 'html', htm: 'html', xml: 'html', svg: 'html', vue: 'html', xhtml: 'html', ui: 'html', qrc: 'html',
  css: 'css', scss: 'css', sass: 'css', less: 'css', md: 'markdown', markdown: 'markdown', rst: 'markdown',
  yaml: 'yaml', yml: 'yaml', toml: 'yaml', ini: 'yaml', cfg: 'yaml', conf: 'yaml', env: 'yaml', properties: 'yaml',
  sql: 'sql', rb: 'ruby', lua: 'ruby', r: 'ruby', jl: 'ruby', pl: 'shell', tex: 'tex', bib: 'tex', sty: 'tex',
  txt: 'text', log: 'text', csv: 'text', tsv: 'text',
};
const NAMES = { dockerfile: 'shell', makefile: 'shell', 'cmakelists.txt': 'shell', '.gitignore': 'shell',
  '.bashrc': 'shell', '.zshrc': 'shell', 'requirements.txt': 'shell', '.env': 'yaml', 'pipfile': 'yaml' };

export function languageOf(name) {
  const base = String(name || '').split(/[\\/]/).pop().toLowerCase();
  if (NAMES[base]) return NAMES[base];
  const ext = base.includes('.') ? base.split('.').pop() : '';
  return EXT[ext] || 'text';
}

// line comment, block comment, for the editor's Ctrl+/ too
export const COMMENTS = {
  python: ['#'], shell: ['#'], yaml: ['#'], ruby: ['#'], js: ['//', '/*', '*/'], c: ['//', '/*', '*/'],
  json: ['//'], css: ['', '/*', '*/'], html: ['', '<!--', '-->'], sql: ['--'], tex: ['%'], markdown: ['', '<!--', '-->'],
  text: ['#'],
};

const span = (cls, text) => (cls ? `<span class="t-${cls}">${escapeHtml(text)}</span>` : escapeHtml(text));

// the word after these is a definition (a function or class name)
const DEF_WORDS = new Set(['def', 'class', 'function', 'fn', 'func', 'struct', 'interface', 'enum', 'trait', 'impl', 'type']);

function wordClass(lang, word, rest, prev) {
  const kw = { python: PY_KW, js: JS_KW, c: C_KW, shell: SH_KW, ruby: RB_KW, sql: SQL_KW }[lang];
  const bi = { python: PY_BI, js: JS_BI }[lang];
  if (lang === 'sql' && SQL_KW.has(word.toLowerCase())) return 'kw';
  if (prev && DEF_WORDS.has(prev)) return 'def';
  if (kw && kw.has(word)) return 'kw';
  if (bi && bi.has(word)) return 'bi';
  if (/^\s*\(/.test(rest)) return 'fn';
  if ((lang === 'c' || lang === 'js' || lang === 'python') && /^[A-Z][A-Za-z0-9_]*[a-z][A-Za-z0-9_]*$/.test(word)) return 'type';
  if (/^[A-Z][A-Z0-9_]{2,}$/.test(word)) return 'const';
  return '';
}

// strings on one line; Python takes prefixes (f"", rb''), C-like languages only short closed '' (Rust lifetimes)
const STRING = {
  python: /^[rRbBuUfF]{0,2}(?:"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)/,
  c: /^(?:"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\]){0,4}')/,
  other: /^(?:"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)/,
};

// One line of code (state: null, or the open multi-line string / comment), as HTML; returns [html, state]
function codeLine(lang, line, state) {
  let out = '';
  let i = 0;
  let prevWord = '';
  if (state) {                                   // inside a string or comment from an earlier line
    const end = line.indexOf(state.end);
    if (end < 0) return [span(state.cls, line), state];
    out += span(state.cls, line.slice(0, end + state.end.length));
    i = end + state.end.length;
    state = null;
  }
  const lineC = (COMMENTS[lang] || [])[0];
  const block = (COMMENTS[lang] || [])[1];
  while (i < line.length) {
    const rest = line.slice(i);
    let m;
    if (lang === 'python' && (m = rest.match(/^([rRbBuUfF]{0,2})("""|''')/))) {
      const delim = m[2];
      const close = line.indexOf(delim, i + m[0].length);
      if (close < 0) { out += span('str', rest); return [out, { cls: 'str', start: delim, end: delim }]; }
      out += span('str', line.slice(i, close + 3)); i = close + 3; continue;
    }
    if (lineC && rest.startsWith(lineC) && !(lang === 'shell' && i > 0 && /[\w$]/.test(line[i - 1]))) {
      out += span('com', rest); break;
    }
    if (block && rest.startsWith(block)) {
      const end = COMMENTS[lang][2];
      const close = line.indexOf(end, i + block.length);
      if (close < 0) { out += span('com', rest); return [out, { cls: 'com', start: block, end }]; }
      out += span('com', line.slice(i, close + end.length)); i = close + end.length; continue;
    }
    if (lang === 'js' && rest[0] === '`') {
      const close = line.indexOf('`', i + 1);
      if (close < 0) { out += span('str', rest); return [out, { cls: 'str', start: '`', end: '`' }]; }
      out += span('str', line.slice(i, close + 1)); i = close + 1; continue;
    }
    if ((m = rest.match(STRING[lang] || STRING.other))) { out += span('str', m[0]); i += m[0].length; continue; }
    if (lang === 'python' && (m = rest.match(/^@[\w.]+/))) { out += span('dec', m[0]); i += m[0].length; continue; }
    if (lang === 'shell' && (m = rest.match(/^\$\{?[\w@#?*!-]+\}?/))) { out += span('var', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d[\d_]*\.?\d*(?:[eE][+-]?\d+)?[jJLlfFuU]*)/)) && !/[\w$]/.test(line[i - 1] || '')) {
      out += span('num', m[0]); i += m[0].length; continue;
    }
    if ((m = rest.match(/^[A-Za-z_$][\w$]*/))) {
      const cls = wordClass(lang, m[0], rest.slice(m[0].length), prevWord);
      out += span(cls, m[0]); prevWord = m[0]; i += m[0].length; continue;
    }
    if ((m = rest.match(/^[+\-*/%=<>!&|^~?:]+/))) { out += span('op', m[0]); i += m[0].length; continue; }
    out += escapeHtml(line[i]); i += 1;
    if (!/\s/.test(line[i - 1])) prevWord = '';
  }
  return [out, state];
}

function htmlLine(line, state) {
  let out = '';
  let i = 0;
  if (state) {
    const close = line.indexOf('-->');
    if (close < 0) return [span('com', line), state];
    out += span('com', line.slice(0, close + 3)); i = close + 3; state = null;
  }
  while (i < line.length) {
    const rest = line.slice(i);
    let m;
    if (rest.startsWith('<!--')) {
      const close = line.indexOf('-->', i + 4);
      if (close < 0) { out += span('com', rest); return [out, { cls: 'com', end: '-->' }]; }
      out += span('com', line.slice(i, close + 3)); i = close + 3; continue;
    }
    if ((m = rest.match(/^<\/?[\w:.-]+/))) { out += span('kw', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^\/?>/))) { out += span('kw', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^[\w:.-]+(?==)/))) { out += span('attr', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^("[^"]*"?|'[^']*'?)/)) && out.lastIndexOf('<span class="t-kw">') > out.lastIndexOf('&gt;</span>')) {
      out += span('str', m[0]); i += m[0].length; continue;
    }
    if ((m = rest.match(/^&[#\w]+;/))) { out += span('num', m[0]); i += m[0].length; continue; }
    out += escapeHtml(line[i]); i += 1;
  }
  return [out, state];
}

function cssLine(line, state) {
  let out = '';
  let i = 0;
  if (state) {
    const close = line.indexOf('*/');
    if (close < 0) return [span('com', line), state];
    out += span('com', line.slice(0, close + 2)); i = close + 2; state = null;
  }
  while (i < line.length) {
    const rest = line.slice(i);
    let m;
    if (rest.startsWith('/*')) {
      const close = line.indexOf('*/', i + 2);
      if (close < 0) { out += span('com', rest); return [out, { cls: 'com', end: '*/' }]; }
      out += span('com', line.slice(i, close + 2)); i = close + 2; continue;
    }
    if ((m = rest.match(/^("[^"]*"?|'[^']*'?)/))) { out += span('str', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^[\w-]+(?=\s*:[^:])/)) && /[{;]\s*$|^\s*$/.test(line.slice(0, i))) { out += span('attr', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^#[0-9a-fA-F]{3,8}\b|^-?\d*\.?\d+(?:px|em|rem|%|vh|vw|s|ms|deg|fr|ch)?/))) { out += span('num', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^@[\w-]+|^![\w]+/))) { out += span('kw', m[0]); i += m[0].length; continue; }
    if ((m = rest.match(/^[.#]?[\w-]+/))) { out += span(/^[.#]/.test(m[0]) ? 'def' : '', m[0]); i += m[0].length; continue; }
    out += escapeHtml(line[i]); i += 1;
  }
  return [out, state];
}

function markdownLine(line, state) {
  if (/^\s*(```|~~~)/.test(line)) return [span('com', line), state ? null : { cls: 'code' }];
  if (state) return [span('str', line), state];
  if (/^#{1,6}\s/.test(line)) return [span('kw', line), null];
  if (/^\s*>/.test(line)) return [span('com', line), null];
  let html = escapeHtml(line)
    .replace(/(`[^`]+`)/g, '<span class="t-str">$1</span>')
    .replace(/(\*\*[^*]+\*\*|__[^_]+__)/g, '<span class="t-def">$1</span>')
    .replace(/(\[[^\]]+\]\([^)]+\))/g, '<span class="t-fn">$1</span>');
  html = html.replace(/^(\s*)([-*+]|\d+\.)(\s)/, '$1<span class="t-op">$2</span>$3');
  return [html, null];
}

function yamlLine(line) {
  let m;
  if (/^\s*[#;]/.test(line)) return [span('com', line), null];
  if ((m = line.match(/^(\s*\[)([^\]]*)(\].*)$/))) return [escapeHtml(m[1]) + span('def', m[2]) + escapeHtml(m[3]), null];
  if ((m = line.match(/^(\s*-?\s*)([\w.\-"' ]+?)(\s*[:=])(.*)$/))) {
    const [, pre, key, sep, rest] = m;
    const [val] = codeLine('yaml', rest, null);
    return [escapeHtml(pre) + span('attr', key) + span('op', sep) + val, null];
  }
  return [codeLine('yaml', line, null)[0], null];
}

// 0.31.6: LaTeX in colours — commands, \begin/\end and their environment, section titles, labels and references,
// maths (inline, and display maths over several lines), braces and comments each their own colour
const TEX_MATH_ENVS = /^(equation|align|gather|multline|eqnarray|displaymath|math|flalign|alignat)\*?$/;
const TEX_SECTION = /^(part|chapter|section|subsection|subsubsection|paragraph|subparagraph|title|caption|frametitle)\*?$/;
const TEX_REF = /^(label|ref|eqref|autoref|cref|Cref|pageref|nameref|cite[a-zA-Z]*|parencite|textcite|autocite|input|include|includegraphics|usepackage|documentclass|bibliography|addbibresource|url|href)$/;
function texLine(line, state) {
  let out = '';
  let i = 0;
  let math = state && state.math;             // '' | '$$' | '\\]' | 'env:<name>'
  let mathStart = 0;
  const n = line.length;
  const flushMath = (end) => { out += span('tex-math', line.slice(mathStart, end)); };
  while (i < n) {
    if (math) {
      let close = -1;
      let len = 0;
      if (math === '$') { for (let j = i; j < n; j += 1) { if (line[j] === '$' && line[j - 1] !== '\\') { close = j; len = 1; break; } } }
      else if (math === '\\)' || math === '\\]' || math === '$$') { close = line.indexOf(math, i); len = math.length; }
      else { const m = line.slice(i).match(new RegExp('\\\\end\\{' + math.slice(4).replace(/[*]/g, '\\*') + '\\}')); if (m) { close = i + m.index; len = 0; } }
      if (close < 0) { flushMath(n); return [out, { math }]; }
      flushMath(close + len);
      i = close + len;
      math = '';
      continue;
    }
    const c = line[i];
    if (c === '%' && line[i - 1] !== '\\') { out += span('com', line.slice(i)); return [out, null]; }
    if (c === '$') {
      const dbl = line[i + 1] === '$';
      math = dbl ? '$$' : '$';
      mathStart = i;
      i += dbl ? 2 : 1;
      continue;
    }
    if (c === '\\') {
      const nx = line[i + 1];
      if (nx === '(' || nx === '[') { math = nx === '(' ? '\\)' : '\\]'; mathStart = i; i += 2; continue; }
      const m = /^[A-Za-z@]+\*?/.exec(line.slice(i + 1));
      if (!m) { out += span('tex-cmd', line.slice(i, i + 2)); i += 2; continue; }
      const name = m[0];
      const end = i + 1 + name.length;
      const arg = /^(\[[^\]]*\])?\{([^{}]*)\}/.exec(line.slice(end));
      if ((name === 'begin' || name === 'end') && arg) {
        const env = arg[2];
        out += span('tex-env-cmd', '\\' + name) + (arg[1] ? span('tex-brace', arg[1]) : '') + span('tex-brace', '{') + span('tex-env', env) + span('tex-brace', '}');
        i = end + arg[0].length;
        if (name === 'begin' && TEX_MATH_ENVS.test(env.trim())) { math = 'env:' + env.trim(); mathStart = i; }
        continue;
      }
      if (TEX_SECTION.test(name) && arg) {
        out += span('tex-cmd', '\\' + name) + (arg[1] ? span('tex-brace', arg[1]) : '') + span('tex-brace', '{') + span('tex-sec', arg[2]) + span('tex-brace', '}');
        i = end + arg[0].length;
        continue;
      }
      if (TEX_REF.test(name) && arg) {
        out += span('tex-cmd', '\\' + name) + (arg[1] ? span('tex-brace', arg[1]) : '') + span('tex-brace', '{') + span('tex-ref', arg[2]) + span('tex-brace', '}');
        i = end + arg[0].length;
        continue;
      }
      out += span(name === 'item' ? 'tex-item' : 'tex-cmd', '\\' + name);
      i = end;
      continue;
    }
    if (c === '{' || c === '}' || c === '[' || c === ']') { out += span('tex-brace', c); i += 1; continue; }
    let j = i + 1;
    while (j < n && !'%$\\{}[]'.includes(line[j])) j += 1;
    out += escapeHtml(line.slice(i, j));
    i = j;
  }
  if (math) { flushMath(n); return [out, math === '$' ? null : { math }]; }
  return [out, null];
}

// Every line of `text` as HTML for language `lang` (from languageOf). Very large files are only escaped.
export function highlightLines(text, lang, maxChars = 600_000) {
  const lines = String(text).split('\n');
  if (lang === 'text' || String(text).length > maxChars) return lines.map((l) => escapeHtml(l));
  const out = new Array(lines.length);
  let state = null;
  for (let n = 0; n < lines.length; n += 1) {
    const line = lines[n];
    let r;
    if (line.length > 4000) { out[n] = escapeHtml(line); continue; }        // a minified line: no colours
    if (lang === 'html') r = htmlLine(line, state);
    else if (lang === 'css') r = cssLine(line, state);
    else if (lang === 'markdown') r = markdownLine(line, state);
    else if (lang === 'yaml') r = yamlLine(line);
    else if (lang === 'tex') r = texLine(line, state);
    else r = codeLine(lang, line, state);
    out[n] = r[0];
    state = r[1];
  }
  return out;
}

export function highlight(text, name) {
  return highlightLines(text, languageOf(name)).join('\n');
}
