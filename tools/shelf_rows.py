"""Maintainer tool: one commit of a book collection becomes catalog rows.

The build never calls GitHub's API. A maintainer runs this per commit and
checks the file in. The command reads the collection's file list once,
then reads each file once to take its checksum and exact size. It saves
nothing but the rows.

    python3 tools/shelf_rows.py --repo XyraSinclair/SHTF --ref COMMIT \
        --prefix kindle-ready/ --out catalog/items/shtf.json

The output file is the catalog file in its final form and is valid after
every step. Rows that carry a checksum are kept as they are. Rows not yet
read say "not yet pinned". If a host refuses or keeps failing, the tool
stops and the file stays valid. Run the same command again, on any later
day, to pin the rest.

Rules this tool keeps:
- The client names itself codex-libre/<version>. It never poses as a browser.
- One request at a time, at least one second apart.
- Any 4xx answer stops the run. It is an answer. The tool never retries
  and never tries another route to the same file. A 5xx answer or a network
  error is retried a few times with longer waits.
- It follows a redirect only to https (or loopback), and refuses the hop first.
- It sends no login and no token.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Dict, List, Optional, Tuple
import urllib.parse
from urllib.parse import quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from codexlibre.catalog import allowed_url  # noqa: E402

CLIENT = "codex-libre/0.3.0"
PAUSE = 1.0          # seconds between requests
BACKOFF = 10.0       # seconds to wait after a 5xx; it doubles on each retry
RETRIES = 3          # retries after a 5xx answer, never after a 4xx

SOURCE = "https://github.com/XyraSinclair/SHTF"
RIGHTS = ("The terms are each book's own; the collection's licence page sets them out by publisher, "
          "and a copy of that page is on the card.")
# The collection names each book NN-Category--Title.ext. The part before "--" is the folder.
SHELVES: Dict[str, Tuple[str, str]] = {
    "01-Medical": ("stay-alive", "Medical"),
    "02-Survival": ("stay-alive", "Survival"),
    "03-Food-Water": ("forage", "Food and water"),
    "04-Herbal-Medicine": ("forage", "Herbal medicine"),
    "05-Radio-Comms": ("stay-alive", "Radio"),
    "06-Power-Solar": ("rebuild", "Power"),
    "07-Sanitation": ("rebuild", "Sanitation"),
    "08-Mechanical": ("rebuild", "Mechanical"),
    "09-Navigation": ("stay-alive", "Navigation"),
    "10-Construction": ("rebuild", "Construction"),
    "11-Metalworking": ("rebuild", "Metalworking"),
}
# Books the collection files under one folder and this catalog puts on another shelf.
# Keyed by the collection's file name.
MOVED: Dict[str, Tuple[str, str]] = {
    "02-Survival--Knots_Bends_Splices_Jutsum.epub": ("stay-alive", "Knots and rope"),
    "02-Survival--Knots_Splices_Rope_Work_Verrill.epub": ("stay-alive", "Knots and rope"),
    "02-Survival--Use_of_Ropes_and_Tackle.epub": ("stay-alive", "Knots and rope"),
}
LICENCE_SOURCE = "https://github.com/XyraSinclair/SHTF/blob/main/CONTENT-LICENSES.md"
LICENCE_PATH = "CONTENT-LICENSES.md"
LICENCE_FILE = "SHTF-CONTENT-LICENSES.txt"
LICENCE_ID = "shtf-content-licenses"


def tree_url(repo: str, ref: str) -> str:
    return "https://api.github.com/repos/%s/git/trees/%s?recursive=1" % (repo, ref)


def raw_url(repo: str, ref: str, path: str) -> str:
    return "https://raw.githubusercontent.com/%s/%s/%s" % (repo, ref, quote(path))


def _title(name: str) -> str:
    stem = name.split("--", 1)[1].rsplit(".", 1)[0]
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def rows_from_tree(payload: bytes, repo: str, ref: str, prefix: str,
                   shelves: Dict[str, Tuple[str, str]], rights: str, source: str,
                   checked: str, requires: Optional[str] = None) -> List[dict]:
    """One catalog row per file directly under prefix, without sha256.

    requires, when given, is written on every row, right after rights: the id
    of the page the rows point to (the collection's licence page).

    Returns [] for a payload that is not the expected JSON or is marked
    truncated. A file whose folder `shelves` does not name is left out and
    printed to stderr. Two files that slug to one id raise ValueError.
    """
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("truncated") or not isinstance(data.get("tree"), list):
        return []
    rows: List[dict] = []
    seen: Dict[str, str] = {}
    for entry in sorted((e for e in data["tree"] if isinstance(e, dict)), key=lambda e: str(e.get("path"))):
        path, size = entry.get("path"), entry.get("size")
        if entry.get("type") != "blob" or not isinstance(path, str) or not path.startswith(prefix):
            continue
        name = path[len(prefix):]
        if not name or "/" in name or not isinstance(size, int) or size <= 0:
            continue
        folder = name.split("--", 1)[0] if "--" in name else ""
        if folder not in shelves:
            print("left out (folder %r is not on a shelf): %s" % (folder, path), file=sys.stderr)
            continue
        section, shelf = MOVED.get(name, shelves[folder])
        item_id = "shtf-" + _slug(_title(name))
        if item_id in seen:
            raise ValueError("id %s would belong to both %s and %s" % (item_id, seen[item_id], name))
        seen[item_id] = name
        row = {"id": item_id, "title": _title(name), "section": section, "shelf": shelf,
               "kind": "book", "tier": "core", "source": source, "rights": rights}
        if requires is not None:
            row["requires"] = requires
        row.update({"checked": checked, "url": raw_url(repo, ref, path), "file": name, "bytes": size})
        rows.append(row)
    return rows


class Refused(Exception):
    """A host answered with a 4xx, or an address leaves https. The run stops, with no retry."""


class Failed(Exception):
    """A network failure that outlasted its retries. The run stops."""


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect to anything but https (or loopback), before the request is made."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if not allowed_url(target):
            raise Refused("%s redirects to %s, which is not https; the tool stops and does not follow it"
                          % (req.full_url, target))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str, use):
    """Run use(response) on one request. 4xx and a bad redirect raise Refused at once.

    A 5xx, a timeout, a dropped connection or a cut-off body is the
    network's trouble, not a refusal. It gets up to RETRIES retries,
    waiting BACKOFF seconds and then twice as long each time; after the
    last one Failed is raised. HTTPError is a subclass of URLError, which
    is a subclass of OSError, so it is caught first.
    """
    req = urllib.request.Request(url, headers={"User-Agent": CLIENT})
    opener = urllib.request.build_opener(_HttpsOnly)
    wait = BACKOFF
    for attempt in range(RETRIES + 1):
        try:
            with opener.open(req, timeout=60) as resp:
                return use(resp)
        except Refused:
            raise
        except urllib.error.HTTPError as e:
            e.close()
            if 400 <= e.code < 500:
                raise Refused("%d from %s; the tool stops and does not retry" % (e.code, url))
            why = "server error %d" % e.code
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            why = "network error (%s)" % (getattr(e, "reason", None) or e.__class__.__name__)
        if attempt == RETRIES:
            raise Failed("%s from %s after %d retries" % (why, url, RETRIES))
        print("%s from %s; waiting %d seconds, then retry %d of %d" % (why, url, wait, attempt + 1, RETRIES),
              file=sys.stderr)
        time.sleep(wait)
        wait *= 2
    raise AssertionError("unreachable")


def read_once(url: str) -> Tuple[str, int]:
    """Stream a file through a hash. Returns (sha256, bytes). Nothing is saved."""
    time.sleep(PAUSE)

    def use(resp):
        h = hashlib.sha256()
        n = 0
        for chunk in iter(lambda: resp.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
        promised = resp.headers.get("Content-Length")
        if promised is not None and promised.isdigit() and int(promised) != n:
            raise http.client.IncompleteRead(b"", int(promised) - n)   # a cut-off body is not a checksum
        return h.hexdigest(), n
    return _fetch(url, use)


NOT_PINNED = "not yet pinned: the last run stopped before this file was read; run the same command again"


def blob_size(payload: bytes, path: str) -> int:
    """The size the file list gives for one path, or 0."""
    try:
        for e in json.loads(payload.decode("utf-8"))["tree"]:
            if e.get("path") == path and isinstance(e.get("size"), int):
                return e["size"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return 0


def write_rows(rows: List[dict], out: str) -> None:
    """Write the whole file to a temp name, then rename it over `out`."""
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"items": rows}, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, out)


def load_pinned(out: str) -> Dict[str, dict]:
    """Rows already in `out` that carry a checksum, by address. They are kept as they are."""
    if not os.path.exists(out):
        return {}
    with open(out, encoding="utf-8") as f:
        items = json.load(f).get("items", [])
    return {r["url"]: r for r in items if isinstance(r, dict) and r.get("sha256") and r.get("url")}


def pin_rows(rows: List[dict], out: str, read=None) -> Optional[str]:
    """Pin every row in place and keep `out` a complete, valid file after every step.

    Rows already pinned in `out` keep their values and are not read again. A
    field the fresh row has and the pinned one lacks (such as requires) is added.
    Every other row is read once (checksum and exact size together). If a
    host refuses or keeps failing, the rows not yet read stay marked
    NOT_PINNED, the file is written, and the reason is returned. Returns
    None when every row is pinned.
    """
    read = read or read_once
    pinned = load_pinned(out)
    for i, row in enumerate(rows):
        if row["url"] in pinned:
            old = pinned[row["url"]]
            kept = {k: old.get(k, v) for k, v in row.items()}    # the fresh row's order; pinned values win
            kept.update(old)
            rows[i] = kept
        else:
            row.pop("sha256", None)
            row["unpinned"] = NOT_PINNED
    write_rows(rows, out)
    todo = [r for r in rows if "sha256" not in r]
    for number, row in enumerate(todo, 1):
        print("%d/%d %s" % (number, len(todo), row["file"]), file=sys.stderr)
        try:
            sha, measured = read(row["url"])
        except Refused as e:
            return "refused: %s" % e
        except (Failed, urllib.error.HTTPError) as e:
            return "the network kept failing: %s" % e
        if row["bytes"] and row["bytes"] != measured:
            print("size differs for %s: list %d, file %d" % (row["file"], row["bytes"], measured), file=sys.stderr)
        row.pop("unpinned", None)
        row["sha256"], row["bytes"] = sha, measured
        write_rows(rows, out)
    return None


def fetch_tree(repo: str, ref: str) -> bytes:
    return _fetch(tree_url(repo, ref), lambda resp: resp.read())


def licence_row(repo: str, ref: str, checked: str, size: int = 0) -> dict:
    return {"id": LICENCE_ID, "title": "The collection's licence page", "section": "look-up",
            "shelf": "Rights and sources", "kind": "book", "tier": "core", "source": LICENCE_SOURCE,
            "rights": RIGHTS, "checked": checked, "url": raw_url(repo, ref, LICENCE_PATH),
            "file": LICENCE_FILE, "bytes": size}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="One commit of a book collection -> catalog rows with checksums.")
    ap.add_argument("--repo", required=True, help="OWNER/NAME")
    ap.add_argument("--ref", required=True, help="a full 40-character commit")
    ap.add_argument("--prefix", required=True, help="folder holding the books, ending in /")
    ap.add_argument("--out", required=True, help="the catalog file to write, e.g. catalog/items/shtf.json")
    ap.add_argument("--tree", help="read the file list from this saved file instead of asking GitHub")
    ap.add_argument("--checked", default=date.today().isoformat())
    args = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", args.ref):
        print("--ref must be a full 40-character commit, so the rows stay pinned", file=sys.stderr)
        return 2
    try:
        if args.tree:
            with open(args.tree, "rb") as f:
                payload = f.read()
        else:
            payload = fetch_tree(args.repo, args.ref)
        rows = rows_from_tree(payload, args.repo, args.ref, args.prefix, SHELVES, RIGHTS, SOURCE, args.checked,
                              requires=LICENCE_ID)
        if not rows:
            print("no rows: the file list was empty, truncated or not JSON", file=sys.stderr)
            return 1
        # The licence page goes first: it is small, and the card needs it before any book.
        rows.insert(0, licence_row(args.repo, args.ref, args.checked, blob_size(payload, LICENCE_PATH)))
        stopped = pin_rows(rows, args.out)
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 3
    except Failed as e:
        print("the file list could not be read: %s; nothing was written" % e, file=sys.stderr)
        return 4
    pinned = sum(1 for r in rows if r.get("sha256"))
    books = [r for r in rows if r["file"] != LICENCE_FILE]
    print("%d books, %d bytes; %d of %d rows pinned; commit %s" % (
        len(books), sum(r["bytes"] for r in books), pinned, len(rows), args.ref))
    if stopped:
        print("stopped: %s. The file is written. Run the same command again to pin the rest." % stopped,
              file=sys.stderr)
        return 3 if stopped.startswith("refused") else 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
