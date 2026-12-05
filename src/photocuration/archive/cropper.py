"""The hand crop and tone editor, served by the review server (python3 -m photocuration edit; `crop` is the same).

    http://127.0.0.1:8771/crop/          every gallery photo on one contact sheet; an edited photo is marked
    http://127.0.0.1:8771/crop/<code>    the editor: a crop frame to drag and resize, aspect presets, quarter turns,
                                         brightness, contrast and a curves editor, with the result on black

Why by hand: three passes of machine framing misread a white ring on white and counted the holding fingers as the
piece. The last 20% is a person's eye.

Non-destructive. An edit is stored as parameters in <workspace>/crop/edits.json (the crop box in the original's pixels,
the turn, the slider and curve settings, and the 256-step tone table the page computed from them) and is always
applied to the untouched library original, which is never written (originals are named by their SHA-256). The result
goes to <workspace>/crop/out/<code>.jpg. The server applies the page's own table, so what is saved is exactly what was
previewed. "Reset" deletes the result and the edit. No resize: a crop, a turn and a tone table only.

Security model, and what each rule defends against:
  - Bind address. The server binds to this machine only (127.0.0.1 by default; review.serve refuses any review.host
    but 127.0.0.1, localhost or ::1) and answers only a loopback Host header for its own port, so neither the network
    nor a DNS-rebinding page can reach the editor.
  - Writes. A save is accepted only as a same-origin JSON POST (review.Handler.do_POST): a page on another site cannot
    make the browser save or reset an edit.
  - Path traversal on the code (the slug). A code reaches the disk only after it matches CODE (letters, digits and
    hyphens, so no "/", "\\" or "..") and names a photo in a gallery manifest; a code such as "../../x" is refused
    before any path is built. The server's routes apply the same pattern.
  - Write scope. The editor writes two things, both inside <workspace>/crop/: edits.json and out/<code>.jpg. Every
    write path is resolved and checked to sit under that folder, and the library originals are opened read-only.
  - Input. The crop box is clamped to the image, the turn must be a quarter, and the tone table must be 256 integers
    0-255, so a bad request fails with a reason and writes nothing.

Provenance: heather-reilly/galleries/tools/cropper.py, generalized: photos come from the config's galleries by code
instead of a site's cover list; results go to the workspace instead of a site's media folder; the site-delete flow
(and its ledger) is gone.
"""
from __future__ import annotations

import html
import io
import json
import re
import time
from pathlib import Path

from PIL import Image

from ..config import Config
from .galleries import read_manifest

STATIC = Path(__file__).resolve().parent / "static"
CODE = re.compile(r"[A-Za-z0-9-]+")
_thumbs: dict = {}


def photos(cfg: Config) -> list[tuple[str, Path]]:
    """(code, library original) for every photo in every gallery, in gallery then code order."""
    out = []
    for g in cfg.galleries():
        out += [(r["code"], cfg.workspace / r["file"]) for r in read_manifest(cfg, g["name"])]
    return out


def crop_dir(cfg: Config) -> Path:
    return (cfg.workspace / "crop").resolve()


def _inside(cfg: Config, p: Path) -> Path:
    """The write scope: every path the editor writes resolves under <workspace>/crop/, or nothing is written."""
    r = p.resolve()
    if not r.is_relative_to(crop_dir(cfg)):
        raise ValueError("refused: a write outside the workspace's crop folder")
    return r


def _code(cfg: Config, code) -> Path:
    """A photo's library original, by code. The code must match CODE and name a gallery photo (path traversal)."""
    if not isinstance(code, str) or not CODE.fullmatch(code):
        raise ValueError("a photo code is letters, digits and hyphens only")
    known = dict(photos(cfg))
    if code not in known:
        raise ValueError("unknown photo")
    return known[code]


def edits_path(cfg: Config) -> Path:
    return cfg.workspace / "crop" / "edits.json"


def edits(cfg: Config) -> dict:
    p = edits_path(cfg)
    return json.loads(p.read_text()) if p.exists() else {}


def result_path(cfg: Config, code: str) -> Path:
    if not CODE.fullmatch(code):
        raise ValueError("a photo code is letters, digits and hyphens only")
    return cfg.workspace / "crop" / "out" / f"{code}.jpg"


def image_bytes(cfg: Config, code: str, width: int | None = None, orig: bool = False) -> bytes:
    """The original (for the editor), or the current result if there is one (for the sheet's tiles)."""
    src = _code(cfg, code)
    res = result_path(cfg, code)
    if not orig and res.exists():
        src = res
    key = (str(src), width, src.stat().st_mtime)
    if key not in _thumbs:
        img = Image.open(src).convert("RGB")
        if width:
            img.thumbnail((width, width))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        _thumbs[key] = buf.getvalue()
    return _thumbs[key]


