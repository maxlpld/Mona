"""Reading and writing sky pictures (0.29).

Every picture is read as a float32 array of shape (height, width, 3) with values from 0 to 1, whatever it was:
8-, 16- or 32-bit, integer or float, grey or colour, planar or interleaved. FITS is read and written here (a primary
image of 2 or 3 axes); a grey FITS frame with a Bayer pattern is turned into colour by joining each 2 x 2 block.
"""
from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path

import numpy as np

READABLE = ('.tif', '.tiff', '.fits', '.fit', '.fts', '.png', '.jpg', '.jpeg')
FORMATS = {                     # format → (extension, mime, label)
    'tif16': ('.tif', 'image/tiff', 'TIFF 16-bit'),
    'tif32': ('.tif', 'image/tiff', 'TIFF 32-bit float'),
    'png16': ('.png', 'image/png', 'PNG 16-bit'),
    'png': ('.png', 'image/png', 'PNG 8-bit'),
    'jpg': ('.jpg', 'image/jpeg', 'JPEG'),
    'fits': ('.fits', 'application/fits', 'FITS 32-bit float'),
}


class PictureError(ValueError):
    pass


def _normalise(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a)
    if a.ndim == 3 and a.shape[0] in (3, 4) and a.shape[2] not in (3, 4):
        a = np.moveaxis(a, 0, -1)                          # planar → interleaved
    if a.ndim == 3 and a.shape[2] == 4:
        a = a[..., :3]                                     # no alpha
    if a.ndim == 3 and a.shape[2] == 2:
        a = a[..., :1]
    if a.dtype == np.uint8:
        f = a.astype(np.float32) / 255.0
    elif a.dtype == np.uint16:
        f = a.astype(np.float32) / 65535.0
    elif a.dtype in (np.uint32, np.int32, np.int16, np.int64, np.uint64):
        f = a.astype(np.float32)
        lo, hi = float(np.min(f)), float(np.max(f))
        f = (f - min(lo, 0.0)) / max(hi - min(lo, 0.0), 1.0)
    else:
        f = np.nan_to_num(a.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        lo, hi = float(np.min(f)), float(np.max(f))
        if lo < 0 or hi > 1.0001:
            f = (f - min(lo, 0.0)) / max(hi - min(lo, 0.0), 1e-12)
    if f.ndim == 2:
        f = f[..., None]
    if f.ndim != 3:
        raise PictureError('this file holds no picture Mona can read')
    if f.shape[2] == 1:
        f = np.repeat(f, 3, axis=2)
    return np.ascontiguousarray(np.clip(f, 0.0, 1.0), dtype=np.float32)


# ---------------------------------------------------------------- FITS
def _cards(data: bytes):
    header, pos = {}, 0
    while pos + 2880 <= len(data):
        block = data[pos:pos + 2880]
        pos += 2880
        for i in range(36):
            card = block[i * 80:(i + 1) * 80].decode('ascii', 'replace')
            key = card[:8].strip()
            if key == 'END':
                return header, pos
            if card[8:10] == '= ':
                value = card[10:].split('/')[0].strip() if not card[10:].strip().startswith("'") else card[10:].strip().split("'")[1]
                header[key] = value.strip()
    raise PictureError('this FITS file has no end to its header')


def read_fits(data: bytes) -> tuple[np.ndarray, dict]:
    if not data.startswith(b'SIMPLE'):
        raise PictureError('this is not a FITS file')
    h, pos = _cards(data)
    bitpix, naxis = int(h.get('BITPIX', 0)), int(h.get('NAXIS', 0))
    if naxis not in (2, 3):
        raise PictureError('this FITS file holds no picture (it has %d axes)' % naxis)
    dims = [int(h.get(f'NAXIS{i}', 0)) for i in range(1, naxis + 1)]
    dtype = {8: '>u1', 16: '>i2', 32: '>i4', 64: '>i8', -32: '>f4', -64: '>f8'}.get(bitpix)
    if dtype is None:
        raise PictureError('this FITS file has an unknown number type')
    count = int(np.prod(dims))
    arr = np.frombuffer(data, dtype=dtype, count=count, offset=pos).reshape(dims[::-1]).astype(np.float64)
    bzero, bscale = float(h.get('BZERO', 0) or 0), float(h.get('BSCALE', 1) or 1)
    arr = arr * bscale + bzero
    if bitpix == 16 and abs(bzero - 32768) < 1:
        arr = arr / 65535.0
    elif bitpix == 8:
        arr = arr / 255.0
    if arr.ndim == 3:                                      # (planes, rows, columns)
        arr = np.moveaxis(arr, 0, -1)
    top_down = str(h.get('ROWORDER', '')).strip().upper() == 'TOP-DOWN'      # written by most capture programs
    if not top_down:
        arr = arr[::-1]                                    # FITS rows start at the bottom
    pattern = str(h.get('BAYERPAT', '') or h.get('COLORTYP', '')).strip().upper()
    if arr.ndim == 2 and pattern in ('RGGB', 'BGGR', 'GRBG', 'GBRG'):
        arr = debayer(arr, pattern, flipped=not top_down)
    info = {'format': 'FITS', 'bits': abs(bitpix), 'object': str(h.get('OBJECT', '')).strip(),
            'exposure': h.get('EXPTIME') or h.get('EXPOSURE'), 'date': str(h.get('DATE-OBS', '')).strip()}
    return arr.astype(np.float32), info


def debayer(raw: np.ndarray, pattern: str, flipped: bool = False) -> np.ndarray:
    """Each 2 x 2 block of a colour sensor becomes one pixel (half the size, no guessing between pixels)."""
    if flipped:                                            # the pattern was written for the rows before the flip
        pattern = pattern[2:] + pattern[:2] if raw.shape[0] % 2 == 0 else pattern
    hh, ww = raw.shape[0] // 2 * 2, raw.shape[1] // 2 * 2
    r = raw[:hh, :ww]
    cells = {pattern[0]: [r[0::2, 0::2]], }
    cells.setdefault(pattern[1], []).append(r[0::2, 1::2])
    cells.setdefault(pattern[2], []).append(r[1::2, 0::2])
    cells.setdefault(pattern[3], []).append(r[1::2, 1::2])
    return np.stack([np.mean(cells['R'], axis=0), np.mean(cells['G'], axis=0), np.mean(cells['B'], axis=0)], axis=-1)


def write_fits(a: np.ndarray) -> bytes:
    planes = np.ascontiguousarray(np.moveaxis(a[::-1], -1, 0).astype('>f4'))
    cards = ['SIMPLE  =                    T', 'BITPIX  =                  -32', 'NAXIS   =                    3',
             f'NAXIS1  = {a.shape[1]:>20}', f'NAXIS2  = {a.shape[0]:>20}', 'NAXIS3  =                    3',
             "CTYPE3  = 'RGB     '", 'BSCALE  =                  1.0', 'BZERO   =                  0.0',
             "CREATOR = 'Mona Astrophoto'", 'END']
    head = ''.join(c.ljust(80) for c in cards).encode('ascii')
    head += b' ' * (-len(head) % 2880)
    body = planes.tobytes()
    return head + body + b'\0' * (-len(body) % 2880)


# ---------------------------------------------------------------- PNG 16-bit
def write_png16(a: np.ndarray) -> bytes:
    h, w = a.shape[:2]
    px = (np.clip(a, 0, 1) * 65535 + 0.5).astype('>u2')
    rows = np.zeros((h, 1 + w * 6), dtype=np.uint8)
    rows[:, 1:] = px.reshape(h, w * 3).view(np.uint8)
    def chunk(kind, payload):
        return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 16, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows.tobytes(), 6)) + chunk(b'IEND', b''))


