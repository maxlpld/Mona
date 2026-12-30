"""Mona's tools for the desk beside a chat (0.26): 3D models, live apps, the terminal, the board, 3D printers — an MCP
server over stdio (``mona-desk``) that passes each call to the running engine. Every rule (what is allowed, what waits
for the user's yes) is in the engine: ``agent_hub.engine.desk``.

    python -m agent_hub.desk_tools --mcp --chat <chat id>
"""
from __future__ import annotations

import json
import sys

SERVER = 'mona-desk'
_P = {'type': 'string', 'description': 'Name of the printer (not needed when there is only one)'}
_M = {'type': 'string', 'description': 'Name of the model (default: the one in front beside the chat)'}
_A = {'type': 'string', 'description': 'Name of the sky picture (default: the one beside the chat, else the last one changed)'}
_I = {'type': 'string', 'description': 'Id or name of the picture (default: the one beside the chat, else the last one changed)'}


def _tool(name, description, props=None, required=()):
    return {'name': name, 'description': description, 'inputSchema': {'type': 'object', 'properties': props or {}, 'required': list(required)}}


TOOLS = [
    _tool('model_create', 'Make a 3D model, show it live beside the chat with sliders for its parameters, build it and return its size and pictures. Give one of: "source" '
          '(a .scad program: figures, colours, text, anything with sliders), "features" (a model.json for exact mechanical parts) or "file" (path of a .stl, .3mf, .obj, .scad or .step to work on). '
          'Read the README.md of the CAD folder before the first one.',
          {'title': {'type': 'string'}, 'source': {'type': 'string'}, 'features': {'type': 'object'}, 'file': {'type': 'string'}}, ['title']),
    _tool('model_build', 'Build a model after you edited its file: returns the errors, or the size, the parts and pictures of the result. Look at the pictures.', {'project': _M}),
    _tool('model_state', 'What a model looks like now: its sliders with their values, what the user changed, its file, and a picture.', {'project': _M}),
    _tool('models_list', 'The user\'s 3D models, latest first.'),
    _tool('app_show', 'Show a small web app you wrote (a folder with an index.html) live beside the chat, and return what went wrong in it. Each finished change becomes a version the user can go back to.',
          {'path': {'type': 'string', 'description': 'The folder, or its .html file'}, 'title': {'type': 'string'}}, ['path']),
    _tool('app_check', 'Reload the app beside the chat and return its errors and its saved state.', {'app': {'type': 'string'}}),
    _tool('app_state', 'Read the saved state (mona.state) of the app beside the chat, or replace it with "set": the page changes at once, for example to play a move.',
          {'app': {'type': 'string'}, 'set': {'type': 'object'}}),
    _tool('terminal_read', 'What a terminal beside the chat shows: the commands the user ran and their output. Several can be open (e.g. one on this computer, one connected with ssh to another): '
          'their names are user@computer; give terminal to read one (default: the one in front).', {'lines': {'type': 'integer', 'default': 200}, 'terminal': {'type': 'string', 'description': 'its name (user@computer) or id'}}),
    _tool('terminal_run', 'Type a command in a terminal beside the chat and return its output (opens one when there is none). It runs on the computer that terminal is on — over ssh, the other computer. The user is asked first.',
          {'command': {'type': 'string'}, 'wait': {'type': 'number', 'description': 'seconds to wait for the output (default 20, at most 110)'}, 'terminal': {'type': 'string', 'description': 'its name (user@computer) or id; default: the one in front'}}, ['command']),
    _tool('board_read', 'The picture of the board the user drew or wrote on, beside the chat.', {'board': {'type': 'string'}}),
    _tool('board_draw', 'Draw or write on the board beside the chat (opens a new one when none is open). It appears live, as strokes the user can move, recolour and erase. Give "svg": path, line, polyline, polygon, '
          'rect, circle, ellipse, text and g with transforms; marker-end makes an arrow; colours auto (ink), red, orange, green, blue, violet, paper or any #rrggbb; fill="none" for line drawings, fill="paper" hides '
          'what is behind. Text may hold $formulas$. About 600 units are the width of the screen, text is easy to read from font-size 18. By default it goes in the free space below what is there; to '
          'write next to or over something, call board_read first and use its coordinates with "exact". Returns a picture of the board: look at it and correct what is wrong.',
          {'svg': {'type': 'string', 'description': 'the drawing, for example <path d="M0 0 Q50 80 100 0" stroke="blue" fill="none" stroke-width="3"/><text x="0" y="60" font-size="20">Hello</text>'},
           'x': {'type': 'number', 'description': 'left edge on the board'}, 'y': {'type': 'number', 'description': 'top edge on the board'}, 'width': {'type': 'number', 'description': 'make the drawing this wide'},
           'exact': {'type': 'boolean', 'description': 'the numbers in the SVG are places on the board, as in board_read'},
           'erase': {'type': 'string', 'description': 'first take away an earlier drawing of yours (its id), "mine" (all of yours) or "all" (everything: only when the user asks)'},
           'board': {'type': 'string', 'description': 'name of the board (default: the one beside the chat)'}, 'new': {'type': 'string', 'description': 'start a new board with this name'}}),
    _tool('printers_list', 'The user\'s 3D printers: state, progress, temperatures and loaded filaments.'),
    _tool('printer_camera', 'A picture from a printer\'s camera, now.', {'printer': _P}),
    _tool('printer_control', 'Act on a printer. Stopping asks the user first.', {'printer': _P, 'action': {'type': 'string', 'enum': ['light_on', 'light_off', 'pause', 'resume', 'stop', 'speed']},
                                                                                'value': {'type': 'integer', 'description': 'for speed: 1 silent, 2 standard, 3 sport, 4 ludicrous'}}, ['action']),
    _tool('slice', 'Slice a model for a printer with the filaments loaded in it: returns the time, the weight, which filament each colour gets, and warnings.',
          {'project': _M, 'printer': _P, 'quality': {'type': 'string', 'enum': ['extra-fine', 'fine', 'optimal', 'standard', 'draft', 'extra-draft']}, 'infill': {'type': 'integer', 'minimum': 0, 'maximum': 100},
           'supports': {'type': 'boolean'}, 'brim': {'type': 'boolean'}, 'walls': {'type': 'integer'}, 'copies': {'type': 'integer'}, 'material': {'type': 'string', 'description': 'PLA, PETG …'},
           'plate': {'type': 'string', 'enum': ['textured', 'smooth', 'cool', 'engineering']}, 'orient': {'type': 'boolean', 'description': 'let the slicer turn it for the best print'},
           'slots': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'the filament slot for each colour, in the order of the parts (default: the closest colours)'}}),
    _tool('images_list', 'The pictures opened in the picture editor (figures of LaTeX documents, pictures of slides and posters, photos from chats), latest first.'),
    _tool('image_look', 'A picture of the picture editor as it is now: its size, layers and shapes (with their data-id), the picture, and — when the user sketched on it what they want — '
          'a second picture with their sketch over a pale copy, and the strokes. Give "region" [x0, y0, x1, y1] in pixels to see that part at full size.',
          {'image': _I, 'region': {'type': 'array', 'items': {'type': 'number'}}}),
    _tool('image_edit', 'Change a picture of the picture editor (one change the user can undo; written back into its file at once: the LaTeX PDF, the slide or the poster updates). '
          '"steps" is a list, applied in order, coordinates in pixels of the picture, (0,0) top left: '
          '{op: "draw", svg, layer?} clean vector shapes and text (path, line, rect, circle, ellipse, polygon, polyline, text, g; marker-end for arrows; any colours, stroke-width, font-size), '
          'on a vector layer (default a layer “Mona”, made if needed); '
          '{op: "hide_sketch"} hides the user\'s sketches (do it once you did properly what they sketched); {op: "clear_sketch"} empties them; '
          '{op: "remove", ids: [data-id…]} removes shapes; '
          '{op: "heal", box: [x0,y0,x1,y1] | polygon: [[x,y],…] | ellipse: [x0,y0,x1,y1], layer?} fills the region from what is around it, so something disappears; '
          '{op: "fill", box|polygon|ellipse, color}; {op: "erase", box|polygon|ellipse} makes it transparent; '
          '{op: "adjust", brightness -1..1, contrast -1..1, saturation 0..3 (1 = unchanged), hue -180..180, gamma, exposure, temperature -1..1, tint -1..1, sepia 0..1, grayscale, invert, threshold 0..1, posterize 2..32, auto (levels), and box|polygon|ellipse to limit it}; '
          '{op: "filter", name: blur|sharpen|denoise|edges|emboss|pixelate|noise|vignette, radius, box|polygon?}; '
          '{op: "crop", box}; {op: "rotate", angle: 90|180|270}; {op: "flip", axis: "h"|"v"}; {op: "resize", width?, height?}; '
          '{op: "place", file, x, y, width?, height?, name?} a picture you made (a PNG with transparency, e.g. with Python) on a new layer; {op: "replace", file, layer?} the pixels of a layer by a picture you made; '
          '{op: "new_layer", kind: raster|vector, name, fill?}; {op: "layer", layer, name?, visible?, opacity?, blend?, delete?, to: top|bottom}. '
          '"undo": true takes back the last change. Returns the picture as it is after the change: look at it and correct.',
          {'image': _I, 'steps': {'type': 'array', 'items': {'type': 'object'}}, 'undo': {'type': 'boolean'}}),
    _tool('image_commands', 'Every command of the picture editor open beside the chat (all the tools of its menus: Edit, Select, Image, Layer, Colours, Filters, '
          'Shapes, Path, Text, View), with their parameters. "search" narrows the list.', {'search': {'type': 'string'}}),
    _tool('image_run', 'Run commands of the picture editor (as the user would from its menus; one change each, the user can undo it). '
          '"command" (an id from image_commands) and "params"; or "commands": [{command, params}, …] in a row. Common params: '
          '"select": {box|polygon|ellipse} (pixels) to act on a region, "layer" (name or id) to act on that layer, "shapes": [data-id…] for shape commands. '
          'Returns the picture afterwards.',
          {'image': _I, 'command': {'type': 'string'}, 'params': {'type': 'object'}, 'commands': {'type': 'array', 'items': {'type': 'object'}}}),
    _tool('image_open', 'Open a picture file (PNG, JPEG, WebP, GIF, BMP, TIFF, SVG, a one-page PDF figure) in the picture editor beside the chat; its edits are written back into that file.',
          {'file': {'type': 'string', 'description': 'full path of the file'}, 'title': {'type': 'string'}}, ['file']),
    _tool('astro_list', 'The user\'s sky pictures in Astrophoto (stacked TIFF, FITS …), latest first, with the editing steps that are on.'),
    _tool('astro_look', 'A sky picture as it looks now with its settings: the settings of each step, numbers of the result (sky level and colour, noise, clipping) and the picture. '
          'Give "region" [x0, y0, x1, y1] (fractions of the picture) to see that part at full size, 1:1.',
          {'picture': _A, 'region': {'type': 'array', 'items': {'type': 'number'}, 'description': 'e.g. [0.4, 0.4, 0.6, 0.6] for the centre'}}),
    _tool('astro_edit', 'Change the settings of a sky picture (never the picture itself; the user can undo) and get the result back to look at. '
          '"change" holds only what moves, per step: frame {rotate 0|90|180|270, flip_h, flip_v, crop [x0,y0,x1,y1] fractions}; '
          'background {on, degree 1-4, samples 8-48, tolerance 0.3-3, strength 0-1} (sky gradient removal, before the stretch); '
          'calibrate {on, neutral, white "stars"|"average"|"none", strength} (grey sky, white balance); '
          'stretch {on, mode "auto"|"asinh", target 0.05-0.5 (sky brightness after the stretch), shadows -6..0, linked, factor 1-1000 (asinh), black 0-0.5}; '
          'starless {on, method "auto"|"builtin"|"program", size 1-10 px (star radius), sensitivity 0-1} (takes the stars out after the stretch and keeps them aside: '
          'noise, stars, sharpen, detail, colour and curves then work on the nebula alone; "program" is the star-removal program of this computer, "auto" uses it when there is one); '
          'noise {on, strength 0-1, colour 0-1}; stars {on, amount 0-1, size 1-6 px}; sharpen {on, amount 0-3, radius 0.5-12 px}; '
          'detail {on, l1 … l5 0-5 (gain of the detail of 1, 2, 4, 8, 16 px; 1 = unchanged; planets: about 1.8, 1.5, 1.2, 1, 1), noise 0-1 (in the finest layer)}; '
          'colour {on, saturation 0-3 (1 = unchanged), vibrance -1..1, hue -180..180, temperature -1..1, tint -1..1, green 0-1 (green cast removal)}; '
          'curves {on, black 0-0.6, white 0.4-1, brightness -1..1, contrast -1..1, shadows -1..1, highlights -1..1, points {all|r|g|b: [[x,y],…]}}; '
          'recombine {on, brightness 0-2, reduce 0-1 (smaller stars), saturation 0-3, blend "screen"|"add", show "all"|"stars"} (puts the stars set aside by starless back, last). '
          'The usual way for a nebula: starless on, then denoise, sharpen and colour the nebula, look, then recombine on. '
          '"start": "auto" first sets a good starting point (gradient, calibration, stretch, noise, colour), "none" turns every step off. "undo": true undoes the last change.',
          {'picture': _A, 'change': {'type': 'object'}, 'start': {'type': 'string', 'enum': ['auto', 'none']}, 'undo': {'type': 'boolean'}}),
    _tool('astro_import', 'Bring a picture file (TIFF, FITS, PNG, JPEG) into Astrophoto and show it beside the chat.',
          {'file': {'type': 'string', 'description': 'full path of the file'}, 'title': {'type': 'string'}}, ['file']),
    _tool('astro_stack', 'Stack a video of a planet, the Moon or the Sun (SER, AVI, MP4 …, tracked or not: the planet may cross the frame) into one sharp picture, '
          'added to Astrophoto and shown beside the chat. A folder: each video on its own (or "together"). Takes a few minutes; returns what was found and the picture.',
          {'path': {'type': 'string', 'description': 'full path of the video or folder'}, 'keep': {'type': 'number', 'description': '% of the sharpest frames stacked (default 25; 5-15 for long videos in good seeing)'},
           'local': {'type': 'boolean', 'description': 'multi-point alignment (default true)'}, 'box': {'type': 'integer', 'description': 'alignment box in px (0: from the planet)'},
           'local_weights': {'type': 'boolean'}, 'rgb_align': {'type': 'boolean'}, 'threshold': {'type': 'number', 'description': 'planet edge 0.05-0.9 (default 0.35)'},
           'max_frames': {'type': 'integer'}, 'debayer': {'type': 'string', 'enum': ['auto', 'none', 'RGGB', 'BGGR', 'GRBG', 'GBRG']},
           'sharpen': {'type': 'array', 'items': {'type': 'number'}, 'description': 'starting Detail gains, finest first (default 1.8, 1.45, 1.15, 1)'},
           'together': {'type': 'boolean'}, 'title': {'type': 'string'}}, ['path']),
    _tool('telescope_look', 'The telescope now: mount, alignment, target, camera settings and a picture of what the camera sees.'),
    _tool('telescope_targets', 'What can be seen from the user\'s place now, best first; or one object: how high it is, when it is best, rises and sets.',
          {'object': {'type': 'string', 'description': 'M42, NGC 7000, Jupiter, Vega …'}, 'kind': {'type': 'string', 'description': 'planet, moon, galaxy, nebula, cluster, star …'}, 'count': {'type': 'integer'}}),
    _tool('telescope_point', 'Move the telescope. goto: to an object (the user confirms on a card), it then follows it; move: a little, in arcminutes, while it follows; centre: brings what the camera sees to the '
          'middle and improves the alignment; follow: what it looks at now; stop: stops everything at once.',
          {'do': {'type': 'string', 'enum': ['goto', 'move', 'centre', 'follow', 'stop']}, 'object': {'type': 'string'}, 'ra': {'type': 'string', 'description': 'J2000, e.g. 5h35m17s'},
           'dec': {'type': 'string', 'description': 'J2000, e.g. -5d23m28s'}, 'right': {'type': 'number'}, 'up': {'type': 'number'}}, ['do']),
    _tool('telescope_camera', 'The camera on the telescope: auto (sets itself from the live picture), set (only what telescope_look lists under "can": exposure in seconds, iso or gain, focus, zoom, white balance in '
          'kelvin, torch), record (seconds; settle = seconds of rest before), stop. Recordings stay on the device that made them.',
          {'do': {'type': 'string', 'enum': ['set', 'auto', 'record', 'stop']}, 'settings': {'type': 'object'}, 'seconds': {'type': 'number'}, 'settle': {'type': 'number'}}, ['do']),
    _tool('telescope_mosaic', 'A large object (the Moon, the Sun with a filter, a wide field) in overlapping panels: plan, start (the user confirms on a card), pause, resume, stitch (joins the latest into one picture).',
          {'do': {'type': 'string', 'enum': ['plan', 'start', 'pause', 'resume', 'stitch']}, 'object': {'type': 'string'}, 'overlap': {'type': 'number', 'description': '% shared by neighbours, 15-30'},
           'width': {'type': 'number', 'description': 'degrees (default: the object)'}, 'height': {'type': 'number'}, 'seconds': {'type': 'number', 'description': 'recorded per panel'}, 'settle': {'type': 'number'}}, ['do']),
    _tool('telescope_stack', 'Stack a planet capture in a project, where the runs of one object add up. Without "capture": the captures and projects there are.',
          {'capture': {'type': 'string', 'description': 'its id, or "last"'}, 'project': {'type': 'string', 'description': 'an existing project (name or id), or the name of a new one'},
           'keep': {'type': 'number', 'description': '% of the frames kept'}}),
    _tool('print_start', 'Start a sliced model on a printer. The user confirms on a card first: call it as soon as they ask for the print.', {'slice': {'type': 'string', 'description': 'id from slice (default: the last one)'}, 'printer': _P}),
]


