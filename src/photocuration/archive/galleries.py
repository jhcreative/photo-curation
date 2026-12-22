"""Galleries: the catalog's images filed by category into the config's galleries, one manifest.tsv each.

    python3 -m photocuration build [--config FILE]    # (the demo runs it; review re-renders from the manifests)

A gallery holds no copies: its manifest points at the library's originals and thumbs. Each photo gets a short code
(the category's code and a number, e.g. R014) that stays the same on every rebuild, so a person can name photos.
A rebuild never brings back what a person removed (process/removed.tsv) and files a moved photo where it was moved to
(process/moved.tsv).

Provenance: the manifest and codes of heather-reilly/galleries/tools/build_galleries.py and review.py, generalized: the
galleries and their categories are config, not code.
"""
from __future__ import annotations

import csv
import os
import threading
import uuid
from pathlib import Path

from ..config import Config
from . import catalog as C

# One lock for every write to a workspace in this process: the review server's POSTs (remove, restore, move, crop
# saves) hold it for their whole read-modify-write, and story.sources() holds it only for its snapshot, so a long
# export never blocks a save. Two writers that each read the manifest and then write it would otherwise lose one.
LOCK = threading.RLock()


def atomic_write(path: Path, write) -> None:
    """Write a file whole or not at all: write(tmp) fills a temp file beside it, then os.replace swaps it in, so a
    reader (or a crash) never sees half a manifest, half an edits.json or half a JPEG."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # a name of its own, created with the mode any new file gets (0666 less the umask): mkstemp's 0600 would survive
    # the swap, and a gallery another account serves could no longer read its photos
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    os.close(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


COLS = ["code", "sha", "file", "category", "note", "width", "height", "year"]


def read_manifest(cfg: Config, g: str) -> list[dict]:
    p = cfg.gallery_dir(g) / "manifest.tsv"
    if not p.exists():
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_manifest(cfg: Config, g: str, rows: list[dict]) -> None:
    def write(tmp: Path) -> None:
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, COLS, delimiter="\t", lineterminator="\n", extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    atomic_write(cfg.gallery_dir(g) / "manifest.tsv", write)


def log_rows(cfg: Config, g: str, name: str) -> list[dict]:
    p = cfg.gallery_dir(g) / "process" / name
    if not p.exists():
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def assign_codes(cfg: Config, db) -> dict[str, str]:
    """Stable codes: once given, a code is the photo's for good (never reused, even after a removal)."""
    have = dict(db.execute("SELECT sha, code FROM code"))
    used = set(have.values())
    tags = C.effective(db)
    order = db.execute("SELECT i.sha, (SELECT min(path) FROM source s WHERE s.sha=i.sha) AS p FROM image i "
                       "WHERE i.excluded IS NULL ORDER BY p").fetchall()
    nxt: dict[str, int] = {}
    for c in used:
        letters = c.rstrip("0123456789")
        nxt[letters] = max(nxt.get(letters, 0), int(c[len(letters):] or 0))
    for sha, _ in order:
        if sha in have:
            continue
        letters = cfg.category(tags.get(sha, {}).get("category", "")).get("code", "X")
        nxt[letters] = nxt.get(letters, 0) + 1
        code = f"{letters}{nxt[letters]:03d}"
        db.execute("INSERT INTO code VALUES (?,?)", (sha, code))
        have[sha] = code
    db.commit()
    return have


def build(cfg: Config) -> dict[str, int]:
    db = C.connect(cfg.catalog, cfg["tag_precedence"])
    codes = assign_codes(cfg, db)
    tags = C.effective(db)
    images = db.execute("SELECT sha, ext, width, height FROM image WHERE excluded IS NULL ORDER BY sha").fetchall()
    gals = cfg.galleries()
    removed = {g["name"]: {r["sha"] for r in log_rows(cfg, g["name"], "removed.tsv")} for g in gals}
    moved = {}  # sha -> the gallery it was last moved to
    for g in gals:
        for r in log_rows(cfg, g["name"], "moved.tsv"):
            moved[r["sha"]] = r["to"]
    out: dict[str, list[dict]] = {g["name"]: [] for g in gals}
    for sha, ext, w, h in images:
        t = tags.get(sha, {})
        cat = t.get("category", "")
        home = moved.get(sha) or next((g["name"] for g in gals if not g.get("categories") or cat in g["categories"]), None)
        if not home or sha in removed.get(home, set()):
            continue
        out[home].append(dict(code=codes[sha], sha=sha, category=cat, note=t.get("note", ""), width=w, height=h,
                              year=t.get("year", ""),
                              file=str(C.original_path(Path("library"), sha, ext))))
    for g, rows in out.items():
        write_manifest(cfg, g, sorted(rows, key=lambda r: r["code"]))
        (cfg.gallery_dir(g) / "process").mkdir(exist_ok=True)
    db.close()
    counts = {g: len(r) for g, r in out.items()}
    print("build: " + ", ".join(f"{g} {n}" for g, n in counts.items()) + f"  -> {cfg.workspace / 'galleries'}")
    return counts
