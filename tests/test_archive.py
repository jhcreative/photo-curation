"""The archive engine on small synthetic photos: every step, and the promises each makes.

    python3 -m pytest tests/        (or: python3 -m unittest discover tests)
"""
import csv
import http.client
import io
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from photocuration import config as config_mod  # noqa: E402
from photocuration.__main__ import _delegate  # noqa: E402
from photocuration.archive import catalog as C  # noqa: E402
from photocuration.archive import cropper, dedupe, galleries, ingest, quality, review, sheets  # noqa: E402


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
            self.assertEqual(post("application/json"), 200)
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
