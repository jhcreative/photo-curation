"""The demo sets' promises: every image is listed with its role, none is of a forbidden kind, none carries metadata,
and the eval photos are exactly the labelled set.

    python3 -m pytest tests/        (or: python3 -m unittest discover tests)
"""
import csv
import re
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
HEATHER = ROOT / "demo" / "heather"
COMMONS = ROOT / "demo" / "commons"
LABELS = ROOT / "evals" / "jewelry" / "labels.tsv"
COLS = ["file", "id", "role", "gallery", "category", "label", "original", "width", "height"]
ROLES = {"eval", "old-vs-original", "upscale-before", "upscale-after"}
FORBIDDEN = {"W", "H", "S"}  # worn (customers' hands), in hand, the maker at the bench: never in this repo
GPS_IFD = 0x8825
IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff")


def tsv(p: Path) -> list[dict]:
    with open(p, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def images(top: Path) -> list[Path]:
    return sorted(p for p in top.rglob("*") if p.suffix.lower() in IMAGES)


def assert_clean(test: unittest.TestCase, p: Path) -> None:
    with Image.open(p) as im:
        exif = im.getexif()
        test.assertFalse(exif.get_ifd(GPS_IFD), f"{p.name}: GPS EXIF")
        test.assertEqual(len(exif), 0, f"{p.name}: EXIF present")
        for k in ("exif", "xmp", "XML:com.adobe.xmp", "icc_profile", "photoshop", "comment"):
            test.assertNotIn(k, im.info, f"{p.name}: {k} present")
    raw = p.read_bytes()
    test.assertNotIn(b"http://ns.adobe.com/xap/", raw, f"{p.name}: an XMP packet")
    test.assertNotIn(b"Exif\x00\x00", raw, f"{p.name}: an EXIF block, even an empty one")


class Heather(unittest.TestCase):
    rows = tsv(HEATHER / "SOURCES.tsv")

    def test_columns(self):
        with open(HEATHER / "SOURCES.tsv") as f:
            self.assertEqual(f.readline().rstrip("\n").split("\t"), COLS)

    def test_every_image_is_listed_and_every_listed_file_exists(self):
        on_disk = {str(p.relative_to(HEATHER)) for p in images(HEATHER)}
        self.assertEqual(on_disk, {r["file"] for r in self.rows})

    def test_roles_and_no_forbidden_category(self):
        for r in self.rows:
            self.assertIn(r["role"], ROLES, r["file"])
            self.assertNotIn(r["category"], FORBIDDEN, r["file"])
            self.assertRegex(r["id"], r"^[0-9a-f]{12}$")

    def test_no_exif_gps_xmp_or_icc(self):
        for p in images(HEATHER):
            assert_clean(self, p)

    def test_old_versions_point_at_an_original_that_is_larger(self):
        by_file = {r["file"]: r for r in self.rows}
        olds = [r for r in self.rows if r["role"] == "old-vs-original" and r["original"]]
        self.assertTrue(20 <= len(olds) + len({r["original"] for r in olds}) <= 60)
        for r in olds:
            o = by_file[r["original"]]
            self.assertEqual((o["role"], o["original"]), ("old-vs-original", ""), r["file"])
            with Image.open(HEATHER / r["file"]) as a, Image.open(HEATHER / o["file"]) as b:
                self.assertLess(max(a.size), max(b.size), r["file"])

    def test_upscale_pairs(self):
        before = {r["file"] for r in self.rows if r["role"] == "upscale-before"}
        after = [r for r in self.rows if r["role"] == "upscale-after"]
        self.assertTrue(6 <= len(after) <= 12)
        self.assertEqual({r["original"] for r in after}, before)

    def test_eval_photos_are_exactly_the_labelled_set(self):
        gold = {r["id"]: r for r in tsv(LABELS)}
        ev = {r["id"]: r for r in self.rows if r["role"] == "eval"}
        self.assertEqual(set(ev), set(gold))
        for i, r in ev.items():
            self.assertEqual(r["file"], f"eval/{i}.jpg")
            self.assertEqual((r["gallery"], r["category"], r["label"]),
                             (gold[i]["gallery"], gold[i]["category"], gold[i]["label"]), i)
            self.assertTrue(int(r["width"]) > 0 and int(r["height"]) > 0, i)
            with Image.open(HEATHER / r["file"]) as im:
                self.assertLessEqual(max(im.size), 1024, i)  # what the model saw

    def test_size_of_the_set(self):
        total = sum(p.stat().st_size for p in HEATHER.rglob("*") if p.is_file())
        self.assertLess(total, 120 * 1024 * 1024)

    def test_no_private_paths_or_names_in_sources(self):
        text = (HEATHER / "SOURCES.tsv").read_text()
        self.assertFalse(re.search("/" + "Users/|~/" + "jhc|originals/|library/", text))


@unittest.skipUnless((COMMONS / "SOURCES.tsv").exists(), "no Commons set")
class Commons(unittest.TestCase):
    rows = tsv(COMMONS / "SOURCES.tsv") if (COMMONS / "SOURCES.tsv").exists() else []

    def test_every_image_is_pd_or_cc0_and_credited(self):
        self.assertTrue(self.rows)
        for r in self.rows:
            self.assertIn(r["licence"], ("PD", "CC0"), r["file"])
            self.assertTrue(r["commons_url"].startswith("https://commons.wikimedia.org/"), r["file"])
            self.assertTrue(r["plant"] and r["credit"], r["file"])

    def test_every_image_is_listed(self):
        self.assertEqual({p.name for p in images(COMMONS)}, {r["file"] for r in self.rows})

    def test_no_exif_gps_xmp_or_icc(self):
        for p in images(COMMONS):
            assert_clean(self, p)


if __name__ == "__main__":
    unittest.main()
