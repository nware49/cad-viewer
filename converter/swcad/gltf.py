"""Write a Document as a binary glTF 2.0 (.glb) file.

Layout:
  scene root node  (document name, extras.generator / kind)
    component nodes (matrix, extras.part, extras.file, extras.hidden)
      mesh: primitive 0 = triangles (part material)
            primitive 1 = lines     (shared "cad_edges" material, face boundaries)

Meshes are shared between instances of the same part.
"""

from __future__ import annotations

import json
import re
import struct
from array import array

from .document import Document, SceneNode

# Muted, distinguishable colours for parts without an appearance. Light enough
# to read edges against, close to what printed / machined parts look like.
PALETTE = [
    "#8ea7c0", "#d4a373", "#a3b18a", "#c9898b", "#a89cc8", "#d8c37a",
    "#7fb3b0", "#b8977e", "#9aa7b1", "#c7a0bc", "#8fbf9f", "#d19a66",
]
HARDWARE = ("screw", "bolt", "nut", "washer", "bearing", "shaft", "standoff",
            "pin", "spring", "rod", "dowel", "rivet", "insert")


def _hex_to_rgb(h: str):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    # sRGB -> linear, glTF baseColorFactor is linear
    f = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return [f(r), f(g), f(b)]


def part_style(part: str, index: int, overrides: dict | None = None):
    """Return (hex colour, metallic, roughness) for a part."""
    o = (overrides or {}).get(part)
    if isinstance(o, str):
        return o, 0.1, 0.55
    if isinstance(o, dict):
        return o.get("color", PALETTE[index % len(PALETTE)]), o.get("metallic", 0.1), o.get("roughness", 0.55)
    words = re.findall(r"[a-z]+", part.lower())
    if words and any(words[-1] == k or words[-1].endswith(k) for k in HARDWARE):
        return "#b9bec4", 0.85, 0.35  # "M3 Screw", "MotorShaft", "608 Bearing": metal look
    return PALETTE[index % len(PALETTE)], 0.05, 0.6


class _Builder:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def _view(self, data: bytes, target=None):
        while len(self.bin) % 4:
            self.bin += b"\x00"
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.bin += data
        self.views.append(v)
        return len(self.views) - 1

    def vec3(self, flat):
        a = array("f", flat)
        view = self._view(a.tobytes(), 34962)
        n = len(a) // 3
        mn = [min(a[i::3]) for i in range(3)] if n else [0, 0, 0]
        mx = [max(a[i::3]) for i in range(3)] if n else [0, 0, 0]
        self.accessors.append({"bufferView": view, "componentType": 5126, "count": n,
                               "type": "VEC3", "min": mn, "max": mx})
        return len(self.accessors) - 1

    def indices(self, idx, vcount):
        if vcount < 65536:
            a, ct = array("H", idx), 5123
        else:
            a, ct = array("I", idx), 5125
        view = self._view(a.tobytes(), 34963)
        self.accessors.append({"bufferView": view, "componentType": ct, "count": len(a), "type": "SCALAR"})
        return len(self.accessors) - 1


def to_glb(doc: Document, colors: dict | None = None, edges: bool = True) -> bytes:
    b = _Builder()
    nodes, meshes, materials = [], [], []
    mesh_ids: dict[int, int] = {}
    mat_ids: dict[str, int] = {}
    part_order: list[str] = []

    edge_mat = None
    if edges:
        materials.append({"name": "cad_edges", "pbrMetallicRoughness": {
            "baseColorFactor": [0.02, 0.02, 0.025, 1], "metallicFactor": 0, "roughnessFactor": 1},
            "extensions": {"KHR_materials_unlit": {}}})
        edge_mat = 0

    def material_for(part: str):
        if part not in mat_ids:
            if part not in part_order:
                part_order.append(part)
            color, metal, rough = part_style(part, part_order.index(part), colors)
            materials.append({"name": part, "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgb(color) + [1.0],
                "metallicFactor": metal, "roughnessFactor": rough}})
            mat_ids[part] = len(materials) - 1
        return mat_ids[part]

    def mesh_for(node: SceneNode):
        key = id(node.mesh)
        if key not in mesh_ids:
            m = node.mesh
            prims = [{
                "attributes": {"POSITION": b.vec3(m.positions), "NORMAL": b.vec3(m.normals)},
                "indices": b.indices(m.indices, m.vertex_count),
                "material": material_for(node.part), "mode": 4}]
            if edge_mat is not None and m.edges:
                prims.append({"attributes": {"POSITION": b.vec3(m.edges)}, "material": edge_mat, "mode": 1})
            meshes.append({"name": node.part, "primitives": prims})
            mesh_ids[key] = len(meshes) - 1
        return mesh_ids[key]

    def emit(node: SceneNode) -> int:
        n = {"name": node.name}
        if node.matrix and node.matrix != [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]:
            n["matrix"] = node.matrix
        extras = {"name": node.name}  # loaders may rewrite node names; keep the original
        if node.part:
            extras["part"] = node.part
        if node.source:
            extras["file"] = node.source
        if node.hidden:
            extras["hidden"] = True
        if extras:
            n["extras"] = extras
        if node.mesh is not None:
            n["mesh"] = mesh_for(node)
        nodes.append(n)
        me = len(nodes) - 1
        kids = [emit(c) for c in node.children]
        if kids:
            nodes[me]["children"] = kids
        return me

    root = emit(doc.root)
    nodes[root].setdefault("extras", {}).update({"kind": doc.kind, "generator": "cad-viewer/swcad"})
    gltf = {
        "asset": {"version": "2.0", "generator": "cad-viewer swcad (SolidWorks display tessellation)"},
        "scene": 0, "scenes": [{"name": doc.name, "nodes": [root]}],
        "nodes": nodes, "meshes": meshes, "materials": materials,
        "accessors": b.accessors, "bufferViews": b.views,
        "buffers": [{"byteLength": len(b.bin)}],
    }
    if edges:
        gltf["extensionsUsed"] = ["KHR_materials_unlit"]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    binc = bytes(b.bin) + b"\x00" * (-len(b.bin) % 4)
    total = 12 + 8 + len(js) + 8 + len(binc)
    return (struct.pack("<III", 0x46546C67, 2, total)
            + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binc), 0x004E4942) + binc)
