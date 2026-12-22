// 0.26: "‹ Version 3 ›" — step back and forth through the versions of a model or a live app; an older one can be restored.
import { h, button, put, timeAgo } from './ui.js';

export class VersionBar {
  // onView(n | null): show version n (null: the latest, live) · onRestore(n)
  constructor({ onView, onRestore }) { this.onView = onView; this.onRestore = onRestore; this.list = []; this.at = null; this.el = h('div', { class: 'version-bar' }); }

  set(list, live) { this.list = list || []; this.live = !!live; if (this.at !== null && !this.list.some((v) => v.n === this.at)) this.at = null; const key = JSON.stringify([this.list, this.at]); if (key !== this.key) this.draw(); }      // unchanged: the buttons stay, a click is not lost

  step(d) {
    const i = this.at === null ? this.list.length - 1 : this.list.findIndex((v) => v.n === this.at);
    const j = Math.max(0, Math.min(this.list.length - 1, i + d));
    this.at = j === this.list.length - 1 ? null : this.list[j].n;
    this.draw();
    this.onView(this.at);
  }

  draw() {
    this.key = JSON.stringify([this.list, this.at]);
    if (!this.list.length) { put(this.el); this.el.hidden = true; return; }
    this.el.hidden = false;
    const last = this.list[this.list.length - 1];
    const v = this.at === null ? last : this.list.find((x) => x.n === this.at);
    put(this.el, button('Older version', { icon: 'chevron-left', iconOnly: true, kind: 'ghost small', disabled: this.list[0].n === v.n, onclick: () => this.step(-1) }),
      h('span', { class: 'version-name', title: [timeAgo(v.at), v.note].filter(Boolean).join(' · ') }, `Version ${v.n}`),
      button('Newer version', { icon: 'chevron-right', iconOnly: true, kind: 'ghost small', disabled: this.at === null, onclick: () => this.step(1) }),
      this.at !== null ? button('Go back to this one', { kind: 'small', onclick: async () => { const n = this.at; this.at = null; await this.onRestore(n); } }) : null);
  }
}
