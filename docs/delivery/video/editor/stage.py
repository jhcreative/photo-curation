#!/usr/bin/env python3
"""stage.py: set up (or reset) the SCRATCH COPY of the HRH repo for one take of the editor clip (Henry, 2026-12-05).

    python3 -I stage.py <copy-root>

Refuses the real repo (~/jhc/clients/heather-reilly) and anything that is a git checkout. In the copy only:
  - the piece's cover becomes the machine's proposed crop (galleries/_crop/proposals.json, C087), cut from the kept
    original (<cover>.uncropped.jpg), so the contact sheet shows what the machine framed;
  - its hand edit leaves the copy's galleries/_crop/edits.json, so the editor opens on the whole original.
The take then re-makes John's edit (2026-11-23) on camera. Writes before.jpg (the machine's crop) beside this file's out/.
"""
import json, sys
from pathlib import Path

from PIL import Image

SLUG = "hammered-silver-stacked-bands"
root = Path(sys.argv[1]).resolve()
real = (Path.home() / "jhc/clients/heather-reilly").resolve()
if root == real or (root / ".git").exists():
    sys.exit(f"stage: refusing {root}: only a scratch copy, never the repo")
P = {r["slug"]: r for r in json.loads((root / "galleries/_crop/proposals.json").read_text())}[SLUG]
cover = root / P["file"]
orig = cover.with_name(cover.stem + ".uncropped.jpg")
Image.open(orig).convert("RGB").crop(tuple(P["box"])).save(cover, "JPEG", quality=92, subsampling=0)
edits_p = root / "galleries/_crop/edits.json"
edits = json.loads(edits_p.read_text())
edits.pop(SLUG, None)
edits_p.write_text(json.dumps(edits, indent=1) + "\n")
out = Path(__file__).resolve().parent / "out"
out.mkdir(exist_ok=True)
Image.open(cover).save(out / "before.jpg", quality=95, subsampling=0)
print(f"stage: {SLUG} = machine crop {P['box']} of {Image.open(orig).size}; {len(edits)} hand edits left in the copy")
