"""Phone stories (9:16) from a gallery: the one frame renderer, the sources in the gallery's order, and the export.

    frame(im)               one 1080 x 1920 frame: a photo within 1% of 9:16 is resized edge to edge; anything else is
                            fitted whole (never cropped) inside the box a story app's own controls leave clear,
                            SAFE_TOP and SAFE_BOTTOM, on dark bands (BAND)
    sources(cfg, gallery)   per kept photo, in manifest order, the file a story uses: the person's story crop
                            (crop/story/out/, exactly 9:16), else the gallery crop (crop/out/), else the untouched
                            original; anything in the gallery's removed.tsv is left out
    export(cfg, gallery)    the default export: <workspace>/stories/<gallery>/NN.jpg and stories.json, derived whole
                            each time (a story from the last run never lingers)

The editor's contact sheet has an Export stories button per gallery; it calls run(cfg, gallery), which uses
export_hook when a host has set one (a site that adds its own credit or metadata calls frame() and sources() from its
hook, so there is one renderer) and export() otherwise. A hook must not hold a lock that a save also takes: sources()
waits for the server's write lock, which a save already holds, so each would wait for the other for good.

Choices, and why:
  - The safe box: 240 px top and bottom. Story apps draw a progress bar, a name and a close button at the top and a
    reply bar at the bottom; the common guidance is "keep about 250 px clear". 240 lets a 3:4 phone photo fill the
    width exactly (1080 x 1440), with no thin slivers of band beside it.
  - The bands: #121212, near-black rather than pure black. The app's white controls read on it (about 18.7:1) and an
    OLED screen doesn't smear its edge. Nothing is laid over the picture: no blur, no scrim, no words.
  - Write scope: export() writes only under <workspace>/stories/<gallery>/, checked before anything is written; the
    gallery name must be a gallery in the config (lowercase letters, digits and hyphens, so never a path).
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from ..config import Config
from . import cropper
from .galleries import LOCK, log_rows, read_manifest

STORY = (1080, 1920)
SAFE_TOP = 240
SAFE_BOTTOM = 240
BAND = (18, 18, 18)  # #121212
NEAR = 0.01  # within 1% of 9:16 counts as framed for it

export_hook: Callable[[Config, str], dict] | None = None


def place(size: tuple[int, int]) -> tuple[str, list[int]]:
    """Where a photo of this size sits on the frame: ("resized" | "fitted", [x, y, w, h])."""
    W, H = STORY
    w, h = size
    if abs((w / h) / (W / H) - 1) < NEAR:
        return "resized", [0, 0, W, H]
    box_h = H - SAFE_TOP - SAFE_BOTTOM
    s = min(W / w, box_h / h)
    nw, nh = round(w * s), round(h * s)
    return "fitted", [(W - nw) // 2, SAFE_TOP + (box_h - nh) // 2, nw, nh]


def frame(im: Image.Image) -> tuple[Image.Image, str, list[int]]:
    """One story frame from an upright RGB picture: (the frame, how it was placed, the picture's box on it)."""
    fit, (x, y, w, h) = place(im.size)
    out = Image.new("RGB", STORY, BAND)
    out.paste(im.convert("RGB").resize((w, h), Image.LANCZOS), (x, y))
    return out, fit, [x, y, w, h]


def sources(cfg: Config, gallery: str) -> list[dict]:
    """The kept photos of one gallery in manifest order, each with the file its story uses and which one that is."""
    cfg.gallery(gallery)  # raises on an unknown gallery
    with LOCK:  # a snapshot: the manifest, the removal log and which files exist, read while no write is half done
        gone = {r["sha"] for r in log_rows(cfg, gallery, "removed.tsv")}
        rows = read_manifest(cfg, gallery)
        return _pick(cfg, rows, gone)


def _pick(cfg: Config, rows: list[dict], gone: set[str]) -> list[dict]:
    out = []
    for r in rows:
        if r["sha"] in gone:
            continue
        code = r["code"]
        for path, how in ((cropper.story_path(cfg, code), "story crop"), (cropper.result_path(cfg, code), "crop"),
                          (cfg.workspace / r["file"], "original")):
            if path.exists():
                out.append(dict(code=code, sha=r["sha"], path=path, **{"from": how}))
                break
        else:
            raise FileNotFoundError(f"{code}: no story crop, no crop and no original on disk")
    return out


def out_dir(cfg: Config, gallery: str) -> Path:
    cfg.gallery(gallery)
    root = (cfg.workspace / "stories").resolve()
    d = (root / gallery).resolve()
    if not d.is_relative_to(root):
        raise ValueError("refused: a write outside the workspace's stories folder")
    return d


def export(cfg: Config, gallery: str) -> dict:
    """The default export: every kept photo as a story, in order, with stories.json saying how each was made."""
    todo = sources(cfg, gallery)
    if not todo:
        raise ValueError(f"gallery {gallery!r} has no photos to export")
    d = out_dir(cfg, gallery)
    d.parent.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex  # this run's own folders, with the normal mode (mkdtemp's 0700 would survive the swap)
    building, aside = d.with_name(f".{gallery}.{run_id}.tmp"), d.with_name(f".{gallery}.{run_id}.old")
    building.mkdir()
    try:
        report = []
        for n, s in enumerate(todo, 1):
            with Image.open(s["path"]) as src:
                im, fit, box = frame(ImageOps.exif_transpose(src))
            im.save(building / f"{n:02d}.jpg", "JPEG", quality=92)  # fresh pixels: nothing from the source's metadata
            report.append(dict(n=n, story=f"{n:02d}.jpg", code=s["code"], fit=fit, box=box, **{"from": s["from"]}))
        (building / "stories.json").write_text(json.dumps(
            dict(gallery=gallery, at=time.strftime("%Y-%m-%d %H:%M:%S"), size=list(STORY), band=list(BAND),
                 safe=dict(top=SAFE_TOP, bottom=SAFE_BOTTOM), stories=report), indent=1) + "\n")
        # swap in whole, so a stale story from the last run never lingers; a swap that fails puts the last set back
        if d.exists():
            d.rename(aside)
        building.rename(d)
    except BaseException:
        if aside.exists() and not d.exists():
            aside.rename(d)
        shutil.rmtree(building, ignore_errors=True)
        raise
    shutil.rmtree(aside, ignore_errors=True)
    return {"count": len(report), "folder": str(d)}


class Busy(RuntimeError):
    """another export is running (the server answers 409)"""


# One export at a time: every gallery's button can start one, and a host's export may write one shared folder. A
# second press while one runs is refused at once rather than queued, so pages and saves never wait behind it.
_EXPORTING = threading.Lock()


def run(cfg: Config, gallery: str) -> dict:
    """What the Export stories button calls: the host's hook when set, else the default export."""
    if not isinstance(gallery, str):
        raise ValueError("a gallery name is a string")
    cfg.gallery(gallery)  # an unknown gallery never reaches a hook
    if not _EXPORTING.acquire(blocking=False):
        raise Busy("an export is already running: wait for it to finish")
    try:
        res = (export_hook or export)(cfg, gallery)
    except SystemExit as e:  # a host's command-line code may stop this way; the page still gets the reason
        raise RuntimeError(f"the export stopped: {e}") from None
    finally:
        _EXPORTING.release()
    if not isinstance(res, dict) or not isinstance(res.get("count"), int) or not res.get("folder"):
        raise ValueError("the export returned no count and folder")
    return {"count": res["count"], "folder": str(res["folder"])}
