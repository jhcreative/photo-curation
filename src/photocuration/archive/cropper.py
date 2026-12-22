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

The story crop. Each photo may also carry a second, optional box locked to 9:16, for a phone story. It is kept apart
from the gallery crop: <workspace>/crop/story/edits.json holds its box (in the pixels of the original turned as the
gallery edit turns it) and <workspace>/crop/story/out/<code>.jpg its result; a story save or reset never writes the
gallery's edits.json or out/. Tone and turn are the photo's own: the story is rendered from the untouched original
with the gallery edit's turn and tone table (none: the plain original), and is rendered again whenever the gallery
edit is saved or reset, so a photo is toned once. A half turn carries the story box round with it; a quarter turn
would make it 16:9, so it resets the story crop and says so. The saved box is made exactly 9:16 in whole pixels
(9k by 16k, the largest inside the box asked for, on its centre).

Security model, and what each rule defends against:
  - Bind address. The server binds to this machine only (127.0.0.1 by default; review.serve refuses any review.host
    but 127.0.0.1, localhost or ::1) and answers only a loopback Host header for its own port, so neither the network
    nor a DNS-rebinding page can reach the editor.
  - Writes. A save is accepted only as a same-origin JSON POST (review.Handler.do_POST): a page on another site cannot
    make the browser save or reset an edit.
  - Path traversal on the code (the slug). A code reaches the disk only after it matches CODE (letters, digits and
    hyphens, so no "/", "\\" or "..") and names a photo in a gallery manifest; a code such as "../../x" is refused
    before any path is built. The server's routes apply the same pattern.
  - Write scope. The editor writes four things, all inside <workspace>/crop/: edits.json, out/<code>.jpg,
    story/edits.json and story/out/<code>.jpg. Every
    write path is resolved and checked to sit under that folder, and the library originals are opened read-only.
  - Export stories (the sheet's button, story.py) writes only under <workspace>/stories/<gallery>/, for a gallery
    named in the config, or hands the gallery's name to a hook the host set (story.export_hook).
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
import math
import re
import time
from pathlib import Path

from PIL import Image

from ..config import Config
from .galleries import atomic_write, log_rows, read_manifest

STATIC = Path(__file__).resolve().parent / "static"
CODE = re.compile(r"[A-Za-z0-9-]+")
_thumbs: dict = {}


def photos(cfg: Config) -> list[tuple[str, Path]]:
    """(code, library original) for every photo in every gallery, in gallery then code order."""
    out = []
    for g in cfg.galleries():
        out += [(r["code"], cfg.workspace / r["file"]) for r in read_manifest(cfg, g["name"])]
    return out


def entries(cfg: Config) -> dict[str, dict]:
    """code -> its gallery and SHA, for the Remove buttons (the review page's own /api/remove does the removing)."""
    return {r["code"]: dict(gallery=g["name"], sha=r["sha"]) for g in cfg.galleries() for r in read_manifest(cfg, g["name"])}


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


def story_edits_path(cfg: Config) -> Path:
    return cfg.workspace / "crop" / "story" / "edits.json"


def story_edits(cfg: Config) -> dict:
    p = story_edits_path(cfg)
    return json.loads(p.read_text()) if p.exists() else {}


def story_path(cfg: Config, code: str) -> Path:
    if not isinstance(code, str) or not CODE.fullmatch(code):
        raise ValueError("a photo code is letters, digits and hyphens only")
    return cfg.workspace / "crop" / "story" / "out" / f"{code}.jpg"


def _turned(original: Path, rot: int) -> Image.Image:
    img = Image.open(original).convert("RGB")
    if rot:  # clockwise quarter turns
        img = img.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                             270: Image.Transpose.ROTATE_90}[rot])
    return img


def _nine_sixteen(box, W: int, H: int) -> list[int]:
    """The largest whole-pixel 9:16 box (9k by 16k) inside the box asked for, clamped to the image, on its centre."""
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box)):
        raise ValueError("the story box is four finite numbers")
    x0, y0, x1, y1 = max(0.0, box[0]), max(0.0, box[1]), min(float(W), box[2]), min(float(H), box[3])
    k = int(min((x1 - x0) / 9, (y1 - y0) / 16))
    if k * 9 < 50:
        raise ValueError("the story crop is under 50 px")
    w, h = 9 * k, 16 * k
    nx = min(max(round((x0 + x1 - w) / 2), 0), W - w)
    ny = min(max(round((y0 + y1 - h) / 2), 0), H - h)
    return [nx, ny, nx + w, ny + h]


