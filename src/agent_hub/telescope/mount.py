"""The mount (0.31): the serial protocol of the hand controller, the links that carry it, and a simulator.

The hand controller answers every command with a fixed number of bytes and '#'. Mona uses few of them: ``K`` (are you
there), ``V`` and ``m`` (version and model), ``J`` (aligned?), ``T`` (its own tracking, turned off: Mona tracks by
herself), and ``P``, which passes a message to the motor of one axis: read its position, move at a rate. So nothing
depends on the hand controller being aligned, and every move is watched and can be stopped.

A *link* carries bytes: ``xfer(data, n)`` sends ``data`` and returns the ``n`` bytes that answer. It may be this
computer's USB port, a serial port on the network, or a port of another device (``pipe.py``).
"""
from __future__ import annotations

import socket
import threading
import time

from .bridge import PortError, SerialPort

AZ, ALT = 16, 17
TURN = 1 << 24                            # the motors count a full turn in 24 bits
MODELS = {1: 'GPS', 3: 'i-Series', 4: 'i-Series SE', 5: 'CGE', 6: 'Advanced GT', 7: 'SLT', 9: 'CPC', 10: 'GT', 11: '4/5 SE', 12: '6/8 SE', 14: 'CGEM', 20: 'AVX', 22: 'Evolution'}
EQUATORIAL = {5, 6, 13, 14, 20, 23, 24}
FULL = 3.0                                # degrees a second Mona counts on at full speed


class LinkLost(RuntimeError):
    """Nothing answers any more: the cable, the power or the device that lends its port."""


class MountError(RuntimeError):
    pass


# ================================================================ links
class SerialLink:
    """A USB port of this computer (bridge.py)."""

    def __init__(self, port: str):
        try:
            self.p = SerialPort(port)
        except PortError as exc:
            raise (MountError if exc.fix else LinkLost)(str(exc)) from exc

    def xfer(self, data: bytes, n: int, timeout: float = 3.5) -> bytes:
        try:
            return self.p.xfer(data, n, timeout)
        except PortError as exc:
            raise LinkLost(str(exc)) from exc

    def close(self):
        self.p.close()


class NetLink:
    """A serial port put on the network by a small box (raw TCP: ser2net, an ESP32 …): host:port."""

    def __init__(self, address: str):
        host, _, port = address.rpartition(':')
        try:
            self.s = socket.create_connection((host.strip('[]'), int(port)), timeout=5)
        except ValueError as exc:
            raise MountError('write the address as name:port, for example 192.168.1.20:4000') from exc
        except OSError as exc:
            raise LinkLost(f'nothing answers at {address}') from exc
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def xfer(self, data, n, timeout=3.5):
        try:
            self.s.setblocking(False)
            try:
                while self.s.recv(256):
                    pass
            except (BlockingIOError, InterruptedError):
                pass
            self.s.settimeout(timeout)
            self.s.sendall(data)
            out, end = b'', time.monotonic() + timeout
            while len(out) < n and time.monotonic() < end:
                self.s.settimeout(max(0.01, end - time.monotonic()))
                got = self.s.recv(n - len(out))
                if not got:
                    raise LinkLost('the network box closed the line')
                out += got
            return out
        except TimeoutError:
            return out if 'out' in locals() else b''
        except OSError as exc:
            raise LinkLost('the network box does not answer') from exc

    def close(self):
        self.s.close()


# ================================================================ the protocol
def pass_on(axis: int, cmd: int, *data: int, back: int = 0) -> bytes:
    d = (list(data) + [0, 0, 0])[:3]
    return bytes([ord('P'), 1 + len(data), axis, cmd, *d, back])


def rate_frame(axis: int, arcsec: float) -> bytes:
    """Move an axis at a rate, in arcseconds a second."""
    v = min(0xFFFF, int(round(abs(arcsec) * 4)))
    return pass_on(axis, 6 if arcsec >= 0 else 7, v >> 8, v & 255)


def button_frame(axis: int, speed: int) -> bytes:
    """Move an axis like its button on the hand controller: speed -9 to 9."""
    return pass_on(axis, 36 if speed >= 0 else 37, min(9, abs(int(speed))))


STOP = [button_frame(AZ, 0), button_frame(ALT, 0)]


