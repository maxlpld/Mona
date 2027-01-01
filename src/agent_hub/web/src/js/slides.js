// 0.18: the Presentations page, SPM Studio's presentation editor moved into Mona with the same options, so it works
// on every device and Mona can write slides. Slides on the left, the slide in the middle (text boxes, LaTeX boxes
// rendered automatically, pictures, animated GIFs, videos, shapes), properties on the right (Format, Slide, Design),
// speaker notes below; a full-screen slide show; exports to PDF, .pptx, PNG images and .zip.
// 0.22: the design studio — Scientific Graphics and the user's assets (assets.js), groups, layers, paths, picture
// tools and the asset studio (studio.js), colour favourites, and one source of fonts for the page and its exports
// (fonts.js): what is exported is what the page shows.
import { api } from './api.js';
import { h, icon, button, clear, toast, menu, dialog, confirmDialog, promptDialog, put } from './ui.js';
import { ChatView } from './chat.js';
import { toHtml } from './formula.js';
import { linkedApps, askApp } from './linked.js';
import { pickFiles } from './latex.js';
import { Home, locationField, byChanged, byName } from './home.js';
import { saveAs } from './save.js';
import { ensureFonts, deckFamilies, reportFonts, fontList, fontInfo } from './fonts.js';
import { GraphicsPicker, AssetBrowser, colourField, swatchPopover, library } from './assets.js';
import { installStudio, boundsOf, scaleItem } from './studio.js';
import { openImageEditor } from './imageedit.js';

const LAST = 'mona-slides-deck';
const SIZES = 'mona-slides-sizes';
const B = '/api/v1/docs/slides';
const THUMB = 176;
const LAYOUTS = { title: 'Title slide', title_content: 'Title and content', two_columns: 'Two columns', section: 'Section header',
  title_only: 'Title only', image_caption: 'Picture with caption', formula: 'Title and formula', blank: 'Blank' };
const SHAPES = [['rect', 'Rectangle'], ['rounded', 'Rounded rectangle'], ['ellipse', 'Ellipse'], ['triangle', 'Triangle'], ['polygon', 'Polygon'], ['star', 'Star'],
  ['line', 'Line'], ['arrow', 'Arrow']];
const SHAPE_NAMES = SHAPES.concat([['path', 'Free path']]);
const MEDIA_TYPES = ['image', 'gif', 'video', 'latex'];
const FONTS = ['Inter', 'Arial', 'Helvetica', 'Calibri', 'Cambria', 'Georgia', 'Times New Roman', 'Garamond', 'Palatino',
  'Verdana', 'Tahoma', 'Trebuchet MS', 'Segoe UI', 'Roboto', 'Open Sans', 'Lato', 'Source Sans Pro', 'Fira Sans',
  'DejaVu Sans', 'Liberation Sans', 'Courier New', 'Fira Code', 'JetBrains Mono'];
const DEFAULT_THEME = { background_color: '#FFFFFF', text_color: '#1A1D22', muted_color: '#5E6672', accent_color: '#0F7C6F',
  title_font: 'Inter', body_font: 'Inter', title_size: 34, body_size: 20, background_image: '', title_bar: false,
  title_bar_color: '#0F7C6F', footer: '', slide_numbers: true };

function store(key, value) { try { localStorage.setItem(key, typeof value === 'string' ? value : JSON.stringify(value)); } catch {} }
function load(key, json = false) {
  try { const v = localStorage.getItem(key); return json ? JSON.parse(v || 'null') : (v || ''); } catch { return json ? null : ''; }
}
const qs = (o) => '?' + new URLSearchParams(o).toString();
const phone = () => window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;
const newId = () => [...crypto.getRandomValues(new Uint8Array(5))].map((b) => b.toString(16).padStart(2, '0')).join('');
const clone = (o) => JSON.parse(JSON.stringify(o));
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// ================================================================== model helpers (the twins of documents/deck.py)
export function textHtml(text, { size, color, font, bold = false, align = 'left' }) {
  const lines = String(text).split('\n');
  const bullets = lines.some((l) => l.trim()) && lines.every((l) => !l.trim() || l.startsWith('• '));
  if (bullets) return `<ul style="margin:0; font-family:'${font}'; font-size:${+size}pt; color:${color};">` +
    lines.filter((l) => l.trim()).map((l) => `<li>${esc(l.slice(2))}</li>`).join('') + '</ul>';
  return lines.map((l) => `<p align="${align}" style="margin:0; font-family:'${font}'; font-size:${+size}pt; font-weight:${bold ? 600 : 400}; color:${color};">${esc(l) || '&nbsp;'}</p>`).join('');
}

export function plainText(html) {
  const d = new DOMParser().parseFromString(String(html || '').replace(/<li[^>]*>/g, '<li>• ').replace(/<\/p>|<br\s*\/?>|<\/li>/g, '\n$&'), 'text/html');
  return (d.body.textContent || '').split('\n').map((l) => l.trim()).filter(Boolean).join('\n');
}

export function makeItem(type, x, y, w, h_, props = {}) {
  const item = { id: newId(), type, x: +x, y: +y, w: +w, h: +h_, rotation: 0, opacity: 1, locked: false };
  if (type === 'text') Object.assign(item, { html: '', fill_color: '', line_color: '', line_width: 0, padding: 6, valign: 'top', role: 'body' });
  else if (type === 'latex') Object.assign(item, { source: '$E = mc^2$', size: 24, color: '#1A1D22', align: 'center', fill_color: '', display: false });
  else if (type === 'image' || type === 'gif') Object.assign(item, { src: '', fit: 'contain', line_color: '', line_width: 0, radius: 0 });
  else if (type === 'video') Object.assign(item, { src: '', autoplay: false, loop: false, muted: false, fit: 'contain' });
  else if (type === 'shape') Object.assign(item, { shape: 'rect', fill_color: '#0F7C6F', line_color: '', line_width: 0, radius: 12, html: '' });
  return Object.assign(item, props);
}

function layoutItems(layout, theme, [w, hh], title = '') {
  const t = Object.assign({}, DEFAULT_THEME, theme || {});
  const m = 48;
  const tf = t.title_font; const bf = t.body_font; const ts = +t.title_size; const bs = +t.body_size;
  const tc = t.text_color; const mc = t.muted_color; const ac = t.accent_color;
  const titleBox = (text) => makeItem('text', m, 36, w - 2 * m, 72, { role: 'title', html: textHtml(text, { size: ts, color: tc, font: tf, bold: true }) });
  const bodyBox = (text, x = m, y = 128, width = null, height = null) => makeItem('text', x, y, width || w - 2 * m, height || hh - y - 56, { role: 'body', html: textHtml(text, { size: bs, color: tc, font: bf }) });
  if (layout === 'title') return [
    makeItem('text', m, hh * 0.34, w - 2 * m, 90, { role: 'title', html: textHtml(title || 'Presentation title', { size: ts * 1.35, color: tc, font: tf, bold: true, align: 'center' }) }),
    makeItem('text', m, hh * 0.34 + 100, w - 2 * m, 60, { role: 'subtitle', html: textHtml('Author · Institution · Date', { size: bs, color: mc, font: bf, align: 'center' }) }),
    makeItem('shape', w / 2 - 40, hh * 0.34 + 92, 80, 4, { shape: 'rect', fill_color: ac, radius: 2 })];
  if (layout === 'section') return [
    makeItem('shape', m, hh * 0.42 - 6, 6, 92, { shape: 'rect', fill_color: ac, radius: 3 }),
    makeItem('text', m + 24, hh * 0.42, w - 2 * m - 24, 80, { role: 'title', html: textHtml(title || 'Section title', { size: ts * 1.2, color: tc, font: tf, bold: true }) })];
  if (layout === 'title_only') return [titleBox(title || 'Slide title')];
  if (layout === 'two_columns') { const col = (w - 2 * m - 32) / 2; return [titleBox(title || 'Slide title'), bodyBox('• First point\n• Second point', m, 128, col), bodyBox('• First point\n• Second point', m + col + 32, 128, col)]; }
  if (layout === 'image_caption') return [titleBox(title || 'Slide title'),
    makeItem('shape', m, 124, w - 2 * m, hh - 220, { shape: 'rect', fill_color: '#E9ECEF', radius: 8, placeholder: true, html: textHtml('Insert › Image, or drop a figure here', { size: 14, color: mc, font: bf, align: 'center' }) }),
    makeItem('text', m, hh - 88, w - 2 * m, 44, { role: 'caption', html: textHtml('Caption', { size: bs * 0.8, color: mc, font: bf, align: 'center' }) })];
  if (layout === 'formula') return [titleBox(title || 'Slide title'),
    makeItem('latex', m, 150, w - 2 * m, 120, { size: 30, color: tc, source: '\\[ \\hat{H}\\psi = E\\psi \\]', display: true }),
    bodyBox('Explanation of the formula.', m, 300, null, hh - 360)];
  if (layout === 'blank') return [];
  return [titleBox(title || 'Slide title'), bodyBox('• First point\n• Second point\n• Third point')];
}

function newSlide(layout, theme, size, title = '') {
  return { id: newId(), layout: LAYOUTS[layout] ? layout : 'title_content', background_color: '', background_image: '', hidden: false,
    transition: 'none', notes: '', items: layoutItems(layout, theme, size, title) };
}

