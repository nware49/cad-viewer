"""Decode the display tessellation SolidWorks caches inside its files.

Parts keep it in the ``Contents/DisplayLists`` section; assemblies keep a copy
for every component in ``FaceTessellations/*``. Both use the same per-face
record, built from typed arrays that each start with a 16-byte header:

    u32 element size   (4 = int32, 12 = float32 x 3)
    u32 element type   (8 = int, 100 = float)
    u32 2
    u32 count

A face is stored as triangle strips:

    [4, 8, 2, S]  S strip lengths
    [12,100,2,N]  N positions (metres, part coordinates), N == sum(strip lengths)
    [12,100,2,N]  N vertex normals

followed by edge data this module does not need. Units are metres, which is
also glTF's unit.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

_STRIPS = struct.pack("<3I", 4, 8, 2)
_VEC3 = struct.pack("<3I", 12, 100, 2)


@dataclass
class Face:
    offset: int
    strips: tuple
    positions: tuple  # flat x,y,z
    normals: tuple    # flat x,y,z


def iter_faces(blob: bytes, start: int = 0, end: int | None = None):
    """Yield every face record found in ``blob[start:end]``."""
    end = len(blob) if end is None else end
    i = start
    while True:
        i = blob.find(_STRIPS, i, end)
        if i < 0:
            return
        (m,) = struct.unpack_from("<I", blob, i + 12)
        j = i + 16 + 4 * m
        if 0 < m < 1_000_000 and j + 16 <= end and blob[j : j + 12] == _VEC3:
            strips = struct.unpack_from("<%dI" % m, blob, i + 16)
            (n,) = struct.unpack_from("<I", blob, j + 12)
            k = j + 16 + 12 * n
            if n == sum(strips) and k + 16 <= end and blob[k : k + 12] == _VEC3:
                (n2,) = struct.unpack_from("<I", blob, k + 12)
                if n2 == n:
                    pos = struct.unpack_from("<%df" % (3 * n), blob, j + 16)
                    nrm = struct.unpack_from("<%df" % (3 * n), blob, k + 16)
                    yield Face(i, strips, pos, nrm)
                    i = k + 16 + 12 * n
                    continue
        i += 4


@dataclass
class Mesh:
    """Indexed triangle mesh plus CAD edge segments (face boundaries)."""

    positions: list = field(default_factory=list)  # flat floats
    normals: list = field(default_factory=list)
    indices: list = field(default_factory=list)
    edges: list = field(default_factory=list)      # flat floats, pairs of points
    faces: int = 0

    @property
    def vertex_count(self):
        return len(self.positions) // 3

    @property
    def triangle_count(self):
        return len(self.indices) // 3

    def bounds(self):
        p = self.positions
        if not p:
            return [0, 0, 0], [0, 0, 0]
        mn = [min(p[a::3]) for a in range(3)]
        mx = [max(p[a::3]) for a in range(3)]
        return mn, mx


def _q(v, scale=1e7):
    return round(v * scale)


def build_mesh(faces) -> Mesh:
    """Turn strip faces into one indexed mesh with outward-facing triangles.

    Strip winding alternates and its starting sense is not recorded, so each
    triangle is oriented to agree with the stored vertex normals. Face boundary
    edges (edges used by exactly one triangle of a face, after welding by
    position so seams vanish) become the model's CAD edge lines.
    """
    mesh = Mesh()
    P, Nn, I, E = mesh.positions, mesh.normals, mesh.indices, mesh.edges
    for face in faces:
        mesh.faces += 1
        pos, nrm = face.positions, face.normals
        vmap: dict = {}          # (pos, normal) -> output index
        pmap: dict = {}          # pos -> weld id, for edges
        local = []
        weld = []
        for v in range(len(pos) // 3):
            x, y, z = pos[3 * v : 3 * v + 3]
            nx, ny, nz = nrm[3 * v : 3 * v + 3]
            pk = (_q(x), _q(y), _q(z))
            key = pk + (_q(nx, 1e4), _q(ny, 1e4), _q(nz, 1e4))
            idx = vmap.get(key)
            if idx is None:
                idx = len(P) // 3
                vmap[key] = idx
                P.extend((x, y, z))
                Nn.extend((nx, ny, nz))
            local.append(idx)
            w = pmap.get(pk)
            if w is None:
                w = pmap[pk] = (len(pmap), (x, y, z))
            weld.append(w[0])
        wpts = [None] * len(pmap)
        for w, pt in pmap.values():
            wpts[w] = pt

        edge_count: dict = {}
        base = 0
        for length in face.strips:
            for t in range(length - 2):
                a, b, c = base + t, base + t + 1, base + t + 2
                wa, wb, wc = weld[a], weld[b], weld[c]
                if wa == wb or wb == wc or wa == wc:
                    continue  # degenerate (strip stitching)
                ax, ay, az = pos[3 * a : 3 * a + 3]
                bx, by, bz = pos[3 * b : 3 * b + 3]
                cx, cy, cz = pos[3 * c : 3 * c + 3]
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = cx - ax, cy - ay, cz - az
                gx, gy, gz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                sx = nrm[3 * a] + nrm[3 * b] + nrm[3 * c]
                sy = nrm[3 * a + 1] + nrm[3 * b + 1] + nrm[3 * c + 1]
                sz = nrm[3 * a + 2] + nrm[3 * b + 2] + nrm[3 * c + 2]
                if gx * sx + gy * sy + gz * sz < 0:
                    b, c = c, b
                    wb, wc = wc, wb
                I.extend((local[a], local[b], local[c]))
                for e in ((wa, wb), (wb, wc), (wc, wa)):
                    k = (e[0], e[1]) if e[0] < e[1] else (e[1], e[0])
                    edge_count[k] = edge_count.get(k, 0) + 1
            base += length
        for (u, v), cnt in edge_count.items():
            if cnt == 1:
                E.extend(wpts[u])
                E.extend(wpts[v])
    return mesh


def mesh_from_blob(blob: bytes, start: int = 0, end: int | None = None) -> Mesh:
    return build_mesh(iter_faces(blob, start, end))


def is_finite_mesh(mesh: Mesh) -> bool:
    return all(math.isfinite(v) for v in mesh.positions[:3000])