class Mount:
    def __init__(self, link):
        self.link = link
        self.lock = threading.RLock()
        self.info: dict = {}
        self.sent = {AZ: None, ALT: None}
        self.sent_at = {AZ: 0.0, ALT: 0.0}
        self.reads = 'motors'

    def ask(self, data: bytes, n: int, timeout: float = 3.5, tries: int = 2) -> bytes:
        """The ``n`` bytes of the answer, without their '#'."""
        with self.lock:
            for k in range(tries):
                got = self.link.xfer(data, n + 1, timeout)
                if len(got) == n + 1 and got[-1:] == b'#':
                    return got[:-1]
            if not got:
                raise LinkLost('the mount does not answer: is it switched on, and the cable in the hand controller?')
            raise MountError('the mount answered something unexpected')

    def hello(self) -> dict:
        """Is it a mount, and which one? Its own tracking is turned off."""
        if self.ask(b'Kx', 1, 2.0) != b'x':
            raise MountError('what is plugged in there is not a telescope mount')
        v = self.ask(b'V', 2)
        try:
            model = self.ask(b'm', 1)[0]
        except MountError:
            model = 0
        info = {'version': f'{v[0]}.{v[1]}', 'model': model, 'name': MODELS.get(model, 'Motorised mount')}
        if model in EQUATORIAL:
            raise MountError(f'this is an equatorial mount ({info["name"]}): Mona drives mounts that turn in azimuth and altitude')
        try:
            info['aligned'] = self.ask(b'J', 1)[0] == 1
        except MountError:
            info['aligned'] = False
        try:
            self.ask(pass_on(AZ, 1, back=3), 3, 2.5, 1)
        except (MountError, LinkLost):
            self.reads = 'controller'                       # an old controller that does not pass this on
        self.position()
        self.own_tracking(False)
        self.info = info
        return info

    def own_tracking(self, on: bool):
        try:
            self.ask(bytes([ord('T'), 1 if on else 0]), 0)
        except MountError:
            pass

    def position(self) -> tuple[float, float]:
        """Where the motors are, in degrees: (azimuth 0 to 360, altitude -180 to 180)."""
        if self.reads == 'motors':
            a, b = (int.from_bytes(self.ask(pass_on(x, 1, back=3), 3), 'big') for x in (AZ, ALT))
            az, alt = a * 360 / TURN, b * 360 / TURN
        else:
            text = self.ask(b'z', 17).decode('ascii', 'replace')
            try:
                az, alt = (int(x, 16) * 360 / 2 ** 32 for x in text.split(','))
            except ValueError as exc:
                raise MountError('the mount answered something unexpected') from exc
        return az, alt - 360 if alt > 180 else alt

    def turn(self, axis: int, arcsec: float, force: bool = False):
        """Move an axis at a rate (arcseconds a second); fast moves use the controller's own speeds, which it starts and
        stops gently. Sent only when it changes."""
        deg = abs(arcsec) / 3600
        sign = 1 if arcsec >= 0 else -1
        what = ('b', 9 * sign) if deg >= 2.2 else ('b', 8 * sign) if deg >= 1.3 else ('b', 7 * sign) if deg >= 0.7 else ('b', 0) if arcsec == 0 else ('r', round(arcsec, 2))
        last = self.sent[axis]
        now = time.monotonic()
        if not force and last and now - self.sent_at[axis] < 5:
            if last == what or what[0] == last[0] == 'r' and abs(what[1] - last[1]) < max(0.2, abs(what[1]) * 0.004):
                return
        self.ask(button_frame(axis, what[1]) if what[0] == 'b' else rate_frame(axis, what[1]), 0)
        self.sent[axis], self.sent_at[axis] = what, now

    def stop(self):
        with self.lock:
            err = None
            for axis in (AZ, ALT):
                try:
                    self.turn(axis, 0, force=True)
                except Exception as exc:                   # still try the other axis
                    err = exc
            if err:
                raise err

    def close(self, track: bool = False):
        try:
            self.stop()
            if track:
                self.own_tracking(True)
        except Exception:
            pass
        self.link.close()


# ================================================================ a mount without a mount
class Simulator:
    """Answers like a hand controller and turns two motors: for the tests, and to try the screens by day.

    ``north`` and ``lean``: how badly it was set down, in degrees (Mona has to find out)."""
    SPEEDS = {0: 0, 1: 7.5, 2: 15, 3: 60, 4: 120, 5: 240, 6: 960, 7: 3600, 8: 7200, 9: 14400}          # arcseconds a second

    def __init__(self, model=12, aligned=False, clock=time.monotonic, passes=True):
        self.model, self.aligned, self.clock, self.passes = model, aligned, clock, passes
        self.pos = {AZ: 0.0, ALT: 0.0}                   # degrees
        self.speed = {AZ: 0.0, ALT: 0.0}
        self.want = {AZ: 0.0, ALT: 0.0}
        self.at = clock()
        self.dead = False
        self.tracking = 1
        self.log: list[bytes] = []
        self.lock = threading.Lock()

    def _run(self):
        now = self.clock()
        dt = min(2.0, max(0.0, now - self.at))
        self.at = now
        while dt > 0:
            h = min(dt, 0.02)
            for a in (AZ, ALT):
                gap = self.want[a] - self.speed[a]
                self.speed[a] += max(-12000 * h, min(12000 * h, gap))                # it takes a moment to get going
                self.pos[a] = (self.pos[a] + self.speed[a] * h / 3600) % 360
            dt -= h

    def xfer(self, data: bytes, n: int, timeout: float = 3.5) -> bytes:
        with self.lock:
            if self.dead:
                raise LinkLost('the USB cable was unplugged')
            self._run()
            self.log.append(data)
            del self.log[:-400]
            c = data[:1]
            if c == b'K':
                return data[1:2] + b'#'
            if c == b'V':
                return bytes([4, 21]) + b'#'
            if c == b'm':
                return bytes([self.model]) + b'#'
            if c == b'J':
                return bytes([int(self.aligned)]) + b'#'
            if c == b'T':
                self.tracking = data[1]
                return b'#'
            if c == b'z':
                return ('%08X,%08X' % tuple(int(self.pos[a] / 360 * 2 ** 32) & 0xFFFFFFFF for a in (AZ, ALT))).encode() + b'#'
            if c == b'P':
                axis, cmd, d = data[2], data[3], data[4:7]
                if cmd == 1:
                    if not self.passes:
                        return b'#'
                    return int(self.pos[axis] / 360 * TURN).to_bytes(4, 'big')[1:] + b'#'
                if cmd in (6, 7):
                    self.want[axis] = (1 if cmd == 6 else -1) * (d[0] * 256 + d[1]) / 4
                elif cmd in (36, 37):
                    self.want[axis] = (1 if cmd == 36 else -1) * self.SPEEDS[d[0]]
                return b'#'
            return b''

    def close(self):
        pass
