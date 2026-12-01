"""Contact sheets for a model to read, and the step that records what the model said.

    python3 -m photocuration sheets make  [--per 30] [--config FILE]   # images with no model or human tag yet
    python3 -m photocuration sheets apply NNN.json [--config FILE]

`make` writes <workspace>/sheets/NNN.jpg (numbered cells, six across) and NNN.idx (cell number -> SHA-256), plus
PROMPT.md, the instructions a model is given with each sheet. The model reads a sheet and answers NNN.json:

    {"3": {"category": "ring", "note": "gold band with a carved frog", "quality": "keep"}, ...}

`apply` stores those as source='claude' tags, outranked only by a human. A cell the model didn't answer is reported,
never guessed. Only the config's tag_fields are accepted. Nothing leaves the machine: the sheets are files; sending
them to a model is a separate, deliberate step.

Provenance: heather-reilly/photo-archive/tools/claude_sheets.py, generalized: the field list and categories are config
(the original's were jewelry fields), and the cells are numbered the same way.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..config import Config
from . import catalog as C


def out_dir(cfg: Config) -> Path:
    return cfg.workspace / "sheets"


def draw(cfg: Config, shas: list[str], thumbs: Path, out: Path, per: int) -> int:
    """Write numbered sheets NNN.jpg + NNN.idx for shas, continuing the numbering in out. Returns the start offset."""
    cell, cols = cfg["sheets"]["cell"], cfg["sheets"]["cols"]
    out.mkdir(parents=True, exist_ok=True)
    font = ImageFont.load_default(size=28)
    start = len(list(out.glob("*.idx")))
    for n, i in enumerate(range(0, len(shas), per), start + 1):
        chunk = shas[i:i + per]
        rows = -(-len(chunk) // cols)
        sheet = Image.new("RGB", (cols * cell, rows * cell), "white")
        d = ImageDraw.Draw(sheet)
        for k, sha in enumerate(chunk):
            x, y = (k % cols) * cell, (k // cols) * cell
            im = Image.open(thumbs / f"{sha}.jpg").convert("RGB")
            im.thumbnail((cell - 8, cell - 8))
            sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
            d.rectangle((x, y, x + 44, y + 34), fill="black")
            d.text((x + 4, y + 2), str(k + 1), fill="yellow", font=font)
        sheet.save(out / f"{n:03}.jpg", quality=80)
        (out / f"{n:03}.idx").write_text("\n".join(chunk) + "\n")
    return start


def prompt(cfg: Config) -> str:
    cats = ", ".join(c["name"] for c in cfg["categories"]) or "(none configured)"
    return (f"# Contact sheet instructions\n\nEach sheet shows up to {cfg['sheets']['per']} photos, numbered in their "
            f"top-left corner. For every numbered cell, answer one JSON object keyed by the cell number.\n\n"
            f"Fields you may set: {', '.join(cfg['tag_fields'])}.\n\n"
            f"- category: one of {cats}\n- note: what is seen, in a few plain words (the object, its material, "
            f"its most distinctive feature)\n- quality: keep, look or cut (cut: unusable; look: a person should check)\n\n"
            "Answer only what you can see. Leave a field out rather than guess.\n\n"
            'Example: {"1": {"category": "ring", "note": "gold band with a carved frog", "quality": "keep"}}\n')


def make(cfg: Config, per: int | None = None) -> tuple[int, int]:
    per = per or cfg["sheets"]["per"]
    db = C.connect(cfg.catalog, cfg["tag_precedence"])
    shas = [s for (s,) in db.execute(
        "SELECT sha FROM image WHERE excluded IS NULL AND sha NOT IN (SELECT sha FROM tag WHERE source IN ('claude','human'))"
        " ORDER BY (SELECT min(path) FROM source WHERE source.sha=image.sha)")]
    db.close()
    out = out_dir(cfg)
    start = draw(cfg, shas, cfg.library / "thumbs", out, per)
    (out / "PROMPT.md").write_text(prompt(cfg))
    n = -(-len(shas) // per)
    print(f"sheets: {len(shas)} untagged images -> {n} sheets"
          + (f" {start + 1:03}..{start + n:03}" if n else "") + f" in {out}")
    return len(shas), n


def apply(cfg: Config, jpath: str) -> int:
    out = out_dir(cfg)
    j = Path(jpath) if Path(jpath).is_absolute() else out / Path(jpath).name
    idx = j.with_suffix(".idx").read_text().splitlines()
    calls = json.loads(j.read_text())
    fields = set(cfg["tag_fields"])
    cats = {c["name"] for c in cfg["categories"]}
    now, rows = int(time.time()), []
    for cell, tags in calls.items():
        if not cell.isdigit() or not 1 <= int(cell) <= len(idx):
            raise ValueError(f"{j.name}: no cell {cell!r} on this sheet")
        sha = idx[int(cell) - 1]
        for k, v in tags.items():
            if k not in fields or v in (None, ""):
                raise ValueError(f"{j.name} cell {cell}: unknown or empty field {k!r}")
            if k == "category" and cats and v not in cats:
                raise ValueError(f"{j.name} cell {cell}: category {v!r} is not in the config")
            rows.append((sha, k, str(v), "claude", now))
    db = C.connect(cfg.catalog, cfg["tag_precedence"])
    try:
        db.executemany("INSERT OR REPLACE INTO tag VALUES (?,?,?,?,?)", rows)
        db.commit()
    except sqlite3.IntegrityError as e:
        raise ValueError(f"{j.name}: {e}") from e
    finally:
        db.close()
    missing = len(idx) - len(calls)
    print(f"{j.name}: {len(rows)} model tags on {len(calls)}/{len(idx)} cells"
          + (f"  ({missing} cells NOT tagged)" if missing else ""))
    return len(rows)
