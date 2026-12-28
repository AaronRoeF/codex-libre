from __future__ import annotations

import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from codexlibre.catalog import load_items
from tests.support import ROOT, Route, serve

sys.path.insert(0, str(ROOT / "tools"))
import page_rows  # noqa: E402
import shelf_rows  # noqa: E402

PAGE = (b'<html><head><link rel="coverpage" href="images/cover.jpg"></head><body>'
        b'<img src="images/i_001.jpg" alt=""> <a href="images/i_001-big.png"><IMG SRC="images/i_001.jpg"></a>'
        b'<a href="#chapter">a link</a> <a href="https://example.org/">out</a> <img src="images/plate.gif?x=1"/>'
        b'</body></html>')
ROW = {"section": "rebuild", "kind": "book", "tier": "core", "id": "paper", "title": "Paper", "shelf": "Making",
       "source": "https://www.gutenberg.org/ebooks/55757", "rights": "public domain in the USA", "checked": "2026-12-17",
       "url": "https://example.org/old.epub", "file": "old.epub", "bytes": 5, "unpinned": "rebuilt"}


class PageRowsTests(unittest.TestCase):
    def test_the_pictures_are_those_the_page_names_once_each_in_page_order(self):
        paths, odd = page_rows.picture_paths(PAGE)
        self.assertEqual(paths, ["images/cover.jpg", "images/i_001.jpg", "images/i_001-big.png", "images/plate.gif"])
        self.assertEqual(odd, [])

    def test_a_picture_outside_the_folder_or_with_an_unsafe_name_is_set_aside(self):
        page = b'<img src="../up.jpg"><img src="https://other.example/a.png"><img src="images/a%20b.jpg"><img src="images/ok.jpg">'
        paths, odd = page_rows.picture_paths(page)
        self.assertEqual(paths, ["images/ok.jpg"])
        self.assertEqual(odd, ["../up.jpg", "https://other.example/a.png", "images/a%20b.jpg"])

    def test_the_row_keeps_its_words_and_pins_the_page_and_each_picture(self):
        row = page_rows.page_row(ROW, "https://example.org/1/55757-h/55757-h.htm", "pg55757.html", PAGE,
                                 [("images/a.jpg", 3, "a" * 64)], "2026-12-27")
        self.assertNotIn("unpinned", row)
        self.assertEqual((row["title"], row["rights"], row["source"]), (ROW["title"], ROW["rights"], ROW["source"]))
        self.assertEqual((row["bytes"], row["sha256"]), (len(PAGE), hashlib.sha256(PAGE).hexdigest()))
        self.assertEqual(row["pictures"], {"base": "https://example.org/1/55757-h/",
                                           "files": [{"file": "images/a.jpg", "bytes": 3, "sha256": "a" * 64}]})

    def run_main(self, routes):
        for name in ("PAUSE", "BACKOFF"):
            patch = mock.patch.object(shelf_rows, name, 0)
            patch.start()
            self.addCleanup(patch.stop)
        base = serve(self, routes)
        folder = Path(tempfile.mkdtemp(prefix="codexrows-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        (folder / "items").mkdir()
        out = folder / "items" / "rebuild.json"
        out.write_text(json.dumps({"items": [ROW]}))
        said, err = io.StringIO(), io.StringIO()
        with redirect_stdout(said), redirect_stderr(err):
            code = page_rows.main(["--catalog", str(out), "--id", "paper", "--file", "pg55757.html",
                                   "--page", base + "/1/55757-h/55757-h.htm"])
        return code, folder, out, said.getvalue() + err.getvalue()

    def test_a_run_writes_a_row_the_catalog_loads(self):
        pics = {"/1/55757-h/images/cover.jpg": b"\xff\xd8cover", "/1/55757-h/images/i_001.jpg": b"\xff\xd8one",
                "/1/55757-h/images/i_001-big.png": b"\x89PNGbig", "/1/55757-h/images/plate.gif": b"GIF89a"}
        routes = {"/1/55757-h/55757-h.htm": Route(PAGE)}
        routes.update({k: Route(v) for k, v in pics.items()})
        code, folder, out, said = self.run_main(routes)
        self.assertEqual(code, 0, said)
        item = load_items(folder)[0]
        self.assertEqual(len(item.pictures), 4)
        self.assertEqual(item.pictures[1], ("images/i_001.jpg", 5, hashlib.sha256(b"\xff\xd8one").hexdigest()))
        self.assertEqual([len(r.hits) for r in routes.values()], [1, 1, 1, 1, 1])

    def test_a_refused_picture_stops_the_run_and_writes_nothing(self):
        routes = {"/1/55757-h/55757-h.htm": Route(PAGE), "/1/55757-h/images/cover.jpg": Route(b"\xff\xd8cover"),
                  "/1/55757-h/images/i_001.jpg": Route(b"", status=403)}
        code, folder, out, said = self.run_main(routes)
        self.assertEqual(code, 1)
        self.assertIn("nothing was written", said)
        self.assertEqual(json.loads(out.read_text()), {"items": [ROW]})
        self.assertEqual(len(routes["/1/55757-h/images/i_001.jpg"].hits), 1)


if __name__ == "__main__":
    unittest.main()
