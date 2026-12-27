"""Where things are in the sky (0.31): the Sun, the Moon and the planets to one or two arcminutes, the Messier objects and
bright stars, for a place and a moment. Standard library only.

The orbits follow Paul Schlyter's method ("How to compute planetary positions", public description), with the main
perturbations of the Moon, Jupiter and Saturn, light time left out. Angles are in degrees; azimuth from north through east.
"""
from __future__ import annotations

import json
import math
import time
from functools import lru_cache
from pathlib import Path

R = math.pi / 180
PLANETS = ('Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune')
SOLAR = ('Moon', 'Sun') + PLANETS
SIDEREAL = 15.041067                 # degrees of sky an hour, and arcseconds a second


def sin(x): return math.sin(x * R)                  # noqa: E704
def cos(x): return math.cos(x * R)                  # noqa: E704
def tan(x): return math.tan(x * R)                  # noqa: E704
def atan2(y, x): return math.atan2(y, x) / R        # noqa: E704
def asin(x): return math.asin(max(-1.0, min(1.0, x))) / R      # noqa: E704


def rev(x: float) -> float:
    return x % 360.0


def half(x: float) -> float:
    """An angle between -180 and 180."""
    return (x + 180.0) % 360.0 - 180.0


def julian(t: float) -> float:
    return t / 86400.0 + 2440587.5


def _d(t: float) -> float:
    return julian(t) + 69 / 86400 - 2451543.5         # days of Schlyter's scale (dynamical time, about 69 s ahead)


def sidereal(t: float, lon: float) -> float:
    """Local sidereal time, in degrees."""
    d = julian(t) - 2451545.0
    T = d / 36525
    return rev(280.46061837 + 360.98564736629 * d + 0.000387933 * T * T + lon)


def tilt(t: float) -> float:
    return 23.4393 - 3.563e-7 * _d(t)


def precess(ra: float, dec: float, t: float) -> tuple[float, float]:
    """From the catalogue (J2000) to the equator of the day."""
    T = (julian(t) - 2451545.0) / 36525
    z1 = (2306.2181 * T + 0.30188 * T * T) / 3600
    z2 = (2306.2181 * T + 1.09468 * T * T) / 3600
    th = (2004.3109 * T - 0.42665 * T * T) / 3600
    a = cos(dec) * sin(ra + z1)
    b = cos(th) * cos(dec) * cos(ra + z1) - sin(th) * sin(dec)
    c = sin(th) * cos(dec) * cos(ra + z1) + cos(th) * sin(dec)
    return rev(atan2(a, b) + z2), asin(c)


def separation(a1, d1, a2, d2) -> float:
    """The angle between two directions (azimuth and altitude, or right ascension and declination)."""
    x = sin(d1) * sin(d2) + cos(d1) * cos(d2) * cos(a1 - a2)
    y = math.hypot(cos(d2) * sin(a2 - a1), cos(d1) * sin(d2) - sin(d1) * cos(d2) * cos(a2 - a1))
    return atan2(y, x)


# ================================================================ the solar system
_ORBITS = {      # N, i, w, a, e, M: each (value, change a day)
    'Mercury': ((48.3313, 3.24587e-5), (7.0047, 5.00e-8), (29.1241, 1.01444e-5), (0.387098, 0), (0.205635, 5.59e-10), (168.6562, 4.0923344368)),
    'Venus': ((76.6799, 2.46590e-5), (3.3946, 2.75e-8), (54.8910, 1.38374e-5), (0.723330, 0), (0.006773, -1.302e-9), (48.0052, 1.6021302244)),
    'Mars': ((49.5574, 2.11081e-5), (1.8497, -1.78e-8), (286.5016, 2.92961e-5), (1.523688, 0), (0.093405, 2.516e-9), (18.6021, 0.5240207766)),
    'Jupiter': ((100.4542, 2.76854e-5), (1.3030, -1.557e-7), (273.8777, 1.64505e-5), (5.20256, 0), (0.048498, 4.469e-9), (19.8950, 0.0830853001)),
    'Saturn': ((113.6634, 2.38980e-5), (2.4886, -1.081e-7), (339.3939, 2.97661e-5), (9.55475, 0), (0.055546, -9.499e-9), (316.9670, 0.0334442282)),
    'Uranus': ((74.0005, 1.3978e-5), (0.7733, 1.9e-8), (96.6612, 3.0565e-5), (19.18171, -1.55e-8), (0.047318, 7.45e-9), (142.5905, 0.011725806)),
    'Neptune': ((131.7806, 3.0173e-5), (1.7700, -2.55e-7), (272.8461, -6.027e-6), (30.05826, 3.313e-8), (0.008606, 2.15e-9), (260.2471, 0.005995147)),
}
_WIDE = {'Mercury': 6.74, 'Venus': 16.92, 'Mars': 9.36, 'Jupiter': 196.94, 'Saturn': 165.6, 'Uranus': 65.8, 'Neptune': 62.2}     # arcseconds at 1 AU


