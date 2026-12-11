"""Turn SolidWorks parts and assemblies into a scene description.

A scene is a tree of SceneNode objects. Leaf nodes carry a Mesh (shared between
instances of the same part); every node carries its 4x4 placement relative to
its parent, in glTF's column-major order.
"""

from __future__ import annotations

import os
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .container import read_sections
from .tessellation import Mesh, mesh_from_blob

IDENTITY = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]


@dataclass
class SceneNode:
    name: str
    part: str | None = None          # part name for leaves (shared mesh key)
    mesh: Mesh | None = None
    matrix: list = field(default_factory=lambda: list(IDENTITY))
    children: list = field(default_factory=list)
    hidden: bool = False
    source: str | None = None        # file the geometry came from


@dataclass
class Document:
    path: str
    kind: str                        # "part" | "assembly"
    name: str
    root: SceneNode
    previews: tuple = (None, None)   # (PreviewPNG section, Preview DIB section)
    warnings: list = field(default_factory=list)

    def thumbnail_png(self, max_size: int = 640):
        from .preview import thumbnail
        return thumbnail(*self.previews) if any(self.previews) else None


class SolidWorksFormatError(Exception):
    pass


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def _norm_matrix(values: list[float]) -> list[float]:
    """SolidWorks stores ``r00 r01 r02 0 r10 r11 r12 0 r20 r21 r22 0 tx ty tz s``.

    That is already column-major with the rotation rows as basis vectors, which
    is what glTF expects. A component scale (rare) multiplies the rotation.
    """
    m = [float(v) for v in values]
    if len(m) != 16:
        return list(IDENTITY)
    s = m[15] if m[15] else 1.0
    out = [m[0] * s, m[1] * s, m[2] * s, 0.0,
           m[4] * s, m[5] * s, m[6] * s, 0.0,
           m[8] * s, m[9] * s, m[10] * s, 0.0,
           m[12], m[13], m[14], 1.0]
    return out


# ------------------------------------------------------------------ parts

def load_part(path: str, sections: dict | None = None) -> Document:
    sections = sections if sections is not None else read_sections(path)
    dl = sections.get("Contents/DisplayLists")
    if not dl:
        raise SolidWorksFormatError(
            "no display data saved in this part (open and re-save it in SolidWorks; "
            "check Tools > Options > Performance > 'Save tessellated data for part documents')")
    mesh = mesh_from_blob(dl)
    if not mesh.triangle_count:
        raise SolidWorksFormatError("display data found but no faces could be decoded")
    name = _stem(path)
    leaf = SceneNode(name=name, part=name, mesh=mesh, source=os.path.basename(path))
    root = SceneNode(name=name, children=[leaf])
    return Document(path, "part", name, root, (sections.get("PreviewPNG"), sections.get("Preview")))


# -------------------------------------------------------------- assemblies

def _u16str(buf: bytes, i: int):
    n = buf[i + 3]
    return buf[i + 4 : i + 4 + 2 * n].decode("utf-16-le", "replace"), i + 4 + 2 * n


def _parse_tess_directory(sections: dict) -> dict[str, tuple[str, int, int]]:
    """Map "Component-1@Parent" -> (blob section name, start, end) of its faces."""
    d = sections.get("FaceTessellations/Directory")
    if not d:
        return {}
    entries = []  # (component name, tess id bytes, blob name)
    i = 0
    while True:
        i = d.find(b"\xff\xfe\xff", i)
        if i < 0:
            break
        try:
            name, j = _u16str(d, i)
        except Exception:
            i += 3
            continue
        if "@" in name and j + 28 <= len(d):
            src_id = d[j + 12 : j + 20]
            own_id = d[j + 20 : j + 28]
            tess_id = src_id if src_id.strip(b"\x00") else own_id
            blob = ""
            if d[j + 28 : j + 31] == b"\xff\xfe\xff":
                blob, _ = _u16str(d, j + 28)
            entries.append((name, tess_id, blob))
            i = j + 28
        else:
            i = j
    # locate each tessellation id inside its blob: records start with u32 index + id
    starts: dict[bytes, tuple[str, int]] = {}
    per_blob: dict[str, list[int]] = {}
    for name, tid, blob in entries:
        if not blob or tid in starts:
            continue
        data = sections.get("FaceTessellations/" + blob)
        if not data:
            continue
        k = data.find(tid, 4)
        if k < 0:
            continue
        starts[tid] = (blob, k - 4)
        per_blob.setdefault(blob, []).append(k - 4)
    out = {}
    for name, tid, _ in entries:
        if tid not in starts:
            continue
        blob, s = starts[tid]
        later = [x for x in per_blob[blob] if x > s]
        e = min(later) if later else len(sections["FaceTessellations/" + blob])
        out[name] = ("FaceTessellations/" + blob, s, e)
    return out


class _PartFinder:
    """Find part files next to the assembly or anywhere under a search root."""

    def __init__(self, roots):
        self.index: dict[str, str] = {}
        for root in roots:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for f in filenames:
                    if f.lower().endswith((".sldprt", ".sldasm")) and not f.startswith("~$"):
                        self.index.setdefault(f.lower(), os.path.join(dirpath, f))

    def find(self, windows_path: str):
        base = windows_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        return self.index.get(base)


