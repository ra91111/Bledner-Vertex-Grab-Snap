# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild the VCO icon from editable triangle data; no Blender required."""
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
source = json.loads((root / 'assets/toolbar_icon.json').read_text())
triangles = source['triangles']
coords = bytes(v for t in triangles for p in t['xy'] for v in p)
colors = bytes(v for t in triangles for c in t['rgba'] for v in c)
(root / 'icons/grab_snap_108.dat').write_bytes(bytes(source['header']) + coords + colors)
