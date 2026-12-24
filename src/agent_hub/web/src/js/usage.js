// Usage rings: one per cloud model account (Claude subscription, ChatGPT / Codex, each API-key provider), in the
// provider's colour. The ring shows
// the share of the current limit window and the time to reset only as reported by the provider; otherwise "not
// reported yet" with the reason and a Refresh button (never guessed).
import { h, popover, button, toast } from './ui.js';
import { api } from './api.js';
import { METERS } from './mona.js';

const COLORS = { anthropic: '#D97757', openai: '#10A37F', local: '#4C8DF6', api: '#E0A030',
  'api:openai': '#10A37F', 'api:anthropic': '#D97757', 'api:gemini': '#4285F4', 'api:openrouter': '#6467F2',
  'api:mistral': '#FA520F', 'api:deepseek': '#4D6BFE', 'api:groq': '#F55036', 'api:xai': '#9AA0A6',
  'api:together': '#0F6FFF', 'api:custom': '#E0A030' };
const LABELS = { anthropic: 'Claude', openai: 'ChatGPT', api: 'API' };
const LONG = { anthropic: 'Claude subscription', openai: 'ChatGPT subscription (Codex)' };
const PAGES = { anthropic: 'https://claude.ai/settings/usage', openai: 'https://chatgpt.com/codex/settings/usage' };
const NS = 'http://www.w3.org/2000/svg';

export function providerColor(group, provider = '') {
  group = String(group).split('@')[0];
  return COLORS['api:' + provider] || COLORS[group] || COLORS[String(group).split(':')[0]] || '#9AA0A6';
}

function svgEl(tag, attrs) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

// Coloured arc = share used; a thin dashed track in the provider's colour = not reported yet.
export function ringSvg(color, share) {
  const r = 9;
  const c = 2 * Math.PI * r;
  const svg = svgEl('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' });
  if (share !== null && share !== undefined) {
    svg.append(svgEl('circle', { cx: 12, cy: 12, r, fill: 'none', stroke: 'var(--border)', 'stroke-width': 3 }));
    svg.append(svgEl('circle', { cx: 12, cy: 12, r, fill: 'none', stroke: color, 'stroke-width': 3, 'stroke-linecap': 'round',
      'stroke-dasharray': `${c * Math.max(0.02, Math.min(1, share))} ${c}`, transform: 'rotate(-90 12 12)' }));
  } else {
    svg.append(svgEl('circle', { cx: 12, cy: 12, r, fill: 'none', stroke: color, 'stroke-width': 1.75,
      'stroke-dasharray': '2 3', opacity: 0.8 }));
  }
  return svg;
}

// 0.10, Mona: the usage as something the cat eats or plays with — the fish for Claude, the kibble bowl for ChatGPT,
// the yarn for every other cloud account — full, three quarters, half, nearly empty (four fixed states).
export function meterKind(group) {
  const g = String(group || '').split('@')[0];
  if (g === 'anthropic' || g === 'api:anthropic') return 'fish';
  if (g === 'openai' || g === 'api:openai') return 'bowl';
  return 'yarn';
}

export function meterState(share) {
  if (share === null || share === undefined) return 0;
  return share < 0.25 ? 0 : share < 0.5 ? 1 : share < 0.75 ? 2 : 3;
}

export function usageMeter(group, share) {
  const kind = meterKind(group);
  const known = share !== null && share !== undefined;
  return h('span', { class: 'mona-meter' + (known ? '' : ' unknown'), 'data-meter': kind, 'data-state': String(meterState(share)),
    'aria-hidden': 'true', html: METERS[kind][meterState(share)] });
}

// 0.11: who answered, as Mona's icons (instead of a coloured dot): the fish (Claude), the kibble bowl (ChatGPT), the
// yarn (any other cloud account); a local model keeps a small dot.
export function providerIcon(group, provider = '', local = false) {
  const g = String(group || '');
  if (local || g === 'local') return h('span', { class: 'prov', style: { background: 'var(--muted)' }, title: 'This computer' });
  const key = g === 'api' && provider ? 'api:' + provider : g;
  const span = h('span', { class: 'prov-icon', 'data-meter': meterKind(key), title: longOf(key) || key, html: METERS[meterKind(key)][0] });
  return span;
}

function ringKeys(data, backends) {
  if (Array.isArray(data.rings)) return data.rings;
  return [...new Set(backends.filter((b) => !['local'].includes(b.group))
    .map((b) => (b.group === 'api' ? 'api:' + (b.provider || '') : b.group)))];
}

function mainWindow(lim) {
  const windows = lim ? Object.entries(lim.windows || {}).filter(([, w]) => !w.reset && typeof w.used === 'number') : [];
  const order = ['five_hour', 'primary', 'tokens', 'requests', 'seven_day', 'secondary'];
  windows.sort((a, b) => (order.indexOf(a[0]) + 99) % 99 - (order.indexOf(b[0]) + 99) % 99);
  return windows.length ? windows[0][1] : null;
}

