"""A book that is a web page with its pictures: the catalog row, the files it becomes,
and how the card's records show it."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path, PurePosixPath
from unittest import mock

from codexlibre import fetch
from codexlibre.__main__ import main
from codexlibre.catalog import CatalogError, Region, load_items
from codexlibre.fetch import Result
from codexlibre.pack import write_index, write_rights
from codexlibre.plan import render, size_report
from codexlibre.resolve import known_files, resolve
from tests.support import FakeListings, Route, serve, tmp_catalog

PAGE = b"<html><body><h1>Paper</h1><img src=\"images/a.jpg\"><img src=\"images/b.png\"></body></html>"
JPG = b"\xff\xd8\xff\xe0 a picture"
PNG = b"\x89PNG\r\n\x1a\n another picture"
DAY = date(2026, 12, 27)


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def row(base="https://example.org/1/55757-h/", **changes):
    r = {"id": "paper", "title": "The Art of Paper-Making", "section": "rebuild", "shelf": "Making and trades",
         "kind": "book", "tier": "core", "source": "https://www.gutenberg.org/ebooks/55757",
         "rights": "public domain in the USA", "checked": "2026-12-27",
         "url": base + "55757-h.htm", "file": "pg55757.html", "bytes": len(PAGE), "sha256": sha(PAGE),
         "pictures": {"base": base, "files": [
             {"file": "images/a.jpg", "bytes": len(JPG), "sha256": sha(JPG)},
             {"file": "images/b.png", "bytes": len(PNG), "sha256": sha(PNG)}]}}
    r.update(changes)
    return r


def pictures(**changes):
    p = json.loads(json.dumps(row()["pictures"]))
    p.update(changes)
    return p


def one_picture(**changes):
    f = {"file": "images/a.jpg", "bytes": len(JPG), "sha256": sha(JPG)}
    f.update(changes)
    return pictures(files=[f])


class CatalogPicturesTests(unittest.TestCase):
    def load(self, r):
        return load_items(tmp_catalog(self, items=[r]))

    def refused(self, r, word):
        with self.assertRaises(CatalogError) as e:
            self.load(r)
        self.assertIn(word, str(e.exception))

    def test_a_row_with_pictures_loads(self):
        item = self.load(row())[0]
        self.assertEqual(item.pictures_base, "https://example.org/1/55757-h/")
        self.assertEqual(item.pictures, (("images/a.jpg", len(JPG), sha(JPG)), ("images/b.png", len(PNG), sha(PNG))))

    def test_a_row_without_pictures_has_none(self):
        r = row()
        del r["pictures"]
        self.assertIsNone(self.load(r)[0].pictures)

    def test_the_page_must_be_pinned(self):
        r = row()
        del r["sha256"]
        r["unpinned"] = "no reason"
        self.refused(r, "sha256")

    def test_the_page_must_come_from_an_address_not_the_repository(self):
        r = row()
        del r["url"]
        r["path"] = "content/x.html"
        self.refused(r, "url")

    def test_the_page_must_sit_in_the_pictures_folder(self):
        self.refused(row(url="https://example.org/2/other.htm"), "base")

    def test_the_folder_address_must_be_https_and_end_with_a_slash(self):
        self.refused(row(pictures=pictures(base="https://example.org/1/55757-h")), "'/'")
        self.refused(row(base="ftp://example.org/1/"), "https")

    def test_a_picture_path_stays_inside_the_folder(self):
        for bad in ("../a.jpg", "/a.jpg", "images/../../a.jpg", "images\\a.jpg", ".hidden/a.jpg", "images//a.jpg", "images/a b.jpg", ""):
            self.refused(row(pictures=one_picture(file=bad)), "picture")

    def test_a_picture_must_be_a_picture_file(self):
        self.refused(row(pictures=one_picture(file="images/a.js")), "picture")

    def test_a_picture_needs_a_size_and_a_checksum(self):
        self.refused(row(pictures=one_picture(bytes=0)), "bytes")
        self.refused(row(pictures=one_picture(sha256="abc")), "sha256")

    def test_no_picture_is_listed_twice_and_none_takes_the_pages_name(self):
        twice = pictures()
        twice["files"].append(dict(twice["files"][0], file="images/A.JPG"))
        self.refused(row(pictures=twice), "twice")

    def test_an_empty_list_of_pictures_is_refused(self):
        self.refused(row(pictures=pictures(files=[])), "pictures")

    def test_an_unknown_key_in_pictures_is_refused(self):
        self.refused(row(pictures=pictures(extra=1)), "extra")


class ResolvePicturesTests(unittest.TestCase):
    def setUp(self):
        self.items = load_items(tmp_catalog(self, items=[row()]))

    def test_the_page_and_each_picture_become_files_in_the_books_own_folder(self):
        downs, skips = resolve(self.items, Region("none", "None", ()), Path("."), {}, FakeListings({}))
        self.assertEqual(skips, [])
        self.assertEqual([d.dest.as_posix() for d in downs], [
            "books/rebuild/making-and-trades/pg55757/pg55757.html",
            "books/rebuild/making-and-trades/pg55757/images/a.jpg",
            "books/rebuild/making-and-trades/pg55757/images/b.png"])
        page, a, b = downs
        self.assertIsNone(page.part_of)
        self.assertEqual((a.part_of, a.url, a.bytes, a.sha256),
                         ("paper", "https://example.org/1/55757-h/images/a.jpg", len(JPG), sha(JPG)))
        self.assertEqual((b.item_id, b.title, b.rights, b.section, b.shelf),
                         (page.item_id, page.title, page.rights, page.section, page.shelf))

    def test_the_catalogs_known_files_name_the_pictures_too(self):
        known = known_files(self.items, [])
        self.assertEqual(len(known), 3)
        self.assertEqual(known[2].dest.as_posix(), "books/rebuild/making-and-trades/pg55757/images/b.png")

    def test_two_pictured_books_on_one_shelf_get_two_folders(self):
        other = row(id="paper-two", title="Another")
        items = load_items(tmp_catalog(self, items=[row(), other]))
        downs, _ = resolve(items, Region("none", "None", ()), Path("."), {}, FakeListings({}))
        folders = {d.dest.parts[3] for d in downs}
        self.assertEqual(len(folders), 2)


class RecordsPicturesTests(unittest.TestCase):
    def setUp(self):
        self.card = Path(tempfile.mkdtemp(prefix="codexcard-"))
        self.addCleanup(shutil.rmtree, str(self.card), True)
        items = load_items(tmp_catalog(self, items=[row()]))
        self.downs, _ = resolve(items, Region("none", "None", ()), Path("."), {}, FakeListings({}))

    def put(self, *which):
        out = []
        for d, body in zip(self.downs, (PAGE, JPG, PNG)):
            if d in which:
                p = self.card.joinpath(*d.dest.parts)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(body)
                out.append(Result(d, "fetched", bytes=len(body)))
            else:
                out.append(Result(d, "skipped", reason="The server did not answer."))
        return out

    def test_pictures_add_bytes_to_the_plan_but_are_not_counted_as_items(self):
        r = size_report(self.downs, self.card, 10 ** 9)
        rebuild = [x for x in r.rows if x.section == "rebuild"][0]
        self.assertEqual((rebuild.items, rebuild.bytes), (1, len(PAGE) + len(JPG) + len(PNG)))
        self.assertRegex(render(r, "tiny", "r", []), r"(?m)^\s*total\s+1\s")

    def test_the_list_names_the_book_once_by_its_page(self):
        write_index(self.card, self.put(*self.downs), [], "tiny", "r", DAY)
        doc = json.loads((self.card / "codex" / "index.json").read_text())
        items = [i for s in doc["sections"] for sh in s["shelves"] for i in sh["items"]]
        self.assertEqual([(i["id"], i["file"]) for i in items],
                         [("paper", "books/rebuild/making-and-trades/pg55757/pg55757.html")])

    def test_the_rights_record_has_one_row_that_counts_the_pictures(self):
        text = write_rights(self.card, self.put(*self.downs), DAY, []).read_text()
        rows = [l for l in text.splitlines() if l.startswith("| books/")]
        self.assertEqual(len(rows), 1)
        self.assertIn("pg55757.html and 2 pictures", rows[0])
        self.assertIn("| pinned |", rows[0])
        self.assertIn("%d B" % (len(PAGE) + len(JPG) + len(PNG)), rows[0])

    def test_the_rights_record_says_when_pictures_are_missing(self):
        text = write_rights(self.card, self.put(self.downs[0], self.downs[1]), DAY, []).read_text()
        rows = [l for l in text.splitlines() if l.startswith("| books/")]
        self.assertEqual(len(rows), 1)
        self.assertIn("pg55757.html and 1 of 2 pictures", rows[0])


class BuildPicturesTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(fetch, "PAUSE", 0)
        patch.start()
        self.addCleanup(patch.stop)
        self.routes = {"/1/55757-h/55757-h.htm": Route(PAGE), "/1/55757-h/images/a.jpg": Route(JPG),
                       "/1/55757-h/images/b.png": Route(PNG)}
        self.base = serve(self, self.routes)
        self.card = Path(tempfile.mkdtemp(prefix="codexcard-"))
        self.addCleanup(shutil.rmtree, str(self.card), True)
        self.sources = {"kiwix_listing": self.base + "/zim/{dir}/", "maps_listing": self.base + "/maps/", "hosts": ["127.0.0.1"]}

    def build(self):
        cat = tmp_catalog(self, [row(base=self.base + "/1/55757-h/")], {"tiny": {"name": "Tiny", "maps": []}},
                          {"r": {"name": "R", "internal_gb": 1, "card_max_gb": 1, "apps": ["koreader"]}}, self.sources)
        out = io.StringIO()
        code = main(["build", "--region", "tiny", "--reader", "r", "--to", str(self.card), "--yes"],
                    stdin=io.StringIO(""), stdout=out, listings=FakeListings({}), catalog_root=cat, today=DAY)
        return code, out.getvalue()

    def test_a_build_puts_the_page_and_its_pictures_on_the_card(self):
        code, said = self.build()
        self.assertEqual(code, 0, said)
        folder = self.card / "books" / "rebuild" / "making-and-trades" / "pg55757"
        self.assertEqual((folder / "pg55757.html").read_bytes(), PAGE)
        self.assertEqual((folder / "images" / "a.jpg").read_bytes(), JPG)
        self.assertEqual((folder / "images" / "b.png").read_bytes(), PNG)
        self.assertIn("The card is built.", said)
        self.assertNotIn("not put there by this build", said)

    def test_a_picture_that_cannot_be_fetched_is_one_line_about_the_book(self):
        self.routes["/1/55757-h/images/a.jpg"] = Route(b"", status=404)
        self.routes["/1/55757-h/images/b.png"] = Route(b"", status=404)
        code, said = self.build()
        self.assertEqual(code, 0, said)
        lines = [l for l in said.splitlines() if l.startswith("  skipped, ")]
        self.assertEqual(len(lines), 1, said)
        self.assertIn("The Art of Paper-Making: 2 of its 2 pictures are not on the card.", lines[0])
        start = (self.card / "START-HERE.txt").read_text()
        self.assertEqual(start.count("2 of its 2 pictures are not on the card."), 1)

    def test_a_picture_with_the_wrong_content_is_not_kept(self):
        self.routes["/1/55757-h/images/a.jpg"] = Route(b"x" * len(JPG))
        code, said = self.build()
        self.assertFalse((self.card / "books" / "rebuild" / "making-and-trades" / "pg55757" / "images" / "a.jpg").exists())
        self.assertIn("1 of its 2 pictures are not on the card.", said)


if __name__ == "__main__":
    unittest.main()
