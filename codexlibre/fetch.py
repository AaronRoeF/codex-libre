"""Write the downloads onto the card.

Each file goes to '<name>.part' first, with the server's version tag beside
it in '<name>.part.tag'. A broken download resumes from the bytes kept, but
only when the server still has the same version. The finished part is
checked and then renamed, so a file at its real name is always whole.

A refusal (any 4xx answer) is an answer. It is reported and never retried,
and the build never tries another way to the same file. The client names
itself honestly and sends no login.
"""
from __future__ import annotations

import errno
import hashlib
import http.client
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

from codexlibre import __version__
from codexlibre.catalog import allowed_url
from codexlibre.resolve import HEAD, Download, ListingError, card_path, type_problem, whole_on_card

USER_AGENT = "codex-libre/%s" % __version__
ATTEMPTS = 3
CHUNK = 65536
PAUSE = 1.0                      # seconds between requests to one host
LISTING_MAX = 8 * 1024 * 1024    # the most a listing page may hold
MIB = 1024 * 1024
STRIKES = 3                      # items in a row a host may fail before the build stops asking it
SLOW_DOWN = "%s asked the build to slow down, so the build stopped asking it for files. Run the build again later."
NOT_ANSWERING = "%s is not answering, so the build stopped asking it for files. Run the build again later."


@dataclass(frozen=True)
class Result:
    download: Download
    status: str                 # "fetched" | "present" | "skipped" | "kept" (whole on the card from an earlier build)
    reason: str = ""            # for skipped, in words
    bytes: int = 0
    trouble: str = ""           # for skipped: "slow" for a 429; "strike" for a refusal, server error or network error


class Interrupted(KeyboardInterrupt):
    """Ctrl-C during fetch_all. results holds a Result for every download: those done, and the rest skipped."""

    def __init__(self, results: List[Result]):
        KeyboardInterrupt.__init__(self)
        self.results = results


class CardStopped(Exception):
    """The card stopped taking writes. str() is the reason in words."""


class _Refused(Exception):
    """A redirect to an address the build may not use. Raised before that request is made."""

    def __init__(self, source: str, target: str):
        Exception.__init__(self, "%s leads to %s" % (source, target))
        self.source = source
        self.target = target


