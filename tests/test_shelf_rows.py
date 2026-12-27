from __future__ import annotations

import contextlib
import io
import json
import hashlib
import http.server
import re
import threading
import unittest

from codexlibre import __version__
from codexlibre.catalog import allowed_url
from tests.support import ROOT
from tools import shelf_rows
from tools.shelf_rows import rows_from_tree

REF = "0" * 40
SHELVES = {"01-Medical": ("stay-alive", "Medical"),
           "05-Radio-Comms": ("stay-alive", "Radio"),
           "09-Navigation": ("stay-alive", "Navigation")}


def fixture(name: str) -> bytes:
    return (ROOT / "tests" / "fixtures" / name).read_bytes()


def tree(*entries: dict) -> bytes:
    return json.dumps({"truncated": False, "tree": list(entries)}).encode()


def blob(path: str, size: int = 10) -> dict:
    return {"path": path, "type": "blob", "size": size}


def build(payload: bytes, shelves=SHELVES):
    return rows_from_tree(payload, "a/b", REF, "kindle-ready/", shelves, "R", "S", "2026-12-23")


class ShelfRowsTests(unittest.TestCase):
    def test_rows_come_from_tree_fixture(self):
        rows = rows_from_tree(fixture("github-tree.json"), "XyraSinclair/SHTF", REF, "kindle-ready/",
                              SHELVES, "R", "S", "2026-12-23")
        self.assertTrue(rows)
        for r in rows:
            self.assertTrue(r["url"].startswith(
                "https://raw.githubusercontent.com/XyraSinclair/SHTF/" + REF + "/kindle-ready/"))
            self.assertEqual((r["kind"], r["tier"], r["rights"]), ("book", "core", "R"))
            self.assertGreater(r["bytes"], 0)
            self.assertNotIn("sha256", r)
            self.assertNotIn("/", r["file"])
        for bad in (b"<html>not json</html>", json.dumps({"truncated": True, "tree": []}).encode()):
            self.assertEqual(rows_from_tree(bad, "a/b", REF, "kindle-ready/", SHELVES, "R", "S", "2026-12-23"), [])

    def test_fixture_rows_load_in_the_real_loader(self):
        # Every generated field must pass the catalog's own checks (ids, https, names).
        import tempfile
        import shutil
        from pathlib import Path
        from codexlibre.catalog import load_items
        rows = rows_from_tree(fixture("github-tree.json"), "XyraSinclair/SHTF", REF, "kindle-ready/",
                              SHELVES, "R", "https://github.com/XyraSinclair/SHTF", "2026-12-23")
        root = Path(tempfile.mkdtemp(prefix="codexlibre-"))
        self.addCleanup(shutil.rmtree, str(root), True)
        (root / "items").mkdir()
        (root / "items" / "x.json").write_text(json.dumps(
            {"items": [dict(r, unpinned="not checked in this test") for r in rows]}))
        self.assertEqual(len(load_items(root)), len(rows))

    def test_title_and_id_come_from_the_file_name(self):
        rows = build(tree(blob("kindle-ready/09-Navigation--Knots_Bends.epub", 5)))
        self.assertEqual([(r["title"], r["id"], r["file"], r["section"], r["shelf"]) for r in rows],
                         [("Knots Bends", "shtf-knots-bends", "09-Navigation--Knots_Bends.epub",
                           "stay-alive", "Navigation")])

    def test_a_book_the_catalog_moves_goes_to_its_own_shelf(self):
        rows = build(tree(blob("kindle-ready/02-Survival--Use_of_Ropes_and_Tackle.epub", 5),
                          blob("kindle-ready/02-Survival--Camp_Lore.epub", 5)),
                     shelves=dict(SHELVES, **{"02-Survival": ("stay-alive", "Survival")}))
        self.assertEqual({r["file"]: (r["section"], r["shelf"]) for r in rows},
                         {"02-Survival--Use_of_Ropes_and_Tackle.epub": ("stay-alive", "Knots and rope"),
                          "02-Survival--Camp_Lore.epub": ("stay-alive", "Survival")})

    def test_a_folder_that_is_not_named_is_left_out_and_printed(self):
        payload = tree(blob("kindle-ready/01-Medical--A.epub"), blob("kindle-ready/12-Odd--B.epub"),
                       blob("elsewhere/01-Medical--C.epub"), {"path": "kindle-ready", "type": "tree"})
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            rows = build(payload)
        self.assertEqual([r["file"] for r in rows], ["01-Medical--A.epub"])
        self.assertIn("12-Odd--B.epub", out.getvalue())

    def test_two_files_with_one_id_stop_the_tool(self):
        payload = tree(blob("kindle-ready/01-Medical--Same_Title.epub"), blob("kindle-ready/01-Medical--Same_Title.pdf"))
        with self.assertRaises(ValueError) as e:
            build(payload)
        self.assertIn("shtf-same-title", str(e.exception))

    def test_a_file_with_no_size_is_not_a_row(self):
        self.assertEqual(build(tree(blob("kindle-ready/01-Medical--A.epub", 0))), [])

    def test_the_client_names_itself_with_the_package_version(self):
        self.assertEqual(shelf_rows.CLIENT, "codex-libre/" + __version__)

    def test_the_rights_sentence_is_one_line_and_in_the_library_list(self):
        self.assertNotIn("\n", shelf_rows.RIGHTS)
        self.assertIn(shelf_rows.RIGHTS, (ROOT / "LIBRARY.md").read_text())

    def test_book_rows_can_point_to_the_licence_page(self):
        rows = rows_from_tree(fixture("github-tree.json"), "XyraSinclair/SHTF", REF, "kindle-ready/",
                              SHELVES, "R", "S", "2026-12-23", requires="shtf-content-licenses")
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["requires"], "shtf-content-licenses")
            keys = list(r)
            self.assertEqual(keys[keys.index("rights") + 1], "requires")
        self.assertNotIn("requires", build(tree(blob("kindle-ready/01-Medical--A.epub")))[0])

    def test_the_command_writes_requires_on_every_book_row_and_not_on_the_licence_row(self):
        import tempfile
        from unittest import mock
        seen = []
        out = tempfile.mkdtemp(prefix="codexlibre-") + "/shtf.json"
        with mock.patch.object(shelf_rows, "pin_rows", lambda rows, out: seen.extend(rows)), \
                contextlib.redirect_stdout(io.StringIO()):
            code = shelf_rows.main(["--repo", "XyraSinclair/SHTF", "--ref", REF, "--prefix", "kindle-ready/",
                                    "--out", out, "--tree", str(ROOT / "tests" / "fixtures" / "github-tree.json")])
        self.assertEqual(code, 0)
        self.assertEqual(seen[0]["id"], "shtf-content-licenses")
        self.assertNotIn("requires", seen[0])
        self.assertEqual({r["requires"] for r in seen[1:]}, {"shtf-content-licenses"})

    def test_every_address_the_tool_makes_is_https(self):
        for url in (shelf_rows.tree_url("a/b", REF), shelf_rows.raw_url("a/b", REF, "kindle-ready/x y.epub")):
            self.assertTrue(allowed_url(url), url)
            self.assertTrue(url.startswith("https://"))
        self.assertNotRegex(shelf_rows.raw_url("a/b", REF, "kindle-ready/x y.epub"), r"\s")