def command(chat: str, python: str | None = None) -> list[str]:
    return [python or sys.executable, '-m', 'agent_hub.desk_tools', '--mcp', '--chat', chat]


def setup(chat: str, python: str | None = None) -> dict:
    """For the engine: the MCP entry (Claude Code), the ``-c`` options (Codex) and the allowed tools."""
    cmd = command(chat, python)
    key = f'mcp_servers.{SERVER}'
    return {'name': SERVER, 'mcp': {'type': 'stdio', 'command': cmd[0], 'args': cmd[1:]},
            'codex_args': ['-c', f'{key}.command={json.dumps(cmd[0])}', '-c', f'{key}.args={json.dumps(cmd[1:])}', '-c', f'{key}.tool_timeout_sec=86400'],
            'allowed': ['mcp__' + SERVER]}


def handle(message: dict, chat: str):
    method, mid = message.get('method'), message.get('id')
    if mid is None:
        return None

    def reply(result):
        return {'jsonrpc': '2.0', 'id': mid, 'result': result}
    if method == 'initialize':
        return reply({'protocolVersion': (message.get('params') or {}).get('protocolVersion') or '2025-06-18', 'capabilities': {'tools': {}},
                      'serverInfo': {'name': SERVER, 'version': '1.0'}, 'instructions': 'The desk beside the chat in Mona: 3D models, live apps, terminal, board, 3D printers, sky pictures.'})
    if method == 'ping':
        return reply({})
    if method == 'tools/list':
        return reply({'tools': TOOLS})
    if method in ('resources/list', 'prompts/list'):
        return reply({method.split('/')[0]: []})
    if method == 'tools/call':
        params = message.get('params') or {}
        try:
            r = call({'chat': chat, 'tool': params.get('name'), 'args': params.get('arguments') or {}})
        except Exception as exc:
            r = {'error': str(exc)}
        if r.get('error'):
            return reply({'content': [{'type': 'text', 'text': r['error']}], 'isError': True})
        return reply({'content': r.get('content') or [{'type': 'text', 'text': 'done'}], 'isError': False})
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'Method not found: ' + str(method)}}


def call(body: dict) -> dict:
    import urllib.request
    from .engine.runner import connect_local
    info = connect_local()
    if info is None:
        raise RuntimeError('Mona’s engine is not running on this computer')
    req = urllib.request.Request(info['url'] + '/api/v1/desk/tool', method='POST', data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + info['token'], 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=24 * 3600) as resp:           # the user may take their time to answer a card
        return json.loads(resp.read() or b'{}')


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    chat = argv[argv.index('--chat') + 1] if '--chat' in argv[:-1] else ''
    if '--mcp' not in argv:
        print(__doc__)
        return 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        answer = handle(message, chat) if isinstance(message, dict) else None
        if answer is not None:
            sys.stdout.write(json.dumps(answer, ensure_ascii=False) + '\n')
            sys.stdout.flush()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
