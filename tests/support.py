"""Shared test helpers."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent


def tmp_catalog(testcase, items=(), regions=None, readers=None, sources=None) -> Path:
    """Write a catalog folder in a temp dir the test case removes."""
    root = Path(tempfile.mkdtemp(prefix="codexlibre-"))
    testcase.addCleanup(shutil.rmtree, str(root), True)
    (root / "items").mkdir()
    (root / "items" / "items.json").write_text(json.dumps({"items": list(items)}))
    for folder, files in (("regions", regions or {}), ("readers", readers or {})):
        (root / folder).mkdir()
        for name, body in files.items():
            (root / folder / (name + ".json")).write_text(json.dumps(body))
    if sources is not None:
        (root / "sources.json").write_text(json.dumps(sources))
    return root


def fixture(name: str) -> bytes:
    """A recorded (or hand-made) listing from tests/fixtures."""
    return (ROOT / "tests" / "fixtures" / name).read_bytes()


class FakeListings:
    """Listings with canned pages. A URL not in `pages` cannot be read."""

    def __init__(self, pages, sizes=None):
        from codexlibre.resolve import ListingError
        self._error = ListingError
        self.pages = dict(pages)
        self.sizes = dict(sizes or {})
        self.requested = []

    def get(self, url):
        self.requested.append(url)
        if url not in self.pages:
            raise self._error("no page for %s" % url)
        return self.pages[url]

    def size(self, url):
        return self.sizes.get(url)


@dataclass
class Route:
    """One address on the loopback server. `hits` holds the request headers
    (lower-case names) of every request it has seen."""
    body: bytes
    status: int = 200
    content_type: str = "application/octet-stream"
    cut_after: Optional[int] = None          # close the connection after this many bytes, first request only
    declared_length: Optional[int] = None    # announce this length, ignore Range, send only body
    etag: Optional[str] = None
    location: Optional[str] = None           # sent as Location (for a redirect status)
    cut_every_time: bool = False             # apply cut_after to every request, not just the first
    unframed: bool = False                   # send no Content-Length; the body ends when the connection closes
    ignore_if_range: bool = False            # answer a Range with 206 even when If-Range names another version
    hits: List[Dict[str, str]] = field(default_factory=list)


_RANGE = re.compile(r"bytes=(\d+)-")


def serve(testcase, routes: Dict[str, Route]) -> str:
    """Start a server on 127.0.0.1 and return its base URL. The test case
    shuts it down and joins its thread."""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self, head_only):
            route = routes.get(self.path.split("?")[0])
            if route is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with lock:
                route.hits.append({k.lower(): v for k, v in self.headers.items()})
                first = len(route.hits) == 1
            body, status, start = route.body, route.status, 0
            headers = [("Content-Type", route.content_type)]
            if route.etag:
                headers.append(("ETag", route.etag))
            if route.location:
                headers.append(("Location", route.location))
            length = len(body)
            if route.declared_length is not None:
                length = route.declared_length
            elif status == 200 and self.headers.get("Range"):
                m = _RANGE.fullmatch(self.headers["Range"])
                same = route.ignore_if_range or self.headers.get("If-Range") in (None, route.etag)
                if m and same:
                    start = int(m.group(1))
                    if start >= len(body):
                        status, body, length = 416, b"", 0
                        headers.append(("Content-Range", "bytes */%d" % len(route.body)))
                    else:
                        status, body = 206, body[start:]
                        length = len(body)
                        headers.append(("Content-Range", "bytes %d-%d/%d" % (start, len(route.body) - 1, len(route.body))))
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            if not route.unframed:
                self.send_header("Content-Length", str(length))
            self.end_headers()
            if head_only:
                return
            if route.cut_after is not None and (first or route.cut_every_time):
                body = body[:route.cut_after]
            self.wfile.write(body)
            self.wfile.flush()

        def do_GET(self):
            self._answer(False)

        def do_HEAD(self):
            self._answer(True)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()

    def stop():
        server.shutdown()
        server.server_close()
        thread.join(5)

    testcase.addCleanup(stop)
    return "http://127.0.0.1:%d" % server.server_address[1]
