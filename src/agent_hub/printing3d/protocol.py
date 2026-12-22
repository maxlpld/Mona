"""What the printers say and understand: the models, their status in one plain form, and the commands."""
from __future__ import annotations

import re

# code → name, camera ('jpeg': pictures on port 6000; 'rtsp': a video stream on port 322), nozzles, where a print file
# sent by FTPS is found by the printer. The codes are the ones the printers announce themselves with.
MODELS = {
    'N1': ('A1 mini', 'jpeg', 1, 'sdcard'), 'N2S': ('A1', 'jpeg', 1, 'sdcard'), 'N9': ('A2L', 'jpeg', 1, 'ftp'),
    'C11': ('P1P', 'jpeg', 1, 'sdcard'), 'C12': ('P1S', 'jpeg', 1, 'sdcard'), 'N7': ('P2S', 'rtsp', 1, 'ftp'),
    'BL-P001': ('X1 Carbon', 'rtsp', 1, 'sdcard'), 'BL-P002': ('X1', 'rtsp', 1, 'sdcard'), 'C13': ('X1E', 'rtsp', 1, 'sdcard'),
    'N6': ('X2D', 'rtsp', 2, 'ftp'), 'O1D': ('H2D', 'rtsp', 2, 'ftp'), 'O1E': ('H2D Pro', 'rtsp', 2, 'ftp'),
    'O1S': ('H2S', 'rtsp', 1, 'ftp'), 'O1C': ('H2C', 'rtsp', 2, 'ftp'), 'O1C2': ('H2C', 'rtsp', 2, 'ftp'),
    'H3C': ('H3C', 'rtsp', 9, 'ftp'),
}
BY_NAME = {}
for _code, _m in MODELS.items():
    BY_NAME.setdefault(_m[0].lower(), _code)
BY_NAME.update({'x1c': 'BL-P001', 'a1mini': 'N1', 'a1 combo': 'N2S', 'p1s combo': 'C12'})
SERIALS = {'00M': 'BL-P001', '00W': 'BL-P002', '03W': 'C13', '01S': 'C11', '01P': 'C12', '030': 'N1', '039': 'N2S',
           '22E': 'N7', '094': 'O1D', '093': 'O1S'}
SPEEDS = {1: 'Silent', 2: 'Standard', 3: 'Sport', 4: 'Ludicrous'}
STATES = {'IDLE': 'idle', 'FINISH': 'finished', 'FAILED': 'failed', 'RUNNING': 'printing', 'PAUSE': 'paused',
          'PREPARE': 'preparing', 'SLICING': 'preparing', 'INIT': 'idle', 'OFFLINE': 'offline'}
STAGES = {1: 'Levelling the bed', 2: 'Heating the bed', 3: 'Checking vibrations', 4: 'Changing filament', 5: 'Paused by the file',
          6: 'Paused: filament ran out', 7: 'Heating the nozzle', 8: 'Calibrating the flow', 9: 'Scanning the bed',
          10: 'Inspecting the first layer', 11: 'Identifying the plate', 13: 'Homing', 14: 'Cleaning the nozzle',
          16: 'Paused by you', 17: 'Paused: the front cover fell off', 19: 'Calibrating the flow', 20: 'Paused: nozzle temperature problem',
          21: 'Paused: bed temperature problem', 22: 'Unloading filament', 24: 'Loading filament', 26: 'Paused: filament unit offline',
          29: 'Cooling the chamber', 35: 'Paused: the nozzle is clogged'}
SIGNED = 0x20000000                       # set in "fun" while the printer refuses commands of other applications


def model_of(code: str = '', name: str = '', serial: str = '') -> str:
    """The model's code from what is known about a printer ('' when unknown: the user chooses it)."""
    if code in MODELS:
        return code
    n = re.sub(r'^bambu\s*lab\s*', '', str(name or '').strip(), flags=re.I).lower()
    if n in BY_NAME:
        return BY_NAME[n]
    if str(code or '').lower() in BY_NAME:
        return BY_NAME[str(code).lower()]
    return SERIALS.get(str(serial or '')[:3].upper(), '')


def model_info(code: str) -> dict:
    name, camera, nozzles, files = MODELS.get(code, ('Printer', '', 1, 'ftp'))
    return {'code': code, 'name': name, 'camera': camera, 'nozzles': nozzles, 'files': files}


def merge(old, new):
    """A printer sends only what changed: lists of numbered things are merged by their number."""
    if isinstance(old, dict) and isinstance(new, dict):
        out = dict(old)
        for k, v in new.items():
            out[k] = merge(old.get(k), v)
        return out
    if isinstance(old, list) and isinstance(new, list) and new and all(isinstance(x, dict) and 'id' in x for x in new) \
            and all(isinstance(x, dict) and 'id' in x for x in old):
        known = {str(x['id']): x for x in old}
        return [merge(known.get(str(x['id'])), x) for x in new]
    return new


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _whole(v, default=None):
    n = _num(v)
    return default if n is None else int(n)


