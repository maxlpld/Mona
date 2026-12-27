"""The telescope session (0.31): one mount, one camera, and what they do, for every device that looks at the page.

    link      off → connecting → on ⇄ lost
    alignment none → rough (north and level) → one (an object centred) → good (two, far apart)
    doing     idle · moving (a direction is held) · slewing · tracking
    job       centring, or a mosaic: running ⇄ paused → done

A loop reads the motors a few times a second and gives each axis a rate, so a move is always watched: it stops when the
button's device goes silent, at the limits, and before the Sun comes near without a filter.
"""
from __future__ import annotations

import json
import math
import secrets
import threading
import time
from pathlib import Path

import numpy as np

from . import sky
from .align import Alignment
from .mount import ALT, AZ, STOP, LinkLost, Mount, MountError, NetLink, SerialLink, Simulator
from .pipe import PipeLink, Pipes

SUN_KEEP = 15.0                      # degrees kept from the Sun without a filter
WIND = 300.0                         # how far the base may turn either way from where it was plugged in: the cable
HOLD = 1.2                           # a held direction stops this long after its last sign of life
SPEEDS = {1: 30, 2: 120, 3: 600, 4: 3600, 5: 10800}          # arcseconds a second: fine … fast
DEFAULTS = {'low': 0.0, 'high': 80.0, 'backlash': 0.3, 'settle': 3.0,
            'focal': 2032.0, 'sensor': 0.0, 'eyepiece': 25.0, 'phone_view': 65.0, 'way': 'eyepiece', 'view': 0.0, 'shape': 0.5625}


class RigError(ValueError):
    pass


