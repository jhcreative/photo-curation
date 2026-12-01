"""The demo set's promises: every image is public domain or CC0 with its source named, and no image carries metadata.

    python3 -m pytest tests/        (or: python3 -m unittest discover tests)
"""
import csv
import unittest
from pathlib import Path

from PIL import Image

DEMO = Path(__file__).resolve().parents[1] / "demo"
COLS = ["file", "title", "museum", "object_url", "image_url", "licence", "derived_from", "derivation"]
DERIVATIONS = {"", "alternate view", "exact copy", "re-encoded copy", "blurred copy"}
GPS_IFD = 0x8825


def rows():
    with open(DEMO / "SOURCES.tsv", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class Sources(unittest.TestCase):
    def test_columns(self):
        with open(DEMO / "SOURCES.tsv") as f:
            self.assertEqual(f.readline().rstrip("\n").split("\t"), COLS)

    def test_every_row_is_pd_or_cc0(self):
        bad = [r["file"] for r in rows() if r["licence"] not in ("PD", "CC0")]
        self.assertEqual(bad, [])

    def test_every_row_names_its_source(self):
        for r in rows():
            self.assertTrue(r["title"] and r["museum"], r["file"])
            self.assertTrue(r["object_url"].startswith("https://"), r["file"])
            if r["derivation"] in ("", "alternate view"):  # downloaded, so its image URL is on record
                self.assertTrue(r["image_url"].startswith("https://"), r["file"])

    def test_derived_files_are_marked_and_point_at_an_original(self):
        files = {r["file"]: r for r in rows()}
        for r in rows():
            self.assertIn(r["derivation"], DERIVATIONS, r["file"])
            if r["derivation"]:
                self.assertIn(r["derived_from"], files, r["file"])
                self.assertEqual(files[r["derived_from"]]["derivation"], "", r["file"])

    def test_the_mess_is_there(self):
        kinds = [r["derivation"] for r in rows()]
        for k in ("exact copy", "re-encoded copy", "blurred copy", "alternate view"):
            self.assertGreaterEqual(kinds.count(k), 3, k)

    def test_listed_files_and_images_on_disk_match(self):
        on_disk = {p.name for p in (DEMO / "images").iterdir() if not p.name.startswith(".")}
        self.assertEqual(on_disk, {r["file"] for r in rows()})

    def test_size_of_the_set(self):
        n = len(rows())
        self.assertTrue(150 <= n <= 300, n)
        total = sum(p.stat().st_size for p in (DEMO / "images").iterdir())
        self.assertLess(total, 150 * 1024 * 1024)


class Images(unittest.TestCase):
    def test_no_exif_no_gps_no_xmp(self):
        for p in sorted((DEMO / "images").glob("*")):
            with Image.open(p) as im:
                exif = im.getexif()
                self.assertFalse(exif.get_ifd(GPS_IFD), f"{p.name}: GPS EXIF")
                self.assertEqual(len(exif), 0, f"{p.name}: EXIF present")
                self.assertNotIn("xmp", im.info, f"{p.name}: XMP present")
                self.assertNotIn("exif", im.info, f"{p.name}: an EXIF block, even an empty one")

    def test_long_edge_at_most_1600(self):
        for p in (DEMO / "images").glob("*"):
            with Image.open(p) as im:
                self.assertLessEqual(max(im.size), 1600, p.name)


if __name__ == "__main__":
    unittest.main()
