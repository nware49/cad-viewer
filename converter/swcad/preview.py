"""SolidWorks preview images -> trimmed PNG thumbnails, standard library only.

Parts carry a ``PreviewPNG`` section (already PNG). Assemblies often carry only
``Preview``: a 4-byte length followed by a Windows DIB, usually 8-bit RLE.
"""

from __future__ import annotations

import struct
import zlib


def _png(width, height, rows):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _decode_dib(d: bytes):
    """Return (width, height, list of rows of palette indices or RGB tuples), top-down."""
    hsize, w, h, _, bpp, comp, _, _, _, nclr, _ = struct.unpack_from("<IiiHHIIiiII", d, 0)
    top_down = h < 0
    h = abs(h)
    if bpp > 8:
        if comp not in (0, 3) or bpp not in (24, 32):
            raise ValueError("unsupported preview format")
        off = hsize + (12 if comp == 3 else 0)
        stride = (w * bpp // 8 + 3) & ~3
        step = bpp // 8
        rows = []
        for y in range(h):
            r = d[off + y * stride : off + y * stride + w * step]
            rows.append([(r[i + 2], r[i + 1], r[i]) for i in range(0, len(r), step)])
        return w, h, rows if top_down else rows[::-1], None
    nclr = nclr or (1 << bpp)
    pal = [(d[hsize + 4 * i + 2], d[hsize + 4 * i + 1], d[hsize + 4 * i]) for i in range(nclr)]
    off = hsize + 4 * nclr
    pix = [[0] * w for _ in range(h)]
    if comp == 1:  # RLE8, bottom-up
        x = y = 0
        i = off
        while i + 1 < len(d) and y < h:
            n, v = d[i], d[i + 1]
            i += 2
            if n:
                row = pix[y]
                for k in range(n):
                    if x + k < w:
                        row[x + k] = v
                x += n
            elif v == 0:
                x, y = 0, y + 1
            elif v == 1:
                break
            elif v == 2:
                x += d[i]; y += d[i + 1]; i += 2
            else:
                row = pix[y] if y < h else None
                for k in range(v):
                    if row is not None and x + k < w:
                        row[x + k] = d[i + k]
                x += v
                i += v + (v & 1)
        rows = pix
    elif comp == 0 and bpp == 8:
        stride = (w + 3) & ~3
        rows = [list(d[off + y * stride : off + y * stride + w]) for y in range(h)]
    else:
        raise ValueError("unsupported preview format")
    rows = rows if top_down else rows[::-1]
    return w, h, rows, pal


def dib_to_png(section: bytes, max_size: int = 640) -> bytes | None:
    try:
        w, h, rows, pal = _decode_dib(section[4:])
    except Exception:
        return None
    px = (lambda v: pal[v]) if pal else (lambda v: v)
    bg = px(rows[0][0])
    # trim to content
    ys = [y for y in range(h) if any(px(v) != bg for v in rows[y])]
    if not ys:
        return None
    xs0 = min(next(x for x, v in enumerate(rows[y]) if px(v) != bg) for y in ys)
    xs1 = max(w - 1 - next(x for x, v in enumerate(reversed(rows[y])) if px(v) != bg) for y in ys)
    pad = 12
    y0, y1 = max(0, ys[0] - pad), min(h - 1, ys[-1] + pad)
    x0, x1 = max(0, xs0 - pad), min(w - 1, xs1 + pad)
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    f = max(1, -(-max(cw, ch) // max_size))  # integer box filter
    ow, oh = cw // f, ch // f
    out = []
    for oy in range(oh):
        line = []
        for ox in range(ow):
            r = g = b = 0
            for yy in range(y0 + oy * f, y0 + oy * f + f):
                row = rows[yy]
                for xx in range(x0 + ox * f, x0 + ox * f + f):
                    c = px(row[xx]); r += c[0]; g += c[1]; b += c[2]
            n = f * f
            line.extend((r // n, g // n, b // n))
        out.append(line)
    return _png(ow, oh, out)


def thumbnail(sections_preview_png: bytes | None, sections_preview: bytes | None) -> bytes | None:
    if sections_preview_png and sections_preview_png.startswith(b"\x89PNG"):
        return sections_preview_png
    if sections_preview:
        return dib_to_png(sections_preview)
    return None
