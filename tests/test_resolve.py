from __future__ import annotations

import unittest
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from codexlibre.catalog import Item, Region, allowed_url, load_region
from codexlibre.resolve import (MAP_RIGHTS, MAP_SOURCE, ListingError, known_files, parse_kiwix_listing, parse_maps_folders,
                                parse_maps_listing, resolve, safe_name, slug, card_path)
from tests.support import ROOT, FakeListings, fixture

PARENT = "https://omaps.webfreak.org/maps/"
MAPS_URL = PARENT + "261222/"        # the newest dated folder in the recorded parent page
KIWIX_URL = "https://download.example.org/zim/example/"
SOURCES = {"kiwix_listing": "https://download.example.org/zim/{dir}/", "maps_listing": PARENT}
COMMON = dict(section="stay-alive", shelf="Knots and rope", tier="core",
              source="https://example.org/page", rights="Public domain.", checked="2026-12-25")
BOOK = Item(id="a-book", title="A Book", kind="book", url="https://example.org/a.epub",
            file="a.epub", bytes=1000, sha256="a" * 64, **COMMON)
ARCHIVE = Item(id="an-archive", title="An Archive", kind="archive", kiwix_dir="example",
               kiwix_name="example_en_all_nopic", **dict(COMMON, section="look-up", shelf="Encyclopedias"))
NO_MAPS = Region("none", "None", ())
PAGES = {PARENT: fixture("maps-parent-listing.html"), MAPS_URL: fixture("maps-folder-listing.html")}


def fixture_with(*names):
    """A folder listing in the recorded format that holds just these maps."""
    rows = "".join('<tr><td><a href="./%s.mwm">%s.mwm</a></td>        <td title="1234 B">1 KiB</td>  <td>2026-12-22 19:00</td></tr>\n'
                   % (quote(n), n) for n in names)
    return ("<html><body><table><tbody>\n" + rows + "</tbody></table></body></html>").encode()


def maps_pages(*names):
    return {PARENT: fixture("maps-parent-listing.html"), MAPS_URL: fixture_with(*names)}