// 0.27: an extra account ("anthropic@k3f9") is named after the account (Settings › AI accounts › More accounts)
let ACCOUNT_NAMES = {};
export function setAccountNames(backends) {
  ACCOUNT_NAMES = {};
  for (const b of backends || []) if (b.account_id) ACCOUNT_NAMES[b.group] = b.account || b.account_id;
}
function labelOf(g) {
  if (g.includes('@')) return (LABELS[g.split('@')[0]] || g.split('@')[0]) + ' · ' + (ACCOUNT_NAMES[g] || g.split('@')[1]);
  return LABELS[g] || (g.startsWith('api:') ? g.slice(4).replace(/^./, (c) => c.toUpperCase()) : g);
}
function longOf(g) {
  if (g.includes('@')) return (LONG[g.split('@')[0]] || g.split('@')[0]) + ' · ' + (ACCOUNT_NAMES[g] || g.split('@')[1]);
  return LONG[g] || (g.startsWith('api:') ? labelOf(g) + ' API key' : g);
}

export function usageRings(data, backends, style = 'rings') {
  setAccountNames(backends);
  return ringKeys(data, backends).map((g) => {
    const lim = (data.limits || {})[g];
    const main = mainWindow(lim);
    const color = providerColor(g.split(':')[0], g.split(':')[1] || '');
    const label = labelOf(g);
    const text = main ? `${Math.round(main.used * 100)} %${main.resets_in ? ' · ' + main.resets_in : ''}` : 'not reported yet';
    const btn = h('button', { class: 'ring', type: 'button', 'data-ring': g, title: `${longOf(g)}: ${text}` },
      style === 'mona' ? usageMeter(g, main ? main.used : null) : ringSvg(color, main ? main.used : null),
      h('span', { class: 'ring-name' }, label), h('span', { class: 'ring-text' }, text));
    btn.addEventListener('click', () => details(btn, g, data));
    return btn;
  });
}

function details(anchor, group, data) {
  const lim = (data.limits || {})[group];
  const [grp, acct] = group.split(':');
  const rows = (data.usage || []).filter((r) => r.group === grp && (!acct || String(r.account || '').toLowerCase().startsWith(acct)));
  const windows = lim ? Object.values(lim.windows || {}).filter((w) => w.used !== null && w.used !== undefined) : [];
  const refreshable = (data.refreshable || ['anthropic', 'openai']).includes(group);
  const color = providerColor(grp, acct || '');
  const updated = h('div', { class: 'muted', 'data-updated': '' }, lim && lim.updated ? lim.updated.replace(/^./, (c) => c.toUpperCase()) : 'Never updated');
  const refresh = refreshable ? button('Refresh', { icon: 'refresh', iconOnly: true, kind: 'ghost',
    title: group === 'anthropic' ? 'Refresh now: one tiny Claude Code request (cheapest model, one word, no tools) reads the 5-hour and weekly windows'
      : "Refresh now: read Codex's session logs again (no request is made)",
    onclick: async () => {
      refresh.disabled = true;
      updated.textContent = 'Refreshing…';
      try {
        const res = await api.post('/api/v1/usage/refresh', { group });
        const fresh = await api.get('/api/v1/usage');
        pop.close();
        details(anchor, group, fresh);
        if (!res.ok) toast('Not refreshed: ' + res.reason, 'error');
      } catch (e) { updated.textContent = 'Refresh failed: ' + e.message; refresh.disabled = false; }
    } }) : null;
  const total5 = rows.reduce((a, r) => a + (r.tokens_5h || 0), 0);
  const totalW = rows.reduce((a, r) => a + (r.tokens_week || 0), 0);
  const cost = rows.map((r) => r.cost_usd_week).filter((c) => c !== null && c !== undefined);
  const body = h('div', { class: 'usage-pop' },
    h('div', { class: 'pop-head' }, ringSvg(color, (mainWindow(lim) || {}).used ?? null), h('strong', {}, longOf(group)), refresh),
    updated,
    windows.length ? windows.map((w) => h('div', { class: 'pop-row' }, h('span', {}, w.label + ': '),
      w.reset ? 'has reset since the last report'
        : h('span', {}, h('strong', {}, Math.round(w.used * 100) + ' % used'), w.resets_in ? ' · ' + w.resets_in : '')))
      : [h('div', { class: 'pop-row' }, 'Current window: ', h('strong', {}, 'not reported yet')),
        h('p', { class: 'muted' }, (data.reasons || {})[group] || 'The provider has not reported a limit for this account yet; nothing is estimated.')],
    lim && lim.source ? h('p', { class: 'muted' }, 'Source: ' + lim.source) : null,
    h('hr'),
    h('h3', {}, 'Observed in Mona'),
    h('div', { class: 'pop-row' }, `Last 5 h: ${total5.toLocaleString()} tokens · last 7 days: ${totalW.toLocaleString()} tokens`),
    h('div', { class: 'pop-row' }, 'Cost reported: ' + (cost.length ? '$' + cost.reduce((a, c) => a + c, 0).toFixed(2) + ' (7 days)'
      : 'not reported (subscriptions are not billed per token)')),
    PAGES[group] ? h('a', { href: PAGES[group], target: '_blank', rel: 'noopener noreferrer' }, "The provider's own usage page") : null);
  const pop = popover(anchor, body, { label: longOf(group) + ' usage', above: true });
}