def load_assembly(path: str, search_roots=None, sections: dict | None = None) -> Document:
    sections = sections if sections is not None else read_sections(path)
    tree_xml = sections.get("swXmlContents/COMPINSTANCETREE")
    if not tree_xml:
        raise SolidWorksFormatError("assembly has no component tree (re-save it in SolidWorks 2015 or later)")
    ns = {"sw": "http://www.solidworks.com/sw2003/schema"}
    xroot = ET.fromstring(tree_xml)
    files = {f.get("id"): f for f in xroot.iter("{%s}swFile" % ns["sw"])}
    models = {m.get("id"): m for m in xroot.iter("{%s}swModel" % ns["sw"])}
    referenced = {r.get("swModelRef") for r in xroot.iter("{%s}swReference" % ns["sw"])}
    roots = [m for mid, m in models.items() if mid not in referenced]
    if not roots:
        raise SolidWorksFormatError("could not find the top-level assembly in the component tree")
    top = roots[0]

    tess = _parse_tess_directory(sections)
    finder = _PartFinder(search_roots or [os.path.dirname(os.path.abspath(path))])
    meshes: dict[str, Mesh] = {}
    warnings: list[str] = []
    sub_cache: dict[str, Document] = {}

    def part_mesh(model, comp_key_candidates):
        key = model.get("swName") + "|" + (model.get("swConfigurationName") or "")
        if key in meshes:
            return meshes[key], "assembly cache"
        for ck in comp_key_candidates:
            loc = tess.get(ck)
            if loc:
                blob, s, e = loc
                m = mesh_from_blob(sections[blob], s, e)
                if m.triangle_count:
                    meshes[key] = m
                    return m, "assembly cache"
        fref = files.get(model.get("swFileRef"))
        fpath = finder.find(fref.get("swPath")) if fref is not None else None
        if fpath:
            try:
                m = load_part(fpath).root.children[0].mesh
                meshes[key] = m
                return m, os.path.basename(fpath)
            except SolidWorksFormatError as e:
                warnings.append(f"{model.get('swName')}: {e}")
        else:
            warnings.append(f"{model.get('swName')}: no geometry in the assembly and part file not found")
        return None, None

    def build(model, parent_name, depth=0) -> list[SceneNode]:
        nodes = []
        for ref in model.findall("sw:swReference", ns):
            if ref.get("swSuppressed") == "YES":
                continue
            child = models.get(ref.get("swModelRef"))
            if child is None:
                continue
            comp = f"{ref.get('swName')}-{ref.get('swReferenceNumber')}"
            node = SceneNode(name=comp, matrix=_norm_matrix((ref.get("swTransform") or "").split()),
                             hidden=ref.get("swHidden") == "YES")
            fref = files.get(child.get("swFileRef"))
            is_asm = fref is not None and fref.get("swDocType") == "ASSEMBLY"
            if is_asm or child.findall("sw:swReference", ns):
                if child.findall("sw:swReference", ns) and depth < 32:
                    node.children = build(child, child.get("swName"), depth + 1)
                else:
                    sub = finder.find(fref.get("swPath")) if fref is not None else None
                    if sub and depth < 32:
                        if sub not in sub_cache:
                            sub_cache[sub] = load_assembly(sub, search_roots, None)
                        node.children = sub_cache[sub].root.children
                    else:
                        warnings.append(f"{comp}: sub-assembly file not found")
            else:
                cands = [f"{comp}@{parent_name}", f"{comp}@{top.get('swName')}"]
                cands += [k for k in tess if k.startswith(comp + "@")]
                mesh, src = part_mesh(child, cands)
                if mesh is None:
                    continue
                node.part = child.get("swName")
                node.mesh = mesh
                node.source = (fref.get("swPath").replace("\\", "/").rsplit("/", 1)[-1]
                               if fref is not None else None)
            nodes.append(node)
        return nodes

    name = _stem(path)
    root = SceneNode(name=name, children=build(top, top.get("swName")))
    if not any(_iter_leaves(root)):
        raise SolidWorksFormatError("no component geometry could be decoded")
    return Document(path, "assembly", name, root, (sections.get("PreviewPNG"), sections.get("Preview")), warnings)


def _iter_leaves(node):
    if node.mesh is not None:
        yield node
    for c in node.children:
        yield from _iter_leaves(c)


def load(path: str, search_roots=None) -> Document:
    ext = os.path.splitext(path)[1].lower()
    sections = read_sections(path)
    if not sections:
        raise SolidWorksFormatError(
            "not a SolidWorks 2015+ file (older files must be opened and re-saved in a newer SolidWorks)")
    if ext == ".sldasm":
        return load_assembly(path, search_roots, sections)
    if ext == ".sldprt":
        return load_part(path, sections)
    raise SolidWorksFormatError(f"unsupported file type {ext}")


def leaves(doc: Document):
    return list(_iter_leaves(doc.root))