def render_story(cfg: Config, code: str) -> str | None:
    """(Re)render a saved story crop with the gallery edit's turn and tone; None when the photo has no story crop."""
    stories = story_edits(cfg)
    se = stories.get(code)
    if not se:
        return None
    original = _code(cfg, code)
    ge = edits(cfg).get(code, {})
    rot, lut = ge.get("rot", 0), ge.get("lut") or list(range(256))
    res = _inside(cfg, story_path(cfg, code))
    turn = (rot - se.get("rot", 0)) % 360
    if turn in (90, 270):  # a 9:16 box turned a quarter is 16:9: the person frames the story again
        res.unlink(missing_ok=True)
        stories.pop(code)
        _write_story(cfg, stories)
        return "reset: the gallery edit turned the photo a quarter, so the story crop must be framed again"
    img = _turned(original, rot)
    W, H = img.size
    x0, y0, x1, y1 = se["box"]
    if turn == 180:
        x0, y0, x1, y1 = W - x1, H - y1, W - x0, H - y0
    box = _nine_sixteen([x0, y0, x1, y1], W, H)
    res.parent.mkdir(parents=True, exist_ok=True)
    _save_jpeg(img.crop(box).point(lut * 3), res)
    stories[code] = dict(se, box=box, rot=rot, size=[box[2] - box[0], box[3] - box[1]], original=[W, H],
                         tone_from=ge.get("saved"), rendered=time.strftime("%Y-%m-%d %H:%M:%S"))
    _write_story(cfg, stories)
    return "re-rendered"


def save_story(cfg: Config, body: dict) -> dict:
    code = body.get("slug")
    _code(cfg, code)  # the code is checked before any path is built
    res = _inside(cfg, story_path(cfg, code))
    stories = story_edits(cfg)
    if body.get("reset"):
        res.unlink(missing_ok=True)
        stories.pop(code, None)
        _write_story(cfg, stories)
        return {"story_reset": code}
    rot = edits(cfg).get(code, {}).get("rot", 0)  # the photo's own turn, from the gallery edit
    W, H = _turned(_code(cfg, code), rot).size
    box = _nine_sixteen(body.get("box"), W, H)
    stories[code] = dict(box=box, rot=rot, saved=time.strftime("%Y-%m-%d %H:%M"))
    _write_story(cfg, stories)
    render_story(cfg, code)
    return {"story": code, "box": box, "size": [box[2] - box[0], box[3] - box[1]]}


def _write_story(cfg: Config, data: dict) -> None:
    atomic_write(_inside(cfg, story_edits_path(cfg)), lambda t: t.write_text(json.dumps(data, indent=1) + "\n"))


def _save_jpeg(img: Image.Image, res: Path) -> None:
    """A result is swapped in whole, so the sheet, a story render or an export never reads half a JPEG."""
    atomic_write(res, lambda t: img.save(t, "JPEG", quality=92, subsampling=0))


def _story_box(cfg: Config, code: str):
    """Where the story box is now (after a save turned or dropped it), for the page to show: a box or None."""
    return story_edits(cfg).get(code, {}).get("box")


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
    if body.get("story"):
        return save_story(cfg, body)
    code = body.get("slug")
    original = _code(cfg, code)
    all_edits = edits(cfg)
    res = _inside(cfg, result_path(cfg, code))
    if body.get("reset"):
        res.unlink(missing_ok=True)
        all_edits.pop(code, None)
        _write(cfg, all_edits)
        story = render_story(cfg, code)  # the story follows the photo back to its plain tone
        return {"reset": code, "story_box": _story_box(cfg, code), **({"story": story} if story else {})}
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
    _save_jpeg(img.crop((x0, y0, x1, y1)).point(lut * 3), res)
    all_edits[code] = dict(box=[x0, y0, x1, y1], size=[x1 - x0, y1 - y0], rot=rot, original=[W, H],
                           tone=body.get("tone", {}), lut=lut, saved=time.strftime("%Y-%m-%d %H:%M"))
    _write(cfg, all_edits)
    story = render_story(cfg, code)  # a re-tone or a turn reaches the story crop now, not at its next save
    return {"saved": code, "size": [x1 - x0, y1 - y0], "story_box": _story_box(cfg, code),
            **({"story": story} if story else {})}


def _write(cfg: Config, data: dict) -> None:
    atomic_write(_inside(cfg, edits_path(cfg)), lambda t: t.write_text(json.dumps(data, indent=1) + "\n"))


def _style() -> str:
    return "<style>" + (STATIC / "crop.css").read_text() + "</style>"


