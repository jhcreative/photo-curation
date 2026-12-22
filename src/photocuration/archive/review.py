"""Review the galleries in a browser and remove photos in bulk; every removal is logged.

    python3 -m photocuration review [--no-open] [--config FILE]    # http://127.0.0.1:8771/
    python3 -m photocuration review --render                       # write the static pages only, no server

Every gallery in the config gets a review page, rendered from its manifest on each load. Click photos to select them;
the header, pinned to the top, shows Save once anything is selected. Save removes the selected photos and reloads the
page without them. Galleries the config lets photos move between (moves_to) also show Move.

What a removal does, so nothing disappears silently:
  - appends the photo to <gallery>/process/removed.tsv (sha, file, note, removed_at), so a rebuild never brings it back
  - drops its row from manifest.tsv and rewrites index.html
  - never deletes the library original: the gallery holds no copies, and the library is the record
What a move does: appends to <from>/process/moved.tsv (sha, from, to, note, moved_at) so a rebuild files the photo in
its new gallery; moves the manifest row; re-renders both pages.

The server binds to 127.0.0.1, answers only a loopback Host for its own port (DNS rebinding), never lists a folder,
writes only inside the workspace, serves only the files the pages show, and accepts a write only as a same-origin JSON
request (see Handler.do_POST). Every write (remove, restore, move, a crop save) holds LOCK (galleries.LOCK, one per
process) for its whole read-modify-write; an Export stories run holds it only while it snapshots its sources.

Provenance: heather-reilly/galleries/tools/review.py, generalized: galleries, labels and moves are config; the
"suggested gallery" import flow and the per-gallery file copies are gone; a removal no longer deletes files.
"""
from __future__ import annotations

import csv
import html
import json
import re
import time
import urllib.parse
import webbrowser
from collections import OrderedDict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..config import Config
from . import cropper, story
from .galleries import LOCK, atomic_write, build, read_manifest, write_manifest

SHA = re.compile(r"[0-9a-f]{64}")
MAX_BODY = 1 << 20
# What the static file server may hand out: the thumbs and originals the pages show, the reports, the sheets, the crop
# and upscale results. Never the catalog (it records source paths) or anything outside the workspace.
STATIC_OK = re.compile(r"^/(library/(thumbs|originals)/|galleries/[a-z0-9-]+/(index\.html$|process/group-sheets/)|"
                       r"sheets/|crop/out/|upscale/|[a-z0-9-]+\.html$)")
# /crop-img/<code>.jpg?w= : the sheet asks for 300; anything wider than this is a full-size image anyway. Without a
# clamp, every distinct w was a fresh resize and a fresh cache entry (memory grows per request).
MAX_W = 4096
CROP_CACHE = 64


class _LRU(OrderedDict):
    """A small, fixed-size cache: the least recently used entry goes first. Defends against a client that asks for
    many distinct images or widths and grows the server's memory without bound."""

    def __init__(self, size: int):
        super().__init__()
        self.size = size

    def __getitem__(self, key):
        self.move_to_end(key)
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > self.size:
            self.popitem(last=False)


# The cropper caches each rendered (path, width, mtime) in a module dict; the server swaps in the bounded one.
cropper._thumbs = _LRU(CROP_CACHE)


def crop_width(query: str) -> int | None:
    """The ?w= of a /crop-img request: None when absent, an int clamped to 1..MAX_W, ValueError when not an integer."""
    q = urllib.parse.parse_qs(query, keep_blank_values=True)
    if "w" not in q:
        return None
    v = q["w"][0]
    if not re.fullmatch(r"[0-9]{1,9}", v):  # ASCII digits only; 9 digits keeps int() cheap
        raise ValueError("w must be an integer")
    return min(max(int(v), 1), MAX_W)


def label(cfg: Config, g: str) -> str:
    return next((x.get("label", g) for x in cfg.galleries() if x["name"] == g), g)


def removed_count(cfg: Config, g: str) -> int:
    p = cfg.gallery_dir(g) / "process" / "removed.tsv"
    return max(0, len(p.read_text().splitlines()) - 1) if p.exists() else 0


