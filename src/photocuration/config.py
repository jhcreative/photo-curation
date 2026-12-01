"""One config file replaces every hard-coded gallery name, path and category in the original tools.

    python3 -m photocuration demo                          # reads demo/heather/photocuration.toml
    python3 -m photocuration ingest --config my.toml       # any TOML (Python 3.11+) or JSON file

Every path in the file is relative to the file's own folder, so a config travels with the photos it describes.
Nothing here knows about any one client: the categories, the galleries, the thresholds and the notes file all come
from the config, and the defaults below are the values the original tools used.

Provenance: new in this repo; it replaces the module constants of heather-reilly/photo-archive/tools/*.py and
heather-reilly/galleries/tools/*.py (GALLERIES, MOVES, SUGGEST, EYE, KEEP_SMALL, CROP_CATS and the like).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: JSON configs still work
    tomllib = None

DEFAULTS: dict = {
    "name": "photo-curation",
    "workspace": "out",          # catalog, thumbs, sheets, galleries, reports: everything the engine writes
    "sources": [],               # folders to ingest (recursively); read-only, never written
    "extensions": [".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".gif", ".bmp"],
    "notes": None,               # optional TSV of reviewer notes: {file, file_column, note_column, category_column}
    # Which tag wins when two sources disagree, strongest first. The artist's file name outranks the model's note
    # (on the archive this came from, Claude called platinum and white gold "silver"; the file names had it right).
    "tag_precedence": ["human", "filename", "notes", "claude", "exif", "folder", "mtime"],
    "categories": [],            # [{name, code, match (regex on the file name; optional), role: product|context}]
    "tag_fields": ["category", "note", "quality", "subject", "keep"],  # what a sheet's JSON may set
    "galleries": [],             # [{name, label, categories: [...], moves_to: [...]}]; empty = one "all" gallery
    "thumb": 512,
    "dedupe": {"dhash_max": 10, "link": 0.45, "colorless": 0.02, "min_note_words": 3,
               "stop_words": "a an the and with on in of at for to set two three pair"},
    "quality": {"ready_edge": 1200, "upscale_edge": 700, "sharp_min": 12.0, "soft_percentile": 10,
                "blocky_q": 70, "frame": [1920, 1080], "look": [], "keep_small": []},
    "sheets": {"per": 30, "cell": 256, "cols": 6},
    "review": {"host": "127.0.0.1", "port": 8771},
    "upscale": {"in": "upscale/in", "out": "upscale/out", "crop": 600},
}


class Config(dict):
    """The merged config, plus the paths resolved against the config file's folder."""

    @property
    def root(self) -> Path:
        return self["_root"]

    def path(self, p: str | Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else (self.root / p).resolve()

    @property
    def workspace(self) -> Path:
        return self.path(self["workspace"])

    @property
    def library(self) -> Path:
        return self.workspace / "library"

    @property
    def catalog(self) -> Path:
        return self.library / "catalog.sqlite"

    def gallery_dir(self, g: str) -> Path:
        return self.workspace / "galleries" / g

    def galleries(self) -> list[dict]:
        return self["galleries"] or [{"name": "all", "label": "All photos", "categories": [], "moves_to": []}]

    def gallery(self, name: str) -> dict:
        for g in self.galleries():
            if g["name"] == name:
                return g
        raise KeyError(f"no gallery {name!r} in the config")

    def category_of(self, filename: str) -> str | None:
        for c in self["categories"]:
            if c.get("match") and re.search(c["match"], filename, re.I):
                return c["name"]
        return None

    def category(self, name: str) -> dict:
        return next((c for c in self["categories"] if c["name"] == name), {"name": name, "code": "X", "role": "product"})


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path: str | Path) -> Config:
    path = Path(path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"no config at {path}")
    if path.suffix == ".json":
        data = json.loads(path.read_text())
    else:
        if tomllib is None:
            raise RuntimeError("TOML configs need Python 3.11+; use a .json config instead")
        data = tomllib.loads(path.read_text())
    cfg = Config(_merge(DEFAULTS, data))
    cfg["_root"] = path.parent
    cfg["_file"] = path
    names = [g["name"] for g in cfg.galleries()]
    for g in cfg.galleries():
        if not re.fullmatch(r"[a-z0-9-]+", g["name"]):
            raise ValueError(f"gallery name {g['name']!r}: lowercase letters, digits and hyphens only")
        for t in g.get("moves_to", []):
            if t not in names:
                raise ValueError(f"gallery {g['name']!r} moves to {t!r}, which isn't a gallery")
    from .archive.catalog import precedence
    precedence(cfg["tag_precedence"])  # refuses an unknown or repeated source
    for c in cfg["categories"]:
        if not {"name", "code"} <= set(c):
            raise ValueError(f"category {c}: needs a name and a code")
    return cfg


def find(explicit: str | None = None) -> Path:
    """--config wins; else ./photocuration.toml (or .json); else the demo's config."""
    if explicit:
        return Path(explicit)
    for name in ("photocuration.toml", "photocuration.json"):
        if Path(name).exists():
            return Path(name)
    return Path(__file__).resolve().parents[2] / "demo" / "heather" / "photocuration.toml"
