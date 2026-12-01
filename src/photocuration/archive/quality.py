"""Measure every photo in each gallery and sort it into a quality tier, before any upscaling. Changes no pixels.

    python3 -m photocuration quality [--config FILE]   # writes <gallery>/process/plan.tsv, quality.tsv, quality.html

Measures, per photo:
  - size, and the scale a 16:9 frame (config quality.frame, default 1920x1080) needs from its largest 16:9 crop
  - sharpness: the standard deviation of the Laplacian (8-neighbour) on a gray copy scaled to a 600 px long edge, up or
    down, so photos of different sizes compare fairly; reported as ImageMagick reports it (x1000, on a 0..1 scale).
    Higher is sharper; low means soft, missed focus, or too small to hold detail
  - JPEG quality, estimated from the luminance quantization table (low means blocking)
  - border: the mean standard deviation of the four 4% edge strips (low means a plain ground)
Flags: soft (in the gallery's bottom 10% for sharpness), blocky (JPEG quality under 70).

Tiers, by the long edge and sharpness (all thresholds in config `quality`):
  ready     1200 px and up, sharpness 12 and up: ships as it is
  upscale   700 to 1199 px, sharpness 12 and up: one careful 2x, then a 100% check (upscale-qc)
  look      sharpness under 12 at 700 px or more: measurably soft; a person's eye decides
  cut       under 700 px: proposed out. A sharp one is marked "standout?" in case it is the only photo of its piece
A person's overrides live in the config: `look` (codes the eye moved to look, though they measure fine) and
`keep_small` (codes, or "all", that stay in as upscale though they measure cut). Nothing is removed here: removals go
through the review page, which logs every one.

Provenance: private-client/galleries/tools/probe.py (the measures and the frame scale) and
private-client/galleries/tools/quality.py (the tiers and the page), generalized: the original measured with ImageMagick;
this port measures with Pillow alone (tests/test_archive.py checks it against ImageMagick when `magick` is installed),
and the galleries, eye overrides and thresholds are config.
"""
from __future__ import annotations

import csv
import html
import math
from collections import Counter
from pathlib import Path

from PIL import Image, ImageMath, ImageStat

from ..config import Config
from . import catalog as C
from .galleries import read_manifest

ORDER = ["ready", "upscale", "look", "cut"]
# The IJG standard luminance table (JPEG Annex K), in natural order, for estimating a file's quality setting
STD_LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
            14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
            49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]


