#!/usr/bin/env python3
"""E1: the labelled set. Claude's gallery picks against the reviewer's removals (George, 2026-12-01).

    python3 evals/jewelry/build_labels.py --root <private archive root>

Provenance: the private archive's gallery builder (`galleries/tools/build_galleries.py`, the promo gallery's
`process/build.py`) and review page (`galleries/tools/review.py`); this file re-reads their records and copies no code.

The private root is never written to and never named in this repo. Every image leaves as an ID only:
    id = sha256("photo-curation:" + <sha256 of the original file>)[:12]
The prefix is a fixed, public salt. It stops a casual lookup, not a determined one: anyone holding an original can
recompute its ID. That is acceptable because the IDs point at nothing public. Removal notes, file names, paths and
descriptions stay private; only the fields below are written.

What counts as a labelled image: every image that appeared as an item in a built gallery the reviewer went through
(rings, wedding-engagement, bespoke, promo-bangles, recent). The review page could only remove what a gallery showed,
so every logged removal is a built item, and every built item not removed is in a gallery manifest today. Trinkets was
built and never reviewed (parked, 2026-11-14), so it has no labels. Categories W (worn, customers' hands), H (in hand)
and S (at the bench) are dropped from the public set by the plan, whatever their label. Then the photos a person
looked at one by one and took out (excluded.tsv: a hand, a person, a private name or document in the frame; Roy,
2026-12-01) are dropped too, so the labelled set is exactly the photos in demo/heather/eval/.

Writes evals/jewelry/labels.tsv and evals/jewelry/counts.json (aggregates for RECONCILE.md). Prints the counts.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
SALT = "photo-curation:"
REVIEWED = ["rings", "wedding-engagement", "bespoke", "promo-bangles", "recent"]
ALL = REVIEWED + ["trinkets"]
SHEET_GALLERIES = ["rings", "wedding-engagement", "bespoke", "trinkets"]  # build_galleries.py's four
PRIVATE_CATS = {"W", "H", "S"}  # never public (plan, "Never in this repo")
EXCLUDED = HERE / "excluded.tsv"  # photos a person looked at and took out of the public set; reasons, no images
CAT_CODE = {"1": "F", "2": "M", "3": "P", "4": "W", "5": "H", "6": "G", "7": "S"}  # manifest folder "<n>-<name>"
ALIAS = {"bangles": "promo-bangles"}
HAM = 8  # the builders' near-duplicate threshold (dhash distance <= 8)


def pid(sha: str) -> str:
    return hashlib.sha256((SALT + sha).encode()).hexdigest()[:12]


def _tsv(p: Path) -> list[list[str]]:
    return [r for r in csv.reader(open(p), delimiter="\t")] if p.exists() else []


def _dicts(p: Path) -> list[dict]:
    return list(csv.DictReader(open(p), delimiter="\t")) if p.exists() else []


class Archive:
    """Read-only view of the private records. Nothing here writes."""

    def __init__(self, root: Path):
        self.root = root
        self.gal = root / "galleries"
        self.lib = root / "photo-archive/collections/jewelry/library"
        self.tmp = root / "photo-archive/collections/jewelry/tmp"
        db = sqlite3.connect(f"file:{self.lib / 'catalog.sqlite'}?mode=ro", uri=True)
        self.info = {s: (e, w or 0, h or 0, dh) for s, e, w, h, dh in db.execute(
            "select sha, ext, width, height, dhash from image")}
        self.quality = {s: v for s, v in db.execute(
            "select sha, value from tag where field='quality' and source='claude'")}
        db.close()
        self.recent_photos = {r["sha"]: r for r in _dicts(self.tmp / "recent-2026-11/photos.tsv")}

    def proc(self, g: str) -> Path:
        return self.gal / f"{g}-2026-11/process"

    def picks(self) -> list[dict]:
        """Every pick row Claude wrote, resolved to a sha. One dict per row."""
        out = []
        for g in SHEET_GALLERIES:
            idx = {(r[0], r[1]): r[2] for r in _tsv(self.proc(g) / "contact-sheets/index.tsv")}
            for r in _tsv(self.proc(g) / "picks.tsv"):
                if len(r) < 5 or not r[0].strip():
                    continue
                sha = idx.get((r[0].strip().zfill(2), r[1].strip()))
                move = r[5].strip() if len(r) > 5 else ""
                out.append({"src": g, "sha": sha, "cat": r[2].strip(), "filed": ALIAS.get(move, move) or g,
                            "batch": "contact-sheet"})
        idx = {(r[0], int(r[1])): r[2] for r in _tsv(self.proc("promo-bangles") / "contact-sheets/index.tsv")}
        for r in _tsv(self.proc("promo-bangles") / "picks.tsv"):
            out.append({"src": "promo-bangles", "sha": idx.get((r[0], int(r[1]))), "cat": r[2].strip(),
                        "filed": "promo-bangles", "batch": "contact-sheet"})
        for r in _tsv(self.proc("promo-bangles") / "maker.tsv"):
            for n in r[1].split(","):
                out.append({"src": "promo-bangles", "sha": idx.get((r[0], int(n))), "cat": "S",
                            "filed": "promo-bangles", "batch": "contact-sheet"})
        st = self.tmp / "recent-2026-11"
        idx = {(r[0], r[1]): r[2] for r in _tsv(st / "sheets/index.tsv")}
        for r in _tsv(st / "picks.tsv"):
            out.append({"src": "recent", "sha": idx.get((r[0], r[1])), "cat": r[2].strip(), "filed": "recent",
                        "batch": "recent-import", "suggest": ALIAS.get(r[5].strip(), r[5].strip())})
        return out

    def removed(self) -> dict[str, tuple[str, str]]:
        """sha -> (gallery whose log holds it, date). Notes are read by nobody here."""
        out = {}
        for g in ALL:
            for r in _dicts(self.proc(g) / "removed.tsv"):
                assert r["sha"] not in out, "a sha removed twice"
                out[r["sha"]] = (g, r["removed_at"][:10])
        return out

    def moved(self) -> list[dict]:
        return [r for g in ALL for r in _dicts(self.proc(g) / "moved.tsv")]

    def manifests(self) -> dict[str, dict[str, str]]:
        """gallery -> {sha: category code} as the galleries stand today."""
        return {g: {r["sha"]: CAT_CODE[r["category"].split("-")[0]] for r in _dicts(self.gal / f"{g}-2026-11/manifest.tsv")}
                for g in ALL}

    def dupes(self) -> dict[str, str]:
        out = {}
        for g in ALL:
            for r in _dicts(self.proc(g) / "dupes.tsv"):
                out.setdefault(r["sha"], r["action"])
        return out

    def original(self, sha: str) -> Path | None:
        """Where the original lives: the library, or the staged recent-work folder."""
        if sha in self.info:
            return self.lib / "originals" / sha[:2] / f"{sha}{self.info[sha][0]}"
        p = self.tmp / "recent-2026-11/work" / f"{sha}.jpg"
        return p if p.exists() else None

    def dims(self, sha: str) -> tuple[int, int]:
        if sha in self.info:
            return self.info[sha][1], self.info[sha][2]
        r = self.recent_photos.get(sha, {})
        return int(r.get("width") or 0), int(r.get("height") or 0)


def collapse(arch: Archive, rows: list[tuple[str, str]]) -> list[list[str]]:
    """The builders' grouping: per category, first-fit by dhash distance <= 8 against each group's first member."""
    groups: dict[str, list[list[str]]] = {}
    for cat, sha in rows:
        gl = groups.setdefault(cat, [])
        for grp in gl:
            a, b = arch.info.get(sha, (0, 0, 0, None))[3], arch.info.get(grp[0], (0, 0, 0, None))[3]
            if sha in grp or (a and b and bin(int(a, 16) ^ int(b, 16)).count("1") <= HAM):
                if sha not in grp:
                    grp.append(sha)
                break
        else:
            gl.append([sha])
    return [g for gl in groups.values() for g in gl]


def build(root: Path) -> tuple[list[dict], dict, dict[str, str]]:
    """Returns (label rows, aggregate counts, id -> sha for the private side only)."""
    arch = Archive(root)
    picks = arch.picks()
    removed = arch.removed()
    man = arch.manifests()
    dup = arch.dupes()
    c: dict = {"picks_rows": collections.Counter(p["src"] for p in picks),
               "picks_unresolved": sum(1 for p in picks if not p["sha"])}
    pick_of: dict[str, dict] = {}
    for p in picks:
        pick_of.setdefault(p["sha"], p)
    c["picks_unique_sha"] = len(pick_of)
    c["picks_sha_in_two_rows"] = len(picks) - len(pick_of)

    # As first built: each pick in the gallery Claude filed it to, collapsed, before any review.
    first: dict[str, list[list[str]]] = collections.defaultdict(list)
    by_filed: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    seen = set()
    queued = 0
    for p in picks:
        if p["sha"] in seen:
            continue
        seen.add(p["sha"])
        if p["filed"] == "promo-bangles" and p["src"] != "promo-bangles":
            queued += 1  # build_galleries.py queues these in moved-to-bangles.tsv; the promo build never read it
            continue
        by_filed[p["filed"]].append((p["cat"], p["sha"]))
    c["picks_queued_for_bangles_never_built"] = queued
    for g, rows in by_filed.items():
        first[g] = collapse(arch, rows) if g != "recent" else [[s] for _, s in rows]  # staged: no collapse
    c["first_built_items"] = {g: len(v) for g, v in first.items()}
    c["first_built_variants_hidden"] = {g: sum(len(x) - 1 for x in v) for g, v in first.items()}
    first_rep = {}
    for g, grps in first.items():
        for grp in grps:
            rep = max(grp, key=lambda s: arch.dims(s)[0] * arch.dims(s)[1])
            first_rep[rep] = (g, len(grp))
    first_member = {s: g for g, grps in first.items() for grp in grps for s in grp}

    # Ever built = every logged removal (the review page removes only what a gallery shows) + every item shown today.
    current = {s: g for g, m in man.items() for s in m}
    ever = set(removed) | set(current)
    c["removed_logged"] = collections.Counter(g for g, _ in removed.values())
    c["removed_by_day"] = collections.Counter(f"{g} {d}" for g, d in removed.values())
    c["current_items"] = {g: len(m) for g, m in man.items()}
    c["ever_built"] = len(ever)
    c["ever_built_not_a_pick"] = sorted(pid(s) for s in ever if s not in pick_of)
    c["ever_built_not_first_rep"] = collections.Counter(
        "variant promoted after a removal" if s in first_member else "not in the first build"
        for s in ever if s not in first_rep)
    c["first_rep_not_ever_built"] = len([s for s in first_rep if s not in ever])
    c["moves_logged"] = collections.Counter(f"{r['from'].removesuffix('-2026-11')} -> {r['to'].removesuffix('-2026-11')}"
                                            for r in arch.moved())

    rows, idmap = [], {}
    drop = collections.Counter()
    looked = {r["id"]: r["reason"] for r in _dicts(EXCLUDED)}
    for s in sorted(ever, key=pid):
        p = pick_of.get(s)
        if s in removed:
            g, day = removed[s]
            label = "removed"
        else:
            g, day, label = current[s], "", "kept"
        cat = p["cat"] if p else man.get(g, {}).get(s, "?")
        if g == "trinkets":
            drop[f"unreviewed trinkets {label}"] += 1
            continue
        if cat in PRIVATE_CATS:
            drop[f"category {cat} {label}"] += 1
            continue
        i = pid(s)
        if i in looked:
            drop[f"looked at, {looked[i]}: {label}"] += 1
            continue
        assert i not in idmap, "id collision"
        idmap[i] = s
        rows.append({"id": i, "gallery": g, "category": cat, "claude_quality_tag": arch.quality.get(s, "none"),
                     "label": label, "removed_at": day, "dedupe_flag": dup.get(s, ""),
                     "batch": p["batch"] if p else "?",
                     "filed_by_claude": (p.get("suggest") or p["filed"]) if p else "?"})
    c["dropped"] = drop
    c["labelled"] = collections.Counter(f"{r['gallery']} {r['label']}" for r in rows)
    c["labelled_total"] = len(rows)
    c["labelled_by_category"] = collections.Counter(f"{r['category']} {r['label']}" for r in rows)
    c["labelled_by_batch"] = collections.Counter(f"{r['batch']} {r['label']}" for r in rows)
    c["labelled_removed_by_day"] = collections.Counter(r["removed_at"] for r in rows if r["label"] == "removed")
    c["labelled_by_dedupe_flag"] = collections.Counter(f"{r['dedupe_flag'] or 'none'} {r['label']}" for r in rows)
    c["labelled_by_quality_tag"] = collections.Counter(f"{r['claude_quality_tag']} {r['label']}" for r in rows)
    c["labelled_moved_by_reviewer"] = collections.Counter(
        f"{r['label']}" for r in rows if r["filed_by_claude"] != r["gallery"])
    return rows, c, idmap


COLUMNS = ["id", "gallery", "category", "claude_quality_tag", "label", "removed_at", "dedupe_flag", "batch",
           "filed_by_claude"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("PHOTO_CURATION_PRIVATE_ROOT"), required=False)
    a = ap.parse_args()
    if not a.root:
        raise SystemExit("--root (or PHOTO_CURATION_PRIVATE_ROOT) names the private archive; it is not in this repo")
    rows, counts, _ = build(Path(a.root).expanduser())
    with open(HERE / "labels.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with open(HERE / "counts.json", "w") as f:
        json.dump(counts, f, indent=1, sort_keys=True)
        f.write("\n")
    print(json.dumps(counts, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