# ---------------------------------------------------------------- reading and writing
def read(path_or_bytes, name: str = '') -> tuple[np.ndarray, dict]:
    """→ (picture as float32 (h, w, 3) from 0 to 1, {format, bits, width, height, …})."""
    if isinstance(path_or_bytes, (str, Path)):
        p = Path(path_or_bytes)
        name = name or p.name
        data = p.read_bytes()
    else:
        data = bytes(path_or_bytes)
    ext = Path(name).suffix.lower()
    info: dict = {}
    if ext in ('.fits', '.fit', '.fts') or data.startswith(b'SIMPLE  ='):
        arr, info = read_fits(data)
    elif ext in ('.tif', '.tiff') or data[:4] in (b'II*\x00', b'MM\x00*'):
        try:
            import tifffile
        except ImportError:
            tifffile = None
        if tifffile is not None:
            with tifffile.TiffFile(io.BytesIO(data)) as tf:
                page = tf.series[0]
                arr = page.asarray()
                info = {'format': 'TIFF', 'bits': int(np.dtype(arr.dtype).itemsize * 8)}
                if arr.ndim == 4:                           # several pictures: the first
                    arr = arr[0]
        else:
            arr, info = _pillow(data)
    else:
        arr, info = _pillow(data)
    out = _normalise(arr)
    info.update(width=int(out.shape[1]), height=int(out.shape[0]))
    return out, info


