"""0.26: a pretend 3D printer for the tests: MQTT over TLS (status, commands), FTPS (files) and the camera's pictures,
on local ports. It answers like the real ones: unsigned commands are refused while ``secured`` is true."""
from __future__ import annotations

import datetime as dt
import json
import re
import select
import socket
import ssl
import struct
import tempfile
import threading
import time
from pathlib import Path

JPEG = b'\xff\xd8\xff\xe0' + b'picture' * 40 + b'\xff\xd9'


def certificate(folder: Path, serial: str) -> ssl.SSLContext:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, serial)])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=9)).sign(key, hashes.SHA256()))
    f = folder / f'{serial}.pem'
    f.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(f)
    return ctx


STATUS = {
    'command': 'push_status', 'gcode_state': 'IDLE', 'nozzle_temper': 38.2, 'nozzle_target_temper': 0, 'bed_temper': 42.0, 'bed_target_temper': 0, 'mc_percent': 0, 'layer_num': 0,
    'total_layer_num': 0, 'subtask_name': '', 'print_error': 0, 'spd_lvl': 2, 'nozzle_diameter': '0.4', 'lights_report': [{'node': 'chamber_light', 'mode': 'off'}], 'hms': [], 'stg_cur': -1,
    'ams': {'tray_now': '255', 'ams': [{'id': '0', 'tray': [
        {'id': '0', 'tray_type': 'PLA', 'tray_sub_brands': 'PLA Matte', 'tray_color': '1C1C1EFF', 'tray_info_idx': 'GFA01', 'remain': 97},
        {'id': '1', 'tray_type': 'PLA', 'tray_sub_brands': 'PLA Basic', 'tray_color': 'FFFFFFFF', 'tray_info_idx': 'GFA00', 'remain': 89},
        {'id': '2', 'tray_type': 'PETG', 'tray_sub_brands': '', 'tray_color': 'FF0000FF', 'tray_info_idx': 'GFG99', 'remain': -1},
        {'id': '3'}]}]}}


