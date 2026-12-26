from __future__ import annotations

import ast
import collections
import errno
import hashlib
import io
import json
import shutil
import socket
import sys
import tempfile
import unittest
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

from codexlibre import fetch
from codexlibre.__main__ import main
from tests.support import ROOT, FakeListings, Route, serve, tmp_catalog

PDF = b"%PDF-1.4 a small guide"
EPUB = b"PK\x03\x04 a small book"
MAP = b"map bytes"
ARGS = ["--region", "tiny", "--reader", "r"]


def _item(id, section, shelf, file, body, url):
    return {"id": id, "title": id, "section": section, "shelf": shelf, "kind": "book", "tier": "core",
            "source": "https://example.org/" + id, "rights": "Public domain.", "checked": "2026-12-20",
            "url": url, "file": file, "bytes": len(body), "unpinned": "test file"}


class CliTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(fetch, "PAUSE", 0)
        patch.start()
        self.addCleanup(patch.stop)
        self.routes = {"/a.pdf": Route(PDF), "/b.epub": Route(EPUB), "/gone.pdf": Route(b"no", status=403),
                       "/maps/260101/Tiny_Map.mwm": Route(MAP)}
        base = self.base = serve(self, self.routes)
        folder = self.folder = base + "/maps/260101/"
        self.listings = FakeListings({
            base + "/maps/": b'<a href="./260101/">260101/</a>',
            folder: ('<tr><td><a href="./Tiny_Map.mwm">Tiny_Map.mwm</a></td> <td title="%d B">1 B</td></tr>' % len(MAP)).encode()})
        sources = {"kiwix_listing": base + "/zim/{dir}/", "maps_listing": base + "/maps/", "hosts": ["127.0.0.1"]}
        items = self.items = [_item("guide-a", "hunt", "guides", "a.pdf", PDF, base + "/a.pdf"),
                              _item("book-b", "stay-alive", "Books", "b.epub", EPUB, base + "/b.epub"),
                              _item("guide-gone", "hunt", "guides", "gone.pdf", b"no", base + "/gone.pdf")]
        regions = {"tiny": {"name": "Tiny", "maps": ["Tiny_Map"]}}
        readers = {"r": {"name": "R", "internal_gb": 1, "card_max_gb": 1, "apps": ["koreader", "organicmaps"]}}
        self.cat = tmp_catalog(self, items, regions, readers, sources)
        old = dict(items[0], id="old-one", checked="2026-01-01")
        self.old_cat = tmp_catalog(self, [old], regions, readers, sources)
        self.card = Path(tempfile.mkdtemp(prefix="codexcard-"))
        self.card2 = Path(tempfile.mkdtemp(prefix="codexcard-"))
        self.addCleanup(shutil.rmtree, str(self.card), True)
        self.addCleanup(shutil.rmtree, str(self.card2), True)

    def run_main(self, argv, stdin=None, **kw):
        out = io.StringIO()
        code = main(argv, stdin=stdin or io.StringIO(""), stdout=out, listings=self.listings,
                    catalog_root=self.cat, **kw)
        return code, out.getvalue()

    def test_build_end_to_end_against_local_server(self):
        out = io.StringIO()
        code = main(["build", "--region", "tiny", "--reader", "r", "--to", str(self.card), "--yes"],
                    stdout=out, listings=self.listings, catalog_root=self.cat)
        self.assertEqual(code, 0)
        for f in ("RIGHTS.md", "START-HERE.txt", "codex/index.json", "books/hunt/guides/a.pdf", "maps/Tiny_Map.mwm"):
            self.assertTrue((self.card / f).is_file(), f)
        self.assertLess(out.getvalue().index("total"), out.getvalue().index("fetched"))   # the report comes first

    def test_skips_are_not_fatal(self):
        out = io.StringIO()
        code = main(["build", "--region", "tiny", "--reader", "r", "--to", str(self.card), "--yes"],
                    stdout=out, listings=self.listings, catalog_root=self.cat)
        self.assertEqual(code, 0)
        for words in ("1 skipped", "403", "This card is missing", "the home-screen app"):
            self.assertIn(words, out.getvalue())
        self.assertEqual(main(["build", "--region", "tiny", "--reader", "r", "--to", str(self.card2)],
                              stdin=io.StringIO("n\n"), stdout=io.StringIO(), listings=self.listings, catalog_root=self.cat), 2)
        self.assertEqual(list(self.card2.rglob("*")), [])            # a no leaves an empty card empty

    def pin_book_b(self):
        pinned = dict(self.items[1], sha256=hashlib.sha256(EPUB).hexdigest())
        del pinned["unpinned"]
        (self.cat / "items" / "items.json").write_text(json.dumps({"items": [self.items[0], pinned, self.items[2]]}))

    def rights_rows(self):
        text = (self.card / "RIGHTS.md").read_text()
        return text, text[:text.index("## On this card but not put here")]

    def test_a_rerun_with_the_maps_listing_unreadable_keeps_the_map_in_the_records(self):
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.listings.pages.clear()                                  # the maps listing cannot be read now
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 0)
        index = json.loads((self.card / "codex" / "index.json").read_text())
        maps = [s for s in index["sections"] if s["id"] == "maps"][0]
        self.assertEqual([i["id"] for shelf in maps["shelves"] for i in shelf["items"]], ["map-app"])
        whole, table = self.rights_rows()
        self.assertIn("| maps/Tiny_Map.mwm |", table)
        self.assertTrue(whole.rstrip().endswith("None."))                # no stray
        self.assertNotIn("not put there by this build", text)
        self.assertIn("Organic Maps", (self.card / "START-HERE.txt").read_text())

    def test_a_narrower_rerun_keeps_the_rows_of_files_still_on_the_card(self):
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        first = self.rights_rows()[1]
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", "hunt"])
        self.assertEqual(code, 0)
        self.assertEqual(self.rights_rows()[1], first)                 # the same rows, in the same order
        index = (self.card / "codex" / "index.json").read_text()
        self.assertIn("guide-a", index)
        self.assertNotIn("books/hunt/guides/a.pdf", text)                # not reported as a stray

    def test_a_pinned_file_with_the_wrong_content_is_a_stray_and_not_recorded(self):
        self.pin_book_b()
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        (self.card / "books/stay-alive/books/b.epub").write_bytes(b"PK" + b"z" * (len(EPUB) - 2))
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", "book-b"])
        self.assertEqual(code, 0)
        whole, table = self.rights_rows()
        self.assertNotIn("b.epub", table)
        self.assertIn("- books/stay-alive/books/b.epub", whole)
        self.assertIn("On the card, but not put there by this build:\n  books/stay-alive/books/b.epub", text)

    def test_a_rerun_with_the_same_inputs_writes_the_same_three_files(self):
        argv = ["build"] + ARGS + ["--to", str(self.card), "--yes"]
        self.run_main(argv)
        first = [(self.card / n).read_bytes() for n in ("RIGHTS.md", "START-HERE.txt", "codex/index.json")]
        self.run_main(argv)
        self.assertEqual([(self.card / n).read_bytes() for n in ("RIGHTS.md", "START-HERE.txt", "codex/index.json")], first)

    def test_a_build_with_skips_says_how_many_and_that_a_rerun_tries_again(self):
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 0)
        self.assertEqual(text.strip().splitlines()[-1], "The rights record, the start page and the list are written, "
                                                         "1 item was skipped, and a rerun tries it again.")
        self.assertNotIn("The card is built", text)
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", "guide-gone"])
        self.assertIn("The card is built.", text.strip().splitlines()[-1])

    def test_a_map_with_no_listed_size_is_asked_about_and_a_no_fetches_nothing(self):
        argv = ["build"] + ARGS + ["--to", str(self.card), "--without", "guide-gone"]
        self.listings.pages[self.folder] = b'<tr><td><a href="./Tiny_Map.mwm">Tiny_Map.mwm</a></td></tr>'
        self.run_main(argv + ["--yes"])
        (self.card / "maps/Tiny_Map.mwm").unlink()
        hits = len(self.routes["/maps/260101/Tiny_Map.mwm"].hits)
        code, text = self.run_main(argv, stdin=io.StringIO("n\n"))
        self.assertEqual(code, 2)
        self.assertIn("[y/N]", text)
        self.assertNotIn("already on the card.", text.splitlines()[-2:])
        self.assertEqual(len(self.routes["/maps/260101/Tiny_Map.mwm"].hits), hits)
        self.assertFalse((self.card / "maps/Tiny_Map.mwm").exists())

    def test_a_pinned_file_of_the_right_size_and_wrong_content_is_asked_about_and_a_no_fetches_nothing(self):
        self.pin_book_b()
        argv = ["build"] + ARGS + ["--to", str(self.card), "--without", "guide-gone"]
        self.run_main(argv + ["--yes"])
        wrong = b"PK" + b"z" * (len(EPUB) - 2)
        (self.card / "books/stay-alive/books/b.epub").write_bytes(wrong)
        code, text = self.run_main(argv, stdin=io.StringIO("n\n"))
        self.assertEqual(code, 2)
        self.assertIn("[y/N]", text)
        self.assertNotIn("Everything in this plan is already on the card.", text)
        self.assertEqual(len(self.routes["/b.epub"].hits), 1)
        self.assertEqual((self.card / "books/stay-alive/books/b.epub").read_bytes(), wrong)

    def test_a_licence_page_the_books_need_is_kept_whatever_without_says(self):
        self.routes["/lic.txt"] = Route(b"Licence text for the books.")
        lic = dict(_item("lic", "look-up", "Rights", "lic.txt", b"Licence text for the books.", self.base + "/lic.txt"),
                   title="The licence page")
        book = dict(self.items[1], requires="lic")
        (self.cat / "items" / "items.json").write_text(json.dumps({"items": [lic, self.items[0], book]}))
        for without in ("look-up", "lic"):
            with self.subTest(without=without):
                code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", without])
                self.assertEqual(code, 0)
                self.assertIn("Kept The licence page in the plan, because 1 item in the plan needs it.", text)
                self.assertTrue((self.card / "books/look-up/rights/lic.txt").is_file())
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", "book-b"])
        self.assertNotIn("Kept", text)

    def test_without_maps_resolves_fetches_and_asks_about_no_map(self):
        code, text = self.run_main(["size"] + ARGS + ["--to", str(self.card), "--without", "maps"])
        self.assertEqual(code, 0)
        self.assertNotRegex(text, r"(?m)^  Maps ")
        self.assertNotIn("Tiny_Map", text)
        self.assertEqual(self.listings.requested, [])
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])           # a map from an earlier build
        self.listings.requested.clear()
        hits = len(self.routes["/maps/260101/Tiny_Map.mwm"].hits)
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes", "--without", "maps"])
        self.assertEqual(code, 0)
        self.assertEqual((self.listings.requested, len(self.routes["/maps/260101/Tiny_Map.mwm"].hits)), ([], hits))
        self.assertIn("| maps/Tiny_Map.mwm |", self.rights_rows()[1])               # still recorded

    def test_every_problem_with_the_places_file_is_one_sentence_and_exit_2(self):
        places = self.card2 / "places.json"
        good = {"name": "Secret Cabin", "lat": 12.3456, "lon": -98.7654, "zoom": 12}
        cases = [(None, "could not be read"), (b"\xff\xfe", "could not be read"), ("{not json", "not valid JSON"),
                 ([], 'must be {"places": [...]}'), ({"places": {}}, 'must be {"places": [...]}'),
                 ({"places": [good, 5]}, "entry 2"), ({"places": [dict(good, name=None)]}, "entry 1"),
                 ({"places": [good, good, dict(good, name=5)]}, "entry 3"), ({"places": [dict(good, name=" ")]}, "entry 1"),
                 ({"places": [dict(good, lat="12")]}, "entry 1"), ({"places": [dict(good, lon=True)]}, "entry 1"),
                 ({"places": [dict(good, zoom=1.5)]}, "entry 1"), ({"places": [dict(good, lat=99.5)]}, "entry 1"),
                 ('{"places": [{"name": "Secret Cabin", "lat": NaN, "lon": 1, "zoom": 2}]}', "entry 1"),
                 ({"places": [dict(good, note="x")]}, "entry 1")]
        for body, words in cases:
            with self.subTest(body=body):
                if places.exists():
                    places.unlink()
                if isinstance(body, bytes):
                    places.write_bytes(body)
                elif isinstance(body, str):
                    places.write_text(body)
                elif body is not None:
                    places.write_text(json.dumps(body))
                code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--places", str(places), "--yes"])
                self.assertEqual(code, 2)
                self.assertEqual(len(text.strip().splitlines()), 1, text)
                for part in ("places.json", words):
                    self.assertIn(part, text)
                for secret in ("Traceback", "Secret Cabin", "12.3456", "98.7654", "99.5"):
                    self.assertNotIn(secret, text)
                self.assertEqual(list(self.card.rglob("*")), [])

    def test_ctrl_c_mid_fetch_writes_the_three_files_and_exits_2(self):
        real, calls = fetch._write, []
        def the_second_file_is_interrupted(handle, chunk):
            calls.append(1)
            if len(calls) == 2:
                raise KeyboardInterrupt
            real(handle, chunk)
        with mock.patch.object(fetch, "_write", the_second_file_is_interrupted):
            code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", text)
        whole, table = self.rights_rows()
        self.assertIn("| books/hunt/guides/a.pdf |", table)
        self.assertTrue(whole.rstrip().endswith("None."))                # the stopped file's part is not a stray
        self.assertTrue((self.card / "START-HERE.txt").is_file())
        self.assertIn("guide-a", (self.card / "codex/index.json").read_text())
        self.assertEqual(text.strip().splitlines()[-1],
                         "The build was stopped. The card is unfinished, and a rerun continues from what is on it.")

    def test_check_counts_agree_in_number(self):
        code, text = self.run_main(["check"])
        self.assertEqual(code, 0)
        self.assertIn("The catalog loads: 3 items, 1 region, 1 reader.", text)

    def test_check_notes_stale_read_dates(self):
        out = io.StringIO()
        self.assertEqual(main(["check"], stdout=out, catalog_root=self.old_cat, today=date(2026, 12, 23)), 0)
        self.assertIn("read more than 180 days ago", out.getvalue())

    def test_a_second_run_fetches_nothing_again(self):
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 0)
        self.assertIn("0 fetched", text)
        self.assertIn("3 already there", text)

    def test_a_rerun_with_nothing_needed_asks_nothing(self):
        argv = ["build"] + ARGS + ["--to", str(self.card), "--without", "guide-gone"]   # the 403 item is never on the card
        self.run_main(argv + ["--yes"])
        code, text = self.run_main(argv)          # input closed, no --yes
        self.assertEqual(code, 0)
        self.assertIn("Everything in this plan is already on the card.", text)
        self.assertNotIn("[y/N]", text)

    def test_a_plan_with_no_download_says_so_and_asks_nothing(self):
        (self.cat / "regions" / "empty.json").write_text(json.dumps({"name": "Empty", "maps": []}))
        for without in (["hunt", "stay-alive"], []):      # nothing selected; then every item skipped at resolve
            if not without:
                self.listings.pages.clear()                 # the map listing cannot be read
            argv = ["build", "--region", "empty" if without else "tiny", "--reader", "r", "--to", str(self.card)]
            argv += sum((["--without", w] for w in (without or ["hunt", "stay-alive"])), [])
            code, text = self.run_main(argv)
            self.assertEqual(code, 0)
            self.assertIn("Nothing in this plan can be downloaded.", text)
            self.assertNotIn("already on the card", text)
            self.assertNotIn("[y/N]", text)
            self.assertTrue((self.card / "RIGHTS.md").is_file())

    def test_size_prints_the_report_and_writes_nothing(self):
        code, text = self.run_main(["size"] + ARGS + ["--to", str(self.card)])
        self.assertEqual(code, 0)
        self.assertIn("total", text)
        self.assertEqual(list(self.card.rglob("*")), [])
        code, text = self.run_main(["size"] + ARGS)
        self.assertEqual(code, 0)
        self.assertNotIn("Free on the card", text)

    def test_bad_names_are_usage_errors_with_no_traceback(self):
        for argv, words in ((["build", "--region", "nope", "--reader", "r", "--to", str(self.card)], "no region named 'nope'"),
                            (["build", "--region", "tiny", "--reader", "nope", "--to", str(self.card)], "no reader named 'nope'"),
                            (["build"] + ARGS + ["--to", str(self.card), "--with", "nope"], "--with"),
                            (["build"] + ARGS + ["--to", str(self.card), "--without", "nope"], "--without"),
                            (["build"] + ARGS, "--to"),
                            (["frobnicate"], "invalid choice")):
            code, text = self.run_main(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(words.lower(), text.lower(), argv)
            self.assertNotIn("Traceback", text)
        self.assertEqual(list(self.card.rglob("*")), [])

    def test_a_missing_card_folder_is_never_created(self):
        gone = self.card / "typo"
        code, text = self.run_main(["build"] + ARGS + ["--to", str(gone), "--yes"])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", text)
        self.assertFalse(gone.exists())

    def test_a_pack_that_does_not_fit_exits_3_before_the_prompt(self):
        full = collections.namedtuple("Usage", "total used free")(100, 100, 0)
        with mock.patch("shutil.disk_usage", return_value=full):
            code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card)], stdin=io.StringIO("y\n"))
        self.assertEqual(code, 3)
        self.assertNotIn("[y/N]", text)
        self.assertEqual(list(self.card.rglob("*")), [])

    def test_a_bad_catalog_exits_4_with_one_line(self):
        (self.cat / "items" / "items.json").write_text("{not json")
        code, text = self.run_main(["check"])
        self.assertEqual(code, 4)
        self.assertIn("items.json", text)
        self.assertNotIn("Traceback", text)

    def test_a_card_that_stops_exits_5_and_says_why_last(self):
        def full(handle, chunk):
            raise OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(fetch, "_write", full):
            code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 5)
        self.assertIn("the card is full", text.strip().splitlines()[-1])
        self.assertNotIn("The card is built", text)

    def test_places_go_only_into_the_list(self):
        places = self.card2 / "places.json"
        places.write_text(json.dumps({"places": [{"name": "Test Peak", "lat": 12.3456, "lon": -98.7654, "zoom": 12}]}))
        code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--places", str(places), "--yes"])
        self.assertEqual(code, 0)
        self.assertNotIn("12.3456", text)
        self.assertNotIn("98.7654", text)
        self.assertIn("12.3456", (self.card / "codex" / "index.json").read_text())
        self.assertIn("Keep the card private", (self.card / "START-HERE.txt").read_text())
        for name in ("RIGHTS.md", "START-HERE.txt"):
            self.assertNotIn("12.3456", (self.card / name).read_text())

    def test_no_places_means_no_privacy_line(self):
        self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertNotIn("Keep the card private", (self.card / "START-HERE.txt").read_text())

    def test_ctrl_c_prints_one_line(self):
        with mock.patch.object(fetch, "fetch_all", side_effect=KeyboardInterrupt):
            code, text = self.run_main(["build"] + ARGS + ["--to", str(self.card), "--yes"])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", text)

    def test_no_third_party_imports(self):
        stdlib = getattr(sys, "stdlib_module_names", None)
        if stdlib is None:
            self.skipTest("this Python can't list its own standard library; the newer one in CI can")
        allowed = set(stdlib) | {"codexlibre"}
        for py in list((ROOT / "codexlibre").glob("*.py")) + [ROOT / "tools" / "shelf_rows.py"]:
            if not py.exists():
                continue
            for node in ast.walk(ast.parse(py.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                        [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                for n in names:
                    self.assertIn(n.split(".")[0], allowed, "%s imports %s" % (py.name, n))

    def test_tests_cannot_reach_the_network(self):
        with self.assertRaises(AssertionError):
            socket.create_connection(("192.0.2.1", 80), timeout=0.2)
        with self.assertRaises(AssertionError):
            urllib.request.urlopen("https://example.org/", timeout=0.2)


if __name__ == "__main__":
    unittest.main()