def _pillow(data: bytes):
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im)
    except Exception as exc:
        raise PictureError('this file is not a picture Mona can read') from exc
    bits = 16 if im.mode in ('I;16', 'I;16B', 'I') else 8
    if im.mode not in ('RGB', 'L', 'I;16', 'I;16B', 'I', 'F'):
        im = im.convert('RGB')
    arr = np.asarray(im)
    if im.mode in ('I;16', 'I;16B'):
        arr = arr.astype(np.uint16)
    return arr, {'format': (im.format or 'picture').upper(), 'bits': bits}


def to8(a: np.ndarray) -> np.ndarray:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def jpeg(a: np.ndarray, quality: int = 88) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(to8(a), 'RGB').save(buf, 'JPEG', quality=quality)
    return buf.getvalue()


def write(a: np.ndarray, fmt: str) -> bytes:
    if fmt == 'tif16' or fmt == 'tif32':
        import tifffile
        buf = io.BytesIO()
        px = (np.clip(a, 0, 1) * 65535 + 0.5).astype(np.uint16) if fmt == 'tif16' else np.clip(a, 0, 1).astype(np.float32)
        tifffile.imwrite(buf, px, photometric='rgb', compression='zlib', software='Mona Astrophoto')
        return buf.getvalue()
    if fmt == 'png16':
        return write_png16(a)
    if fmt == 'png':
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(to8(a), 'RGB').save(buf, 'PNG')
        return buf.getvalue()
    if fmt == 'jpg':
        return jpeg(a, 95)
    if fmt == 'fits':
        return write_fits(a)
    raise PictureError('unknown format ' + str(fmt))


def shrink(a: np.ndarray, longest: int) -> np.ndarray:
    """A smaller copy whose longest side is at most ``longest`` (each pixel the mean of the pixels it covers)."""
    h, w = a.shape[:2]
    f = max(h, w) / float(longest)
    if f <= 1:
        return a.copy()
    k = int(np.floor(f))
    if k >= 2:                                             # whole blocks first: exact means, fast
        hh, ww = h // k * k, w // k * k
        a = a[:hh, :ww].reshape(hh // k, k, ww // k, k, 3).mean(axis=(1, 3), dtype=np.float32)
        h, w = a.shape[:2]
    nh, nw = max(1, round(h * longest / max(h, w))), max(1, round(w * longest / max(h, w)))
    if (nh, nw) == (h, w):
        return np.ascontiguousarray(a, dtype=np.float32)
    ys = np.clip(((np.arange(nh) + 0.5) * h / nh - 0.5), 0, h - 1)
    xs = np.clip(((np.arange(nw) + 0.5) * w / nw - 0.5), 0, w - 1)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)
    fy, fx = (ys - y0)[:, None, None].astype(np.float32), (xs - x0)[None, :, None].astype(np.float32)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return np.ascontiguousarray(top * (1 - fy) + bot * fy, dtype=np.float32)