def _kepler(M, e):
    M = rev(M)
    E = M + e / R * sin(M) * (1 + e * cos(M))
    for _ in range(12):
        dE = (E - e / R * sin(E) - M) / (1 - e * cos(E))
        E -= dE
        if abs(dE) < 1e-7:
            break
    return E


def _sun(d):
    w, e, M = 282.9404 + 4.70935e-5 * d, 0.016709 - 1.151e-9 * d, rev(356.0470 + 0.9856002585 * d)
    E = _kepler(M, e)
    x, y = cos(E) - e, sin(E) * math.sqrt(1 - e * e)
    return rev(atan2(y, x) + w), math.hypot(x, y), M, rev(M + w)      # longitude, distance, mean anomaly, mean longitude


def _heliocentric(name, d):
    N, i, w, a, e, M = [v + k * d for v, k in _ORBITS[name]]
    E = _kepler(M, e)
    x, y = a * (cos(E) - e), a * math.sqrt(1 - e * e) * sin(E)
    v, r = atan2(y, x), math.hypot(x, y)
    xh = r * (cos(N) * cos(v + w) - sin(N) * sin(v + w) * cos(i))
    yh = r * (sin(N) * cos(v + w) + cos(N) * sin(v + w) * cos(i))
    zh = r * sin(v + w) * sin(i)
    lon, lat = atan2(yh, xh), atan2(zh, math.hypot(xh, yh))
    Mj, Ms, Mu = [_ORBITS[n][5][0] + _ORBITS[n][5][1] * d for n in ('Jupiter', 'Saturn', 'Uranus')]
    if name == 'Jupiter':
        lon += (-0.332 * sin(2 * Mj - 5 * Ms - 67.6) - 0.056 * sin(2 * Mj - 2 * Ms + 21) + 0.042 * sin(3 * Mj - 5 * Ms + 21)
                - 0.036 * sin(Mj - 2 * Ms) + 0.022 * cos(Mj - Ms) + 0.023 * sin(2 * Mj - 3 * Ms + 52) - 0.016 * sin(Mj - 5 * Ms - 69))
    elif name == 'Saturn':
        lon += (0.812 * sin(2 * Mj - 5 * Ms - 67.6) - 0.229 * cos(2 * Mj - 4 * Ms - 2) + 0.119 * sin(Mj - 2 * Ms - 3)
                + 0.046 * sin(2 * Mj - 6 * Ms - 69) + 0.014 * sin(Mj - 3 * Ms + 32))
        lat += -0.020 * cos(2 * Mj - 4 * Ms - 2) + 0.018 * sin(2 * Mj - 6 * Ms - 49)
    elif name == 'Uranus':
        lon += 0.040 * sin(Ms - 2 * Mu + 6) + 0.035 * sin(Ms - 3 * Mu + 33) - 0.015 * sin(Mj - Mu + 20)
    return lon, lat, r