class ResolveTests(unittest.TestCase):
    def test_archive_picks_newest_dated_file(self):
        html = b'<a href="w_en_med_nopic_2026-06.zim">x</a><a href="w_en_med_nopic_2026-10.zim">x</a><a href="w_en_med_2026-12.zim">x</a>' \
               b'<a href="../w_en_med_nopic_2027-01.zim">x</a>'
        self.assertEqual(parse_kiwix_listing(html, "w_en_med_nopic"), "w_en_med_nopic_2026-10.zim")
        self.assertIsNone(parse_kiwix_listing(html, "gone_archive"))

    def test_missing_map_is_a_skip_not_an_error(self):
        region = Region("r", "R", ("Real_Map", "No_Such_Map"))
        downs, skips = resolve([], region, ROOT, SOURCES, FakeListings(maps_pages("Real_Map")))
        self.assertEqual([d.dest.as_posix() for d in downs], ["maps/Real_Map.mwm"])
        self.assertEqual([(s.item_id, "not in the map listing" in s.reason) for s in skips], [("map-No_Such_Map", True)])

    def test_unreadable_listing_skips_items(self):
        downs, skips = resolve([ARCHIVE, BOOK], NO_MAPS, ROOT, SOURCES, FakeListings({}))
        self.assertEqual([d.item_id for d in downs], [BOOK.id])          # a book needs no listing
        self.assertEqual({s.item_id for s in skips}, {ARCHIVE.id})
        self.assertEqual(parse_maps_listing(b"<html>changed</html>"), {})   # a changed shape is empty, not a crash

    def test_names_are_safe_and_do_not_collide(self):
        taken = set()
        a = safe_name('What: is "this"?.epub', taken); b = safe_name("REPORT.pdf", taken); c = safe_name("report.pdf", taken)
        self.assertNotRegex(a, r'[:?*"<>|\\]'); self.assertFalse(safe_name("ends.", taken).endswith("."))
        self.assertNotEqual(b.lower(), c.lower()); self.assertLessEqual(len(safe_name("x" * 400 + ".epub", taken).encode()), 200)

    def test_path_that_leaves_the_card_is_refused(self):
        for bad in ("../../etc/passwd", "a/b.epub", "a\\b.epub", "..", "x\x00.epub", ""):
            with self.assertRaises(ValueError): safe_name(bad, set())
        for bad in ("../outside.epub", "/etc/passwd", "books/../../x"):
            with self.assertRaises(ValueError): card_path(Path("/card"), PurePosixPath(bad))
        self.assertEqual(card_path(Path("/card"), PurePosixPath("books/hunt/a.pdf")), Path("/card/books/hunt/a.pdf"))

    # Beyond the brief's six.

    def test_spaced_map_name_is_quoted_in_the_address_and_kept_on_the_card(self):
        name = "US_New Mexico_North"
        downs, skips = resolve([], Region("r", "R", (name,)), ROOT, SOURCES, FakeListings(maps_pages(name)))
        self.assertEqual(skips, [])
        self.assertIn("%20", downs[0].url)
        self.assertEqual(downs[0].url, MAPS_URL + "US_New%20Mexico_North.mwm")
        self.assertEqual(downs[0].dest.as_posix(), "maps/US_New Mexico_North.mwm")
        self.assertEqual(safe_name("US_New Mexico_North.mwm", set()), "US_New Mexico_North.mwm")
        self.assertTrue(allowed_url(downs[0].url))

    def test_recorded_listings_and_the_small_test_region(self):
        self.assertEqual(parse_maps_folders(PAGES[PARENT]), "261222")
        names = parse_maps_listing(PAGES[MAPS_URL])
        self.assertEqual(names["Tokelau"], 416279)                      # exact bytes from the title attribute
        self.assertIn("Canada_British Columbia_Central", names)                     # %20 in the address, a space in the name
        region = load_region(ROOT / "catalog", "test-small")
        downs, skips = resolve([], region, ROOT, SOURCES, FakeListings(PAGES))
        self.assertEqual(skips, [])
        self.assertEqual((downs[0].item_id, downs[0].section, downs[0].opens_in, downs[0].bytes),
                         ("map-Tokelau", "maps", "organicmaps", 416279))
        self.assertEqual(downs[0].url, MAPS_URL + "Tokelau.mwm")

    def test_maps_parent_cases(self):
        self.assertIsNone(parse_maps_folders(b"<html>changed</html>"))
        self.assertEqual(parse_maps_folders(b'<a href="./261220/">x</a><a href="261221/">x</a><a href="./26122/">x</a><a href="../9999999/">x</a>'), "261221")
        region = Region("r", "R", ("Real_Map", "Other"))
        for pages, words in (({}, "could not be read"),
                             ({PARENT: b"<html>changed</html>"}, "no dated folder"),
                             ({PARENT: PAGES[PARENT]}, "could not be read")):
            downs, skips = resolve([], region, ROOT, SOURCES, FakeListings(pages))
            self.assertEqual(downs, [])
            self.assertEqual([s.item_id for s in skips], ["map-Real_Map", "map-Other"])
            self.assertTrue(all(words in s.reason for s in skips), skips)

    def test_each_listing_is_read_once(self):
        fake = FakeListings(maps_pages("A", "B"))
        resolve([], Region("r", "R", ("A", "B")), ROOT, SOURCES, fake)
        self.assertEqual(fake.requested, [PARENT, MAPS_URL])

    def test_archive_resolves_from_the_hand_made_listing(self):
        fake = FakeListings({KIWIX_URL: fixture("kiwix-listing.html")},
                            sizes={KIWIX_URL + "example_en_all_nopic_2026-12.zim": 300000000})
        downs, skips = resolve([ARCHIVE], NO_MAPS, ROOT, SOURCES, fake)
        self.assertEqual(skips, [])
        d = downs[0]
        self.assertEqual((d.url, d.dest.as_posix(), d.opens_in, d.bytes, d.sha256),
                         (KIWIX_URL + "example_en_all_nopic_2026-12.zim", "kiwix/example_en_all_nopic_2026-12.zim",
                          "kiwix", 300000000, None))
        downs, skips = resolve([ARCHIVE], NO_MAPS, ROOT, SOURCES, FakeListings({KIWIX_URL: b"<html>changed</html>"}))
        self.assertEqual(downs, [])
        self.assertIn("No file named", skips[0].reason)

    def test_book_layout_and_local_file(self):
        local = Item(id="local-book", title="Local", kind="book", path="catalog/SOURCES.md", file="Local:Book?.md",
                     bytes=1, unpinned="a test file", **COMMON)
        downs, skips = resolve([BOOK, local], NO_MAPS, ROOT, SOURCES, FakeListings({}))
        self.assertEqual(skips, [])
        self.assertEqual(downs[0].dest.as_posix(), "books/stay-alive/knots-and-rope/a.epub")
        self.assertEqual((downs[0].url, downs[0].local, downs[0].sha256), (BOOK.url, None, "a" * 64))
        self.assertEqual(downs[1].dest.as_posix(), "books/stay-alive/knots-and-rope/Local_Book_.md")
        self.assertEqual((downs[1].url, downs[1].local, downs[1].sha256), (None, (ROOT / "catalog/SOURCES.md").resolve(), None))
        self.assertEqual(downs[1].bytes, (ROOT / "catalog/SOURCES.md").stat().st_size)   # size comes from disk, not the catalog
        self.assertEqual(slug("Knots and rope"), "knots-and-rope")

    def test_book_whose_local_file_is_missing_is_a_skip(self):
        gone = Item(id="gone-book", title="Gone", kind="book", path="catalog/no-such-file.pdf", file="gone.pdf",
                    bytes=1, unpinned="a test file", **COMMON)
        escape = Item(id="escape-book", title="Escape", kind="book", path="catalog/../../outside.pdf", file="e.pdf",
                      bytes=1, unpinned="a test file", **COMMON)
        downs, skips = resolve([gone, escape], NO_MAPS, ROOT, SOURCES, FakeListings({}))
        self.assertEqual(downs, [])
        self.assertEqual([s.item_id for s in skips], ["gone-book", "escape-book"])
        self.assertIn("is not in the repository", skips[0].reason)

    def test_address_that_is_not_allowed_is_a_skip(self):
        plain = Item(id="plain-http", title="Plain", kind="book", url="http://example.org/a.epub", file="a.epub",
                     bytes=1, sha256="b" * 64, **COMMON)
        bad_name = Item(id="bad-name", title="Bad", kind="book", url="https://example.org/a.epub", file="../a.epub",
                        bytes=1, sha256="b" * 64, **COMMON)
        downs, skips = resolve([plain, bad_name], NO_MAPS, ROOT, SOURCES, FakeListings({}))
        self.assertEqual(downs, [])
        self.assertEqual([s.item_id for s in skips], ["plain-http", "bad-name"])
        http_sources = dict(SOURCES, maps_listing="http://omaps.example.org/maps/")
        downs, skips = resolve([], Region("r", "R", ("A",)), ROOT, http_sources, FakeListings({}))
        self.assertEqual((downs, [s.item_id for s in skips]), ([], ["map-A"]))

    def test_listing_names_are_untrusted(self):
        # A name in the folder listing that is not one the region asked for is never used;
        # one that is asked for still passes through safe_name.
        evil = b'<a href="./..%2F..%2Fx.mwm">x</a></td><td title="1 B">' + fixture_with("Real_Map")
        downs, skips = resolve([], Region("r", "R", ("Real_Map",)), ROOT, SOURCES,
                               FakeListings({PARENT: PAGES[PARENT], MAPS_URL: evil}))
        self.assertEqual([d.dest.as_posix() for d in downs], ["maps/Real_Map.mwm"])
        self.assertEqual(safe_name("a  b .epub", set()), "a b.epub")
        self.assertEqual(safe_name("CON.txt", set()), "_CON.txt")

    def test_known_files_name_every_book_and_every_map_without_a_listing(self):
        extra = Item(id="extra-book", title="Extra", kind="book", url="https://example.org/e.pdf", file="e.pdf",
                     bytes=5, unpinned="a test file", requires="a-book", **dict(COMMON, tier="extra", section="hunt"))
        regions = [Region("one", "One", ("A", "B")), Region("two", "Two", ("B", "C"))]
        known = known_files([BOOK, ARCHIVE, extra], regions)
        self.assertEqual([d.dest.as_posix() for d in known],
                         ["books/stay-alive/knots-and-rope/a.epub", "books/hunt/knots-and-rope/e.pdf",
                          "maps/A.mwm", "maps/B.mwm", "maps/C.mwm"])      # an archive needs a listing, so it is left out
        self.assertEqual((known[0].sha256, known[1].requires, known[1].section), ("a" * 64, "a-book", "hunt"))
        self.assertEqual({(d.item_id, d.rights, d.source) for d in known[2:]},
                         {("map-%s" % m, MAP_RIGHTS, MAP_SOURCE) for m in "ABC"})

    def test_map_rights_and_source_are_the_library_pages_own_words(self):
        page = (ROOT / "LIBRARY.md").read_text(encoding="utf-8")
        self.assertIn(MAP_RIGHTS, page)
        self.assertIn(MAP_SOURCE, page)
        downs, _ = resolve([], Region("r", "R", ("A",)), ROOT, SOURCES, FakeListings(maps_pages("A")))
        self.assertEqual((downs[0].rights, downs[0].source), (MAP_RIGHTS, MAP_SOURCE))


if __name__ == "__main__":
    unittest.main()
