from __future__ import annotations

import errno
import hashlib
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path, PurePosixPath
from unittest import mock

from codexlibre.catalog import SECTIONS, Place, Reader
from codexlibre.fetch import Result
from codexlibre.pack import (OURS, clean_title, kept_files, missing_parts, unrecorded, write_index, write_rights,
                             write_start_here, write_whole)
from codexlibre.resolve import Download, Skip

DAY = date(2026, 12, 23)
READER = Reader(id="p", name="Test reader", internal_gb=128, card_max_gb=2048, apps=("koreader", "kiwix", "organicmaps"))
PLACE = Place(name="Example landmark", lat=45.5, lon=-122.6, zoom=12)
SHA = "a" * 64


def make(card, dest, section, shelf, opens_in, item_id=None, title=None, sha256=None, status="fetched",
         source="https://example.org/s", rights="Public domain.", requires=None):
    path = Path(card).joinpath(*PurePosixPath(dest).parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 2048)
    d = Download(item_id=item_id or PurePosixPath(dest).stem, title=title or PurePosixPath(dest).stem, section=section,
                 shelf=shelf, dest=PurePosixPath(dest), opens_in=opens_in, source=source, rights=rights,
                 url="https://example.org/f", bytes=2048, sha256=sha256, requires=requires)
    return Result(download=d, status=status, bytes=2048)