def save(cfg: Config, body: dict) -> dict:
    code = body.get("slug")
    original = _code(cfg, code)
    all_edits = edits(cfg)
    res = _inside(cfg, result_path(cfg, code))
    if body.get("reset"):
        res.unlink(missing_ok=True)
        all_edits.pop(code, None)
        _write(cfg, all_edits)
        return {"reset": code}
    img = Image.open(original).convert("RGB")  # the untouched original, every time: edits never compound
    rot = int(body.get("rot") or 0)
    if rot not in (0, 90, 180, 270):
        raise ValueError("the rotation must be 0, 90, 180 or 270 degrees")
    if rot:  # clockwise quarter turns; the crop box is in the turned image's pixels
        img = img.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                             270: Image.Transpose.ROTATE_90}[rot])
    W, H = img.size
    x0, y0, x1, y1 = (int(round(v)) for v in body["box"])
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 50 or y1 - y0 < 50:
        raise ValueError("the crop is under 50 px")
    lut = body.get("lut") or list(range(256))
    if len(lut) != 256 or not all(isinstance(v, int) and 0 <= v <= 255 for v in lut):
        raise ValueError("the tone table must be 256 integers 0-255")
    res.parent.mkdir(parents=True, exist_ok=True)
    img.crop((x0, y0, x1, y1)).point(lut * 3).save(res, "JPEG", quality=92, subsampling=0)
    all_edits[code] = dict(box=[x0, y0, x1, y1], size=[x1 - x0, y1 - y0], rot=rot, original=[W, H],
                           tone=body.get("tone", {}), lut=lut, saved=time.strftime("%Y-%m-%d %H:%M"))
    _write(cfg, all_edits)
    return {"saved": code, "size": [x1 - x0, y1 - y0]}


def _write(cfg: Config, data: dict) -> None:
    p = _inside(cfg, edits_path(cfg))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1) + "\n")


def _style() -> str:
    return "<style>" + (STATIC / "crop.css").read_text() + "</style>"


SHEET_STYLE = """<style>
.tile{position:relative;background:#000;border:1px solid var(--line);border-radius:2px}
.tile.done{border-color:var(--acc)}
.tile.done a::after{content:"edited";position:absolute;left:6px;bottom:30px;background:var(--acc);color:#000;font-size:11px;padding:1px 6px;border-radius:9px}
</style>"""


def sheet(cfg: Config) -> str:
    done = edits(cfg)
    ps = photos(cfg)
    cells = "".join(
        f'<div class="tile{" done" if c in done else ""}"><a href="/crop/{html.escape(c)}"><img loading="lazy" '
        f'src="/crop-img/{html.escape(c)}.jpg?w=300&v={int(time.time())}" alt=""><span>{html.escape(c)}</span></a></div>'
        for c, _ in ps)
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Crop photos</title>{_style()}{SHEET_STYLE}<header><b>Crop photos</b>"
            f"<span class=mute>{len(ps)} photos · {len(done)} edited · click one to crop and adjust it; results go to "
            f"crop/out/, the originals are never touched</span><span class=nav><a href='/'>galleries</a></span></header>"
            f"<div class=sheet>{cells}</div></html>")


def editor(cfg: Config, code: str) -> str:
    names = [c for c, _ in photos(cfg)]
    i = names.index(code)
    prev_c, next_c = names[i - 1] if i else "", names[i + 1] if i + 1 < len(names) else ""
    ed = edits(cfg).get(code, {})
    W, H = Image.open(dict(photos(cfg))[code]).size
    state = json.dumps(dict(slug=code, W=W, H=H, box=ed.get("box"), rot=ed.get("rot", 0), tone=ed.get("tone") or {},
                            prev=prev_c, next=next_c)).replace("</", "<\\/")
    return f"""<!doctype html><html lang=en><meta charset=utf-8><title>Crop · {html.escape(code)}</title>{_style()}
<body class=edit>
<header><a href="/crop/">← all photos</a><b>{html.escape(code)}</b><span class=mute>{i + 1} of {len(names)} · original {W}×{H}</span>
<span class=status id=status></span>
<span class=nav>{f'<a href="/crop/{html.escape(prev_c)}">← previous</a>' if prev_c else ''}
{f'<a href="/crop/{html.escape(next_c)}">skip →</a>' if next_c else ''}</span></header>
<div class=ed>
<div class=side>
 <div class=box><h3>Crop · drag inside to move, corners and edges to resize, arrows nudge (shift: 10 px)</h3>
  <div class=row id=aspects></div>
  <div class=row style="margin-top:8px;align-items:center"><button type=button id=rl title="Rotate left ([)">⟲ Rotate left</button>
   <button type=button id=rr title="Rotate right (])">Rotate right ⟳</button><output class=mute id=rotv>0°</output></div>
  <p class=mute id=dims style="margin:8px 0 0"></p></div>
 <div class=box><h3>Brightness and contrast</h3>
  <label>Brightness <input type=range id=br min=-100 max=100 value=0><output id=brv>0</output></label>
  <label>Contrast <input type=range id=ct min=-90 max=90 value=0><output id=ctv>0</output></label></div>
 <div class="box grow"><h3>Curves · click to add a point, drag to move, double-click to remove</h3>
  <div class=fit id=cwrap><canvas id=curve width=300 height=300></canvas></div></div>
</div>
<div class=stage id=stage><canvas id=cv></canvas></div>
<div class=side>
 <div class="box grow"><h3>As a dark lightbox shows it</h3><div class=fit id=prev><canvas id=pv></canvas></div></div>
 <div class=actions><button id=reset>Reset to original</button><button id=save>Save</button>
  <button class=primary id=savenext>Save and next →</button></div>
</div></div>
<script>const S={state};</script>
<script>{(STATIC / "crop.js").read_text()}</script></html>"""