SHEET_STYLE = """<style>
.tile{position:relative;background:#000;border:1px solid var(--line);border-radius:2px}
.tile .rm{position:absolute;top:5px;right:5px;width:28px;height:28px;padding:0;border-radius:50%;background:#000c;font-size:15px;line-height:1}
.tile .rm:hover,.tile .rm:focus-visible{background:#b3261e;border-color:#fff}
.gone{padding:0 16px 24px}.gone h2{font-size:14px;color:var(--mute);font-weight:500}.gone img{opacity:.5}.gone button{width:100%}
.tile.done{border-color:var(--acc)}
.tile.done a::after{content:"edited";position:absolute;left:6px;bottom:30px;background:var(--acc);color:#000;font-size:11px;padding:1px 6px;border-radius:9px}
.tile .badge.story{position:absolute;left:58px;bottom:30px;background:#9ecbff;color:#000;font-size:11px;padding:1px 6px;border-radius:9px;pointer-events:none}
.tile:not(.done) .badge.story{left:6px}
.export[aria-busy=true],.rm[aria-busy=true],.back[aria-busy=true]{cursor:progress}
.rm[aria-busy=true],.back[aria-busy=true]{font-size:0}
.rm[aria-busy=true]::before,.back[aria-busy=true]::before{content:"";display:inline-block;width:11px;height:11px;
border:2px solid #fff;border-right-color:transparent;border-radius:50%;animation:spin .8s linear infinite}
.export[aria-busy=true]::before{content:"";display:inline-block;width:11px;height:11px;margin-right:8px;vertical-align:-1px;
border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.export[aria-busy=true]::before,.rm[aria-busy=true]::before,.back[aria-busy=true]::before{animation-duration:4s}}
#exported.ok{color:var(--acc)}#exported.err{color:#ff9b93}
</style>"""


SHEET_SCRIPT = """
// Remove and Put back: in flight is a spinner and aria-busy on the button (DOD-5), never a dimmed, disabled one
document.addEventListener('click',async e=>{const b=e.target.closest('.rm,.back');if(!b||b.getAttribute('aria-busy')==='true')return;
  b.setAttribute('aria-busy','true');let r;
  try{r=await fetch(b.classList.contains('rm')?'/api/remove':'/api/restore',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({gallery:b.dataset.g,shas:[b.dataset.sha]})});}catch(err){r={ok:false,text:async()=>err.message};}
  if(r.ok)location.reload();else{b.removeAttribute('aria-busy');alert(await r.text());}});
// Export stories: the in-flight state is a spinner and aria-busy on the button, never a dimmed control; the result or
// the reason it failed is announced in the status line.
document.addEventListener('click',async e=>{const b=e.target.closest('.export');if(!b||b.getAttribute('aria-busy')==='true')return;
  const out=document.getElementById('exported');b.setAttribute('aria-busy','true');out.className='';out.textContent='exporting stories…';
  try{const r=await fetch('/api/stories',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gallery:b.dataset.g})});
    const t=await r.text();if(!r.ok)throw new Error(t);const j=JSON.parse(t);out.className='ok';
    out.textContent=j.count+(j.count===1?' story':' stories')+' in '+j.folder;}
  catch(err){out.className='err';out.textContent='not exported: '+err.message;}
  finally{b.removeAttribute('aria-busy');}});
addEventListener('beforeunload',()=>sessionStorage.cropY=scrollY);addEventListener('load',()=>scrollTo(0,+sessionStorage.cropY||0));
"""


STORY_BADGE = '<span class="badge story">story</span>'