// ================================================================== safe rich text (text boxes may be written by agents)
const TAGS = new Set(['P', 'SPAN', 'B', 'STRONG', 'I', 'EM', 'U', 'S', 'BR', 'UL', 'OL', 'LI', 'DIV', 'FONT', 'SUB', 'SUP', 'H1', 'H2', 'H3', 'A', 'CODE']);
export function cleanHtml(html) {
  const doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
  const out = document.createElement('div');
  const bodyStyle = doc.body.getAttribute('style') || '';
  const walk = (src, dst) => {
    for (const n of src.childNodes) {
      if (n.nodeType === 3) { dst.append(n.textContent.replace(/\u2028|\u2029/g, '\n')); continue; }
      if (n.nodeType !== 1) continue;
      if (!TAGS.has(n.tagName)) { if (!['SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'HEAD', 'META', 'TITLE', 'LINK', 'svg'].includes(n.tagName)) walk(n, dst); continue; }
      const el = document.createElement(n.tagName === 'FONT' ? 'span' : n.tagName);
      const style = (n.getAttribute('style') || '').replace(/expression\s*\(|url\s*\(|javascript:/gi, '');
      if (style) el.setAttribute('style', style);
      if (n.tagName === 'FONT') {
        if (n.getAttribute('color')) el.style.color = n.getAttribute('color');
        if (n.getAttribute('face')) el.style.fontFamily = n.getAttribute('face');
      }
      const align = n.getAttribute('align');
      if (align && /^(left|right|center|justify)$/i.test(align)) el.setAttribute('align', align);
      walk(n, el);
      dst.append(el);
    }
  };
  walk(doc.body, out);
  return { html: out.innerHTML, bodyStyle: bodyStyle.replace(/expression\s*\(|url\s*\(|javascript:/gi, '') };
}

// ================================================================== media and formulas (cached per page)
const mediaCache = new Map();          // deck path + src -> Promise<object URL>
function mediaUrl(deckPath, src) {
  const key = deckPath + '|' + src;
  if (!mediaCache.has(key)) {
    const p = api.request('GET', `${B}/media${qs({ path: deckPath, file: src })}`, undefined, { raw: true })
      .then((r) => r.blob()).then((b) => URL.createObjectURL(b));
    p.catch(() => mediaCache.delete(key));
    mediaCache.set(key, p);
  }
  return mediaCache.get(key);
}

// 0.32: a picture changed in the picture editor is fetched again (every slide that shows it)
export function forgetMedia(src) {
  for (const key of [...mediaCache.keys()]) if (key.endsWith('|' + src)) { mediaCache.get(key).then((u) => setTimeout(() => URL.revokeObjectURL(u), 4000)).catch(() => {}); mediaCache.delete(key); }
}

const formulas = new Map();            // key -> Promise<{url, w, h} | {error}>
let formulaListeners = [];
export function formulaFor(source, color, widthPt, align, preamble) {
  const key = JSON.stringify([source, color, Math.round(widthPt * 10) / 10, align, preamble || '']);
  if (!formulas.has(key)) {
    const p = api.post('/api/v1/docs/formula', { source, color, width_pt: widthPt, align, preamble })
      .then((r) => r.svg ? { url: 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(r.svg))), w: r.w, h: r.h } : { error: r.error, noTex: r.no_tex })
      .catch((e) => ({ error: e.message }));
    formulas.set(key, p);
    p.then(() => formulaListeners.forEach((f) => f(key)));
  }
  return formulas.get(key);
}

// ================================================================== drawing a slide (DOM)
// The slide is laid out at its own size (960 wide, units = CSS px, as in SPM Studio's scene) and scaled to fit.
export function slideNode(deck, index, deckPath, opts = {}) {
  const slide = deck.slides[index];
  const t = Object.assign({}, DEFAULT_THEME, deck.theme || {});
  const w = +deck.width; const hh = +deck.height;
  const page = h('div', { class: 'slide-page', style: { width: w + 'px', height: hh + 'px', background: slide.background_color || t.background_color || '#FFFFFF' } });
  const bgImage = slide.background_image || t.background_image;
  if (bgImage) {
    const fit = slide.background_image ? slide.background_fit : '';
    const bg = h('img', { class: 'slide-bg', alt: '', 'data-fit': fit || 'cover', style: { objectFit: { contain: 'contain', stretch: 'fill' }[fit] || 'cover' } });
    mediaUrl(deckPath, bgImage).then((u) => { bg.src = u; }).catch(() => {});
    page.append(bg);
  }
  if (t.title_bar && !['title', 'section', 'blank'].includes(slide.layout)) {
    const title = (slide.items || []).find((i) => i.role === 'title');
    if (title) page.append(h('div', { class: 'slide-band', style: { height: (+title.y + +title.h + 10) + 'px', background: t.title_bar_color || '#0F7C6F' } }));
  }
  const number = index + 1;
  if (t.footer && slide.layout !== 'title') page.append(h('div', { class: 'slide-footer', style: { color: t.muted_color, fontFamily: `'${t.body_font}'` } }, t.footer));
  if (t.slide_numbers !== false && number > 1) page.append(h('div', { class: 'slide-number', style: { color: t.muted_color, fontFamily: `'${t.body_font}'` } }, String(number)));
  (slide.items || []).forEach((item, z) => { if (!item.hidden) page.append(itemNode(item, deck, deckPath, z, opts)); });   // 0.22: a hidden layer is not drawn
  return page;
}

// 0.22: picture adjustments, the same words for the page (CSS) and for the canvas of an export
export function filterCss(f) {
  if (!f) return '';
  const out = [];
  for (const [k, unit, neutral, name] of [['brightness', '', 1], ['contrast', '', 1], ['saturate', '', 1], ['grayscale', '', 0], ['sepia', '', 0], ['invert', '', 0],
    ['hue', 'deg', 0, 'hue-rotate'], ['blur', 'px', 0]]) {
    if (f[k] != null && Math.abs(+f[k] - neutral) > 1e-6) out.push(`${name || k}(${+f[k]}${unit})`);
  }
  return out.join(' ');
}

// Where a picture goes in its box: the part of the picture shown (sx, sy, sw, sh in its own pixels) and the
// rectangle of the box it fills (dx, dy, dw, dh), from the crop and the fit. One rule for the page and the exports.
export function imageBox(item, nw, nh, bw = +item.w, bh = +item.h) {
  const c = Array.isArray(item.crop) && item.crop.length === 4 ? item.crop.map((v) => Math.max(0, Math.min(0.95, +v || 0))) : [0, 0, 0, 0];
  let sx = c[0] * nw; let sy = c[1] * nh; let sw = Math.max(1e-3, (1 - c[0] - c[2]) * nw); let sh = Math.max(1e-3, (1 - c[1] - c[3]) * nh);
  if (item.fit === 'stretch') return { sx, sy, sw, sh, dx: 0, dy: 0, dw: bw, dh: bh };
  if (item.fit === 'cover') {
    const s = Math.max(bw / sw, bh / sh);
    const vw = bw / s; const vh = bh / s;
    sx += (sw - vw) / 2; sy += (sh - vh) / 2; sw = vw; sh = vh;
    return { sx, sy, sw, sh, dx: 0, dy: 0, dw: bw, dh: bh };
  }
  const s = Math.min(bw / sw, bh / sh);
  const dw = sw * s; const dh = sh * s;
  return { sx, sy, sw, sh, dx: (bw - dw) / 2, dy: (bh - dh) / 2, dw, dh };
}

const hasCrop = (item) => Array.isArray(item.crop) && item.crop.some((v) => +v > 0);

function placeCropped(img, item) {
  if (!img.naturalWidth || !hasCrop(item)) return;
  const b = imageBox(item, img.naturalWidth, img.naturalHeight);
  const frame = img.parentElement;
  Object.assign(frame.style, { left: b.dx + 'px', top: b.dy + 'px', width: b.dw + 'px', height: b.dh + 'px', right: 'auto', bottom: 'auto' });
  Object.assign(img.style, { objectFit: 'fill', inset: 'auto', left: -b.sx * b.dw / b.sw + 'px', top: -b.sy * b.dh / b.sh + 'px',
    width: img.naturalWidth * b.dw / b.sw + 'px', height: img.naturalHeight * b.dh / b.sh + 'px' });
}

function itemNode(item, deck, deckPath, z, opts) {
  const t = Object.assign({}, DEFAULT_THEME, deck.theme || {});
  const el = h('div', { class: 'slide-item it-' + item.type, 'data-id': item.id, style: {
    left: item.x + 'px', top: item.y + 'px', width: item.w + 'px', height: item.h + 'px', zIndex: z + 1,
    transform: item.rotation ? `rotate(${item.rotation}deg)` : '', opacity: item.opacity != null ? item.opacity : 1 } });
  if (item.group) el.dataset.group = item.group;
  if (item.type === 'text') {
    const { html, bodyStyle } = cleanHtml(item.html);
    const pad = +(item.padding != null ? item.padding : 6);
    const body = h('div', { class: 'slide-text', style: { padding: pad + 'px', fontFamily: `'${t.body_font}'`, fontSize: (+t.body_size) + 'pt', color: t.text_color,
      justifyContent: { middle: 'center', bottom: 'flex-end' }[item.valign] || 'flex-start' } });
    const inner = h('div', { class: 'slide-text-inner', html });
    if (bodyStyle) inner.setAttribute('style', bodyStyle);
    body.append(inner);
    if (item.fill_color) el.style.background = item.fill_color;
    if (item.line_color && +item.line_width > 0) el.style.boxShadow = `inset 0 0 0 ${+item.line_width}px ${item.line_color}`;
    if (item.fill_color || (item.line_color && +item.line_width > 0)) el.style.borderRadius = '4px';
    if (opts.editable && !plainText(item.html).trim()) body.append(h('div', { class: 'slide-placeholder' }, 'Click twice to add text'));
    el.append(body);
  } else if (item.type === 'latex') {
    if (item.fill_color) el.style.background = item.fill_color;
    const scale = Math.max(0.1, +(item.size || 24)) / 10;
    const box = h('div', { class: 'slide-latex', style: { justifyContent: { left: 'flex-start', right: 'flex-end' }[item.align] || 'center' } });
    el.append(box);
    formulaFor(item.source || '', item.color || '#000000', +item.w / scale, item.align || 'center', deck.formula_preamble || '').then((r) => {
      if (r.url) {
        let tw = r.w * scale; let th = r.h * scale;
        if (tw > item.w) { const f = item.w / tw; tw *= f; th *= f; }
        put(box, h('img', { src: r.url, alt: item.source || '', style: { width: tw + 'px', height: th + 'px' } }));
        if (opts.onFormula) opts.onFormula(item, th);
      } else if (r.noTex) {
        put(box, h('div', { class: 'slide-latex-html', style: { color: item.color, fontSize: (+item.size || 24) + 'pt', textAlign: item.align || 'center' }, html: toHtml(item.source || '') }));
      } else {
        put(box, h('div', { class: 'slide-latex-error' }, 'LaTeX: ' + (r.error || 'error')));
        el.dataset.error = r.error || '';
      }
    });
    if (opts.editable) el.classList.add('dotted');
  } else if (item.type === 'image' || item.type === 'gif') {
    const round = item.mask === 'ellipse' ? '50%' : (+item.radius || 0) + 'px';
    if (!item.src) {
      // 0.22: an empty picture box (of a ready-made block or a surface frame): shown while editing, never exported
      el.classList.add('it-empty');
      const size = Math.max(9, Math.min(+item.w, +item.h) * 0.075);
      if (opts.editable) el.append(h('div', { class: 'slide-empty', style: { borderRadius: round, fontSize: size + 'px', borderWidth: Math.max(1, size / 9) + 'px' } }, icon('image'), h('span', {}, item.frame === 'scan' ? 'Add your scan' : 'Add a picture')));
      return el;
    }
    const img = h('img', { alt: item.name || item.src || '', draggable: 'false', style: { objectFit: { cover: 'cover', stretch: 'fill' }[item.fit] || 'contain' } });
    const flip = `scale(${item.flip_h ? -1 : 1}, ${item.flip_v ? -1 : 1})`;
    const frame = h('div', { class: 'slide-clip', style: { borderRadius: hasCrop(item) ? '' : round, transform: item.flip_h || item.flip_v ? flip : '' } }, img);
    if (item.filters) img.style.filter = filterCss(item.filters);
    if (!hasCrop(item)) img.style.borderRadius = round;
    img.addEventListener('load', () => placeCropped(img, item));
    mediaUrl(deckPath, item.src).then((u) => { img.src = u; }).catch(() => { el.append(h('div', { class: 'slide-missing' }, 'Missing: ' + item.src)); });
    // the corners and the mask are cut on the whole box, the crop inside it
    el.append(hasCrop(item) || item.mask === 'ellipse' ? h('div', { class: 'slide-clip', style: { borderRadius: round } }, frame) : frame);
    if (item.line_color && +item.line_width > 0) el.append(h('div', { class: 'slide-border', style: { boxShadow: `inset 0 0 0 ${+item.line_width}px ${item.line_color}`, borderRadius: round } }));
  } else if (item.type === 'video') {
    const video = h('video', { playsinline: true, preload: 'metadata', style: { objectFit: { cover: 'cover', stretch: 'fill' }[item.fit] || 'contain' } });
    video.loop = !!item.loop;
    video.muted = !!item.muted;
    if (item.src) mediaUrl(deckPath, item.src).then((u) => { video.src = u; if (opts.live && item.autoplay) video.play().catch(() => {}); }).catch(() => {});
    el.append(video, h('div', { class: 'slide-play' }, icon('play'), h('span', {}, (item.src || '').split('/').pop() + (opts.editable ? '   (double-click to play)' : ''))));
    video.addEventListener('play', () => el.classList.add('playing'));
    video.addEventListener('pause', () => el.classList.remove('playing'));
  } else {
    el.append(shapeSvg(item));
    if (item.html) {
      const { html } = cleanHtml(item.html);
      el.append(h('div', { class: 'slide-shape-text', html }));
    }
  }
  return el;
}

// 0.22: the corners of a regular polygon or a star in a box (first corner at the top)
export function polygonPoints(n, w, hh, inner = 0) {
  const pts = [];
  const count = inner ? n * 2 : n;
  for (let i = 0; i < count; i += 1) {
    const a = -Math.PI / 2 + i * 2 * Math.PI / count;
    const r = inner && i % 2 ? inner : 1;
    pts.push([w / 2 + Math.cos(a) * r * w / 2, hh / 2 + Math.sin(a) * r * hh / 2]);
  }
  return pts;
}

// 0.22: a free path: its points are fractions of the box; smooth = a curve through them
export function pathData(item, w = +item.w, hh = +item.h) {
  const pts = (item.points || []).map((p) => [p[0] * w, p[1] * hh]);
  if (pts.length < 2) return '';
  const f = (v) => Math.round(v * 100) / 100;
  if (!item.smooth || pts.length < 3) return 'M' + pts.map((p) => `${f(p[0])} ${f(p[1])}`).join(' L') + (item.closed ? ' Z' : '');
  const at = (i) => item.closed ? pts[(i + pts.length) % pts.length] : pts[Math.max(0, Math.min(pts.length - 1, i))];
  let d = `M${f(pts[0][0])} ${f(pts[0][1])}`;
  const last = item.closed ? pts.length : pts.length - 1;
  for (let i = 0; i < last; i += 1) {
    const p0 = at(i - 1); const p1 = at(i); const p2 = at(i + 1); const p3 = at(i + 2);
    d += ` C${f(p1[0] + (p2[0] - p0[0]) / 6)} ${f(p1[1] + (p2[1] - p0[1]) / 6)} ${f(p2[0] - (p3[0] - p1[0]) / 6)} ${f(p2[1] - (p3[1] - p1[1]) / 6)} ${f(p2[0])} ${f(p2[1])}`;
  }
  return d + (item.closed ? ' Z' : '');
}

export function shapeSvg(item) {
  const w = +item.w; const hh = +item.h; const kind = item.shape || 'rect';
  const fill = item.fill_color || 'none'; const line = item.line_color; const lw = +item.line_width || 0;
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${w} ${hh}`);
  svg.setAttribute('width', w);
  svg.setAttribute('height', hh);
  svg.setAttribute('class', 'slide-shape');
  const el = (tag, attrs) => { const e = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); svg.append(e); return e; };
  if (kind === 'line' || kind === 'arrow') {
    const color = line || item.fill_color || '#1A1D22';
    const width = Math.max(1.5, lw || 3);
    const y = hh / 2;
    const end = w - (kind === 'arrow' ? width * 3 : 0);
    el('line', { x1: 0, y1: y, x2: end, y2: y, stroke: color, 'stroke-width': width, 'stroke-linecap': 'round' });
    if (kind === 'arrow') { const a = Math.max(8, (lw || 3) * 4); el('polygon', { points: `${w},${y} ${w - a},${y - a * 0.55} ${w - a},${y + a * 0.55}`, fill: color }); }
    return svg;
  }
  const stroke = line && lw > 0 ? { stroke: line, 'stroke-width': lw, 'stroke-linejoin': 'round' } : {};
  if (kind === 'path') {
    const open = !item.closed;
    el('path', { d: pathData(item, w, hh), fill: open ? 'none' : fill, stroke: line || (open ? item.fill_color || '#1A1D22' : 'none'),
      'stroke-width': open ? Math.max(1, lw || 2) : lw, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  } else if (kind === 'polygon' || kind === 'star') {
    const pts = polygonPoints(Math.max(3, Math.min(24, Math.round(+item.sides || 5))), w, hh, kind === 'star' ? Math.max(0.05, Math.min(0.95, +item.inner || 0.45)) : 0);
    el('polygon', { points: pts.map((p) => `${Math.round(p[0] * 100) / 100},${Math.round(p[1] * 100) / 100}`).join(' '), fill, ...stroke });
  } else if (kind === 'ellipse') el('ellipse', { cx: w / 2, cy: hh / 2, rx: w / 2, ry: hh / 2, fill, ...stroke });
  else if (kind === 'triangle') el('polygon', { points: `${w / 2},0 ${w},${hh} 0,${hh}`, fill, ...stroke });
  else {
    const r = kind === 'rounded' ? Math.min(+item.radius || 12, w / 2, hh / 2) : (kind === 'rect' && item.placeholder ? +item.radius || 0 : 0);
    el('rect', { x: 0, y: 0, width: w, height: hh, rx: r, ry: r, fill, ...stroke });
  }
  return svg;
}

// A slide drawn into a box of `width` px (thumbnails, slide show)
export function fittedSlide(deck, index, deckPath, width, opts = {}) {
  const page = slideNode(deck, index, deckPath, opts);
  const scale = width / deck.width;
  page.style.transform = `scale(${scale})`;
  page.style.transformOrigin = '0 0';
  return h('div', { class: 'slide-fit', style: { width: width + 'px', height: deck.height * scale + 'px' } }, page);
}

// ================================================================== drawing a slide for an export (PNG, PDF, .pptx, SVG)
// The page is laid out by the browser exactly as on screen (off screen, unrotated) — the same fonts, sizes, line
// breaks and positions — and then copied: onto a canvas (pictures and raster PDF) or into an SVG (vector).
// 0.22: nothing is measured before the fonts, the pictures and the formulas are really there (see ready()).
async function waitImages(root) {
  const imgs = [...root.querySelectorAll('img')];
  await Promise.all(imgs.map((im) => (im.complete && im.naturalWidth) || !im.src ? Promise.resolve() :
    new Promise((res) => { im.onload = res; im.onerror = res; setTimeout(res, 8000); })));
  await Promise.all(imgs.map((im) => (im.decode ? im.decode().catch(() => {}) : null)));
}

// Fonts (the engine's own files, see fonts.js), formulas and pictures of a page laid out in `page`
export async function pageReady(deck, indexes, page) {
  const infos = await ensureFonts(deckFamilies(deck));
  const waits = [];
  for (const i of indexes) for (const it of deck.slides[i].items) {
    if (it.type === 'latex' && !it.hidden) waits.push(formulaFor(it.source || '', it.color || '#000000', +it.w / (Math.max(0.1, +(it.size || 24)) / 10), it.align || 'center', deck.formula_preamble || ''));
    if (it.src && !it.hidden) waits.push(mediaUrl(deck._path || '', it.src).catch(() => {}));
  }
  await Promise.all(waits);
  if (document.fonts && document.fonts.ready) await document.fonts.ready;
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (page) await waitImages(page);
  return infos;
}

async function measuredPage(deck, index, deckPath) {
  const flat = clone(deck);
  flat._path = deckPath;
  for (const it of flat.slides[index].items) it._rot = it.rotation, it.rotation = 0;
  const holder = h('div', { class: 'slide-measure' });
  document.body.append(holder);
  const page = slideNode(flat, index, deckPath, { editable: false });
  holder.append(page);
  const fonts = await pageReady(flat, [index], page);
  for (const im of page.querySelectorAll('.slide-clip img')) { const it = flat.slides[index].items.find((i) => i.id === im.closest('.slide-item').dataset.id); if (it) placeCropped(im, it); }
  const origin = page.getBoundingClientRect();
  const rel = (r) => ({ x: r.left - origin.left, y: r.top - origin.top, w: r.width, h: r.height });
  return { flat, holder, page, rel, fonts };
}

export async function slideCanvas(deck, index, deckPath, widthPx) {
  const { flat, holder, page, rel } = await measuredPage(deck, index, deckPath);
  const scale = widthPx / flat.width;
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(flat.width * scale);
  canvas.height = Math.round(flat.height * scale);
  let ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  // page background, band, background picture
  const paper = getComputedStyle(page).backgroundColor || '#fff';
  if (!/^(transparent|rgba\(0, 0, 0, 0\))$/.test(paper)) { ctx.fillStyle = paper; ctx.fillRect(0, 0, flat.width, flat.height); }
  const bg = page.querySelector('.slide-bg');
  if (bg && bg.naturalWidth) {
    if (bg.dataset.fit === 'stretch') ctx.drawImage(bg, 0, 0, flat.width, flat.height);
    else if (bg.dataset.fit === 'contain') drawFitted(ctx, bg, { x: 0, y: 0, w: flat.width, h: flat.height }, 'contain');
    else drawCover(ctx, bg, 0, 0, flat.width, flat.height);
  }
  for (const sel of ['.slide-band']) { const b = page.querySelector(sel); if (b) { const r = rel(b.getBoundingClientRect()); ctx.fillStyle = b.style.background; ctx.fillRect(r.x, r.y, r.w, r.h); } }
  for (const el of page.querySelectorAll('.slide-item')) {
    const item = flat.slides[index].items.find((i) => i.id === el.dataset.id);
    const r = rel(el.getBoundingClientRect());
    const alpha = item.opacity != null ? +item.opacity : 1;
    const target = ctx;
    let layer = null;
    if (alpha < 1) {
      // 0.22: a see-through item is drawn whole on a layer of its own size, then laid on the page at its opacity,
      // as the browser does (text on a see-through shape used to be thinned twice)
      const rad = (item._rot || 0) * Math.PI / 180;
      const bw = Math.abs(r.w * Math.cos(rad)) + Math.abs(r.h * Math.sin(rad)); const bh = Math.abs(r.w * Math.sin(rad)) + Math.abs(r.h * Math.cos(rad));
      const pad = 4 + (+item.line_width || 0);
      layer = { x: r.x + r.w / 2 - bw / 2 - pad, y: r.y + r.h / 2 - bh / 2 - pad, canvas: document.createElement('canvas') };
      layer.canvas.width = Math.max(1, Math.ceil((bw + 2 * pad) * scale)); layer.canvas.height = Math.max(1, Math.ceil((bh + 2 * pad) * scale));
      ctx = layer.canvas.getContext('2d');
      ctx.scale(scale, scale); ctx.translate(-layer.x, -layer.y);
    }
    ctx.save();
    if (item._rot) { ctx.translate(r.x + r.w / 2, r.y + r.h / 2); ctx.rotate(item._rot * Math.PI / 180); ctx.translate(-(r.x + r.w / 2), -(r.y + r.h / 2)); }
    const fill = el.style.background;
    if (fill) { ctx.fillStyle = fill; roundRect(ctx, r.x, r.y, r.w, r.h, item.type === 'text' ? 4 : 0); ctx.fill(); }
    if (item.type === 'shape') await drawSvg(ctx, el.querySelector('svg'), r);
    const picture = item.type === 'image' || item.type === 'gif';
    for (const im of el.querySelectorAll('img')) {
      if (!im.naturalWidth) continue;
      ctx.save();
      if (picture) drawPicture(ctx, im, item, r);
      else drawFitted(ctx, im, rel(im.getBoundingClientRect()), 'stretch');
      ctx.restore();
    }
    if (item.type === 'video') { ctx.fillStyle = '#121417'; ctx.fillRect(r.x, r.y, r.w, r.h); }
    if (item.line_color && +item.line_width > 0 && item.type !== 'shape' && !(picture && !item.src)) {
      ctx.strokeStyle = item.line_color; ctx.lineWidth = +item.line_width;
      if (item.mask === 'ellipse') { ctx.beginPath(); ctx.ellipse(r.x + r.w / 2, r.y + r.h / 2, Math.max(0, r.w / 2 - item.line_width / 2), Math.max(0, r.h / 2 - item.line_width / 2), 0, 0, Math.PI * 2); }
      else roundRect(ctx, r.x + item.line_width / 2, r.y + item.line_width / 2, r.w - item.line_width, r.h - item.line_width, item.type === 'text' ? 4 : +item.radius || 0);
      ctx.stroke();
    }
    drawText(ctx, el, rel);
    ctx.restore();
    if (layer) {
      ctx = target;
      ctx.save(); ctx.globalAlpha = alpha;
      ctx.drawImage(layer.canvas, layer.x, layer.y, layer.canvas.width / scale, layer.canvas.height / scale);
      ctx.restore();
    }
  }
  for (const sel of ['.slide-footer', '.slide-number']) { const b = page.querySelector(sel); if (b) drawText(ctx, b, rel); }
  holder.remove();
  return canvas;
}

function roundRect(ctx, x, y, w, hh, r) {
  ctx.beginPath();
  if (!r) { ctx.rect(x, y, w, hh); return; }
  r = Math.min(r, w / 2, hh / 2);
  ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + hh, r); ctx.arcTo(x + w, y + hh, x, y + hh, r);
  ctx.arcTo(x, y + hh, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function drawCover(ctx, im, x, y, w, hh) {
  const s = Math.max(w / im.naturalWidth, hh / im.naturalHeight);
  const iw = im.naturalWidth * s; const ih = im.naturalHeight * s;
  ctx.save(); ctx.beginPath(); ctx.rect(x, y, w, hh); ctx.clip();
  ctx.drawImage(im, x + (w - iw) / 2, y + (hh - ih) / 2, iw, ih);
  ctx.restore();
}

function drawFitted(ctx, im, r, fit) {
  if (fit === 'stretch' || !im.naturalWidth) { ctx.drawImage(im, r.x, r.y, r.w, r.h); return; }
  const s = fit === 'cover' ? Math.max(r.w / im.naturalWidth, r.h / im.naturalHeight) : Math.min(r.w / im.naturalWidth, r.h / im.naturalHeight);
  const w = im.naturalWidth * s; const hh = im.naturalHeight * s;
  ctx.save(); ctx.beginPath(); ctx.rect(r.x, r.y, r.w, r.h); ctx.clip();
  ctx.drawImage(im, r.x + (r.w - w) / 2, r.y + (r.h - hh) / 2, w, hh);
  ctx.restore();
}

// a picture of a slide in its box r: corners or mask, flips, adjustments, crop and fit as on the page
function drawPicture(ctx, im, item, r) {
  if (item.mask === 'ellipse') { ctx.beginPath(); ctx.ellipse(r.x + r.w / 2, r.y + r.h / 2, r.w / 2, r.h / 2, 0, 0, Math.PI * 2); ctx.clip(); }
  else if (item.radius) { roundRect(ctx, r.x, r.y, r.w, r.h, +item.radius); ctx.clip(); }
  if (item.flip_h || item.flip_v) { ctx.translate(r.x + r.w / 2, r.y + r.h / 2); ctx.scale(item.flip_h ? -1 : 1, item.flip_v ? -1 : 1); ctx.translate(-(r.x + r.w / 2), -(r.y + r.h / 2)); }
  const filter = filterCss(item.filters);
  if (filter && 'filter' in ctx) ctx.filter = filter;
  if (hasCrop(item)) {
    const b = imageBox(item, im.naturalWidth, im.naturalHeight, r.w, r.h);
    ctx.drawImage(im, b.sx, b.sy, b.sw, b.sh, r.x + b.dx, r.y + b.dy, b.dw, b.dh);
  } else drawFitted(ctx, im, r, item.fit);
  if (filter && 'filter' in ctx) ctx.filter = 'none';
}

async function drawSvg(ctx, svg, r) {
  if (!svg) return;
  const data = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(new XMLSerializer().serializeToString(svg))));
  const im = new Image();
  await new Promise((res) => { im.onload = res; im.onerror = res; im.src = data; });
  if (im.naturalWidth || im.width) ctx.drawImage(im, r.x, r.y, r.w, r.h);
}

// Every piece of text where the browser placed it, one word at a time (so justified, centred and wrapped lines keep
// their exact places), with the style it is shown in and its real baseline: `{text, x, y, w, size, family, weight,
// style, color, underline, strike, back, font, …}`; a list bullet is `{dot: true, x, y, r, color}`. Used by the
// canvas and by the vector SVG.
let probe = null;
function metrics(font, size) {
  probe = probe || document.createElement('canvas').getContext('2d');
  probe.font = font;
  const m = probe.measureText('Hxg');
  if (m.fontBoundingBoxAscent != null && m.fontBoundingBoxAscent + m.fontBoundingBoxDescent > 0) return [m.fontBoundingBoxAscent, m.fontBoundingBoxDescent];
  return [size * 0.8, size * 0.2];
}

// how thick this font draws an underline or a strike-through line (its own value, as browsers use; else a tenth)
function lineThickness(st, size) {
  const info = fontInfo(st.fontFamily);
  const style = (parseInt(st.fontWeight, 10) >= 600 ? 'bold' : '') + (st.fontStyle !== 'normal' ? 'italic' : '') || 'regular';
  const own = info && info.line ? (info.line[style] || info.line.regular || 0) : 0;
  return Math.max(1, own ? own * size : size / 10);
}

export function textRuns(root, rel) {
  const runs = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const bulleted = new Set();
  let node;
  while ((node = walker.nextNode())) {
    const text = node.textContent;
    const parent = node.parentElement;
    if (!text.trim() || parent.closest('.slide-placeholder, .slide-play, .slide-empty, .slide-missing')) continue;
    const st = getComputedStyle(parent);
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    const size = parseFloat(st.fontSize);
    const font = `${st.fontStyle} ${st.fontWeight} ${st.fontSize} ${st.fontFamily}`;
    const [ascent, descent] = metrics(font, size);
    let lines = '';
    for (let e = parent; e && e !== root.parentElement; e = e.parentElement) lines += ' ' + (getComputedStyle(e).textDecorationLine || '');
    const back = st.backgroundColor && !/^(transparent|rgba\(0, 0, 0, 0\))$/.test(st.backgroundColor) && parent.tagName === 'SPAN' ? st.backgroundColor : '';
    const thick = lineThickness(st, size);
    const base = { size, font, family: st.fontFamily, weight: st.fontWeight, style: st.fontStyle, color: st.color, underline: lines.includes('underline'),
      strike: lines.includes('line-through'), back, spacing: st.letterSpacing !== 'normal' ? st.letterSpacing : '', thick,
      under: Math.max(1, Math.ceil(thick / 2)), through: Math.round(ascent) / 3 };
    const emit = (start, end) => {
      range.setStart(node, start); range.setEnd(node, end);
      const rects = [...range.getClientRects()].filter((r) => r.width > 0 || r.height > 0);
      if (!rects.length) return;
      if (rects.length > 1 && end - start > 1) {            // a word broken over two lines: letter by letter
        let from = start; let top = null;
        for (let i = start; i < end; i += 1) {
          range.setStart(node, i); range.setEnd(node, i + 1);
          const r = range.getClientRects()[0];
          if (!r) continue;
          if (top !== null && Math.abs(r.top - top) > 2) { emit(from, i); from = i; }
          top = r.top;
        }
        if (from > start) { emit(from, end); return; }
      }
      const r = rel(rects[0]);
      // the baseline: the line box of the text is its ascent plus its descent
      const y = r.y + (r.h - (ascent + descent)) / 2 + ascent;
      runs.push(Object.assign({ text: text.slice(start, end), x: r.x, y, w: r.w, top: r.y, h: r.h }, base));
    };
    // words, and the spaces between them when a line runs under or through them or they are highlighted
    const pieces = base.underline || base.strike || back ? /\S+|[^\S\n]+/g : /\S+/g;
    for (const m of text.matchAll(pieces)) emit(m.index, m.index + m[0].length);
    const li = parent.closest('li');
    if (li && !bulleted.has(li) && li.firstChild && (li.firstChild === node || li.firstChild.contains(node))) {
      bulleted.add(li);
      range.setStart(node, 0); range.setEnd(node, Math.min(1, text.length));
      const rr = range.getClientRects()[0];
      if (rr) {
        // the marker of a list item, where and how large the browser draws it (it is not text of the page)
        const r = rel(rr);
        const ls = getComputedStyle(li);
        const lsize = parseFloat(ls.fontSize);
        const [lascent, ldescent] = metrics(`${ls.fontStyle} ${ls.fontWeight} ${ls.fontSize} ${ls.fontFamily}`, lsize);
        const baseline = r.y + (r.h - (ascent + descent)) / 2 + ascent;
        const left = rel(li.getBoundingClientRect()).x + parseFloat(ls.paddingLeft || 0);
        const a = Math.round(lascent); const twoThirds = Math.floor(a * 2 / 3);
        if (li.parentElement && li.parentElement.tagName === 'OL') {
          const mark = `${[...li.parentElement.children].indexOf(li) + 1}. `;
          probe.font = `${ls.fontStyle} ${ls.fontWeight} ${ls.fontSize} ${ls.fontFamily}`;
          const w = probe.measureText(mark).width;
          runs.push({ text: mark.trimEnd(), x: left - w, y: baseline, w, top: baseline - lascent, h: lascent + ldescent, size: lsize, font: probe.font, family: ls.fontFamily, weight: ls.fontWeight,
            style: ls.fontStyle, color: ls.color, underline: false, strike: false, back: '', spacing: '', thick: 1, under: 1, through: 0 });
        } else {
          const d = Math.floor((twoThirds + 1) / 2);
          runs.push({ dot: true, x: left - (twoThirds + 8) + 1 + d / 2, y: baseline - a + Math.floor(3 * (a - twoThirds) / 2) + d / 2, r: d / 2, color: ls.color });
        }
      }
    }
  }
  return runs;
}

function drawText(ctx, root, rel) {
  for (const run of textRuns(root, rel)) {
    ctx.fillStyle = run.color;
    if (run.dot) { ctx.beginPath(); ctx.arc(run.x, run.y, run.r, 0, Math.PI * 2); ctx.fill(); continue; }
    ctx.font = run.font;
    if ('letterSpacing' in ctx) ctx.letterSpacing = run.spacing || '0px';
    ctx.textBaseline = 'alphabetic';
    if (run.back) { ctx.fillStyle = run.back; ctx.fillRect(run.x, run.top, run.w, run.h); ctx.fillStyle = run.color; }
    if (run.text.trim()) ctx.fillText(run.text, run.x, run.y);
    if (run.underline) ctx.fillRect(run.x, run.y + run.under, run.w, run.thick);
    if (run.strike) ctx.fillRect(run.x, run.y - run.through, run.w, run.thick);
  }
}

// ------------------------------------------------------------------ 0.22: a page as a vector drawing (SVG)
// Text stays text, shapes stay shapes, pictures are embedded: a scalable page for print, and what the asset studio
// keeps. Picture adjustments are written as CSS filters (shown by browsers; other programs may ignore them).
const xml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const n2 = (v) => Math.round(v * 100) / 100;

async function dataUrl(img) {
  if (!img.src || img.src.startsWith('data:')) return img.src || '';
  const blob = await (await fetch(img.src)).blob();
  return new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result)); fr.onerror = rej; fr.readAsDataURL(blob); });
}

function textSvg(root, rel) {
  let out = '';
  for (const run of textRuns(root, rel)) {
    if (run.dot) { out += `<circle cx="${n2(run.x)}" cy="${n2(run.y)}" r="${n2(run.r)}" fill="${xml(run.color)}"/>`; continue; }
    if (run.back) out += `<rect x="${n2(run.x)}" y="${n2(run.top)}" width="${n2(run.w)}" height="${n2(run.h)}" fill="${xml(run.back)}"/>`;
    if (run.text.trim()) {
      out += `<text x="${n2(run.x)}" y="${n2(run.y)}" font-family="${xml(run.family.replace(/"/g, "'"))}" font-size="${n2(run.size)}" font-weight="${xml(run.weight)}"`
        + `${run.style !== 'normal' ? ` font-style="${xml(run.style)}"` : ''}${run.spacing ? ` letter-spacing="${xml(run.spacing)}"` : ''}`
        + ` fill="${xml(run.color)}" xml:space="preserve">${xml(run.text)}</text>`;
    }
    // the lines are drawn as the page draws them (a viewer's own underline would sit elsewhere)
    if (run.underline) out += `<rect x="${n2(run.x)}" y="${n2(run.y + run.under)}" width="${n2(run.w)}" height="${n2(run.thick)}" fill="${xml(run.color)}"/>`;
    if (run.strike) out += `<rect x="${n2(run.x)}" y="${n2(run.y - run.through)}" width="${n2(run.w)}" height="${n2(run.thick)}" fill="${xml(run.color)}"/>`;
  }
  return out;
}

export async function slideSvg(deck, index, deckPath) {
  const { flat, holder, page, rel } = await measuredPage(deck, index, deckPath);
  const W = flat.width; const H = flat.height;
  let defs = ''; let body = ''; let clips = 0;
  const paper = getComputedStyle(page).backgroundColor || '';
  if (paper && !/^(transparent|rgba\(0, 0, 0, 0\))$/.test(paper)) body += `<rect width="${W}" height="${H}" fill="${xml(paper)}"/>`;
  const bg = page.querySelector('.slide-bg');
  if (bg && bg.naturalWidth) body += `<image href="${xml(await dataUrl(bg))}" x="0" y="0" width="${W}" height="${H}" preserveAspectRatio="${{ contain: 'xMidYMid meet', stretch: 'none' }[bg.dataset.fit] || 'xMidYMid slice'}"/>`;
  const band = page.querySelector('.slide-band');
  if (band) { const r = rel(band.getBoundingClientRect()); body += `<rect x="${n2(r.x)}" y="${n2(r.y)}" width="${n2(r.w)}" height="${n2(r.h)}" fill="${xml(band.style.background)}"/>`; }
  for (const el of page.querySelectorAll('.slide-item')) {
    const item = flat.slides[index].items.find((i) => i.id === el.dataset.id);
    const r = rel(el.getBoundingClientRect());
    const picture = item.type === 'image' || item.type === 'gif';
    if (picture && !item.src) continue;
    const cx = n2(r.x + r.w / 2); const cy = n2(r.y + r.h / 2);
    const opacity = item.opacity != null && +item.opacity < 1 ? ` opacity="${+item.opacity}"` : '';
    let g = '';
    if (el.style.background) g += `<rect x="${n2(r.x)}" y="${n2(r.y)}" width="${n2(r.w)}" height="${n2(r.h)}" rx="${item.type === 'text' ? 4 : 0}" fill="${xml(el.style.background)}"/>`;
    if (item.type === 'shape') {
      const svg = el.querySelector('svg');
      if (svg) g += `<g transform="translate(${n2(r.x)} ${n2(r.y)})">${[...svg.childNodes].map((c) => new XMLSerializer().serializeToString(c)).join('').replace(/ xmlns="http:\/\/www\.w3\.org\/2000\/svg"/g, '')}</g>`;
    }
    for (const im of el.querySelectorAll('img')) {
      if (!im.naturalWidth) continue;
      const href = xml(await dataUrl(im));
      if (!picture) { const ir = rel(im.getBoundingClientRect()); g += `<image href="${href}" x="${n2(ir.x)}" y="${n2(ir.y)}" width="${n2(ir.w)}" height="${n2(ir.h)}" preserveAspectRatio="none"/>`; continue; }
      let clip = '';
      if (item.mask === 'ellipse' || +item.radius) {
        clips += 1;
        defs += `<clipPath id="clip${clips}">${item.mask === 'ellipse' ? `<ellipse cx="${cx}" cy="${cy}" rx="${n2(r.w / 2)}" ry="${n2(r.h / 2)}"/>`
          : `<rect x="${n2(r.x)}" y="${n2(r.y)}" width="${n2(r.w)}" height="${n2(r.h)}" rx="${n2(Math.min(+item.radius, r.w / 2, r.h / 2))}"/>`}</clipPath>`;
        clip = ` clip-path="url(#clip${clips})"`;
      }
      const flip = item.flip_h || item.flip_v ? ` transform="translate(${cx} ${cy}) scale(${item.flip_h ? -1 : 1} ${item.flip_v ? -1 : 1}) translate(${-cx} ${-cy})"` : '';
      const filter = filterCss(item.filters);
      const b = imageBox(item, im.naturalWidth, im.naturalHeight, r.w, r.h);
      // the part of the picture that is shown, mapped onto its place in the box (the crop and the fit)
      g += `<g${clip}><g${flip}${filter ? ` style="filter:${xml(filter)}"` : ''}><svg x="${n2(r.x + b.dx)}" y="${n2(r.y + b.dy)}" width="${n2(b.dw)}" height="${n2(b.dh)}" viewBox="${n2(b.sx)} ${n2(b.sy)} ${n2(b.sw)} ${n2(b.sh)}" preserveAspectRatio="none" overflow="hidden">`
        + `<image href="${href}" width="${im.naturalWidth}" height="${im.naturalHeight}" preserveAspectRatio="none"/></svg></g></g>`;
    }
    if (item.type === 'video') g += `<rect x="${n2(r.x)}" y="${n2(r.y)}" width="${n2(r.w)}" height="${n2(r.h)}" fill="#121417"/>`;
    if (item.line_color && +item.line_width > 0 && item.type !== 'shape') {
      const lw = +item.line_width;
      g += item.mask === 'ellipse' ? `<ellipse cx="${cx}" cy="${cy}" rx="${n2(r.w / 2 - lw / 2)}" ry="${n2(r.h / 2 - lw / 2)}" fill="none" stroke="${xml(item.line_color)}" stroke-width="${lw}"/>`
        : `<rect x="${n2(r.x + lw / 2)}" y="${n2(r.y + lw / 2)}" width="${n2(r.w - lw)}" height="${n2(r.h - lw)}" rx="${item.type === 'text' ? 4 : n2(+item.radius || 0)}" fill="none" stroke="${xml(item.line_color)}" stroke-width="${lw}"/>`;
    }
    g += textSvg(el, rel);
    body += `<g${item._rot ? ` transform="rotate(${+item._rot} ${cx} ${cy})"` : ''}${opacity}>${g}</g>`;
  }
  for (const sel of ['.slide-footer', '.slide-number']) { const b = page.querySelector(sel); if (b) body += textSvg(b, rel); }
  holder.remove();
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${defs ? `<defs>${defs}</defs>` : ''}${body}</svg>\n`;
}

// ================================================================== a figure on a new slide (LaTeX page › Add to a presentation, SPM Studio)
export async function addFigureToDeck(deckPath, file) {
  const r = await api.request('POST', `${B}/media${qs({ path: deckPath, name: file.name })}`, file);
  const got = await api.get(`${B}/deck${qs({ path: deckPath })}`);
  const deck = got.deck;
  const size = await imageSize(file);
  const slide = newSlide('title_only', deck.theme, [deck.width, deck.height], file.name.replace(/\.[^.]+$/, '').replace(/_/g, ' '));
  const top = 124;
  const s = Math.min((deck.width - 96) / size.w, (deck.height - top - 40) / size.h);
  const w = size.w * s; const hh = size.h * s;
  slide.items.push(makeItem(r.kind, (deck.width - w) / 2, top + (deck.height - top - 40 - hh) / 2, w, hh, { src: r.src }));
  deck.slides.push(slide);
  await api.put(`${B}/deck`, { path: deckPath, deck, base_mtime: got.mtime });
}

function imageSize(file) {
  return new Promise((res) => {
    if (/^video\//.test(file.type)) { res({ w: 1280, h: 720 }); return; }
    const im = new Image();
    im.onload = () => { res({ w: im.naturalWidth || 800, h: im.naturalHeight || 600 }); URL.revokeObjectURL(im.src); };
    im.onerror = () => res({ w: 800, h: 600 });
    im.src = URL.createObjectURL(file);
  });
}

// ================================================================== the page
export class SlidesView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.path = '';
    this.deck = null;
    this.index = 0;
    this.selected = new Set();
    this.undoStack = [];
    this.redoStack = [];
    this.clipboard = [];
    this.zoom = null;
    this.propTab = 'format';
    this.studio = null;                                  // 0.22: {path, edit, editable, name} while an asset is drawn
    this.returnTo = null;
    this.sizes = Object.assign({ thumbsOpen: true, propsOpen: true, chatOpen: false }, load(SIZES, true) || {});
    // 0.23.2: hiding the slide list squeezed the page to nothing: the panels are shown again once
    if ((this.sizes.layout || 0) < 2) { Object.assign(this.sizes, { thumbsOpen: true, propsOpen: true, layout: 2 }); store(SIZES, this.sizes); }
    if (phone()) Object.assign(this.sizes, { thumbsOpen: false, propsOpen: false, chatOpen: false });
    // 0.23.2: turning a phone or tablet across the phone width closes the side panels (phone) or brings back the
    // ones you had open (tablet, computer), so a page never ends up covered by its own panels after a rotation
    if (window.matchMedia) window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').addEventListener('change', (e) => this.phoneChanged(e.matches));
    formulaListeners.push(() => { clearTimeout(this.formulaTimer); this.formulaTimer = setTimeout(() => this.refreshThumbs(), 600); });
  }

  conf() { return (this.overview && this.overview.settings) || {}; }

  async mount(container) {
    this.container = container;
    this.shell();
    try { this.overview = await api.get(B); } catch (e) { put(this.mainEl, h('div', { class: 'empty' }, h('p', {}, e.message))); return; }
    if (this.hooks.poster) {
      try { await this.openDeck(this.path, false); } catch { this.hooks.poster.back(); }
      return;
    }
    const wanted = this.path || load(LAST);
    if (wanted) { try { await this.openDeck(wanted, true); return; } catch { /* the list */ } }
    this.welcome();
  }

  goHome() { return this.hooks.poster ? null : this.leave(); }

  // the editor's frame; the start screen (welcome) replaces it, opening a presentation brings it back
  shell() {
    if (this.page && this.page.isConnected && this.page.classList.contains('slides-page')) return;
    put(this.container);
    this.titleEl = h('h1', {}, 'Presentations');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row doc-actions' });
    // 0.21: the Poster page edits a poster with this editor (hooks.poster): the arrow goes back to its project
    this.backEl = button(this.hooks.poster ? 'Back to the project' : 'All presentations', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn',
      onclick: () => this.leave() });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), this.backEl, h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actionsEl);
    this.mainEl = h('div', { class: 'doc-main slides-main' });
    this.page = h('div', { class: 'doc-page slides-page' + (this.hooks.poster ? ' poster-mode' : '') }, top, this.mainEl);
    this.container.append(this.page);
  }

  isPoster() { return !!(this.overview && this.overview.poster_sizes && this.deck && this.overview.poster_sizes[this.deck.size]); }

  async leave() {
    if (this.studio) { await this.leaveStudio(); return; }
    await this.save();
    if (this.hooks.poster) { this.hooks.poster.back(); return; }
    store(LAST, '');
    this.overview = await api.get(B).catch(() => this.overview);
    this.welcome();
  }

  // ------------------------------------------------------------------ no presentation yet
  // 0.24: the start screen, like the Posters page: new, import, then every presentation with its first slide
  welcome() {
    this.path = '';
    this.deck = null;
    const ov = this.overview || {};
    const others = (ov.recent || []).filter((r) => !(ov.decks || []).some((d) => d.path === r.path));
    const home = new Home({
      title: 'Presentations', sub: 'Talks and slides with LaTeX formulas, made and presented here — from the computer or the phone.',
      menuButton: this.hooks.menuButton,
      before: !ov.tex ? h('p', { class: 'muted small-text' }, 'LaTeX is not installed on the computer where Mona runs: LaTeX boxes show formulas only. ',
        button('Install LaTeX', { kind: 'small', icon: 'download', onclick: () => this.installTex() })) : null,
      choices: [
        { title: 'New presentation', text: 'From a template, in 16:9, 4:3 or 16:10.', icon: 'slides', onclick: () => this.newDeckDialog() },
        { title: 'Import', text: 'A presentation file (.pptx) or an exported presentation (.zip).', icon: 'import', onclick: () => this.importFile() },
      ],
      heading: 'Presentations', items: [...(ov.decks || []), ...others], sortKey: 'mona-slides-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName('title')]],
      search: (d) => d.title + ' ' + d.path,
      empty: { icon: 'slides', title: 'No presentation yet.', text: 'Start one above, or import a .pptx file.' },
      card: (d) => ({
        title: d.title, icon: 'slides', tip: d.path, changed: d.modified, meta: d.folder || '',
        thumb: async (box) => {
          const r = await api.get(`${B}/deck${qs({ path: d.path })}`);
          if (!r.deck || !r.deck.slides || !r.deck.slides.length) return;
          r.deck._path = r.path;
          put(box, fittedSlide(r.deck, 0, r.path, Math.max(200, box.clientWidth || 260)));
        },
        open: () => this.openDeck(d.path),
        menu: (anchor) => menu(anchor, [{ label: 'Open', icon: 'folder-open', onclick: () => this.openDeck(d.path) }]),
      }),
      footer: h('span', {}, 'Presentations are in ', h('code', {}, ov.root || ''), ' (Settings › General › Default folder). Mona can write slides: open one and ask in the Mona panel.'),
    });
    home.render(this.container);
    this.page = home.el;
  }

  async newDeckDialog() {
    const ov = this.overview || {};
    const name = h('input', { type: 'text', placeholder: 'Presentation name', 'aria-label': 'Presentation name' });
    const template = h('select', { 'aria-label': 'Template' }, (ov.templates || []).map((t) => h('option', { value: t.name, selected: t.name.replace(/\.json$/, '') === this.conf().slides_default_template }, t.label)),
      h('option', { value: '(none)' }, 'No template'));
    const size = h('select', { 'aria-label': 'Slide size' }, (ov.sizes || ['16:9']).map((x) => h('option', { value: x, selected: x === this.conf().slides_size }, x)));
    const where = locationField(ov.root || '', 'Where the presentation goes');
    const ok = await dialog('New presentation', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
      h('label', { class: 'field' }, h('span', {}, 'Template'), template), h('label', { class: 'field' }, h('span', {}, 'Size'), size),
      h('label', { class: 'field' }, h('span', {}, 'Location'), where.el)), [{ label: 'Cancel' }, { label: 'Create', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    const folder = where.value() && where.value() !== ov.root ? where.value() : '';
    try { const r = await api.post(B, { name: name.value.trim() || 'Presentation', template: template.value, size: size.value, folder }); await this.openDeck(r.path); }
    catch (e) { toast(e.message, 'error'); }
  }

  // 0.20: one Import: the page works out what the file is
  async importFile() {
    const [file] = await pickFiles('.pptx,.zip,.spmdeck');
    if (!file) return;
    const kind = /\.pptx$/i.test(file.name) ? 'pptx' : 'zip';
    try { const r = await api.request('POST', `${B}/import${qs({ name: file.name, kind })}`, file); await this.openDeck(r.path); }
    catch (e) { toast(e.message, 'error'); }
  }

  async installTex() {
    const t = toast('Installing LaTeX for Mona…');
    try {
      let job = await api.post('/api/v1/docs/latex/engine', {});
      while (job.running) { await new Promise((r) => setTimeout(r, 1200)); job = await api.get(`/api/v1/docs/latex/install/${job.id}`); }
      if (!job.ok) throw new Error(job.message);
      toast('LaTeX is installed');
      this.overview = await api.get(B);
      if (!this.path) this.welcome();
    } catch (e) { toast(e.message, 'error'); }
    if (t && t.remove) t.remove();
  }

  // ------------------------------------------------------------------ a presentation is open
  async openDeck(path, quiet = false) {
    this.shell();
    const r = await api.get(`${B}/deck${qs({ path })}`).catch((e) => { if (!quiet) toast(e.message, 'error'); throw e; });
    if (this.path && this.path !== r.path) await this.save();
    this.path = r.path;
    this.deck = r.deck;
    this.mtime = r.mtime;
    this.state_ = JSON.stringify(this.deck);
    this.undoStack = [];
    this.redoStack = [];
    this.dirty = false;
    this.index = Math.min(this.index, this.deck.slides.length - 1);
    if (!quiet) this.index = 0;
    this.selected.clear();
    this.chatId = '';
    if (!this.hooks.poster && !this.studio) store(LAST, this.path);
    this.layout();
    this.renderAll();
    this.startChat();
    this.reportOpen();
    this.loadFonts();
  }

  // 0.22: the fonts of this deck, as the computer where Mona runs has them (fonts.js): the page is drawn again once
  // they are loaded, and a font that is replaced is named once
  async loadFonts(again = false) {
    if (!this.deck) return [];
    const path = this.path;
    const before = this.fontKey;
    const families = deckFamilies(this.deck);
    this.fontKey = families.join('|');
    if (!again && before === this.fontKey) return this.fontInfos || [];
    let infos = [];
    try { infos = await ensureFonts(families); } catch { return []; }
    if (path !== this.path || !this.deck) return infos;
    this.fontInfos = infos;
    if (!this.editing) { this.renderStage(); this.refreshThumbs(); }
    reportFonts(infos);
    return infos;
  }

  slides() { return this.deck.slides; }
  slide() { return this.deck.slides[this.index]; }
  theme() { return this.deck.theme; }
  size() { return [+this.deck.width, +this.deck.height]; }
  items() { return this.slide().items.filter((i) => this.selected.has(i.id)); }
  title() { return this.deck.title || this.path.split(/[\\/]/).slice(-2, -1)[0]; }

  layout() {
    this.ribbonEl = h('div', { class: 'doc-ribbon' });
    this.thumbsEl = h('aside', { class: 'slide-thumbs', tabindex: '0' });
    this.stageEl = h('div', { class: 'slide-stage', tabindex: '0' });
    this.notesEl = h('textarea', { class: 'slide-notes', placeholder: 'Click to add speaker notes', 'aria-label': 'Speaker notes' });
    this.notesEl.addEventListener('input', () => { this.slide().notes = this.notesEl.value; this.commitSoon(); });
    this.statusEl = h('div', { class: 'code-status small-text' });
    this.propsEl = h('aside', { class: 'slide-props' });
    this.chatHost = h('div', { class: 'code-chat-body' });
    this.chatPane = h('aside', { class: 'code-chat doc-chat' }, h('div', { class: 'code-chat-head' }, h('strong', {}, 'Mona'),
      h('span', { class: 'muted small-text grow' }, 'works on this presentation'),
      button('Open in Chats', { icon: 'chat', iconOnly: true, kind: 'ghost small', onclick: () => this.chatId && (location.hash = '#/chat/' + this.chatId) }),
      button('Hide', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('chatOpen') })), this.chatHost);
    const center = h('div', { class: 'slide-center' }, this.ribbonEl, this.stageEl, this.notesEl, this.statusEl);
    put(this.mainEl, this.thumbsEl, center, this.propsEl, this.chatPane);
    this.stageEl.addEventListener('keydown', (e) => this.stageKey(e));
    this.stageEl.addEventListener('pointerdown', (e) => this.stageDown(e));
    this.stageEl.addEventListener('dblclick', (e) => this.stageDouble(e));
    this.stageEl.addEventListener('contextmenu', (e) => this.stageMenu(e));
    this.stageEl.addEventListener('dragover', (e) => { e.preventDefault(); });
    this.stageEl.addEventListener('drop', (e) => this.dropFiles(e));
    this.stageEl.addEventListener('paste', (e) => this.pasteEvent(e));
    this.stageEl.addEventListener('wheel', (e) => { if (e.ctrlKey) { e.preventDefault(); this.zoom = Math.max(0.2, Math.min(4, (this.zoom || this.fitScale()) * (e.deltaY < 0 ? 1.1 : 1 / 1.1))); this.renderStage(); } }, { passive: false });
    this.thumbsEl.addEventListener('keydown', (e) => { if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); this.deleteSlide(); } });
    if (window.ResizeObserver) new ResizeObserver(() => { if (!this.zoom) this.renderStage(); }).observe(this.stageEl);
    this.applySizes();
  }

  phoneChanged(isPhone) {
    const saved = load(SIZES, true) || {};
    for (const k of ['thumbsOpen', 'propsOpen', 'chatOpen']) this.sizes[k] = isPhone ? false : (k in saved ? saved[k] : { thumbsOpen: true, propsOpen: true, chatOpen: false }[k]);
    if (!this.mainEl || !this.mainEl.isConnected) return;
    this.applySizes();
    if (this.renderTop) this.renderTop();
    requestAnimationFrame(() => this.renderStage());
  }

  applySizes() {
    for (const k of ['thumbs', 'props', 'chat']) this.mainEl.classList.toggle('no-' + k, !this.sizes[k + 'Open']);
  }

  toggle(key) {
    this.sizes[key] = !this.sizes[key];
    if (phone() && this.sizes[key]) for (const k of ['thumbsOpen', 'propsOpen', 'chatOpen']) if (k !== key) this.sizes[k] = false;
    store(SIZES, this.sizes);
    this.applySizes();
    this.renderTop();
    if (key === 'chatOpen' && this.sizes.chatOpen) this.startChat();
    requestAnimationFrame(() => this.renderStage());
  }

  renderAll() {
    this.renderTop();
    this.fillRibbon();
    this.refreshThumbs();
    this.showSlide(this.index);
  }

  renderTop() {
    if (!this.deck) return;
    this.titleEl.textContent = this.title() + (this.dirty ? ' •' : '');
    this.backEl.hidden = false;
    if (this.studio) {                                   // 0.22: drawing an asset
      put(this.subEl, h('span', { class: 'muted small-text' }, `Asset studio · ${Math.round(this.deck.width)} × ${Math.round(this.deck.height)} px${this.studio.edit ? ' · editing a copy' : ''}`));
      put(this.actionsEl,
        button('File', { icon: 'menu', kind: 'tool', onclick: (e) => menu(e.currentTarget, [
          { label: 'Save asset…', icon: 'save', onclick: () => this.saveStudio() },
          { label: 'Export as SVG (vector)…', icon: 'export', onclick: () => this.exportSvg() },
          { label: 'Document fonts…', icon: 'font', onclick: () => this.showFonts() },
          '-', { label: 'Back to my page', icon: 'arrow-left', onclick: () => this.leaveStudio() }]) }),
        h('span', { class: 'sep' }),
        button('Save asset', { icon: 'save', kind: 'primary', title: 'Keep the drawing in your assets', onclick: () => this.saveStudio() }),
        button('Properties', { icon: 'layout-columns', iconOnly: true, kind: this.sizes.propsOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('propsOpen') }));
      return;
    }
    put(this.subEl, h('span', { class: 'muted small-text' }, this.hooks.poster ? `Poster · ${this.deck.size}` : `Slide ${this.index + 1} of ${this.slides().length} · ${this.deck.size}`));
    put(this.actionsEl,
      button('File', { icon: 'menu', kind: 'tool', title: 'New, open, import, save as, templates, export', onclick: (e) => this.fileMenu(e.currentTarget) }),
      button('Slides', { icon: 'sidebar', iconOnly: true, kind: this.sizes.thumbsOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('thumbsOpen') }),
      this.hooks.poster ? button('From the abstract', { icon: 'refresh', kind: 'tool', title: 'Bring the title, authors, text, captions and references up to date with the abstract (the boxes keep their place); new figures are added',
        onclick: async () => { await this.save(); await this.hooks.poster.sync(); await this.reload(); } }) : null,
      ...linkedApps().map((app) => button('From ' + app.name, { icon: 'scan', kind: 'ghost', title: `Add a figure from ${app.name}`, onclick: (e) => menu(e.currentTarget, [
        { label: 'Export the open scan onto a new slide…', onclick: () => this.exportFromScan(app, 'new') },
        { label: 'Export the open scan onto this slide…', onclick: () => this.exportFromScan(app, 'current') }]) })),
      button(this.sizes.chatOpen ? 'Hide Mona' : 'Mona', { icon: 'ai', kind: this.sizes.chatOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('chatOpen') }),
      h('span', { class: 'sep' }),
      button('Save (Ctrl+S)', { icon: 'save', iconOnly: true, kind: 'ghost', onclick: () => this.save(true) }),
      h('span', { class: 'split-btn' },
        button('Present', { icon: 'play', kind: 'primary', title: 'Slide show from the beginning (F5)', onclick: () => this.present(0) }),
        button('Present options', { icon: 'chevron-down', iconOnly: true, kind: 'primary', onclick: (e) => menu(e.currentTarget, [
          { label: 'From the beginning', hint: 'F5', onclick: () => this.present(0) },
          { label: 'From this slide', hint: 'Shift+F5', onclick: () => this.present(this.index) }]) })),
      button('Properties', { icon: 'layout-columns', iconOnly: true, kind: this.sizes.propsOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('propsOpen') }));
  }

  fileMenu(anchor) {
    const poster = !!this.hooks.poster;
    menu(anchor, [
      poster ? null : { label: 'New presentation…', icon: 'plus', onclick: () => this.newDeckDialog() },
      poster ? null : { label: 'Open…', icon: 'folder-open', onclick: async () => { await this.save(); this.overview = await api.get(B).catch(() => this.overview); this.welcome(); } },
      poster ? null : { label: 'Import…', icon: 'import', onclick: () => this.importFile() },
      poster ? null : '-',
      { label: 'Save', hint: 'Ctrl+S', icon: 'save', onclick: () => this.save(true) },
      poster ? null : { label: 'Save as… (copy)', onclick: () => this.saveAs() },
      { label: 'Save as template…', onclick: () => this.saveTemplate() },
      { label: 'Apply a template…', onclick: () => this.applyTemplate() },
      { label: poster ? 'Save this page as a template…' : 'Save this slide as a template…', icon: 'template', onclick: () => this.savePageTemplateDialog() },
      { label: 'Import an SVG as a template…', icon: 'import', onclick: () => this.importSvgTemplate() },
      { label: 'Templates and assets…', icon: 'library', onclick: () => this.openAssets('templates') },
      '-',
      { label: 'Export as PDF…', icon: 'file-pdf', onclick: () => this.exportPdf() },
      { label: 'Print / save as PDF (vector)…', onclick: () => this.printDeck() },
      { label: 'Export as .pptx…', icon: 'file-slides', onclick: () => this.exportPptx() },
      { label: 'Export slides as PNG images…', icon: 'image', onclick: () => this.exportPng() },
      { label: poster ? 'Export the poster as SVG (vector)…' : 'Export this slide as SVG (vector)…', icon: 'export', onclick: () => this.exportSvg() },
      { label: 'Export as .zip (to share)…', icon: 'archive', onclick: () => this.exportZip() },
      '-',
      { label: 'Document fonts…', icon: 'font', onclick: () => this.showFonts() },
      { label: 'Rename…', icon: 'rename', onclick: () => this.rename() },
      { label: poster ? 'Back to the project' : 'Close', icon: 'close', onclick: () => this.leave() },
    ]);
  }

  // ------------------------------------------------------------------ ribbon
  fillRibbon() {
    const b = (label, ic, title, fn, iconOnly = false) => button(label, { icon: ic, iconOnly, kind: 'ghost small', title, onclick: fn });
    const sep = () => h('span', { class: 'sep' });
    const t = this.theme();
    this.fontBox = h('input', { type: 'text', class: 'font-box', list: 'slide-fonts', value: t.body_font || 'Inter', title: 'Font of the selected text', 'aria-label': 'Font' });
    this.fontBox.addEventListener('change', () => this.charFormat({ family: this.fontBox.value }));
    this.sizeBox = h('input', { type: 'number', class: 'size-box', min: 6, max: 160, value: Math.round(t.body_size || 20), title: 'Font size of the selected text (pt)', 'aria-label': 'Font size' });
    this.sizeBox.addEventListener('change', () => this.charFormat({ size: +this.sizeBox.value }));
    for (const el of [this.fontBox, this.sizeBox]) el.addEventListener('pointerdown', () => this.keepTextSelection());
    this.colorBox = h('input', { type: 'color', value: '#1a1d22', title: 'Text colour', 'aria-label': 'Text colour' });
    this.colorBox.addEventListener('pointerdown', () => this.keepTextSelection());
    this.colorBox.addEventListener('input', () => this.charFormat({ color: this.colorBox.value }));
    const keep = (el) => { el.addEventListener('mousedown', (e) => e.preventDefault()); return el; };
    // 0.22: the favourites (the Scientific Graphics palette, your colours) for the text colour
    const textFav = keep(b('Favourite colours', 'palette', 'Text colour: favourites (Scientific Graphics palette, your colours)', () => { this.keepTextSelection(); swatchPopover(textFav, { value: this.colorBox.value, theme: this.theme(),
      onpick: (hex) => { this.colorBox.value = hex; this.charFormat({ color: hex }); } }); }, true));
    textFav.classList.add('swatch-btn');
    textFav.addEventListener('pointerdown', () => this.keepTextSelection());
    const fontOptions = h('datalist', { id: 'slide-fonts' }, FONTS.map((f) => h('option', { value: f })));
    fontList().then((list) => {                          // the fonts of the computer where Mona runs come first
      const names = [...new Set(list.map((f) => f.family).concat(FONTS))];
      if (names.length) put(fontOptions, names.map((f) => h('option', { value: f })));
    });
    put(this.ribbonEl,
      fontOptions,
      b('Undo', 'undo', 'Undo (Ctrl+Z)', () => this.undo(), true), b('Redo', 'redo', 'Redo (Ctrl+Y)', () => this.redo(), true), sep(),
      h('span', { class: 'split-btn' }, b('New slide', 'plus', 'New slide (Ctrl+M) — arrow: choose the layout', () => this.newSlide('title_content')),
        b('Layouts', 'chevron-down', 'Choose the layout', (e) => menu(e.currentTarget, Object.entries(LAYOUTS).map(([k, l]) => ({ label: l, onclick: () => this.newSlide(k) }))), true)),
      b('Duplicate slide', 'copy', 'Duplicate slide', () => this.duplicateSlide(), true),
      b('Delete slide', 'trash', 'Delete slide', () => this.deleteSlide(), true), sep(),
      b('Text', 'text', 'Text box', () => this.addText()),
      b('LaTeX', 'sigma', 'LaTeX text box: write LaTeX, it is compiled and shown automatically', () => this.addLatex()),
      b('Image', 'image', 'Picture (PNG, JPG, SVG, PDF)', () => this.addMediaDialog('image')),
      b('GIF', 'gif', 'Animated GIF', () => this.addMediaDialog('gif')),
      b('Video', 'video', 'Video (MP4, MOV, WebM…)', () => this.addMediaDialog('video')),
      b('Shape', 'shape', 'Rectangle, rounded rectangle, ellipse, triangle, polygon, star, line, arrow — or draw a path whose points stay editable', (e) => menu(e.currentTarget, SHAPES.map(([k, l]) => ({ label: l, onclick: () => this.addShape(k) })).concat(['-',
        { label: 'Draw freehand', icon: 'pen', onclick: () => this.drawPath('free') },
        { label: 'Draw point by point (double-click ends)', icon: 'nodes', onclick: () => this.drawPath('line') }]))),
      b('Scientific Graphics', 'atom', 'Scientific Graphics: symbols, surface frames, ready-made blocks and pages (Ctrl+Shift+G opens it when nothing is selected)', () => this.openGraphics()),
      b('Assets', 'library', 'Your assets and templates: place, create, edit, import, export', () => this.openAssets()), sep(),
      this.fontBox, this.sizeBox,
      keep(b('Bold', 'bold', 'Bold', () => this.charFormat({ toggle: 'bold' }), true)),
      keep(b('Italic', 'italic', 'Italic', () => this.charFormat({ toggle: 'italic' }), true)),
      keep(b('Underline', 'underline', 'Underline', () => this.charFormat({ toggle: 'underline' }), true)),
      this.colorBox, textFav,
      keep(b('Align left', 'align-left', 'Align left', () => this.alignText('left'), true)),
      keep(b('Align center', 'align-center', 'Align center', () => this.alignText('center'), true)),
      keep(b('Align right', 'align-right', 'Align right', () => this.alignText('right'), true)),
      keep(b('Bullets', 'list', 'Bullets', () => this.toggleBullets(), true)), sep(),
      b('Bring to front', 'front', 'Bring to front', () => this.restack('front'), true),
      b('Send to back', 'back-layer', 'Send to back', () => this.restack('back'), true),
      b('Layers', 'layers', 'Layers: name, hide, lock and order the items of this page', () => { if (!this.sizes.propsOpen) this.toggle('propsOpen'); this.propTab = 'layers'; this.renderProps(); }, true),
      b('Align', '', 'Align the selection (one item: on the page; several: on each other), space it evenly, group it, or move it one step in the stack', (e) => menu(e.currentTarget, [['left', 'Left'], ['hcenter', 'Centre horizontally'], ['right', 'Right'],
        ['top', 'Top'], ['vcenter', 'Centre vertically'], ['bottom', 'Bottom']].map(([k, l]) => ({ label: l, onclick: () => this.align(k) })).concat(['-',
        { label: 'Space evenly, left to right', icon: 'distribute', onclick: () => this.distribute('h') }, { label: 'Space evenly, top to bottom', onclick: () => this.distribute('v') }, '-',
        { label: 'Group', hint: 'Ctrl+G', icon: 'group', onclick: () => this.groupSelected() }, { label: 'Ungroup', hint: 'Ctrl+Shift+G', icon: 'ungroup', onclick: () => this.ungroupSelected() },
        { label: 'One step forward', hint: 'Ctrl+]', icon: 'forward', onclick: () => this.restackStep(1) }, { label: 'One step backward', hint: 'Ctrl+[', icon: 'backward', onclick: () => this.restackStep(-1) }]))),
      h('span', { class: 'grow' }),
      b('Fit the slide in the window', 'fit', 'Fit the slide in the window', () => { this.zoom = null; this.renderStage(); }, true));
  }

  // ------------------------------------------------------------------ thumbnails
  refreshThumbs() {
    if (!this.thumbsEl) return;
    put(this.thumbsEl, this.slides().map((s, i) => {
      const item = h('div', { class: 'thumb' + (i === this.index ? ' active' : '') + (s.hidden ? ' hidden-slide' : ''), draggable: 'true', 'data-index': i,
        onclick: () => this.showSlide(i), oncontextmenu: (e) => { e.preventDefault(); this.showSlide(i); this.thumbMenu(e); } },
      h('span', { class: 'thumb-n' }, String(i + 1) + (s.hidden ? ' (hidden)' : '')), fittedSlide(this.deck, i, this.path, THUMB));
      item.addEventListener('dragstart', (e) => { e.dataTransfer.setData('text/x-slide', String(i)); });
      item.addEventListener('dragover', (e) => e.preventDefault());
      item.addEventListener('drop', (e) => { e.preventDefault(); const from = +e.dataTransfer.getData('text/x-slide'); if (!Number.isNaN(from)) this.moveSlide(from, i); });
      return item;
    }));
  }

  refreshThumb(i = this.index) {
    const el = this.thumbsEl && this.thumbsEl.querySelector(`.thumb[data-index="${i}"]`);
    if (!el || !this.slides()[i]) return;
    const fresh = fittedSlide(this.deck, i, this.path, THUMB);
    el.replaceChild(fresh, el.querySelector('.slide-fit'));
  }

  moveSlide(from, to) {
    if (from === to) return;
    const current = this.slide().id;
    const [s] = this.slides().splice(from, 1);
    this.slides().splice(to, 0, s);
    this.index = this.slides().findIndex((x) => x.id === current);
    this.commit();
    this.refreshThumbs();
    this.showSlide(this.index);
  }

  thumbMenu(e) {
    const anchor = { getBoundingClientRect: () => new DOMRect(e.clientX, e.clientY, 1, 1), focus: () => {} };
    const s = this.slide();
    menu(anchor, [
      ...Object.entries(LAYOUTS).map(([k, l]) => ({ label: 'New slide: ' + l, onclick: () => this.newSlide(k) })),
      '-',
      { label: 'Duplicate slide', icon: 'copy', onclick: () => this.duplicateSlide() },
      { label: 'Delete slide', icon: 'trash', onclick: () => this.deleteSlide() },
      { label: (s.hidden ? 'Show' : 'Hide') + ' slide in the slide show', icon: s.hidden ? 'eye' : 'eye-off', onclick: () => this.setHidden(!s.hidden) },
      '-',
      { label: 'Present from this slide', icon: 'play', onclick: () => this.present(this.index) },
    ]);
  }

  // ------------------------------------------------------------------ the slide being edited
  showSlide(i) {
    this.finishTextEdit();
    if (this.endDraw) { this.endDraw(); if (this.nodes) { this.nodes.layer.remove(); document.removeEventListener('keydown', this.nodes.key, true); this.nodes = null; } }
    this.index = Math.max(0, Math.min(this.slides().length - 1, i));
    this.selected = new Set([...this.selected].filter((id) => this.slide().items.some((x) => x.id === id)));
    this.notesEl.value = this.slide().notes || '';
    for (const el of this.thumbsEl.querySelectorAll('.thumb')) el.classList.toggle('active', +el.dataset.index === this.index);
    const active = this.thumbsEl.querySelector('.thumb.active');
    if (active) active.scrollIntoView({ block: 'nearest' });
    this.renderStage();
    this.renderProps();
    this.renderTop();
    put(this.statusEl, `Slide ${this.index + 1} of ${this.slides().length}`);
    clearTimeout(this.reportTimer);
    this.reportTimer = setTimeout(() => this.reportOpen(), 800);
  }

  fitScale() {
    const [w, hh] = this.size();
    return Math.max(0.1, Math.min((this.stageEl.clientWidth - 32) / w, (this.stageEl.clientHeight - 32) / hh));
  }

  renderStage() {
    if (!this.deck || !this.stageEl) return;
    if (this.editing) return;                                     // never redraw under the text being typed
    const scale = this.zoom || this.fitScale();
    this.scale = scale;
    const [w, hh] = this.size();
    const page = slideNode(this.deck, this.index, this.path, { editable: true, live: true, onFormula: (item, th) => this.formulaFit(item, th) });
    page.style.transform = `scale(${scale})`;
    page.style.transformOrigin = '0 0';
    this.pageEl = page;
    this.guides = h('div', { class: 'slide-guides' });
    page.append(this.guides);
    const holder = h('div', { class: 'slide-holder' + (this.studio ? ' transparent' : ''), style: { width: w * scale + 'px', height: hh * scale + 'px' } }, page);
    put(this.stageEl, holder);
    this.paintSelection();
  }

  formulaFit(item, th) {
    // a LaTeX box grows to show its whole rendering, as in SPM Studio
    const needed = th + 2;
    if (needed > item.h + 0.5) { item.h = Math.round(needed * 10) / 10; const el = this.itemEl(item.id); if (el) el.style.height = item.h + 'px'; this.commitSoon(); }
  }

  itemEl(id) { return this.pageEl && this.pageEl.querySelector(`.slide-item[data-id="${id}"]`); }

  paintSelection() {
    if (!this.pageEl) return;
    for (const el of this.pageEl.querySelectorAll('.slide-item')) {
      el.classList.toggle('selected', this.selected.has(el.dataset.id));
      el.querySelectorAll('.handle').forEach((x) => x.remove());
    }
    this.pageEl.querySelectorAll('.slide-groupbox').forEach((x) => x.remove());
    const handle = (k, x, y) => h('div', { class: 'handle h-' + k, 'data-handle': k, style: { left: x + '%', top: y + '%', width: 10 / this.scale + 'px', height: 10 / this.scale + 'px', borderWidth: 1 / this.scale + 'px' } });
    if (this.selected.size === 1) {
      const id = [...this.selected][0];
      const el = this.itemEl(id);
      const item = this.slide().items.find((x) => x.id === id);
      if (el && item && !item.locked) {
        const pts = { tl: [0, 0], t: [50, 0], tr: [100, 0], r: [100, 50], br: [100, 100], b: [50, 100], bl: [0, 100], l: [0, 50] };
        if (item.w < 30) { delete pts.t; delete pts.b; }
        if (item.h < 30) { delete pts.l; delete pts.r; }
        for (const [k, [x, y]] of Object.entries(pts)) el.append(handle(k, x, y));
      }
    } else if (this.selected.size > 1) {
      // 0.22: several items (a group, a surface frame, a block): one box, resized from its corners
      const items = this.items().filter((i) => !i.hidden);
      if (items.length && !items.some((i) => i.locked)) {
        const b = boundsOf(items);
        const box = h('div', { class: 'slide-groupbox', style: { left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px', outlineWidth: 1.5 / this.scale + 'px' } });
        for (const [k, [x, y]] of Object.entries({ tl: [0, 0], tr: [100, 0], br: [100, 100], bl: [0, 100] })) box.append(handle(k, x, y));
        this.pageEl.append(box);
      }
    }
  }

  // 0.22: an item of a group brings its group along (Alt+click reaches one item of a group)
  select(ids, add = false, single = false) {
    if (!add) this.selected.clear();
    for (const id of single ? ids : this.expand(ids)) this.selected.add(id);
    this.paintSelection();
    this.renderProps();
  }

  // ------------------------------------------------------------------ mouse on the slide
  pointToSlide(e) {
    const r = this.pageEl.getBoundingClientRect();
    return { x: (e.clientX - r.left) / this.scale, y: (e.clientY - r.top) / this.scale };
  }

  stageDown(e) {
    if (!this.pageEl || e.button === 2) return;
    if (this.editing && this.editing.contains(e.target)) return;
    this.finishTextEdit();
    this.stageEl.focus({ preventScroll: true });
    if (this.drawing || this.nodes) return;                // 0.22: a path is being drawn or its points edited
    const handle = e.target.closest('.handle');
    if (handle && handle.parentElement.classList.contains('slide-groupbox')) { e.preventDefault(); this.resizeSelection(e, handle.dataset.handle); return; }
    const el = e.target.closest('.slide-item');
    if (!el) { this.select([]); this.marquee(e); return; }
    const id = el.dataset.id;
    const item = this.slide().items.find((x) => x.id === id);
    if (!item) return;
    if (item.type === 'video' && !this.selected.has(id) && e.detail > 1) return;
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      const ids = this.groupIds(id);                      // a group is added or taken out whole
      if (this.selected.has(id)) ids.forEach((x) => this.selected.delete(x)); else ids.forEach((x) => this.selected.add(x));
      this.paintSelection(); this.renderProps(); return;
    }
    if (e.altKey && item.group) this.select([id], false, true);
    else if (!this.selected.has(id)) this.select([id]);
    if (item.locked) return;
    e.preventDefault();
    const start = this.pointToSlide(e);
    const moving = handle ? [item] : this.items().filter((x) => !x.locked);
    const orig = moving.map((x) => ({ x: x.x, y: x.y, w: x.w, h: x.h }));
    let moved = false;
    const others = this.slide().items.filter((x) => !this.selected.has(x.id));
    const move = (ev) => {
      const p = this.pointToSlide(ev);
      const dx = p.x - start.x; const dy = p.y - start.y;
      if (!moved && Math.hypot(dx, dy) * this.scale < 2) return;
      moved = true;
      if (handle) this.resize(item, orig[0], handle.dataset.handle, dx, dy, ev.shiftKey);
      else {
        let ddx = dx; let ddy = dy;
        if (moving.length === 1 && !ev.altKey) [ddx, ddy] = this.snap(moving[0], orig[0], dx, dy, others);
        moving.forEach((x, i) => { x.x = Math.round((orig[i].x + ddx) * 100) / 100; x.y = Math.round((orig[i].y + ddy) * 100) / 100; this.placeEl(x); });
        if (moving.length > 1) this.placeGroupBox();
      }
      this.refreshGeometryRows();
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      put(this.guides);
      if (moved) { this.commit(); if (handle && (item.type === 'text' || item.type === 'image' || item.type === 'gif')) this.renderStage(); }
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  placeGroupBox() {
    const box = this.pageEl && this.pageEl.querySelector('.slide-groupbox');
    const items = this.items().filter((i) => !i.hidden);
    if (!box || !items.length) return;
    const b = boundsOf(items);
    Object.assign(box.style, { left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px' });
  }

  // 0.22: a group, a frame or several items resized together from a corner: positions, sizes, text sizes, borders
  // and corners all follow, so a surface frame and its scan keep their proportions
  resizeSelection(e, handle) {
    const items = this.items().filter((x) => !x.locked);
    if (!items.length) return;
    const before = items.map((x) => clone(x));
    const b = boundsOf(items);
    const ox = handle.includes('l') ? b.x + b.w : b.x;       // the opposite corner stays where it is
    const oy = handle.startsWith('t') ? b.y + b.h : b.y;
    const start = this.pointToSlide(e);
    let moved = false;
    const move = (ev) => {
      const p = this.pointToSlide(ev);
      const dx = (p.x - start.x) * (handle.includes('l') ? -1 : 1); const dy = (p.y - start.y) * (handle.startsWith('t') ? -1 : 1);
      const k = Math.max(0.05, Math.max((b.w + dx) / b.w, (b.h + dy) / b.h));
      moved = true;
      items.forEach((it, i) => { Object.assign(it, clone(before[i])); scaleItem(it, k, ox, oy); this.placeEl(it); });
      this.placeGroupBox();
    };
    const up = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up);
      if (moved) { this.commit(); this.renderStage(); this.renderProps(); }
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  }

  marquee(e) {
    const start = this.pointToSlide(e);
    const box = h('div', { class: 'slide-marquee' });
    this.pageEl.append(box);
    const move = (ev) => {
      const p = this.pointToSlide(ev);
      const x = Math.min(p.x, start.x); const y = Math.min(p.y, start.y); const w = Math.abs(p.x - start.x); const hh = Math.abs(p.y - start.y);
      Object.assign(box.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: hh + 'px' });
      box.dataset.r = JSON.stringify([x, y, w, hh]);
    };
    const up = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up);
      const r = box.dataset.r ? JSON.parse(box.dataset.r) : null;
      box.remove();
      if (r && r[2] > 3 && r[3] > 3) this.select(this.slide().items.filter((i) => !i.hidden && i.x < r[0] + r[2] && i.x + i.w > r[0] && i.y < r[1] + r[3] && i.y + i.h > r[1]).map((i) => i.id));
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  }

  resize(item, o, handle, dx, dy, shift) {
    let { x, y, w, h: hh } = o;
    if (handle.includes('l')) { x = o.x + dx; w = o.w - dx; }
    if (handle.includes('r')) w = o.w + dx;
    if (handle.startsWith('t')) { y = o.y + dy; hh = o.h - dy; }
    if (handle.startsWith('b')) hh = o.h + dy;
    const keep = (MEDIA_TYPES.includes(item.type) && handle.length === 2) !== !!shift;
    if (keep && o.w > 0 && o.h > 0) {
      const ratio = o.w / o.h;
      if (Math.abs(w / o.w) > Math.abs(hh / o.h)) hh = w / ratio; else w = hh * ratio;
      if (handle.includes('l')) x = o.x + o.w - w;
      if (handle.startsWith('t')) y = o.y + o.h - hh;
    }
    Object.assign(item, { x, y, w: Math.max(8, w), h: Math.max(4, hh) });
    this.placeEl(item);
  }

  placeEl(item) {
    const el = this.itemEl(item.id);
    if (!el) return;
    Object.assign(el.style, { left: item.x + 'px', top: item.y + 'px', width: item.w + 'px', height: item.h + 'px' });
    if (item.type === 'shape') { const svg = el.querySelector('svg.slide-shape'); if (svg) svg.replaceWith(shapeSvg(item)); }
    else if (item.type === 'image' || item.type === 'gif') { const img = el.querySelector('.slide-clip img'); if (img) placeCropped(img, item); }
  }

  // snapping to the slide's edges, centre and margins and to the other items (Alt: no snapping)
  snap(item, o, dx, dy, others) {
    const [sw, sh] = this.size();
    const xs = [0, sw / 2, sw, 48, sw - 48]; const ys = [0, sh / 2, sh, 48, sh - 48];
    for (const it of others) { xs.push(it.x, it.x + it.w / 2, it.x + it.w); ys.push(it.y, it.y + it.h / 2, it.y + it.h); }
    const tol = 6;
    const best = (pos, size, targets) => {
      let b = null;
      for (const [edge, off] of [[pos, 0], [pos + size / 2, size / 2], [pos + size, size]]) {
        for (const t of targets) if (Math.abs(edge - t) < tol && (!b || Math.abs(edge - t) < b[0])) b = [Math.abs(edge - t), t - off, t];
      }
      return b;
    };
    let x = o.x + dx; let y = o.y + dy;
    const lines = [];
    const bx = best(x, item.w, xs); if (bx) { x = bx[1]; lines.push(['v', bx[2]]); }
    const by = best(y, item.h, ys); if (by) { y = by[1]; lines.push(['h', by[2]]); }
    put(this.guides, lines.map(([k, v]) => h('div', { class: 'guide ' + k, style: k === 'v' ? { left: v + 'px' } : { top: v + 'px' } })));
    return [x - o.x, y - o.y];
  }

  stageDouble(e) {
    const el = e.target.closest('.slide-item');
    if (!el) return;
    const item = this.slide().items.find((x) => x.id === el.dataset.id);
    if (!item) return;
    if (item.type === 'text') { if (item.group && !(this.selected.size === 1 && this.selected.has(item.id))) this.select([item.id], false, true); this.startTextEdit(item, e); }
    else if (item.type === 'latex') this.focusLatexSource();
    else if ((item.type === 'image' || item.type === 'gif') && !item.src) this.addScan(item);      // 0.22: an empty picture box
    else if (item.type === 'image' && item.src) this.editPicture(item);                            // 0.32: the picture editor
    else if (item.type === 'shape' && item.shape === 'path') this.editNodes(item);
    else if (item.type === 'video') { const v = el.querySelector('video'); if (v && v.paused) v.play().catch(() => {}); else if (v) v.pause(); }
  }

  stageMenu(e) {
    e.preventDefault();
    const el = e.target.closest('.slide-item');
    if (el && !this.selected.has(el.dataset.id)) this.select([el.dataset.id]);
    const anchor = { getBoundingClientRect: () => new DOMRect(e.clientX, e.clientY, 1, 1), focus: () => this.stageEl.focus() };
    const sel = this.items();
    menu(anchor, [
      sel.length ? { label: 'Cut', onclick: () => { this.copySelected(); this.deleteSelected(); } } : null,
      sel.length ? { label: 'Copy', icon: 'copy', onclick: () => this.copySelected() } : null,
      sel.length ? { label: 'Duplicate', hint: 'Ctrl+D', onclick: () => this.duplicateSelected() } : null,
      sel.length ? { label: 'Delete', icon: 'trash', onclick: () => this.deleteSelected() } : null,
      sel.length ? '-' : null,
      sel.length ? { label: 'Bring to front', icon: 'front', onclick: () => this.restack('front') } : null,
      sel.length ? { label: 'Send to back', icon: 'back-layer', onclick: () => this.restack('back') } : null,
      sel.length ? { label: 'One step forward', hint: 'Ctrl+]', icon: 'forward', onclick: () => this.restackStep(1) } : null,
      sel.length ? { label: 'One step backward', hint: 'Ctrl+[', icon: 'backward', onclick: () => this.restackStep(-1) } : null,
      sel.length > 1 && !sel.every((i) => i.group && i.group === sel[0].group) ? { label: 'Group', hint: 'Ctrl+G', icon: 'group', onclick: () => this.groupSelected() } : null,
      sel.some((i) => i.group) ? { label: 'Ungroup', hint: 'Ctrl+Shift+G', icon: 'ungroup', onclick: () => this.ungroupSelected() } : null,
      sel.length === 1 && ['image', 'gif'].includes(sel[0].type) ? { label: sel[0].src ? 'Replace the picture…' : 'Add a picture…', icon: 'image', onclick: () => (sel[0].src ? this.replaceMedia(sel[0]) : this.addScan(sel[0])) } : null,
      sel.length === 1 && sel[0].type === 'image' && sel[0].src ? { label: 'Edit the picture…', icon: 'brush', onclick: () => this.editPicture(sel[0]) } : null,
      sel.length === 1 && sel[0].type === 'shape' && sel[0].shape === 'path' ? { label: 'Edit the points', icon: 'nodes', onclick: () => this.editNodes(sel[0]) } : null,
      sel.some((i) => ['image', 'gif'].includes(i.type)) ? { label: 'Original size ratio', onclick: () => this.resetRatio() } : null,
      sel.length ? '-' : null,
      { label: 'Paste', hint: 'Ctrl+V', onclick: () => this.paste() },
      { label: 'Scientific Graphics…', icon: 'atom', onclick: () => this.openGraphics() },
      { label: 'New slide', icon: 'plus', onclick: () => this.newSlide('title_content') },
    ]);
  }

  // 0.22: the pickers (one of each per editor, so the tab, the search and the chosen surface are remembered)
  openGraphics(tab = '') { this.finishTextEdit(); this.graphics = this.graphics || new GraphicsPicker(this); return this.graphics.open(tab); }
  openAssets(tab = '') { this.finishTextEdit(); this.assets = this.assets || new AssetBrowser(this); return this.assets.open(tab); }

  stageKey(e) {
    if (this.editing) { if (e.key === 'Escape') { e.preventDefault(); this.finishTextEdit(); } return; }
    if (e.target !== this.stageEl) return;
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key;
    const sel = this.items();
    if ((k === 'Delete' || k === 'Backspace') && sel.length) { e.preventDefault(); this.deleteSelected(); }
    else if (mod && k.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) this.redo(); else this.undo(); }
    else if (mod && k.toLowerCase() === 'y') { e.preventDefault(); this.redo(); }
    else if (mod && k.toLowerCase() === 'c') { e.preventDefault(); this.copySelected(); }
    else if (mod && k.toLowerCase() === 'x') { e.preventDefault(); this.copySelected(); this.deleteSelected(); }
    else if (mod && k.toLowerCase() === 'd') { e.preventDefault(); this.duplicateSelected(); }
    else if (mod && k.toLowerCase() === 'a') { e.preventDefault(); this.select(this.slide().items.filter((i) => !i.hidden).map((i) => i.id)); }
    else if (mod && k.toLowerCase() === 'g') { e.preventDefault(); if (e.shiftKey) { if (sel.some((i) => i.group)) this.ungroupSelected(); else if (!sel.length) this.openGraphics(); } else this.groupSelected(); }
    else if (mod && k === ']') { e.preventDefault(); this.restackStep(1); }
    else if (mod && k === '[') { e.preventDefault(); this.restackStep(-1); }
    else if (k.startsWith('Arrow') && sel.length) {
      e.preventDefault();
      const step = e.shiftKey ? 10 : 1;
      const dx = { ArrowLeft: -step, ArrowRight: step }[k] || 0; const dy = { ArrowUp: -step, ArrowDown: step }[k] || 0;
      for (const it of sel) { it.x += dx; it.y += dy; this.placeEl(it); }
      this.placeGroupBox();
      this.refreshGeometryRows();
      this.commitSoon();
    } else if (k === 'PageDown') { e.preventDefault(); this.showSlide(this.index + 1); }
    else if (k === 'PageUp') { e.preventDefault(); this.showSlide(this.index - 1); }
    else if ((k === 'Enter' || k === 'F2') && sel.length) {
      e.preventDefault();
      if (sel[0].type === 'text') this.startTextEdit(sel[0]); else if (sel[0].type === 'latex') this.focusLatexSource();
      else if (['image', 'gif'].includes(sel[0].type) && !sel[0].src) this.addScan(sel[0]);
    } else if (k === 'Escape') this.select([]);
  }

  // ------------------------------------------------------------------ typing in a text box
  startTextEdit(item, e = null) {
    const el = this.itemEl(item.id);
    if (!el) return;
    const inner = el.querySelector('.slide-text-inner');
    const ph = el.querySelector('.slide-placeholder');
    if (ph) ph.remove();
    inner.contentEditable = 'true';
    inner.spellcheck = true;
    this.editing = inner;
    this.editingItem = item;
    el.classList.add('editing');
    inner.focus();
    if (e && document.caretRangeFromPoint) {
      const r = document.caretRangeFromPoint(e.clientX, e.clientY);
      if (r) { const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
    }
    inner.addEventListener('input', this._grow = () => this.growText(item, el));
    inner.addEventListener('blur', this._blur = () => setTimeout(() => { if (this.editing === inner && !this.keepEditing && document.activeElement !== inner) this.finishTextEdit(); this.keepEditing = false; }, 120));
  }

  keepTextSelection() {
    if (!this.editing) return;
    this.keepEditing = true;
    const s = getSelection();
    this.savedRange = s.rangeCount ? s.getRangeAt(0).cloneRange() : null;
  }

  growText(item, el) {
    const needed = el.querySelector('.slide-text').scrollHeight;
    if (needed > item.h + 0.5) { item.h = Math.round(needed * 10) / 10; el.style.height = item.h + 'px'; }
  }

  finishTextEdit() {
    const inner = this.editing;
    if (!inner) return;
    const item = this.editingItem;
    inner.contentEditable = 'false';
    inner.removeEventListener('input', this._grow);
    inner.removeEventListener('blur', this._blur);
    this.editing = null;
    this.editingItem = null;
    const html = this.serialiseText(inner);
    if (html !== item.html) { item.html = html; this.commit(); this.loadFonts(); }
    this.renderStage();
  }

  serialiseText(inner) {
    const style = inner.getAttribute('style');
    const html = cleanHtml(inner.innerHTML).html;
    return style ? `<div style="${esc(style)}">${html}</div>` : html;
  }

  // the toolbar's character format: the selected words while typing, else the whole box (as in SPM Studio)
  withText(fn) {
    const targets = this.items().filter((i) => i.type === 'text');
    if (!targets.length) return;
    if (this.editing) {
      this.editing.focus();
      if (this.savedRange) { const s = getSelection(); s.removeAllRanges(); s.addRange(this.savedRange); this.savedRange = null; }
      if (!getSelection().isCollapsed) { fn(this.editing); this.growText(this.editingItem, this.itemEl(this.editingItem.id)); return; }
    }
    if (this.editing) this.finishTextEdit();
    for (const item of targets) {
      const el = this.itemEl(item.id);
      if (!el) continue;
      const inner = el.querySelector('.slide-text-inner');
      inner.contentEditable = 'true';
      inner.focus();
      const s = getSelection(); const r = document.createRange(); r.selectNodeContents(inner); s.removeAllRanges(); s.addRange(r);
      fn(inner);
      inner.contentEditable = 'false';
      s.removeAllRanges();
      item.html = this.serialiseText(inner);
    }
    this.commit();
    this.renderStage();
    this.loadFonts();
  }

  charFormat({ family, size, color, toggle }) {
    this.withText((inner) => {
      document.execCommand('styleWithCSS', false, true);
      if (family) document.execCommand('fontName', false, family);
      if (color) document.execCommand('foreColor', false, color);
      if (toggle) document.execCommand(toggle, false, null);
      if (size) {
        document.execCommand('fontSize', false, '7');
        for (const f of inner.querySelectorAll('font[size="7"], span[style*="xxx-large"], span[style*="-webkit-xxx-large"]')) {
          const span = document.createElement('span');
          span.style.fontSize = size + 'pt';
          if (f.tagName === 'SPAN') { f.style.fontSize = size + 'pt'; continue; }
          while (f.firstChild) span.append(f.firstChild);
          f.replaceWith(span);
        }
        for (const sp of inner.querySelectorAll('[style]')) if (/xxx-large/.test(sp.style.fontSize)) sp.style.fontSize = size + 'pt';
      }
    });
  }

  alignText(where) { this.withText(() => document.execCommand({ left: 'justifyLeft', center: 'justifyCenter', right: 'justifyRight' }[where], false, null)); }
  toggleBullets() { this.withText(() => document.execCommand('insertUnorderedList', false, null)); }

  // ------------------------------------------------------------------ undo, commit, save
  commitSoon() { clearTimeout(this.commitTimer); this.commitTimer = setTimeout(() => this.commit(), 350); }

  commit() {
    clearTimeout(this.commitTimer);
    const now = JSON.stringify(this.deck);
    if (now === this.state_) return;
    this.undoStack.push(this.state_);
    this.undoStack.splice(0, Math.max(0, this.undoStack.length - 150));
    this.redoStack = [];
    this.state_ = now;
    this.setDirty(true);
    clearTimeout(this.thumbTimer);
    this.thumbTimer = setTimeout(() => this.refreshThumb(this.index), 250);
    if (this.conf().slides_autosave !== false) { clearTimeout(this.saveTimer); this.saveTimer = setTimeout(() => this.save(), 1500); }
  }

  setDirty(d) { this.dirty = d; if (this.titleEl) this.titleEl.textContent = this.title() + (d ? ' •' : ''); }

  restore(state) {
    this.deck = JSON.parse(state);
    this.state_ = state;
    this.setDirty(true);
    this.index = Math.min(this.index, this.slides().length - 1);
    this.selected.clear();
    this.refreshThumbs();
    this.showSlide(this.index);
    if (this.conf().slides_autosave !== false) { clearTimeout(this.saveTimer); this.saveTimer = setTimeout(() => this.save(), 1500); }
  }

  undo() { this.finishTextEdit(); this.commit(); if (this.undoStack.length) { this.redoStack.push(this.state_); this.restore(this.undoStack.pop()); } }
  redo() { if (this.redoStack.length) { this.undoStack.push(this.state_); this.restore(this.redoStack.pop()); } }

  async save(announce = false) {
    if (!this.deck || !this.path) return true;
    this.finishTextEdit();
    this.commit();
    if (!this.dirty) { if (announce) toast('Saved'); return true; }
    try {
      const r = await api.put(`${B}/deck`, { path: this.path, deck: this.deck, base_mtime: this.mtime });
      if (r.conflict) {
        const which = await dialog('Changed elsewhere', h('p', {}, 'This presentation was changed elsewhere (Mona or another device) while you edited it.'),
          [{ label: 'Load their version', value: () => 'theirs' }, { label: 'Keep mine', kind: 'primary', value: () => 'mine' }]);
        if (which === 'theirs') { this.deck = r.deck; this.mtime = r.mtime; this.state_ = JSON.stringify(this.deck); this.setDirty(false); this.refreshThumbs(); this.showSlide(this.index); return true; }
        this.mtime = r.mtime;
        return this.save(announce);
      }
      this.mtime = r.mtime;
      this.setDirty(false);
      if (announce) toast('Saved');
      return true;
    } catch (e) { toast('Not saved: ' + e.message, 'error'); return false; }
  }

  // ------------------------------------------------------------------ slides
  newSlide(layout = 'title_content', title = '', after = null) {
    const s = newSlide(layout, this.theme(), this.size(), title);
    const at = after === null ? this.index + 1 : Math.max(0, Math.min(this.slides().length, after));
    this.slides().splice(at, 0, s);
    this.commit();
    this.refreshThumbs();
    this.showSlide(at);
    return s;
  }

  duplicateSlide() {
    const s = clone(this.slide());
    s.id = newId();
    for (const i of s.items) i.id = newId();
    this.slides().splice(this.index + 1, 0, s);
    this.commit();
    this.refreshThumbs();
    this.showSlide(this.index + 1);
  }

  deleteSlide() {
    if (this.slides().length <= 1) this.slides()[0].items = [];
    else this.slides().splice(this.index, 1);
    this.index = Math.min(this.index, this.slides().length - 1);
    this.selected.clear();
    this.commit();
    this.refreshThumbs();
    this.showSlide(this.index);
  }

  setHidden(on) { this.slide().hidden = !!on; this.commit(); this.refreshThumbs(); this.renderProps(); }

  // ------------------------------------------------------------------ items
  add(item, select = true) {
    this.slide().items.push(item);
    this.commit();
    if (select) this.selected = new Set([item.id]);
    this.renderStage();
    this.renderProps();
    return item;
  }

  addText(text = 'Text', x = null, y = null) {
    const [sw, sh] = this.size();
    const t = this.theme();
    const w = sw * 0.6; const hh = 60;
    const item = this.add(makeItem('text', x !== null ? x : (sw - w) / 2, y !== null ? y : (sh - hh) / 2, w, hh,
      { html: textHtml(text, { size: +t.body_size || 20, color: t.text_color || '#1A1D22', font: t.body_font || 'Inter' }) }));
    if (text === 'Text' && x === null) setTimeout(() => {
      this.startTextEdit(item);
      const inner = this.editing;
      if (inner) { const r = document.createRange(); r.selectNodeContents(inner); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
    }, 0);
    return item;
  }

  addLatex(source = '$\\nabla \\cdot \\mathbf{E} = \\rho / \\varepsilon_0$') {
    const [sw, sh] = this.size();
    const w = sw * 0.5; const hh = 70;
    this.add(makeItem('latex', (sw - w) / 2, (sh - hh) / 2, w, hh, { source, size: 28, color: this.theme().text_color || '#1A1D22' }));
    setTimeout(() => this.focusLatexSource(), 0);
  }

  addShape(kind = 'rect') {
    const [sw, sh] = this.size();
    const line = kind === 'line' || kind === 'arrow';
    const w = line ? 260 : 240; const hh = line ? 24 : 140;
    const accent = this.theme().accent_color || '#0F7C6F';
    const extra = kind === 'polygon' ? { sides: 6, h: 208 } : kind === 'star' ? { sides: 5, inner: 0.45, h: 228 } : {};
    this.add(makeItem('shape', (sw - w) / 2, (sh - (extra.h || hh)) / 2, w, hh, { shape: kind, fill_color: line ? '' : accent, line_color: line ? accent : '', line_width: line ? 3 : 0, ...extra }));
  }

  async addMediaDialog(kind) {
    const accept = { image: '.png,.jpg,.jpeg,.svg,.bmp,.webp,.pdf,image/*', gif: '.gif', video: '.mp4,.mov,.webm,.mkv,.avi,.m4v,video/*' }[kind];
    const files = await pickFiles(accept, true);
    for (let n = 0; n < files.length; n += 1) await this.addMedia(files[n], null, n * 20);
  }

  async addMedia(file, at = null, offset = 0, box = null) {
    let r;
    try { r = await api.request('POST', `${B}/media${qs({ path: this.path, name: file.name })}`, file); } catch (e) { toast(e.message, 'error'); return null; }
    const [sw, sh] = this.size();
    let size = await imageSize(file);
    if (/\.pdf$/i.test(file.name)) {
      try { const b = await (await api.request('GET', `${B}/media${qs({ path: this.path, file: r.src })}`, undefined, { raw: true })).blob(); size = await imageSize(new File([b], 'x.png', { type: 'image/png' })); } catch {}
    }
    if (!box) {
      const s = Math.min(sw * 0.7 / size.w, sh * 0.7 / size.h);
      const w = size.w * s; const hh = size.h * s;
      const cx = at ? at.x : sw / 2 + offset; const cy = at ? at.y : sh / 2 + offset;
      box = [cx - w / 2, cy - hh / 2, w, hh];
    }
    return this.add(makeItem(r.kind, box[0], box[1], box[2], box[3], { src: r.src }));
  }

  async addFigure(file, newOne = true, title = '') {
    if (newOne) {
      this.newSlide('title_only', title || file.name.replace(/\.[^.]+$/, '').replace(/_/g, ' '));
      const [sw, sh] = this.size();
      const top = 124;
      const size = await imageSize(file);
      const s = Math.min((sw - 96) / size.w, (sh - top - 40) / size.h);
      const w = size.w * s; const hh = size.h * s;
      await this.addMedia(file, null, 0, [(sw - w) / 2, top + (sh - top - 40 - hh) / 2, w, hh]);
    } else await this.addMedia(file);
  }

  async dropFiles(e) {
    e.preventDefault();
    const files = [...(e.dataTransfer.files || [])].filter((f) => /\.(png|jpe?g|svg|bmp|webp|pdf|gif|mp4|mov|webm|mkv|avi|m4v)$/i.test(f.name));
    const p = this.pageEl ? this.pointToSlide(e) : null;
    for (let n = 0; n < files.length; n += 1) await this.addMedia(files[n], p ? { x: p.x + n * 20, y: p.y + n * 20 } : null);
  }

  deleteSelected() {
    if (!this.selected.size) return;
    this.slide().items = this.slide().items.filter((i) => !this.selected.has(i.id));
    this.selected.clear();
    this.commit();
    this.renderStage();
    this.renderProps();
  }

  copySelected() {
    this.clipboard = clone(this.items());
    if (this.clipboard.length && navigator.clipboard) navigator.clipboard.writeText(JSON.stringify({ spm_slide_items: this.clipboard })).catch(() => {});
  }

  async paste() {
    let items = this.clipboard;
    try {
      const text = navigator.clipboard ? await navigator.clipboard.readText() : '';
      const data = text ? JSON.parse(text) : null;
      if (data && Array.isArray(data.spm_slide_items)) items = data.spm_slide_items;
    } catch {
      try { const text = await navigator.clipboard.readText(); if (text && text.trim()) { this.addText(text.trim(), 96, 160); return; } } catch {}
    }
    this.pasteItems(items);
  }

  pasteItems(items) {
    if (!items || !items.length) return;
    const ids = [];
    const groups = new Map();
    for (const d of items) {
      const c = clone(d); c.id = newId(); c.x = +c.x + 16; c.y = +c.y + 16;
      if (c.group) { if (!groups.has(c.group)) groups.set(c.group, newId()); c.group = groups.get(c.group); }
      this.slide().items.push(c); ids.push(c.id);
    }
    this.selected = new Set(ids);
    this.commit();
    this.renderStage();
    this.renderProps();
  }

  pasteEvent(e) {
    if (this.editing) return;
    const files = [...(e.clipboardData.files || [])];
    if (files.length) { e.preventDefault(); files.forEach((f, n) => this.addMedia(f, null, n * 20)); return; }
    const text = e.clipboardData.getData('text/plain');
    try { const data = JSON.parse(text); if (data && Array.isArray(data.spm_slide_items)) { e.preventDefault(); this.pasteItems(data.spm_slide_items); return; } } catch {}
    if (text && text.trim()) { e.preventDefault(); this.addText(text.trim(), 96, 160); return; }
    if (this.clipboard.length) { e.preventDefault(); this.pasteItems(this.clipboard); }
  }

  duplicateSelected() { this.copySelected(); this.pasteItems(this.clipboard); }

  restack(where) {
    const items = this.slide().items;
    const chosen = items.filter((i) => this.selected.has(i.id)); const rest = items.filter((i) => !this.selected.has(i.id));
    this.slide().items = where === 'front' ? rest.concat(chosen) : chosen.concat(rest);
    this.commit();
    this.renderStage();
  }

  align(where) { this.alignUnits(where); }

  resetRatio() {
    for (const d of this.items()) {
      const img = this.itemEl(d.id) && this.itemEl(d.id).querySelector('img');
      if (img && img.naturalWidth) d.h = d.w * img.naturalHeight / img.naturalWidth;
    }
    this.commit();
    this.renderStage();
  }

  setProp(item, key, value, rerender = true) {
    item[key] = value;
    this.commitSoon();
    if (rerender) this.renderStage();
  }

  // ------------------------------------------------------------------ properties (Format, Slide, Design)
  renderProps() {
    if (!this.propsEl) return;
    const tabs = h('div', { class: 'seg' }, [['format', 'Format'], ['layers', 'Layers'], ['slide', 'Slide'], ['design', 'Design']].map(([k, l]) =>
      button(l, { kind: this.propTab === k ? 'small active' : 'small', onclick: () => { this.propTab = k; this.renderProps(); } })));
    const body = h('div', { class: 'props-body form' });
    if (this.propTab === 'format') this.formatPage(body);
    else if (this.propTab === 'layers') this.layersPage(body);
    else if (this.propTab === 'slide') this.slidePage(body);
    else this.designPage(body);
    put(this.propsEl, tabs, body);
  }

  section(body, text) { body.append(h('div', { class: 'props-title' }, text.toUpperCase())); }

  row(body, label, input) { body.append(h('label', { class: 'field' }, h('span', {}, label), input)); return input; }

  num(value, lo, hi, step, onchange) {
    const input = h('input', { type: 'number', min: lo, max: hi, step, value: Math.round(+value * 100) / 100 });
    input.addEventListener('change', () => { const v = Math.max(lo, Math.min(hi, +input.value || 0)); onchange(v); });
    return input;
  }

  // 0.22: every colour of the editor has the favourites next to it (the Scientific Graphics palette, your colours)
  colour(value, allowNone, onchange) { return colourField(value, allowNone, onchange, { theme: () => this.theme() }); }

  choice(options, value, onchange) {
    const sel = h('select', {}, options.map(([k, l]) => h('option', { value: k, selected: k === value }, l)));
    sel.addEventListener('change', () => onchange(sel.value));
    return sel;
  }

  check(label, value, onchange) {
    return h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: !!value, onchange: (e) => onchange(e.target.checked) }), ' ' + label);
  }

  formatPage(body) {
    const items = this.items();
    this.geometry = null;
    if (!items.length) {
      body.append(h('p', { class: 'muted' }, 'Select an item on the slide to change it.'), h('p', { class: 'muted' }, 'Double-click a text box to type in it; double-click a LaTeX box to edit its source.'));
      return;
    }
    if (items.length > 1) {
      const grouped = items.every((i) => i.group && i.group === items[0].group);
      body.append(h('p', {}, grouped ? `A group of ${items.length} items` : `${items.length} items selected`),
        h('div', { class: 'row tight' }, grouped ? button('Ungroup', { kind: 'small', icon: 'ungroup', onclick: () => this.ungroupSelected() }) : button('Group', { kind: 'small', icon: 'group', onclick: () => this.groupSelected() })),
        grouped ? h('p', { class: 'muted small-text' }, 'Drag a corner to resize the group. Alt+click reaches one item; double-click a text to edit it.') : null);
      const frame = items.find((i) => i.frame === 'scan' || i.frame === 'lattice');
      if (grouped && frame) this.pictureRows(body, items.find((i) => i.frame === 'scan') || frame);
      this.commonRows(body, items); return;
    }
    const item = items[0];
    this.section(body, { text: 'Text box', latex: 'LaTeX box', image: 'Picture', gif: 'Animated GIF', video: 'Video', shape: 'Shape' }[item.type] || item.type);
    if (item.type === 'latex') this.latexRows(body, item);
    else if (item.type === 'text') this.textRows(body, item);
    else if (['image', 'gif', 'video'].includes(item.type)) { this.mediaRows(body, item); if (item.type !== 'video') this.pictureRows(body, item); }
    else if (item.type === 'shape') this.shapeRows(body, item);
    this.section(body, 'Position and size');
    this.geometry = {};
    for (const [k, l] of [['x', 'X'], ['y', 'Y'], ['w', 'Width'], ['h', 'Height']]) {
      this.geometry[k] = this.row(body, l + ' (pt)', this.num(item[k], ['x', 'y'].includes(k) ? -2000 : 4, 4000, 1, (v) => { item[k] = v; this.placeEl(item); this.commitSoon(); if (k === 'w' && item.type === 'latex') this.renderStage(); }));
    }
    this.commonRows(body, [item]);
  }

  refreshGeometryRows() {
    const items = this.items();
    if (!this.geometry || items.length !== 1) return;
    for (const [k, input] of Object.entries(this.geometry)) input.value = Math.round(items[0][k] * 100) / 100;
  }

  commonRows(body, items) {
    const first = items[0];
    this.row(body, 'Rotation (°)', this.num(first.rotation || 0, -360, 360, 5, (v) => { items.forEach((i) => { i.rotation = v; }); this.commitSoon(); this.renderStage(); }));
    const op = h('input', { type: 'range', min: 5, max: 100, value: Math.round((first.opacity != null ? first.opacity : 1) * 100) });
    op.addEventListener('input', () => { items.forEach((i) => { i.opacity = op.value / 100; const el = this.itemEl(i.id); if (el) el.style.opacity = i.opacity; }); this.commitSoon(); });
    this.row(body, 'Opacity', op);
    body.append(h('div', { class: 'row' }, button('Front', { kind: 'small', onclick: () => this.restack('front') }), button('Back', { kind: 'small', onclick: () => this.restack('back') }),
      button('Delete', { kind: 'small danger', onclick: () => this.deleteSelected() })));
  }

  latexRows(body, item) {
    const src = h('textarea', { class: 'latex-source mono', rows: 7, placeholder: 'Text with $inline$ math, or \\[ display math \\]' }, item.source || '');
    this.latexSource = src;
    const auto = this.check('Render automatically while typing', this.conf().formula_autorender !== false, (on) => api.patch('/api/v1/docs/settings', { formula_autorender: on }).then((s) => { this.overview.settings = s; }).catch(() => {}));
    const status = h('div', { class: 'muted small-text' });
    const apply = () => { item.source = src.value; this.commitSoon(); this.renderStage(); setTimeout(() => { const el = this.itemEl(item.id); status.textContent = el && el.dataset.error ? 'LaTeX: ' + el.dataset.error : ''; }, 1500); };
    src.addEventListener('input', () => { if (this.conf().formula_autorender !== false) { clearTimeout(this.latexTimer); this.latexTimer = setTimeout(apply, 500); } });
    body.append(h('div', { class: 'muted small-text' }, 'LaTeX source'), src, auto, button('Render now', { kind: 'small', onclick: apply }), status);
    const el = this.itemEl(item.id);
    if (el && el.dataset.error) status.textContent = 'LaTeX: ' + el.dataset.error;
    this.row(body, 'Size (pt)', this.num(item.size || 24, 6, 200, 1, (v) => this.setProp(item, 'size', v)));
    this.row(body, 'Colour', this.colour(item.color || '#000000', false, (c) => this.setProp(item, 'color', c || '#000000')));
    this.row(body, 'Alignment', this.choice([['left', 'Left'], ['center', 'Centre'], ['right', 'Right']], item.align || 'center', (v) => this.setProp(item, 'align', v)));
    this.row(body, 'Background', this.colour(item.fill_color || '', true, (c) => this.setProp(item, 'fill_color', c)));
    body.append(h('p', { class: 'muted small-text' }, 'Packages for every LaTeX box: Design tab.'));
  }

  focusLatexSource() {
    if (!this.sizes.propsOpen) this.toggle('propsOpen');
    this.propTab = 'format';
    this.renderProps();
    if (this.latexSource) { this.latexSource.focus(); this.latexSource.select(); }
  }

  textRows(body, item) {
    body.append(button('Edit the text', { kind: 'small', onclick: () => this.startTextEdit(item) }),
      h('p', { class: 'muted small-text' }, 'Font, size, colour, bold, alignment and bullets: toolbar above (selected words while typing, else the whole box).'));
    this.row(body, 'Vertical', this.choice([['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']], item.valign || 'top', (v) => this.setProp(item, 'valign', v)));
    this.row(body, 'Fill', this.colour(item.fill_color || '', true, (c) => this.setProp(item, 'fill_color', c)));
    this.row(body, 'Border', this.colour(item.line_color || '', true, (c) => this.setProp(item, 'line_color', c)));
    this.row(body, 'Border width (pt)', this.num(item.line_width || 0, 0, 30, 0.5, (v) => this.setProp(item, 'line_width', v)));
    const role = this.choice(['title', 'subtitle', 'body', 'caption'].map((k) => [k, k[0].toUpperCase() + k.slice(1)]), item.role || 'body', (v) => this.setProp(item, 'role', v));
    role.title = 'Used by the title bar of the theme and by Mona';
    this.row(body, 'Role', role);
  }

  mediaRows(body, item) {
    if (!item.src && item.type !== 'video') return;         // 0.22: an empty picture box has its own rows (pictureRows)
    body.append(h('p', { class: 'small-text' }, (item.src || '').split('/').pop()),
      h('div', { class: 'row' }, item.type === 'image' && item.src ? button('Edit the picture', { icon: 'brush', kind: 'small primary', title: 'Paint, retouch, draw shapes, or sketch for Mona (double-click the picture)', onclick: () => this.editPicture(item) }) : null,
        button('Replace…', { kind: 'small', onclick: () => this.replaceMedia(item) })));
    this.row(body, 'Fit', this.choice([['contain', 'Fit inside'], ['cover', 'Fill (crop)'], ['stretch', 'Stretch']], item.fit || 'contain', (v) => this.setProp(item, 'fit', v)));
    if (item.type === 'video') {
      for (const [k, l] of [['autoplay', 'Play automatically in the slide show'], ['loop', 'Loop'], ['muted', 'Muted']]) body.append(this.check(l, item[k], (on) => this.setProp(item, k, on)));
      body.append(button('Play / pause here', { kind: 'small', icon: 'play', onclick: () => { const v = this.itemEl(item.id) && this.itemEl(item.id).querySelector('video'); if (v) (v.paused ? v.play() : v.pause()); } }));
    } else {
      this.row(body, 'Border', this.colour(item.line_color || '', true, (c) => this.setProp(item, 'line_color', c)));
      this.row(body, 'Border width (pt)', this.num(item.line_width || 0, 0, 30, 0.5, (v) => this.setProp(item, 'line_width', v)));
      this.row(body, 'Corners (pt)', this.num(item.radius || 0, 0, 200, 1, (v) => this.setProp(item, 'radius', v)));
    }
  }

  // 0.32: the picture in the picture editor; each save goes into its file, and the slide shows it
  async editPicture(item) {
    if (!item || !item.src) return;
    this.finishTextEdit();
    if (this.dirty) await this.save();
    const fresh = () => { forgetMedia(item.src); this.renderStage(); if (this.refreshThumbs) this.refreshThumbs(); };
    await openImageEditor({ source: { kind: 'slides', path: this.path, file: item.src }, title: item.name || item.src.split('/').pop(), onSaved: fresh });
    fresh();
  }

  async replaceMedia(item) {
    const accept = { image: 'image/*,.pdf,.svg', gif: '.gif', video: 'video/*' }[item.type];
    const [file] = await pickFiles(accept);
    if (!file) return;
    try { const r = await api.request('POST', `${B}/media${qs({ path: this.path, name: file.name })}`, file); item.src = r.src; delete item.placeholder; this.commit(); this.renderStage(); this.renderProps(); }
    catch (e) { toast(e.message, 'error'); }
  }

  shapeRows(body, item) {
    this.row(body, 'Shape', this.choice(item.shape === 'path' ? SHAPE_NAMES : SHAPES, item.shape || 'rect', (v) => { this.setProp(item, 'shape', v); this.renderProps(); }));
    this.vectorRows(body, item);
    this.row(body, 'Fill', this.colour(item.fill_color || '', true, (c) => this.setProp(item, 'fill_color', c)));
    this.row(body, 'Line', this.colour(item.line_color || '', true, (c) => this.setProp(item, 'line_color', c)));
    this.row(body, 'Line width (pt)', this.num(item.line_width || 0, 0, 40, 0.5, (v) => this.setProp(item, 'line_width', v)));
    this.row(body, 'Corner radius (pt)', this.num(item.radius != null ? item.radius : 12, 0, 300, 1, (v) => this.setProp(item, 'radius', v)));
    const text = h('input', { type: 'text', value: plainText(item.html || ''), placeholder: 'Text inside the shape' });
    text.addEventListener('change', () => {
      const t = this.theme();
      this.setProp(item, 'html', text.value.trim() ? textHtml(text.value, { size: (+t.body_size || 20) * 0.8, color: item.fill_color ? '#FFFFFF' : t.text_color || '#1A1D22', font: t.body_font || 'Inter', align: 'center' }) : '');
    });
    this.row(body, 'Text', text);
  }

  slidePage(body) {
    const s = this.slide();
    this.section(body, `Slide ${this.index + 1}`);
    const layout = this.row(body, 'Layout', this.choice(Object.entries(LAYOUTS), s.layout || 'blank', () => {}));
    body.append(button('Apply this layout (replaces the slide content)', { kind: 'small', onclick: async () => {
      if (s.items.length && !await confirmDialog('Apply layout', 'Replace everything on this slide by the layout placeholders?', 'Replace')) return;
      s.layout = layout.value;
      s.items = layoutItems(layout.value, this.theme(), this.size());
      this.selected.clear();
      this.commit(); this.renderStage(); this.renderProps();
    } }));
    this.row(body, 'Background', this.colour(s.background_color || '', true, (c) => { s.background_color = c; this.commit(); this.renderStage(); }));
    body.append(h('div', { class: 'field' }, h('span', {}, 'Background picture'), h('div', { class: 'row tight' },
      button('Picture…', { kind: 'small', onclick: () => this.backgroundImage(true) }),
      button('None', { kind: 'small', onclick: () => { s.background_image = ''; delete s.background_fit; this.commit(); this.renderStage(); this.renderProps(); } }))));
    if (s.background_image) this.row(body, 'Background fit', this.choice([['cover', 'Fill the page (crop)'], ['contain', 'Fit inside'], ['stretch', 'Stretch']], s.background_fit || 'cover',
      (v) => { if (v === 'cover') delete s.background_fit; else s.background_fit = v; this.commit(); this.renderStage(); this.refreshThumb(); }));
    body.append(button('A surface lattice as background…', { kind: 'small', icon: 'atom', onclick: () => this.openGraphics('surfaces') }));
    this.row(body, 'Transition', this.choice([['none', 'None'], ['fade', 'Fade'], ['push', 'Push']], s.transition || 'none', (v) => { s.transition = v; this.commit(); }));
    body.append(this.check('Hide in the slide show', s.hidden, (on) => this.setHidden(on)));
  }

  async backgroundImage(slide) {
    const [file] = await pickFiles('image/*,.pdf');
    if (!file) return;
    try {
      const r = await api.request('POST', `${B}/media${qs({ path: this.path, name: file.name })}`, file);
      if (slide) { this.slide().background_image = r.src; this.commit(); this.renderStage(); }
      else this.themeProp('background_image', r.src);
    } catch (e) { toast(e.message, 'error'); }
  }

  designPage(body) {
    const t = this.theme();
    this.section(body, 'Theme');
    for (const [k, l] of [['background_color', 'Background'], ['text_color', 'Text'], ['muted_color', 'Secondary text'], ['accent_color', 'Accent']]) {
      this.row(body, l, this.colour(t[k] || '#000000', false, (c) => this.themeProp(k, c || '#FFFFFF')));
    }
    for (const [k, l] of [['title_font', 'Title font'], ['body_font', 'Text font']]) {
      const input = h('input', { type: 'text', list: 'slide-fonts', value: t[k] || 'Inter' });
      input.addEventListener('change', () => this.themeProp(k, input.value || 'Inter'));
      this.row(body, l, input);
    }
    for (const [k, l] of [['title_size', 'Title size (pt)'], ['body_size', 'Text size (pt)']]) this.row(body, l, this.num(t[k] || 20, 8, 120, 1, (v) => this.themeProp(k, v)));
    body.append(this.check('Coloured band behind slide titles', t.title_bar, (on) => this.themeProp('title_bar', on)));
    this.row(body, 'Band colour', this.colour(t.title_bar_color || '#0F7C6F', false, (c) => this.themeProp('title_bar_color', c || '#0F7C6F')));
    const footer = h('input', { type: 'text', value: t.footer || '', placeholder: 'Text at the bottom of every slide' });
    footer.addEventListener('change', () => this.themeProp('footer', footer.value));
    this.row(body, 'Footer', footer);
    body.append(this.check('Slide numbers', t.slide_numbers !== false, (on) => this.themeProp('slide_numbers', on)));
    body.append(h('div', { class: 'field' }, h('span', {}, 'Background picture'), h('div', { class: 'row tight' },
      button('Picture…', { kind: 'small', onclick: () => this.backgroundImage(false) }), button('None', { kind: 'small', onclick: () => this.themeProp('background_image', '') }))));
    const posterSizes = Object.keys(this.overview.poster_sizes || {});
    this.row(body, this.isPoster() ? 'Poster size' : 'Slide size', this.choice((this.isPoster() ? posterSizes : (this.overview.sizes || ['16:9', '4:3', '16:10'])).map((s) => [s, s]), this.deck.size, (v) => this.setSize(v)));
    this.section(body, 'LaTeX boxes');
    const pre = h('textarea', { class: 'mono', rows: 3, title: '\\usepackage lines used by every LaTeX box of this presentation' }, this.deck.formula_preamble || this.conf().formula_preamble || '');
    body.append(h('div', { class: 'muted small-text' }, 'Packages (preamble)'), pre,
      button('Apply packages', { kind: 'small', onclick: () => { this.deck.formula_preamble = pre.value; this.commit(); this.renderStage(); this.refreshThumbs(); } }));
    this.section(body, 'Templates');
    body.append(button('Apply a template…', { kind: 'small', onclick: () => this.applyTemplate() }), button('Save as template…', { kind: 'small', onclick: () => this.saveTemplate() }));
    // 0.22: the palette is in every colour control's favourites; as a theme it is applied only when asked for
    this.section(body, 'Scientific Graphics');
    body.append(button('Use the Scientific Graphics colours as the theme', { kind: 'small', icon: 'palette', title: 'Text, secondary text, accent and background from the palette. Your slides keep their content.', onclick: () => this.applyPaletteTheme() }),
      h('p', { class: 'muted small-text' }, 'Its swatches are in the favourites of every colour above, whichever theme you use.'));
    this.section(body, 'Fonts');
    body.append(button('Document fonts…', { kind: 'small', icon: 'font', onclick: () => this.showFonts() }),
      h('p', { class: 'muted small-text' }, 'The page and its exports use the fonts of the computer where Mona runs.'));
  }

  async applyPaletteTheme() {
    let data;
    try { data = await library.load(); } catch (e) { toast(e.message, 'error'); return; }
    if (!await confirmDialog('Scientific Graphics theme', 'Use the palette for the text, secondary text, accent and background of this document? The content stays; Undo brings the colours back.', 'Apply')) return;
    const old = Object.assign({}, this.theme());
    Object.assign(this.theme(), data.theme || {});
    retheme(this.deck, old, this.theme());
    this.commit(); this.refreshThumbs(); this.showSlide(this.index);
  }

  themeProp(key, value) {
    const old = Object.assign({}, this.theme());
    this.theme()[key] = value;
    if (['text_color', 'title_font', 'body_font', 'accent_color'].includes(key)) retheme(this.deck, old, this.theme());
    this.commit();
    this.renderStage();
    this.refreshThumbs();
    if (key.endsWith('_font')) this.loadFonts();
  }

  setSize(size) {
    const sizes = { '16:9': [960, 540], '4:3': [960, 720], '16:10': [960, 600], ...(this.overview.poster_sizes || {}) };
    const [w, hh] = sizes[size] || sizes['16:9'];
    Object.assign(this.deck, { size, width: w, height: hh });
    this.commit();
    this.refreshThumbs();
    this.showSlide(this.index);
  }

  // ------------------------------------------------------------------ files and templates
  async saveAs() {
    await this.save();
    const name = await promptDialog('Save as', 'Name', this.title() + ' copy');
    if (!name) return;
    try { const r = await api.post(`${B}/copy`, { path: this.path, name }); await this.openDeck(r.path); } catch (e) { toast(e.message, 'error'); }
  }

  async rename() {
    const name = await promptDialog('Rename', 'Title of the presentation', this.title());
    if (!name) return;
    this.deck.title = name.trim();
    this.commit();
    this.renderTop();
  }

  async saveTemplate() {
    await this.save();
    const name = await promptDialog('Save as template', 'Template name', this.title());
    if (!name) return;
    if (this.hooks.poster) { await this.hooks.poster.saveTemplate(name); return; }
    const slides = await confirmDialog('Save as template', 'Keep the slides as starter slides of the template? (Cancel: only the theme and size.)', 'Keep the slides');
    try { await api.post(`${B}/template`, { path: this.path, deck: this.deck, name, include_slides: slides }); toast(`“${name}” is now in the template list.`); this.overview = await api.get(B); }
    catch (e) { toast(e.message, 'error'); }
  }

  async applyTemplate() {
    const list = this.hooks.poster ? await this.hooks.poster.templates() : (this.overview.templates || []);
    if (!list.length) return;
    const sel = h('select', {}, list.map((t) => h('option', { value: t.path && this.hooks.poster ? t.path : t.name }, t.label)));
    const ok = await dialog('Apply a template', h('label', { class: 'field' }, h('span', {}, 'Theme of'), sel), [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    try {
      const r = await api.get(`${B}/template${qs({ name: sel.value, path: this.path })}`);
      const old = Object.assign({}, this.theme());
      Object.assign(this.theme(), r.theme || {});
      retheme(this.deck, old, this.theme());
      this.commit(); this.refreshThumbs(); this.showSlide(this.index);
    } catch (e) { toast(e.message, 'error'); }
  }

  async exportZip() {
    await this.save();
    // 0.21.2: where first, the file after (every export of this page)
    try { await saveAs(this.title() + '.zip', 'application/zip', async () => (await api.request('GET', `${B}/zip${qs({ path: this.path })}`, undefined, { raw: true })).blob(), { pickFirst: true }); }
    catch (e) { toast(e.message, 'error'); }
  }

  async renderAll_(width, onlyShown, jpeg = false) {
    const pages = [];
    for (let i = 0; i < this.slides().length; i += 1) {
      if (onlyShown && this.slides()[i].hidden) continue;
      const c = await slideCanvas(this.deck, i, this.path, width);
      pages.push(jpeg ? c.toDataURL('image/jpeg', 0.94) : c.toDataURL('image/png'));
    }
    return pages;
  }

  async exportPdf() {
    await this.save();
    let t = null;
    try {
      await saveAs(this.title() + '.pdf', 'application/pdf', async () => {
        t = toast('Exporting the PDF…');
        // 0.21: a poster is drawn much larger (it is printed large) and sent as JPEG so the request stays small
        const pages = this.isPoster() ? await this.renderAll_(phone() ? 3200 : 5200, true, true) : await this.renderAll_(2880, true);
        const r = await api.request('POST', `${B}/pdf`, { path: this.path, pages, title: this.title() }, { raw: true });
        return r.blob();
      }, { pickFirst: true });
      reportFonts(await this.loadFonts(true), 'the PDF shows the same fonts as this page');
    } catch (e) { toast(e.message, 'error'); } finally { if (t) t.remove(); }
  }

  async exportPng() {
    await this.save();
    let t = null;
    try {
      await saveAs(this.title() + ' (slides).zip', 'application/zip', async () => {
        t = toast('Exporting the slides…');
        const pages = await this.renderAll_(1920, false);
        const r = await api.request('POST', `${B}/png`, { path: this.path, pages }, { raw: true });
        return r.blob();
      }, { pickFirst: true });
    } catch (e) { toast(e.message, 'error'); } finally { if (t) t.remove(); }
  }

  async exportPptx() {
    await this.save();
    if (this.overview && this.overview.pptx === false) { toast('The .pptx export needs the python-pptx package on the computer where Mona runs.', 'error'); return; }
    let t = null;
    try {
      await saveAs(this.title() + '.pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation', async () => {
      t = toast('Exporting the .pptx file…');
      const rasters = {};
      const plain = { ...this.theme(), slide_numbers: false, footer: '', title_bar: false };
      for (const s of this.slides()) {
        if (s.background_image || this.theme().background_image) {     // 0.22: the page's background picture, as shown
          const only = { ...clone(this.deck), theme: plain, slides: [{ ...clone(s), items: [] }] };
          rasters['bg:' + s.id] = (await slideCanvas(only, 0, this.path, 1920)).toDataURL('image/jpeg', 0.92);
        }
        for (const it of s.items) {
          if (it.hidden || (['image', 'gif'].includes(it.type) && !it.src)) continue;
          // 0.22: what a .pptx cannot describe is sent as the picture the page shows (crop, mask, flips, adjustments)
          const edited = it.type === 'image' && it.src && ((Array.isArray(it.crop) && it.crop.some((v) => v > 0)) || it.filters || it.flip_h || it.flip_v || it.mask);
          const vector = it.type === 'shape' && it.shape === 'path' && it.smooth;      // a curve (polygons, stars and straight paths stay outlines)
          if (it.type === 'latex' || (it.type === 'image' && /\.svg$/i.test(it.src || '')) || edited || vector) {
            const one = { ...clone(this.deck), slides: [{ ...newSlide('blank', this.theme(), this.size()), background_color: 'transparent', items: [{ ...clone(it), x: 0, y: 0, rotation: 0 }] }] };
            one.width = it.w; one.height = it.h; one.theme = { ...one.theme, slide_numbers: false, footer: '', background_image: '', title_bar: false };
            const c = await slideCanvas(one, 0, this.path, Math.max(64, Math.round(it.w * 4)));
            rasters[it.id] = c.toDataURL('image/png');
          }
        }
      }
      const r = await api.request('POST', `${B}/pptx`, { path: this.path, deck: this.deck, rasters }, { raw: true });
      return r.blob();
      }, { pickFirst: true });
    } catch (e) { toast(e.message, 'error'); } finally { if (t) t.remove(); }
  }

  // vector PDF through the browser's printing (Save as PDF). 0.22: the page is printed once its fonts, pictures and
  // formulas are really there (no fixed wait), and a poster at the size of its paper (A0, A1 …), not of the screen.
  async printDeck() {
    await this.save();
    const [w, hh] = this.size();
    const paper = (this.overview.poster_paper || {})[this.deck.size];
    const shown = this.slides().map((s, i) => (s.hidden ? -1 : i)).filter((i) => i >= 0);
    const box = h('div', { class: 'print-deck' }, shown.map((i) => h('div', { class: 'print-slide', style: { width: w + 'px', height: hh + 'px' } }, slideNode(this.deck, i, this.path, {}))));
    const zoom = paper ? (paper[0] / 25.4 * 96) / w : 1;
    const page = paper ? `${paper[0]}mm ${paper[1]}mm` : `${w}px ${hh}px`;
    const style = h('style', {}, `@page { size: ${page}; margin: 0; } @media print { html, body { margin: 0 !important; padding: 0 !important; background: #fff !important; } `
      + `body > *:not(.print-deck) { display: none !important; } .print-deck { display: block !important; zoom: ${zoom}; } }`);
    document.body.append(style, box);
    const t = toast('Preparing the pages for printing…');
    try {
      const flat = Object.assign({}, this.deck, { _path: this.path });
      reportFonts(await pageReady(flat, shown, box));
    } catch { /* print what there is */ }
    if (t) t.remove();
    const done = () => { window.removeEventListener('afterprint', done); box.remove(); style.remove(); };
    window.addEventListener('afterprint', done);
    setTimeout(done, 120000);
    window.print();
  }

  // ------------------------------------------------------------------ from a linked application
  async exportFromScan(app, mode) {
    if (!app.live) { toast(`Open ${app.name} (on the computer linked to Mona) with a scan first.`, 'error'); return; }
    if (!(app.state || {}).scan) { toast(`Open a scan in ${app.name} first.`, 'error'); return; }
    await this.save();
    toast(`${app.name} is exporting the scan: finish the export there…`);
    try {
      const r = await askApp(app.id, { action: 'export_figure', target: 'slides', deck: this.path, mode, slide: this.index + 1 });
      if (r.message && /^ERROR/.test(r.message)) { toast(r.message.replace(/^ERROR:\s*/, ''), 'error'); return; }
      await this.reload();
      toast(r.summary || 'Added');
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ slide show
  present(start = 0) {
    this.finishTextEdit();
    this.commit();
    new SlideShow(this.deck, this.path, start).start();
  }

  // ------------------------------------------------------------------ Mona
  async startChat() {
    if (!this.chatHost) return;
    if (!this.sizes.chatOpen && !this.chatId) return;      // 0.20: its chat is made when Mona's pane is first opened
    try { if (!this.chatId) this.chatId = (await api.post('/api/v1/docs/chat', { kind: 'slides', path: this.path })).id; }
    catch (e) { put(this.chatHost, h('p', { class: 'muted pad' }, e.message)); return; }
    if (!this.chatView) {
      this.chatView = new ChatView(this.state, { menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => { location.hash = '#/chat'; }, refreshList: () => {}, context: () => this.contextText(), noAutoFocus: true });
    }
    clear(this.chatHost);
    this.chatView.mount(this.chatHost, this.chatId);
  }

  contextText() {
    const sel = this.items().map((i) => `${i.id} (${i.type})`).join(', ');
    return `[Presentations page] Presentation: ${this.path}\nSlide ${this.index + 1} of ${this.slides().length}` + (sel ? `\nSelected items: ${sel}` : '');
  }

  reportOpen() {
    if (this.path) api.put('/api/v1/docs/open/slides', { path: this.path, slide: this.index + 1 }).catch(() => {});
  }

  async reload() {
    try {
      const r = await api.get(`${B}/deck${qs({ path: this.path })}`);
      this.deck = r.deck; this.mtime = r.mtime; this.state_ = JSON.stringify(this.deck); this.setDirty(false);
      this.index = Math.min(this.index, this.slides().length - 1);
      this.refreshThumbs(); this.showSlide(this.index);
    } catch {}
  }

  onEvent(e) {
    if (this.chatView && this.chatHost && this.chatHost.isConnected) this.chatView.onEvent(e);   // 0.32.2: Mona's panel streams live, as in Chats
    if (e.type === 'apps.changed' && this.deck) this.renderTop();
    if (e.type !== 'docs.changed' || !this.path || (e.path !== this.path && e.path !== this.path.replace(/[\\/][^\\/]+$/, ''))) return;
    if (e.by === 'image') { if (e.media) forgetMedia(e.media); this.renderStage(); if (this.refreshThumbs) this.refreshThumbs(); return; }     // 0.32
    if (e.by === 'you') return;
    clearTimeout(this.reloadTimer);
    this.reloadTimer = setTimeout(async () => {
      if (this.dirty || this.editing) { await this.save(); return; }      // their change is merged by the save (it asks)
      await this.reload();
      if (e.go) this.showSlide(e.go - 1);
      if (e.by === 'agent') toast('Mona changed the presentation');
    }, 250);
  }

  onKey(e) {
    if (!this.deck) return false;
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === 'F5') { e.preventDefault(); this.present(e.shiftKey ? this.index : 0); return true; }
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); this.save(true); return true; }
    if (mod && e.key.toLowerCase() === 'm' && !e.shiftKey) { e.preventDefault(); this.newSlide('title_content'); return true; }
    return false;
  }
}

installStudio(SlidesView, { makeItem, newId, clone, shapeSvg, slideCanvas, slideSvg, filterCss });

export function retheme(deck, old, now) {
  const pairs = [];
  for (const k of ['text_color', 'muted_color', 'accent_color']) if (old[k] && now[k] && old[k].toLowerCase() !== now[k].toLowerCase()) pairs.push([old[k], now[k]]);
  for (const k of ['title_font', 'body_font']) if (old[k] && now[k] && old[k] !== now[k]) pairs.push([`'${old[k]}'`, `'${now[k]}'`]);
  if (!pairs.length) return;
  const re = (s) => new RegExp(s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
  for (const s of deck.slides) for (const it of s.items) {
    if (it.html) for (const [a, b] of pairs) it.html = it.html.replace(re(a), b);
    if (it.type === 'latex' && (it.color || '').toLowerCase() === (old.text_color || '').toLowerCase()) it.color = now.text_color;
  }
}

// ================================================================== the slide show
class SlideShow {
  constructor(deck, path, start) {
    this.deck = deck;
    this.path = path;
    this.order = deck.slides.map((s, i) => (s.hidden ? -1 : i)).filter((i) => i >= 0);
    if (!this.order.length) this.order = [0];
    this.position = Math.max(0, this.order.indexOf(start) >= 0 ? this.order.indexOf(start) : this.order.findIndex((i) => i >= start));
    this.black = false;
  }

  start() {
    this.el = h('div', { class: 'slideshow', tabindex: '0' });
    this.stage = h('div', { class: 'slideshow-stage' });
    this.counter = h('div', { class: 'slideshow-counter' });
    this.el.append(this.stage, this.counter);
    document.body.append(this.el);
    this.el.focus();
    if (this.el.requestFullscreen) this.el.requestFullscreen().catch(() => {});
    this.keys = (e) => this.key(e);
    this.el.addEventListener('keydown', this.keys);
    this.el.addEventListener('click', (e) => { if (e.target.closest('video')) return; this.next(); });
    this.el.addEventListener('contextmenu', (e) => { e.preventDefault(); this.previous(); });
    let x0 = null;
    this.el.addEventListener('touchstart', (e) => { x0 = e.touches[0].clientX; }, { passive: true });
    this.el.addEventListener('touchend', (e) => { if (x0 === null) return; const dx = e.changedTouches[0].clientX - x0; if (Math.abs(dx) > 40) { e.preventDefault(); if (dx < 0) this.next(); else this.previous(); } x0 = null; });
    this.resize = () => this.show(false);
    addEventListener('resize', this.resize);
    document.addEventListener('fullscreenchange', this.fs = () => { if (!document.fullscreenElement && this.el.isConnected && this.wasFull) this.close(); this.wasFull = !!document.fullscreenElement; });
    this.show(false);
  }

  show(animate = true) {
    const index = this.order[this.position];
    const slide = this.deck.slides[index];
    const W = this.el.clientWidth; const H = this.el.clientHeight;
    const scale = Math.min(W / this.deck.width, H / this.deck.height);
    const page = slideNode(this.deck, index, this.path, { live: true });
    page.style.transform = `scale(${scale})`;
    page.style.transformOrigin = '0 0';
    const box = h('div', { class: 'slideshow-slide', style: { width: this.deck.width * scale + 'px', height: this.deck.height * scale + 'px' } }, page);
    const old = this.stage.firstChild;
    if (animate && old && ['fade', 'push'].includes(slide.transition)) {
      box.classList.add('enter-' + slide.transition);
      old.classList.add('leave-' + slide.transition);
      this.stage.append(box);
      setTimeout(() => { if (old.parentNode) old.remove(); box.classList.remove('enter-' + slide.transition); }, 400);
    } else put(this.stage, box);
    for (const v of box.querySelectorAll('video')) v.addEventListener('click', (e) => { e.stopPropagation(); (v.paused ? v.play() : v.pause()); });
    this.counter.textContent = `${this.position + 1} / ${this.order.length}`;
  }

  go(p) { p = Math.max(0, Math.min(this.order.length - 1, p)); if (p !== this.position) { this.position = p; this.show(); } }
  next() { if (this.black) { this.toggleBlack(); return; } if (this.position >= this.order.length - 1) { this.close(); return; } this.go(this.position + 1); }
  previous() { this.go(this.position - 1); }
  toggleBlack() { this.black = !this.black; this.stage.style.visibility = this.black ? 'hidden' : ''; }

  key(e) {
    const k = e.key;
    if (['ArrowRight', 'ArrowDown', ' ', 'PageDown', 'Enter', 'n', 'N'].includes(k)) { e.preventDefault(); this.next(); }
    else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace', 'p', 'P'].includes(k)) { e.preventDefault(); this.previous(); }
    else if (k === 'Escape') { e.preventDefault(); this.close(); }
    else if (k === 'Home') this.go(0);
    else if (k === 'End') this.go(this.order.length - 1);
    else if (['b', 'B', '.'].includes(k)) this.toggleBlack();
    e.stopPropagation();
  }

  close() {
    removeEventListener('resize', this.resize);
    document.removeEventListener('fullscreenchange', this.fs);
    for (const v of this.el.querySelectorAll('video')) v.pause();
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
    this.el.remove();
  }
}

