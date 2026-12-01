"""Copy every image in the config's source folders into a library, one original per SHA-256, with a catalog.

    python3 -m photocuration ingest [--config FILE]

Per source file: stat -> (skip if this path was already ingested with the same size and mtime) -> SHA-256 -> if new:
copy, re-hash the copy, read pixel size and EXIF date and camera, write a thumbnail and a difference hash
(near-repeat grouping) -> record the source path. Sources are only ever opened 'rb'; the run ends by re-statting every
source it read and failing loudly if any changed. Then the machine tags are derived (tags()).

Library layout (inside the workspace, git-ignored):
    library/originals/<sha[:2]>/<sha><ext>     library/thumbs/<sha>.jpg     library/catalog.sqlite

Provenance: heather-reilly/photo-archive/tools/ingest.py (the copy, verify and catalog loop) and
heather-reilly/photo-archive/tools/tags.py (machine tags), generalized: sources are config folders instead of a drive
scan, categories come from the config's filename rules instead of a per-collection rules.py, and a reviewer's notes
file can be attached.
"""
from __future__ import annotations

import csv
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import ImageOps

from ..config import Config
from . import catalog as C


def candidates(cfg: Config) -> list[Path]:
    exts = {e.lower() for e in cfg["extensions"]}
    out = []
    for s in cfg["sources"]:
        root = cfg.path(s)
        if not root.is_dir():
            raise FileNotFoundError(f"source folder {s!r} not found (resolved against the config's folder)")
        out += sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts
                      and not p.name.startswith("."))
    return out


def rel(cfg: Config, p: Path) -> str:
    """Paths are stored relative to the config's folder, so a catalog never records where a machine keeps its files."""
    try:
        return str(p.resolve().relative_to(cfg.root))
    except ValueError:
        return str(p.resolve())


