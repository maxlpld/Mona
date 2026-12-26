"""The knowledge record of Purrsuit (0.28): what the learner has established, kept as plain files.

Two append-only ledgers in ``<data>/learn/``:

* ``ideas.jsonl`` — one proposition per line: ``{"id", "text", "session", "title", "ts"}``
* ``links.jsonl`` — one reasoning chain per line: premises that together give a conclusion:
  ``{"from": [ids], "to": id, "why", "session", "ts"}``

A line ``{"forget": id}`` takes an idea back (and every link that uses it). The graph shown on the page is worked
out from the ledgers on each read; nothing else is stored. The ideas that bear on a session are given to the tutor
in every turn, so a later lesson builds on what is known instead of teaching it again.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

WORD = re.compile(r'[^\W\d_]{4,}', re.UNICODE)
STOP = {'that', 'this', 'with', 'from', 'have', 'which', 'when', 'what', 'there', 'their', 'then', 'than', 'they',
        'into', 'only', 'also', 'each', 'some', 'more', 'most', 'such', 'very', 'does', 'will', 'would', 'about',
        'because', 'between', 'where', 'while', 'these', 'those', 'other', 'being', 'must', 'like', 'learn',
        'understand', 'want', 'know', 'explain'}


def norm(text: str) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip().lower().rstrip('.')


def words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text or '')} - STOP


class Record:
    def __init__(self, root: Path):
        self.dir = Path(root) / 'learn'
        self.lock = threading.RLock()

    @property
    def ideas_file(self) -> Path:
        return self.dir / 'ideas.jsonl'

    @property
    def links_file(self) -> Path:
        return self.dir / 'links.jsonl'

    def _lines(self, path: Path) -> list[dict]:
        try:
            raw = path.read_text(encoding='utf8').splitlines()
        except OSError:
            return []
        out = []
        for line in raw:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
        return out

    def _append(self, path: Path, items: list[dict]):
        if not items:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.lock, path.open('a', encoding='utf8') as f:
            for d in items:
                f.write(json.dumps(d, ensure_ascii=False) + '\n')

    # ---------------------------------------------------------------- reading
    def graph(self) -> dict:
        """``{ideas: [...], links: [...]}`` as they stand now (forgotten ideas and their links left out)."""
        with self.lock:
            lines = self._lines(self.ideas_file)
            links = self._lines(self.links_file)
        gone = {d['forget'] for d in lines if d.get('forget')}
        ideas, seen = {}, set()
        for d in lines:
            if d.get('id') and d.get('text') and d['id'] not in gone and d['id'] not in ideas:
                ideas[d['id']] = d
                seen.add(norm(d['text']))
        kept = [ln for ln in links if ln.get('to') in ideas and ln.get('from') and all(x in ideas for x in ln['from'])]
        return {'ideas': list(ideas.values()), 'links': kept}

    def count(self) -> int:
        return len(self.graph()['ideas'])

    def relevant(self, text: str, session: str = '', limit: int = 24) -> list[dict]:
        """The ideas that bear on ``text``: those of the same session first, then those sharing the most words."""
        g = self.graph()
        want = words(text)
        scored = []
        for d in g['ideas']:
            own = d.get('session') == session and session
            overlap = len(want & words(d['text'] + ' ' + d.get('title', '')))
            if own or overlap:
                scored.append((1 if own else 0, overlap, d.get('ts', 0), d))
        scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        return [x[3] for x in scored[:limit]]

    # ---------------------------------------------------------------- writing
    @staticmethod
    def global_id(session: str, local: str) -> str:
        return 'i' + hashlib.sha1(f'{session}:{local}'.encode()).hexdigest()[:10]

    def add(self, data: dict, session: str, title: str = '') -> dict:
        """Keep the ideas and links of one ``record`` block. Ids are the tutor's own (``k1``…) within a session, or
        the global ids of ideas it was shown (``i…``). The same sentence is never kept twice."""
        if not isinstance(data, dict):
            return {'ideas': 0, 'links': 0}
        g = self.graph()
        by_text = {norm(d['text']): d['id'] for d in g['ideas']}
        known = {d['id'] for d in g['ideas']}
        now = time.time()
        local: dict[str, str] = {}
        ideas = []
        for raw in (data.get('ideas') or [])[:30]:
            if not isinstance(raw, dict) or not str(raw.get('text') or '').strip():
                continue
            text = str(raw['text']).strip()[:600]
            lid = str(raw.get('id') or '').strip()[:40] or hashlib.sha1(text.encode()).hexdigest()[:6]
            existing = by_text.get(norm(text))
            if existing:
                local[lid] = existing
                continue
            gid = lid if lid in known else self.global_id(session, lid)
            local[lid] = gid
            if gid in known:
                continue
            ideas.append({'id': gid, 'text': text, 'session': session, 'title': title[:120], 'ts': now})
            by_text[norm(text)] = gid
            known.add(gid)

        def resolve(x) -> str:
            x = str(x or '').strip()
            if x in local:
                return local[x]
            if x in known:
                return x
            gid = self.global_id(session, x)          # an idea of the same session, kept in an earlier turn
            return gid if gid in known else ''

        links = []
        for raw in (data.get('links') or [])[:30]:
            if not isinstance(raw, dict):
                continue
            src = [resolve(x) for x in (raw.get('from') or [])[:8]]
            to = resolve(raw.get('to'))
            if not to or not src or not all(src) or to in src:
                continue
            links.append({'from': src, 'to': to, 'why': str(raw.get('why') or '')[:300], 'session': session, 'ts': now})
        self._append(self.ideas_file, ideas)
        self._append(self.links_file, links)
        return {'ideas': len(ideas), 'links': len(links)}

    def forget(self, idea: str) -> bool:
        if not any(d['id'] == idea for d in self.graph()['ideas']):
            return False
        self._append(self.ideas_file, [{'forget': idea, 'ts': time.time()}])
        return True

    def edit(self, idea: str, text: str) -> dict:
        """A corrected sentence: the old idea is forgotten, the new one keeps its links (same id, new line)."""
        text = str(text or '').strip()[:600]
        if not text:
            raise ValueError('an idea needs a sentence')
        g = self.graph()
        old = next((d for d in g['ideas'] if d['id'] == idea), None)
        if old is None:
            raise KeyError('no such idea')
        new_id = 'i' + hashlib.sha1(f'{idea}:{text}:{time.time()}'.encode()).hexdigest()[:10]
        new = dict(old, id=new_id, text=text, ts=time.time())
        moved = [dict(ln, **{'from': [new_id if x == idea else x for x in ln['from']],
                             'to': new_id if ln['to'] == idea else ln['to']})
                 for ln in g['links'] if idea in ln['from'] or ln['to'] == idea]
        self._append(self.ideas_file, [new, {'forget': idea, 'ts': time.time()}])
        self._append(self.links_file, moved)
        return new