class _Server:
    """A loopback server that answers each request from a script of status codes."""

    def __init__(self, statuses, body=b"hello"):
        self.hits, self.agents = [], []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                outer.agents.append(self.headers.get("User-Agent"))
                code = statuses[min(len(outer.hits), len(statuses)) - 1]
                if code == "drop":
                    self.close_connection = True
                    return
                if code == "cut":
                    self.send_response(200)
                    self.send_header("Content-Length", "100")
                    self.end_headers()
                    self.wfile.write(b"short")
                    self.close_connection = True
                    return
                if code == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "http://other-host.invalid/x")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(code)
                self.send_header("Content-Length", str(len(body) if code == 200 else 0))
                self.end_headers()
                if code == 200:
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/f" % self.httpd.server_port
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ReadOnceTests(unittest.TestCase):
    def setUp(self):
        self.saved = (shelf_rows.PAUSE, shelf_rows.BACKOFF)
        shelf_rows.PAUSE = shelf_rows.BACKOFF = 0.0
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.addCleanup(lambda: setattr(shelf_rows, "PAUSE", self.saved[0]) or setattr(shelf_rows, "BACKOFF", self.saved[1]))

    def serve(self, statuses):
        server = _Server(statuses)
        self.addCleanup(server.close)
        return server

    def test_a_file_is_hashed_as_it_streams_and_the_client_names_itself(self):
        server = self.serve([200])
        self.assertEqual(shelf_rows.read_once(server.url), (hashlib.sha256(b"hello").hexdigest(), 5))
        self.assertEqual(server.agents, [shelf_rows.CLIENT])

    def test_a_4xx_answer_stops_the_run_and_is_never_retried(self):
        for code in (403, 429):
            server = self.serve([code, 200])
            with self.assertRaises(shelf_rows.Refused):
                shelf_rows.read_once(server.url)
            self.assertEqual(len(server.hits), 1, code)

    def test_a_server_error_is_retried_a_few_times_and_then_stops(self):
        server = self.serve([503, 200])
        self.assertEqual(shelf_rows.read_once(server.url)[1], 5)
        self.assertEqual(len(server.hits), 2)
        server = self.serve([503] * 10)
        with self.assertRaises(Exception) as e:
            shelf_rows.read_once(server.url)
        self.assertNotIsInstance(e.exception, shelf_rows.Refused)
        self.assertEqual(len(server.hits), shelf_rows.RETRIES + 1)


    def test_a_dropped_connection_is_retried_then_succeeds(self):
        server = self.serve(["drop", "drop", 200])
        self.assertEqual(shelf_rows.read_once(server.url)[1], 5)
        self.assertEqual(len(server.hits), 3)

    def test_a_body_cut_off_mid_stream_is_retried(self):
        server = self.serve(["cut", 200])
        self.assertEqual(shelf_rows.read_once(server.url)[1], 5)
        self.assertEqual(len(server.hits), 2)

    def test_a_network_error_that_lasts_stops_the_run_with_a_valid_file(self):
        import os
        import tempfile
        server = self.serve(["drop"] * 10)
        with self.assertRaises(shelf_rows.Failed):
            shelf_rows.read_once(server.url)
        self.assertEqual(len(server.hits), shelf_rows.RETRIES + 1)
        out = os.path.join(tempfile.mkdtemp(prefix="codexlibre-"), "shtf.json")
        rows = [{"url": server.url, "file": "f", "bytes": 5}]
        why = shelf_rows.pin_rows(rows, out)
        self.assertIn("network kept failing", why)
        self.assertTrue(os.path.exists(out))

    def test_a_redirect_to_plain_http_is_refused_before_the_request_and_never_retried(self):
        server = self.serve(["redirect", 200])
        with self.assertRaises(shelf_rows.Refused) as e:
            shelf_rows.read_once(server.url)
        self.assertIn(server.url, str(e.exception))
        self.assertIn("http://other-host.invalid/x", str(e.exception))
        self.assertEqual(len(server.hits), 1)

    def test_a_refused_hop_stops_pinning(self):
        import os
        import tempfile
        server = self.serve(["redirect"])
        out = os.path.join(tempfile.mkdtemp(prefix="codexlibre-"), "shtf.json")
        why = shelf_rows.pin_rows([{"url": server.url, "file": "f", "bytes": 5}], out)
        self.assertTrue(why.startswith("refused"))


