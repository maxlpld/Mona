// Files given to the assistant: upload with progress, cards that show what was received (type, size, pages,
// form fields, sheets) and whether Agent Hub could read it, and opening a file again from a card.
import { api } from './api.js';
import { h, icon, button, toast } from './ui.js';

const KIND_ICON = { pdf: 'file-pdf', sheet: 'file-sheet', doc: 'file-doc', slides: 'file-slides', image: 'file-image',
  mail: 'mail', archive: 'file-archive', audio: 'mic', video: 'video', code: 'code', text: 'file-doc', binary: 'file' };
const KIND_NAME = { pdf: 'PDF', sheet: 'Spreadsheet', doc: 'Document', slides: 'Slides', image: 'Image', mail: 'E-mail',
  archive: 'Archive', audio: 'Audio', video: 'Video', code: 'Code', text: 'Text', binary: 'File' };
const EXT = {
  pdf: ['pdf'], sheet: ['ods', 'xlsx', 'xlsm', 'xls', 'csv', 'tsv'], doc: ['odt', 'docx', 'doc', 'rtf'],
  slides: ['odp', 'pptx', 'ppt', 'key'], image: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'tif', 'tiff', 'svg', 'heic'],
  mail: ['eml', 'msg'], archive: ['zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'skill'], audio: ['mp3', 'wav', 'ogg', 'm4a', 'flac'],
  video: ['mp4', 'mov', 'mkv', 'webm'], code: ['py', 'js', 'ts', 'json', 'xml', 'yaml', 'yml', 'toml', 'sh', 'tex', 'ipynb'],
  text: ['txt', 'md', 'log', 'html', 'htm'],
};
export const MAX_UPLOAD = 5 * 1024 ** 3;     // 0.31.4 (asked for): 5 GB

export function kindOf(name) {
  const ext = String(name || '').split('.').pop().toLowerCase();
  for (const [k, list] of Object.entries(EXT)) if (list.includes(ext)) return k;
  return 'binary';
}

export function humanSize(n) {
  n = Number(n || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} kB`;
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

// One line of details: "PDF · 213 kB · 2 pages · 61 form fields"
export function details(f) {
  const bits = [KIND_NAME[f.kind] || 'File'];
  if (f.size) bits.push(humanSize(f.size));
  if (f.pages) bits.push(`${f.pages} page${f.pages > 1 ? 's' : ''}`);
  if (f.fields) bits.push(`${f.fields} form field${f.fields > 1 ? 's' : ''}`);
  if (f.sheets && f.sheets.length) bits.push(`${f.sheets.length} sheet${f.sheets.length > 1 ? 's' : ''}`);
  return bits.join(' · ');
}

// The card of one file. status: 'uploading' | 'reading' | 'ready' | 'error'; progress 0..1 while uploading.
export function fileCard(f, opts = {}) {
  const status = opts.status || (f.error ? 'warn' : 'ready');
  const statusText = { uploading: `Uploading ${Math.round((opts.progress || 0) * 100)} %`, reading: 'Reading…',
    ready: 'Ready', warn: 'Received · ' + (f.error || 'partly read'), error: opts.error || 'Failed' }[status];
  const statusIcon = { ready: 'check', warn: 'warning', error: 'warning' }[status];
  const el = h('div', { class: `file-card ${status}${opts.compact ? ' compact' : ''}`, title: f.path || f.name,
    role: 'group', 'aria-label': `${f.name}: ${statusText}` },
  h('span', { class: `file-icon k-${f.kind || kindOf(f.name)}` }, icon(KIND_ICON[f.kind || kindOf(f.name)] || 'file')),
  h('span', { class: 'file-text' }, h('span', { class: 'file-name' }, f.name),
    h('span', { class: 'file-meta' }, opts.meta || details(f.kind ? f : { ...f, kind: kindOf(f.name) }))),
  h('span', { class: 'file-status', role: 'status', title: statusText }, statusIcon ? icon(statusIcon) : h('span', { class: 'spinner' }),
    h('span', { class: 'status-label' }, statusText)),
  opts.onOpen ? button('Open ' + f.name, { icon: 'eye', iconOnly: true, kind: 'ghost small', onclick: opts.onOpen }) : null,
  opts.onKeep ? button('Keep in the project', { icon: 'keep', iconOnly: true, kind: 'ghost small', onclick: opts.onKeep }) : null,
  opts.onDraw ? button('Draw on ' + f.name, { icon: 'marker', iconOnly: true, kind: 'ghost small', title: 'Draw on it to show what you mean', onclick: opts.onDraw }) : null,
  opts.onRemove ? button('Remove ' + f.name, { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: opts.onRemove }) : null);
  if (status === 'uploading') el.style.setProperty('--progress', `${Math.round((opts.progress || 0) * 100)}%`);
  return el;
}

// Upload one browser File; onProgress(fraction). Resolves to the engine's description of the file.
export function upload(file, onProgress, path = '/api/v1/files') {
  return new Promise((resolve, reject) => {
    if (file.size > MAX_UPLOAD) { reject(new Error(`${file.name} is too large (${humanSize(file.size)}; 5 GB at most)`)); return; }
    const xhr = new XMLHttpRequest();
    const sep = path.includes('?') ? '&' : '?';
    xhr.open('POST', `${api.base}${path}${sep}name=${encodeURIComponent(file.name)}`);
    if (api.token) xhr.setRequestHeader('Authorization', 'Bearer ' + api.token);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let json = {};
      try { json = JSON.parse(xhr.responseText || '{}'); } catch {}
      if (xhr.status >= 200 && xhr.status < 300) resolve(json); else reject(new Error(json.error || xhr.statusText || 'Upload failed'));
    };
    xhr.onerror = () => reject(new Error('The engine cannot be reached.'));
    xhr.send(file);
  });
}

// Download a file through the API (the token goes in a header, so a plain link cannot be used) and open it.
export async function openUrl(path, name) {
  try {
    const resp = await api.request('GET', path, undefined, { raw: true });
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = h('a', { href: url, download: name || 'file', target: '_blank', rel: 'noopener' });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (e) { toast(e.message, 'error'); }
}

export function openFile(f) { if (f.id) openUrl(`/api/v1/files/${f.id}/content`, f.name); }

// Does pasted text look like a path to one file? ("~/Downloads/x.ods", "C:\\x.docx", quoted)
export function looksLikePath(text) {
  const t = String(text || '').trim().replace(/^["']|["']$/g, '');
  if (!t || t.includes('\n') || t.length > 400) return '';
  return /^(~|\/|[A-Za-z]:[\\/]|file:\/\/)/.test(t) && /\.[A-Za-z0-9]{1,6}$/.test(t) ? t.replace(/^file:\/\//, '') : '';
}