def _moon(d):
    N, i, w, a, e, M = 125.1228 - 0.0529538083 * d, 5.1454, 318.0634 + 0.1643573223 * d, 60.2666, 0.054900, 115.3654 + 13.0649929509 * d
    E = _kepler(M, e)
    x, y = a * (cos(E) - e), a * math.sqrt(1 - e * e) * sin(E)
    v, r = atan2(y, x), math.hypot(x, y)
    xh = r * (cos(N) * cos(v + w) - sin(N) * sin(v + w) * cos(i))
    yh = r * (sin(N) * cos(v + w) + cos(N) * sin(v + w) * cos(i))
    lon, lat = atan2(yh, xh), asin(sin(v + w) * sin(i))
    Ls, Ms = _sun(d)[3], _sun(d)[2]
    Lm = N + w + M
    D, F = Lm - Ls, Lm - N
    lon += (-1.274 * sin(M - 2 * D) + 0.658 * sin(2 * D) - 0.186 * sin(Ms) - 0.059 * sin(2 * M - 2 * D) - 0.057 * sin(M - 2 * D + Ms)
            + 0.053 * sin(M + 2 * D) + 0.046 * sin(2 * D - Ms) + 0.041 * sin(M - Ms) - 0.035 * sin(D) - 0.031 * sin(M + Ms)
            - 0.015 * sin(2 * F - 2 * D) + 0.011 * sin(M - 4 * D))
    lat += (-0.173 * sin(F - 2 * D) - 0.055 * sin(M - F - 2 * D) - 0.046 * sin(M + F - 2 * D) + 0.033 * sin(F + 2 * D) + 0.017 * sin(2 * M + F))
    r += -0.58 * cos(M - 2 * D) - 0.46 * cos(2 * D)
    return rev(lon), lat, r


def _equator(lon, lat, t):
    e = tilt(t)
    x, y, z = cos(lon) * cos(lat), sin(lon) * cos(lat), sin(lat)
    return rev(atan2(y * cos(e) - z * sin(e), x)), asin(y * sin(e) + z * cos(e))


def body(name: str, t: float) -> dict:
    """Seen from the centre of the Earth, on the equator of the day: {ra, dec, distance (AU; the Moon: Earth radii),
    size (degrees), magnitude, lit (0 to 1)}."""
    d = _d(t)
    slon, sr, _, _ = _sun(d)
    if name == 'Sun':
        ra, dec = _equator(slon, 0, t)
        return {'ra': ra, 'dec': dec, 'distance': sr, 'size': 0.5331 / sr, 'magnitude': -26.7, 'lit': 1.0}
    if name == 'Moon':
        lon, lat, r = _moon(d)
        ra, dec = _equator(lon, lat, t)
        away = math.acos(cos(slon - lon) * cos(lat)) / R
        fv = 180 - away
        return {'ra': ra, 'dec': dec, 'distance': r, 'size': 2 * asin(0.2725 / r), 'magnitude': round(-12.7 + 0.026 * fv + 4e-9 * fv ** 4, 1), 'lit': (1 + cos(fv)) / 2}
    lon, lat, r = _heliocentric(name, d)
    x, y, z = r * cos(lon) * cos(lat) + sr * cos(slon), r * sin(lon) * cos(lat) + sr * sin(slon), r * sin(lat)
    dist = math.sqrt(x * x + y * y + z * z)
    d2 = d - 0.0057755 * dist                          # where it was when the light left it
    lon, lat, r = _heliocentric(name, d2)
    x, y, z = r * cos(lon) * cos(lat) + sr * cos(slon), r * sin(lon) * cos(lat) + sr * sin(slon), r * sin(lat)
    ra, dec = _equator(atan2(y, x), atan2(z, math.hypot(x, y)), t)
    fv = math.acos(max(-1.0, min(1.0, (r * r + dist * dist - sr * sr) / (2 * r * dist)))) / R
    base = 5 * math.log10(r * dist)
    mag = {'Mercury': -0.36 + 0.027 * fv + 2.2e-13 * fv ** 6, 'Venus': -4.34 + 0.013 * fv + 4.2e-7 * fv ** 3, 'Mars': -1.51 + 0.016 * fv, 'Jupiter': -9.25 + 0.014 * fv,
           'Saturn': -9.0 + 0.044 * fv + 0.3, 'Uranus': -7.15, 'Neptune': -6.90}[name] + base
    return {'ra': ra, 'dec': dec, 'distance': dist, 'size': _WIDE[name] / dist / 3600, 'magnitude': round(mag, 1), 'lit': (1 + cos(fv)) / 2}


