from __future__ import annotations

import json
import unittest

from codexlibre.catalog import (CatalogError, PlacesError, allowed_url, load_items, load_places,
                                load_reader, load_region, pulled_in, select)
from tests.support import tmp_catalog

GOOD = {"id": "verrill-knots", "title": "Knots, Splices and Rope Work", "section": "stay-alive",
        "shelf": "Knots and rope", "kind": "book", "tier": "core",
        "url": "http://127.0.0.1/x.epub", "file": "verrill-knots.epub", "bytes": 1900000,
        "unpinned": "Project Gutenberg rebuilds this file",
        "source": "https://www.gutenberg.org/ebooks/13510",
        "rights": "Public domain in the USA.", "checked": "2026-12-23"}


def without(key):
    return {k: v for k, v in GOOD.items() if k != key}


class CatalogTests(unittest.TestCase):
    def test_item_without_rights_line_is_refused(self):
        with self.assertRaises(CatalogError) as e:
            load_items(tmp_catalog(self, items=[without("rights")]))
        self.assertIn("rights", str(e.exception))

    def test_error_names_file_and_item(self):
        with self.assertRaises(CatalogError) as e:
            load_items(tmp_catalog(self, items=[dict(GOOD, section="cooking")]))
        self.assertRegex(str(e.exception), r"^\S+\.json: verrill-knots: ")

    def test_duplicate_id_is_refused(self):
        with self.assertRaises(CatalogError):
            load_items(tmp_catalog(self, items=[GOOD, GOOD]))

    def test_region_lists_map_files(self):
        root = tmp_catalog(self, regions={"tiny": {"name": "Tiny", "maps": ["US_Oregon_Portland"]},
                                          "bad": {"name": "Bad", "maps": ["../evil"]}})
        self.assertEqual(load_region(root, "tiny").maps, ("US_Oregon_Portland",))
        with self.assertRaises(CatalogError) as e:
            load_region(root, "nowhere")
        self.assertIn("tiny", str(e.exception))          # the error lists the regions that exist
        with self.assertRaises(CatalogError):
            load_region(root, "bad")

    def test_book_without_checksum_or_reason_is_refused(self):
        with self.assertRaises(CatalogError) as e:
            load_items(tmp_catalog(self, items=[without("unpinned")]))
        self.assertIn("sha256", str(e.exception))
        self.assertEqual(len(load_items(tmp_catalog(self, items=[dict(without("unpinned"), sha256="a" * 64)]))), 1)

    def test_plain_http_address_is_refused(self):
        with self.assertRaises(CatalogError) as e:
            load_items(tmp_catalog(self, items=[dict(GOOD, url="http://example.org/x.epub")]))
        self.assertIn("https", str(e.exception))

    # Beyond the brief's six: the other refusals Step 3 lists, each with its reason.
    def test_other_refusals(self):
        cases = [(dict(GOOD, extra="x"), "unknown field"), (dict(GOOD, rights="  "), "rights"),
                 (dict(GOOD, section="maps"), "maps"), (dict(GOOD, id="Bad_Id"), "id must"),
                 (dict(GOOD, id="abc\n"), "id must"),
                 (dict(GOOD, checked="2026-13-40"), "checked"), (dict(GOOD, checked="soon"), "checked"),
                 (dict(GOOD, checked="2026-12-23\n"), "checked"),
                 (dict(GOOD, file="a/b.epub"), "file must"), (dict(GOOD, file="a\\b.epub"), "file must"),
                 (dict(GOOD, file=".."), "file must"), (dict(GOOD, file="."), "file must"),
                 (dict(GOOD, file=".hidden"), "file must"), (dict(GOOD, file="a\0b"), "file must"),
                 (dict(GOOD, path="x.epub"), "either url or path"),
                 (dict(without("url"), path="/etc/passwd"), "path must"),
                 (dict(without("url"), path="a/../b"), "path must"),
                 (dict(GOOD, sha256="a" * 64), "either sha256"),
                 (dict(without("unpinned"), sha256="a" * 64 + "\n"), "sha256 must"),
                 (dict(GOOD, url="http://127.0.0.1:80@evil.example/x.epub"), "https")]
        for item, fragment in cases:
            with self.subTest(item=item), self.assertRaises(CatalogError) as e:
                load_items(tmp_catalog(self, items=[item]))
            self.assertIn(fragment, str(e.exception))

    def test_archive_names_are_checked(self):
        arch = {"id": "wiki-med", "title": "Medical wiki", "section": "look-up", "shelf": "Medicine",
                "kind": "archive", "tier": "core", "source": "https://library.kiwix.org/",
                "rights": "CC BY-SA", "checked": "2026-12-23",
                "kiwix_dir": "zim/wikipedia", "kiwix_name": "wikipedia_en_medicine"}
        self.assertEqual(len(load_items(tmp_catalog(self, items=[arch]))), 1)
        for key, value in (("kiwix_name", "a/b"), ("kiwix_name", ".."), ("kiwix_name", "a\\b"),
                           ("kiwix_name", "a\0b"), ("kiwix_name", ".x"),
                           ("kiwix_dir", "../x"), ("kiwix_dir", "a/../b"), ("kiwix_dir", "/abs"),
                           ("kiwix_dir", "a//b"), ("kiwix_dir", "a b"), ("kiwix_dir", "x\n")):
            with self.subTest(key=key, value=value), self.assertRaises(CatalogError) as e:
                load_items(tmp_catalog(self, items=[dict(arch, **{key: value})]))
            self.assertIn(key, str(e.exception))

    def test_map_names_may_hold_single_spaces_between_words(self):
        root = tmp_catalog(self, regions={"r": {"name": "R", "maps": ["US_New Mexico_North", "Canada_British Columbia_Far_North"]}})
        self.assertEqual(load_region(root, "r").maps, ("US_New Mexico_North", "Canada_British Columbia_Far_North"))

    def test_map_names_with_other_shapes_are_refused(self):
        for bad in (" US_Utah", "US_Utah ", "US_New  Mexico", "US_New\tMexico", "US_Utah\n", "US_New\nMexico",
                    "US/Utah", "US\\Utah", "US.Utah", "..", "", " ", "a b.mwm"):
            with self.subTest(name=bad):
                root = tmp_catalog(self, regions={"r": {"name": "R", "maps": [bad]}})
                with self.assertRaises(CatalogError):
                    load_region(root, "r")

    def test_region_and_name_trailing_newline(self):
        root = tmp_catalog(self, regions={"tiny": {"name": "Tiny", "maps": ["Map\n"]}})
        with self.assertRaises(CatalogError):
            load_region(root, "tiny")

    def test_unreadable_text_names_file(self):
        root = tmp_catalog(self)
        (root / "items" / "items.json").write_bytes(b'{"items": [\xff\xfe]}')
        with self.assertRaises(CatalogError) as e:
            load_items(root)
        self.assertRegex(str(e.exception), r"^items\.json: ")

    def test_archive_item_and_entry_label(self):
        arch = {"id": "wiki-med", "title": "Medical wiki", "section": "look-up", "shelf": "Medicine",
                "kind": "archive", "tier": "core", "source": "https://library.kiwix.org/",
                "rights": "CC BY-SA", "checked": "2026-12-23",
                "kiwix_dir": "wikipedia", "kiwix_name": "wikipedia_en_medicine"}
        self.assertEqual(load_items(tmp_catalog(self, items=[arch]))[0].kiwix_dir, "wikipedia")
        with self.assertRaises(CatalogError) as e:
            load_items(tmp_catalog(self, items=[without("id")]))
        self.assertRegex(str(e.exception), r"^\S+\.json: entry 1: ")

    def test_invalid_json_names_file_and_line(self):
        root = tmp_catalog(self)
        (root / "items" / "items.json").write_text('{"items": [\n  {"id": }\n]}')
        with self.assertRaises(CatalogError) as e:
            load_items(root)
        self.assertRegex(str(e.exception), r"^items\.json: line 2")

    def test_allowed_url(self):
        self.assertTrue(allowed_url("https://example.org/a"))
        self.assertTrue(allowed_url("http://127.0.0.1:8000/a"))
        for u in ("http://example.org/", "http://127.0.0.1.evil.org/", "ftp://x/", "https://", "",
                  "http://127.0.0.1:80@evil.example/x.epub", "https://user@example.org/x",
                  "http://127.0.0.1:abc/x", "http://127.0.0.1@evil.example/"):
            self.assertFalse(allowed_url(u), u)

    def test_loopback_http_is_a_test_only_allowance(self):
        from codexlibre import catalog
        self.addCleanup(setattr, catalog, "ALLOW_LOOPBACK_HTTP", catalog.ALLOW_LOOPBACK_HTTP)
        catalog.ALLOW_LOOPBACK_HTTP = False
        self.assertFalse(allowed_url("http://127.0.0.1:8000/a"))
        self.assertTrue(allowed_url("https://a.org/x"))
        catalog.ALLOW_LOOPBACK_HTTP = True
        self.assertTrue(allowed_url("http://127.0.0.1:8000/a"))
        self.assertFalse(allowed_url("http://a.org/x"))

    def test_reader_and_places(self):
        root = tmp_catalog(self, readers={"r": {"name": "R", "internal_gb": 32, "card_max_gb": 512,
                                                 "apps": ["KOReader"]}})
        r = load_reader(root, "r")
        self.assertEqual((r.internal_gb, r.card_max_gb, r.apps), (32, 512, ("KOReader",)))
        with self.assertRaises(CatalogError):
            load_reader(root, "none")
        self.assertEqual(load_places(None), [])
        p = root / "places.json"
        p.write_text(json.dumps({"places": [{"name": "Eiffel Tower", "lat": 48.8584, "lon": 2.2945, "zoom": 15}]}))
        self.assertEqual(load_places(p)[0].zoom, 15)
        p.write_text(json.dumps({"places": [{"name": "X", "lat": 99, "lon": 0, "zoom": 1}]}))
        with self.assertRaises(PlacesError):
            load_places(p)

    def test_select(self):
        a = load_items(tmp_catalog(self, items=[
            GOOD, dict(GOOD, id="extra-one", tier="extra", section="hunt"),
            dict(GOOD, id="core-hunt", section="hunt")]))
        ids = lambda xs: [i.id for i in xs]
        self.assertEqual(ids(select(a, [], [])), ["verrill-knots", "core-hunt"])
        self.assertEqual(ids(select(a, ["extra-one"], [])), ["verrill-knots", "extra-one", "core-hunt"])
        self.assertEqual(ids(select(a, [], ["hunt"])), ["verrill-knots"])
        self.assertEqual(ids(select(a, [], ["verrill-knots"])), ["core-hunt"])
        with self.assertRaises(CatalogError):
            select(a, [], ["nonsense"])
        with self.assertRaises(CatalogError):
            select(a, ["nonsense"], [])


    def test_requires_names_another_item(self):
        lic = dict(GOOD, id="lic", section="look-up")
        book = dict(GOOD, id="book", requires="lic")
        self.assertEqual(load_items(tmp_catalog(self, items=[book, lic]))[0].requires, "lic")   # any order, any file
        for bad, words in ((dict(book, requires="nope"), "'nope' is not an item id"),
                           (dict(book, requires="book"), "itself"), (dict(book, requires=5), "requires")):
            with self.subTest(bad=bad["requires"]), self.assertRaises(CatalogError) as e:
                load_items(tmp_catalog(self, items=[lic, bad]))
            self.assertIn(words, str(e.exception))
            self.assertRegex(str(e.exception), r"^items\.json: book: ")

    def test_select_keeps_an_item_that_a_selected_item_requires(self):
        a = load_items(tmp_catalog(self, items=[
            dict(GOOD, id="lic", section="look-up", tier="extra"), dict(GOOD, id="book", requires="lic"),
            dict(GOOD, id="other", section="hunt")]))
        ids = lambda xs: [i.id for i in xs]
        for without in ([], ["lic"], ["look-up"]):
            self.assertEqual(ids(select(a, [], without)), ["lic", "book", "other"], without)
            self.assertEqual(ids(pulled_in(a, [], without)), ["lic"], without)
        self.assertEqual(ids(select(a, [], ["book"])), ["other"])           # nothing selected needs it now
        self.assertEqual(ids(pulled_in(a, [], ["book"])), [])
        self.assertEqual(ids(pulled_in(a, ["lic"], [])), [])                  # asked for, so not pulled in


if __name__ == "__main__":
    unittest.main()
