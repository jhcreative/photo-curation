"""Find photos of the same piece in a gallery and propose which one or two to keep.

    python3 -m photocuration dedupe candidates [--config FILE]   # candidate groups + group sheets for a visual check
    python3 -m photocuration dedupe score [--config FILE]        # after process/groups.tsv is confirmed: keepers

Exact copies never get this far: ingest keeps one original per SHA-256. A duplicate here is the same PIECE, not the
same file. Candidates come from three signals, any of which links two photos:
  - the same shot: difference-hash distance <= 10 (config dedupe.dhash_max): a resize, a re-save, a blurred copy
  - the same description and colour: word overlap of the reviewers' notes times the colour match (a hue histogram of
    the centre); colourless pieces lean on the words
  - the same description, word for word (only for a note of at least dedupe.min_note_words content words, so a bare
    "Ring" never links two different rings)
Photos are grouped by average linkage (a photo joins a group only if it resembles the group on average, >= 0.45), so
loose links can't chain unrelated pieces together.

A person (or a model, looking at the group sheets) confirms each group in process/groups.tsv: `group<TAB>code code ...`.
Lesson from the archive this came from: one stone gets described two ways ("square emerald", "emerald-cut emerald"),
so the visual check must compare the pieces themselves, not the notes; and a person keeps a third shot when its angle
adds something.

Scoring, within a confirmed group: 1. the least upscaling the frame needs (anything over 4x can't be made honest);
2. sharpness; 3. the plainest ground. Keep at most two: the best product shot and, only if the group has one, the best
context shot (category role "context" in the config: worn, in hand). Everything else is proposed for removal; the
review page's Duplicates view pre-selects it, and nothing is removed until a person saves.

Provenance: heather-reilly/galleries/tools/dedupe.py, generalized: the stop words, the category roles, the thresholds
and the catalog path are config; the jewelry category codes are gone.
"""
from __future__ import annotations

import colorsys
import csv
import math
import re

from PIL import Image, ImageDraw, ImageFont

from ..config import Config
from . import catalog as C
from .galleries import read_manifest


def rows(cfg: Config, g: str) -> list[dict]:
    p = cfg.gallery_dir(g) / "process" / "plan.tsv"
    if not p.exists():
        raise SystemExit(f"{g}: no process/plan.tsv: run `quality` first")
    with open(p, newline="") as f:
        plan = {r["sha"]: r for r in csv.DictReader(f, delimiter="\t")}
    out = []
    for r in read_manifest(cfg, g):
        pl = plan.get(r["sha"])
        if not pl:
            raise SystemExit(f"{g}: {r['code']} has no plan row: run `quality` first")
        out.append({**pl, **r, "role": cfg.category(r["category"]).get("role", "product")})
    return out


def stop_words(cfg: Config) -> set[str]:
    s = set(cfg["dedupe"]["stop_words"].split())
    for c in cfg["categories"]:  # every photo in a category shares its name: it can't tell two pieces apart
        s |= {c["name"], c["name"] + "s"}
    return s


def words(note: str, stop: set[str]) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", note.lower()) if w not in stop and len(w) > 1}


def hue_sig(thumb) -> tuple[list[float], float]:
    im = Image.open(thumb).convert("RGB")
    w, h = im.size
    im = im.crop((int(w * .2), int(h * .2), int(w * .8), int(h * .8))).resize((48, 48))
    bins = [0.0] * 12
    for r, g, b in C.pixels(im):
        hh, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > .25 and v > .2:
            bins[int(hh * 12) % 12] += s
    n = math.sqrt(sum(x * x for x in bins)) or 1
    return [x / n for x in bins], sum(bins) / (48 * 48)


def group(cfg: Config, R: list[dict]) -> list[list[dict]]:
    """Average-linkage groups over the three signals. Returns every group, singletons included."""
    db = C.connect(cfg.catalog, cfg["tag_precedence"])
    dh = dict(db.execute("SELECT sha, dhash FROM image"))
    db.close()
    d = cfg["dedupe"]
    stop = stop_words(cfg)
    sig = {r["sha"]: hue_sig(cfg.library / "thumbs" / f"{r['sha']}.jpg") for r in R}
    W = {r["sha"]: words(r["note"], stop) for r in R}
    by = {r["sha"]: r for r in R}

    def sim(A: str, B: str) -> float:
        if C.hamming(dh.get(A), dh.get(B)) <= d["dhash_max"]:
            return 1.0
        (ha, sa), (hb, sb) = sig[A], sig[B]
        j = len(W[A] & W[B]) / (len(W[A] | W[B]) or 1)
        if sa > d["colorless"] and sb > d["colorless"]:
            color = sum(x * y for x, y in zip(ha, hb))
        elif sa <= d["colorless"] and sb <= d["colorless"]:
            color = .6  # both colourless: colour can't confirm, so the words must carry it
        else:
            color = 0.0
        a, b = by[A]["note"].strip().lower(), by[B]["note"].strip().lower()
        same = .9 if a and a == b and len(W[A]) >= d["min_note_words"] else 0
        return max(same * (1 if color >= .6 else .5), j * color)

    shas = [r["sha"] for r in R]
    S = {}
    for i, A in enumerate(shas):
        for B in shas[i + 1:]:
            v = sim(A, B)
            if v > 0:
                S[frozenset((A, B))] = v
    clusters = {A: [A] for A in shas}

    def avg(c1, c2):
        tot = sum(S.get(frozenset((x, y)), 0) for x in clusters[c1] for y in clusters[c2])
        return tot / (len(clusters[c1]) * len(clusters[c2]))

    while True:
        best, pair = d["link"], None
        keys = list(clusters)
        for i, c1 in enumerate(keys):
            for c2 in keys[i + 1:]:
                if not any(frozenset((x, y)) in S for x in clusters[c1] for y in clusters[c2]):
                    continue
                v = avg(c1, c2)
                if v >= best:
                    best, pair = v, (c1, c2)
        if not pair:
            break
        clusters[pair[0]] += clusters.pop(pair[1])
    return [[by[x] for x in v] for v in clusters.values()]