# ================================================================ from a place
def refraction(alt: float) -> float:
    """How much the air lifts something seen at this true altitude."""
    if alt < -1.5:
        return 0.0
    return 1.02 / tan(alt + 10.3 / (alt + 5.11)) / 60


def horizon(ra: float, dec: float, lat: float, lon: float, t: float, air: bool = True) -> tuple[float, float]:
    """(azimuth, altitude) of a direction on the equator of the day."""
    H = sidereal(t, lon) - ra
    alt = asin(sin(lat) * sin(dec) + cos(lat) * cos(dec) * cos(H))
    az = rev(atan2(-cos(dec) * sin(H), sin(dec) * cos(lat) - cos(dec) * cos(H) * sin(lat)))
    return az, alt + (refraction(alt) if air else 0)


def equatorial(az: float, alt: float, lat: float, lon: float, t: float) -> tuple[float, float]:
    """Back from (azimuth, altitude) to the equator of the day."""
    alt -= refraction(alt)
    dec = asin(sin(lat) * sin(alt) + cos(lat) * cos(alt) * cos(az))
    H = atan2(-cos(alt) * sin(az), sin(alt) * cos(lat) - cos(alt) * cos(az) * sin(lat))
    return rev(sidereal(t, lon) - H), dec


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads((Path(__file__).parent / 'catalogue.json').read_text(encoding='utf8'))


def _key(s: str) -> str:
    return ''.join(c for c in s.lower() if c.isalnum())


def lookup(name: str) -> dict | None:
    """What a name means: {id, name, kind, (ra, dec of 2000)}."""
    k = _key(name)
    k = {'lune': 'moon', 'mond': 'moon', 'soleil': 'sun', 'sonne': 'sun', 'mercure': 'mercury', 'merkur': 'mercury', 'saturne': 'saturn',
         'polestar': 'polaris', 'messier' + k[7:] if k.startswith('messier') else '-': 'm' + k[7:]}.get(k, k)
    if not k:
        return None
    for n in SOLAR:
        if k == n.lower():
            return {'id': n, 'name': n, 'kind': 'moon' if n == 'Moon' else 'sun' if n == 'Sun' else 'planet'}
    c = catalogue()
    for n, ra, dec, mag in c['stars']:
        if k == _key(n):
            return {'id': n, 'name': n, 'kind': 'star', 'ra': ra, 'dec': dec, 'magnitude': mag, 'size': 0}
    best = None
    for n, common, kind, ra, dec, mag, size, con in c['deep']:
        got = {'id': n, 'name': f'{n} · {common}' if common else n, 'kind': kind, 'ra': ra, 'dec': dec, 'magnitude': mag, 'size': (size or 0) / 60, 'constellation': con}
        if k == _key(n) or common and k == _key(common):
            return got
        if common and len(k) > 3 and k in _key(common):
            best = best or got
    return best


def resolve(target, lat, lon, t: float | None = None) -> dict:
    """A target ({'id': name}, {'ra', 'dec'} of 2000 or {'az', 'alt'}) at a moment → its place in the sky."""
    t = time.time() if t is None else t
    if 'az' in target and 'ra' not in target and 'id' not in target:
        return {'name': target.get('name') or 'This direction', 'kind': 'direction', 'az': float(target['az']) % 360, 'alt': float(target['alt']), 'size': 0}
    if target.get('id'):
        o = lookup(str(target['id']))
        if not o:
            raise ValueError(f"“{target['id']}” is not in the catalogue: give its right ascension and declination")
    else:
        o = {'id': '', 'name': target.get('name') or 'These coordinates', 'kind': 'coordinates', 'ra': float(target['ra']) % 360, 'dec': float(target['dec']), 'size': 0}
        if not -90 <= o['dec'] <= 90:
            raise ValueError('the declination is between -90 and 90 degrees')
    if o['id'] in SOLAR:
        b = body(o['id'], t)
        ra, dec, o = b['ra'], b['dec'], dict(o, **{k: b[k] for k in ('size', 'magnitude', 'lit', 'distance')})
        par = asin(1 / b['distance']) if o['id'] == 'Moon' else 0.00244 / b['distance']
    else:
        ra, dec = precess(o['ra'], o['dec'], t)
        par = 0
    az, alt = horizon(ra, dec, lat, lon, t, air=False)
    alt -= par * cos(alt)                               # from the ground, not from the centre of the Earth
    return dict(o, ra_now=ra, dec_now=dec, az=az, alt=alt + refraction(alt))