def ingest(cfg: Config, quiet: bool = False) -> dict:
    lib = cfg.library
    (lib / "originals").mkdir(parents=True, exist_ok=True)
    (lib / "thumbs").mkdir(parents=True, exist_ok=True)
    paths = candidates(cfg)
    if not paths:
        raise SystemExit("no candidate images: refusing to report an empty run as a pass")
    db = C.connect(cfg.catalog, cfg["tag_precedence"])
    run = db.execute("INSERT INTO run (started, candidates) VALUES (?,?)", (int(time.time()), len(paths))).lastrowid
    known = new = dup = failed = 0
    seen: dict[Path, tuple[int, int]] = {}
    for i, src in enumerate(paths, 1):
        r = rel(cfg, src)
        try:
            st = src.stat()
            seen[src] = (st.st_size, int(st.st_mtime))
            if db.execute("SELECT bytes, mtime FROM source WHERE path=?", (r,)).fetchone() == seen[src]:
                known += 1
                continue
            sha = C.sha256(src)
            if db.execute("SELECT 1 FROM image WHERE sha=?", (sha,)).fetchone():
                dup += 1
            else:
                ext = src.suffix.lower()
                dest = C.original_path(lib, sha, ext)
                dest.parent.mkdir(exist_ok=True)
                tmp = dest.with_suffix(dest.suffix + ".part")
                shutil.copyfile(src, tmp)
                if C.sha256(tmp) != sha:  # read back the copy
                    tmp.unlink()
                    raise IOError("copy hash mismatch")
                os.replace(tmp, dest)
                im = C.open_image(dest)
                taken, camera = C.exif_of(im)
                w, h = im.size
                th = ImageOps.exif_transpose(im)
                th = th.convert("RGB") if th.mode not in ("RGB", "L") else th
                th.thumbnail((cfg["thumb"], cfg["thumb"]))
                th.save(lib / "thumbs" / f"{sha}.jpg", quality=82)
                db.execute("INSERT INTO image VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                           (sha, ext, st.st_size, w, h, taken, camera, C.dhash(th), int(time.time())))
                new += 1
            db.execute("INSERT OR REPLACE INTO source VALUES (?,?,?,?)", (r, sha, st.st_size, int(st.st_mtime)))
        except Exception as e:
            failed += 1
            db.execute("INSERT INTO failure VALUES (?,?,?)", (r, f"{type(e).__name__}: {e}"[:300], int(time.time())))
        if i % 250 == 0:
            db.commit()
            if not quiet:
                print(f"  {i}/{len(paths)} new={new} dup={dup} known={known} failed={failed}", flush=True)
    # Sources must be exactly as we found them.
    changed = sum(1 for p, s in seen.items() if not p.exists() or (p.stat().st_size, int(p.stat().st_mtime)) != s)
    db.execute("UPDATE run SET finished=?, known=?, new=?, dup=?, failed=?, sources_changed=? WHERE id=?",
               (int(time.time()), known, new, dup, failed, changed, run))
    db.commit()
    images = db.execute("SELECT count(*) FROM image WHERE excluded IS NULL").fetchone()[0]
    on_disk = sum(1 for p in (lib / "originals").glob("*/*") if not p.name.endswith(".part"))
    tagged = tags(cfg, db)
    db.close()
    res = dict(candidates=len(paths), new=new, dup=dup, known=known, failed=failed, sources_changed=changed,
               images=images, on_disk=on_disk, tags=tagged)
    print(f"ingest: {len(paths)} files -> {new} new, {dup} exact duplicates, {known} already known, {failed} failed;"
          f" sources changed {changed}; catalog {images} images, {on_disk} originals on disk"
          + ("" if images == on_disk else "  MISMATCH"))
    if changed or images != on_disk:
        raise SystemExit(1)
    return res


def notes(cfg: Config) -> dict[str, str]:
    return {k: v[0] for k, v in note_rows(cfg).items()}


def note_rows(cfg: Config) -> dict[str, tuple[str, str]]:
    """file name -> (note, category) from the notes file. The category column is optional; its value may be a
    category's name or its code."""
    n = cfg["notes"]
    if not n:
        return {}
    by_code = {c["code"]: c["name"] for c in cfg["categories"]}
    names = {c["name"] for c in cfg["categories"]}
    cc = n.get("category_column")
    out = {}
    with open(cfg.path(n["file"]), newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            cat = (r.get(cc) or "").strip() if cc else ""
            cat = cat if cat in names else by_code.get(cat, "")
            out[Path(r[n.get("file_column", "file")]).name] = ((r.get(n.get("note_column", "note")) or ""), cat)
    return out


def tags(cfg: Config, db) -> int:
    """(Re)derive machine tags: category from the file name (or a notes file's category column), notes, EXIF year,
    earliest file year. Never touches
    'human' or 'claude' rows."""
    note_of = note_rows(cfg)
    now, rows = int(time.time()), []
    for sha, taken in db.execute("SELECT sha, taken_at FROM image"):
        paths = [p for (p,) in db.execute("SELECT path FROM source WHERE sha=? ORDER BY length(path), path", (sha,))]
        merged: dict[str, tuple[str, str]] = {}
        for p in paths:  # every copy's name can add a fact; the first (shortest path) wins a conflict
            name = Path(p).name
            cat = cfg.category_of(name)
            if cat:
                merged.setdefault("category", (cat, "filename"))
            note, ncat = note_of.get(name, ("", ""))
            if note:
                merged.setdefault("note", (note, "notes"))
            if ncat:
                merged.setdefault("notes_category", (ncat, "notes"))
        if "notes_category" in merged:  # a notes file's category is a 'notes' tag; the precedence decides
            ncat = merged.pop("notes_category")
            rows.append((sha, "category", ncat[0], "notes", now))
        rows += [(sha, k, v, src, now) for k, (v, src) in merged.items()]
        if taken and taken[:4].isdigit():
            rows.append((sha, "year", taken[:4], "exif", now))
        (mt,) = db.execute("SELECT min(mtime) FROM source WHERE sha=?", (sha,)).fetchone()
        if mt:
            rows.append((sha, "year", str(datetime.fromtimestamp(mt, timezone.utc).year), "mtime", now))
    db.execute("DELETE FROM tag WHERE source IN ('filename','notes','exif','mtime','folder')")
    db.executemany("INSERT OR REPLACE INTO tag VALUES (?,?,?,?,?)", rows)
    db.commit()
    return len(rows)