def sheet(cfg: Config) -> str:
    done = edits(cfg)
    told = story_edits(cfg)
    ps = photos(cfg)
    at = entries(cfg)
    cells = "".join(
        f'<div class="tile{" done" if c in done else ""}"><a href="/crop/{html.escape(c)}"><img loading="lazy" '
        f'src="/crop-img/{html.escape(c)}.jpg?w=300&v={int(time.time())}" alt=""><span>{html.escape(c)}</span></a>'
        f'{STORY_BADGE if c in told else ""}'
        f'<button class=rm title="Remove {html.escape(c)}" aria-label="Remove {html.escape(c)}" '
        f'data-g="{html.escape(at[c]["gallery"])}" data-sha="{html.escape(at[c]["sha"])}">✕</button></div>'
        for c, _ in ps)
    gone = "".join(
        f'<div class=tile><img loading="lazy" src="/library/thumbs/{html.escape(r["sha"])}.jpg" alt="">'
        f'<button class=back data-g="{html.escape(g["name"])}" data-sha="{html.escape(r["sha"])}">Put back</button></div>'
        for g in cfg.galleries() for r in reversed(log_rows(cfg, g["name"], "removed.tsv")))
    exports = "".join(f'<button type=button class=export data-g="{html.escape(g["name"])}">Export stories'
                      f'{" · " + html.escape(g.get("label") or g["name"]) if len(cfg.galleries()) > 1 else ""}</button>'
                      for g in cfg.galleries())
    gone = f"<section class=gone id=gone><h2>Removed</h2><div class=sheet>{gone}</div></section>" if gone else ""
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Crop photos</title>{_style()}{SHEET_STYLE}<header><b>Crop photos</b>"
            f"<span class=mute>{len(ps)} photos · {len(done)} edited · {len(told)} with a story crop · click one to crop and adjust it; results go to "
            f"crop/out/, the originals are never touched</span>{exports}<span id=exported role=status aria-live=polite></span>"
            f"<span class=nav><a href='/'>galleries</a></span></header>"
            f"<div class=sheet>{cells}</div>{gone}<script>{SHEET_SCRIPT}</script></html>")


def editor(cfg: Config, code: str) -> str:
    names = [c for c, _ in photos(cfg)]
    i = names.index(code)
    prev_c, next_c = names[i - 1] if i else "", names[i + 1] if i + 1 < len(names) else ""
    ed = edits(cfg).get(code, {})
    W, H = Image.open(dict(photos(cfg))[code]).size
    story = story_edits(cfg).get(code, {}).get("box")
    state = json.dumps(dict(slug=code, W=W, H=H, box=ed.get("box"), rot=ed.get("rot", 0), tone=ed.get("tone") or {}, story=story,
                            prev=prev_c, next=next_c, **entries(cfg)[code])).replace("</", "<\\/")
    return f"""<!doctype html><html lang=en><meta charset=utf-8><title>Crop · {html.escape(code)}</title>{_style()}
<body class=edit>
<header><a href="/crop/">← all photos</a><b>{html.escape(code)}</b><span class=mute>{i + 1} of {len(names)} · original {W}×{H}</span>
<span class=status id=status></span>
<span class=nav>{f'<a href="/crop/{html.escape(prev_c)}">← previous</a>' if prev_c else ''}
{f'<a href="/crop/{html.escape(next_c)}">skip →</a>' if next_c else ''}</span></header>
<div class=ed>
<div class=side>
 <div class=box><h3>Which crop · S switches</h3><div class=row role=group aria-label="Which crop">
  <button type=button id=mg aria-pressed=true title="The gallery crop (S)">Gallery</button>
  <button type=button id=ms aria-pressed=false title="The story crop, 9:16 only (S)">Story 9:16</button></div>
  <p class=mute id=modenote style="margin:8px 0 0">The gallery crop, aspect free.</p></div>
 <div class=box><h3>Crop · drag inside to move, corners and edges to resize, arrows nudge (shift: 10 px)</h3>
  <div class=row id=aspects></div>
  <div class=row id=rotrow style="margin-top:8px;align-items:center"><button type=button id=rl title="Rotate left ([)">⟲ Rotate left</button>
   <button type=button id=rr title="Rotate right (])">Rotate right ⟳</button><output class=mute id=rotv>0°</output></div>
  <p class=mute id=dims style="margin:8px 0 0"></p></div>
 <div class="box tonebox"><h3>Brightness and contrast</h3>
  <label>Brightness <input type=range id=br min=-100 max=100 value=0><output id=brv>0</output></label>
  <label>Contrast <input type=range id=ct min=-90 max=90 value=0><output id=ctv>0</output></label></div>
 <div class="box grow tonebox"><h3>Curves · click to add a point, drag to move, double-click to remove</h3>
  <div class=fit id=cwrap><canvas id=curve width=300 height=300></canvas></div></div>
</div>
<div class=stage id=stage tabindex=0 aria-label="The photo: Delete removes it while this has focus"><canvas id=cv></canvas></div>
<div class=side>
 <div class="box grow"><h3>As a dark lightbox shows it</h3><div class=fit id=prev><canvas id=pv></canvas></div></div>
 <div class=actions><button id=reset>Reset to original</button><button id=save>Save</button>
  <button class=rm id=remove title="Remove this photo (Delete key). Put it back from the bottom of all photos">Remove photo</button>
  <button class=primary id=savenext>Save and next →</button></div>
</div></div>
<script>const S={state};</script>
<script>{(STATIC / "crop.js").read_text()}</script></html>"""
