from __future__ import annotations

import errno
import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest import mock

from codexlibre import __version__, fetch
from codexlibre.fetch import HttpListings, fetch_all, fetch_one
from codexlibre.resolve import Download, ListingError
from tests.support import Route, serve

BODY = b"PK" + bytes(range(256)) * 400                           # 102,402 bytes; passes the .epub first-bytes check
NAP = lambda s: None                                             # no real waiting in tests


def dl(url, bytes, sha256=None):
    return Download(item_id="x", title="X", section="s", shelf="Shelf",
                    dest=PurePosixPath("books/" + url.rsplit("/", 1)[1]), opens_in="koreader",
                    source="https://example.org/", rights="Public domain.", url=url, bytes=bytes, sha256=sha256)


def map_dl(url, bytes):
    return Download(item_id="map-M", title="M", section="maps", shelf="Region",
                    dest=PurePosixPath("maps/" + url.rsplit("/", 1)[1]), opens_in="organicmaps",
                    source="https://organicmaps.app/", rights="Map rights.", url=url, bytes=bytes)


class FetchTests(unittest.TestCase):
    def tmp(self):
        path = tempfile.mkdtemp(prefix="codexlibre-card-")
        self.addCleanup(shutil.rmtree, path, True)
        return Path(path)

    def setUp(self):
        self.card = self.tmp()
        fetch._last_request.clear()

    def test_broken_download_resumes(self):
        route = Route(BODY, cut_after=30_000, etag='"v1"'); base = serve(self, {"/b.epub": route})
        r = fetch_one(dl(base + "/b.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", BODY))
        self.assertEqual((route.hits[1].get("range"), route.hits[1].get("if-range")), ("bytes=30000-", '"v1"'))
        self.assertEqual(list(self.card.rglob("*.part*")), [])

    def test_changed_file_restarts_instead_of_resuming(self):
        new = b"PK" + bytes(reversed(BODY[2:])); route = Route(new, etag='"v2"'); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY[:30_000])
        Path(str(part) + ".tag").write_text('"v1"')                  # left by an earlier run, for an older version
        r = fetch_one(dl(base + "/b.epub", len(new)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", new))
        self.assertEqual(route.hits[0].get("if-range"), '"v1"')
        (self.card / "books/b.epub").unlink(); part.write_bytes(BODY[:30_000])    # a part with no saved tag
        fetch_one(dl(base + "/b.epub", len(new)), self.card, sleep=NAP)
        self.assertNotIn("range", route.hits[-1]); self.assertEqual((self.card / "books/b.epub").read_bytes(), new)

    def test_a_stop_between_dropping_the_old_part_and_writing_the_new_one_never_joins_versions(self):
        new = b"PK" + bytes(reversed(BODY[2:])); route = Route(new, etag='"v2"'); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY[:30_000])
        tag = Path(str(part) + ".tag"); tag.write_text('"v1"')            # an older version, half fetched
        real_open = open
        def stop_when_the_fresh_part_opens(file, mode="r", *a, **k):
            if str(file) == str(part) and mode == "wb":
                raise KeyboardInterrupt
            return real_open(file, mode, *a, **k)
        with mock.patch("codexlibre.fetch.open", stop_when_the_fresh_part_opens, create=True):
            with self.assertRaises(KeyboardInterrupt):
                fetch_one(dl(base + "/b.epub", len(new)), self.card, sleep=NAP)
        saved = tag.read_text() if tag.exists() else None
        old_bytes = part.exists() and part.read_bytes() == BODY[:30_000]
        self.assertFalse(saved == '"v2"' and old_bytes, "the new tag sits beside the old version's bytes")
        r = fetch_one(dl(base + "/b.epub", len(new)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", new))

    def test_a_206_from_another_version_starts_the_file_again(self):
        new = b"PK" + bytes(reversed(BODY[2:]))
        route = Route(new, etag='"v2"', ignore_if_range=True); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY[:30_000])
        Path(str(part) + ".tag").write_text('"v1"')
        r = fetch_one(dl(base + "/b.epub", len(new)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", new))
        self.assertEqual(len(route.hits), 2); self.assertIn("range", route.hits[0]); self.assertNotIn("range", route.hits[1])

    def test_a_map_whose_declared_size_is_not_the_listings_is_skipped(self):
        written = self.count_writes()
        base = serve(self, {"/M.mwm": Route(b"m" * 500)})
        r = fetch_one(map_dl(base + "/M.mwm", 400), self.card, sleep=NAP)
        self.assertEqual((r.status, written), ("skipped", [])); self.assertIn("listing", r.reason)
        self.assertEqual(list(self.card.rglob("M.mwm*")), [])

    def test_a_web_page_served_as_a_map_is_not_kept(self):
        page = b"\xef\xbb\xbf \r\n<!DOCTYPE HTML><html><body>Sign in</body></html>"
        base = serve(self, {"/M.mwm": Route(page, content_type="application/octet-stream")})
        r = fetch_one(map_dl(base + "/M.mwm", len(page)), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertIn("web page", r.reason)
        self.assertEqual(list(self.card.rglob("M.mwm*")), [])
        plain = b"\t<HTML lang=en>Error</HTML>"
        base = serve(self, {"/x.txt": Route(plain)})
        self.assertIn("web page", fetch_one(dl(base + "/x.txt", None), self.card, sleep=NAP).reason)

    def test_an_unpinned_book_far_larger_than_the_catalog_says_is_skipped(self):
        limit = 1000 + 1024 * 1024                                    # max(2 x 1000, 1000 + 1 MiB)
        routes = {"/big.epub": Route(b"PK", declared_length=limit + 1),   # only the length is read
                  "/edge.epub": Route(b"PK" + b"a" * (limit - 2))}
        base = serve(self, routes)
        r = fetch_one(dl(base + "/big.epub", 1000), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertIn("1000", r.reason)
        self.assertFalse((self.card / "books/big.epub").exists())
        self.assertEqual(fetch_one(dl(base + "/edge.epub", 1000), self.card, sleep=NAP).status, "fetched")

    def test_a_429_means_nothing_more_is_asked_of_that_host(self):
        routes = {"/1.bin": Route(b"", status=429), "/2.bin": Route(BODY), "/3.bin": Route(BODY)}
        base = serve(self, routes); other = serve(self, {"/o.bin": Route(BODY)})
        rs, why = fetch_all([dl(base + "/1.bin", 10), dl(base + "/2.bin", len(BODY)), dl(other + "/o.bin", len(BODY)),
                             dl(base + "/3.bin", len(BODY))], self.card, log=lambda m: None, sleep=NAP)
        self.assertEqual(([r.status for r in rs], why), (["skipped", "skipped", "fetched", "skipped"], ""))
        self.assertEqual([len(routes[p].hits) for p in ("/1.bin", "/2.bin", "/3.bin")], [1, 0, 0])
        self.assertIn("429", rs[0].reason); self.assertIn("slow down", rs[1].reason); self.assertIn("again later", rs[3].reason)

    def test_three_failures_in_a_row_from_one_host_end_its_requests(self):
        routes = {"/1.bin": Route(b"", status=503), "/2.bin": Route(b"", status=403),
                  "/3.bin": Route(BODY, cut_after=10, cut_every_time=True), "/4.bin": Route(BODY), "/5.bin": Route(BODY)}
        base = serve(self, routes)
        rs, _ = fetch_all([dl(base + "/%d.bin" % n, len(BODY)) for n in range(1, 6)], self.card, log=lambda m: None, sleep=NAP)
        self.assertEqual([r.status for r in rs], ["skipped"] * 5)
        self.assertEqual([len(routes["/%d.bin" % n].hits) for n in range(1, 6)], [fetch.ATTEMPTS, 1, fetch.ATTEMPTS, 0, 0])
        self.assertIn("not answering", rs[3].reason)

    def test_a_missing_file_between_failures_does_not_end_a_hosts_requests(self):
        plan = [503, 404, 503, 200, 503, 503, 200]
        routes = {"/%d.bin" % n: Route(BODY if s == 200 else b"", status=s) for n, s in enumerate(plan, 1)}
        base = serve(self, routes)
        rs, _ = fetch_all([dl(base + "/%d.bin" % n, len(BODY)) for n in range(1, 8)], self.card, log=lambda m: None, sleep=NAP)
        self.assertEqual([r.status for r in rs], ["skipped", "skipped", "skipped", "fetched", "skipped", "skipped", "fetched"])
        self.assertEqual(len(routes["/7.bin"].hits), 1)

    def test_refusal_is_skipped_and_not_retried(self):
        for code in (401, 403, 404, 410, 429, 451):
            route = Route(b"", status=code); base = serve(self, {"/x.bin": route})
            r = fetch_one(dl(base + "/x.bin", 10), self.card, sleep=NAP)
            self.assertEqual((r.status, len(route.hits)), ("skipped", 1)); self.assertIn(str(code), r.reason)

    def test_short_file_is_discarded(self):
        base = serve(self, {"/s.bin": Route(BODY[:500], declared_length=len(BODY))})   # the server lies about the length every time
        r = fetch_one(dl(base + "/s.bin", len(BODY)), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertFalse((self.card / "books/s.bin").exists())

    def test_web_page_instead_of_file_is_discarded(self):
        page = b"<html>Sign in to Wi-Fi</html>"                      # served with a type that claims to be the book
        base = serve(self, {"/p.epub": Route(page, content_type="application/epub+zip")})
        r = fetch_one(dl(base + "/p.epub", None), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertIn("web page", r.reason)
        self.assertEqual([p for p in self.card.rglob("p.epub") if p.is_file()], [])

    def test_checksum_mismatch_is_discarded(self):
        base = serve(self, {"/c.bin": Route(BODY)})
        r = fetch_one(dl(base + "/c.bin", len(BODY), sha256="0" * 64), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertFalse((self.card / "books/c.bin").exists())

    def test_rerun_skips_complete_files(self):
        route = Route(BODY); base = serve(self, {"/r.bin": route}); d = dl(base + "/r.bin", len(BODY))
        fetch_one(d, self.card, sleep=NAP); again = fetch_one(d, self.card, sleep=NAP)
        self.assertEqual((again.status, len(route.hits)), ("present", 1))

    def test_unpinned_file_on_the_card_is_not_fetched_again_when_sizes_differ(self):
        route = Route(BODY); base = serve(self, {"/n.epub": route})
        (self.card / "books").mkdir(); (self.card / "books/n.epub").write_bytes(BODY[:5000])
        r = fetch_one(dl(base + "/n.epub", len(BODY)), self.card, sleep=NAP)    # the catalog's size is stale
        self.assertEqual((r.status, r.bytes, len(route.hits)), ("present", 5000, 0))

    def test_pinned_file_of_the_right_size_and_the_wrong_content_is_fetched_again(self):
        route = Route(BODY); base = serve(self, {"/p.epub": route})
        (self.card / "books").mkdir(); (self.card / "books/p.epub").write_bytes(b"PK" + b"z" * (len(BODY) - 2))
        r = fetch_one(dl(base + "/p.epub", len(BODY), sha256=hashlib.sha256(BODY).hexdigest()), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/p.epub").read_bytes()), ("fetched", BODY))

    def test_card_write_error_stops_cleanly(self):
        for code, words in ((errno.ENOSPC, "the card is full"), (errno.EIO, "stopped taking writes"), (errno.EFBIG, "exFAT")):
            with self.subTest(code=code):
                card = self.tmp(); base = serve(self, {"/1.bin": Route(BODY), "/2.bin": Route(BODY)})
                real, calls = fetch._write, []
                def third_write_is_the_last(handle, chunk):          # file 1 is two chunks; file 2 dies on its second
                    calls.append(1)
                    if len(calls) > 3: raise OSError(code, os.strerror(code))
                    real(handle, chunk)
                with mock.patch("codexlibre.fetch._write", third_write_is_the_last):
                    rs, why = fetch_all([dl(base + "/1.bin", len(BODY)), dl(base + "/2.bin", len(BODY))], card,
                                        log=lambda m: None, sleep=NAP)
                self.assertEqual([r.status for r in rs], ["fetched", "skipped"]); self.assertIn(words, why); self.assertIn(words, rs[1].reason)

    def test_client_names_itself(self):
        route = Route(BODY); base = serve(self, {"/u.bin": route})
        fetch_one(dl(base + "/u.bin", len(BODY)), self.card, sleep=NAP)
        self.assertEqual(route.hits[0]["user-agent"], "codex-libre/" + __version__)

    def test_file_on_card_is_what_was_served(self):
        served = b"%PDF-1.4 " + BODY; base = serve(self, {"/w.pdf": Route(served)})
        fetch_one(dl(base + "/w.pdf", len(served)), self.card, sleep=NAP)
        self.assertEqual((self.card / "books/w.pdf").read_bytes(), served)

    # Beyond the pinned scenarios.

    def test_redirect_to_a_refused_address_is_never_requested(self):
        route = Route(b"", status=302, location="http://other-host.invalid/x"); base = serve(self, {"/go.bin": route})
        r = fetch_one(dl(base + "/go.bin", 10), self.card, sleep=NAP)       # the network guard fails the test on any connection
        self.assertEqual((r.status, len(route.hits)), ("skipped", 1))
        self.assertIn(base + "/go.bin", r.reason); self.assertIn("http://other-host.invalid/x", r.reason)

    def test_listing_redirect_to_a_refused_address_is_refused(self):
        route = Route(b"", status=302, location="http://other-host.invalid/x"); base = serve(self, {"/l/": route})
        with self.assertRaises(ListingError):
            HttpListings(sleep=NAP).get(base + "/l/")
        self.assertIsNone(HttpListings(sleep=NAP).size(base + "/l/")); self.assertEqual(len(route.hits), 2)

    def test_a_redirect_to_an_allowed_address_is_followed(self):
        routes = {"/a.bin": Route(b"", status=302), "/b.bin": Route(BODY)}
        base = serve(self, routes)
        routes["/a.bin"].location = base + "/b.bin"                  # the routes dict is shared with the server
        r = fetch_one(dl(base + "/a.bin", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, len(routes["/b.bin"].hits)), ("fetched", 1))

    def test_416_drops_the_part_and_starts_again_once(self):
        route = Route(BODY, etag='"v1"'); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY + b"extra")
        Path(str(part) + ".tag").write_text('"v1"')
        r = fetch_one(dl(base + "/b.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", BODY))
        self.assertEqual(len(route.hits), 2); self.assertIn("range", route.hits[0]); self.assertNotIn("range", route.hits[1])

    def test_416_on_a_fresh_request_is_a_skip(self):
        route = Route(b"", status=416); base = serve(self, {"/x.bin": route})
        r = fetch_one(dl(base + "/x.bin", 10), self.card, sleep=NAP)
        self.assertEqual((r.status, len(route.hits)), ("skipped", 1)); self.assertIn("416", r.reason)

    def test_resumed_file_that_ends_short_is_not_kept(self):
        route = Route(BODY, etag='"v1"', cut_after=20_000, cut_every_time=True); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY[:10_000])
        Path(str(part) + ".tag").write_text('"v1"')
        r = fetch_one(dl(base + "/b.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertFalse((self.card / "books/b.epub").exists())
        self.assertEqual(len(route.hits), 3)

    def test_server_errors_are_retried_then_skipped(self):
        route = Route(b"", status=503); base = serve(self, {"/e.bin": route})
        r = fetch_one(dl(base + "/e.bin", 10), self.card, sleep=NAP)
        self.assertEqual((r.status, len(route.hits)), ("skipped", fetch.ATTEMPTS))

    def test_unpinned_file_is_checked_against_what_the_server_declared(self):
        newer = BODY + b"more"                                       # the catalog's size is out of date
        base = serve(self, {"/n.epub": Route(newer)})
        r = fetch_one(dl(base + "/n.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/n.epub").read_bytes()), ("fetched", newer))

    def test_wrong_kind_of_file_is_discarded(self):
        base = serve(self, {"/z.pdf": Route(BODY)})                  # starts "PK", not "%PDF"
        r = fetch_one(dl(base + "/z.pdf", len(BODY)), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertIn(".pdf", r.reason)
        self.assertEqual(list(self.card.rglob("z.pdf*")), [])

    def test_unsafe_destination_is_skipped(self):
        d = dl("http://127.0.0.1:9/q.bin", 1)
        for bad in ("../escape.bin", "a/../b.bin", "a\\b.bin"):
            r = fetch_one(Download(**{**d.__dict__, "dest": PurePosixPath(bad)}), self.card, sleep=NAP)
            self.assertEqual(r.status, "skipped")

    def test_address_that_is_not_allowed_is_skipped_without_a_request(self):
        r = fetch_one(dl("http://example.org/a.bin", 1), self.card, sleep=NAP)    # the guard fails the test on a connection
        self.assertEqual(r.status, "skipped")

    def test_local_file_is_copied_with_the_same_checks(self):
        src = self.tmp() / "src.epub"; src.write_bytes(BODY)
        d = Download(item_id="l", title="L", section="s", shelf="S", dest=PurePosixPath("books/l.epub"),
                     opens_in="koreader", source="https://example.org/", rights="Ours.", local=src, bytes=len(BODY))
        self.assertEqual(fetch_one(d, self.card, sleep=NAP).status, "fetched")
        self.assertEqual((self.card / "books/l.epub").read_bytes(), BODY)
        bad = Download(**{**d.__dict__, "sha256": "0" * 64, "dest": PurePosixPath("books/m.epub")})
        self.assertEqual(fetch_one(bad, self.card, sleep=NAP).status, "skipped")
        self.assertFalse((self.card / "books/m.epub").exists())

    def test_requests_to_one_host_are_a_second_apart(self):
        base = serve(self, {"/p.bin": Route(BODY), "/q.bin": Route(BODY)}); waits = []
        fetch_one(dl(base + "/p.bin", len(BODY)), self.card, sleep=waits.append)
        fetch_one(dl(base + "/q.bin", len(BODY)), self.card, sleep=waits.append)
        self.assertTrue(waits and 0 < waits[-1] <= 1.0)

    # Limits, redirects, pacing, card errors, damaged tags.

    def count_writes(self):
        written = []
        real = fetch._write
        patcher = mock.patch("codexlibre.fetch._write", lambda h, c: (written.append(len(c)), real(h, c))[1])
        patcher.start(); self.addCleanup(patcher.stop)
        return written

    def test_pinned_file_never_writes_past_the_catalog_size(self):
        written = self.count_writes()
        base = serve(self, {"/big.bin": Route(b"a" * 300_000, unframed=True)})
        r = fetch_one(dl(base + "/big.bin", 1000, sha256="0" * 64), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertLessEqual(sum(written), 1000)
        self.assertEqual(list(self.card.rglob("big.bin*")), [])

    def test_pinned_file_whose_declared_size_differs_is_skipped_before_writing(self):
        written = self.count_writes()
        base = serve(self, {"/big.bin": Route(b"a" * 300_000)})
        r = fetch_one(dl(base + "/big.bin", 1000, sha256="0" * 64), self.card, sleep=NAP)
        self.assertEqual((r.status, written), ("skipped", [])); self.assertIn("300000 bytes", r.reason); self.assertIn("1000", r.reason)

    def test_unframed_unpinned_file_is_skipped_before_writing(self):
        written = self.count_writes()
        base = serve(self, {"/u.epub": Route(BODY, unframed=True)})
        r = fetch_one(dl(base + "/u.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, written), ("skipped", [])); self.assertIn("did not say how big", r.reason)

    def test_unframed_pinned_file_cut_cleanly_is_not_kept(self):
        base = serve(self, {"/c.epub": Route(BODY[:5000], unframed=True)})
        r = fetch_one(dl(base + "/c.epub", len(BODY), sha256=hashlib.sha256(BODY).hexdigest()), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertFalse((self.card / "books/c.epub").exists())

    def test_part_longer_than_the_limit_is_removed_and_the_file_starts_again(self):
        route = Route(BODY, etag='"v1"'); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(b"PK" * 100_000)
        Path(str(part) + ".tag").write_text('"v1"')
        r = fetch_one(dl(base + "/b.epub", len(BODY), sha256=hashlib.sha256(BODY).hexdigest()), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", BODY))
        self.assertNotIn("range", route.hits[0])

    def test_308_is_followed(self):
        routes = {"/a.bin": Route(b"", status=308), "/b.bin": Route(BODY)}
        base = serve(self, routes); routes["/a.bin"].location = base + "/b.bin"
        r = fetch_one(dl(base + "/a.bin", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, len(routes["/b.bin"].hits)), ("fetched", 1))

    def test_redirect_loop_is_skipped_as_too_many_redirects(self):
        routes = {"/loop": Route(b"", status=302)}
        base = serve(self, routes); routes["/loop"].location = base + "/loop"
        r = fetch_one(dl(base + "/loop", 10), self.card, sleep=NAP)
        self.assertEqual(r.status, "skipped"); self.assertIn("too many redirects", r.reason); self.assertNotIn("refusal", r.reason)

    def test_a_redirect_hop_waits_its_second(self):
        routes = {"/a.bin": Route(b"", status=302), "/b.bin": Route(BODY)}
        base = serve(self, routes); routes["/a.bin"].location = base + "/b.bin"; waits = []
        fetch_one(dl(base + "/a.bin", len(BODY)), self.card, sleep=waits.append)
        self.assertEqual(len(waits), 1); self.assertTrue(0 < waits[0] <= 1.0)     # none for the first request, one for the hop

    def test_a_different_host_does_not_wait_on_another_hosts_clock(self):
        one = serve(self, {"/p.bin": Route(BODY)}); two = serve(self, {"/q.bin": Route(BODY)}); waits = []
        fetch_one(dl(one + "/p.bin", len(BODY)), self.card, sleep=waits.append)
        fetch_one(dl(two + "/q.bin", len(BODY)), self.card, sleep=waits.append)
        self.assertEqual(waits, [])

    def test_card_error_while_checking_a_present_file_stops_cleanly(self):
        d = dl("http://127.0.0.1:9/present.bin", 5)
        (self.card / "books").mkdir(); (self.card / "books/present.bin").write_bytes(b"12345")
        real = os.stat
        def broken(path, *a, **k):
            if str(path).endswith("present.bin"): raise OSError(errno.EIO, "Input/output error")
            return real(path, *a, **k)
        with mock.patch("codexlibre.fetch.os.stat", broken):
            rs, why = fetch_all([d], self.card, log=lambda m: None, sleep=NAP)
        self.assertEqual(rs[0].status, "skipped"); self.assertIn("stopped taking writes", why)

    def test_card_error_while_sizing_the_finished_part_stops_cleanly(self):
        base = serve(self, {"/f.bin": Route(BODY)}); real = os.stat
        def broken(path, *a, **k):
            if str(path).endswith("f.bin.part") and k == {} and broken.armed: raise OSError(errno.EIO, "Input/output error")
            return real(path, *a, **k)
        broken.armed = False
        real_check = fetch._check_and_keep
        def arm_then_check(*a):
            broken.armed = True
            return real_check(*a)
        with mock.patch("codexlibre.fetch.os.stat", broken), mock.patch("codexlibre.fetch._check_and_keep", arm_then_check):
            rs, why = fetch_all([dl(base + "/f.bin", len(BODY))], self.card, log=lambda m: None, sleep=NAP)
        self.assertEqual(rs[0].status, "skipped"); self.assertIn("stopped taking writes", why)

    def test_damaged_tag_file_means_no_tag(self):
        route = Route(BODY, etag='"v1"'); base = serve(self, {"/b.epub": route})
        part = self.card / "books/b.epub.part"; part.parent.mkdir(parents=True); part.write_bytes(BODY[:30_000])
        Path(str(part) + ".tag").write_text('"v1"\nX-Evil: 1')
        r = fetch_one(dl(base + "/b.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", BODY))
        self.assertNotIn("range", route.hits[0]); self.assertNotIn("if-range", route.hits[0])

    def test_a_tag_that_could_not_be_read_back_is_never_saved(self):
        route = Route(BODY, etag='"a\x01b"', cut_after=30_000); base = serve(self, {"/b.epub": route})
        r = fetch_one(dl(base + "/b.epub", len(BODY)), self.card, sleep=NAP)
        self.assertEqual((r.status, (self.card / "books/b.epub").read_bytes()), ("fetched", BODY))
        self.assertNotIn("range", route.hits[1])


class HttpListingsTests(unittest.TestCase):
    def test_listing_is_read_and_sized(self):
        page = b"<a href='x'>x</a>" * 10
        base = serve(self, {"/l/": Route(page, content_type="text/html")}); listings = HttpListings(sleep=NAP)
        self.assertEqual(listings.get(base + "/l/"), page); self.assertEqual(listings.size(base + "/l/"), len(page))

    def test_listing_names_the_client(self):
        route = Route(b"ok"); base = serve(self, {"/l/": route})
        HttpListings(sleep=NAP).get(base + "/l/")
        self.assertEqual(route.hits[0]["user-agent"], "codex-libre/" + __version__)

    def test_oversized_listing_is_refused(self):
        base = serve(self, {"/big/": Route(b"a" * (fetch.LISTING_MAX + 1))})
        with self.assertRaises(ListingError):
            HttpListings(sleep=NAP).get(base + "/big/")

    def test_listing_at_the_limit_is_read(self):
        base = serve(self, {"/edge/": Route(b"a" * fetch.LISTING_MAX)})
        self.assertEqual(len(HttpListings(sleep=NAP).get(base + "/edge/")), fetch.LISTING_MAX)

    def test_refused_listing_raises_listing_error(self):
        base = serve(self, {"/gone/": Route(b"", status=403)})
        with self.assertRaises(ListingError):
            HttpListings(sleep=NAP).get(base + "/gone/")

    def test_size_is_none_on_any_failure_and_never_raises(self):
        base = serve(self, {"/gone/": Route(b"", status=403)}); listings = HttpListings(sleep=NAP)
        self.assertIsNone(listings.size(base + "/gone/")); self.assertIsNone(listings.size(base + "/missing/"))
        self.assertIsNone(listings.size("http://127.0.0.1:1/never"))      # nothing listens there
        self.assertIsNone(listings.size("http://example.org/not-allowed"))

    def test_listing_requests_carry_a_timeout(self):
        base = serve(self, {"/l/": Route(b"ok")}); seen = []
        listings = HttpListings(timeout=7, sleep=NAP); real = listings.opener.open
        listings.opener.open = lambda req, timeout=None: (seen.append(timeout), real(req, timeout=timeout))[1]
        listings.get(base + "/l/"); listings.size(base + "/l/")
        self.assertEqual(seen, [7, 7])

    def test_file_requests_carry_a_timeout(self):
        base = serve(self, {"/t.bin": Route(BODY)}); seen = []
        real_open = fetch._opener
        def spy(*a):
            opener = real_open(*a); inner = opener.open
            opener.open = lambda req, timeout=None: (seen.append(timeout), inner(req, timeout=timeout))[1]
            return opener
        card = Path(tempfile.mkdtemp(prefix="codexlibre-card-")); self.addCleanup(shutil.rmtree, str(card), True)
        with mock.patch("codexlibre.fetch._opener", spy):
            fetch_one(dl(base + "/t.bin", len(BODY)), card, timeout=9, sleep=NAP)
        self.assertEqual(seen, [9])


if __name__ == "__main__":
    unittest.main()
