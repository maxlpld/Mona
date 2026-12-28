"""The CAD page (0.25): parts and their recipes of features, kept on the computer where Mona runs.

A project is a folder ``<documents>/CAD/<Name>/`` with

* ``model.json`` — the model: variables and features (format ``mona-cad``, version 1). Every device rebuilds the
  geometry from it (``web/src/js/cad/kernel.js``), so it is all that syncs.
* ``preview.png`` — the picture of the start screen, written by the page after each build.
* ``build/`` — what the page reports after each build: ``status.json`` (each feature built or why not, the parts'
  sizes and volumes) and views of the part (``iso.png``, ``front.png``, ``top.png``, ``right.png``). Mona reads them to
  check what she made.
* ``sketches/`` — photos and drawings to build from; ``imports/`` — STEP and STL files used by import features;
  ``exports/`` — nothing by default (exports are saved where you choose).

0.26: a project can also be a *shape model* — ``model.scad``, a small program with sliders (free forms, colours,
imported meshes; ``web/src/js/scad``) — with ``params.json`` (the sliders the user moved). ``build_now`` builds both
kinds on this computer with Node.js: ``build/parts/*.stl``, the pictures and ``build/status.json``.

``README.md`` in the CAD folder explains the model to Mona; keep it in step with ``web/src/js/cad/model.js`` and
``kernel.js``.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

FORMAT = 'mona-cad'
VERSION = 1
MODEL = 'model.json'
SCRIPT = 'model.scad'
PARAMS = 'params.json'
FOLDERS = ('sketches', 'imports', 'build')
WRITABLE = ('sketches', 'imports', 'build', 'preview.png')
MAX_FILE = 5 * 1024 ** 3        # 0.31.4: 5 GB
GUIDE_VERSION = 3


class CadError(ValueError):
    pass


def kind_of(folder: Path) -> str:
    return 'script' if (Path(folder) / SCRIPT).is_file() else 'features' if (Path(folder) / MODEL).is_file() else ''


def root(documents_home: Path) -> Path:
    r = Path(documents_home) / 'CAD'
    r.mkdir(parents=True, exist_ok=True)
    guide = r / 'README.md'
    marker = f'<!-- mona-cad guide {GUIDE_VERSION} -->'
    try:
        current = guide.read_text(encoding='utf8') if guide.is_file() else ''
    except OSError:
        current = ''
    if marker not in current:
        guide.write_text(marker + '\n' + GUIDE, encoding='utf8')
    return r


def safe_name(name: str) -> str:
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name or '')).strip(' .')
    return base[:80] or 'Part'


def empty_model(title: str) -> dict:
    return {'format': FORMAT, 'version': VERSION, 'title': title, 'units': 'mm', 'variables': [], 'features': [],
            'rollback': None}


def validate(model) -> dict:
    """Light checks only: the page and the kernel report everything else per feature."""
    if not isinstance(model, dict):
        raise CadError('the model must be a JSON object')
    out = dict(model)
    out['format'] = FORMAT
    out.setdefault('version', VERSION)
    out.setdefault('units', 'mm')
    if not isinstance(out.get('variables', []), list):
        raise CadError('"variables" must be a list of {"name", "value"}')
    if not isinstance(out.get('features', []), list):
        raise CadError('"features" must be a list')
    out.setdefault('variables', [])
    out.setdefault('features', [])
    out.setdefault('rollback', None)
    ids = set()
    for f in out['features']:
        if not isinstance(f, dict) or not f.get('type'):
            raise CadError('each feature needs a "type"')
        if not f.get('id'):
            raise CadError(f'a feature of type {f.get("type")} has no "id"')
        if f['id'] in ids:
            raise CadError(f'two features have the id {f["id"]}')
        ids.add(f['id'])
    return out


def write_model(folder: Path, model: dict):
    data = json.dumps(validate(model), indent=1, ensure_ascii=False)
    target = folder / MODEL
    temp = folder / (MODEL + '.part')
    temp.write_text(data, encoding='utf8')
    temp.replace(target)


def read_model(folder: Path) -> dict:
    try:
        return json.loads((folder / MODEL).read_text(encoding='utf8'))
    except (OSError, ValueError) as exc:
        raise CadError(f'the model cannot be read: {exc}') from exc


def create(cad_root: Path, title: str, model: dict | None = None) -> Path:
    name = safe_name(title)
    folder = cad_root / name
    n = 2
    while folder.exists():
        folder = cad_root / f'{name} ({n})'
        n += 1
    folder.mkdir(parents=True)
    for sub in FOLDERS:
        (folder / sub).mkdir(exist_ok=True)
    m = dict(model) if model else empty_model(title or folder.name)
    m['title'] = m.get('title') or title or folder.name
    write_model(folder, m)
    return folder


def create_script(cad_root: Path, title: str, source: str) -> Path:
    name = safe_name(title)
    folder, n = cad_root / name, 2
    while folder.exists():
        folder, n = cad_root / f'{name} ({n})', n + 1
    folder.mkdir(parents=True)
    for sub in FOLDERS:
        (folder / sub).mkdir(exist_ok=True)
    write_script(folder, source, {})
    return folder


def write_script(folder: Path, source: str | None = None, values: dict | None = None):
    for name, text in ((SCRIPT, source), (PARAMS, None if values is None else json.dumps({'values': values}, ensure_ascii=False, indent=1))):
        if text is not None:
            temp = folder / (name + '.part')
            temp.write_text(text, encoding='utf8')
            temp.replace(folder / name)


def read_values(folder: Path) -> dict:
    try:
        v = json.loads((folder / PARAMS).read_text(encoding='utf8')).get('values')
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def stamp(folder: Path) -> float:
    """When the model changed last (its program, its sliders or its features)."""
    return max([(folder / n).stat().st_mtime for n in (MODEL, SCRIPT, PARAMS) if (folder / n).is_file()] or [0.0])


def versions_free(name: str) -> bool:
    return '/.versions/' not in '/' + name


def is_source(rel: str) -> bool:
    """What a version of a model keeps."""
    return rel in (MODEL, SCRIPT, PARAMS) or rel.endswith('.scad') or rel.startswith('imports/')


def build_key(folder: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    for p in sorted(folder.rglob('*')):
        rel = p.relative_to(folder).as_posix()
        if p.is_file() and is_source(rel) and not rel.startswith('.'):
            h.update(rel.encode() + b'\0' + (p.read_bytes() if p.stat().st_size < 5_000_000 else str(p.stat().st_mtime_ns).encode()))
    return h.hexdigest()[:16]


def read_status(folder: Path) -> dict:
    try:
        return json.loads((folder / 'build' / 'status.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {}


def node() -> str:
    return shutil.which('node') or shutil.which('nodejs') or ''


def build_now(folder: Path, timeout: float = 150) -> dict:
    """Build the model on this computer (Node.js); returns build/status.json. Nothing is done when it is up to date."""
    import os
    import subprocess
    folder = Path(folder)
    key = build_key(folder)
    status = read_status(folder)
    if status.get('key') == key:
        return status
    exe = node()
    if not exe:
        raise CadError('Node.js is not on the computer where Mona runs: open the model on a device, which builds it')
    cli = Path(__file__).resolve().parents[1] / 'web' / 'src' / 'js' / 'scad' / 'cli.js'
    if not cli.is_file():
        cli = Path(__file__).resolve().parents[1] / 'web' / 'dist' / 'js' / 'scad' / 'cli.js'
    env = {'PATH': os.environ.get('PATH', ''), 'MONA_BUILD_KEY': key, 'LANG': 'C.UTF-8'}
    if os.name == 'nt':
        env['SYSTEMROOT'] = os.environ.get('SYSTEMROOT', '')
    try:
        r = subprocess.run([exe, '--max-old-space-size=2048', str(cli), str(folder)], capture_output=True, text=True, timeout=timeout, env=env, cwd=str(folder))
    except subprocess.TimeoutExpired as exc:
        raise CadError('building took too long and was stopped') from exc
    except OSError as exc:
        raise CadError(f'Node.js did not start: {exc}') from exc
    status = read_status(folder)
    if status.get('key') != key:
        raise CadError('the model could not be built: ' + ((r.stderr or r.stdout).strip().splitlines() or ['no answer'])[-1][:300])
    return status


def entry(folder: Path) -> dict:
    if kind_of(folder) == 'script':
        status = read_status(folder)
        return {'project': folder.name, 'title': folder.name, 'kind': 'script', 'modified': stamp(folder), 'features': 0,
                'parts': len(status.get('parts') or []) if status else None, 'preview': (folder / 'preview.png').is_file(),
                'errors': 1 if status and not status.get('ok') else 0, 'colors': [p.get('color') for p in status.get('parts') or [] if p.get('color')]}
    model_file = folder / MODEL
    try:
        model = json.loads(model_file.read_text(encoding='utf8'))
    except (OSError, ValueError):
        model = {}
    status = {}
    try:
        status = json.loads((folder / 'build' / 'status.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        pass
    feats = model.get('features') or []
    return {'project': folder.name, 'title': model.get('title') or folder.name, 'kind': 'features', 'modified': model_file.stat().st_mtime,
            'features': len(feats), 'parts': len(status.get('parts') or []) if status else None,
            'preview': (folder / 'preview.png').is_file(), 'errors': sum(1 for f in status.get('features', []) if not f.get('ok'))
            if status else 0}


def projects(cad_root: Path) -> list[dict]:
    out = []
    for p in cad_root.iterdir():
        if p.is_dir() and not p.name.startswith('.') and kind_of(p):
            out.append(entry(p))
    out.sort(key=lambda e: -e['modified'])
    return out


def trash(cad_root: Path, folder: Path):
    bin_ = cad_root / '.trash'
    bin_.mkdir(exist_ok=True)
    shutil.move(str(folder), str(bin_ / (time.strftime('%Y%m%d-%H%M%S ') + folder.name)))


# The guide for Mona (README.md of the CAD folder). Written for an AI that edits model.json directly.
GUIDE = r'''# Models — two kinds of project

Each folder here is one model. Pick the kind that suits what the user wants:

* **A shape model — `model.scad`**: a small program. For figures, toys, organic or decorative things, several colours,
  text, patterns, anything with many sliders, and for changing an imported mesh (.stl, .3mf, .obj).
* **An exact part — `model.json`**: a list of CAD features (sketches, extrude, holes, fillets). For mechanical parts,
  STEP files and anything that will be machined or needs exact edges.

With the `mona-desk` tools: `model_create` makes the project, shows it beside the chat and builds it; after editing a
file by hand, call `model_build` — it answers with the errors or the size, the parts and pictures of the result. **Always
look at the pictures** and correct what is wrong before you answer.

## Shape models (`model.scad`)

The language is the well-known one of .scad files: `cube sphere cylinder polyhedron square circle polygon text`,
`translate rotate scale mirror resize multmatrix color hull minkowski offset union difference intersection linear_extrude
rotate_extrude projection import`, modules, functions, `for`, `if`, `let`, list comprehensions, `$fn $fa $fs`,
`children()`, the modifiers `* ! % #`, `include`/`use` of other .scad files in the folder. No external libraries.

```scad
/* [Size] */
// Total height of the penguin (mm)
height = 60; // [30:120]
// Body plumpness (width factor)
plumpness = 1.0; // [0.7:0.05:1.4]
/* [Hat] */
// Wear a hat
hat = true;
// Style of the hat
style = "santa"; // [santa:Santa, cap:Cap]
/* [Hidden] */
$fn = 64;

color("#1c1c1e") scale([plumpness, plumpness, 1]) sphere(20);
```

* **Every number the user may want to play with is a parameter at the top**, before the first module: the comment above is
  its label, `// [min:max]` or `// [min:step:max]` its slider, `// [a:Label, b:Label]` its choices, `/* [Group] */` its
  heading. They become live sliders beside the chat. Aim for 4 to 12 good ones; keep them independent, and keep the
  model right over their whole range.
* What the user moved is in `params.json` (`{"values": {"height": 80}}`); it wins over the value in the file. Do not
  reset it unless asked; to change a default the user has not touched, edit `model.scad`.
* **Colours**: `color("…")`. Each colour becomes its own part for a multi-colour print; where colours overlap, the later
  one wins. Use few colours, and those of the loaded filaments when the user will print it (`printers_list`).
* **Made to be printed**: millimetres, Z up, the flat side on Z = 0 (cut the bottom flat if needed), walls ≥ 1.2 mm,
  details ≥ 0.8 mm, overhangs under about 50° or say that supports are needed, no floating bits, solids that overlap a
  little instead of just touching. `$fn` 48–96 is smooth enough.
* **An imported mesh** is in `imports/`: `import("imports/part.stl");` — then move, scale, cut or add to it like any shape.

# Mona CAD — how an exact part is described

Such a project is open on Mona's CAD page. The part is described by **`model.json`**: variables
and a list of features, built in order (like a history tree). Every device rebuilds the 3D geometry from this file,
so to change the part you **edit `model.json`** — nothing else. Keep it valid JSON. Lengths are millimetres, angles
degrees. Z is up; the front view looks along +Y.

```json
{
  "format": "mona-cad", "version": 1, "title": "Tip holder", "units": "mm",
  "variables": [{"name": "wall", "value": "3"}, {"name": "w", "value": "40"}],
  "features": [ ... ],
  "rollback": null
}
```

* **Values** are numbers or formulas (strings) using the variables: `"w / 2 + wall"`, `"2 * pi * r"`, `"3 mm"`,
  `"1 in"`, `"sqrt(2) * a"`, `min max abs round sqrt sin cos tan asin acos atan atan2` (degrees). Use variables for the
  sizes the user may want to change.
* **Every feature** has a unique short `"id"` (`"s1"`, `"f2"` …), a `"type"`, and may have `"name"` (shown in the
  list) and `"suppressed": true`. Never reuse or renumber ids of existing features: other features refer to them.
* **Parts (bodies).** Features that make solids take `"operation"`: `"new"` (a new part), `"add"`, `"cut"` (remove
  material), `"intersect"`; default `"add"` (`"new"` when there is no part yet; `"cut"` for holes). `"body"` names
  the part to change (default: the last part made or changed); with `"new"` it is the new part's name (default
  `"Part 1"`, `"Part 2"` …).
* `"rollback": n` builds only the first n features (the user's rollback bar); leave it `null`.

## Sketches

```json
{"id": "s1", "type": "sketch", "name": "Base", "plane": "XY", "offset": 0,
 "entities": [
   {"id": "r1", "type": "rect", "corner": [0, 0], "size": ["w", 25], "radius": 2},
   {"id": "c1", "type": "circle", "center": [10, 12.5], "radius": 1.7},
   {"id": "p1", "type": "point", "at": [30, 12.5]}
 ],
 "constraints": []}
```

* `"plane"`: `"XY"` (top, sketch x = X, y = Y, normal +Z), `"XZ"` (front: x = X, y = Z, normal −Y), `"YZ"` (right:
  x = Y, y = Z, normal +X); `"offset"` moves it along its normal. A flat face of a part:
  `{"face": {"near": [x, y, z]}}` (a point on that face; origin = that point, normal = out of the material, x along
  X when possible). Any plane: `{"origin": [x, y, z], "normal": "Z" | [x, y, z], "xDir": [x, y, z]}`.
* Entities (2D, in the sketch's coordinates; `"construction": true` = helper geometry, not part of regions):
  `point {at}`, `line {from, to}`, `circle {center, radius}`, `arc {center, radius, start, end}` (degrees, counter-
  clockwise from start to end), `rect {corner | center, size: [w, h], radius?}`, `polygon {points: [[x, y] …]}`
  (closed), `slot {from, to, width}`, `regular {center, radius, sides, angle?}` (radius to the corners),
  `spline {points, closed?}`.
* **Regions**: circles, rectangles, polygons, slots, closed splines, and chains of lines/arcs whose ends meet
  exactly. A region inside another becomes a hole of it. Regions are numbered largest first (0, 1 …).
* `"constraints"` are for the user's sketch editing (coincident, horizontal, vertical, parallel, perpendicular,
  equal, tangent, concentric, onLine, onCircle, midpoint, fix, symmetric, and dimensions distance, length, radius,
  diameter, angle, width, height with a `"value"`). You do not need them: give exact coordinates (formulas welcome).
  When you change geometry that has constraints, keep them true or remove the ones you break; the page re-solves
  them on every build. References: `"l1"`, `"l1.from"`, `"l1.to"`, `"l1.mid"`, `"c1.center"`, `"a1.start"`,
  `"a1.end"`, `"r1.corner"`, `"r1.center"`, `"r1.c0"`…`"r1.c3"`, `"r1.bottom"`/`"right"`/`"top"`/`"left"`,
  `"origin"`. Example: `{"type": "distance", "a": "origin", "b": "c1.center", "axis": "x", "value": "w/4"}`.

## Solid features

| type | keys |
|---|---|
| `extrude` | `sketch`, `profiles` (`"all"` or region numbers), `distance`, `direction` (`"normal"`, `"reverse"`, `"symmetric"`), `extent: "through"` (through everything), `operation`, `body` |
| `revolve` | `sketch`, `profiles`, `axis` (a line id of the sketch, or `"x"` / `"y"`; default the first construction line, else `"y"`), `angle` (360), `operation`, `body` |
| `hole` | `sketch` (drilled at its point entities, else at its circles' centres; or `points: [ids]`), `diameter` or `size` (`"M3"` …`"M12"`) with `fit` (`"clearance"` default, `"close"`, `"loose"`, `"tap"` = tap drill), `depth` or `through: true`, `counterbore: {diameter, depth}`, `countersink: {diameter, angle}`, `tip: "flat"`, `direction` (`"normal"` or `"reverse"`; default: towards the part) |
| `box` | `size: [x, y, z]`, `position` (min corner, or centre with `centered: true`, `"xy"` = centred in x and y only) |
| `cylinder` | `radius`, `height`, `position` (centre of the base), `axis` (`"Z"`, `"X"`, `"Y"`, `"-Z"` or a vector), `centered` |
| `sphere` | `radius`, `position` |
| `fillet` | `radius`, `edges` (a selection, below), `body` |
| `chamfer` | `distance`, `edges`, `body` |
| `shell` | `thickness` (walls, inwards), `faces` (the faces removed, open; default the top), `body` |
| `linear_pattern` | `features: [ids]` (extrude, revolve, hole, box, cylinder, sphere, loft, and patterns or mirrors of them), `direction`, `count`, `spacing`, `direction2`, `count2`, `spacing2` |
| `circular_pattern` | `features`, `axis`, `origin`, `count`, `angle` (360 = evenly around) |
| `mirror` | `plane` (`"YZ"`, `"XZ"`, `"XY"` or `{origin, normal}`), `features: [ids]` (or none: the whole part, joined with its mirror) |
| `transform` | `body`, `translate: [x, y, z]`, `rotate: {axis, angle, origin}` |
| `boolean` | `operation` (`"add"`, `"cut"`, `"intersect"`), `body` (kept), `tools: [part names]`, `keep` (false) |
| `loft` | `sketches: [ids]` (the first region of each, on different planes), `ruled`, `operation`, `body` |
| `import` | `file: "imports/name.step"` (or `.stl`), `position`, `operation` (`"new"`) |

**Selections** of edges and faces (fillet, chamfer, shell) — an object whose conditions must all hold, a list of
them (any), or `"all"`:
`{"direction": "Z"}` (straight edges along Z; for faces: flat faces whose normal is ±Z) · `{"facing": "+Z"}` (faces
looking up) · `{"side": "+Z"}` (lying on the top of the part's bounding box; `"-X"` … likewise) ·
`{"at": {"z": 10}}` (lying at that coordinate) · `{"type": "line" | "circle" | "plane" | "cylinder"}` ·
`{"radius": 1.7}` (circular edges, or faces with such edges) · `{"length": 20}` ·
`{"within": {"min": [x, y, z], "max": [x, y, z]}}` · `{"near": [x, y, z], "tolerance": 0.5}` (the one element closest
to that point) · `{"any": [ … ]}` · `{"not": { … }}`. Example — round the vertical outer edges:
`{"type": "fillet", "id": "f5", "radius": 2, "edges": {"direction": "Z", "not": {"radius": 1.7}}}`. Prefer
descriptive selections over `near`: they survive changes of size.

## Checking your work

With the `mona-desk` tools, call `model_build`: it builds the part at once and shows you the result. Without them: after
you save `model.json`, the CAD page (when open) rebuilds the part within a few seconds and writes
`build/status.json` (every feature: `ok`, or `error` with the reason; the parts with their size and volume) and
pictures `build/iso.png`, `build/front.png`, `build/top.png`, `build/right.png`. Wait about 5 s, then read them to
check the result, and fix what failed. When `status.json` is older than your change, the page is not open: say so
and stop there (the user will see the result when they open it).

## Building from a sketch or a photo

Files in `sketches/` are drawings the user gave (photos of hand sketches, scans, screenshots). Read the picture,
identify the views (front, top, side), the dimensions written on it and the features (holes, slots, fillets,
chamfers, threads). Put the main dimensions in variables. Build with sketches + extrude/revolve, then holes, then
fillets and chamfers last. When a dimension is missing or unreadable, choose a sensible value, put it in a variable
with a clear name, and list these guesses in your reply so the user can correct them. Then check `build/` as above
and compare the views with the drawing.

## Good practice

* Keep features small and named ("Base plate", "M3 mounting holes", "Edge fillets"); fillets and chamfers last.
* Use the user's names and sizes; don't change features the user did not ask about.
* Keep the reply short: what you built or changed, the variables to tweak, and any guesses.
'''
