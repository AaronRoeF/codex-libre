from __future__ import annotations

import hashlib
import json
import re
import unittest
from urllib.parse import urlsplit

from codexlibre.catalog import SECTIONS, load_items, load_places, load_reader, load_region
from tests.support import ROOT

CAT = ROOT / "catalog"


def sha256_of(path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class CatalogDataTests(unittest.TestCase):
    def test_shipped_catalog_loads(self):
        items = load_items(CAT)
        self.assertEqual({i.section for i in items}, {s for s, _ in SECTIONS} - {"maps"})
        maps = load_region(CAT, "west-coast-north-america").maps
        self.assertEqual(len(maps), 48)
        self.assertEqual(len(maps), len(set(maps)))
        self.assertEqual(load_reader(CAT, "boox-palma-3").internal_gb, 128)
        self.assertEqual(len(load_region(CAT, "test-small").maps), 1)
        # Kiwix's robots file closes its host to automated readers, so no archive ships.
        self.assertEqual([i.id for i in items if i.kind == "archive"], [])

    def test_catalog_sources_and_rights_are_in_library_md(self):
        library = (ROOT / "LIBRARY.md").read_text()
        self.assertEqual([i.id for i in load_items(CAT) if i.source not in library or i.rights not in library], [])

    def test_every_library_work_is_in_catalog_or_linked_only(self):
        text = (ROOT / "LIBRARY.md").read_text()
        shelves = text[text.index("## Stay alive"):text.index("## Maps")]
        links = set(re.findall(r"\]\((https://[^)\s]+)\)", shelves))
        entries = json.loads((CAT / "linked-only.json").read_text())["links"]
        for e in entries:
            self.assertTrue(e.get("why", "").strip(), "linked-only entry without a reason: %s" % e.get("url"))
        linked_only = {e["url"] for e in entries}
        self.assertEqual(sorted(links - {i.source for i in load_items(CAT)} - linked_only), [])

    def test_no_place_ships_in_the_repo(self):
        self.assertEqual([p.name for p in CAT.glob("**/places*.json")], ["places.example.json"])
        self.assertEqual(len(load_places(CAT / "places.example.json")), 1)
        for p in CAT.rglob("*.json"):
            if p.name != "places.example.json":
                self.assertNotRegex(p.read_text(), r'"(lat|lon|latitude|longitude)"', p.name)

    def test_every_host_is_on_the_hosts_page(self):
        sources = json.loads((CAT / "sources.json").read_text())
        page = (CAT / "SOURCES.md").read_text()
        used = {urlsplit(i.url).hostname for i in load_items(CAT) if i.url} | \
               {urlsplit(v).hostname for k, v in sources.items() if k != "hosts"}
        self.assertEqual(used - set(sources["hosts"]), set())
        for host in sources["hosts"]:
            self.assertIn(host, page)

    def test_licence_is_non_commercial(self):
        self.assertIn("NonCommercial", (ROOT / "LICENSE").read_text())
        self.assertIn("PolyForm Noncommercial License 1.0.0", (ROOT / "LICENSE-CODE").read_text())

    def test_copied_work_is_on_disk_and_matches(self):
        copied = [i for i in load_items(CAT) if i.path]
        self.assertTrue(copied)
        for i in copied:
            on_disk = ROOT / i.path
            self.assertTrue(on_disk.is_file(), "%s: %s is not on disk" % (i.id, i.path))
            self.assertEqual(sha256_of(on_disk), i.sha256, i.id)
            self.assertEqual(on_disk.stat().st_size, i.bytes, i.id)

    def test_a_source_that_refused_is_linked_only(self):
        # The Forest Service host answered 403 to our client, so its book is a link, never a catalog row.
        refused = "https://www.fs.usda.gov/rm/pubs_series/rmrs/gtr/rmrs_gtr118.pdf"
        self.assertEqual([i.id for i in load_items(CAT) if urlsplit(i.url or "").hostname == "www.fs.usda.gov"], [])
        why = {e["url"]: e["why"] for e in json.loads((CAT / "linked-only.json").read_text())["links"]}
        self.assertIn("refused automated reads on 2026-12-25", why[refused])

    def test_the_collection_is_135_books_and_a_licence_page_at_one_commit(self):
        rows = [i for i in load_items(CAT) if i.id.startswith("shtf-")]
        books = [i for i in rows if i.file != "SHTF-CONTENT-LICENSES.txt"]
        self.assertEqual(len(books), 135)
        self.assertEqual(len(rows), 136)
        commits = {re.search(r"/SHTF/([0-9a-f]{40})/", i.url).group(1) for i in rows}
        self.assertEqual(len(commits), 1)
        self.assertEqual({i.rights for i in books}, {"The terms are each book's own; the collection's licence page sets them out by publisher, and a copy of that page is on the card."})
        # A row is pinned, or says plainly that its checksum is still to be taken.
        self.assertTrue(next(i for i in rows if i.file == "SHTF-CONTENT-LICENSES.txt").sha256)
        for i in rows:
            self.assertTrue(i.sha256 or i.unpinned.startswith("not yet pinned"), i.id)
        self.assertIn(next(iter(commits)), (CAT / "SOURCES.md").read_text())

    def test_each_rope_book_is_on_the_knots_shelf_once(self):
        # Three of the five came twice, once from the collection and once from Project Gutenberg.
        # The collection's copies are kept: they carry checksums, and they have the drawings.
        knots = sorted(i.id for i in load_items(CAT) if i.shelf == "Knots and rope")
        self.assertEqual(knots, ["pg-aldridge-knots", "pg-hasluck-knotting-splicing", "shtf-knots-bends-splices-jutsum",
                                 "shtf-knots-splices-rope-work-verrill", "shtf-use-of-ropes-and-tackle"])
        self.assertTrue(all(i.sha256 for i in load_items(CAT) if i.id in knots and i.id.startswith("shtf-")))

    def test_the_sketch_shows_the_catalogs_shelves_and_titles(self):
        from tools.sketch_titles import SKETCH, books, in_sketch
        self.assertEqual(in_sketch(SKETCH.read_text(encoding="utf-8")), books(CAT),
                         "run: python3 tools/sketch_titles.py")

    def test_every_collection_book_requires_the_licence_page(self):
        rows = [i for i in load_items(CAT) if i.id.startswith("shtf-")]
        self.assertEqual({i.requires for i in rows if i.id != "shtf-content-licenses"}, {"shtf-content-licenses"})
        self.assertIsNone(next(i for i in rows if i.id == "shtf-content-licenses").requires)


if __name__ == "__main__":
    unittest.main()