class PackTests(unittest.TestCase):
    def tmp(self):
        path = tempfile.mkdtemp(prefix="codexlibre-card-")
        self.addCleanup(shutil.rmtree, path, True)
        return Path(path)

    def build_card(self):
        card = self.tmp()
        results = [
            make(card, "books/stay-alive/knots-and-rope/verrill-knots.epub", "stay-alive", "Knots and rope", "koreader",
                 item_id="verrill-knots", title="Knots, Splices and Rope Work", sha256=SHA),
            make(card, "kiwix/wikipedia_en_2026-01.zim", "look-up", "Encyclopedias", "kiwix",
                 item_id="wiki", title="Wikipedia"),
            make(card, "maps/Test_Map.mwm", "maps", "test-small", "organicmaps", item_id="map-Test_Map",
                 title="Test_Map", source="https://organicmaps.app/", rights="The map data comes from OpenStreetMap and needs attribution."),
        ]
        skipped = Download(item_id="skipped-item", title="Skipped item", section="hunt", shelf="Traps",
                           dest=PurePosixPath("books/hunt/traps/s.epub"), opens_in="koreader",
                           source="https://example.org/", rights="r", url="https://example.org/s.epub")
        results.append(Result(download=skipped, status="skipped", reason="the server said 403"))
        return card, results

    def items_of(self, idx):
        return [i for s in idx["sections"] for shelf in s["shelves"] for i in shelf["items"]]

    def test_every_file_has_a_rights_line(self):
        card, results = self.build_card()
        text = write_rights(card, results, DAY, strays=[]).read_text()
        for r in results:
            if r.status != "skipped":
                for part in (r.download.dest.as_posix(), r.download.source, r.download.rights, "2026-12-23"):
                    self.assertIn(part, text)
        self.assertIn("| On card as of |", text)
        self.assertNotIn("Checked on", text)
        self.assertIn('"not pinned" means the catalog holds no checksum', text)
        self.assertIn("not pinned", text)                  # the map file has no checksum, and the record says so
        self.assertIn("| pinned |", text)
        self.assertNotIn("traps/s.epub", text)                   # a skipped item has no row

    def test_the_header_claims_only_what_was_checked(self):
        card, results = self.build_card()
        text = write_rights(card, results, DAY, strays=[]).read_text()
        self.assertNotIn("The files are byte for byte what the source sent", text)   # untrue for a file with no checksum
        self.assertIn("A file marked \"pinned\" matches the checksum the catalog holds for it.", text)
        self.assertIn("A file marked \"not pinned\" was compared with nothing.", text)
        self.assertIn("The build rewrote no file.", text)

    def test_index_carries_app_and_target(self):
        card, results = self.build_card()
        idx = json.loads(write_index(card, results, [PLACE], "t", "p", DAY).read_text())
        self.assertEqual((idx["format"], [s["id"] for s in idx["sections"]]), (1, [s for s, _ in SECTIONS]))
        items = self.items_of(idx)
        for i in items:
            self.assertIn(i["opens_in"], ("koreader", "kiwix", "organicmaps"))
            self.assertNotIn("link", i)
            self.assertLessEqual(("file" in i) + ("place" in i), 1)
            if "file" in i:
                self.assertTrue((card / i["file"]).is_file())
                self.assertNotIn("..", i["file"])
                self.assertFalse(i["file"].startswith("/"))
            if "place" in i:
                self.assertEqual(set(i["place"]), {"lat", "lon", "zoom"})
        ids = [i["id"] for i in items]
        self.assertNotIn("skipped-item", ids)
        self.assertIn("map-app", ids)
        self.assertNotIn("map-Test_Map", ids)              # map files are on the card, not index items

    def test_index_depth(self):
        card, results = self.build_card()
        idx = json.loads(write_index(card, results, [PLACE], "t", "p", DAY).read_text())
        self.assertTrue(all(set(shelf) == {"title", "items"} and all("items" not in i and "shelves" not in i for i in shelf["items"])
                            for s in idx["sections"] for shelf in s["shelves"]))

    def test_start_here_lists_installs_skips_and_missing(self):
        card, results = self.build_card()
        text = write_start_here(card, READER, results, [Skip("x", "Big Archive", "the server said 403")],
                                missing=["Hunt: nothing on this card", "the home-screen app"],
                                strays=["kiwix/old_2026-01.zim"], places=True).read_text()
        for words in ("Kiwix", "KOReader", "Organic Maps", "Big Archive", "the server said 403", "RIGHTS.md",
                      "This card is missing", "the home-screen app", "kiwix/old_2026-01.zim", "exFAT", "coordinates",
                      "books/stay-alive"):
            self.assertIn(words, text)

    def test_start_here_names_only_apps_the_card_needs(self):
        card = self.tmp()
        results = [make(card, "books/stay-alive/knots/k.epub", "stay-alive", "Knots", "koreader", sha256=SHA)]
        text = write_start_here(card, READER, results, [], missing=[], strays=[], places=False).read_text()
        self.assertIn("KOReader", text)
        self.assertNotIn("Kiwix", text)
        self.assertNotIn("Organic Maps", text)
        self.assertNotIn("coordinates", text)
        self.assertNotIn("This card is missing", text)

    def test_our_files_are_written_whole(self):
        card, results = self.build_card()
        args = (card, results, [PLACE], "t", "p", DAY)
        before = write_index(*args).read_text()
        with mock.patch("codexlibre.pack.os.replace", side_effect=OSError(errno.EIO, "gone")):
            with self.assertRaises(OSError) as ctx:
                write_index(*args)
        self.assertEqual(ctx.exception.errno, errno.EIO)                      # raised as it came
        self.assertEqual((card / "codex/index.json").read_text(), before)     # the old list is still whole
        self.assertEqual([p.name for p in (card / "codex").iterdir()], ["index.json"])

    def test_unrecorded_files_are_reported(self):
        card, results = self.build_card()
        (card / "kiwix/old_2026-01.zim").write_bytes(b"x")
        (card / "books/half.epub.part").write_bytes(b"x")
        strays = unrecorded(card, results)
        self.assertEqual(strays, ["books/half.epub.part", "kiwix/old_2026-01.zim"])
        self.assertIn("kiwix/old_2026-01.zim", write_rights(card, results, DAY, strays=strays).read_text())

    def test_titles_are_safe_in_the_rights_table(self):
        self.assertEqual(clean_title("A | B\x07\nC"), "A \\| B C")

    def test_a_backslash_before_a_pipe_cannot_end_a_cell(self):
        self.assertEqual(clean_title("a\\|b"), "a\\\\\\|b")       # \ then \| : the pipe stays escaped

    def test_this_builds_own_parts_and_dotfiles_are_not_strays(self):
        card, results = self.build_card()
        traps = card / "books/hunt/traps"
        traps.mkdir(parents=True)
        for name in ("s.epub.part", "s.epub.part.tag", "._s.epub", ".DS_Store"):     # s.epub is the skipped item
            (traps / name).write_bytes(b"x")
        (card / "maps/.fseventsd").mkdir()
        (card / "maps/.fseventsd/log").write_bytes(b"x")
        (card / "books/other.epub.part").write_bytes(b"x")                           # no download of this build
        self.assertEqual(unrecorded(card, results), ["books/other.epub.part"])

    def test_a_stray_name_that_is_not_utf8_is_written_with_replacement_characters(self):
        card = self.tmp()
        text = write_rights(card, [], DAY, strays=["books/bad\udcff.epub"]).read_text(encoding="utf-8")
        self.assertIn("books/bad\ufffd.epub", text)
        write_whole(card / "x.txt", "lone \ud800 surrogate")
        self.assertEqual((card / "x.txt").read_text(encoding="utf-8"), "lone \ufffd surrogate")
        (card / "books").mkdir()
        with mock.patch("codexlibre.pack.os.walk", return_value=[(str(card / "books"), [], ["bad\udcff.epub"])]):
            self.assertEqual(unrecorded(card, []), ["books/bad\ufffd.epub"])

    def test_a_licence_page_that_is_not_on_the_card_is_named_under_the_table(self):
        card = self.tmp()
        books = [make(card, "books/stay-alive/medical/%s.epub" % n, "stay-alive", "Medical", "koreader", item_id=n,
                      sha256=SHA, requires="lic") for n in ("one", "two")]
        pages = {"lic": "https://example.org/licences", "one": "https://example.org/s"}
        text = write_rights(card, books, DAY, strays=[], pages=pages).read_text()
        self.assertIn("\n\nThe licence page that 2 rows above point to is not on this card. "
                      "Its address is https://example.org/licences.\n", text)
        lic = make(card, "books/look-up/rights/lic.txt", "look-up", "Rights", "koreader", item_id="lic", sha256=SHA)
        self.assertNotIn("not on this card", write_rights(card, books + [lic], DAY, strays=[], pages=pages).read_text())

    def test_kept_files_are_whole_catalog_files_that_no_result_names(self):
        card = self.tmp()
        good, bad = b"PK good book", b"PK bad  book"
        def known(name, body, sha=None, size=None):
            path = card / "books" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if body is not None:
                path.write_bytes(body)
            return Download(item_id=name, title=name, section="hunt", shelf="S", dest=PurePosixPath("books/" + name),
                            opens_in="koreader", source="https://example.org/" + name, rights="Free.",
                            url="https://example.org/f", bytes=size, sha256=sha)
        cat = [known("pinned.epub", good, hashlib.sha256(good).hexdigest(), len(good)),
               known("wrong.epub", bad, hashlib.sha256(good).hexdigest(), len(good)),     # right size, wrong file
               known("loose.epub", good + b" grown", None, 3),                            # unpinned: any size
               known("page.epub", b"<html>sign in</html>", None, 20),
               known("gone.epub", None, None, 5),
               known("fetched.epub", good, None, len(good))]
        results = [Result(cat[5], "fetched", bytes=len(good))]
        kept = kept_files(card, cat, results)
        self.assertEqual([(r.download.item_id, r.status, r.bytes) for r in kept],
                         [("pinned.epub", "kept", len(good)), ("loose.epub", "kept", len(good) + 6)])
        self.assertEqual(unrecorded(card, results + kept), ["books/page.epub", "books/wrong.epub"])
        text = write_rights(card, results + kept, DAY, strays=[]).read_text()
        self.assertIn("| books/loose.epub | loose.epub | https://example.org/loose.epub | Free. | 2026-12-23 |", text)

    def test_hostile_text_is_safe_in_all_three_files(self):
        card = self.tmp()
        nasty = "A | B\x07\nC"
        results = [make(card, "books/stay-alive/knots/k.epub", "stay-alive", nasty, "koreader", item_id="k", title=nasty,
                        source="https://example.org/a|b\nc", rights="Free.\x00 Use | share.", sha256=SHA)]
        rights = write_rights(card, results, DAY, strays=["books/odd\nname.epub"]).read_text()
        rows = [l for l in rights.splitlines() if l.startswith("| ") and "k.epub" in l]
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0].replace("\\|", "").split("|")), 9)       # seven cells, still one row
        self.assertNotIn("\x07", rights)
        self.assertNotIn("\x00", rights)
        self.assertNotIn("odd\nname", rights)
        start = write_start_here(card, READER, results, [Skip("s", nasty, "no\x07 way\nat all")], missing=[], strays=["books/odd\nname.epub"],
                                 places=False).read_text()
        self.assertNotIn("\x07", start)
        self.assertIn("- A | B C: no way at all", start)
        self.assertNotIn("odd\nname", start)
        raw = write_index(card, results, [], "t", "p", DAY).read_text()
        shelf = json.loads(raw)["sections"][0]["shelves"][0]
        self.assertEqual((shelf["title"], shelf["items"][0]["title"]), (nasty, nasty))   # plain JSON strings, intact
        self.assertNotIn("\x07", raw)                                                    # json.dumps escaped it

    def test_a_map_name_with_a_space_is_listed_and_found(self):
        card = self.tmp()
        results = [make(card, "maps/US_New Mexico_North.mwm", "maps", "test-small", "organicmaps", item_id="map-US_New Mexico_North",
                        title="US_New Mexico_North")]
        rights = write_rights(card, results, DAY, strays=[]).read_text()
        self.assertIn("| maps/US_New Mexico_North.mwm | US_New Mexico_North |", rights)
        self.assertEqual(unrecorded(card, results), [])
        idx = json.loads(write_index(card, results, [], "t", "p", DAY).read_text())
        self.assertIn("map-app", [i["id"] for i in self.items_of(idx)])

    def test_places_live_only_in_the_index(self):
        card, results = self.build_card()
        rights = write_rights(card, results, DAY, strays=[]).read_text()
        start = write_start_here(card, READER, results, [], missing=[], strays=[], places=True).read_text()
        raw = write_index(card, results, [PLACE], "t", "p", DAY).read_text()
        for number in ("45.5", "122.6"):
            self.assertIn(number, raw)
            self.assertNotIn(number, rights)
            self.assertNotIn(number, start)
        self.assertNotIn("Example landmark", rights)
        place = [i for i in self.items_of(json.loads(raw)) if "place" in i][0]
        self.assertEqual(place["place"], {"lat": 45.5, "lon": -122.6, "zoom": 12})

    def test_no_map_files_means_no_map_app_and_no_places(self):
        card = self.tmp()
        results = [make(card, "books/stay-alive/knots/k.epub", "stay-alive", "Knots", "koreader", sha256=SHA)]
        ids = [i["id"] for i in self.items_of(json.loads(write_index(card, results, [PLACE], "t", "p", DAY).read_text()))]
        self.assertEqual(ids, ["k"])

    def test_building_twice_writes_the_same_bytes(self):
        card, results = self.build_card()

        def build():
            write_rights(card, results, DAY, strays=[])
            write_start_here(card, READER, results, [], missing=missing_parts(results), strays=[], places=True)
            write_index(card, results, [PLACE], "t", "p", DAY)
            return [(card / name).read_bytes() for name in OURS]

        first = build()
        self.assertEqual(build(), first)
        self.assertTrue(all(b.endswith(b"\n") for b in first))

    def test_missing_parts_names_empty_sections_then_the_app_and_the_archive(self):
        card, results = self.build_card()
        self.assertEqual(missing_parts(results), ["Hunt: nothing on this card", "Forage: nothing on this card",
                                                  "Rebuild: nothing on this card", "the home-screen app", "the index archive"])

    def test_the_three_files_are_ours_in_this_order(self):
        self.assertEqual(OURS, ("RIGHTS.md", "START-HERE.txt", "codex/index.json"))


if __name__ == "__main__":
    unittest.main()