def sharpness(im: Image.Image) -> float:
    """Std. dev. of the 8-neighbour Laplacian at a 600 px long edge, x1000 on a 0..1 scale (ImageMagick's units)."""
    g = im.convert("L")
    k = 600 / max(g.size)
    g = g.resize((max(3, round(g.width * k)), max(3, round(g.height * k))), Image.LANCZOS).convert("F")
    W, H = g.size
    c = g.crop((1, 1, W - 1, H - 1))
    nb = [g.crop((1 + dx, 1 + dy, W - 1 + dx, H - 1 + dy))
          for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    lap = ImageMath.lambda_eval(lambda a: a["c"] * 8 - (a["n0"] + a["n1"] + a["n2"] + a["n3"] + a["n4"] + a["n5"]
                                                         + a["n6"] + a["n7"]),
                                c=c, **{f"n{i}": n for i, n in enumerate(nb)})
    d = C.pixels(lap)
    n = len(d)
    s = sum(d)
    s2 = sum(x * x for x in d)
    var = max(0.0, s2 / n - (s / n) ** 2)
    # ImageMagick normalizes a zero-sum kernel so its positive weights sum to 1 (convolve:scale=!): divide by 8.
    return math.sqrt(var) / 8 / 255 * 1000


def jpeg_quality(im: Image.Image) -> int | str:
    """The IJG quality setting that would produce this luminance table (the estimate ImageMagick's %Q makes)."""
    q = getattr(im, "quantization", None)
    if not q or 0 not in q:
        return ""
    table = list(q[0])
    if len(table) != 64:
        return ""
    # Pillow returns the table in natural (row-major) order, the order of STD_LUMA.
    scale = sum(table[i] * 100 / STD_LUMA[i] for i in range(64)) / 64
    if scale <= 0:
        return ""
    quality = (200 - scale) / 2 if scale <= 100 else 5000 / scale
    return max(1, min(100, round(quality)))


def border(im: Image.Image) -> float:
    """Mean std. dev. of the four 4% edge strips on a 400x400 gray copy, x100 on a 0..1 scale."""
    g = im.convert("L").resize((400, 400), Image.LANCZOS)
    s = 16  # 4% of 400
    strips = [g.crop((0, 0, 400, s)), g.crop((0, 400 - s, 400, 400)), g.crop((0, 0, s, 400)), g.crop((400 - s, 0, 400, 400))]
    return sum(ImageStat.Stat(x).stddev[0] for x in strips) / 4 / 255 * 100


def measure(path: Path) -> dict | None:
    try:
        im = C.open_image(path)
    except Exception:
        return None
    try:
        im.seek(0)  # the first frame of a GIF or a multi-page TIFF
    except Exception:
        pass
    w, h = im.size
    return {"w": w, "h": h, "sharp": sharpness(im), "q": jpeg_quality(im) if path.suffix.lower() in (".jpg", ".jpeg") else "",
            "border": border(im)}


def frame_scale(cfg: Config, w: int, h: int) -> float:
    fw, fh = cfg["quality"]["frame"]
    crop_w = min(w, h * fw / fh)
    return round(fw / crop_w, 2)


def band(scale: float) -> str:
    return "down" if scale <= 1 else "light" if scale <= 1.5 else "careful" if scale <= 2 else "small-source"


def probe(cfg: Config, g: str) -> list[dict]:
    """Step one: measure into <gallery>/process/plan.tsv. Re-measures only photos it hasn't measured."""
    d = cfg.gallery_dir(g)
    plan_p = d / "process" / "plan.tsv"
    old = {}
    if plan_p.exists():
        with open(plan_p, newline="") as f:
            old = {r["sha"]: r for r in csv.DictReader(f, delimiter="\t")}
    out = []
    for r in read_manifest(cfg, g):
        if r["sha"] in old and not old[r["sha"]].get("error"):
            out.append(old[r["sha"]])
            continue
        m = measure(cfg.workspace / r["file"])
        if not m:
            out.append({"sha": r["sha"], "code": r["code"], "error": "unreadable"})
            continue
        s = frame_scale(cfg, m["w"], m["h"])
        out.append({"sha": r["sha"], "code": r["code"], "w": m["w"], "h": m["h"], "sharp": round(m["sharp"], 1),
                    "jpeg_q": m["q"], "border": round(m["border"], 1), "scale": s, "band": band(s), "error": ""})
    ok = [o for o in out if not o.get("error")]
    cut = sorted(float(o["sharp"]) for o in ok)[max(0, len(ok) * cfg["quality"]["soft_percentile"] // 100 - 1)] if ok else 0
    for o in ok:
        flags = []
        if float(o["sharp"]) <= cut:
            flags.append("soft")
        if str(o["jpeg_q"]).isdigit() and int(o["jpeg_q"]) < cfg["quality"]["blocky_q"]:
            flags.append("blocky")
        o["flags"] = ",".join(flags)
    cols = ["sha", "code", "w", "h", "sharp", "jpeg_q", "border", "scale", "band", "flags", "error"]
    plan_p.parent.mkdir(parents=True, exist_ok=True)
    with open(plan_p, "w", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    return out


def tier(cfg: Config, long_edge: int, sharp: float) -> str:
    q = cfg["quality"]
    if long_edge >= q["ready_edge"]:
        return "ready" if sharp >= q["sharp_min"] else "look"
    if long_edge >= q["upscale_edge"]:
        return "upscale" if sharp >= q["sharp_min"] else "look"
    return "cut"


def tiers(cfg: Config, g: str) -> list[dict]:
    plan = {r["sha"]: r for r in probe(cfg, g)}
    q = cfg["quality"]
    look = set(q["look"])
    keep_small = q["keep_small"]
    out = []
    for r in read_manifest(cfg, g):
        p = plan[r["sha"]]
        if p.get("error"):
            continue
        long_edge, sharp = max(int(p["w"]), int(p["h"])), float(p["sharp"] or 0)
        t = tier(cfg, long_edge, sharp)
        why = "measured"
        if t in ("ready", "upscale") and r["code"] in look:
            t, why = "look", "a person's eye (config quality.look)"
        if t == "cut" and (keep_small == "all" or r["code"] in keep_small):
            t, why = "upscale", "kept small (config quality.keep_small)"
        out.append(dict(code=r["code"], tier=t, why=why, standout="yes" if t == "cut" and sharp >= q["sharp_min"] else "",
                        long_edge=long_edge, sharp=sharp, jpeg_q=p["jpeg_q"], flags=p.get("flags", ""),
                        category=r["category"], note=r["note"], sha=r["sha"]))
    with open(cfg.gallery_dir(g) / "process" / "quality.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, list(out[0]) if out else ["code"], delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    return out


PAGE_STYLE = """<style>
:root{--bg:#fafaf7;--fg:#222;--card:#fff;--line:#e3e3e3;--mute:#666;--amber:#a06d10}
@media (prefers-color-scheme:dark){:root{--bg:#1b1b1b;--fg:#eee;--card:#262626;--line:#3a3a3a;--mute:#aaa;--amber:#f0b429}}
body{font:14px/1.4 -apple-system,system-ui,sans-serif;margin:0 16px 40px;background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:1}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
figure{margin:0;background:var(--card);border:1px solid var(--line);padding:4px}figure.so{outline:3px solid var(--amber)}
img{width:100%;aspect-ratio:1;object-fit:contain;display:block;background:#eee}
figcaption{font-size:12px;padding:4px 2px;color:var(--mute)}figcaption em{color:var(--amber)}
h3{margin:22px 0 8px;text-transform:capitalize}a{color:inherit}</style>"""


def run(cfg: Config) -> dict:
    summary, sections = {}, []
    for gal in cfg.galleries():
        g = gal["name"]
        out = tiers(cfg, g)
        s = summary[g] = {t: sum(o["tier"] == t for o in out) for t in ORDER}
        s["standout?"] = sum(o["standout"] == "yes" for o in out)
        blocks = []
        for t in ORDER:
            items = sorted((o for o in out if o["tier"] == t), key=lambda o: -o["sharp"])
            if not items:
                continue
            cells = "".join(
                f'<figure class="{"so" if o["standout"] else ""}">'
                f'<img loading="lazy" src="library/thumbs/{o["sha"]}.jpg" alt="{html.escape(o["note"] or o["category"])}">'
                f'<figcaption><b>{o["code"]}</b> {o["long_edge"]} px · sharp {o["sharp"]:.0f}'
                + (f' · {html.escape(o["flags"])}' if o["flags"] else "")
                + (" · <em>standout?</em>" if o["standout"] else "")
                + (f'<br><i>{html.escape(o["why"])}</i>' if o["why"] != "measured" else "")
                + f'<br>{html.escape(o["note"])}</figcaption></figure>' for o in items)
            blocks.append(f"<h3>{t} · {len(items)}</h3><div class=grid>{cells}</div>")
        sections.append(f'<section id="{g}"><h2>{html.escape(gal.get("label", g))}: '
                        + " · ".join(f"{t} {s[t]}" for t in ORDER) + "</h2>" + "".join(blocks) + "</section>")
    nav = " · ".join(f'<a href="#{g["name"]}">{html.escape(g.get("label", g["name"]))}</a>' for g in cfg.galleries())
    (cfg.workspace / "quality.html").write_text(
        f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>Photo quality</title>{PAGE_STYLE}<header><b>Photo quality</b> (sharpest first in each tier) · {nav} · "
        f"amber = small but sharp (standout?)</header>{''.join(sections)}</html>")
    total = Counter()
    for s in summary.values():
        total.update({k: v for k, v in s.items()})
    print("quality: " + " · ".join(f"{t} {total[t]}" for t in ORDER) + f" · standout? {total['standout?']}"
          + f"  -> {cfg.workspace / 'quality.html'}")
    return summary