def color(v) -> str:
    v = str(v or '')
    return '#' + v[:6].lower() if re.fullmatch(r'[0-9A-Fa-f]{6,8}', v) and v[6:8] != '00' else ''


def filaments(p: dict) -> list[dict]:
    """The loaded filaments: {slot (as used in a print's mapping), label, type, name, color, left, empty}."""
    out = []
    now = str((p.get('ams') or {}).get('tray_now', ''))
    for unit in (p.get('ams') or {}).get('ams') or []:
        uid = _whole(unit.get('id'), 0)
        for tray in unit.get('tray') or []:
            tid = _whole(tray.get('id'), 0)
            slot = uid if uid >= 128 else uid * 4 + tid
            letter = chr(65 + uid) if uid < 26 else 'HT ' + chr(65 + uid - 128) if 128 <= uid < 154 else str(uid)
            kind = str(tray.get('tray_type') or '')
            left = _whole(tray.get('remain'), -1)
            out.append({'slot': slot, 'unit': uid, 'tray': tid, 'label': letter if uid >= 128 else f'{letter}{tid + 1}', 'type': kind,
                        'name': str(tray.get('tray_sub_brands') or kind), 'color': color(tray.get('tray_color')), 'profile': str(tray.get('tray_info_idx') or ''),
                        'left': left if left is not None and 0 <= left <= 100 and kind else None, 'empty': not kind, 'active': now == str(slot)})
    ext = p.get('vt_tray')
    slots = p.get('vir_slot') if isinstance(p.get('vir_slot'), list) else [ext] if isinstance(ext, dict) else []
    for i, tray in enumerate(slots):
        kind = str(tray.get('tray_type') or '')
        if kind:
            slot = _whole(tray.get('id'), 254)
            out.append({'slot': slot, 'unit': 255, 'tray': i, 'label': 'Ext' if len(slots) == 1 else f'Ext {i + 1}', 'type': kind, 'name': str(tray.get('tray_sub_brands') or kind),
                        'color': color(tray.get('tray_color')), 'profile': str(tray.get('tray_info_idx') or ''), 'left': None, 'empty': False, 'active': now == str(slot)})
    return out


def temperature(v):
    """Newer printers pack the target into the high half of one number."""
    n = _num(v)
    if n is None:
        return None, None
    if n > 65535:
        n = int(n)
        return float(n & 0xFFFF), float(n >> 16)
    return n, None


def status(p: dict) -> dict:
    """The status of the printer in one plain form (``p``: everything it said, merged)."""
    raw = str(p.get('gcode_state') or '').upper()
    state = STATES.get(raw, 'idle' if raw else 'unknown')
    nozzle, nozzle_to = _num(p.get('nozzle_temper')), _num(p.get('nozzle_target_temper'))
    bed, bed_to = _num(p.get('bed_temper')), _num(p.get('bed_target_temper'))
    device = p.get('device') if isinstance(p.get('device'), dict) else {}
    heads = [temperature(x.get('temp')) for x in ((device.get('extruder') or {}).get('info') or []) if isinstance(x, dict)]
    if nozzle is None and heads:
        nozzle, nozzle_to = heads[0]
    if bed is None and isinstance(device.get('bed'), dict):
        bed, bed_to = temperature((device['bed'].get('info') or {}).get('temp'))
    chamber = _num(p.get('chamber_temper'))
    if chamber is None and isinstance(device.get('ctc'), dict):
        chamber = temperature((device['ctc'].get('info') or {}).get('temp'))[0]
    light = next((str(x.get('mode')) for x in p.get('lights_report') or [] if isinstance(x, dict) and x.get('node') == 'chamber_light'), '')
    fun = None
    if p.get('fun') not in (None, ''):
        try:
            fun = int(str(p['fun']), 16)
        except ValueError:
            pass
    error = _whole(p.get('print_error'), 0) or 0
    hms = []
    for x in p.get('hms') or []:
        if isinstance(x, dict) and x.get('attr') is not None and x.get('code') is not None:
            a, c = _whole(x['attr'], 0) or 0, _whole(x['code'], 0) or 0
            hms.append('_'.join(f'{v:04X}' for v in (a >> 16, a & 0xFFFF, c >> 16, c & 0xFFFF)))
    stage = _whole(p.get('stg_cur'), -1)
    name = str(p.get('subtask_name') or p.get('gcode_file') or '')
    ipcam = p.get('ipcam') if isinstance(p.get('ipcam'), dict) else {}
    return {'state': state, 'job': re.sub(r'(\.gcode)?\.3mf$|\.gcode$', '', name.rsplit('/', 1)[-1]), 'percent': _whole(p.get('mc_percent')),
            'minutes_left': _whole(p.get('mc_remaining_time')), 'layer': _whole(p.get('layer_num')), 'layers': _whole(p.get('total_layer_num')),
            'stage': STAGES.get(stage, '') if state in ('printing', 'preparing', 'paused') else '',
            'nozzle': nozzle, 'nozzle_target': nozzle_to, 'bed': bed, 'bed_target': bed_to, 'chamber': chamber if chamber and chamber > 0 else None,
            'nozzles': [{'now': a, 'target': b} for a, b in heads] if len(heads) > 1 else [],
            'nozzle_diameter': str(p.get('nozzle_diameter') or ''), 'light': light if light in ('on', 'off', 'flashing') else '',
            'speed': _whole(p.get('spd_lvl')), 'filaments': filaments(p), 'error': f'{error >> 16:04X}_{error & 0xFFFF:04X}' if error else '',
            'alerts': hms[:6], 'wifi': str(p.get('wifi_signal') or ''),
            'needs_developer_mode': bool(fun & SIGNED) if fun is not None else None,
            'camera_off': str(ipcam.get('rtsp_url') or '').lower() == 'disable'}