class FakePrinter:
    def __init__(self, serial='01P00A000000001', code='12345678', secured=False):
        self.serial, self.code, self.secured = serial, code, secured
        self.status = json.loads(json.dumps(STATUS))
        self.status['fun'] = '3EC1AFFF9CFF' if secured else '3EC18FFF9CFF'
        self.commands, self.files, self.clients = [], {}, []
        self.lock = threading.Lock()                     # a TLS connection is used by one thread at a time
        self.missing_first = False                       # refuse the first place of a file, like some firmwares
        self.ctx = certificate(Path(tempfile.mkdtemp()), serial)
        self.mqtt, self.ftps, self.camera = self._listen(self._mqtt), self._listen(self._ftp), self._listen(self._cam)

    @property
    def ports(self):
        return {'mqtt': self.mqtt, 'ftps': self.ftps, 'camera': self.camera}

    def _listen(self, fn):
        s = socket.create_server(('127.0.0.1', 0))

        def go():
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    return
                threading.Thread(target=self._one, args=(fn, c), daemon=True).start()
        threading.Thread(target=go, daemon=True).start()
        return s.getsockname()[1]

    def _one(self, fn, c):
        try:
            fn(self.ctx.wrap_socket(c, server_side=True))
        except (OSError, struct.error, IndexError):
            pass

    @staticmethod
    def _exact(s, n):
        b = b''
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x:
                raise OSError('closed')
            b += x
        return b

    # ---- MQTT
    def _packet(self, s):
        while True:
            select.select([s], [], [], 0.05)
            with self.lock:
                s.settimeout(0)
                try:
                    first = s.recv(1)
                    s.settimeout(10)
                    if not first:
                        raise OSError('closed')
                    return self._rest(s, first[0])
                except (ssl.SSLWantReadError, BlockingIOError):
                    pass

    def _rest(self, s, head):
        n, shift = 0, 0
        while True:
            b = self._exact(s, 1)[0]
            n |= (b & 127) << shift
            shift += 7
            if not b & 128:
                return head, self._exact(s, n) if n else b''

    @staticmethod
    def _send(s, topic, payload):
        body = struct.pack('!H', len(topic)) + topic.encode() + json.dumps(payload).encode()
        n, size = len(body), b''
        while True:
            n, b = divmod(n, 128)
            size += bytes([b | (128 if n else 0)])
            if not n:
                break
        s.sendall(b'\x30' + size + body)

    def _say(self, s, topic, payload):
        with self.lock:
            s.settimeout(10)
            self._send(s, topic, payload)

    def _mqtt(self, s):
        _, body = self._packet(s)
        parts, i = [], 10
        while i < len(body):
            n = struct.unpack('!H', body[i:i + 2])[0]
            parts.append(body[i + 2:i + 2 + n].decode())
            i += 2 + n
        ok = parts[1:] == ['bblp', self.code]
        s.sendall(b'\x20\x02\x00' + (b'\x00' if ok else b'\x05'))
        if not ok:
            return
        while True:
            head, body = self._packet(s)
            if head >> 4 == 8:
                topic = body[4:4 + struct.unpack('!H', body[2:4])[0]].decode()
                with self.lock:
                    s.sendall(b'\x90\x03' + body[:2] + b'\x00')
                if topic == f'device/{self.serial}/report':
                    self.clients.append(s)
            elif head >> 4 == 12:
                with self.lock:
                    s.sendall(b'\xd0\x00')
            elif head >> 4 == 3:
                n = struct.unpack('!H', body[:2])[0]
                if body[2:2 + n].decode() == f'device/{self.serial}/request':
                    self._command(s, json.loads(body[2 + n:]))
            elif head >> 4 == 14:
                return

    def push(self, **changes):
        self.status.update(changes)
        for c in list(self.clients):
            try:
                self._say(c, f'device/{self.serial}/report', {'print': {'command': 'push_status', **changes}})
            except OSError:
                self.clients.remove(c)

    def _command(self, s, m):
        topic = f'device/{self.serial}/report'
        if 'pushing' in m:
            self._say(s, topic, {'print': self.status})
            return
        kind, body = next(iter(m.items()))
        self.commands.append(body)
        name = body['command']
        if kind == 'print' and self.secured:
            self._say(s, topic, {kind: {**body, 'result': 'failed', 'reason': 'mqtt message verify failed', 'err_code': 84033543}})
            return
        self._say(s, topic, {kind: {**body, 'result': 'success', 'reason': ''}})
        if name == 'ledctrl':
            self.push(lights_report=[{'node': 'chamber_light', 'mode': body['led_mode']}])
        elif name in ('pause', 'resume', 'stop'):
            self.push(gcode_state={'pause': 'PAUSE', 'resume': 'RUNNING', 'stop': 'FAILED'}[name])
        elif name == 'project_file':
            first = sum(1 for c in self.commands if c['command'] == 'project_file') == 1
            if self.missing_first and first:
                self.push(print_error=0x05004002)
            else:
                self.push(gcode_state='PREPARE', subtask_name=body['subtask_name'], print_error=0)

    # ---- FTPS (implicit), one file at a time
    def _ftp(self, s):
        say = lambda t: s.sendall((t + '\r\n').encode())       # noqa: E731
        say('220 ready')
        f, user, data = s.makefile('rb'), '', None
        for raw in f:
            cmd, _, arg = raw.decode().strip().partition(' ')
            cmd = cmd.upper()
            if cmd == 'USER':
                user = arg
                say('331 password')
            elif cmd == 'PASS':
                say('230 in' if (user, arg) == ('bblp', self.code) else '530 no')
            elif cmd in ('PBSZ', 'PROT', 'TYPE'):
                say('200 ok')
            elif cmd in ('EPSV', 'PASV'):
                data = socket.create_server(('127.0.0.1', 0))
                p = data.getsockname()[1]
                say(f'227 Entering Passive Mode (127,0,0,1,{p >> 8},{p & 255})' if cmd == 'PASV' else f'229 Extended (|||{p}|)')
            elif cmd == 'STOR':
                say('150 go')
                c, _ = data.accept()
                c = self.ctx.wrap_socket(c, server_side=True, suppress_ragged_eofs=True)
                buf = b''
                try:
                    while True:
                        x = c.recv(65536)
                        if not x:
                            break
                        buf += x
                except OSError:
                    pass
                self.files[arg] = buf
                say('226 done')
            elif cmd == 'SIZE':
                say(f'213 {len(self.files.get(arg, b""))}')
            elif cmd == 'QUIT':
                say('221 bye')
                return
            else:
                say('502 no')

    # ---- camera
    def _cam(self, s):
        head = self._exact(s, 80)
        if re.sub(rb'\0', b'', head[48:80]).decode() != self.code:
            return
        while True:
            s.sendall(struct.pack('<IIII', len(JPEG), 0, 1, 0) + JPEG)
            time.sleep(0.1)