def figure(r: dict, checked: bool = False, why: str = "") -> str:
    keep = ' class="keep"' if why.startswith("keep") else ""
    extra = f"<br><i>{html.escape(why)}</i>" if why else ""
    sha = html.escape(r["sha"])
    return (f'<figure{keep} data-sha="{sha}" tabindex="0" role="checkbox" aria-checked="{str(checked).lower()}">'
            f'<img loading="lazy" width="200" height="200" src="../../library/thumbs/{sha}.jpg" '
            f'alt="{html.escape(r["note"] or r["category"])}">'
            f'<figcaption><b>{html.escape(r["code"])}</b> {html.escape(r["note"])}<br>{r["width"]}×{r["height"]}'
            f' · {html.escape(r["category"])} · <a href="../../{html.escape(r["file"])}" target="_blank" rel="noopener">full size</a>'
            f"{extra}</figcaption></figure>")


def render_dupes(cfg: Config, g: str) -> str:
    """The Duplicates view: one row per piece from process/dupes.tsv, keepers outlined, the rest pre-selected."""
    man = {r["sha"]: r for r in read_manifest(cfg, g)}
    groups: dict[str, list[dict]] = {}
    with open(cfg.gallery_dir(g) / "process" / "dupes.tsv", newline="") as f:
        for d in csv.DictReader(f, delimiter="\t"):
            if d["sha"] in man:  # already removed photos drop out
                groups.setdefault(d["group"], []).append(d)
    parts, n = [], 0
    for name, items in groups.items():
        if len(items) < 2:
            continue
        n += len(items)
        parts.append(f'<h2>{html.escape(name)} <small>{len(items)}</small></h2><div class="g">')
        parts += [figure(man[d["sha"]], d["action"] == "remove", d["why"]) for d in items]
        parts.append("</div>")
    note = ("One row per piece. Outlined in green: the proposed keeper. Pre-selected: the rest. Click to change, then "
            "Save to remove the selected photos.")
    return page(cfg, g, "dupes", n, parts, note)


def render_index(cfg: Config, g: str) -> str:
    """The review page, from the manifest. Works over file:// for viewing; Save needs the server."""
    rows = read_manifest(cfg, g)
    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        by_cat.setdefault(r["category"] or "uncategorized", []).append(r)
    parts = []
    for cat in sorted(by_cat):
        items = by_cat[cat]
        parts.append(f'<h2>{html.escape(cat)} <small>{len(items)}</small></h2><div class="g">')
        parts += [figure(r) for r in items]
        parts.append("</div>")
    note = (f"Click photos to select the ones to remove, then Save. {removed_count(cfg, g)} removed so far "
            f"(process/removed.tsv).")
    out = page(cfg, g, "all", len(rows), parts, note)
    atomic_write(cfg.gallery_dir(g) / "index.html", lambda t: t.write_text(out))
    return out


def page(cfg: Config, g: str, mode: str, total: int, parts: list[str], note: str) -> str:
    has_dupes = (cfg.gallery_dir(g) / "process" / "dupes.tsv").exists()
    nav = '<a href="/">galleries</a>' + (f' · <a href="./">All photos</a> · <a href="dupes">Duplicates</a>' if has_dupes else "")
    moves = "".join(f'<button class="move" type="button" data-to="{t}">Move to {html.escape(label(cfg, t))}</button>'
                    for t in cfg.gallery(g).get("moves_to", []))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(label(cfg, g))} review</title>