class Rig:
    def __init__(self, folder: Path, publish=None, clock=time.time, tick: float = 0.2, usb=SerialLink, own_ports=None):
        from .bridge import ports
        self.file = Path(folder) / 'telescope.json'
        self.publish = publish or (lambda *a, **k: None)
        self.clock, self.tick, self.usb, self.own_ports = clock, tick, usb, own_ports or ports
        self.cond = threading.Condition(threading.RLock())
        self.rev = 1
        self.pipes = Pipes(self.bump)
        self.mount: Mount | None = None
        self.link = {'state': 'off', 'where': None, 'name': '', 'error': ''}
        self.keep = self._read()
        self.align = Alignment(self.keep.get('sights'))
        self.motors = None                       # (azimuth, altitude) in degrees
        self.turned = 0.0                        # how far the base turned since it was plugged in
        self.doing, self.target, self.path = 'idle', None, []
        self.offset = [0.0, 0.0]                 # degrees across and up, from the target: fine pointing
        self.tile = [0.0, 0.0]                   # the same, for the panels of a mosaic
        self.held = None                         # {x, y, speed, until}
        self.off_by = None
        self.filter = False                      # a solar filter is on the telescope (said by the user, for this session)
        self.said = None                         # the last thing worth telling: {text, kind, at}
        self.near = 0
        self.run = 0
        self.job = None                          # {kind, state, …}
        self.camera = Camera(self)
        self.mosaic = self.keep.get('mosaic')
        if self.mosaic and self.mosaic['state'] in ('running', 'paused'):
            self.mosaic['state'] = 'paused'

    # ------------------------------------------------------------ kept between sessions
    def _read(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}

    def save(self):
        self.keep.update(sights=self.align.sights, mosaic=self.mosaic)
        if self.motors:
            self.keep['motors'] = list(self.motors)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix('.part')
        tmp.write_text(json.dumps(self.keep), encoding='utf8')
        tmp.replace(self.file)

    def bump(self):
        with self.cond:
            self.rev += 1
            self.cond.notify_all()

    def tell(self, text: str, kind: str = 'info'):
        self.said = {'text': text, 'kind': kind, 'at': self.clock(), 'n': (self.said or {}).get('n', 0) + 1}
        self.bump()

    @property
    def place(self) -> dict | None:
        return self.keep.get('place')

    @property
    def settings(self) -> dict:
        return {**DEFAULTS, **self.keep.get('settings', {})}

    def configure(self, d: dict) -> dict:
        s = dict(self.keep.get('settings', {}))
        span = {'low': (-5, 60), 'high': (20, 90), 'backlash': (0, 2), 'settle': (0, 60), 'focal': (50, 20000), 'sensor': (0, 100), 'eyepiece': (1, 100),
                'phone_view': (10, 130), 'view': (0, 60), 'shape': (0.2, 5)}
        for k, v in d.items():
            if k in span:
                s[k] = min(span[k][1], max(span[k][0], float(v)))
            elif k == 'way' and v in ('eyepiece', 'camera', 'measured', 'given'):
                s[k] = v
        self.keep['settings'] = s
        self.save()
        self.bump()
        return self.settings

    def put_place(self, lat, lon, name: str = '', how: str = '') -> dict:
        lat, lon = float(lat), float(lon)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise RigError('the latitude is between -90 and 90, the longitude between -180 and 180')
        old = self.place
        self.keep['place'] = {'lat': round(lat, 5), 'lon': round(lon, 5), 'name': str(name)[:120], 'how': how}
        if old and sky.separation(old['lon'], old['lat'], lon, lat) > 0.2 and self.align.sights:
            self.align = Alignment()
            self.tell('Another place: point north and align again')
        self.save()
        self.bump()
        return self.place

    # ------------------------------------------------------------ connecting
    def ways(self) -> list[dict]:
        """Every USB port that can be reached now."""
        out = [{'where': {'kind': 'usb', 'port': p['port']}, 'name': p['name'], 'on': 'This server', 'allowed': p['allowed']} for p in self.own_ports()]
        for x in self.pipes.list():
            out += [{'where': {'kind': 'pipe', 'pipe': x['pipe'], 'port': p['port']}, 'name': p['name'], 'on': x['name'], 'allowed': p['allowed'], 'pipe': x['kind']} for p in x['ports']]
        return out

    def _open(self, where: dict):
        kind = where.get('kind')
        if kind == 'usb':
            return self.usb(str(where['port']))
        if kind == 'pipe':
            return PipeLink(self.pipes, str(where['pipe']), str(where['port']))
        if kind == 'net':
            return NetLink(str(where['address']))
        if kind == 'try':
            return Simulator()
        raise RigError('how is the mount plugged in?')

    def connect(self, where: dict) -> dict:
        self.disconnect(quiet=True)
        with self.cond:
            self.link = {'state': 'connecting', 'where': where, 'name': '', 'error': ''}
        self.bump()
        try:
            self._start(where)
        except (LinkLost, MountError, RigError) as exc:
            self.link = {'state': 'off', 'where': where, 'name': '', 'error': str(exc)}
            self.bump()
            raise RigError(str(exc)) from exc
        return self.state()

    def _start(self, where: dict, again: bool = False):
        link = self._open(where)
        m = Mount(link)
        try:
            info = m.hello()
            pos = m.position()
        except Exception:
            link.close()
            raise
        with self.cond:
            self.mount = m
            self.motors = pos
            before = self.keep.get('motors')
            kept = bool(self.align.sights) and before and self.keep.get('where') == where
            fresh = abs(sky.half(pos[0])) < 0.02 and abs(pos[1]) < 0.02
            if kept and fresh and sky.separation(*before, *pos) > 0.1 or self.align.sights and not kept:
                self.align = Alignment()                       # it was switched off: its zero is somewhere else now
                if again:
                    self.tell('The mount restarted and lost its position: align again', 'warning')
            if not again:
                self.turned = 0.0
                self.filter = False
            self.keep['where'] = where
            self.link = {'state': 'on', 'where': where, 'name': info['name'], 'version': info['version'], 'error': '', 'since': self.clock()}
            if not again:
                self.doing, self.target, self.path, self.held = 'idle', None, [], None
            self.run += 1
            run = self.run
        self.save()
        if self.place and not self.align.sights and info.get('aligned'):
            self._learn_from_controller()
        self.bump()
        threading.Thread(target=self._loop, args=(run,), daemon=True, name='telescope').start()

    def _learn_from_controller(self):
        """It was aligned with its own keypad: where it says it looks is a first sight."""
        try:
            ra, dec = (int(x, 16) * 360 / 2 ** 32 for x in self.mount.ask(b'e', 17).decode('ascii', 'replace').split(','))
            dec = dec - 360 if dec > 180 else dec
            if abs(dec) <= 90:
                az, alt = sky.horizon(ra, dec, self.place['lat'], self.place['lon'], self.clock())
                self.align.add(az, alt, *self.mount.position(), 'the hand controller', at=self.clock())
                self.tell('Aligned as on the hand controller')
        except (LinkLost, MountError, ValueError):
            pass

    def disconnect(self, quiet: bool = False):
        with self.cond:
            m, self.mount = self.mount, None
            self.run += 1
            self._end_job('stopped')
            self.doing, self.target, self.path, self.held, self.off_by = 'idle', None, [], None, None
            self.link = {'state': 'off', 'where': self.link.get('where'), 'name': '', 'error': ''}
        if m:
            self._guard(m, None)
            m.close(track=False)
            self.save()
        if not quiet:
            self.bump()

    @staticmethod
    def _guard(m, after):
        if hasattr(m.link, 'guard'):
            m.link.guard(after, STOP)

    # ------------------------------------------------------------ where things are
    def _need(self, aligned: bool = False):
        if not self.mount or self.link['state'] != 'on':
            raise RigError('the telescope is not connected' if self.link['state'] != 'lost' else 'the telescope does not answer: check its cable and power')
        if aligned:
            if not self.place:
                raise RigError('say where you are first')
            if not self.align.sights:
                raise RigError('align the telescope first: point it north and level, then press Done')

    def looks_at(self) -> tuple[float, float] | None:
        if self.motors is None or not self.align.sights:
            return None
        return self.align.sky(*self.motors)

    def sun(self, t=None) -> dict | None:
        return sky.resolve({'id': 'Sun'}, self.place['lat'], self.place['lon'], t or self.clock()) if self.place else None

    def _burns(self, az, alt, sun=None) -> bool:
        sun = sun or self.sun()
        return bool(sun and not self.filter and sun['alt'] > -1 and sky.separation(az, alt, sun['az'], sun['alt']) < SUN_KEEP)

    def _aim(self, t: float) -> tuple[float, float, dict]:
        """Where the motors must be for the target, at a moment."""
        o = sky.resolve(self.target, self.place['lat'], self.place['lon'], t)
        alt = o['alt'] + self.offset[1] + self.tile[1]
        az = o['az'] + (self.offset[0] + self.tile[0]) / max(0.08, sky.cos(alt))
        return (*self.align.motors(az, alt), dict(o, look_az=az % 360, look_alt=alt))

    # ------------------------------------------------------------ moving
    def goto(self, target: dict, sure: bool = False) -> dict:
        self._need(aligned=True)
        s = self.settings
        o = sky.resolve(target, self.place['lat'], self.place['lon'], self.clock())
        if o['kind'] == 'sun' and not self.filter:
            raise RigError('the Sun burns eyes and cameras at once: put a solar filter over the front of the telescope, then confirm it')
        if o['alt'] < s['low']:
            raise RigError(f"{o['name']} is below {'the horizon' if o['alt'] < 0 else 'your lowest limit'} now")
        if o['alt'] > s['high']:
            raise RigError(f"{o['name']} is too high now ({o['alt']:.0f}°): the tube or its camera could hit the base")
        if o['kind'] != 'sun' and self._burns(o['az'], o['alt']):
            raise RigError(f"{o['name']} is too close to the Sun now")
        with self.cond:
            if self.job and self.job['state'] == 'running' and not sure:
                raise RigError('a mosaic is being taken: pause or stop it first' if self.job['kind'] == 'mosaic' else 'it is being centred: stop first')
            before = (self.target, self.offset, self.tile)
            self.target = {k: target[k] for k in ('id', 'ra', 'dec', 'az', 'alt', 'name') if k in target}
            self.offset, self.tile = [0.0, 0.0], [0.0, 0.0]
            try:
                self.path = self._route()
            except RigError:
                self.target, self.offset, self.tile = before
                raise
            self.held, self.near, self.doing = None, 0, 'slewing'
        self.bump()
        return self.state()

    def _route(self) -> list:
        """The way there, for the motors: straight, or around the Sun, without winding the cable."""
        t = self.clock()
        ma, mh, _ = self._aim(t + 5)
        na, nh, _ = self._aim(t + 65)
        lash = self.settings['backlash']
        here, up = self.turned, self.motors[1]
        ends = [here + sky.half(ma - self.motors[0]) + k for k in (0, 360, -360)]
        ends = sorted((e for e in ends if abs(e) <= WIND), key=lambda e: abs(e - here)) or [here + sky.half(ma - self.motors[0])]
        sun = self.sun(t)
        for e in ends:
            for mid in ([], [(here, mh)], [(e, up)]):
                way = [*mid, (e, mh)]
                if not self._way_burns([(here, up), *way], sun):
                    if lash:                                       # arrive in the direction it will track: no slack in the gears
                        way[-1:] = [(e - math.copysign(lash, sky.half(na - ma)), mh - math.copysign(lash, nh - mh))]
                    return way + [None]                            # None: the target itself, as it moves
        raise RigError('the way there passes too close to the Sun')

    def _way_burns(self, points, sun) -> bool:
        if not sun or self.filter or sun['alt'] < -1:
            return False
        base = self.motors[0] - self.turned
        first = True
        for (a0, h0), (a1, h1) in zip(points, points[1:]):
            n = max(2, int(max(abs(a1 - a0), abs(h1 - h0))))
            k = max(abs(a1 - a0), abs(h1 - h0)) or 1
            for i in range(n + 1):                                 # both axes at full speed: the shorter one ends first
                d = k * i / n
                a = a0 + math.copysign(min(d, abs(a1 - a0)), a1 - a0)
                h = h0 + math.copysign(min(d, abs(h1 - h0)), h1 - h0)
                if first and i == 0 and self._burns(*self.align.sky((base + a) % 360, h), sun):
                    return False                                   # already too close: any way out is good
                if self._burns(*self.align.sky((base + a) % 360, h), sun):
                    return True
            first = False
        return False

    def hold(self, x: float, y: float, speed: int = 3) -> dict:
        """A direction is held (right and up are 1); said again and again while it is."""
        self._need()
        x, y = max(-1.0, min(1.0, float(x))), max(-1.0, min(1.0, float(y)))
        with self.cond:
            if self.job and self.job['kind'] == 'mosaic' and self.job['state'] == 'running':
                raise RigError('a mosaic is being taken: pause it first')
            if not x and not y:
                if self.held and self.doing == 'tracking':
                    self._let_go()
                self.held = None
                if self.doing == 'moving':
                    self._halt()
            else:
                self.held = {'x': x, 'y': y, 'speed': SPEEDS.get(int(speed), 600), 'until': time.monotonic() + HOLD}
                if self.target and (self.doing == 'tracking' or self.doing == 'slewing' and not self.path):
                    self.doing = 'tracking'                        # it goes on following, moved aside
                    self.held['speed'] = min(3600, self.held['speed'])
                else:
                    self.doing, self.path, self.target = 'moving', [], None
            self.cond.notify_all()
        return {'doing': self.doing}

    def _let_go(self):
        """The arrows are released while it follows: it stays where it is now beside the target, it does not catch up."""
        look = self.looks_at()
        if look and self.held['speed'] >= 600:
            o = sky.resolve(self.target, self.place['lat'], self.place['lon'], self.clock())
            self.offset = [sky.half(look[0] - o['az']) * max(0.08, sky.cos(look[1])) - self.tile[0], look[1] - o['alt'] - self.tile[1]]

    def _halt(self):
        """Both motors to rest, and the loop with them."""
        self.held, self.path, self.doing = None, [], 'idle'
        if self.mount:
            self.mount.stop()

    def stop(self) -> dict:
        """Everything stops, now."""
        with self.cond:
            if self.job and self.job['state'] == 'running':
                self.job['state'] = 'paused' if self.job['kind'] == 'mosaic' else 'stopped'
                if self.job['kind'] == 'mosaic':
                    self.mosaic['state'] = 'paused'
            self.target = None
            try:
                self._halt()
            except (LinkLost, MountError) as exc:
                self.tell(str(exc), 'warning')
        self.bump()
        return self.state()

    def track(self, on: bool) -> dict:
        """Follow what it looks at now, or stop following."""
        if not on:
            return self.stop()
        self._need(aligned=True)
        az, alt = self.looks_at()
        if self._burns(az, alt):
            raise RigError('it looks too close to the Sun')
        if not self.target:
            t = self.clock()
            ra, dec = sky.equatorial(az, alt, self.place['lat'], self.place['lon'], t)
            a2, d2 = sky.precess(ra, dec, 2 * 946728000 - t)               # back to the catalogue's equator
            self.target = {'ra': a2, 'dec': d2, 'name': 'This part of the sky'}
        self.offset, self.tile, self.doing, self.path = [0.0, 0.0], [0.0, 0.0], 'tracking', []
        self.bump()
        return self.state()

    # ------------------------------------------------------------ aligning
    def north(self) -> dict:
        """The user pointed it north and level."""
        self._need()
        with self.cond:
            self._halt()
            self.target = None
            self.motors = self.mount.position()
            self.align.add(0.0, 0.0, *self.motors, 'North, level', rough=True, at=self.clock())
        self.save()
        self.bump()
        return self.state()

    def sight(self, target: dict | None = None) -> dict:
        """The target (or another object) is in the middle now."""
        self._need()
        if not self.place:
            raise RigError('say where you are first')
        want = target or self.target
        if not want or 'az' in want and 'id' not in want:
            raise RigError('which object is in the middle?')
        o = sky.resolve(want, self.place['lat'], self.place['lon'], self.clock())
        if o['alt'] < -1:
            raise RigError(f"{o['name']} is below the horizon now")
        if o['kind'] == 'sun' and not self.filter:
            raise RigError('confirm the solar filter first')
        with self.cond:
            self.motors = self.mount.position()
            old = self.align.sky(*self.motors) if self.align.sights else None
            self.align.add(o['az'], o['alt'], *self.motors, o['name'], at=self.clock())
            if self.target:
                self.offset, self.tile = [0.0, 0.0], [0.0, 0.0]
            if want is target or self.doing in ('idle', 'moving'):
                self.target = {k: want[k] for k in ('id', 'ra', 'dec', 'name') if k in want}
                self.doing, self.path, self.held = 'tracking', [], None
        moved = sky.separation(*old, o['az'], o['alt']) if old else 0
        self.save()
        self.bump()
        return dict(self.state(), corrected=round(moved, 2))

    def unalign(self) -> dict:
        self.stop() if self.mount else None
        self.align = Alignment()
        self.save()
        self.bump()
        return self.state()

    def confirm_filter(self, on: bool) -> dict:
        self.filter = bool(on)
        if not on and self.target and self.target.get('id') == 'Sun':
            self.stop()
        self.bump()
        return self.state()

    # ------------------------------------------------------------ the loop
    def _loop(self, run: int):
        lost_at, tries = None, 0
        while self.run == run:
            t0 = time.monotonic()
            m = self.mount
            if m is None:
                return
            try:
                self._step(m)
                lost_at = None
            except (LinkLost, MountError) as exc:
                now = time.monotonic()
                if self.run != run:
                    return
                if isinstance(exc, MountError) and tries < 3:
                    tries += 1                                     # a garbled answer: once more
                    time.sleep(self.tick)
                    continue
                if lost_at is None:
                    lost_at = now
                    with self.cond:
                        self.link.update(state='lost', error=str(exc))
                        self.off_by = None
                    self.tell(str(exc), 'warning')
                if now - lost_at > 600:
                    self.disconnect()
                    return
                self._again(m, run, lost_at)
                if self.run != run:
                    return
                continue
            tries = 0
            busy = self.doing != 'idle'
            with self.cond:
                self.cond.wait_for(lambda: self.run != run or not busy and self.doing != 'idle', max(0.01, self.tick * (1 if busy else 4) - (time.monotonic() - t0)))

    def _again(self, m: Mount, run: int, lost_at: float):
        """The mount does not answer: open its port again, and go on if it is where it was."""
        try:
            m.link.close()
        except Exception:
            pass
        time.sleep(min(3.0, self.tick * 10))
        if self.run != run:
            return
        was, doing = self.motors, self.doing
        try:
            self._start(self.link['where'], again=True)            # a new loop takes over
        except (LinkLost, MountError, RigError):
            return
        same = was and self.motors and sky.separation(*was, *self.motors) < 5
        with self.cond:
            if doing == 'tracking' and self.target and self.align.sights and same and time.monotonic() - lost_at < 60:
                self.doing = 'tracking'
                self.tell('Connected again, and still following')
            else:
                self.doing, self.path, self.target = 'idle', [], None
                self.tell('Connected again')

    def _step(self, m: Mount):
        with self.cond:
            pos = m.position()
            d = sky.half(pos[0] - self.motors[0])
            if (abs(d) > 40 or abs(pos[1] - self.motors[1]) > 40) and self.link['state'] == 'on':
                self.motors = pos
                self.align = Alignment()
                self.target = None
                self._halt()
                self.tell('The mount lost its position (a power cut, or a cable that came loose): align again', 'warning')
                return
            self.turned += d
            moved = abs(d) + abs(pos[1] - self.motors[1]) > 1e-5
            self.motors = pos
            doing = self.doing
            if doing == 'idle':
                self._guard(m, None)
                if moved:
                    self.bump()
                return
            self._guard(m, 30.0 if doing == 'tracking' and not self.held else 2.0)
            look = self.looks_at()
            sun = self.sun() if self.place else None
            if doing == 'moving':
                h = self.held
                if not h or time.monotonic() > h['until']:
                    self._halt()
                    self.bump()
                    return
                self._drive(m, h['x'] * h['speed'], h['y'] * h['speed'], look, sun)
            else:
                self._follow(m, doing, look, sun)
            self.bump()

    def _drive(self, m, raz, ralt, look, sun):
        """Both rates, unless they lead somewhere the telescope must not go."""
        s = self.settings
        alt = look[1] if look else None
        if alt is not None and (alt >= s['high'] and ralt > 0 or alt <= s['low'] and ralt < 0):
            ralt = 0
            if not raz:
                self._halt()
                self.tell(f"That is {'the highest' if alt >= s['high'] else 'the lowest'} it may look (Settings)", 'warning')
                return
        if abs(self.turned) > WIND + 40 and raz * self.turned > 0:
            raz = 0
            self.tell('The base turned nearly once around: turn it back, or the cable winds up', 'warning')
        if look and sun and not self.filter and sun['alt'] > -1:
            ahead = 1.5
            nxt = self.align.sky((self.motors[0] + raz * ahead / 3600) % 360, self.motors[1] + ralt * ahead / 3600)
            now, then = sky.separation(*look, sun['az'], sun['alt']), sky.separation(*nxt, sun['az'], sun['alt'])
            if then < SUN_KEEP and then <= now:
                self.target = None
                self._halt()
                self._end_job('stopped')
                self.tell('Stopped: the Sun is too close. Without a solar filter it burns eyes and cameras at once.', 'danger')
                return
        m.turn(AZ, raz)
        m.turn(ALT, ralt)

    def _follow(self, m, doing, look, sun):
        t = self.clock()
        h = self.held
        if h:
            if time.monotonic() > h['until']:
                self._let_go()
                self.held = None
            else:                                                  # fine moves while it follows
                self.offset[0] += h['x'] * h['speed'] / 3600 * self.tick
                self.offset[1] += h['y'] * h['speed'] / 3600 * self.tick
        ma, mh, o = self._aim(t)
        s = self.settings
        if doing == 'tracking' and not s['low'] - 0.5 <= o['look_alt'] <= s['high'] + 0.5:
            self.target = None
            self._halt()
            self._end_job('stopped')
            self.tell(f"{o['name']} went {'too low' if o['look_alt'] < s['low'] else 'too high'}: stopped following", 'warning')
            return
        na, nh, _ = self._aim(t + 2)
        faz, falt = sky.half(na - ma) * 1800, (nh - mh) * 1800         # how fast the target itself moves, arcseconds a second
        way = self.path[0] if self.path else None
        if way:
            eaz, ealt, faz, falt = way[0] - self.turned, way[1] - self.motors[1], 0.0, 0.0
        else:
            eaz, ealt = sky.half(ma - self.motors[0]), mh - self.motors[1]
            if doing == 'slewing' and abs(self.turned + eaz) > WIND + 60:
                eaz += -360 if eaz > 0 else 360
        off = math.hypot(eaz * max(0.05, sky.cos(o['alt'])), ealt)
        self.off_by = None if way else round(off * 60, 2)
        if way and off < 0.12:
            self.path.pop(0)
            return self._follow(m, doing, look, sun)
        if doing == 'slewing' and not way:
            self.path = []
            self.near = self.near + 1 if off < 0.02 else 0
            if self.near >= 3:
                self.doing = 'tracking'
        elif doing == 'tracking' and off > 3 and not self.held:
            self.doing = 'slewing'

        def rate(e, f):
            a = abs(e)
            v = 9900 if a > 7 else 5400 if a > 2.6 else 2700 if a > 1.1 else min(1500.0, a * 3600 * (0.9 if a > 0.004 else 0.5))
            return math.copysign(v, e) + f
        self._drive(m, rate(eaz, faz), rate(ealt, falt), look, sun)

    # ------------------------------------------------------------ jobs: centring and mosaics
    def _end_job(self, state: str):
        if self.job and self.job['state'] == 'running':
            self.job['state'] = state
            if self.job['kind'] == 'mosaic' and self.mosaic:
                self.mosaic['state'] = 'paused' if state in ('stopped', 'paused') else state

    def _going(self, job) -> bool:
        return self.job is job and job['state'] == 'running'

    def _rest(self, job, off: float = 0.6, seconds: float = 45, still: float = 0.8):
        """Wait until it follows steadily (within ``off`` arcminutes)."""
        end, since = time.monotonic() + seconds, None
        while self._going(job):
            ok = self.link['state'] == 'on' and self.doing == 'tracking' and self.off_by is not None and self.off_by < off
            since = (since or time.monotonic()) if ok else None
            if since and time.monotonic() - since >= still:
                return True
            if self.link['state'] == 'lost' or self.doing == 'idle':
                raise RigError('the telescope stopped')
            if time.monotonic() > end:
                raise RigError('the telescope does not settle on the target')
            time.sleep(min(0.1, self.tick))
        return False

    def view_size(self) -> dict:
        """How much sky the picture shows, in degrees: {w, h, how}."""
        s = self.settings
        shape = self.camera.shape() or s['shape']
        m = self.keep.get('scale')
        if s['way'] == 'measured' and m:
            w = m['view']
        elif s['way'] == 'given' and s['view']:
            w = s['view']
        elif s['way'] == 'camera' and s['sensor']:
            w = 2 * math.degrees(math.atan(s['sensor'] / 2 / s['focal']))
        else:                                                      # a phone behind an eyepiece: its own view, divided by the magnification
            w = 2 * math.degrees(math.atan(math.tan(math.radians(s['phone_view'] / 2)) / (s['focal'] / s['eyepiece'])))
            w /= self.camera.zoom()
        return {'w': round(w, 4), 'h': round(w * shape, 4), 'how': s['way']}

    def centre(self) -> dict:
        """Bring what the camera sees to the middle, by small moves whose effect is watched; the size of the view and how
        the camera is turned are learned on the way."""
        self._need(aligned=True)
        if self.doing != 'tracking':
            raise RigError('go to an object first')
        if not self.camera.sees():
            raise RigError('the camera does not see an object to centre')
        with self.cond:
            if self.job and self.job['state'] == 'running':
                raise RigError('something else is running: stop it first')
            job = self.job = {'kind': 'centre', 'state': 'running', 'step': 'Looking which way the picture moves'}
        threading.Thread(target=self._centre, args=(job,), daemon=True, name='telescope-centre').start()
        self.bump()
        return self.state()

    def _seen(self, job, after: float) -> np.ndarray:
        """Where the object is in the picture (in widths of it, from the middle), looked at after a moment."""
        end = time.monotonic() + 6
        while self._going(job) and time.monotonic() < end:
            p = self.camera.sees(after)
            if p:
                return np.array([p['x'] - 0.5, (p['y'] - 0.5) * (self.camera.shape() or 0.5625)])
            time.sleep(0.05)
        raise RigError('the object left the picture')

    def _shift(self, job, dx, dy):
        with self.cond:
            self.offset[0] += dx
            self.offset[1] += dy
        time.sleep(self.tick * 2)
        if not self._rest(job, off=0.12, still=0.4):
            raise RigError('stopped')
        time.sleep(min(1.0, self.tick * 5))
        return self._seen(job, time.monotonic())

    def _centre(self, job):
        start = list(self.offset)
        try:
            p0 = self._seen(job, time.monotonic())
            M = None
            k = self.keep.get('scale')
            if k and k.get('way') == [self.settings['way'], self.camera.zoom(), self.camera.client]:
                M = np.array(k['m'])
            if M is None:
                cols = []
                for axis in (0, 1):
                    step, tries = max(0.004, min(0.1, 0.06 * self.view_size()['w'])), 0
                    while True:
                        dx, dy = (step, 0) if axis == 0 else (0, step)
                        try:
                            p1 = self._shift(job, dx, dy)
                        except RigError:                             # out of the picture: back, and the other way
                            tries += 1
                            if tries > 2 or not self._going(job):
                                raise
                            self._shift(job, -dx, -dy)
                            step = -step / 2
                            continue
                        moved = float(np.hypot(*(p1 - p0)))
                        if moved >= 0.04 or abs(step) > 0.6:
                            break
                        p0, step = p1, step * min(4.0, max(1.6, 0.07 / max(moved, 0.004)))
                    cols.append((p1 - p0) / step)
                    p0 = p1
                M = np.stack(cols, axis=1)
                if abs(np.linalg.det(M)) < 0.05 * np.linalg.norm(M[:, 0]) * np.linalg.norm(M[:, 1]) or np.linalg.norm(M) < 0.05:
                    raise RigError('the picture did not follow the moves: is it a reflection, or a dirty sensor?')
            job['step'] = 'Centring'
            self.bump()
            for _ in range(6):
                if np.hypot(*p0) < 0.025:
                    break
                d = -np.linalg.solve(M, p0)
                size = float(np.hypot(*d))
                d *= min(1.0, 1.5 / max(size, 1e-6))
                p0 = self._shift(job, float(d[0]), float(d[1]))
            else:
                raise RigError('it could not be centred: try with the arrows')
            view = 2 / (np.linalg.norm(M[:, 0]) + np.linalg.norm(M[:, 1]))
            self.keep['scale'] = {'m': M.tolist(), 'view': round(float(view), 4), 'way': [self.settings['way'], self.camera.zoom(), self.camera.client]}
            if self._going(job):
                self.sight()
                job.update(state='done', step='Centred')
                self.tell('Centred, and the alignment is better now')
        except (RigError, LinkLost, MountError, np.linalg.LinAlgError) as exc:
            if self._going(job):
                self.offset = start
                job.update(state='failed', step=str(exc))
                self.tell(str(exc), 'warning')
        self.bump()

    def plan(self, d: dict) -> dict:
        """The panels of a mosaic: {target, overlap (%), width, height (degrees, 0: the size of the object)}."""
        target = d.get('target') or self.target or {'id': 'Moon'}
        if not self.place:
            raise RigError('say where you are first')
        o = sky.resolve(target, self.place['lat'], self.place['lon'], self.clock())
        v = self.view_size()
        over = min(60.0, max(5.0, float(d.get('overlap') or 25))) / 100
        round_ = not d.get('width') and o['kind'] in ('moon', 'sun', 'planet')
        w = float(d.get('width') or 0) or max(o.get('size') or 0, 0.01) * 1.08
        h_ = float(d.get('height') or 0) or w
        if w > 20 or h_ > 20:
            raise RigError('a mosaic covers at most 20 degrees')
        sw, sh = v['w'] * (1 - over), v['h'] * (1 - over)
        nx, ny = max(1, math.ceil((w - v['w']) / sw - 1e-6) + 1), max(1, math.ceil((h_ - v['h']) / sh - 1e-6) + 1)
        if nx * ny > 400:
            raise RigError(f'that is {nx * ny} panels: the view is too small for it. Check the size of the view, or use an eyepiece with less magnification')
        turn = 0.0
        k = self.keep.get('scale')
        if k and self.settings['way'] == 'measured':                 # the camera is turned: so is the grid
            m = np.array(k['m'])
            turn = float(np.degrees(np.arctan2(m[1, 0], m[0, 0])))
            turn = (turn + 90) % 180 - 90
        c, s_ = sky.cos(turn), sky.sin(turn)
        panels = []
        for r in range(ny):
            cols = range(nx) if r % 2 == 0 else range(nx - 1, -1, -1)        # back and forth: short moves
            for q in cols:
                x, y = (q - (nx - 1) / 2) * sw, ((ny - 1) / 2 - r) * sh
                if round_ and math.hypot(max(0, abs(x) - v['w'] / 2), max(0, abs(y) - v['h'] / 2)) > w / 2:
                    continue                                           # only sky there
                panels.append({'i': len(panels), 'row': r, 'col': q, 'x': round(c * x + s_ * y, 5), 'y': round(-s_ * x + c * y, 5), 'state': 'waiting', 'takes': 0})
        sec = float(d.get('seconds') or 8)
        settle = float(d['settle']) if d.get('settle') is not None else self.settings['settle']
        return {'target': target, 'name': o['name'], 'overlap': round(over * 100), 'width': round(w, 4), 'height': round(h_, 4), 'view': v, 'rows': ny, 'cols': nx, 'turn': round(turn, 1),
                'panels': panels, 'seconds': sec, 'settle': settle, 'send': d.get('send', True) is not False, 'keep': bool(d.get('keep')), 'minutes': round(len(panels) * (sec + settle + 6) / 60, 1)}

    def start_mosaic(self, d: dict) -> dict:
        self._need(aligned=True)
        if self.align.quality == 'rough':
            raise RigError('centre the object once first, so the panels fall where they should')
        self.camera.need()
        p = self.plan(d)
        with self.cond:
            if self.job and self.job['state'] == 'running':
                raise RigError('something else is running: stop it first')
            self.mosaic = dict(p, id=time.strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(2), state='running', made=self.clock(), at=0, step='', picture='')
        return self._run_mosaic()

    def _run_mosaic(self) -> dict:
        job = self.job = {'kind': 'mosaic', 'state': 'running', 'step': ''}
        self.mosaic['state'] = 'running'
        self.save()
        threading.Thread(target=self._mosaic, args=(job,), daemon=True, name='telescope-mosaic').start()
        self.bump()
        return self.state()

    def mosaic_do(self, what: str, panel=None) -> dict:
        m = self.mosaic
        if not m:
            raise RigError('there is no mosaic')
        if what == 'pause':
            with self.cond:
                self._end_job('paused')
            self.camera.order('stop')
        elif what in ('resume', 'redo'):
            if self.job and self.job['state'] == 'running':
                raise RigError('it is already running')
            if what == 'redo':
                m['panels'][int(panel)]['state'] = 'waiting'
            self._need(aligned=True)
            self.camera.need()
            return self._run_mosaic()
        elif what == 'close':
            with self.cond:
                self._end_job('stopped')
                self.mosaic = None
                self.tile = [0.0, 0.0]
            self.save()
        else:
            raise RigError('pause, resume, redo or close')
        self.bump()
        return self.state()

    def _mosaic(self, job):
        m = self.mosaic
        try:
            same = self.target and {k: self.target.get(k) for k in ('id', 'ra', 'dec')} == {k: m['target'].get(k) for k in ('id', 'ra', 'dec')}
            if not same or self.doing not in ('tracking', 'slewing'):
                self.goto(m['target'], sure=True)
            for p in m['panels']:
                if p['state'] == 'done':
                    continue
                if not self._going(job):
                    return
                m['at'], p['state'] = p['i'], 'moving'
                self._stage(m, job, 'Moving')
                with self.cond:
                    self.tile = [p['x'], p['y']]
                if not self._rest(job, seconds=180):
                    p['state'] = 'waiting'
                    return
                p['state'] = 'taking'
                self._stage(m, job, 'Taking')
                n = self.camera.order('record', seconds=m['seconds'], settle=m['settle'], mosaic=m['id'], panel=p['i'], send=m['send'], keep=m['keep'], target=m['name'])
                end = time.monotonic() + m['settle'] + m['seconds'] * 2 + 60
                while self._going(job):
                    t = self.camera.taken(n)
                    if t:
                        if t.get('error'):
                            raise RigError('the camera could not record: ' + t['error'])
                        p.update(state='done', takes=p['takes'] + 1, sharp=t.get('sharp'), sent=t.get('sent', 0))
                        break
                    if not self.camera.there():
                        raise RigError('the camera’s device went away: open Mona on it again, then resume')
                    if self.link['state'] == 'lost' or self.doing != 'tracking':
                        raise RigError('the telescope stopped')
                    if time.monotonic() > end:
                        raise RigError('the camera did not finish')
                    time.sleep(0.05)
                else:
                    p['state'] = 'waiting'
                    return
                self.save()
            with self.cond:
                self.tile = [0.0, 0.0]
            job['state'] = m['state'] = 'done'
            self._stage(m, job, '')
            self.tell(f"The mosaic is complete: {len(m['panels'])} panels")
        except (RigError, LinkLost, MountError) as exc:
            for p in m['panels']:
                if p['state'] in ('moving', 'taking'):
                    p['state'] = 'waiting'
            if self._going(job):
                job['state'] = m['state'] = 'paused'
                self._stage(m, job, str(exc))
                self.tell(f'The mosaic is paused: {exc}', 'warning')
        finally:
            for p in m['panels']:
                if p['state'] in ('moving', 'taking'):
                    p['state'] = 'waiting'
            self.save()
            self.bump()

    def _stage(self, m, job, text):
        m['step'] = job['step'] = text
        self.bump()

    # ------------------------------------------------------------ what a page is told
    def state(self, client: str = '') -> dict:
        with self.cond:
            look = self.looks_at()
            out = {'rev': self.rev, 'time': self.clock(), 'link': dict(self.link), 'place': self.place, 'settings': self.settings,
                   'align': {'quality': self.align.quality, 'error': self.align.error, 'sights': [{k: s[k] for k in ('name', 'rough', 'at')} for s in self.align.sights]},
                   'doing': self.doing, 'off_by': self.off_by, 'filter': self.filter, 'said': self.said, 'job': dict(self.job) if self.job else None,
                   'mosaic': self.mosaic, 'camera': self.camera.public(), 'mail': self.camera.mail(client) if client else [], 'view': self.view_size(), 'scale': bool(self.keep.get('scale'))}
            if self.target and self.place:
                o = sky.resolve(self.target, self.place['lat'], self.place['lon'], self.clock())
                out['target'] = {**self.target, 'name': o['name'], 'kind': o['kind'], 'az': round(o['az'], 3), 'alt': round(o['alt'], 3), 'size': o.get('size', 0)}
            if look:
                ra, dec = sky.equatorial(*look, self.place['lat'], self.place['lon'], self.clock()) if self.place else (None, None)
                out['look'] = {'az': round(look[0], 3), 'alt': round(look[1], 3), 'ra': ra and round(ra, 4), 'dec': dec and round(dec, 4)}
            if self.place:
                s = self.sun()
                out['sun'] = {'az': round(s['az'], 1), 'alt': round(s['alt'], 1), 'up': s['alt'] > -1}
            return out

    def wait(self, rev: int, client: str = '', seconds: float = 10.0) -> dict:
        with self.cond:
            self.cond.wait_for(lambda: self.rev != rev, seconds)
        return self.state(client)

    def shutdown(self):
        """The engine stops: the mount must not go on turning."""
        self.disconnect(quiet=True)