def command(kind: str, value=None) -> dict:
    """The message for one action (without its number)."""
    if kind in ('pause', 'resume', 'stop'):
        return {'print': {'command': kind, 'param': ''}}
    if kind == 'speed':
        level = int(value)
        if level not in SPEEDS:
            raise ValueError('speed: 1 silent, 2 standard, 3 sport, 4 ludicrous')
        return {'print': {'command': 'print_speed', 'param': str(level)}}
    if kind == 'light':
        return {'system': {'command': 'ledctrl', 'led_node': 'chamber_light', 'led_mode': 'on' if value in (True, 'on', 1, '1', 'true') else 'off',
                           'led_on_time': 500, 'led_off_time': 500, 'loop_times': 1, 'interval_time': 1000}}
    if kind == 'bed':
        t = int(value)
        if not 0 <= t <= 110:
            raise ValueError('the bed takes 0 to 110 °C')
        return {'print': {'command': 'gcode_line', 'param': f'M140 S{t}\n'}}
    if kind == 'nozzle':
        t = int(value)
        if not 0 <= t <= 300:
            raise ValueError('the nozzle takes 0 to 300 °C')
        return {'print': {'command': 'gcode_line', 'param': f'M104 S{t}\n'}}
    if kind == 'refresh':
        return {'pushing': {'command': 'pushall', 'version': 1, 'push_target': 1}}
    raise ValueError('unknown action ' + str(kind))


def file_urls(code: str, name: str) -> list[str]:
    """Where the printer finds a file sent to it, the usual place first (firmwares differ)."""
    card, ftp = f'file:///sdcard/{name}', f'ftp:///{name}'
    return [card, ftp] if model_info(code)['files'] == 'sdcard' else [ftp, card]


def start_command(code: str, name: str, title: str, url: str, mapping: list[int], *, plate: int = 1, leveling=True, timelapse=False,
                  flow=False, vibration=False, bed_type='auto', md5='') -> dict:
    """Start a sliced file. ``mapping[i]`` is the slot that feeds filament i of the file (-1: not used). External
    spool: 254. Shorter lists are filled up for the printers that expect at least five entries."""
    uses = any(0 <= s < 254 for s in mapping)
    info = model_info(code)
    padded = list(mapping) if info['files'] == 'ftp' else (list(mapping) + [-1] * 5)[:max(5, len(mapping))]
    two = [{'ams_id': 255, 'slot_id': 255} if s < 0 or s >= 254 else {'ams_id': s, 'slot_id': 0} if s >= 128 else {'ams_id': s // 4, 'slot_id': s % 4} for s in padded]
    body = {'command': 'project_file', 'param': f'Metadata/plate_{plate}.gcode', 'project_id': '0', 'profile_id': '0', 'task_id': '0',
            'subtask_id': '0', 'subtask_name': title[:80], 'file': name, 'url': url, 'md5': md5, 'timelapse': bool(timelapse), 'bed_type': bed_type,
            'bed_leveling': bool(leveling), 'bed_levelling': bool(leveling), 'flow_cali': bool(flow), 'vibration_cali': bool(vibration),
            'layer_inspect': False, 'use_ams': uses, 'ams_mapping': [s if 0 <= s < 254 else -1 for s in padded]}
    if info['files'] == 'ftp':
        body.update(ams_mapping2=two, auto_bed_leveling=1 if leveling else 0, extrude_cali_flag=1 if flow else 0)
    return {'print': body}


def refusal(reply: dict) -> dict | None:
    """Why a command was refused, from the printer's reply (None: accepted)."""
    result = str(reply.get('result') or '').lower()
    reason = str(reply.get('reason') or '')
    code = _whole(reply.get('err_code'), 0) or 0
    if result in ('', 'success') and not code:
        return None
    dev = 'verify failed' in reason.lower() or 0x05024000 <= code <= 0x0502400F
    return {'needs_developer_mode': dev, 'reason': reason or f'error {code >> 16:04X}_{code & 0xFFFF:04X}'}
