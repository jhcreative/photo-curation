"""The 100% check for upscaled photos: what the upscaler made, beside what the photo held. Changes no originals.

    python3 -m photocuration upscale-qc stage     # copy the upscale and look tiers to <workspace>/upscale/in/<code>.jpg
    (run your upscaler on upscale/in/, saving its results to upscale/out/ under the same names; any suffix the tool
     appends after the code, like "R014-upscaled-2x.jpg", is fine)
    python3 -m photocuration upscale-qc           # writes upscale/qc/ crops and upscale-qc.html

For each result in upscale/out/ whose name starts with a staged input's code, two crops of the same spot (the centre,
where the subject almost always sits), config upscale.crop px square:
  - a: the original, enlarged to the result's size with a plain resample (what the photo holds)
  - b: the result at 100% (what the model made of it)
Side by side they show what the model added. The rule: never invent the subject. Texture, facets, stones and links
must be the ones in the original; a soft result beats an invented one. A person names the rejects; the page records
nothing on its own.

The demo has no upscaler, so it runs `upscale-qc --stand-in`: a plain 2x Lanczos resample as the "result", labelled
as a stand-in on the page, to show the page working, not to judge anything.

Provenance: heather-reilly/galleries/tools/upscale_qc.py, generalized: the original drove ImageMagick and one vendor's
file naming; this port uses Pillow, takes any upscaler's output named by code, and adds the staging step.
"""
from __future__ import annotations

import csv
import html
import shutil
from pathlib import Path

from PIL import Image

from ..config import Config
from .galleries import read_manifest


def dirs(cfg: Config) -> tuple[Path, Path, Path]:
    u = cfg["upscale"]
    inp, out = cfg.workspace / u["in"], cfg.workspace / u["out"]
    return inp, out, inp.parent / "qc"


def stage(cfg: Config, tiers=("upscale", "look")) -> int:
    inp, out, _ = dirs(cfg)
    inp.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for g in cfg.galleries():
        q = cfg.gallery_dir(g["name"]) / "process" / "quality.tsv"
        if not q.exists():
            raise SystemExit("no quality.tsv: run `quality` first")
        man = {r["sha"]: r for r in read_manifest(cfg, g["name"])}
        with open(q, newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["tier"] in tiers and r["sha"] in man:
                    src = cfg.workspace / man[r["sha"]]["file"]
                    dest = inp / f"{r['code']}{src.suffix.lower()}"
                    if not dest.exists():
                        shutil.copyfile(src, dest)
                    n += 1
    print(f"upscale-qc: {n} photos staged in {inp} (tiers: {', '.join(tiers)})")
    return n


def stand_in(cfg: Config, factor: int = 2) -> int:
    """No upscaler in the demo: a plain resample stands in, so the page can be seen working."""
    inp, out, _ = dirs(cfg)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for p in sorted(inp.glob("*")):
        dest = out / f"{p.stem}-standin-{factor}x.jpg"
        if dest.exists():
            continue
        im = Image.open(p).convert("RGB")
        im.resize((im.width * factor, im.height * factor), Image.LANCZOS).save(dest, "JPEG", quality=90)
        n += 1
    return n


def centre(im: Image.Image, side: int) -> Image.Image:
    w, h = im.size
    s = min(side, w, h)
    x, y = (w - s) // 2, (h - s) // 2
    return im.crop((x, y, x + s, y + s))


def run(cfg: Config, standin: bool = False) -> int:
    inp, out, qc = dirs(cfg)
    if not inp.exists() or not any(inp.iterdir()):
        stage(cfg)
    if standin:
        stand_in(cfg)
    qc.mkdir(parents=True, exist_ok=True)
    staged = {p.stem: p for p in inp.glob("*")}
    side = cfg["upscale"]["crop"]
    rows = []
    for res in sorted(out.glob("*")) if out.exists() else []:
        stem = next((s for s in sorted(staged, key=len, reverse=True)
                     if res.stem == s or res.stem.startswith(s + "-") or res.stem.startswith(s + "_")), None)
        if not stem:
            continue
        src = staged[stem]
        o, u = Image.open(src).convert("RGB"), Image.open(res).convert("RGB")
        a, b = qc / f"{stem}-a.jpg", qc / f"{stem}-b.jpg"
        centre(o.resize(u.size, Image.BICUBIC), side).save(a, "JPEG", quality=88)
        centre(u, side).save(b, "JPEG", quality=88)
        rows.append((stem, f"{o.width}×{o.height}", f"{u.width}×{u.height}", "standin" in res.stem))
    cells = "".join(
        f'<section><h3>{html.escape(s)} <small>{o} → {u}{" · stand-in resample, not a model" if si else ""}</small></h3>'
        f'<div class=pair><figure><img src="upscale/qc/{html.escape(s)}-a.jpg" alt="{html.escape(s)}, original enlarged plainly">'
        f'<figcaption>original, plain enlargement</figcaption></figure>'
        f'<figure><img src="upscale/qc/{html.escape(s)}-b.jpg" alt="{html.escape(s)}, upscaler result at 100%">'
        f"<figcaption>result at 100%</figcaption></figure></div></section>" for s, o, u, si in rows)
    (cfg.workspace / "upscale-qc.html").write_text(
        f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Upscale check</title>
<style>body{{font:14px/1.4 -apple-system,system-ui,sans-serif;margin:0 16px 40px;background:#1d1d1d;color:#eee}}
header{{position:sticky;top:0;background:#1d1d1d;padding:10px 0;border-bottom:1px solid #444;z-index:1}}
.pair{{display:grid;grid-template-columns:1fr 1fr;gap:8px;max-width:1220px}}figure{{margin:0}}
img{{width:100%;max-width:{side}px;display:block}}figcaption{{font-size:12px;color:#aaa}}
h3{{margin:26px 0 6px}}small{{color:#999;font-weight:normal}}</style>
<header><b>Upscale check</b> · {len(rows)} results · the same {side} px crop: left the original enlarged plainly, right
the result at 100%. Reject anything that invents the subject (new texture, facets, links) or still looks soft.</header>
{cells}</html>""")
    print(f"upscale-qc: {len(rows)} results ready for the 100% check"
          + (" (stand-in resamples, not a model)" if standin else "") + f" -> {cfg.workspace / 'upscale-qc.html'}")
    return len(rows)