def candidates(cfg: Config, g: str) -> list[list[dict]]:
    R = rows(cfg, g)
    groups = group(cfg, R)
    multi = sorted((v for v in groups if len(v) > 1), key=lambda v: (-len(v), v[0]["code"]))
    proc = cfg.gallery_dir(g) / "process"
    with open(proc / "groups-candidates.tsv", "w") as f:
        for n, v in enumerate(multi, 1):
            f.write(f"G{n:02d}\t" + " ".join(r["code"] for r in v) + "\n")
    # Group sheets: one row per group, up to 8 photos, each labelled with its code; then the loners, so a visual check
    # can attach one to a group.
    sheets = proc / "group-sheets"
    sheets.mkdir(exist_ok=True)
    for old in sheets.glob("*.jpg"):
        old.unlink()
    CELL, PER_ROW, ROWS = 220, 8, 6
    font = ImageFont.load_default(size=22)
    lines = []
    for n, v in enumerate(multi, 1):
        for k in range(0, len(v), PER_ROW):
            lines.append((f"G{n:02d}" + ("" if k == 0 else "+"), v[k:k + PER_ROW]))
    singles = [v[0] for v in groups if len(v) == 1]
    for k in range(0, len(singles), PER_ROW):
        lines.append(("single", singles[k:k + PER_ROW]))
    s = 0
    for s, i in enumerate(range(0, len(lines), ROWS), 1):
        chunk = lines[i:i + ROWS]
        sheet = Image.new("RGB", (80 + PER_ROW * CELL, len(chunk) * CELL), "white")
        dr = ImageDraw.Draw(sheet)
        for y, (label, items) in enumerate(chunk):
            dr.text((6, y * CELL + 8), label, fill="black", font=font)
            for x, r in enumerate(items):
                im = Image.open(cfg.library / "thumbs" / f"{r['sha']}.jpg").convert("RGB")
                im.thumbnail((CELL - 8, CELL - 34))
                sheet.paste(im, (80 + x * CELL + 4, y * CELL + 30))
                dr.rectangle([80 + x * CELL + 4, y * CELL + 2, 80 + x * CELL + 74, y * CELL + 28], fill="yellow")
                dr.text((80 + x * CELL + 8, y * CELL + 3), r["code"], fill="black", font=font)
            dr.line([0, (y + 1) * CELL - 1, sheet.width, (y + 1) * CELL - 1], fill="#ccc")
        sheet.save(sheets / f"{s:02d}.jpg", quality=85)
    print(f"dedupe {g}: {len(R)} photos, {len(multi)} candidate groups covering {sum(len(v) for v in multi)} photos; "
          f"{len(R) - sum(len(v) for v in multi)} stand alone -> process/groups-candidates.tsv, {s} group sheets")
    return multi


def score(cfg: Config, g: str, unconfirmed_ok: bool = False) -> list[dict]:
    """Keepers within each confirmed group -> process/dupes.tsv (what the review page's Duplicates view shows)."""
    R = {r["code"]: r for r in rows(cfg, g)}
    proc = cfg.gallery_dir(g) / "process"
    src = proc / "groups.tsv"
    confirmed = src.exists()
    if not confirmed:
        if not unconfirmed_ok:
            raise SystemExit(f"{g}: no process/groups.tsv: confirm the candidates first (copy groups-candidates.tsv "
                             "and edit it after looking at the group sheets)")
        src = proc / "groups-candidates.tsv"
        if not src.exists():
            return []
    out = []
    for line in src.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        gid, codes = line.split("\t")[:2]  # a third column is a comment
        members = [R[c] for c in codes.split() if c in R]
        if len(members) < 2:
            continue

        def key(r):
            if not r.get("scale"):  # unreadable in the probe: never the keeper
                return (True, 99.0, 0.0, 99.0)
            s = float(r["scale"])
            return (s > 4, max(s, 1.0), -float(r["sharp"]), float(r["border"]))
        prod = sorted((r for r in members if r["role"] != "context"), key=key)
        ctx = sorted((r for r in members if r["role"] == "context"), key=key)
        keep = {}
        if prod:
            keep[prod[0]["sha"]] = "keep: best product shot"
        if ctx:
            keep[ctx[0]["sha"]] = "keep: best context shot"
        for r in members:
            why = keep.get(r["sha"])
            if not why:
                best = next((x for x in members if x["sha"] in keep and (x["role"] == "context") == (r["role"] == "context")), None)
                why = f"remove: {best['code']} is larger, sharper or plainer" if best else "remove: another shot covers this piece"
            out.append({"group": gid, "code": r["code"], "sha": r["sha"], "action": why.split(":")[0], "why": why,
                        "w": r["w"], "h": r["h"], "scale": r["scale"], "sharp": r["sharp"], "border": r["border"],
                        "category": r["category"], "note": r["note"], "confirmed": "yes" if confirmed else "no"})
    cols = ["group", "code", "sha", "action", "why", "w", "h", "scale", "sharp", "border", "category", "note", "confirmed"]
    with open(proc / "dupes.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    k = sum(o["action"] == "keep" for o in out)
    print(f"dedupe {g}: {len(out)} photos in {len({o['group'] for o in out})} groups"
          + ("" if confirmed else " (UNCONFIRMED candidates)") + f"; keep {k}, propose removing {len(out) - k}"
          " -> process/dupes.tsv")
    return out