def field_angle(target, lat, lon, t: float) -> float:
    """How far a camera on a mount that turns in azimuth and altitude is turned against the sky (parallactic angle)."""
    o = resolve(target, lat, lon, t)
    H = sidereal(t, lon) - o['ra_now']
    return math.degrees(math.atan2(sin(H), tan(lat) * cos(o['dec_now']) - sin(o['dec_now']) * cos(H)))


def visit(target, lat, lon, t: float, floor: float = 10.0) -> dict:
    """When it is up over the next 24 hours: {best (time), best_alt, rises, sets, up_minutes}."""
    step, alts = 600, []
    for i in range(0, 145):
        alts.append(resolve(target, lat, lon, t + i * step)['alt'])
    k = max(range(len(alts)), key=lambda i: alts[i])
    rises = next((t + i * step for i in range(1, len(alts)) if alts[i - 1] < floor <= alts[i]), None)
    sets = next((t + i * step for i in range(1, len(alts)) if alts[i - 1] >= floor > alts[i]), None)
    up = next((i for i in range(len(alts)) if alts[i] < floor), len(alts)) * step // 60 if alts[0] >= floor else 0
    return {'best': t + k * step, 'best_alt': round(alts[k], 1), 'rises': rises, 'sets': sets, 'up_minutes': up}


def tonight(lat, lon, t: float | None = None, floor: float = 10.0) -> dict:
    """What can be seen now, best first, with the height of the Sun (day, twilight, night)."""
    t = time.time() if t is None else t
    sun = resolve({'id': 'Sun'}, lat, lon, t)
    out = []
    for n in SOLAR:
        o = resolve({'id': n}, lat, lon, t)
        out.append(dict(o, score=200 + o['alt'] - 4 * max(0, o['magnitude'])))
    dark = sun['alt'] < -6
    c = catalogue()
    for n, common, kind, ra, dec, mag, size, con in c['deep']:
        o = resolve({'id': n}, lat, lon, t)
        o['score'] = o['alt'] * 0.8 - 9 * ((mag if mag is not None else 9) - 4) + (18 if common else 0)
        out.append(o)
    for n, ra, dec, mag in c['stars']:
        if mag < 2.2:
            o = resolve({'id': n}, lat, lon, t)
            out.append(dict(o, score=o['alt'] * 0.5 - 12 * mag))
    for o in out:
        o['up'] = o['alt'] >= floor
        far = separation(o['az'], o['alt'], sun['az'], sun['alt'])
        o['from_sun'] = round(far, 1)
        o['seen'] = o['up'] and (o['kind'] in ('moon', 'sun') or dark or o['id'] == 'Venus' and sun['alt'] < 5)
        for k in ('az', 'alt', 'ra_now', 'dec_now'):
            o[k] = round(o[k], 4)
    out.sort(key=lambda o: (not o['seen'], not o['up'], -o['score']))
    return {'time': t, 'sidereal': round(sidereal(t, lon) / 15, 4), 'sun_alt': round(sun['alt'], 1),
            'light': 'day' if sun['alt'] > -0.8 else 'twilight' if sun['alt'] > -12 else 'night', 'targets': out}


def parse_angle(text, hours: bool = False) -> float:
    """"5h 35m 17s", "05:35:17", "-5° 23' 28\"" or "83.82" → degrees."""
    import re
    s = str(text).strip().replace('−', '-')
    neg = s.startswith('-')
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', s)]
    if not nums or len(nums) > 3:
        raise ValueError(f'“{text}” is not a coordinate')
    v = sum(n / 60 ** i for i, n in enumerate(nums))
    as_hours = hours and (len(nums) > 1 or 'h' in s.lower())
    return (-v if neg else v) * (15 if as_hours else 1)
