"""Purrsuit in the engine (0.28): sessions are Mona chats in ``learn`` mode, so they have the model and effort you
choose, the agents, research sources, approvals, sync on every device — everything a chat has. This adds:

* the tutor's instructions in every turn of such a chat (``instructions``), with what the learner already knows;
* after each reply (``reply_done``): the ``record`` blocks go into the knowledge record, the ``anim`` blocks are
  rendered, and a scene that fails is sent back to the tutor to correct (twice at most);
* starting a session: from a subject, from a chat you were working in ("Learn this"), or to practise one.
"""
from __future__ import annotations

from pathlib import Path

from . import blocks, tutor
from .anim import Animator
from .record import Record

FIX_ROUNDS = 2
EXCERPT_CHARS = 14_000


class Purrsuit:
    def __init__(self, engine):
        self.engine = engine
        self.record = Record(Path(engine.root))
        self.anim = Animator(Path(engine.root), engine.events.publish, lambda: engine.conf)
        self.fixes: dict[str, int] = {}               # chat → corrections asked since the learner's last message
        # 0.33.1: Manim is no longer downloaded when the engine starts (nothing leaves by itself): it is installed the
        # first time an animation is asked for (Animator._render), or from Settings › Purrsuit

    # ---------------------------------------------------------------- sessions
    @staticmethod
    def is_session(chat: dict | None) -> bool:
        return bool(chat) and chat.get('mode') == 'learn'

    def sessions(self) -> list[dict]:
        out = []
        for c in self.engine.store.chats(archived=None):
            if not self.is_session(c):
                continue
            p = blocks.progress(c.get('messages') or [])
            learn = c.get('learn') if isinstance(c.get('learn'), dict) else {}
            out.append({'id': c['id'], 'title': c.get('title', ''), 'updated': c.get('updated', 0),
                        'created': c.get('created', 0), 'archived': bool(c.get('archived')), 'pinned': bool(c.get('pinned')),
                        'goal': (p['map'] or {}).get('goal', ''), 'total': p['total'], 'done': len(p['done']),
                        'phase': 'practice' if learn.get('phase') == 'practice' else p['phase'],
                        'answered': p['answered'], 'right': p['right'], 'from': learn.get('from', ''), 'of': learn.get('of', '')})
        return out

    def overview(self) -> dict:
        return {'sessions': self.sessions(), 'ideas': self.record.count(), 'manim': self.anim.status()}

    def _new(self, title: str, learn: dict, body: dict) -> dict:
        store = self.engine.store
        conf = self.engine.conf
        chat = store.new_chat(project='', backend=str(body.get('backend') or conf.get('default_backend') or ''),
                              title=title[:120])
        store.set_meta(chat['id'], mode='learn', learn=learn)
        for k in ('model', 'effort'):
            if body.get(k) is not None:
                store.set_meta(chat['id'], **{k: str(body[k])})
        return store.get_chat(chat['id'])

    def start(self, body: dict) -> dict:
        """A new session: ``{topic}``, ``{from: chat, upto?, focus?}`` (Learn this) or ``{practice: session}``."""
        body = dict(body or {})
        store = self.engine.store
        if body.get('practice'):
            src = store.get_chat(str(body['practice']))
            if not self.is_session(src):
                raise KeyError('no such session')
            ideas = [d for d in self.record.graph()['ideas'] if d.get('session') == src['id']][:40]
            for k in ('model', 'effort', 'backend'):
                body.setdefault(k, src.get(k) or None)
            chat = self._new('Practice: ' + (src.get('title') or 'session'), {'phase': 'practice', 'of': src['id']}, body)
            shown, prompt = tutor.practice_prompt(src.get('title') or 'session', ideas)
        elif body.get('from'):
            src = store.get_chat(str(body['from']))
            if src is None:
                raise KeyError('no such chat')
            msgs = [m for m in src.get('messages') or [] if m.get('role') in ('user', 'assistant') and m.get('kind') not in ('tool_result', 'host_result')]
            upto = body.get('upto')
            if isinstance(upto, int) and 0 <= upto < len(src.get('messages') or []):
                cut = src['messages'][upto]
                msgs = msgs[:next((i + 1 for i, m in enumerate(msgs) if m is cut), len(msgs))]
            excerpt, total = [], 0
            for m in reversed(msgs):
                text = blocks.strip_for_summary(m.get('display') if m['role'] == 'user' and m.get('display') else m.get('content', ''))
                piece = ('Me: ' if m['role'] == 'user' else 'Mona: ') + text
                if total + len(piece) > EXCERPT_CHARS:
                    piece = piece[:max(0, EXCERPT_CHARS - total)]
                excerpt.insert(0, piece)
                total += len(piece)
                if total >= EXCERPT_CHARS:
                    break
            for k in ('model', 'effort', 'backend'):
                body.setdefault(k, src.get(k) or None)
            focus = str(body.get('focus') or '').strip()[:300]
            chat = self._new('Learn: ' + (focus or src.get('title') or 'this subject'), {'from': src['id']}, body)
            links = dict(src.get('links') or {})
            links.setdefault('learn', [])
            if isinstance(links['learn'], list):
                links['learn'] = (links['learn'] + [chat['id']])[-20:]
            store.set_meta(src['id'], links=links)
            store.set_meta(chat['id'], links={'from': src['id']})
            shown, prompt = tutor.from_chat_prompt(src.get('title') or 'that chat', '\n\n'.join(excerpt) or '(empty)', focus)
        else:
            topic = str(body.get('topic') or '').strip()
            if not topic:
                raise ValueError('say what you want to learn')
            chat = self._new(topic[:80], {}, body)
            shown, prompt = topic, 'I want to learn: ' + topic
        self.engine.chats_changed(chat['id'])
        run = self.engine.run_for(chat['id'])
        run.send(prompt, chat.get('backend', ''), meta={'display': shown})
        return self.engine.store.get_chat(chat['id'])

    # ---------------------------------------------------------------- every turn
    def instructions(self, chat: dict) -> str:
        last = next((m.get('display') or m.get('content', '') for m in reversed(chat.get('messages') or []) if m.get('role') == 'user'), '')
        known = self.record.relevant((chat.get('title') or '') + ' ' + last[:2000], session=chat.get('id', ''))
        return '\n\n' + tutor.instructions(chat, known, self.anim.status())

    def reply_done(self, run, text: str, key: str):
        """After a tutor's reply: keep the record, render the animations, send a failed scene back to be fixed."""
        chat = self.engine.store.get_chat(run.chat_id) or {}
        if not self.is_session(chat):
            return
        found = blocks.parse(text)
        kept = {'ideas': 0, 'links': 0}
        for b in found:
            if b['kind'] == 'record' and b.get('data'):
                r = self.record.add(b['data'], chat['id'], chat.get('title', ''))
                kept = {k: kept[k] + r[k] for k in kept}
        if kept['ideas'] or kept['links']:
            self.engine.events.publish('learn.record', chat=chat['id'], **kept)
        last_user = next((m for m in reversed(chat.get('messages') or []) if m.get('role') == 'user'), {})
        if last_user.get('kind') != 'learn_fix':
            self.fixes[chat['id']] = 0
        for b in found:
            if b['kind'] != 'anim':
                continue

            def done(st, cid=chat['id'], k=key):
                if st.get('state') == 'failed' and st.get('error'):
                    self.engine.loop.call_soon(self._fix, cid, st['error'], k)
            self.anim.request(b['code'], str(self.engine.conf.get('manim_quality') or 'medium'), done)

    def _fix(self, chat_id: str, error: str, key: str):
        if 'not installed' in error:
            return                                       # nothing the tutor can correct
        if self.fixes.get(chat_id, 0) >= FIX_ROUNDS:
            return
        run = self.engine.runs.get(chat_id)
        if run is None or run.busy or run.state == 'queued':
            return
        self.fixes[chat_id] = self.fixes.get(chat_id, 0) + 1
        run.send(tutor.anim_fix_prompt(error), key or (self.engine.store.get_chat(chat_id) or {}).get('backend', ''),
                 kind='learn_fix')
