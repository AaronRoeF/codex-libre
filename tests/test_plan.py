from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path, PurePosixPath

from codexlibre.plan import FOUR_GB, confirm, human, render, size_report
from codexlibre.resolve import Download, Skip


def d(item_id, section, size, sha256=None):
    return Download(item_id=item_id, title=item_id.title(), section=section, shelf="Shelf",
                    dest=PurePosixPath("books/" + item_id), opens_in="koreader",
                    source="https://example.org/", rights="Public domain.",
                    url="https://example.org/" + item_id, bytes=size, sha256=sha256)


class PlanTests(unittest.TestCase):
    def tmp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return Path(t.name)

    def test_report_totals_per_section(self):
        r = size_report([d("a", "hunt", 10), d("b", "hunt", 5), d("m", "maps", 100)], self.tmp(), 900)
        self.assertEqual([(x.section, x.items, x.bytes) for x in r.rows if x.items], [("maps", 1, 100), ("hunt", 2, 15)])
        self.assertEqual(r.total_bytes, 115)
        self.assertRegex(render(r, "tiny", "palma", []), r"(?m)^\s*total\s+3\s+115 B")

    def test_unknown_sizes_are_listed(self):
        r = size_report([d("a", "hunt", None), d("b", "hunt", 5)], self.tmp(), 900)
        self.assertEqual(r.unknown, ("a",))
        self.assertIn("1 item has no size yet", render(r, "t", "p", []))

    def test_no_yes_means_no_download(self):
        r = size_report([d("a", "hunt", 5)], self.tmp(), 900)
        for typed in ("", "n", "maybe"):
            self.assertFalse(confirm(r, False, io.StringIO(typed + "\n"), io.StringIO()))
        self.assertFalse(confirm(r, False, io.StringIO(""), io.StringIO()))      # input closed: no
        self.assertTrue(confirm(r, False, io.StringIO("y\n"), io.StringIO()))
        self.assertTrue(confirm(r, True, io.StringIO(""), io.StringIO()))

    def test_yes_is_y_or_yes_in_any_case(self):
        r = size_report([d("a", "hunt", 5)], self.tmp(), 900)
        for typed in ("y", "Y", "yes", " YES ", "Yes\n"):
            self.assertTrue(confirm(r, False, io.StringIO(typed + "\n"), io.StringIO()), typed)
        for typed in ("yy", "yeah", "ye", "no"):
            self.assertFalse(confirm(r, False, io.StringIO(typed + "\n"), io.StringIO()), typed)

    def test_prompt_names_the_size_needed(self):
        out = io.StringIO()
        confirm(size_report([d("a", "hunt", 1536)], self.tmp(), 9000), False, io.StringIO("n\n"), out)
        self.assertIn("Download 1.5 KB to this card? [y/N] ", out.getvalue())

    def test_pack_that_does_not_fit_is_refused(self):
        r = size_report([d("a", "maps", 950)], self.tmp(), 900)
        self.assertFalse(r.fits)
        self.assertIn("50 B more than the card has free", render(r, "t", "p", []))
        self.assertFalse(confirm(r, True, io.StringIO("y\n"), io.StringIO()))    # a yes can't override it

    def test_files_already_on_the_card_are_not_counted(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a").write_bytes(b"x" * 600)
        r = size_report([d("a", "hunt", 600), d("b", "hunt", 300)], card, 350)
        self.assertEqual((r.total_bytes, r.needed_bytes, r.fits), (900, 300, True))
        self.assertIn("already on the card", render(r, "t", "p", []))

    def test_a_file_of_another_size_or_unknown_size_is_still_needed(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a").write_bytes(b"x" * 599)          # pinned, and not the catalog's size
        r = size_report([d("a", "hunt", 600, sha256="a" * 64), d("b", "hunt", None)], card, 900)
        self.assertEqual((r.needed_bytes, r.unknown), (600, ("b",)))

    def test_an_unpinned_file_on_the_card_counts_whatever_its_size(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a").write_bytes(b"x" * 599)          # the catalog says 600
        (card / "books/m").write_bytes(b"map")              # no size was listed
        r = size_report([d("a", "hunt", 600), d("m", "maps", None)], card, 0)
        self.assertEqual((r.needed_bytes, r.unknown, r.total_bytes, r.fits), (0, (), 602, True))

    def test_a_web_page_at_a_files_name_is_not_on_the_card(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a.epub").write_bytes(b"\xef\xbb\xbf \n<!DOCTYPE HTML><p>Sign in</p>")
        (card / "books/b.epub").write_bytes(b"")
        r = size_report([d("a.epub", "hunt", 600), d("b.epub", "hunt", 7)], card, 900)
        self.assertEqual(r.needed_bytes, 607)

    def test_bytes_in_a_part_count_against_what_is_needed(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a.part").write_bytes(b"x" * 900)
        r = size_report([d("a", "hunt", 1000)], card, 500)
        self.assertEqual((r.total_bytes, r.needed_bytes, r.fits), (1000, 100, True))
        self.assertIn("Still to download: 100 B.", render(r, "t", "p", []))
        (card / "books/a.part").write_bytes(b"x" * 1200)
        self.assertEqual(size_report([d("a", "hunt", 1000)], card, 0).needed_bytes, 0)   # never below zero

    def test_a_file_to_check_again_is_needed_even_at_the_right_size(self):
        card = self.tmp()
        (card / "books").mkdir()
        (card / "books/a").write_bytes(b"x" * 600)
        dl = d("a", "hunt", 600, sha256="a" * 64)
        self.assertEqual(size_report([dl], card, 900).needed_bytes, 0)
        self.assertEqual(size_report([dl], card, 900, recheck={"books/a"}).needed_bytes, 600)

    def test_a_refused_path_does_not_crash_the_report(self):
        bad = Download(item_id="x", title="X", section="hunt", shelf="s", dest=PurePosixPath("../x"),
                       opens_in="koreader", source="s", rights="r", url="https://example.org/x", bytes=7)
        r = size_report([bad], self.tmp(), 900)
        self.assertEqual(r.needed_bytes, 7)

    def test_items_over_4gb_are_warned(self):
        r = size_report([d("big", "look-up", FOUR_GB + 1)], self.tmp(), 10 * FOUR_GB)
        self.assertEqual(r.over_4gb, ("big",))
        self.assertIn("exFAT", render(r, "t", "p", []))
        self.assertIn("over 4 GB: big.", render(r, "t", "p", []))       # the line names the item

    def test_skips_are_listed_with_reasons(self):
        r = size_report([d("a", "hunt", 5)], self.tmp(), 900)
        text = render(r, "t", "p", [Skip("m1", "Map One", "Not in the listing.")])
        self.assertIn("Map One", text)
        self.assertIn("Not in the listing.", text)
        self.assertNotIn("\u2014", text)

    def test_human_sizes(self):
        self.assertEqual([human(n) for n in (0, 115, 1023, 1536, 1024 ** 2, 590 * 1024 ** 2, 3 * 1024 ** 3)],
                         ["0 B", "115 B", "1023 B", "1.5 KB", "1.0 MB", "590.0 MB", "3.0 GB"])


if __name__ == "__main__":
    unittest.main()
