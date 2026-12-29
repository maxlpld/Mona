"""0.31.9: notes, to-do, calendar and projects changed offline, merged into the server's record by record.

Three-way by id (``base`` = what both had at the last sync):

* changed on one side only → that side's version;
* changed on both → the newer one (``updated``); deleted on one side and changed on the other → the changed one;
* deleted on one side and unchanged on the other → deleted.

The stores and how their records sit in their file:

* ``projects`` — ``projects.json``: a list of projects;
* ``notes`` — ``organizer/notes.json``: ``{"notes": [ … ]}``;
* ``todo`` — ``organizer/todo.json``: ``{"lists": {id: …}, "tasks": {id: …}, "deleted": {id: time}}``;
* ``calendar`` — ``organizer/calendar.json``: ``{"calendars": {…}, "events": {…}, "deleted": {…}}``."""
from __future__ import annotations

import json
from pathlib import Path

COLLECTIONS = {'projects': ('items',), 'notes': ('items',), 'todo': ('lists', 'tasks'), 'calendar': ('calendars', 'events')}


def stamp(rec: dict | None) -> str:
    v = (rec or {}).get('updated', (rec or {}).get('created', ''))
    if isinstance(v, (int, float)):
        return f'{float(v):020.6f}'
    return str(v or '')


def newer(a: dict, b: dict) -> bool:
    """Is ``a`` newer than ``b`` (numbers and ISO dates both compare in time order)?"""
    sa, sb = (a or {}).get('updated', (a or {}).get('created')), (b or {}).get('updated', (b or {}).get('created'))
    try:
        return float(sa or 0) >= float(sb or 0)
    except (TypeError, ValueError):
        return str(sa or '') >= str(sb or '')


def merge3(base: dict, mine: dict, theirs: dict) -> tuple[dict, set]:
    """(merged {id: record}, ids deleted by the merge that the server still had)."""
    out = {}
    gone = set()
    for key in list(dict.fromkeys(list(theirs) + list(mine) + list(base))):
        b, m, t = base.get(key), mine.get(key), theirs.get(key)
        if m == t:
            if t is not None:
                out[key] = t
            continue
        if m == b:                      # only the server changed it (or deleted it)
            if t is not None:
                out[key] = t
            continue
        if t == b:                      # only this computer changed it (or deleted it)
            if m is not None:
                out[key] = m
            elif t is not None:
                gone.add(key)
            continue
        if m is None:                   # deleted here, changed there: kept
            out[key] = t
        elif t is None:                 # deleted there, changed here: back
            out[key] = m
        else:
            out[key] = m if newer(m, t) else t
    return out, gone


def read(path: Path, store: str) -> dict:
    """{collection: {id: record}} of one store's file (empty when it does not exist)."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf8'))
    except (OSError, ValueError):
        data = None
    out = {c: {} for c in COLLECTIONS[store]}
    if store == 'projects' and isinstance(data, list):
        out['items'] = {p['id']: p for p in data if isinstance(p, dict) and p.get('id')}
    elif store == 'notes' and isinstance(data, dict) and isinstance(data.get('notes'), list):
        out['items'] = {n['id']: n for n in data['notes'] if isinstance(n, dict) and n.get('id')}
    elif isinstance(data, dict):
        for c in COLLECTIONS[store]:
            if isinstance(data.get(c), dict):
                out[c] = {k: v for k, v in data[c].items() if isinstance(v, dict)}
    return out


def changed(base: dict, mine: dict) -> bool:
    return json.dumps(base, sort_keys=True) != json.dumps(mine, sort_keys=True)
