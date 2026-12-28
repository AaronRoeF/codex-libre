"""Maintainer tool: a book that is a web page with pictures becomes a catalog row.

Some books have no single file that carries their pictures. Their publisher
keeps a page and a folder of pictures beside it. This tool reads the page,
finds every picture the page names, reads each once for its size and
checksum, and writes them into the book's row in the catalog.

    python3 tools/page_rows.py --catalog catalog/items/rebuild.json \
        --id pg-art-of-paper-making --file pg55757.html \
        --page https://gutenberg.pglaf.org/5/5/7/5/55757/55757-h/55757-h.htm

The row must already be in the catalog file. Its title, shelf, source and
rights stay as they are. The row is written only when the page and every
picture were read; a run that stops changes nothing.

Rules this tool keeps are those of tools/shelf_rows.py: it names itself, it
asks one thing at a time at least a second apart, any 4xx answer stops the
run, and it sends no login. It saves nothing but the row.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import date
from html.parser import HTMLParser
from typing import Callable, List, Optional, Tuple
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from codexlibre.catalog import PICTURE_TYPES, allowed_url, picture_path_ok  # noqa: E402
import shelf_rows  # noqa: E402
from shelf_rows import Failed, Refused  # noqa: E402


class _Links(HTMLParser):
    """Every address a page shows a picture from or links to: img src, and any href."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: List[str] = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value and ((tag == "img" and name == "src") or name == "href"):
                self.found.append(value.strip())

    handle_startendtag = handle_starttag


def picture_paths(page: bytes) -> Tuple[List[str], List[str]]:
    """(the pictures a page names inside its own folder, the picture addresses that cannot be listed).

    A picture address is one that ends in a picture type. One the catalog
    cannot hold (it leaves the folder, names another site, or has a
    character a file name on the card should not) goes in the second list,
    and the maintainer decides. Each picture is listed once, in page order.
    """
    parser = _Links()
    parser.feed(page.decode("utf-8", "replace"))
    paths: List[str] = []
    odd: List[str] = []
    seen = set()
    for raw in parser.found:
        address = raw.split("#")[0].split("?")[0]
        if not address.lower().endswith(PICTURE_TYPES):
            continue
        if urlsplit(address).scheme or address.startswith("//") or not picture_path_ok(address):
            if raw not in odd:
                odd.append(raw)
            continue
        if address.lower() not in seen:
            seen.add(address.lower())
            paths.append(address)
    return paths, odd


def page_row(row: dict, page_url: str, file: str, page: bytes, pictures: List[Tuple[str, int, str]], checked: str) -> dict:
    """The row for a pictured book: the old row's words, the page pinned, each picture pinned."""
    out = {k: v for k, v in row.items() if k not in ("unpinned", "path", "pictures")}
    out.update(checked=checked, url=page_url, file=file, bytes=len(page), sha256=hashlib.sha256(page).hexdigest(),
               pictures={"base": page_url.rsplit("/", 1)[0] + "/",
                         "files": [{"file": p, "bytes": n, "sha256": h} for p, n, h in pictures]})
    return out


def read_page(url: str) -> bytes:
    time.sleep(shelf_rows.PAUSE)
    return shelf_rows._fetch(url, lambda resp: resp.read())


def make_row(row: dict, page_url: str, file: str, checked: str, say: Callable[[str], None],
             read_page=read_page, read_once=None) -> dict:
    """Read the page and its pictures. Refused or Failed pass through; ValueError names a picture that cannot be listed."""
    read_once = read_once or shelf_rows.read_once
    page = read_page(page_url)
    paths, odd = picture_paths(page)
    if odd:
        raise ValueError("the page names %d picture(s) the catalog cannot list, the first is %s" % (len(odd), odd[0]))
    if not paths:
        raise ValueError("the page names no picture in its own folder")
    base = page_url.rsplit("/", 1)[0] + "/"
    pictures = []
    for n, path in enumerate(paths, 1):
        digest, size = read_once(base + path)
        if size == 0:
            raise ValueError("the picture %s is empty" % path)
        pictures.append((path, size, digest))
        if n % 20 == 0 or n == len(paths):
            say("  %d of %d pictures read" % (n, len(paths)))
    return page_row(row, page_url, file, page, pictures, checked)


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Make a catalog row for a book that is a web page with pictures.")
    p.add_argument("--catalog", required=True, help="the catalog file that holds the row")
    p.add_argument("--id", required=True, help="the row's id")
    p.add_argument("--page", required=True, help="the address of the book's page")
    p.add_argument("--file", required=True, help="the page's name on the card, ending in .html")
    args = p.parse_args(argv)
    if not allowed_url(args.page):
        print("The page must be an https address.", file=sys.stderr)
        return 2
    with open(args.catalog, encoding="utf-8") as f:
        doc = json.load(f)
    where = [n for n, r in enumerate(doc["items"]) if r.get("id") == args.id]
    if len(where) != 1:
        print("%s holds %d rows with the id %s; it must hold one." % (args.catalog, len(where), args.id), file=sys.stderr)
        return 2
    try:
        row = make_row(doc["items"][where[0]], args.page, args.file, date.today().isoformat(), print)
    except (Refused, Failed, ValueError) as e:
        print("Stopped, and nothing was written: %s." % e, file=sys.stderr)
        return 1
    doc["items"][where[0]] = row
    shelf_rows.write_rows(doc["items"], args.catalog)
    total = row["bytes"] + sum(f["bytes"] for f in row["pictures"]["files"])
    print("%s: the page and %d pictures, %d bytes in all." % (args.id, len(row["pictures"]["files"]), total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