class _AllowedHops(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to an address allowed_url accepts, and refuse the rest before any request is made."""

    # Python 3.9 does not follow a 308; 3.11 and later do. Treat it as the 307 it is.
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302

    def __init__(self, sleep=time.sleep):
        self.sleep = sleep

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urljoin(req.full_url, newurl)
        if not allowed_url(target):
            raise _Refused(req.full_url, target)
        _pace(target, self.sleep)
        if code == 308:
            code = 307
        return urllib.request.HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


def _opener(sleep=time.sleep) -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_AllowedHops(sleep))


_last_request: Dict[str, float] = {}


def _pace(url: str, sleep: Callable[[float], None]) -> None:
    """At least PAUSE seconds between two requests to the same host."""
    host = urlsplit(url).netloc
    wait = PAUSE - (time.monotonic() - _last_request.get(host, float("-inf")))
    if wait > 0:
        sleep(wait)
    _last_request[host] = time.monotonic()


def _write(handle, chunk: bytes) -> None:
    """Every byte written to the card goes through here."""
    handle.write(chunk)


def _stopped(e: OSError) -> CardStopped:
    if e.errno == errno.ENOSPC:
        return CardStopped("the card is full")
    if e.errno == errno.EFBIG:
        return CardStopped("this file is too big for the card's format. Format the card as exFAT")
    return CardStopped("the card stopped taking writes (%s)" % (e.strerror or e.__class__.__name__))


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


_checked: Dict[tuple, bool] = {}    # a file's identity and pin -> whether its checksum matched, for this run


def present_size(d: Download, card: Path) -> Optional[int]:
    """The size of the whole file at d's destination, else None.

    This is the test plan and pack share (resolve.whole_on_card), plus the
    checksum for a pinned file. A file is hashed once per run unless it
    changes. A card that fails while it is read raises CardStopped.
    """
    try:
        size = whole_on_card(card, d)
        if size is None or not d.sha256:
            return size
        dest = card_path(card, d.dest)
        st = os.stat(str(dest))
        key = (str(dest), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, d.sha256.lower())
        if key not in _checked:
            _checked[key] = _sha256_of(dest) == d.sha256.lower()
        return size if _checked[key] else None
    except OSError as e:
        raise _stopped(e)


def _tag_ok(tag: str) -> bool:
    """A version tag the server could be sent back: printable Latin-1, one line."""
    return bool(tag) and tag.isprintable() and all(ord(c) < 256 for c in tag)


def _remove(*paths: Path) -> None:
    for p in paths:
        try:
            os.remove(str(p))
        except FileNotFoundError:
            pass
        except OSError as e:
            raise _stopped(e)


def _skipped(d: Download, reason: str, trouble: str = "") -> Result:
    return Result(d, "skipped", reason, trouble=trouble)


def _check_and_keep(d: Download, part: Path, tag: Path, dest: Path) -> Result:
    """The finished part is checked, synced and renamed. A part that fails a check is removed."""
    try:
        with open(str(part), "rb") as f:
            head = f.read(HEAD)
    except OSError as e:
        raise _stopped(e)
    problem = type_problem(head, dest.suffix)
    if problem:
        _remove(part, tag)
        return _skipped(d, problem)
    if d.sha256:
        try:
            got = _sha256_of(part)
        except OSError as e:
            raise _stopped(e)
        if got != d.sha256.lower():
            _remove(part, tag)
            return _skipped(d, "The file's checksum does not match the catalog, so it was not kept. "
                               "The file may have changed or been damaged.")
    try:
        size = os.stat(str(part)).st_size
        with open(str(part), "rb") as f:
            os.fsync(f.fileno())
        os.replace(str(part), str(dest))
    except OSError as e:
        raise _stopped(e)
    _remove(tag)
    return Result(d, "fetched", bytes=size)


def _paths(d: Download, card: Path) -> Tuple[Path, Path, Path]:
    dest = card_path(card, d.dest)
    part = card_path(card, d.dest.with_name(d.dest.name + ".part"))
    tag = card_path(card, d.dest.with_name(d.dest.name + ".part.tag"))
    return dest, part, tag


def _copy_local(d: Download, card: Path, dest: Path, part: Path, tag: Path) -> Result:
    assert d.local is not None
    try:
        part.parent.mkdir(parents=True, exist_ok=True)
        _remove(tag)
    except OSError as e:
        raise _stopped(e)
    try:
        src = open(str(d.local), "rb")
    except OSError as e:
        return _skipped(d, "The file %s could not be read (%s)." % (d.local, e.strerror or e))
    with src:
        try:
            with open(str(part), "wb") as out:
                while True:
                    try:
                        chunk = src.read(CHUNK)
                    except OSError as e:
                        _remove(part)
                        return _skipped(d, "The file %s could not be read (%s)." % (d.local, e.strerror or e))
                    if not chunk:
                        break
                    _write(out, chunk)
                out.flush()
                os.fsync(out.fileno())
        except OSError as e:
            raise _stopped(e)
    try:
        copied = os.stat(str(part)).st_size
    except OSError as e:
        raise _stopped(e)
    if d.bytes is not None and copied != d.bytes:
        _remove(part)
        return _skipped(d, "The copy is not the same length as the file in the repository.")
    return _check_and_keep(d, part, tag, dest)


def _total_from(headers, have: int, status: int) -> Optional[int]:
    """The full length of the file as this response declares it, or None."""
    if status == 206:
        m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", headers.get("Content-Range", "").strip())
        if m and m.group(3) != "*":
            return int(m.group(3))
    try:
        length = int(headers.get("Content-Length", ""))
    except ValueError:
        return None
    return have + length if status == 206 else length


class _Retry(Exception):
    """Try this file again; the message says why."""


class _Restart(Exception):
    """The saved part no longer fits the file."""


class _Skip(Exception):
    """Give this file up; the message says why. trouble is as in Result."""

    def __init__(self, reason: str, trouble: str = ""):
        Exception.__init__(self, reason)
        self.trouble = trouble


def _version(headers) -> str:
    """The version tag an answer carries: its ETag, else its Last-Modified."""
    return (headers.get("ETag") or headers.get("Last-Modified") or "").strip()


def _declared_problem(d: Download, declared: int) -> str:
    """"" when an unpinned file's declared length is believable, else the reason in words."""
    if d.bytes is None:
        return ""
    if d.opens_in == "organicmaps" and declared != d.bytes:
        return ("The server's map file is %d bytes and the map listing says %d, so it was not kept."
                % (declared, d.bytes))
    if d.opens_in == "koreader" and declared > max(2 * d.bytes, d.bytes + MIB):
        return ("The server's file is %d bytes, far more than the %d bytes the catalog expects, so it was not kept."
                % (declared, d.bytes))
    return ""


def _request(d: Download, url: str, part: Path, tag: Path, timeout: float, sleep) -> Optional[Result]:
    """One request for one file. Returns None when the part is complete, or raises _Retry, _Restart, _Skip or CardStopped.

    Every file has one limit, set before its first byte is written: the
    catalog size for a pinned file, else the total the server declared.
    """
    pinned = bool(d.sha256) and d.bytes is not None
    have, saved_tag = 0, None
    try:
        if os.path.isfile(str(part)):
            have = os.stat(str(part)).st_size
            if os.path.isfile(str(tag)):
                saved_tag = tag.read_text(encoding="utf-8", errors="replace").strip() or None
                if saved_tag is not None and not _tag_ok(saved_tag):
                    saved_tag = None
    except OSError:
        have, saved_tag = 0, None
    if pinned and have > d.bytes:
        _remove(part, tag)
        have, saved_tag = 0, None
    headers = {"User-Agent": USER_AGENT}
    ranged = bool(have and saved_tag)
    if ranged:
        headers["Range"] = "bytes=%d-" % have
        headers["If-Range"] = saved_tag
    _pace(url, sleep)
    try:
        resp = _opener(sleep).open(urllib.request.Request(url, headers=headers), timeout=timeout)
    except _Refused as e:
        raise _Skip("The address %s leads to %s, which is not an https address, so it was not followed." % (url, e.target))
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 416 and ranged:
            raise _Restart()
        if 300 <= e.code < 400:
            raise _Skip("The server sent too many redirects (last answer %d), so the file was skipped." % e.code)
        if e.code < 500:
            raise _Skip("The server answered %d, so the file was skipped. The build does not retry or work around "
                        "a refusal." % e.code,
                        "slow" if e.code == 429 else "strike" if e.code in (401, 403) else "")
        raise _Retry("the server answered %d" % e.code)
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        raise _Retry("the connection failed (%s)" % (getattr(e, "reason", None) or e.__class__.__name__))
    with resp:
        status = resp.status
        if status == 206 and ranged:
            m = re.match(r"bytes (\d+)-", resp.headers.get("Content-Range", ""))
            if not m or int(m.group(1)) != have:
                raise _Restart()
            answer = _version(resp.headers)
            if answer and answer != saved_tag:          # the server sent part of another version
                raise _Restart()
            mode = "ab"
        elif status == 200:
            have, mode = 0, "wb"
        else:
            raise _Retry("the server gave an unexpected answer (%d)" % status)
        declared = _total_from(resp.headers, have, status)
        if pinned:
            if declared is not None and declared != d.bytes:
                _remove(part, tag)
                raise _Skip("The server's file is %d bytes and the catalog expects %d, so it was not kept." % (declared, d.bytes))
            limit = d.bytes
        elif declared is not None:
            problem = _declared_problem(d, declared)
            if problem:
                _remove(part, tag)
                raise _Skip(problem)
            limit = declared
        else:
            _remove(part, tag)
            raise _Skip("The server did not say how big the file is, so the build cannot tell a whole file from a cut one.")
        if have > limit:
            raise _Restart()
        written, cut, over = have, "", False
        try:
            part.parent.mkdir(parents=True, exist_ok=True)
            if mode == "wb":
                _remove(part, tag)                      # the old version's bytes and tag go first
            with open(str(part), mode) as out:
                if mode == "wb":
                    new_tag = _version(resp.headers)    # the part is empty: the tag names only bytes written after it
                    if _tag_ok(new_tag):
                        tag.write_text(new_tag, encoding="utf-8")
                while True:
                    try:
                        chunk = resp.read(min(CHUNK, limit - written + 1))
                    except http.client.IncompleteRead as e:
                        chunk, cut = e.partial, "the connection was cut"
                    except (OSError, http.client.HTTPException) as e:
                        chunk, cut = b"", "the connection failed (%s)" % e.__class__.__name__
                    if written + len(chunk) > limit:
                        over = True                 # one byte over: nothing past the limit is written
                        break
                    if chunk:
                        _write(out, chunk)
                        written += len(chunk)
                    if cut or not chunk:
                        break
                out.flush()
                os.fsync(out.fileno())
        except OSError as e:
            raise _stopped(e)
    if over:
        _remove(part, tag)
        raise _Skip("The server sent more than the %d bytes it should have, so the file was not kept." % limit)
    if cut:
        raise _Retry("%s after %d bytes" % (cut, written))
    if written != limit:
        raise _Retry("the file arrived short (%d of %d bytes)" % (written, limit))
    return None


def fetch_one(d: Download, card: Path, timeout: float = 60, sleep=time.sleep, refuse: str = "") -> Result:
    """Fetch one file. Raises CardStopped when the card stops taking writes; everything else is a Result.

    refuse, when given, is why this file's host is asked for nothing more:
    a file already whole on the card is still present, and any other is
    skipped with that reason and no request.
    """
    try:
        dest, part, tag = _paths(d, card)
    except ValueError as e:
        return _skipped(d, "The destination is not safe to write: %s." % e)
    present = present_size(d, card)
    if present is not None:
        return Result(d, "present", bytes=present)
    if refuse:
        return _skipped(d, refuse)
    if d.local is not None:
        return _copy_local(d, card, dest, part, tag)
    url = d.url or ""
    if not allowed_url(url):
        return _skipped(d, "The address %s is not an https address, so it was not fetched." % url)
    restarted = False
    why = ""
    attempt = 0
    while attempt < ATTEMPTS:
        try:
            _request(d, url, part, tag, timeout, sleep)
        except _Skip as e:
            return _skipped(d, str(e), e.trouble)
        except _Restart:
            if restarted:
                return _skipped(d, "The server would not give the whole file after the saved part was dropped.")
            restarted = True
            _remove(part, tag)
            continue
        except _Retry as e:
            why = str(e)
            attempt += 1
            continue
        return _check_and_keep(d, part, tag, dest)
    return _skipped(d, "The file did not arrive after %d tries (%s). Run the build again to continue "
                       "from what was kept." % (ATTEMPTS, why), "strike")


def fetch_all(downloads: List[Download], card: Path, log, sleep=time.sleep) -> Tuple[List[Result], str]:
    """Fetch every download in order. The second value is "" or why the card stopped.

    A host that answers 429, or fails STRIKES items in a row (a refusal, a
    server error or a network error, after each item's own tries), is asked
    for nothing more in this run. A file it holds that is whole on the card
    still counts. A success resets the count; a 404 or 410 does not count.
    Ctrl-C raises Interrupted, which carries a Result for every download.
    """
    results: List[Result] = []
    strikes: Dict[str, int] = {}
    closed: Dict[str, str] = {}
    for i, d in enumerate(downloads):
        log("(%d of %d) %s%s" % (i + 1, len(downloads), d.title, ", picture %s" % d.dest.name if d.part_of else ""))
        host = urlsplit(d.url).netloc.lower() if d.url and d.local is None else ""
        try:
            r = fetch_one(d, card, sleep=sleep, refuse=closed.get(host, ""))
        except CardStopped as e:
            why = str(e)
            reason = "The build stopped here because %s." % why
            results.append(_skipped(d, reason))
            results.extend(_skipped(rest, reason) for rest in downloads[i + 1:])
            return results, why
        except KeyboardInterrupt:
            reason = "The build was stopped before this file was finished."
            results.append(_skipped(d, reason))
            results.extend(_skipped(rest, reason) for rest in downloads[i + 1:])
            raise Interrupted(results)
        results.append(r)
        if host and host not in closed:
            if r.trouble == "slow":
                closed[host] = SLOW_DOWN % host
            elif r.trouble == "strike":
                strikes[host] = strikes.get(host, 0) + 1
                if strikes[host] >= STRIKES:
                    closed[host] = NOT_ANSWERING % host
            elif r.status == "fetched":
                strikes[host] = 0
        if r.status == "skipped":
            log("    skipped: %s" % r.reason)
    return results, ""


class HttpListings:
    """The real Listings: pages and sizes over urllib, with the same name and the same refusal rule."""

    def __init__(self, timeout: float = 30, sleep=time.sleep):
        self.timeout = timeout
        self.sleep = sleep
        self.opener = _opener(sleep)

    def _open(self, url: str, method: str):
        if not allowed_url(url):
            raise ListingError("%s is not an https address" % url)
        _pace(url, self.sleep)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method=method)
        return self.opener.open(req, timeout=self.timeout)

    def get(self, url: str) -> bytes:
        try:
            with self._open(url, "GET") as resp:
                data = resp.read(LISTING_MAX + 1)
        except _Refused as e:
            raise ListingError("%s leads to %s, which is not an https address" % (url, e.target))
        except urllib.error.HTTPError as e:
            e.close()
            raise ListingError("the server answered %d" % e.code)
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            raise ListingError("the connection failed (%s)" % (getattr(e, "reason", None) or e.__class__.__name__))
        if len(data) > LISTING_MAX:
            raise ListingError("the page is larger than %d MiB" % (LISTING_MAX // (1024 * 1024)))
        return data

    def size(self, url: str) -> Optional[int]:
        try:
            with self._open(url, "HEAD") as resp:
                return int(resp.headers["Content-Length"])
        except urllib.error.HTTPError as e:
            e.close()
            return None
        except (ListingError, _Refused, urllib.error.URLError, OSError, http.client.HTTPException, ValueError, TypeError, KeyError):
            return None
