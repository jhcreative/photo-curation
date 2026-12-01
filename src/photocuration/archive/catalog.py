"""The catalog: one row per unique image (by SHA-256), every path it was found at, and ranked tags.

Provenance: lifted from private-client/photo-archive/tools/ingest.py (SCHEMA, sha256, open_image, exif_of, dhash) and
private-client/photo-archive/tools/tags.py (the `effective` view and the source ranking), generalized: the drive layout
is gone (a source is a path relative to the config's folder), and a 'notes' source carries a reviewer's notes file.

Tags rank, strongest first: human > claude > exif > filename > notes > folder > mtime. A 'human' row is never written by
a script; every consumer reads the `effective` view, never a raw source.
"""
from __future__ import annotations

import hashlib
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # large scans are expected; the inputs are the owner's own files

SCHEMA = """
CREATE TABLE IF NOT EXISTS image (
  sha TEXT PRIMARY KEY, ext TEXT NOT NULL, bytes INTEGER NOT NULL,
  width INTEGER, height INTEGER, taken_at TEXT, camera TEXT, dhash TEXT,
  ingested_at INTEGER NOT NULL, excluded TEXT);  -- excluded: reason; library copy removed, record kept
CREATE TABLE IF NOT EXISTS source (
  path TEXT PRIMARY KEY, sha TEXT NOT NULL REFERENCES image(sha), bytes INTEGER NOT NULL, mtime INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS source_sha ON source(sha);
CREATE TABLE IF NOT EXISTS tag (
  sha TEXT NOT NULL REFERENCES image(sha), field TEXT NOT NULL, value TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('human','claude','exif','filename','notes','folder','mtime')),
  set_at INTEGER NOT NULL, PRIMARY KEY (sha, field, source));
CREATE TABLE IF NOT EXISTS code (sha TEXT PRIMARY KEY REFERENCES image(sha), code TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS failure (path TEXT, reason TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS run (
  id INTEGER PRIMARY KEY, started INTEGER, finished INTEGER,
  candidates INTEGER, known INTEGER, new INTEGER, dup INTEGER, failed INTEGER, sources_changed INTEGER);
DROP VIEW IF EXISTS effective;
CREATE VIEW effective AS
SELECT sha, field, value, source FROM (
  SELECT t.*, ROW_NUMBER() OVER (PARTITION BY sha, field ORDER BY CASE source
    WHEN 'human' THEN 0 WHEN 'claude' THEN 1 WHEN 'exif' THEN 2 WHEN 'filename' THEN 3
    WHEN 'notes' THEN 4 WHEN 'folder' THEN 5 ELSE 6 END) AS rk
  FROM tag t) WHERE rk = 1;
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def open_image(src: Path) -> Image.Image:
    """Pillow first; on macOS, sips for what Pillow can't read (HEIC, RAW, some PSDs)."""
    try:
        im = Image.open(src)
        im.load()
        return im
    except Exception:
        fd, name = tempfile.mkstemp(suffix=".png")
        tmp = Path(name)
        try:
            r = subprocess.run(["sips", "-s", "format", "png", str(src), "--out", str(tmp)],
                               capture_output=True, text=True)
        except FileNotFoundError:
            tmp.unlink(missing_ok=True)
            raise ValueError("unreadable by Pillow (and no sips on this system)")
        if r.returncode or not tmp.stat().st_size:
            tmp.unlink(missing_ok=True)
            raise ValueError(f"unreadable: {r.stderr.strip()[:200]}")
        im = Image.open(tmp)
        im.load()
        tmp.unlink()
        return im


def exif_of(im: Image.Image) -> tuple[str | None, str | None]:
    """When it was taken and on what: the only EXIF the catalog keeps (never GPS, never a serial number)."""
    try:
        ex = im.getexif()
        sub = ex.get_ifd(0x8769)
        taken = sub.get(36867) or ex.get(306)  # DateTimeOriginal, else DateTime
        camera = " ".join(str(v).strip() for v in (ex.get(271), ex.get(272)) if v) or None
        return (str(taken).strip() if taken else None), camera
    except Exception:
        return None, None


def dhash(im: Image.Image) -> str:
    """Difference hash: 64 bits of 'is this pixel brighter than its right neighbour' on a 9x8 gray copy."""
    g = im.convert("L").resize((9, 8), Image.LANCZOS)
    px = g.tobytes()
    bits = "".join("1" if px[r * 9 + c] > px[r * 9 + c + 1] else "0" for r in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def pixels(im: Image.Image):
    """Every pixel value in order; Pillow 12 renamed getdata (removed in 14), so take whichever this Pillow has."""
    f = getattr(im, "get_flattened_data", None)
    return f() if f else im.getdata()


def hamming(a: str | None, b: str | None) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1") if a and b else 99


def effective(db: sqlite3.Connection) -> dict[str, dict[str, str]]:
    tags: dict[str, dict[str, str]] = {}
    for sha, field, value in db.execute("SELECT sha, field, value FROM effective"):
        tags.setdefault(sha, {})[field] = value
    return tags


def original_path(library: Path, sha: str, ext: str) -> Path:
    return library / "originals" / sha[:2] / f"{sha}{ext}"
