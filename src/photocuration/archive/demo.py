"""The whole archive pipeline on the demo set, end to end, and a check of what it caught against what was planted.

    python3 -m photocuration demo            # from the repo root; writes everything under out/ (git-ignored)

Steps: ingest (SHA-256 dedupe) -> build the galleries -> quality (measure and tier) -> dedupe candidates and scores
(the candidates stand in for a person's confirmation, and the pages say so) -> contact sheets for a model -> the
upscale check (a stand-in resample) -> the static review pages. Then the check: demo/SOURCES.tsv marks every planted
problem (exact copies, re-encoded copies, blurred copies, alternate views of one object), and the run reports how
many the engine caught, and how many candidate groups joined two different objects (false groups). The engine never
reads SOURCES.tsv's derivation columns to decide anything; only this check does.

Provenance: new in this repo; it chains the steps lifted from private-client/photo-archive/tools and
private-client/galleries/tools.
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
    rows = truth(cfg)
    if not rows:
        return {}
    db = sqlite3.connect(cfg.catalog)
    sha_of = {Path(p).name: s for p, s in db.execute("SELECT path, sha FROM source")}
    db.close()
    obj_of_sha = {}
    for r in rows:
        if r["file"] in sha_of:
            obj_of_sha.setdefault(sha_of[r["file"]], r["object_url"])
    group_of, groups, dupes = {}, [], {}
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
                    dupes[d["sha"]] = d["action"]
    res: dict = {}
    for kind in ("exact copy", "re-encoded copy", "blurred copy", "alternate view"):
        planted = [r for r in rows if r["derivation"] == kind]
        caught = []
        for r in planted:
            a, b = sha_of.get(r["file"]), sha_of.get(r["derived_from"])
            if kind == "exact copy":
                ok = a is not None and a == b
            else:
                ok = a is not None and a != b and group_of.get(a) is not None and group_of.get(a) == group_of.get(b)
                if ok and kind == "blurred copy":
                    ok = dupes.get(a) == "remove" and dupes.get(b) == "keep"  # and the sharp one is the keeper
            caught.append(ok)
        res[kind] = {"planted": len(planted), "caught": sum(caught),
                     "missed": [r["file"] for r, ok in zip(planted, caught) if not ok]}
    false_groups = [m for m in groups if len({obj_of_sha.get(s) for s in m}) > 1]
    res["candidate groups"] = len(groups)
    res["groups joining different objects"] = len(false_groups)
    return res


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
    summary["upscale_qc"] = upscale_qc.run(cfg, standin=True)
    pages = review.render_all(cfg)
    summary["check"] = check(cfg)
    (ws / "report.json").write_text(json.dumps(summary, indent=1) + "\n")
    print("\ncheck against demo/SOURCES.tsv (what was planted):")
    for k, v in summary["check"].items():
        if isinstance(v, dict):
            print(f"  {k:16} caught {v['caught']}/{v['planted']}" + (f"  missed: {', '.join(v['missed'])}" if v["missed"] else ""))
        else:
            print(f"  {k}: {v}")
    print(f"\nreview pages: {', '.join(str(p.relative_to(ws)) for p in pages)} (open with a browser, or run the server:"
          f" python3 -m photocuration review)\nreport: {ws / 'report.json'}")
    return summary
