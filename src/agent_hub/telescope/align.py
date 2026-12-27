"""From the sky to the motors (0.31).

Plugging in a mount says nothing of where it looks. Two numbers say where its zero is (azimuth, altitude) and two more how
far its base leans. They come from *sights*: moments when the user had something of known place in the middle.

* set down pointing north and level: a rough start, good to a few degrees — enough to find the Moon
* one object centred: good near that object
* two or more, far apart: the lean is known too, good everywhere
"""
from __future__ import annotations

import numpy as np

from .sky import cos, half, separation, sin, tan


class Alignment:
    def __init__(self, sights: list | None = None):
        self.sights: list[dict] = list(sights or [])
        self.zero = [0.0, 0.0]                              # motors = sky + zero + lean
        self.lean = [0.0, 0.0]
        self.error = None                                   # arcminutes left between the sights and the model
        self.fit()

    def add(self, az: float, alt: float, motor_az: float, motor_alt: float, name: str, rough: bool = False, at: float = 0):
        if rough:
            self.sights = []
        self.sights = [s for s in self.sights if s['name'] != name or separation(s['az'], s['alt'], az, alt) > 12]
        self.sights.append({'az': az, 'alt': alt, 'maz': motor_az, 'malt': motor_alt, 'name': name, 'rough': rough, 'at': at})
        self.sights = self.sights[-12:]
        self.fit()

    @property
    def quality(self) -> str:
        good = [s for s in self.sights if not s['rough']]
        if not self.sights:
            return 'none'
        if not good:
            return 'rough'
        return 'good' if len(good) > 1 and any(separation(a['az'], a['alt'], b['az'], b['alt']) > 15 for a in good for b in good) else 'one'

    def fit(self):
        s = [x for x in self.sights if not x['rough']] or self.sights
        self.lean, self.error = [0.0, 0.0], None
        if not s:
            self.zero = [0.0, 0.0]
            return
        first = half(s[-1]['maz'] - s[-1]['az'])
        daz = [first + half(x['maz'] - x['az'] - first) for x in s]
        dalt = [x['malt'] - x['alt'] for x in s]
        if self.quality != 'good':
            self.zero = [daz[-1], dalt[-1]]
            return
        A, b = [], []
        for x, da, dh in zip(s, daz, dalt):
            c = cos(x['alt'])
            A.append([c, 0, -sin(x['alt']) * sin(x['az']), sin(x['alt']) * cos(x['az'])])
            b.append(da * c)
            A.append([0, 1, -cos(x['az']), -sin(x['az'])])
            b.append(dh)
        for i in range(2):                                  # a base leans little: without proof, not at all
            A.append([0, 0, *(0.02 if i == j else 0 for j in range(2))])
            b.append(0)
        z = np.linalg.lstsq(np.array(A, float), np.array(b, float), rcond=None)[0]
        self.zero, self.lean = [float(z[0]), float(z[1])], [float(z[2]), float(z[3])]
        errs = []
        for x in s:
            a, h = self.motors(x['az'], x['alt'])
            errs.append(separation(a, h, x['maz'], x['malt']) * 60)
        self.error = round(float(np.sqrt(np.mean(np.square(errs)))), 1)

    def motors(self, az: float, alt: float) -> tuple[float, float]:
        """Where the motors must be to look there: (azimuth 0 to 360, altitude)."""
        n, e = self.lean
        t = tan(min(85.0, max(-85.0, alt)))
        return (az + self.zero[0] - t * (n * sin(az) - e * cos(az))) % 360, alt + self.zero[1] - n * cos(az) - e * sin(az)

    def sky(self, motor_az: float, motor_alt: float) -> tuple[float, float]:
        """Where it looks when the motors are there."""
        az, alt = (motor_az - self.zero[0]) % 360, motor_alt - self.zero[1]
        for _ in range(4):
            a, h = self.motors(az, alt)
            az, alt = (az + half(motor_az - a)) % 360, alt + motor_alt - h
        return az, alt
