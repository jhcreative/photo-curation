"""The whole archive pipeline on the demo set, end to end, and a check of what it caught.

    python3 -m photocuration demo            # from the repo root; writes everything under out/ (git-ignored)

Steps: ingest (SHA-256 dedupe) -> build the galleries -> quality (measure and tier) -> dedupe candidates and scores
(the candidates stand in for a person's confirmation, and the pages say so) -> contact sheets for a model -> the
upscale check (real before/after pairs when the config names them, else a stand-in resample) -> the static review
pages. Then the check: SOURCES.tsv names each old low-resolution or earlier-edited version and the original it came
from, and the run reports how many of those the engine put in one group with their original, and how many times it
proposed keeping the original and removing the old one. The engine never reads SOURCES.tsv's role or original columns
to decide anything; only this check does.

Provenance: new in this repo; it chains the steps lifted from heather-reilly/photo-archive/tools and
heather-reilly/galleries/tools.
"""
from __future__ import annotations

import csv
import json
import shutil
import sqlite3
from pathlib import Path

from ..config import Config
from . import dedupe, galleries, ingest, quality, review, sheets, upscale_qc


def truth(cfg: Config) -> list[dict]:
    p = cfg.root / "SOURCES.tsv"
    if not p.exists():
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def check(cfg: Config) -> dict:
    """Old versions against their originals: grouped together, and the original proposed as the keeper."""
    rows = [r for r in truth(cfg) if r.get("role") == "old-vs-original" and r.get("original")]
    if not rows:
        return {}
    db = sqlite3.connect(cfg.catalog)
    sha_of = {p: s for p, s in db.execute("SELECT path, sha FROM source")}
    db.close()
    group_of, groups, action = {}, [], {}
    for g in cfg.galleries():
        proc = cfg.gallery_dir(g["name"]) / "process"
        cand = proc / "groups-candidates.tsv"
        if cand.exists():
            man = {r["code"]: r["sha"] for r in galleries.read_manifest(cfg, g["name"])}
            for line in cand.read_text().splitlines():
                gid, codes = line.split("\t")[:2]
                members = [man[c] for c in codes.split() if c in man]
                groups.append(members)
                for s in members:
                    group_of[s] = (g["name"], gid)
        dp = proc / "dupes.tsv"
        if dp.exists():
            with open(dp, newline="") as f:
                for d in csv.DictReader(f, delimiter="\t"):
                    action[d["sha"]] = d["action"]
    paired, kept, missed = 0, 0, []
    for r in rows:
        a, b = sha_of.get(r["file"]), sha_of.get(r["original"])
        together = a is not None and b is not None and group_of.get(a) is not None and group_of.get(a) == group_of.get(b)
        paired += together
        ok = together and action.get(b) == "keep" and action.get(a) == "remove"
        kept += ok
        if not ok:
            missed.append(Path(r["file"]).name)
    return {"old versions": len(rows), "paired with their original": paired,
            "original proposed as the keeper": kept, "missed": missed,
            "candidate groups": len(groups),
            "photos in a group": sum(len(m) for m in groups)}


def stage_pairs(cfg: Config) -> bool:
    """Real upscaler results, when the config names a folder of before/ and after/ pairs: staged as in/ and out/."""
    pairs = cfg["upscale"].get("pairs")
    if not pairs:
        return False
    src = cfg.path(pairs)
    inp, out, _ = upscale_qc.dirs(cfg)
    for sub, dest in (("before", inp), ("after", out)):
        dest.mkdir(parents=True, exist_ok=True)
        for p in sorted((src / sub).glob("*")):
            if not p.name.startswith("."):
                shutil.copyfile(p, dest / p.name)
    return True


def run(cfg: Config, fresh: bool = True) -> dict:
    ws = cfg.workspace
    if fresh and ws.exists():
        # only ever the configured workspace, and only one that looks like ours
        if not (ws / "library" / "catalog.sqlite").exists() and any(ws.iterdir()):
            raise SystemExit(f"{ws} exists and isn't a photo-curation workspace: refusing to clear it")
        shutil.rmtree(ws)
    print(f"demo: {cfg['name']} -> {ws}")
    summary: dict = {"ingest": ingest.ingest(cfg)}
    summary["galleries"] = galleries.build(cfg)
    summary["quality"] = quality.run(cfg)
    summary["dedupe"] = {}
    for g in cfg.galleries():
        multi = dedupe.candidates(cfg, g["name"])
        out = dedupe.score(cfg, g["name"], unconfirmed_ok=True)
        summary["dedupe"][g["name"]] = {"groups": len(multi), "propose_remove": sum(o["action"] == "remove" for o in out)}
    n_imgs, n_sheets = sheets.make(cfg)
    summary["sheets"] = {"images": n_imgs, "sheets": n_sheets}
    summary["upscale_qc"] = upscale_qc.run(cfg, standin=not stage_pairs(cfg))
    pages = review.render_all(cfg)
    summary["check"] = check(cfg)
    (ws / "report.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"\ncheck against {cfg.root.name}/SOURCES.tsv (old versions and their originals):")
    for k, v in summary["check"].items():
        if k == "missed":
            print(f"  {k}: {', '.join(v) if v else 'none'}")
        else:
            print(f"  {k}: {v}")
    print(f"\nreview pages: {', '.join(str(p.relative_to(ws)) for p in pages)} (open with a browser, or run the server:"
          f" python3 -m photocuration review)\nreport: {ws / 'report.json'}")
    return summary
