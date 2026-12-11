"""Read the section container used by SolidWorks 2015+ files (.SLDPRT / .SLDASM).

The file is a sequence of records:

    14 00 06 00 08 00        record marker
    u32                      (unknown / checksum)
    u32 compressed size
    u32 uncompressed size
    u32 name length
    name                     ASCII, each byte nibble-swapped
    data                     raw DEFLATE stream (no zlib header)

Some records are index entries whose sizes do not match a real stream, so a
record is only accepted when its data inflates to exactly the stated size.
"""

from __future__ import annotations

import struct
import zlib

MARKER = b"\x14\x00\x06\x00\x08\x00"


def _swap_nibbles(b: bytes) -> bytes:
    return bytes(((x >> 4) | (x << 4)) & 0xFF for x in b)


def iter_sections(data: bytes):
    """Yield (name, payload) for every valid section, in file order."""
    i = 0
    n = len(data)
    while True:
        i = data.find(MARKER, i)
        if i < 0 or i + 26 > n:
            return
        _, csize, usize, nlen = struct.unpack_from("<IIII", data, i + 10)
        if not (0 < nlen < 512) or i + 26 + nlen + csize > n:
            i += 1
            continue
        try:
            name = _swap_nibbles(data[i + 26 : i + 26 + nlen]).decode("ascii")
        except UnicodeDecodeError:
            i += 1
            continue
        start = i + 26 + nlen
        try:
            payload = zlib.decompress(data[start : start + csize], -15)
        except zlib.error:
            i += 1
            continue
        if len(payload) != usize:
            i += 1
            continue
        yield name, payload
        i = start + csize


def read_sections(path) -> dict[str, bytes]:
    """Return {section name: payload}. Later duplicates win (they are the newest)."""
    with open(path, "rb") as fh:
        data = fh.read()
    out: dict[str, bytes] = {}
    for name, payload in iter_sections(data):
        out[name] = payload
    return out
