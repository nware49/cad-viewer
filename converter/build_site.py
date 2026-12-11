#!/usr/bin/env python3
"""Build a static 3D-viewer website from a folder of SolidWorks files.

    python build_site.py SRC_DIR OUT_DIR [--compress] [--title "My project"]

SRC_DIR is searched recursively for .SLDASM and .SLDPRT files. OUT_DIR gets:

    index.html            gallery + full viewer, with copy-paste embed code
    embed.html            bare viewer for <iframe> embeds (?model=<slug>)
    cad-viewer.min.js     the <cad-viewer> web component (three.js bundled)
    manifest.json         every model: name, size, parts list, files
    models/<slug>.glb     one per assembly and part
    models/<slug>.png     SolidWorks' own preview image, as a thumbnail

Optional SRC_DIR/cad-web.json:

    {
      "title": "Dome Polishing Machine",
      "description": "One line shown under the title.",
      "featured": "POlisher Assembly Master",       // shown first
      "exclude": ["old/*", "*Test*"],               // glob patterns (relative paths)
      "colors": { "Bearing": "#c0c4ca", "Moon Legs": {"color": "#d9a066", "metallic": 0} },
      "background": "#eef0f3"
    }

Standard library only. --compress additionally runs gltfpack (via npx) to shrink
each model to roughly a fifth of its size.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import swcad  # noqa: E402

GLTFPACK = os.environ.get("GLTFPACK", "npx --yes gltfpack@1.3.0")


def slugify(s: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "model"


def find_cad(src: str, out: str, exclude: list[str]):
    out_abs = os.path.abspath(out)
    found = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "node_modules"
                             and os.path.abspath(os.path.join(dirpath, d)) != out_abs)
        for f in sorted(filenames):
            if f.startswith("~$") or not f.lower().endswith((".sldasm", ".sldprt")):
                continue
            rel = os.path.relpath(os.path.join(dirpath, f), src).replace(os.sep, "/")
            if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(f, pat) for pat in exclude):
                continue
            found.append(rel)
    # assemblies first, then parts, alphabetical within each
    found.sort(key=lambda r: (not r.lower().endswith(".sldasm"), r.lower()))
    return found


def parts_table(doc):
    counts: dict[str, int] = {}
    for leaf in swcad.leaves(doc):
        counts[leaf.part] = counts.get(leaf.part, 0) + 1
    return [{"name": k, "qty": v} for k, v in counts.items()]


def size_mm(doc):
    """Axis-aligned size of the whole model, in millimetres."""
    mn, mx = [float("inf")] * 3, [float("-inf")] * 3

    def mul(a, b):  # column-major 4x4
        return [sum(a[r + 4 * k] * b[k + 4 * c] for k in range(4)) for c in range(4) for r in range(4)]

    def walk(node, m):
        m = mul(m, node.matrix)
        if node.mesh is not None and node.mesh.positions and not node.hidden:
            p = node.mesh.positions
            for i in range(0, len(p), 3 * max(1, len(p) // 30000)):
                x, y, z = p[i], p[i + 1], p[i + 2]
                for a in range(3):
                    v = m[a] * x + m[4 + a] * y + m[8 + a] * z + m[12 + a]
                    mn[a] = min(mn[a], v); mx[a] = max(mx[a], v)
        for c in node.children:
            walk(c, m)

    walk(doc.root, [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0])
    return [round((b - a) * 1000, 2) if b >= a else 0 for a, b in zip(mn, mx)]


def compress(path: str) -> bool:
    tmp = path + ".tmp.glb"
    cmd = GLTFPACK.split() + ["-i", path, "-o", tmp, "-cc", "-kn", "-km", "-ke"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"    gltfpack failed, keeping the uncompressed model ({e})", file=sys.stderr)
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    os.replace(tmp, path)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--title")
    ap.add_argument("--compress", action="store_true", help="shrink models with gltfpack (needs Node.js)")
    ap.add_argument("--viewer", default=os.path.join(HERE, "..", "viewer", "dist", "cad-viewer.min.js"))
    ap.add_argument("--repo-url", default="", help="link back to the source repository")
    ap.add_argument("--commit", default="", help="commit the site was built from")
    ap.add_argument("--no-edges", action="store_true", help="leave CAD edge lines out of the models")
    args = ap.parse_args(argv)

    cfg_path = os.path.join(args.src, "cad-web.json")
    cfg = {}
    if os.path.exists(cfg_path):
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    title = args.title or cfg.get("title") or os.path.basename(os.path.abspath(args.src)).replace("-", " ")
    files = find_cad(args.src, args.out, cfg.get("exclude", []))
    if not files:
        print(f"No .SLDASM or .SLDPRT files found under {args.src}", file=sys.stderr)
        return 1

    models_dir = os.path.join(args.out, "models")
    os.makedirs(models_dir, exist_ok=True)
    manifest = {"title": title, "description": cfg.get("description", ""), "background": cfg.get("background", ""),
                "repo": args.repo_url, "commit": args.commit,
                "generated": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "models": []}
    used = set()
    failures = 0
    for rel in files:
        t0 = time.time()
        path = os.path.join(args.src, rel)
        slug = base = slugify(os.path.splitext(rel)[0])
        n = 2
        while slug in used:
            slug = f"{base}-{n}"; n += 1
        used.add(slug)
        try:
            doc = swcad.load(path, search_roots=[args.src])
        except Exception as e:  # keep going: one bad file must not sink the site
            failures += 1
            print(f"  ✗ {rel}: {e}", file=sys.stderr)
            manifest["models"].append({"slug": slug, "name": os.path.splitext(os.path.basename(rel))[0],
                                       "file": rel, "error": str(e)})
            continue
        glb_path = os.path.join(models_dir, slug + ".glb")
        with open(glb_path, "wb") as fh:
            fh.write(swcad.to_glb(doc, colors=cfg.get("colors"), edges=not args.no_edges))
        packed = compress(glb_path) if args.compress else False
        thumb = doc.thumbnail_png()
        if thumb:
            with open(os.path.join(models_dir, slug + ".png"), "wb") as fh:
                fh.write(thumb)
        leaves = swcad.leaves(doc)
        entry = {
            "slug": slug, "name": doc.name, "kind": doc.kind, "file": rel,
            "glb": f"models/{slug}.glb", "thumb": f"models/{slug}.png" if thumb else None,
            "bytes": os.path.getsize(glb_path), "compressed": packed,
            "components": len(leaves), "parts": parts_table(doc),
            "triangles": sum(l.mesh.triangle_count for l in {id(l.mesh): l for l in leaves}.values()),
            "size_mm": size_mm(doc), "warnings": doc.warnings,
        }
        manifest["models"].append(entry)
        print(f"  ✓ {rel} → models/{slug}.glb  {entry['components']} components, {entry['triangles']} triangles, "
              f"{entry['bytes'] / 1e6:.2f} MB, {time.time() - t0:.1f}s")
        for w in doc.warnings:
            print(f"      ! {w}")

    featured = cfg.get("featured")
    if featured:
        manifest["models"].sort(key=lambda m: m["name"] != featured and m["file"] != featured)

    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
    site = os.path.join(HERE, "site")
    for f in os.listdir(site):
        shutil.copy(os.path.join(site, f), os.path.join(args.out, f))
    shutil.copy(args.viewer, os.path.join(args.out, "cad-viewer.min.js"))
    lic = os.path.join(os.path.dirname(args.viewer), "THIRD_PARTY_LICENSES.txt")
    if os.path.exists(lic):
        shutil.copy(lic, os.path.join(args.out, "THIRD_PARTY_LICENSES.txt"))
    open(os.path.join(args.out, ".nojekyll"), "w").close()
    ok = len(files) - failures
    print(f"Built {ok} of {len(files)} models into {args.out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