<style>
:root{{--bg:#fafafa;--fg:#222;--muted:#666;--card:#fff;--line:#ddd;--sel:#c0392b;--keep:#2e8b57;--link:#2c6e9b}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1b1b1b;--fg:#eee;--muted:#aaa;--card:#262626;--line:#3a3a3a;--link:#7db7e0}}}}
body{{font:14px/1.4 -apple-system,system-ui,sans-serif;margin:0;background:var(--bg);color:var(--fg)}}
header{{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;gap:16px;align-items:center;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--line)}}
header h1{{font-size:16px;margin:0;flex:1}} header .count{{color:var(--muted)}}
button{{font:inherit;padding:8px 16px;border:0;border-radius:6px;cursor:pointer}}
#save{{background:var(--sel);color:#fff;display:none}} #save.on{{display:inline-block}} #clear{{background:var(--line);color:var(--fg);display:none}} #clear.on{{display:inline-block}}
.move{{background:var(--link);color:#fff;display:none}} .move.on{{display:inline-block}}
main{{padding:0 16px 48px}} .note{{color:var(--muted)}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px}}
figure{{margin:0;background:var(--card);padding:6px;border:2px solid var(--line);cursor:pointer;user-select:none}}
figure[aria-checked=true]{{border-color:var(--sel);opacity:.55}} figure.keep{{border-color:var(--keep)}}
figure.keep[aria-checked=true]{{border-color:var(--sel)}} a{{color:var(--link)}}
figure img{{width:100%;height:200px;object-fit:contain;background:#eee;display:block}}
figcaption{{font-size:12px;color:var(--muted)}} h2{{margin-top:28px;text-transform:capitalize}} small{{color:var(--muted);font-weight:normal}}
</style>
<header><h1>{html.escape(label(cfg, g))}{" · duplicates" if mode == "dupes" else ""}</h1><nav>{nav}</nav><span class="count" id="count">{total} photos</span>
<button id="clear" type="button">Clear</button>{moves}<button id="save" type="button">Save</button></header>
<main><p class="note">{html.escape(note)} Saving needs the review server: <code>python3 -m photocuration review</code>.</p>
{chr(10).join(parts)}
</main>
<script>
const sel = new Set([...document.querySelectorAll('figure[aria-checked=true]')].map(f => f.dataset.sha)), total = {total};
const save = document.getElementById('save'), clear = document.getElementById('clear'), count = document.getElementById('count');
function paint() {{
  const n = sel.size;
  save.classList.toggle('on', n > 0); clear.classList.toggle('on', n > 0);
  document.querySelectorAll('.move').forEach(b => b.classList.toggle('on', n > 0));
  save.textContent = n ? 'Save (remove ' + n + ')' : 'Save';
  count.textContent = n ? n + ' of ' + total + ' selected' : total + ' photos';
}}
function toggle(f) {{
  const s = f.dataset.sha, on = !sel.has(s);
  on ? sel.add(s) : sel.delete(s); f.setAttribute('aria-checked', on); paint();
}}
document.querySelectorAll('figure').forEach(f => {{
  f.addEventListener('click', e => {{ if (e.target.closest('a')) return; toggle(f); }});
  f.addEventListener('keydown', e => {{ if (e.key === ' ' || e.key === 'Enter') {{ e.preventDefault(); toggle(f); }} }});
}});
clear.addEventListener('click', () => {{ sel.clear(); document.querySelectorAll('figure[aria-checked=true]').forEach(f => f.setAttribute('aria-checked', 'false')); paint(); }});
async function post(path, body, btn, busy) {{
  if (location.protocol === 'file:') {{ count.textContent = 'This needs the review server'; return; }}
  btn.disabled = true; btn.textContent = busy;
  const r = await fetch(path, {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)}});
  if (r.ok) location.reload(); else {{ btn.disabled = false; count.textContent = 'Failed: ' + await r.text(); paint(); }}
}}
document.querySelectorAll('.move').forEach(b => b.addEventListener('click', () =>
  post('/api/move', {{gallery: {json.dumps(g)}, to: b.dataset.to, shas: [...sel]}}, b, 'Moving')));
save.addEventListener('click', () => post('/api/remove', {{gallery: {json.dumps(g)}, shas: [...sel]}}, save, 'Saving'));
paint();
</script></html>"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _first_source(cfg: Config, sha: str) -> str:
    import sqlite3
    db = sqlite3.connect(cfg.catalog)
    row = db.execute("SELECT path FROM source WHERE sha=? ORDER BY length(path), path LIMIT 1", (sha,)).fetchone()
    db.close()
    return row[0] if row else ""


def _clean(v: str) -> str:
    return str(v).replace("\t", " ").replace("\n", " ")


def remove(cfg: Config, g: str, shas: list[str]) -> int:
    """Remove photos from one gallery: record each in removed.tsv, drop the manifest rows, re-render."""
    cfg.gallery(g)  # raises on an unknown gallery
    shas = {s for s in shas if isinstance(s, str) and SHA.fullmatch(s)}
    rows = read_manifest(cfg, g)
    gone = [r for r in rows if r["sha"] in shas]
    if not gone:
        return 0
    log = cfg.gallery_dir(g) / "process" / "removed.tsv"
    log.parent.mkdir(exist_ok=True)
    new = not log.exists()
    with open(log, "a") as f:
        if new:
            f.write("sha\tfile\tnote\tremoved_at\n")
        for r in gone:
            f.write(f"{r['sha']}\t{_clean(_first_source(cfg, r['sha']) or r['file'])}\t{_clean(r['note'])}\t{_now()}\n")
    write_manifest(cfg, g, [r for r in rows if r["sha"] not in shas])
    render_index(cfg, g)
    return len(gone)


def restore(cfg: Config, g: str, shas: list[str]) -> int:
    """Undo a removal: drop the photos' rows from removed.tsv and rebuild, so each comes back under its own code."""
    cfg.gallery(g)  # raises on an unknown gallery
    shas = {s for s in shas if isinstance(s, str) and SHA.fullmatch(s)}
    log = cfg.gallery_dir(g) / "process" / "removed.tsv"
    if not shas or not log.exists():
        return 0
    text = log.read_text()
    if not text.strip():
        raise ValueError(f"{g}/process/removed.tsv is empty (not even its header): nothing to restore")
    head, *rows = text.splitlines()
    keep = [r for r in rows if r.split("\t")[0] not in shas]
    if len(keep) == len(rows):
        return 0
    atomic_write(log, lambda t: t.write_text("\n".join([head, *keep]) + "\n"))
    try:
        build(cfg)
    except BaseException:
        atomic_write(log, lambda t: t.write_text(text))  # the rebuild failed: the photos stay removed, as the log said before
        raise
    render_index(cfg, g)
    return len(rows) - len(keep)


def move(cfg: Config, g: str, to: str, shas: list[str]) -> int:
    """Move photos between two galleries the config pairs: record, move the manifest row, re-render both."""
    if to not in cfg.gallery(g).get("moves_to", []):
        raise ValueError(f"can't move from {g!r} to {to!r}")
    shas = {s for s in shas if isinstance(s, str) and SHA.fullmatch(s)}
    rows, dest = read_manifest(cfg, g), read_manifest(cfg, to)
    going = [r for r in rows if r["sha"] in shas]
    if not going:
        return 0
    log = cfg.gallery_dir(g) / "process" / "moved.tsv"
    log.parent.mkdir(exist_ok=True)
    new = not log.exists()
    with open(log, "a") as f:
        if new:
            f.write("sha\tfrom\tto\tnote\tmoved_at\n")
        for r in going:
            f.write(f"{r['sha']}\t{g}\t{to}\t{_clean(r['note'])}\t{_now()}\n")
    write_manifest(cfg, g, [r for r in rows if r["sha"] not in shas])
    write_manifest(cfg, to, sorted(dest + going, key=lambda r: r["code"]))
    render_index(cfg, g)
    render_index(cfg, to)
    return len(going)


def render_all(cfg: Config) -> list[Path]:
    out = []
    for g in cfg.galleries():
        render_index(cfg, g["name"])
        out.append(cfg.gallery_dir(g["name"]) / "index.html")
    return out


def make_handler(cfg: Config):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(cfg.workspace), **kw)

        def log_message(self, fmt, *args):  # quiet: one line per write, nothing per thumbnail
            if self.command == "POST":
                super().log_message(fmt, *args)

        def _local(self) -> bool:
            """DNS rebinding: a page on evil.example can re-point its own name at 127.0.0.1, and the browser then treats
            this server as same-origin with that page and lets it read every response (photos, originals included).
            The browser still sends the page's name in Host, so only a loopback name for this server's own port
            passes. The port is the one actually bound, so the check holds on any port."""
            port = self.server.server_address[1]
            ok = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
            return self.headers.get("Host", "").strip().lower() in ok

        def _origins(self) -> set[str]:
            port = self.server.server_address[1]
            return {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}

        def list_directory(self, path):
            # Never list a folder: a listing names every photo in the library, which the pages never need.
            self._send(404, "not found", "text/plain")
            return None

        def do_HEAD(self):
            # The base class answers HEAD straight from the file system, past do_GET's Host check and allow-list.
            self._send(405, "method not allowed", "text/plain")

        def do_GET(self):
            if not self._local():
                return self._send(403, "this server answers to 127.0.0.1, localhost or [::1] only", "text/plain")
            path = urllib.parse.unquote(self.path.split("?")[0])
            names = [x["name"] for x in cfg.galleries()]
            if path in ("/crop", "/crop/"):
                return self._send(200, cropper.sheet(cfg))
            m = re.fullmatch(r"/crop/([A-Za-z0-9-]+)", path)
            if m and m.group(1) in dict(cropper.photos(cfg)):
                return self._send(200, cropper.editor(cfg, m.group(1)))
            m = re.fullmatch(r"/crop-img/([A-Za-z0-9-]+)\.jpg", path)
            if m and m.group(1) in dict(cropper.photos(cfg)):
                q = urllib.parse.parse_qs(self.path.partition("?")[2])
                try:
                    w = crop_width(self.path.partition("?")[2])
                except ValueError as e:
                    return self._send(400, str(e), "text/plain")
                return self._send(200, cropper.image_bytes(cfg, m.group(1), w, orig="orig" in q), "image/jpeg")
            if path == "/":
                links = "".join(f'<li><a href="/galleries/{g}/">{html.escape(label(cfg, g))}</a> '
                                f"({len(read_manifest(cfg, g))})</li>" for g in names)
                extra = "".join(f'<li><a href="/{p}">{p}</a></li>' for p in ("quality.html", "upscale-qc.html")
                                if (cfg.workspace / p).exists())
                return self._send(200, "<!doctype html><html lang=en><meta charset=utf-8><title>Galleries</title>"
                                       "<body style='font:15px -apple-system,system-ui,sans-serif;margin:24px'>"
                                       f"<h1>{html.escape(cfg['name'])}</h1><ul>{links}</ul><ul>{extra}"
                                       "<li><a href='/crop/'>crop editor</a></li></ul></html>")
            m = re.fullmatch(r"/galleries/([a-z0-9-]+)/(index\.html|dupes)?", path)
            if m and m.group(1) in names:
                g = m.group(1)
                if m.group(2) == "dupes" and (cfg.gallery_dir(g) / "process" / "dupes.tsv").exists():
                    return self._send(200, render_dupes(cfg, g))
                return self._send(200, render_index(cfg, g))
            if ".." in path or not STATIC_OK.match(path):
                return self._send(404, "not found", "text/plain")
            return super().do_GET()

        def do_POST(self):
            # A page on any other site can make the browser POST to localhost. Requiring a JSON content type forces a
            # CORS preflight this server never answers, and a present Origin must be this server: together they keep
            # a drive-by page from removing photos. A rebinding page is same-origin by name, so Host is checked first.
            if not self._local():
                return self._send(403, "this server answers to 127.0.0.1, localhost or [::1] only", "text/plain")
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self._send(415, "JSON only", "text/plain")
            # A write must say it comes from this server's own page: an Origin of ours, or (from a browser that sends
            # no Origin) Sec-Fetch-Site: same-origin. A request with neither is refused rather than trusted.
            origin = self.headers.get("Origin")
            if origin is not None and origin not in self._origins():
                return self._send(403, "cross-origin write refused", "text/plain")
            if origin is None and self.headers.get("Sec-Fetch-Site") != "same-origin":
                return self._send(403, "a write must come from this server's own page (Origin or Sec-Fetch-Site)", "text/plain")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    return self._send(413, "body missing or too large", "text/plain")
                body = json.loads(self.rfile.read(n))
                if self.path == "/api/stories":  # not under LOCK: story.sources() takes it for its snapshot only
                    try:
                        return self._send(200, json.dumps(story.run(cfg, body.get("gallery"))), "application/json")
                    except story.Busy as e:
                        return self._send(409, str(e), "text/plain")
                with LOCK:
                    if self.path == "/api/crop":
                        return self._send(200, json.dumps(cropper.save(cfg, body)), "application/json")
                    if self.path == "/api/move":
                        k = move(cfg, body["gallery"], body.get("to", ""), body.get("shas", []))
                        return self._send(200, json.dumps({"moved": k}), "application/json")
                    if self.path == "/api/remove":
                        k = remove(cfg, body["gallery"], body.get("shas", []))
                        return self._send(200, json.dumps({"removed": k}), "application/json")
                    if self.path == "/api/restore":
                        k = restore(cfg, body["gallery"], body.get("shas", []))
                        return self._send(200, json.dumps({"restored": k}), "application/json")
                return self._send(404, "not found", "text/plain")
            except Exception as e:  # the page shows the reason; nothing half-applied is reported as success
                return self._send(400, f"{type(e).__name__}: {e}", "text/plain")

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            b = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

    return Handler


def serve(cfg: Config, open_browser: bool = True, start: str = "/") -> None:
    host, port = cfg["review"]["host"], cfg["review"]["port"]
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("the review server binds to this machine only (review.host must be 127.0.0.1)")
    if not (cfg.workspace / "galleries").exists():
        raise SystemExit("no galleries yet: run `python3 -m photocuration demo` (or ingest, then build) first")
    server = ThreadingHTTPServer((host, port), make_handler(cfg))
    url = f"http://{host}:{port}{start}"
    print(f"review: {url}  (ctrl-c to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