SLICER = r'''#!/usr/bin/env python3
"""A pretend slicer: reads the same options as the real one and writes a small sliced file."""
import json, sys, zipfile
from pathlib import Path
a = sys.argv[1:]
opt = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith('--')}
out = Path(opt['--outputdir'])
machine, process = [json.loads(Path(p).read_text()) for p in opt['--load-settings'].split(';')]
fil = [json.loads(Path(p).read_text()) for p in opt['--load-filaments'].split(';')]
asm = json.loads(Path(opt['--load-assemble-list']).read_text()) if '--load-assemble-list' in opt else {'plates': [{'objects': [{'path': a[-1], 'filaments': [int(opt['--load-filament-ids'])]}]}]}
if '--load-assemble-list' in opt and any(x in a for x in ('--arrange', '--orient', '--ensure-on-bed')):      # as the real one does
    (out / 'result.json').write_text(json.dumps({'error_string': 'Invalid parameters to the slicer.'}))
    sys.exit(251)
(out.parent / 'seen.json').write_text(json.dumps({'argv': a, 'machine': machine, 'process': process, 'filaments': fil, 'assemble': asm}))
for o in asm['plates'][0]['objects']:
    assert Path(o['path']).stat().st_size > 84
if process.get('sparse_infill_density') == '99%':
    (out / 'result.json').write_text(json.dumps({'error_string': 'Some objects are located over the boundary of the heated bed.'}))
    sys.exit(204)
used = sorted({f for o in asm['plates'][0]['objects'] for f in o['filaments']})
xml = '<config><plate><metadata key="index" value="1"/><metadata key="prediction" value="9540"/><metadata key="weight" value="43.2"/><metadata key="printer_model_id" value="C12"/><metadata key="nozzle_diameters" value="0.4"/><metadata key="support_used" value="false"/>' + ''.join(
    f'<filament id="{i}" tray_info_idx="GFA00" type="{fil[i-1]["filament_type"][0]}" color="{fil[i-1]["filament_colour"][0]}" used_m="3.1" used_g="9.5"/>' for i in used) + '</plate></config>'
with zipfile.ZipFile(out / opt['--export-3mf'], 'w') as z:
    z.writestr('Metadata/slice_info.config', xml)
    z.writestr('Metadata/plate_1.gcode', '; HEADER_BLOCK_START\n; total layer number: 224\nG28\n')
'''


def fake_slicer(folder: Path) -> Path:
    """A slicer folder with its program and a few presets (like the makers' ones: each says how it differs)."""
    root = Path(folder) / 'orca-slicer'
    (root / 'bin').mkdir(parents=True)
    exe = root / 'bin' / 'orca-slicer'
    exe.write_text(SLICER)
    exe.chmod(0o755)
    b = root / 'resources' / 'profiles' / 'BBL'
    put = lambda kind, name, **d: ((b / kind).mkdir(parents=True, exist_ok=True), (b / kind / (name.replace('/', '-') + '.json')).write_text(json.dumps({'type': kind, 'name': name, 'from': 'system', **d})))   # noqa: E731
    put('machine', 'common', gcode_flavor='marlin', printable_area=['0x0', '256x0', '256x256', '0x256'])
    put('machine', 'P1S start', instantiation='false', machine_start_gcode='G28 ; start')
    M = 'Bambu Lab P1S 0.4 nozzle'
    put('machine', M, inherits='common', instantiation='true', printer_model='Bambu Lab P1S', include=['P1S start'], default_print_profile='0.20mm Standard @BBL X1C')
    put('process', 'base', layer_height='0.2', wall_loops='2', sparse_infill_density='15%', enable_support='0')
    put('process', '0.20mm Standard @BBL X1C', inherits='base', instantiation='true', compatible_printers=[M])
    put('process', '0.12mm Fine @BBL X1C', inherits='base', instantiation='true', layer_height='0.12', compatible_printers=[M])
    put('process', '0.12mm High Quality @BBL X1C', inherits='base', instantiation='true', layer_height='0.12', compatible_printers=[M])
    put('filament', 'pla', filament_type=['PLA'])
    put('filament', 'petg', filament_type=['PETG'])
    put('filament', 'Generic PLA', inherits='pla', instantiation='true', setting_id='GFSL99', compatible_printers=[M])
    put('filament', 'Matte PLA @P1S', inherits='pla', instantiation='true', setting_id='GFSA01_02', compatible_printers=[M])
    put('filament', 'Generic PETG', inherits='petg', instantiation='true', setting_id='GFSG99', compatible_printers=[M])
    put('filament', 'Support for PLA/PETG', inherits='pla', instantiation='true', setting_id='GFSS00', compatible_printers=['another'])
    return exe