class Camera:
    """The device whose camera looks through the telescope: what it can do and does, and the orders it is given. Its
    videos stay on it."""
    QUIET = 8.0

    def __init__(self, rig: Rig):
        self.rig = rig
        self.client = ''
        self.data: dict = {}
        self.at = 0.0
        self.seen_at = 0.0
        self.orders: list[dict] = []
        self.n = int(time.time() * 10) % 10 ** 9
        self.results: dict[int, dict] = {}
        self.post: dict[str, list] = {}
        self.watchers: dict[str, float] = {}
        self.frame = (0, b'', 0.0)
        self.last = None
        self.takes: list[dict] = rig.keep.setdefault('takes', [])

    def there(self) -> bool:
        return bool(self.client) and time.monotonic() - self.at < self.QUIET

    def need(self):
        if not self.there():
            raise RigError('no camera: open Astrophoto › Telescope on the device that looks through the telescope, and start its camera')

    def shape(self) -> float | None:
        w, h = self.data.get('width'), self.data.get('height')
        return h / w if w and h else None

    def zoom(self) -> float:
        try:
            return max(0.2, float((self.data.get('settings') or {}).get('zoom') or 1))
        except (TypeError, ValueError):
            return 1.0

    def sees(self, after: float = 0) -> dict | None:
        """The object in its picture, if it was looked at after that moment."""
        p = self.data.get('seen')
        return p if self.there() and p and self.seen_at > (after or time.monotonic() - 2) else None

    def order(self, do: str, **more) -> int:
        self.need()
        if do == 'stack':                                          # how the picture was turned then, to add runs up
            t = next((t for t in self.takes if t['id'] == more.get('take')), {})
            more['options'] = {**(more.get('options') or {}), **({'angle': t['angle']} if 'angle' in t else {})}
        if do == 'record' and not more.get('target') and self.rig.target and self.rig.place:
            more['target'] = sky.resolve(self.rig.target, self.rig.place['lat'], self.rig.place['lon'], self.rig.clock())['name']
        with self.rig.cond:
            self.n += 1
            self.orders = (self.orders + [dict(more, n=self.n, do=do)])[-40:]
            self.rig.cond.notify_all()
            return self.n

    def taken(self, n: int) -> dict | None:
        return self.results.get(n)

    def report(self, client: str, d: dict, done: int, wait: float = 1.0) -> dict:
        """The camera's device says how it is, and gets its orders."""
        if not client:
            raise RigError('which device?')
        with self.rig.cond:
            now = time.monotonic()
            if self.client != client:
                if self.there() and not d.get('take_over'):
                    raise RigError(f"{self.data.get('name') or 'Another device'} is the camera now")
                self.client, self.data, self.orders = client, {}, []
                done = self.n
            if d.get('bye'):
                self.client, self.data, self.at = '', {}, 0
                self.rig.bump()
                return {'orders': [], 'relay': False, 'n': self.n}
            keep = {k: d[k] for k in ('name', 'state', 'left', 'seconds', 'fps', 'width', 'height', 'settings', 'can', 'devices', 'device', 'seen', 'light', 'free', 'battery', 'hidden', 'formats',
                                      'format', 'auto', 'note', 'phone') if k in d}
            keep.pop('take_over', None)
            changed = any(self.data.get(k) != v for k, v in keep.items())
            self.data.update(keep)
            if 'seen' in d:
                self.seen_at = now
            self.at = now
            for r in d.get('results') or []:
                self.results[int(r['n'])] = r
                self.results = dict(sorted(self.results.items())[-60:])
                if r.get('take'):
                    self._took(r['take'])
            if changed or d.get('results'):
                self.rig.bump()
            self.rig.cond.wait_for(lambda: any(o['n'] > done for o in self.orders) or self.client != client, min(2.0, wait))
            self.at = time.monotonic()
            if self.client != client:
                raise RigError('another device is the camera now')
            return {'orders': [o for o in self.orders if o['n'] > done], 'relay': any(now - t < 4 for t in self.watchers.values()), 'n': self.n}

    def _took(self, t: dict):
        look, target = self.rig.looks_at(), self.rig.target
        keep = {k: t[k] for k in ('id', 'name', 'seconds', 'frames', 'fps', 'bytes', 'format', 'width', 'height', 'sharp', 'mosaic', 'panel', 'settings') if k in t}
        keep.update(at=self.rig.clock(), device=self.data.get('name', ''), client=self.client, target=t.get('target') or (sky.lookup(target['id'])['name'] if target and target.get('id') else (target or {}).get('name', '')),
                    alt=round(look[1], 1) if look else None)
        if target and self.rig.place and 'az' not in target:
            keep['angle'] = round(sky.field_angle(target, self.rig.place['lat'], self.rig.place['lon'], self.rig.clock() - float(t.get('seconds') or 0) / 2), 2)
        self.takes[:] = [x for x in self.takes if x['id'] != keep.get('id')][-199:] + [keep]
        self.last = keep
        self.rig.save()

    def forget(self, take: str):
        self.takes[:] = [x for x in self.takes if x['id'] != take]
        self.rig.save()
        self.rig.bump()

    # ---- the live picture: straight between the devices when they can, else through Mona
    def send(self, sender: str, to: str, data):
        with self.rig.cond:
            if to == 'camera':
                self.order('signal', sender=sender, data=data)
            else:
                self.post.setdefault(to, []).append(data)
                self.post = {k: v[-60:] for k, v in list(self.post.items())[-12:]}
                self.rig.bump()

    def mail(self, client: str) -> list:
        return self.post.pop(client, [])

    def put_frame(self, client: str, data: bytes):
        if client != self.client or not data.startswith(b'\xff\xd8') or len(data) > 4_000_000:
            raise RigError('this is not the camera')
        with self.rig.cond:
            self.frame = (self.frame[0] + 1, data, time.monotonic())
            self.rig.cond.notify_all()

    def get_frame(self, client: str, after: int, wait: float = 3.0) -> tuple[int, bytes] | None:
        with self.rig.cond:
            self.watchers = {k: v for k, v in self.watchers.items() if time.monotonic() - v < 10}
            self.watchers[client or 'someone'] = time.monotonic()
            self.rig.cond.wait_for(lambda: self.frame[0] > after and time.monotonic() - self.frame[2] < 3, wait)
            return self.frame[:2] if self.frame[0] > after and time.monotonic() - self.frame[2] < 6 else None

    def public(self) -> dict | None:
        if not self.there():
            return None
        return dict(self.data, client=self.client, takes=len(self.takes), last=self.last)
