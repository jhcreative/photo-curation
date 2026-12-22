"""The archive engine on small synthetic photos: every step, and the promises each makes.

    python3 -m pytest tests/        (or: python3 -m unittest discover tests)
"""
import csv
import http.client
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from photocuration import config as config_mod  # noqa: E402
from photocuration.__main__ import _delegate  # noqa: E402
from photocuration.archive import catalog as C  # noqa: E402
from photocuration.archive import cropper, dedupe, galleries, ingest, quality, review, sheets, story  # noqa: E402


def photo(seed: int, size=(1400, 1000)) -> Image.Image:
    """A made-up product shot: a plain ground and a few sharp-edged shapes with fine texture."""
    rng = random.Random(seed)
    im = Image.new("RGB", size, (235, 235, 230))
    d = ImageDraw.Draw(im)
    for _ in range(6):
        W, H = size
        x, y = rng.randrange(W // 7, W * 4 // 7), rng.randrange(H // 7, H * 4 // 7)
        w, h = rng.randrange(W // 16, W // 4), rng.randrange(H // 12, H // 3)
        col = tuple(rng.randrange(20, 220) for _ in range(3))
        (d.ellipse if rng.random() < .5 else d.rectangle)((x, y, x + w, y + h), fill=col, outline=(0, 0, 0), width=3)
    for _ in range(400):  # fine detail, so sharpness has something to measure
        x, y = rng.randrange(size[0]), rng.randrange(size[1])
        d.line((x, y, x + rng.randrange(-12, 12), y + rng.randrange(-12, 12)), fill=(30, 30, 30), width=1)
    return im


def save(im: Image.Image, path: Path, q: int = 90) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "JPEG", quality=q)
    return path


class Workspace(unittest.TestCase):
    """A config, five photos and their planted problems in a temporary folder; the pipeline run once."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        src = cls.tmp / "photos"
        cls.a = save(photo(1), src / "ring-a.jpg")
        shutil.copyfile(cls.a, src / "ring-a-copy.jpg")                          # exact copy
        save(photo(1).resize((980, 700)), src / "ring-a-small.jpg", q=55)        # re-encoded copy
        save(photo(1).filter(ImageFilter.GaussianBlur(6)), src / "ring-a-blur.jpg")  # blurred copy
        save(photo(2), src / "ring-b.jpg")
        save(photo(3, (600, 450)), src / "ring-c.jpg")                           # small
        save(photo(4), src / "brooch-d.jpg")
        (cls.tmp / "notes.tsv").write_text("file\tnote\nring-a.jpg\tgold ring with carved frog\n")
        (cls.tmp / "pc.toml").write_text(
            'workspace = "ws"\nsources = ["photos"]\n'
            'notes = { file = "notes.tsv" }\n'
            'categories = [{ name = "ring", code = "R", match = "^ring-" }, { name = "brooch", code = "B", match = "^brooch-" }]\n'
            'galleries = [{ name = "rings", categories = ["ring"], moves_to = ["brooches"] },'
            ' { name = "brooches", categories = ["brooch"], moves_to = ["rings"] }]\n'
            '[review]\nport = 8779\n')
        cls.cfg = config_mod.load(cls.tmp / "pc.toml")
        cls.ingested = ingest.ingest(cls.cfg)
        galleries.build(cls.cfg)
        cls.tiers = quality.run(cls.cfg)
        cls.groups = dedupe.candidates(cls.cfg, "rings")
        cls.dupes = dedupe.score(cls.cfg, "rings", unconfirmed_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def manifest(self, g="rings"):
        return {r["code"]: r for r in galleries.read_manifest(self.cfg, g)}

    def code_of(self, name):
        sha = C.sha256(self.tmp / "photos" / name)
        return next(r["code"] for r in self.manifest().values() if r["sha"] == sha)

    # ingest
    def test_exact_copy_is_one_image_with_two_sources(self):
        self.assertEqual(self.ingested["candidates"], 7)
        self.assertEqual(self.ingested["dup"], 1)
        self.assertEqual(self.ingested["images"], 6)
        db = C.connect(self.cfg.catalog)
        n = db.execute("SELECT count(*) FROM source WHERE sha=?", (C.sha256(self.a),)).fetchone()[0]
        self.assertEqual(n, 2)

    def test_sources_stored_relative_never_absolute(self):
        db = C.connect(self.cfg.catalog)
        for (p,) in db.execute("SELECT path FROM source"):
            self.assertFalse(Path(p).is_absolute(), p)

    def test_reingest_is_all_known(self):
        res = ingest.ingest(self.cfg, quiet=True)
        self.assertEqual((res["new"], res["known"]), (0, 7))

    def test_tags_from_filename_and_notes(self):
        db = C.connect(self.cfg.catalog)
        t = C.effective(db)[C.sha256(self.a)]
        self.assertEqual(t["category"], "ring")
        self.assertEqual(t["note"], "gold ring with carved frog")

    def test_codes_are_stable_across_rebuilds(self):
        before = {r["sha"]: r["code"] for r in self.manifest().values()}
        galleries.build(self.cfg)
        self.assertEqual(before, {r["sha"]: r["code"] for r in self.manifest().values()})

    # dhash and dedupe
    def test_dhash_near_for_copies_far_for_others(self):
        db = C.connect(self.cfg.catalog)
        dh = dict(db.execute("SELECT sha, dhash FROM image"))
        a = dh[C.sha256(self.a)]
        self.assertLessEqual(C.hamming(a, dh[C.sha256(self.tmp / "photos/ring-a-small.jpg")]), 10)
        self.assertGreater(C.hamming(a, dh[C.sha256(self.tmp / "photos/ring-b.jpg")]), 10)

    def test_candidates_group_the_copies_and_score_keeps_the_sharp_one(self):
        groups = [{r["code"] for r in g} for g in self.groups]
        family = {self.code_of(n) for n in ("ring-a.jpg", "ring-a-small.jpg", "ring-a-blur.jpg")}
        self.assertIn(family, groups)
        act = {d["code"]: d["action"] for d in self.dupes}
        self.assertEqual(act[self.code_of("ring-a.jpg")], "keep")
        self.assertEqual(act[self.code_of("ring-a-blur.jpg")], "remove")
        self.assertTrue(all(d["confirmed"] == "no" for d in self.dupes))

    def test_score_without_confirmed_groups_refuses(self):
        with self.assertRaises(SystemExit):
            dedupe.score(self.cfg, "rings")

    # quality
    def test_tiers(self):
        q = {r["code"]: r for r in csv.DictReader(open(self.cfg.gallery_dir("rings") / "process/quality.tsv"), delimiter="\t")}
        self.assertEqual(q[self.code_of("ring-a.jpg")]["tier"], "ready")
        self.assertEqual(q[self.code_of("ring-a-blur.jpg")]["tier"], "look")
        self.assertEqual(q[self.code_of("ring-a-small.jpg")]["tier"], "upscale")
        self.assertEqual(q[self.code_of("ring-c.jpg")]["tier"], "cut")

    def test_tier_thresholds(self):
        self.assertEqual(quality.tier(self.cfg, 1600, 20), "ready")
        self.assertEqual(quality.tier(self.cfg, 1600, 5), "look")
        self.assertEqual(quality.tier(self.cfg, 900, 20), "upscale")
        self.assertEqual(quality.tier(self.cfg, 600, 50), "cut")

    def test_jpeg_quality_estimate(self):
        for q in (55, 75, 90):
            b = io.BytesIO()
            photo(9).save(b, "JPEG", quality=q)
            b.seek(0)
            self.assertLessEqual(abs(quality.jpeg_quality(Image.open(b)) - q), 2)

    @unittest.skipUnless(shutil.which("magick"), "ImageMagick not installed")
    def test_sharpness_matches_imagemagick(self):
        """The original measured with ImageMagick; the Pillow port must give the same number."""
        for p in (self.a, self.tmp / "photos/ring-a-blur.jpg"):
            im_ = subprocess.run(["magick", str(p), "-colorspace", "gray", "-resize", "600x600", "-define",
                                  "convolve:scale=!", "-morphology", "Convolve", "Laplacian:0", "-format",
                                  "%[fx:standard_deviation*1000]", "info:"], capture_output=True, text=True).stdout
            ours = quality.sharpness(Image.open(p))
            self.assertAlmostEqual(ours, float(im_), delta=max(0.5, float(im_) * 0.05))

    # sheets
    def test_sheets_make_and_apply(self):
        imgs, n = sheets.make(self.cfg, per=4)
        self.assertEqual((imgs, n), (6, 2))
        out = sheets.out_dir(self.cfg)
        self.assertTrue((out / "001.jpg").exists() and (out / "PROMPT.md").exists())
        (out / "001.json").write_text(json.dumps({"1": {"category": "brooch", "note": "a test"}}))
        self.assertEqual(sheets.apply(self.cfg, "001.json"), 2)
        for bad in ({"1": {"price": "9"}}, {"9": {"note": "x"}}, {"1": {"category": "tiara"}}):
            (out / "001.json").write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                sheets.apply(self.cfg, "001.json")
        db = C.connect(self.cfg.catalog)  # undo, so other tests see filename categories
        db.execute("DELETE FROM tag WHERE source='claude'")
        db.commit()


class Review(unittest.TestCase):
    """Removal and move: logged, never silent, never bring a photo back, never delete an original."""

    def setUp(self):
        Workspace.setUpClass.__func__(self.__class__)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_restore_undoes_a_removal_under_the_same_code(self):
        before = galleries.read_manifest(self.cfg, "rings")
        victim = before[0]
        self.assertEqual(review.remove(self.cfg, "rings", [victim["sha"]]), 1)
        self.assertEqual(review.restore(self.cfg, "rings", ["not-a-sha"]), 0)
        self.assertEqual(review.restore(self.cfg, "rings", [victim["sha"]]), 1)
        self.assertEqual({r["code"] for r in galleries.read_manifest(self.cfg, "rings")}, {r["code"] for r in before})
        page = cropper.sheet(self.cfg)
        self.assertIn(f'data-sha="{victim["sha"]}">✕', page)
        self.assertNotIn("<h2>Removed", page)

    def test_remove_logs_and_survives_rebuild(self):
        rows = galleries.read_manifest(self.cfg, "rings")
        victim = rows[0]
        orig = self.cfg.workspace / victim["file"]
        self.assertEqual(review.remove(self.cfg, "rings", [victim["sha"], "not-a-sha"]), 1)
        log = (self.cfg.gallery_dir("rings") / "process/removed.tsv").read_text().splitlines()
        self.assertEqual(log[0].split("\t"), ["sha", "file", "note", "removed_at"])
        fields = log[1].split("\t")
        self.assertEqual(fields[0], victim["sha"])
        self.assertTrue(fields[1].startswith("photos/"))
        self.assertRegex(fields[3], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        self.assertTrue(orig.exists(), "the library original must survive a removal")
        galleries.build(self.cfg)
        self.assertNotIn(victim["sha"], {r["sha"] for r in galleries.read_manifest(self.cfg, "rings")})

    def test_move_is_logged_and_kept_by_rebuild(self):
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        self.assertEqual(review.move(self.cfg, "rings", "brooches", [sha]), 1)
        galleries.build(self.cfg)
        self.assertIn(sha, {r["sha"] for r in galleries.read_manifest(self.cfg, "brooches")})
        self.assertTrue((self.cfg.gallery_dir("rings") / "process/moved.tsv").exists())
        with self.assertRaises(ValueError):
            review.move(self.cfg, "rings", "nowhere", [sha])

    def test_server_refuses_cross_site_writes_and_hides_the_catalog(self):
        from http.server import ThreadingHTTPServer
        srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(self.cfg))
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
            body = json.dumps({"gallery": "rings", "shas": [sha]}).encode()

            def post(ctype, origin=None):
                h = {"Content-Type": ctype}
                if origin:
                    h["Origin"] = origin
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/remove", data=body, headers=h)
                try:
                    return urllib.request.urlopen(req).status
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(post("text/plain"), 415)
            self.assertEqual(post("application/json", "http://evil.example"), 403)
            self.assertEqual(len(galleries.read_manifest(self.cfg, "rings")), 5)
            self.assertEqual(post("application/json"), 403, "a POST with no Origin and no Sec-Fetch-Site was accepted")
            self.assertEqual(len(galleries.read_manifest(self.cfg, "rings")), 5)
            self.assertEqual(post("application/json", f"http://127.0.0.1:{port}"), 200)
            self.assertEqual(len(galleries.read_manifest(self.cfg, "rings")), 4)
            for path, want in (("/library/catalog.sqlite", 404), ("/galleries/rings/", 200), ("/crop/", 200)):
                try:
                    code = urllib.request.urlopen(f"http://127.0.0.1:{port}{path}").status
                except urllib.error.HTTPError as e:
                    code = e.code
                self.assertEqual(code, want, path)
        finally:
            srv.shutdown()

    def _serve(self):
        from http.server import ThreadingHTTPServer
        srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(self.cfg))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]

        def call(method, path, host=None, body=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            h = dict(headers or {})
            if method == "POST" and "Origin" not in h and not h.pop("_no_origin", None):
                h["Origin"] = f"http://127.0.0.1:{port}"  # what a browser sends on a same-origin POST
            c.putrequest(method, path, skip_host=True)
            c.putheader("Host", host if host is not None else f"127.0.0.1:{port}")
            for k, v in h.items():
                c.putheader(k, v)
            if body is not None:
                c.putheader("Content-Length", str(len(body)))
            c.endheaders(body)
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, data
        return port, call

    def test_server_refuses_a_rebinding_host(self):
        # A page that re-points its own name at 127.0.0.1 sends that name in Host: GET and POST are both refused.
        port, call = self._serve()
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        thumb = f"/library/thumbs/{sha}.jpg"
        body = json.dumps({"gallery": "rings", "shas": [sha]}).encode()
        for host in (f"rebind.example:{port}", "rebind.example", f"127.0.0.1:{port + 1}", f"localhost.evil:{port}", ""):
            for path in (thumb, "/galleries/rings/", "/", "/crop/"):
                self.assertEqual(call("GET", path, host)[0], 403, (host, path))
            st, _ = call("POST", "/api/remove", host, body,
                         {"Content-Type": "application/json", "Origin": f"http://{host}"})
            self.assertEqual(st, 403, host)
            st, _ = call("POST", "/api/remove", host, body, {"Content-Type": "application/json"})
            self.assertEqual(st, 403, host)
        self.assertIn(sha, {r["sha"] for r in galleries.read_manifest(self.cfg, "rings")})
        for host in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}", f"LOCALHOST:{port}"):
            self.assertEqual(call("GET", thumb, host)[0], 200, host)
        self.assertEqual(call("HEAD", "/library/catalog.sqlite")[0], 405)

    def test_server_never_lists_a_directory(self):
        _, call = self._serve()
        for path in ("/library/thumbs/", "/library/originals/", "/crop/out/", "/sheets/", "/upscale/"):
            st, data = call("GET", path)
            self.assertEqual(st, 404, path)
            self.assertNotIn(b".jpg", data, path)

    def test_crop_img_width_is_clamped_and_checked(self):
        _, call = self._serve()
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        st, data = call("GET", f"/crop-img/{code}.jpg?w=99999")
        self.assertEqual(st, 200)
        self.assertLessEqual(max(Image.open(io.BytesIO(data)).size), review.MAX_W)
        self.assertNotIn(99999, {k[1] for k in cropper._thumbs})
        self.assertEqual(call("GET", f"/crop-img/{code}.jpg?w=0")[0], 200)  # clamped to 1
        self.assertEqual(review.crop_width("w=0"), 1)
        self.assertEqual(review.crop_width("w=99999"), review.MAX_W)
        self.assertEqual(review.crop_width("v=1"), None)
        for bad in ("abc", "-5", "1.5", "", "%C2%B2", "9" * 5000):
            self.assertEqual(call("GET", f"/crop-img/{code}.jpg?w={bad}")[0], 400, bad[:12])
        self.assertEqual(call("GET", f"/crop-img/{code}.jpg?w=300")[0], 200)

    def test_crop_cache_stays_bounded(self):
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        self.assertIsInstance(cropper._thumbs, review._LRU)
        for w in range(1, review.CROP_CACHE + 20):
            cropper.image_bytes(self.cfg, code, w)
        self.assertEqual(len(cropper._thumbs), review.CROP_CACHE)
        widths = {k[1] for k in cropper._thumbs}
        self.assertNotIn(1, widths, "the oldest entry is evicted first")
        self.assertIn(review.CROP_CACHE + 19, widths)

    def test_crop_is_non_destructive(self):
        r = galleries.read_manifest(self.cfg, "rings")[0]
        orig = self.cfg.workspace / r["file"]
        before = C.sha256(orig)
        res = cropper.save(self.cfg, {"slug": r["code"], "box": [10, 20, 410, 320], "rot": 90, "lut": list(range(256))})
        self.assertEqual(res["size"], [400, 300])
        self.assertEqual(Image.open(cropper.result_path(self.cfg, r["code"])).size, (400, 300))
        self.assertEqual(C.sha256(orig), before)
        self.assertIn(r["code"], cropper.edits(self.cfg))
        for bad in ({"box": [0, 0, 10, 10]}, {"box": [0, 0, 400, 400], "rot": 45}, {"box": [0, 0, 400, 400], "lut": [1]}):
            with self.assertRaises(ValueError):
                cropper.save(self.cfg, {"slug": r["code"], **bad})
        cropper.save(self.cfg, {"slug": r["code"], "reset": True})
        self.assertFalse(cropper.result_path(self.cfg, r["code"]).exists())

    @staticmethod
    def _diff(a: Image.Image, b: Image.Image) -> float:
        """Mean absolute difference per channel, 0-255."""
        from PIL import ImageChops, ImageStat
        return sum(ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB"))).mean) / 3

    def test_crop_saves_the_previewed_table_from_the_original(self):
        # The page computes a 256-step tone table and previews it; the server must apply that table, not its own
        # reading of the slider settings, and always to the untouched original. An inverting table makes any other
        # path (no table, the settings recomputed, a second edit stacked on the first result) miss by a wide margin.
        r = galleries.read_manifest(self.cfg, "rings")[1]
        orig = self.cfg.workspace / r["file"]
        before = C.sha256(orig)
        box = [100, 50, 700, 550]
        invert = [255 - v for v in range(256)]
        # tone says "no change" while the table inverts: the saved image must follow the table the page showed
        cropper.save(self.cfg, {"slug": r["code"], "box": box, "lut": invert, "tone": {"br": 0, "ct": 0}})
        saved = Image.open(cropper.result_path(self.cfg, r["code"]))
        cut = Image.open(orig).convert("RGB").crop(box)
        self.assertLess(self._diff(saved, cut.point(invert * 3)), 3, "saved differs from the previewed table")
        self.assertGreater(self._diff(saved, cut), 60, "the table was not applied")
        self.assertEqual(cropper.edits(self.cfg)[r["code"]]["lut"], invert)
        # a second edit starts again from the original: an identity table gives the plain crop back, not an inversion
        # of the first result
        cropper.save(self.cfg, {"slug": r["code"], "box": box, "lut": list(range(256))})
        self.assertLess(self._diff(Image.open(cropper.result_path(self.cfg, r["code"])), cut), 3, "edits compounded")
        self.assertEqual(C.sha256(orig), before, "the original was written")
        cropper.save(self.cfg, {"slug": r["code"], "reset": True})
        self.assertNotIn(r["code"], cropper.edits(self.cfg))
        self.assertEqual(C.sha256(orig), before)

    def test_crop_refuses_a_path_in_the_code(self):
        # The code becomes a filename under crop/out/: anything but a known gallery code is refused before any write.
        good = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        before = sorted(p for p in self.cfg.workspace.rglob("*") if p.is_file())
        for bad in ("../../escape", "..", "a/b", "R\\..\\x", "/etc/passwd", "", None, 7, f"{good}/..", "NOPE-1"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cropper.save(self.cfg, {"slug": bad, "box": [0, 0, 400, 400]})
            with self.assertRaises(ValueError, msg=repr(bad)):
                cropper.save(self.cfg, {"slug": bad, "reset": True})
        self.assertEqual(sorted(p for p in self.cfg.workspace.rglob("*") if p.is_file()), before)
        self.assertFalse((self.cfg.workspace.parent / "escape.jpg").exists())
        _, call = self._serve()
        body = json.dumps({"slug": "../../escape", "box": [0, 0, 400, 400]}).encode()
        self.assertEqual(call("POST", "/api/crop", body=body, headers={"Content-Type": "application/json"})[0], 400)
        for path in ("/crop/..%2F..%2Fescape", "/crop-img/..%2Fx.jpg", "/crop/NOPE-1"):
            self.assertEqual(call("GET", path)[0], 404, path)

    # the story crop: a second, optional 9:16 box beside the gallery crop
    def _gallery_files(self):
        out = cropper.crop_dir(self.cfg)
        return {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file() and "story" not in p.parts}

    def test_story_save_leaves_the_gallery_files_byte_identical(self):
        r = galleries.read_manifest(self.cfg, "rings")[0]
        orig = self.cfg.workspace / r["file"]
        before = C.sha256(orig)
        cropper.save(self.cfg, {"slug": r["code"], "box": [100, 50, 900, 650], "lut": list(range(256))})
        gallery = self._gallery_files()
        res = cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": [400, 0, 900, 1000]})
        self.assertEqual(res["story"], r["code"])
        self.assertTrue(cropper.story_path(self.cfg, r["code"]).exists())
        self.assertIn(r["code"], cropper.story_edits(self.cfg))
        self.assertEqual(self._gallery_files(), gallery, "a story save touched the gallery crop")
        self.assertEqual(C.sha256(orig), before, "the original was written")

    def test_story_output_is_exactly_9_16(self):
        r = galleries.read_manifest(self.cfg, "rings")[0]
        for box in ([13, 7, 500, 900], [0, 0, 1400, 1000], [-50, -50, 2000, 2000], [700.4, 10.6, 1263.2, 999.9]):
            cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": box})
            w, h = Image.open(cropper.story_path(self.cfg, r["code"])).size
            self.assertEqual(w * 16, h * 9, (box, w, h))
            self.assertEqual(cropper.story_edits(self.cfg)[r["code"]]["size"], [w, h])
        # a turned photo: the story box is in the turned image's pixels, still exactly 9:16
        cropper.save(self.cfg, {"slug": r["code"], "box": [0, 0, 1000, 1400], "rot": 90, "lut": list(range(256))})
        cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": [0, 0, 1000, 1400]})
        w, h = Image.open(cropper.story_path(self.cfg, r["code"])).size
        self.assertEqual((w * 16, h), (h * 9, 1392))  # 9 x 87 by 16 x 87, as large as the turned 1000 x 1400 allows
        for bad in ({"box": [0, 0, 20, 20]}, {"box": [0, 0, "x", 9]}, {"box": None}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cropper.save(self.cfg, {"slug": r["code"], "story": True, **bad})

    def test_story_follows_the_gallery_tone(self):
        r = galleries.read_manifest(self.cfg, "rings")[1]
        box = [500, 0, 1050, 1000]
        cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": box})  # no gallery edit: the plain original
        plain = Image.open(cropper.story_path(self.cfg, r["code"])).convert("RGB")
        invert = [255 - v for v in range(256)]
        res = cropper.save(self.cfg, {"slug": r["code"], "box": [0, 0, 1400, 1000], "lut": invert})  # re-toned later
        self.assertEqual(res.get("story"), "re-rendered")
        toned = Image.open(cropper.story_path(self.cfg, r["code"])).convert("RGB")
        self.assertEqual(toned.size, plain.size)
        self.assertLess(self._diff(toned, plain.point(invert * 3)), 3, "the story did not follow the new tone")
        cropper.save(self.cfg, {"slug": r["code"], "reset": True})  # the gallery edit gone: back to the plain tone
        self.assertLess(self._diff(Image.open(cropper.story_path(self.cfg, r["code"])), plain), 3)

    def test_a_quarter_turn_resets_the_story_and_a_half_turn_carries_it(self):
        r = galleries.read_manifest(self.cfg, "rings")[0]
        cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": [0, 0, 562, 1000]})
        res = cropper.save(self.cfg, {"slug": r["code"], "box": [0, 0, 1400, 1000], "rot": 180, "lut": list(range(256))})
        self.assertEqual(res.get("story"), "re-rendered")
        se = cropper.story_edits(self.cfg)[r["code"]]
        self.assertEqual((se["rot"], se["box"][2]), (180, 1398))  # the left edge (x 2, as fitted) turned to the right
        res = cropper.save(self.cfg, {"slug": r["code"], "box": [0, 0, 1000, 1400], "rot": 90, "lut": list(range(256))})
        self.assertTrue(res.get("story", "").startswith("reset"), res)  # a 9:16 box turned a quarter is 16:9
        self.assertNotIn(r["code"], cropper.story_edits(self.cfg))
        self.assertFalse(cropper.story_path(self.cfg, r["code"]).exists())

    def test_story_reset_removes_only_the_story_crop(self):
        r = galleries.read_manifest(self.cfg, "rings")[0]
        cropper.save(self.cfg, {"slug": r["code"], "box": [100, 50, 900, 650], "lut": list(range(256))})
        cropper.save(self.cfg, {"slug": r["code"], "story": True, "box": [400, 0, 900, 1000]})
        gallery = self._gallery_files()
        self.assertEqual(cropper.save(self.cfg, {"slug": r["code"], "story": True, "reset": True}), {"story_reset": r["code"]})
        self.assertFalse(cropper.story_path(self.cfg, r["code"]).exists())
        self.assertNotIn(r["code"], cropper.story_edits(self.cfg))
        self.assertEqual(self._gallery_files(), gallery, "a story reset touched the gallery crop")
        self.assertTrue(cropper.result_path(self.cfg, r["code"]).exists())

    def test_story_refuses_bad_codes_and_paths(self):
        good = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        before = sorted(p for p in self.cfg.workspace.rglob("*") if p.is_file())
        for bad in ("../../escape", "..", "a/b", "R\\..\\x", "/etc/passwd", "", None, 7, f"{good}/..", "NOPE-1"):
            for extra in ({"box": [0, 0, 562, 1000]}, {"reset": True}):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    cropper.save(self.cfg, {"slug": bad, "story": True, **extra})
            if isinstance(bad, str) and not cropper.CODE.fullmatch(bad):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    cropper.story_path(self.cfg, bad)
        self.assertEqual(sorted(p for p in self.cfg.workspace.rglob("*") if p.is_file()), before)
        _, call = self._serve()
        body = json.dumps({"slug": "../../escape", "story": True, "box": [0, 0, 562, 1000]}).encode()
        self.assertEqual(call("POST", "/api/crop", body=body, headers={"Content-Type": "application/json"})[0], 400)
        body = json.dumps({"slug": good, "story": True, "box": [0, 0, 562, 1000]}).encode()
        h = {"Content-Type": "application/json", "Origin": "http://evil.example"}
        self.assertEqual(call("POST", "/api/crop", body=body, headers=h)[0], 403)
        self.assertFalse(cropper.story_path(self.cfg, good).exists())
        self.assertEqual(call("POST", "/api/crop", body=body, headers={"Content-Type": "application/json"})[0], 200)
        self.assertTrue(cropper.story_path(self.cfg, good).exists())

    def test_sheet_marks_a_story_and_the_editor_has_the_switch(self):
        r = galleries.read_manifest(self.cfg, "rings")
        cropper.save(self.cfg, {"slug": r[0]["code"], "story": True, "box": [0, 0, 562, 1000]})
        page = cropper.sheet(self.cfg)
        self.assertEqual(page.count('class="badge story"'), 1)
        self.assertIn(f'href="/crop/{r[0]["code"]}"><img', page)
        self.assertRegex(page, r'1 with a story crop')
        ed = cropper.editor(self.cfg, r[0]["code"])
        self.assertIn('id=ms', ed)
        self.assertIn('"story": [', ed)  # the saved story box reaches the page
        self.assertIn('"story": null', cropper.editor(self.cfg, r[1]["code"]))

    def test_edit_is_a_command(self):
        # `edit` and `crop` both open the editor on the review server at /crop/
        import photocuration.__main__ as M
        seen = []
        orig = review.serve
        review.serve = lambda cfg, open_browser=True, start="/": seen.append((open_browser, start))
        try:
            for cmd in ("edit", "crop"):
                self.assertEqual(M.main([cmd, "--no-open", "--config", str(self.tmp / "pc.toml")]), 0)
        finally:
            review.serve = orig
        self.assertEqual(seen, [(False, "/crop/"), (False, "/crop/")])


class Stories(unittest.TestCase):
    """The 9:16 story frame and the Export stories button: one renderer, the person's crops, the kept order."""

    def setUp(self):
        Workspace.setUpClass.__func__(self.__class__)
        story.export_hook = None

    def tearDown(self):
        story.export_hook = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _serve(self):
        return Review._serve(self)

    def test_frame_is_exactly_1080_by_1920_resized_near_9_16_else_fitted_on_dark_bands(self):
        im, fit, box = story.frame(Image.new("RGB", (900, 1600), (200, 40, 40)))
        self.assertEqual((im.size, fit, box), ((1080, 1920), "resized", [0, 0, 1080, 1920]))
        im, fit, box = story.frame(Image.new("RGB", (1200, 800), (200, 40, 40)))
        self.assertEqual((im.size, fit), ((1080, 1920), "fitted"))
        x, y, w, h = box
        self.assertTrue(y >= story.SAFE_TOP and y + h <= 1920 - story.SAFE_BOTTOM and abs(w / h - 1.5) < 0.01, box)
        self.assertTrue(x >= 0 and x + w <= 1080 and w == 1080, box)  # whole, never cropped at the sides
        for xy in ((540, 5), (540, story.SAFE_TOP - 1), (540, 1919), (3, 960 - h // 2 - 2)):
            self.assertEqual(im.getpixel(xy), story.BAND, xy)
        self.assertEqual(story.frame(Image.new("RGB", (3024, 4032)))[2], [0, story.SAFE_TOP, 1080, 1440])  # 3:4, no slivers

    def test_bands_are_near_black_and_white_reads_on_them(self):
        def lum(rgb):
            lin = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
            return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
        self.assertGreaterEqual(1.05 / (lum(story.BAND) + 0.05), 15)
        self.assertNotEqual(story.BAND, (0, 0, 0))

    def test_sources_keep_the_order_prefer_the_story_crop_and_leave_removed_out(self):
        rows = galleries.read_manifest(self.cfg, "rings")
        codes = [r["code"] for r in rows]
        cropper.save(self.cfg, {"slug": codes[0], "story": True, "box": [0, 0, 562, 1000]})
        cropper.save(self.cfg, {"slug": codes[1], "box": [100, 50, 900, 650], "lut": list(range(256))})
        review.remove(self.cfg, "rings", [rows[2]["sha"]])
        log = self.cfg.gallery_dir("rings") / "process" / "removed.tsv"  # listed as removed, still in the manifest
        log.write_text(log.read_text() + f"{rows[3]['sha']}\tphotos/x.jpg\t\t2026-01-01T00:00:00\n")
        got = story.sources(self.cfg, "rings")
        self.assertEqual([s["code"] for s in got], [codes[0], codes[1], codes[4]])
        self.assertEqual([s["from"] for s in got], ["story crop", "crop", "original"])
        self.assertEqual(got[0]["path"], cropper.story_path(self.cfg, codes[0]))
        self.assertEqual(got[1]["path"], cropper.result_path(self.cfg, codes[1]))
        with self.assertRaises(KeyError):
            story.sources(self.cfg, "nowhere")

    def test_default_export_writes_the_count_and_the_folder(self):
        n = len(galleries.read_manifest(self.cfg, "rings"))
        res = story.export(self.cfg, "rings")
        folder = Path(res["folder"])
        self.assertEqual(res["count"], n)
        self.assertTrue(folder.is_relative_to(self.cfg.workspace.resolve()))
        files = sorted(folder.glob("*.jpg"))
        self.assertEqual([f.name for f in files], [f"{i:02d}.jpg" for i in range(1, n + 1)])
        self.assertTrue(all(Image.open(f).size == (1080, 1920) for f in files))
        self.assertEqual(len(json.loads((folder / "stories.json").read_text())["stories"]), n)
        review.remove(self.cfg, "rings", [galleries.read_manifest(self.cfg, "rings")[0]["sha"]])
        self.assertEqual(story.export(self.cfg, "rings")["count"], n - 1)
        self.assertEqual(len(list(folder.glob("*.jpg"))), n - 1, "a stale story from the last run was left behind")

    def test_the_button_posts_to_the_hook_and_says_why_on_failure(self):
        seen = []
        story.export_hook = lambda cfg, g: seen.append(g) or {"count": 7, "folder": "/somewhere/stories"}
        _, call = self._serve()
        j = {"Content-Type": "application/json"}
        st, data = call("POST", "/api/stories", body=json.dumps({"gallery": "rings"}).encode(), headers=j)
        self.assertEqual((st, json.loads(data)), (200, {"count": 7, "folder": "/somewhere/stories"}))
        self.assertEqual(seen, ["rings"])
        st, data = call("POST", "/api/stories", body=json.dumps({"gallery": "../x"}).encode(), headers=j)
        self.assertEqual(st, 400)
        st, _ = call("POST", "/api/stories", body=json.dumps({"gallery": "rings"}).encode(),
                     headers={**j, "Origin": "http://evil.example"})
        self.assertEqual(st, 403)
        self.assertEqual(seen, ["rings"], "a refused request reached the hook")

        def broken(cfg, g):
            raise RuntimeError("exiftool is missing")
        story.export_hook = broken
        st, data = call("POST", "/api/stories", body=json.dumps({"gallery": "rings"}).encode(), headers=j)
        self.assertEqual(st, 400)
        self.assertIn(b"exiftool is missing", data)

        def exits(cfg, g):  # a host tool that stops with SystemExit must still get the page a reason, not a dead request
            raise SystemExit("nothing to make stories from")
        story.export_hook = exits
        st, data = call("POST", "/api/stories", body=json.dumps({"gallery": "rings"}).encode(), headers=j)
        self.assertEqual(st, 400)
        self.assertIn(b"nothing to make stories from", data)

    def test_the_sheet_has_an_export_button_per_gallery(self):
        page = cropper.sheet(self.cfg)
        for g in ("rings", "brooches"):
            self.assertIn(f'class=export data-g="{g}"', page)
        self.assertIn('id=exported role=status aria-live=polite', page)
        self.assertIn("aria-busy", page)


class ReviewFixes(unittest.TestCase):
    """The review of the story work: each finding, red first."""

    def setUp(self):
        Workspace.setUpClass.__func__(self.__class__)
        story.export_hook = None

    def tearDown(self):
        story.export_hook = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _serve(self):
        return Review._serve(self)

    def _post(self, call, path, body, **h):
        st, data = call("POST", path, body=json.dumps(body).encode(), headers={"Content-Type": "application/json", **h})
        return st, data

    # H2: the gallery save tells the page where the story box went
    def test_h2_a_gallery_save_returns_the_story_box_mirrored_or_gone(self):
        r = galleries.read_manifest(self.cfg, "rings")
        code = r[0]["code"]
        self.assertIsNone(cropper.save(self.cfg, {"slug": r[1]["code"], "box": [0, 0, 400, 400]})["story_box"])
        before = cropper.save(self.cfg, {"slug": code, "story": True, "box": [0, 0, 562, 1000]})["box"]
        self.assertEqual(before, [2, 4, 560, 996])
        res = cropper.save(self.cfg, {"slug": code, "box": [0, 0, 1400, 1000], "rot": 180, "lut": list(range(256))})
        self.assertEqual(res["story_box"], [840, 4, 1398, 996])  # mirrored: the page must show this, not the old box
        self.assertEqual(cropper.story_edits(self.cfg)[code]["box"], res["story_box"])
        res = cropper.save(self.cfg, {"slug": code, "box": [0, 0, 1000, 1400], "rot": 90, "lut": list(range(256))})
        self.assertIsNone(res["story_box"])  # a quarter turn drops it: the page must drop it too
        self.assertIsNone(cropper.save(self.cfg, {"slug": code, "reset": True})["story_box"])

    # M1: one lock around every write; atomic files
    def test_m1_a_removal_and_a_restore_at_once_both_land(self):
        rows = galleries.read_manifest(self.cfg, "rings")
        back, gone = rows[0]["sha"], rows[1]["sha"]
        self.assertEqual(review.remove(self.cfg, "rings", [back]), 1)
        slow, real = [], review._first_source

        def lagging(cfg, sha):  # a removal that takes its time between reading the manifest and writing it
            slow.append(sha)
            time.sleep(0.4)
            return real(cfg, sha)
        review._first_source = lagging
        try:
            _, call = self._serve()
            results = {}
            t = threading.Thread(target=lambda: results.update(rm=self._post(call, "/api/remove", {"gallery": "rings", "shas": [gone]})))
            t.start()
            time.sleep(0.1)
            results["back"] = self._post(call, "/api/restore", {"gallery": "rings", "shas": [back]})
            t.join()
        finally:
            review._first_source = real
        self.assertEqual((results["rm"][0], results["back"][0]), (200, 200), results)
        shas = {r["sha"] for r in galleries.read_manifest(self.cfg, "rings")}
        self.assertIn(back, shas, "the restore was lost to a removal running at the same time")
        self.assertNotIn(gone, shas)

    def test_m1_manifest_edits_and_jpegs_are_written_whole(self):
        import os as _os
        replaced, real = [], _os.replace

        def spy(a, b):
            replaced.append(Path(b).name)
            return real(a, b)
        _os.replace = spy
        try:
            code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
            cropper.save(self.cfg, {"slug": code, "box": [0, 0, 400, 400]})
            cropper.save(self.cfg, {"slug": code, "story": True, "box": [0, 0, 562, 1000]})
            galleries.write_manifest(self.cfg, "rings", galleries.read_manifest(self.cfg, "rings"))
        finally:
            _os.replace = real
        for name in ("manifest.tsv", "edits.json", f"{code}.jpg"):
            self.assertIn(name, replaced, f"{name} was written in place, not swapped in whole")
        self.assertEqual(replaced.count(f"{code}.jpg"), 2)  # the gallery result and the story result
        leftovers = [p for p in self.cfg.workspace.rglob("*") if p.name.startswith(".") and p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    # M2: the export holds the lock only for its snapshot of the sources
    def test_m2_an_export_never_blocks_a_save_or_a_page(self):
        started = threading.Event()

        def slow_export(cfg, g):
            story.sources(cfg, g)
            started.set()
            time.sleep(1.2)
            return {"count": 1, "folder": "/x"}
        story.export_hook = slow_export
        _, call = self._serve()
        out = {}
        t = threading.Thread(target=lambda: out.update(r=self._post(call, "/api/stories", {"gallery": "rings"})))
        t.start()
        self.assertTrue(started.wait(5))
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        t0 = time.time()
        st, _ = self._post(call, "/api/crop", {"slug": code, "box": [0, 0, 400, 400]})
        self.assertEqual(st, 200)
        self.assertEqual(call("GET", "/crop/")[0], 200)
        self.assertLess(time.time() - t0, 0.6, "a save waited for the export")
        t.join()
        self.assertEqual(out["r"][0], 200)

    def test_m2_sources_take_their_snapshot_under_the_lock(self):
        held = threading.Event()
        release = threading.Event()

        def holder():
            with galleries.LOCK:
                held.set()
                release.wait(5)
        t = threading.Thread(target=holder)
        t.start()
        held.wait(5)
        got = []
        s = threading.Thread(target=lambda: got.append(story.sources(self.cfg, "rings")))
        s.start()
        s.join(0.3)
        self.assertTrue(s.is_alive(), "sources() read the manifest while a write held the lock")
        release.set()
        s.join(5)
        t.join(5)
        self.assertTrue(got and got[0])
        self.assertIs(review.LOCK, galleries.LOCK)

    def test_m2_export_records_n_and_uses_its_own_temp_folder(self):
        root = self.cfg.workspace / "stories"
        other = root / ".rings.building"  # a folder some other run owns: never deleted by this one
        other.mkdir(parents=True)
        (other / "keep.txt").write_text("x")
        res = story.export(self.cfg, "rings")
        self.assertTrue((other / "keep.txt").exists())
        recs = json.loads((Path(res["folder"]) / "stories.json").read_text())["stories"]
        self.assertEqual([r["n"] for r in recs], list(range(1, len(recs) + 1)))
        self.assertEqual([p.name for p in root.iterdir() if p.name.startswith(".") and p != other], [])

    def test_m1_a_second_export_while_one_runs_is_refused_and_saves_still_land(self):
        started, release = threading.Event(), threading.Event()

        def slow_export(cfg, g):
            started.set()
            release.wait(5)
            return {"count": 1, "folder": "/x"}
        story.export_hook = slow_export
        _, call = self._serve()
        out = {}
        t = threading.Thread(target=lambda: out.update(r=self._post(call, "/api/stories", {"gallery": "rings"})))
        t.start()
        self.assertTrue(started.wait(5))
        st, msg = self._post(call, "/api/stories", {"gallery": "brooches"})
        self.assertEqual(st, 409, "two exports ran at once: both write the same stories folder")
        self.assertIn(b"already running", msg)
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        self.assertEqual(self._post(call, "/api/crop", {"slug": code, "box": [0, 0, 400, 400]})[0], 200)
        release.set()
        t.join(5)
        self.assertEqual(out["r"][0], 200)
        self.assertEqual(self._post(call, "/api/stories", {"gallery": "rings"})[0], 200)  # free again once it ends

    def test_m1_the_removal_log_is_rewritten_whole_on_restore(self):
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        review.remove(self.cfg, "rings", [sha])
        import os as _os
        replaced, real = [], _os.replace

        def spy(a, b):
            replaced.append(Path(b).name)
            return real(a, b)
        _os.replace = spy
        try:
            review.restore(self.cfg, "rings", [sha])
        finally:
            _os.replace = real
        self.assertIn("removed.tsv", replaced, "restore rewrote removed.tsv in place: a crash there loses the log")
        self.assertIn("index.html", replaced, "the gallery page was written in place: a browser can read half of it")

    # lows
    def test_restore_puts_the_log_back_when_the_rebuild_fails_and_renders_the_page(self):
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        review.remove(self.cfg, "rings", [sha])
        log = self.cfg.gallery_dir("rings") / "process" / "removed.tsv"
        before = log.read_text()
        real_build, real_render = review.build, review.render_index
        review.build = lambda cfg: (_ for _ in ()).throw(RuntimeError("disk full"))
        try:
            with self.assertRaises(RuntimeError):
                review.restore(self.cfg, "rings", [sha])
        finally:
            review.build = real_build
        self.assertEqual(log.read_text(), before, "a failed rebuild left the removal log changed")
        rendered = []
        review.render_index = lambda cfg, g: rendered.append(g)
        try:
            self.assertEqual(review.restore(self.cfg, "rings", [sha]), 1)
        finally:
            review.render_index = real_render
        self.assertEqual(rendered, ["rings"])

    def test_an_empty_removed_log_says_so(self):
        log = self.cfg.gallery_dir("rings") / "process" / "removed.tsv"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("")
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        with self.assertRaisesRegex(ValueError, "removed.tsv is empty"):
            review.restore(self.cfg, "rings", [sha])

    def test_restore_over_http(self):
        sha = galleries.read_manifest(self.cfg, "rings")[0]["sha"]
        review.remove(self.cfg, "rings", [sha])
        _, call = self._serve()
        st, data = self._post(call, "/api/restore", {"gallery": "rings", "shas": [sha]})
        self.assertEqual((st, json.loads(data)), (200, {"restored": 1}))
        self.assertIn(sha, {r["sha"] for r in galleries.read_manifest(self.cfg, "rings")})
        st, _ = self._post(call, "/api/restore", {"gallery": "rings", "shas": [sha]}, Origin="http://evil.example")
        self.assertEqual(st, 403)

    def test_b1_a_post_needs_a_same_origin_signal_and_a_sane_length(self):
        _, call = self._serve()
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        body = json.dumps({"slug": code, "box": [0, 0, 400, 400]}).encode()
        j = {"Content-Type": "application/json"}
        self.assertEqual(call("POST", "/api/crop", body=body, headers={**j, "_no_origin": 1})[0], 403)
        self.assertEqual(call("POST", "/api/crop", body=body, headers={**j, "_no_origin": 1, "Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(call("POST", "/api/crop", body=body, headers={**j, "_no_origin": 1, "Sec-Fetch-Site": "same-origin"})[0], 200)
        st, _ = call("POST", "/api/crop", body=body, headers={**j, "Content-Length": "abc"})
        self.assertEqual(st, 400)

    def test_nine_sixteen_refuses_bool_nan_and_infinity(self):
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        for box in ([True, 0, 562, 1000], [0, 0, float("nan"), 1000], [0, 0, 562, float("inf")]):
            with self.assertRaises(ValueError, msg=repr(box)):
                cropper.save(self.cfg, {"slug": code, "story": True, "box": box})
        self.assertFalse(cropper.story_path(self.cfg, code).exists())

    def test_the_sheet_escapes_data_sha_and_never_dims_its_buttons(self):
        rows = galleries.read_manifest(self.cfg, "rings")
        rows[0]["sha"] = 'x"><img src=y onerror=alert(1)>'
        galleries.write_manifest(self.cfg, "rings", rows)
        page = cropper.sheet(self.cfg)
        self.assertNotIn('"><img src=y', page)
        self.assertIn("&quot;&gt;&lt;img src=y", page)
        self.assertNotIn("disabled=true", page)  # DOD-5: in flight is aria-busy and a spinner, not a dimmed button
        self.assertIn(".rm[aria-busy=true]", page)
        self.assertRegex(page, r"\.back\[aria-busy=true\]|\.rm\[aria-busy=true\],\s*\.back\[aria-busy=true\]")

    # round 2
    def _modes(self, umask):
        """what a plain new file and folder get under this umask"""
        self.addCleanup(os.umask, os.umask(umask))
        return 0o666 & ~umask, 0o777 & ~umask

    def test_n4_results_and_exports_get_the_normal_mode(self):
        code = galleries.read_manifest(self.cfg, "rings")[0]["code"]
        for umask in (0o022, 0o027):
            fmode, dmode = self._modes(umask)
            cropper.save(self.cfg, {"slug": code, "box": [0, 0, 400, 400]})
            cropper.save(self.cfg, {"slug": code, "story": True, "box": [0, 0, 562, 1000]})
            galleries.write_manifest(self.cfg, "rings", galleries.read_manifest(self.cfg, "rings"))
            d = Path(story.export(self.cfg, "rings")["folder"])
            self.assertEqual(oct(d.stat().st_mode & 0o777), oct(dmode))
            for f in (cropper.result_path(self.cfg, code), cropper.story_path(self.cfg, code), cropper.edits_path(self.cfg),
                      self.cfg.gallery_dir("rings") / "manifest.tsv", d / "01.jpg", d / "stories.json"):
                self.assertEqual(oct(f.stat().st_mode & 0o777), oct(fmode), f"{f.name} under umask {oct(umask)}")

    def _export_state(self):
        root = self.cfg.workspace / "stories"
        return {str(p.relative_to(root)): zlib.crc32(p.read_bytes()) for p in root.rglob("*") if p.is_file()}, sorted(p.name for p in root.iterdir())

    def test_n5_an_export_that_fails_on_a_frame_leaves_nothing_behind(self):
        story.export(self.cfg, "rings")
        before, real, n = self._export_state(), story.frame, []

        def failing(im):
            n.append(1)
            if len(n) == 2:
                raise OSError("disk full")
            return real(im)
        story.frame = failing
        try:
            with self.assertRaisesRegex(OSError, "disk full"):
                story.export(self.cfg, "rings")
        finally:
            story.frame = real
        self.assertEqual(self._export_state(), before)

    def test_a_failed_swap_puts_the_last_export_back(self):
        story.export(self.cfg, "rings")
        before, real = self._export_state(), Path.rename

        def failing(p, to):
            if p.name.endswith(".tmp"):
                raise OSError("the swap failed")
            return real(p, to)
        Path.rename = failing
        try:
            with self.assertRaisesRegex(OSError, "the swap failed"):
                story.export(self.cfg, "rings")
        finally:
            Path.rename = real
        self.assertEqual(self._export_state(), before, "a failed swap lost the last good export")
        story.export(self.cfg, "rings")
        self.assertEqual(self._export_state()[1], ["rings"])


@unittest.skipUnless(shutil.which("node"), "node runs the page script; it isn't installed")
class PageScript(unittest.TestCase):
    """static/crop.js itself, run in node on a stub page (tests/crop_page.js): what a person does while a save is in
    flight (review N1), and the page's half of H2 and of the Delete rule."""

    def _run(self, name):
        r = subprocess.run(["node", str(Path(__file__).with_name("crop_page.js")), str(cropper.STATIC / "crop.js"), name],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, f"ok {name}"), r.stderr)


for _name in ("story_save_then_switch", "story_save_and_stay", "story_edit_during_save", "gallery_edit_during_save",
              "no_story_mode_while_a_gallery_save_runs", "saves_reach_the_server_in_order", "half_turn", "quarter_turn",
              "story_reset_then_switch", "story_edit_during_reset", "gallery_reset", "save_and_next", "delete_key"):
    setattr(PageScript, f"test_{_name}", lambda self, name=_name: self._run(name))


class Config(unittest.TestCase):
    def test_bad_gallery_names_and_moves_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.json"
            p.write_text(json.dumps({"galleries": [{"name": "Bad Name"}]}))
            with self.assertRaises(ValueError):
                config_mod.load(p)
            p.write_text(json.dumps({"galleries": [{"name": "a", "moves_to": ["b"]}]}))
            with self.assertRaises(ValueError):
                config_mod.load(p)

    def test_demo_config_loads_and_is_the_default(self):
        cfg = config_mod.load(ROOT / "demo/heather/photocuration.toml")
        self.assertEqual(cfg.workspace, ROOT / "out")
        self.assertEqual(config_mod.find().resolve(), (ROOT / "demo/heather/photocuration.toml").resolve())
        self.assertEqual(cfg["notes"]["category_column"], "gallery")
        self.assertEqual(cfg.category_of("000f2600a7d5.jpg"), None)  # names carry no category: SOURCES.tsv does

    def test_tag_precedence_refuses_unknown_or_repeated_sources(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.json"
            for bad in (["human", "gut feeling"], ["claude", "claude"]):
                p.write_text(json.dumps({"tag_precedence": bad}))
                with self.assertRaises(ValueError):
                    config_mod.load(p)

    def test_unbuilt_lane_says_so(self):
        self.assertEqual(_delegate("no_such_module", []), 2)


class Clean(unittest.TestCase):
    """The engine was lifted from a client repo: its provenance lines may name it, and nothing else may come along."""

    TEXT = (".py", ".js", ".css", ".toml", ".json", ".md", ".tsv", ".txt")

    def test_client_named_only_in_provenance_and_the_demo_path(self):
        pat = re.compile(r"heather|rockstar|reilly", re.I)
        allowed = re.compile(r"heather-reilly/|demo/heather|\"heather\"")  # provenance lines; the demo's folder
        hits = []
        pkg = ROOT / "src" / "photocuration"
        mine = [*(pkg / "archive").rglob("*"), pkg / "__init__.py", pkg / "__main__.py", pkg / "config.py"]
        for p in mine:  # this lane's files; the plan's grep over all of src/ is the release gate
            if p.is_file() and p.suffix in self.TEXT:
                hits += [f"{p.relative_to(ROOT)}:{n}" for n, line in enumerate(p.read_text().splitlines(), 1)
                         if pat.search(line) and not allowed.search(line)]
        self.assertEqual(hits, [])

    def test_no_home_paths_anywhere_in_src_or_tests(self):
        pat = re.compile("/" + "Users/|~/" + "jhc")  # split, so this line doesn't match itself
        hits = []
        for top in ("src", "tests"):
            for p in (ROOT / top).rglob("*"):
                if p.is_file() and p.suffix in self.TEXT:
                    hits += [f"{p.relative_to(ROOT)}:{n}" for n, line in enumerate(p.read_text().splitlines(), 1)
                             if pat.search(line)]
        self.assertEqual(hits, [])

    def test_filename_outranks_claude_by_default(self):
        """The archive's lesson: Claude called platinum and white gold "silver"; the artist's file names had it right."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            save(photo(9, (300, 200)), t / "photos" / "ring-plat.jpg")
            (t / "pc.toml").write_text('workspace = "ws"\nsources = ["photos"]\n'
                                       'categories = [{ name = "ring", code = "R", match = "^ring-" },'
                                       ' { name = "brooch", code = "B" }]\n')
            cfg = config_mod.load(t / "pc.toml")
            ingest.ingest(cfg, quiet=True)
            sha = C.sha256(t / "photos" / "ring-plat.jpg")
            db = C.connect(cfg.catalog, cfg["tag_precedence"])
            db.execute("INSERT INTO tag VALUES (?, 'category', 'brooch', 'claude', 0)", (sha,))
            db.commit()
            self.assertEqual(C.effective(db)[sha]["category"], "ring")      # the file name wins
            db.close()
            db = C.connect(cfg.catalog, ["claude", "filename"])              # a config may rank the model first
            self.assertEqual(C.effective(db)[sha]["category"], "brooch")
            db.execute("INSERT INTO tag VALUES (?, 'category', 'ring', 'human', 0)", (sha,))
            db.commit()
            self.assertEqual(C.effective(db)[sha]["category"], "ring")      # and a person outranks both, always
            db.close()

if __name__ == "__main__":
    unittest.main()