class PinRowsTests(unittest.TestCase):
    def setUp(self):
        import shutil
        import tempfile
        self.dir = tempfile.mkdtemp(prefix="codexlibre-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.out = self.dir + "/shtf.json"
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.calls = []

    def rows(self):
        return rows_from_tree(fixture("github-tree.json"), "XyraSinclair/SHTF", REF, "kindle-ready/", SHELVES,
                              "R", "https://github.com/XyraSinclair/SHTF", "2026-12-25")

    def reader(self, fail_after=None, error=None):
        def read(url):
            if fail_after is not None and len(self.calls) >= fail_after:
                raise error
            self.calls.append(url)
            return hashlib.sha256(url.encode()).hexdigest(), 7
        return read

    def written(self):
        import json as j
        from pathlib import Path
        return j.loads(Path(self.out).read_text())["items"]

    def test_every_row_is_pinned_in_one_pass_and_the_file_loads(self):
        rows = self.rows()
        self.assertIsNone(shelf_rows.pin_rows(rows, self.out, self.reader()))
        saved = self.written()
        self.assertEqual(len(saved), len(rows))
        self.assertTrue(all(r["sha256"] and "unpinned" not in r and r["bytes"] == 7 for r in saved))
        self.assertEqual(self.load(), len(rows))

    def load(self):
        import json as j
        import os
        from codexlibre.catalog import load_items
        os.mkdir(self.dir + "/cat")
        os.mkdir(self.dir + "/cat/items")
        os.replace(self.out, self.dir + "/cat/items/shtf.json")
        n = len(load_items(__import__("pathlib").Path(self.dir + "/cat")))
        os.replace(self.dir + "/cat/items/shtf.json", self.out)
        return n

    def test_a_refusal_stops_the_run_and_leaves_a_valid_file(self):
        rows = self.rows()
        why = shelf_rows.pin_rows(rows, self.out, self.reader(fail_after=3, error=shelf_rows.Refused("403 from x")))
        self.assertTrue(why.startswith("refused"))
        saved = self.written()
        self.assertEqual([bool(r.get("sha256")) for r in saved].count(True), 3)
        for r in saved:
            if not r.get("sha256"):
                self.assertTrue(r["unpinned"].startswith("not yet pinned"))
        self.assertEqual(self.load(), len(rows))
        self.assertFalse(__import__("os").path.exists(self.out + ".tmp"))

    def test_a_server_that_keeps_failing_stops_the_run_too(self):
        import urllib.error
        err = urllib.error.HTTPError("https://x/y", 503, "busy", {}, None)
        why = shelf_rows.pin_rows(self.rows(), self.out, self.reader(fail_after=1, error=err))
        self.assertIn("503", why)
        self.assertEqual(len([r for r in self.written() if r.get("sha256")]), 1)

    def test_a_later_run_reads_only_the_rows_not_yet_pinned_and_keeps_the_rest(self):
        shelf_rows.pin_rows(self.rows(), self.out, self.reader(fail_after=3, error=shelf_rows.Refused("429")))
        before = [r for r in self.written() if r.get("sha256")]
        total = len(self.rows())
        self.calls = []
        self.assertIsNone(shelf_rows.pin_rows(self.rows(), self.out, self.reader()))
        self.assertEqual(len(self.calls), total - 3)
        after = self.written()
        self.assertEqual([r for r in after if r["url"] in {b["url"] for b in before}], before)
        self.assertTrue(all(r.get("sha256") for r in after))

    def test_a_row_pinned_by_an_older_run_gains_requires_and_keeps_its_checksum(self):
        old = self.rows()
        shelf_rows.pin_rows(old, self.out, self.reader())
        before = {r["url"]: r for r in self.written()}
        self.calls = []
        fresh = rows_from_tree(fixture("github-tree.json"), "XyraSinclair/SHTF", REF, "kindle-ready/", SHELVES,
                               "R", "https://github.com/XyraSinclair/SHTF", "2026-12-25", requires="lic")
        self.assertIsNone(shelf_rows.pin_rows(fresh, self.out, self.reader()))
        self.assertEqual(self.calls, [])
        for r in self.written():
            self.assertEqual(r["requires"], "lic")
            self.assertEqual({k: v for k, v in r.items() if k != "requires"}, before[r["url"]])

    def test_the_licence_size_comes_from_the_file_list(self):
        self.assertEqual(shelf_rows.blob_size(fixture("github-tree.json"), "CONTENT-LICENSES.md"), 1992)
        self.assertEqual(shelf_rows.blob_size(b"not json", "x"), 0)


if __name__ == "__main__":
    unittest.main()
