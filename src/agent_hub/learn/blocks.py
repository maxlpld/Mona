"""The blocks a tutor writes in a Purrsuit reply (0.28), Qt-free.

A reply is ordinary Markdown with a few blocks the web interface draws as widgets (learnblocks.js reads the same
format). Every block is ``<learn-KIND>…</learn-KIND>``; its body is JSON, except ``anim`` (Python for Manim):

* ``map``     ``{"goal", "nodes": [{"id", "title", "needs": [ids]}]}`` — the lesson map, a dependency tree
* ``step``    ``{"node", "done": [ids]}`` — the node being taught now, and the ones the learner has mastered
* ``quiz``    ``{"node", "question", "choices": [...], "answer": i, "why"}`` — graded on the page; without
              ``choices`` an open question, answered in a box and graded by the tutor
* ``predict`` ``{"node", "prompt"}`` — "what do you expect comes next?", answered in a box before the explanation
* ``plot``    interactive curves with sliders (see ``check_plot``)
* ``anim``    a Manim scene, rendered by the engine (``anim.py``)
* ``record``  ``{"ideas": [{"id", "text"}], "links": [{"from": [ids], "to": id, "why"}]}`` — what the learner has
              now established, kept in the knowledge record (``record.py``)
"""
from __future__ import annotations

import json
import re
import textwrap

KINDS = ('map', 'step', 'quiz', 'predict', 'plot', 'anim', 'record')
BLOCK = re.compile(r'<learn-(' + '|'.join(KINDS) + r')>[ \t]*(?:\r?\n)?([\s\S]*?)\s*</learn-\1>')
FENCE = re.compile(r'^```[a-zA-Z]*\s*\n([\s\S]*?)\n```$')
MAX_NODES = 30


def _unfence(body: str) -> str:
    m = FENCE.match(body.strip())
    return m.group(1) if m else body


def parse(text: str) -> list[dict]:
    """Every block of a reply, in order: ``{'kind', 'data' | 'code', 'error'?}``. A block whose JSON cannot be read
    is kept with its error, so the page can say so instead of losing it."""
    out = []
    for m in BLOCK.finditer(text or ''):
        kind, body = m.group(1), _unfence(m.group(2))
        if kind == 'anim':
            out.append({'kind': 'anim', 'code': textwrap.dedent(body).strip()})
            continue
        try:
            data = json.loads(body)
        except ValueError as exc:
            out.append({'kind': kind, 'data': None, 'error': f'not valid JSON ({exc.msg})'})
            continue
        if not isinstance(data, dict):
            out.append({'kind': kind, 'data': None, 'error': 'not a JSON object'})
            continue
        out.append({'kind': kind, 'data': data})
    return out


def latest_map(messages: list[dict]) -> dict | None:
    """The newest lesson map of a session (the tutor may write it again when the plan changes)."""
    for m in reversed(messages or []):
        if m.get('role') != 'assistant':
            continue
        for b in reversed(parse(m.get('content', ''))):
            if b['kind'] == 'map' and b.get('data') and isinstance(b['data'].get('nodes'), list):
                return clean_map(b['data'])
    return None


def clean_map(data: dict) -> dict:
    nodes, seen = [], set()
    for n in data.get('nodes') or []:
        if not isinstance(n, dict):
            continue
        nid = str(n.get('id') or '').strip()[:40]
        if not nid or nid in seen:
            continue
        seen.add(nid)
        nodes.append({'id': nid, 'title': str(n.get('title') or nid)[:160],
                      'needs': [str(x)[:40] for x in (n.get('needs') or []) if isinstance(x, (str, int))][:12]})
        if len(nodes) >= MAX_NODES:
            break
    return {'goal': str(data.get('goal') or '')[:300], 'nodes': nodes}


def progress(messages: list[dict]) -> dict:
    """Where a session stands, worked out from the transcript (never stored): the map, the node taught now, the
    nodes mastered (a quiz on it answered right, or the tutor said so), and the phase."""
    lesson = latest_map(messages)
    done, current, answered, right = set(), '', 0, 0
    for m in messages or []:
        learn = m.get('learn') if isinstance(m.get('learn'), dict) else None
        if m.get('role') == 'user' and learn:
            answered += 1
            if learn.get('correct') is True:
                right += 1
                if learn.get('node'):
                    done.add(str(learn['node']))
        if m.get('role') == 'assistant':
            for b in parse(m.get('content', '')):
                if b['kind'] == 'step' and b.get('data'):
                    current = str(b['data'].get('node') or current)
                    done.update(str(x) for x in (b['data'].get('done') or []) if isinstance(x, (str, int)))
    ids = [n['id'] for n in (lesson or {}).get('nodes', [])]
    done &= set(ids) if ids else done
    phase = 'probe' if lesson is None else ('done' if ids and set(ids) <= done else 'teach')
    return {'map': lesson, 'current': current, 'done': sorted(done), 'answered': answered, 'right': right,
            'phase': phase, 'total': len(ids)}


def strip_for_summary(text: str) -> str:
    """A reply without its blocks (for titles, excerpts and the context handed to a new session)."""
    return re.sub(r'\n{3,}', '\n\n', BLOCK.sub('', text or '')).strip()


# ---------------------------------------------------------------- interactive plots
PLOT_LIMITS = {'curves': 8, 'params': 8, 'expr': 400}


def check_plot(data: dict) -> list[str]:
    """What is wrong with a plot block (an empty list: it can be drawn). The page evaluates the formulas with its
    own small parser (no JavaScript is ever run from a reply); this only checks the shape."""
    errors = []
    curves = data.get('curves')
    if not isinstance(curves, list) or not curves:
        errors.append('a plot needs "curves": [{"y": "formula in x"}]')
        return errors
    for i, c in enumerate(curves[:PLOT_LIMITS['curves']]):
        if not isinstance(c, dict) or not (c.get('y') or (c.get('x') and c.get('y'))):
            errors.append(f'curve {i + 1} needs "y" (or "x" and "y" of t for a parametric curve)')
        for key in ('x', 'y'):
            if len(str(c.get(key) or '')) > PLOT_LIMITS['expr']:
                errors.append(f'curve {i + 1}: formula too long')
    for p in data.get('params') or []:
        if not isinstance(p, dict) or not re.match(r'^[A-Za-z_][A-Za-z0-9_]{0,15}$', str(p.get('name') or '')):
            errors.append('every parameter needs a short "name" (letters, digits, _)')
            continue
        try:
            lo, hi = float(p.get('min', 0)), float(p.get('max', 1))
        except (TypeError, ValueError):
            errors.append(f'parameter {p.get("name")}: min and max must be numbers')
            continue
        if not lo < hi:
            errors.append(f'parameter {p.get("name")}: min must be smaller than max')
    return errors
