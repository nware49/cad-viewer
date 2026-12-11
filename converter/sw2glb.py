#!/usr/bin/env python3
"""Convert one SolidWorks part or assembly to a .glb file.

    python sw2glb.py "My Assembly.SLDASM"              -> My Assembly.glb
    python sw2glb.py part.SLDPRT -o out/part.glb --info

Assemblies use the geometry SolidWorks cached inside the assembly; part files
next to it (or under --search) are used for any component not cached.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import swcad  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help=".SLDPRT or .SLDASM file")
    ap.add_argument("-o", "--output", help="output .glb (default: next to the input)")
    ap.add_argument("--search", action="append", help="extra folder to look for part files in")
    ap.add_argument("--no-edges", action="store_true", help="leave out CAD edge lines")
    ap.add_argument("--info", action="store_true", help="list components")
    args = ap.parse_args(argv)

    roots = [os.path.dirname(os.path.abspath(args.input))] + (args.search or [])
    try:
        doc = swcad.load(args.input, search_roots=roots)
    except swcad.SolidWorksFormatError as e:
        print(f"{args.input}: {e}", file=sys.stderr)
        return 1
    out = args.output or os.path.splitext(args.input)[0] + ".glb"
    with open(out, "wb") as fh:
        fh.write(swcad.to_glb(doc, edges=not args.no_edges))
    leaves = swcad.leaves(doc)
    if args.info:
        for leaf in leaves:
            print(f"  {leaf.name:40s} {leaf.mesh.triangle_count:7d} triangles{'  (hidden)' if leaf.hidden else ''}")
    for w in doc.warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(f"{out}: {doc.kind}, {len(leaves)} components, {os.path.getsize(out) / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
