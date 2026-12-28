"""Turn catalog entries into downloads with safe card paths.

A book carries its own address and size. An archive and a map file are named
by a listing the build reads once. Every name that comes from a listing is
untrusted text: it is matched whole against the shape we expect and goes
through safe_name before it becomes part of a path.
"""
from __future__ import annotations

import html
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote, unquote

try:
    from typing import Protocol
except ImportError:  # pragma: no cover  (Python 3.7)
    Protocol = object  # type: ignore

from codexlibre.catalog import Item, Region, allowed_url

LAYOUT = {"book": "books/{section}/{shelf}/{file}", "archive": "kiwix/{file}", "map": "maps/{file}"}
# A book that is a web page with pictures gets a folder of its own, named for its file, so the
# page's own links to its pictures still work: books/<section>/<shelf>/<name>/<name>.html.

# Both strings are the library page's own text (LIBRARY.md, Maps section), word for word.
MAP_RIGHTS = "The map data comes from OpenStreetMap and needs attribution."
MAP_SOURCE = "https://organicmaps.app/"

_MAX_NAME = 200
_BAD_CHARS = re.compile(r'[:?*"<>|\x00-\x1f\x7f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % n for n in range(1, 10)} | {"LPT%d" % n for n in range(1, 10)}
_HREF = re.compile(r'href="([^"]*)"')
_MAP_ROW = re.compile(r'<a href="(?:\./)?([^"/]+)\.mwm">[^<]*</a></td>\s*(?:<td title="(\d+) B")?')
_MAP_FOLDER = re.compile(r'(?:\./)?(\d{6})/')

MAGIC = {".epub": b"PK", ".pdf": b"%PDF", ".zim": b"ZIM\x04"}   # the first bytes a real file of that type has
HEAD = 1024                                                     # how many first bytes the type check reads
_HTML_TYPES = (".html", ".htm")
_HTML_START = (b"<!doctype html", b"<html")
WEB_PAGE = "The server sent a web page, not the file. A sign-in or error page may be in the way."


class ListingError(Exception):
    """A listing could not be read."""


class Listings(Protocol):
    def get(self, url: str) -> bytes: ...          # raises ListingError
    def size(self, url: str) -> Optional[int]: ...  # a HEAD request; None when the server doesn't say


@dataclass(frozen=True)
class Download:
    item_id: str
    title: str
    section: str          # "maps" for map files
    shelf: str
    dest: PurePosixPath   # card-relative, already safe
    opens_in: str         # "koreader" | "kiwix" | "organicmaps"
    source: str
    rights: str
    url: Optional[str] = None
    local: Optional[Path] = None      # exactly one of url and local is set
    bytes: Optional[int] = None
    sha256: Optional[str] = None      # None means not pinned
    requires: Optional[str] = None    # the id of an item this file points to, such as its licence page
    part_of: Optional[str] = None     # for a picture: the id of the book whose page shows it


@dataclass(frozen=True)
class Skip:
    item_id: str
    title: str
    reason: str


def type_problem(head: bytes, ext: str) -> str:
    """"" when a file's first bytes fit its extension, else the reason in words.

    A file whose type is not HTML must not start like a web page, after an
    optional byte-order mark and white space. An .epub, .pdf or .zim must
    start with that type's own first bytes.
    """
    ext = ext.lower()
    if ext not in _HTML_TYPES:
        body = head[3:] if head.startswith(b"\xef\xbb\xbf") else head
        if body.lstrip(b" \t\r\n\f\v").lower().startswith(_HTML_START):
            return WEB_PAGE
    expected = MAGIC.get(ext)
    if expected is not None and not head.startswith(expected):
        if head[:1] == b"<":
            return WEB_PAGE
        return "The server sent something that is not a %s file." % ext
    return ""


def whole_on_card(card: Path, d: Download) -> Optional[int]:
    """The size of a whole file at d's destination, or None. Plan, fetch and pack all use this test.

    A pinned file must have the catalog's size; fetch also checks its
    checksum. An unpinned file must hold something and pass the first-bytes
    type check. Its size may differ from the catalog's or the listing's: to
    refresh it, a person deletes it. OSError when the card fails while it is read.
    """
    try:
        path = card_path(card, d.dest)
    except ValueError:
        return None
    try:
        st = os.stat(str(path))
    except (FileNotFoundError, NotADirectoryError):
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    if d.sha256:
        return st.st_size if d.bytes is None or st.st_size == d.bytes else None
    if st.st_size == 0:
        return None
    with open(str(path), "rb") as f:
        head = f.read(HEAD)
    return None if type_problem(head, path.suffix) else st.st_size


def parse_kiwix_listing(payload: bytes, name: str) -> Optional[str]:
    """The newest '<name>_YYYY-MM.zim' in a directory listing, matched whole."""
    pattern = re.compile(re.escape(name) + r"_(\d{4}-(?:0[1-9]|1[0-2]))\.zim")
    best = None
    for href in _HREF.findall(payload.decode("utf-8", "replace")):
        m = pattern.fullmatch(href)
        if m and (best is None or m.group(1) > best[0]):
            best = (m.group(1), href)
    return best[1] if best else None


def parse_maps_folders(payload: bytes) -> Optional[str]:
    """The newest six-digit dated folder in the maps parent listing, without
    the slash. None when the page has none (the shape changed)."""
    found = []
    for href in _HREF.findall(payload.decode("utf-8", "replace")):
        m = _MAP_FOLDER.fullmatch(href)
        if m:
            found.append(m.group(1))
    return max(found) if found else None


def parse_maps_listing(payload: bytes) -> Dict[str, Optional[int]]:
    """Map name -> exact bytes (None when the row gives none). {} for a changed shape."""
    out: Dict[str, Optional[int]] = {}
    for href, size in _MAP_ROW.findall(payload.decode("utf-8", "replace")):
        name = html.unescape(unquote(href))
        out[name] = int(size) if size else None
    return out


def slug(text: str) -> str:
    """'Knots and rope' -> 'knots-and-rope'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _fit(stem: str, ext: str, room: int) -> str:
    """stem + ext in at most `room` bytes, cutting the stem on a whole character."""
    stem_room = max(room - len(ext.encode("utf-8")), 1)
    cut = stem.encode("utf-8")[:stem_room].decode("utf-8", "ignore").rstrip(" .")
    return (cut or "_") + ext


def safe_name(name: str, taken: Set[str]) -> str:
    """A file name that is safe on any card, unique (ignoring case) among `taken`.

    ValueError for '/', '\\\\', '..', a NUL or an empty name. A single space
    between words stays, because the map app looks the file up by its real name.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("the name is empty")
    for bad in ("/", "\\", "..", "\0"):
        if bad in name:
            raise ValueError("the name %r holds %r" % (name, bad if bad != "\0" else "a NUL"))
    clean = _BAD_CHARS.sub("_", name)
    clean = re.sub(r" {2,}", " ", clean).strip(" .")
    clean = clean.lstrip(".")
    if not clean:
        raise ValueError("the name %r has nothing usable in it" % name)
    stem, dot, ext = clean.rpartition(".")
    if not dot:
        stem, ext = clean, ""
    else:
        ext = "." + ext
    stem = stem.rstrip(" .") or "_"
    if stem.upper() in _RESERVED:
        stem = "_" + stem
    candidate = _fit(stem, ext, _MAX_NAME)
    n = 1
    while candidate.lower() in taken:
        n += 1
        suffix = "-%d" % n
        candidate = _fit(stem, suffix + ext, _MAX_NAME)
    taken.add(candidate.lower())
    return candidate


def card_path(card: Path, dest: PurePosixPath) -> Path:
    """The real path of a card-relative destination. ValueError unless it is inside card."""
    parts = dest.parts
    if dest.is_absolute() or not parts or any(p in ("..", ".", "") or "\\" in p or "\0" in p for p in parts):
        raise ValueError("%s is not a path inside the card" % dest)
    return Path(card).joinpath(*parts)


def _dest(kind: str, taken: Dict[str, Set[str]], file: str, **parts: str) -> PurePosixPath:
    relative = LAYOUT[kind].format(file=safe_name(file, taken.setdefault(LAYOUT[kind].format(file="", **parts), set())), **parts)
    return PurePosixPath(relative)


class _Cache:
    """Each listing page is read once; a failure is remembered too."""

    def __init__(self, listings: Listings):
        self.listings = listings
        self.pages: Dict[str, object] = {}

    def get(self, url: str) -> bytes:
        if url not in self.pages:
            try:
                self.pages[url] = self.listings.get(url)
            except ListingError as e:
                self.pages[url] = e
        page = self.pages[url]
        if isinstance(page, ListingError):
            raise page
        return page  # type: ignore


def _size(listings: Listings, url: str) -> Optional[int]:
    try:
        return listings.size(url)
    except ListingError:
        return None


def _book_fields(item: Item, dest: PurePosixPath) -> dict:
    return dict(item_id=item.id, title=item.title, section=item.section, shelf=item.shelf,
                dest=dest, opens_in="koreader", source=item.source, rights=item.rights,
                sha256=item.sha256, requires=item.requires)


def _map_fields(name: str, shelf: str, dest: PurePosixPath) -> dict:
    return dict(item_id="map-" + name, title=name, section="maps", shelf=shelf, dest=dest,
                opens_in="organicmaps", source=MAP_SOURCE, rights=MAP_RIGHTS)


def _book_dest(item: Item, taken) -> PurePosixPath:
    if item.pictures:
        folder = _dest("book", taken, PurePosixPath(item.file).stem, section=item.section, shelf=slug(item.shelf) or "other")
        return folder / safe_name(item.file, set())
    return _dest("book", taken, item.file, section=item.section, shelf=slug(item.shelf) or "other")


def _pictures(item: Item, page_dest: PurePosixPath) -> List[Download]:
    """One Download for each picture of a pictured book, beside its page, each with its own checksum."""
    common = dict(_book_fields(item, page_dest), requires=None, part_of=item.id)
    out = []
    for rel, size, digest in item.pictures or ():
        common["dest"] = page_dest.parent.joinpath(*rel.split("/"))
        common["sha256"] = digest
        out.append(Download(url=(item.pictures_base or "") + rel, bytes=size, **common))
    return out


def _book(item: Item, repo_root: Path, taken) -> Tuple[Optional[Download], Optional[Skip]]:
    def skip(reason):
        return None, Skip(item.id, item.title, reason)

    try:
        dest = _book_dest(item, taken)
    except ValueError as e:
        return skip("The file name is not safe to write: %s. Fix 'file' in the catalog." % e)
    common = _book_fields(item, dest)
    if item.url is not None:
        if not allowed_url(item.url):
            return skip("The address %s is not an https address, so it was not fetched." % item.url)
        return Download(url=item.url, bytes=item.bytes, **common), None
    root = Path(repo_root).resolve()
    local = (root / (item.path or "")).resolve()
    try:
        local.relative_to(root)
    except ValueError:
        return skip("The path %s leaves the repository, so it was not used." % item.path)
    if not local.is_file():
        return skip("The file %s is not in the repository. Restore it or fix 'path' in the catalog." % item.path)
    return Download(local=local, bytes=local.stat().st_size, **common), None


def _archive(item: Item, sources: dict, cache: _Cache, listings: Listings, taken):
    def skip(reason):
        return None, Skip(item.id, item.title, reason)

    base = str(sources.get("kiwix_listing", "")).replace("{dir}", item.kiwix_dir or "")
    if not allowed_url(base):
        return skip("The Kiwix listing address %r is not usable. Fix 'kiwix_listing' in sources.json." % base)
    try:
        page = cache.get(base)
    except ListingError as e:
        return skip("The Kiwix listing at %s could not be read (%s). Try the build again later." % (base, e))
    file = parse_kiwix_listing(page, item.kiwix_name or "")
    if file is None:
        return skip("No file named %s_YYYY-MM.zim is in the Kiwix listing at %s. The name may have changed." % (item.kiwix_name, base))
    url = base + quote(file)
    if not allowed_url(url):
        return skip("The address %s is not an https address, so it was not fetched." % url)
    try:
        dest = _dest("archive", taken, file)
    except ValueError as e:
        return skip("The file name is not safe to write: %s." % e)
    return Download(item_id=item.id, title=item.title, section=item.section, shelf=item.shelf,
                    dest=dest, opens_in="kiwix", source=item.source, rights=item.rights,
                    url=url, bytes=_size(listings, url)), None


def _maps(region: Region, repo_root: Path, sources: dict, cache: _Cache, listings: Listings, taken):
    downs: List[Download] = []
    skips: List[Skip] = []
    if not region.maps:
        return downs, skips

    def skip_all(reason):
        return [], [Skip("map-" + m, m, reason) for m in region.maps]

    parent = str(sources.get("maps_listing", ""))
    if not parent.endswith("/"):
        parent += "/"
    if not allowed_url(parent):
        return skip_all("The maps listing address %r is not usable. Fix 'maps_listing' in sources.json." % parent)
    try:
        folder = parse_maps_folders(cache.get(parent))
    except ListingError as e:
        return skip_all("The maps listing at %s could not be read (%s). Try the build again later." % (parent, e))
    if folder is None:
        return skip_all("The maps listing at %s shows no dated folder, so its layout may have changed. "
                        "Check the page, then update the build." % parent)
    folder_url = "%s%s/" % (parent, folder)
    try:
        names = parse_maps_listing(cache.get(folder_url))
    except ListingError as e:
        return skip_all("The map folder %s could not be read (%s). Try the build again later." % (folder_url, e))
    if not names:
        return skip_all("The map folder %s lists no map files, so its layout may have changed. "
                        "Check the page, then update the build." % folder_url)
    for name in region.maps:
        item_id = "map-" + name
        if name not in names:
            skips.append(Skip(item_id, name, "'%s' is not in the map listing at %s. "
                              "Check the spelling in the region file." % (name, folder_url)))
            continue
        url = "%s%s.mwm" % (folder_url, quote(name, safe=""))
        if not allowed_url(url):
            skips.append(Skip(item_id, name, "The address %s is not an https address, so it was not fetched." % url))
            continue
        try:
            dest = _dest("map", taken, name + ".mwm")
        except ValueError as e:
            skips.append(Skip(item_id, name, "The map name is not safe to write: %s." % e))
            continue
        size = names[name]
        if size is None:
            size = _size(listings, url)
        downs.append(Download(url=url, bytes=size, **_map_fields(name, region.name, dest)))
    return downs, skips


def resolve(items: List[Item], region: Region, repo_root: Path, sources: dict,
            listings: Listings) -> Tuple[List[Download], List[Skip]]:
    """Every item and every map of the region becomes a Download or a Skip. Nothing raises."""
    downs: List[Download] = []
    skips: List[Skip] = []
    taken: Dict[str, Set[str]] = {}
    cache = _Cache(listings)
    for item in items:
        if item.kind == "book":
            d, s = _book(item, repo_root, taken)
        else:
            d, s = _archive(item, sources, cache, listings, taken)
        if d is not None:
            downs.append(d)
            if item.kind == "book":
                downs.extend(_pictures(item, d.dest))
        if s is not None:
            skips.append(s)
    d2, s2 = _maps(region, repo_root, sources, cache, listings, taken)
    return downs + d2, skips + s2


def known_files(items: List[Item], regions: List[Region]) -> List[Download]:
    """Every file the catalog can name with no listing, in catalog order: each book's
    destination, then maps/<name>.mwm for every map of every region. An archive's
    name needs a listing, so archives are left out. The records are for checking
    what is on the card; nothing is fetched from them."""
    out: List[Download] = []
    taken: Dict[str, Set[str]] = {}
    for item in items:
        if item.kind != "book":
            continue
        try:
            dest = _book_dest(item, taken)
        except ValueError:
            continue
        out.append(Download(url=item.url, bytes=item.bytes, **_book_fields(item, dest)))
        out.extend(_pictures(item, dest))
    seen: Set[str] = set()
    for region in regions:
        for name in region.maps:
            if name in seen:
                continue
            seen.add(name)
            try:
                dest = _dest("map", taken, name + ".mwm")
            except ValueError:
                continue
            out.append(Download(**_map_fields(name, region.name, dest)))
    return out
