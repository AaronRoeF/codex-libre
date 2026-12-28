"""Load and check the catalog: items, regions, readers and places.

The catalog is a folder of JSON files. Every error names the file and the
item it came from, so a maintainer can find the line to fix.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SECTIONS = (("stay-alive", "Stay alive"), ("maps", "Maps"), ("hunt", "Hunt"),
            ("forage", "Forage"), ("rebuild", "Rebuild"), ("look-up", "Look up"))
KINDS = ("book", "archive")
TIERS = ("core", "extra")

_ID = re.compile(r"[a-z0-9-]+")
_MAP = re.compile(r"[A-Za-z0-9_-]+")
# A map file name: words joined by exactly one space (Organic Maps has US_New Mexico_North).
_MAPFILE = re.compile(r"[A-Za-z0-9_-]+(?: [A-Za-z0-9_-]+)*")
_SHA = re.compile(r"[0-9a-f]{64}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_LOOPBACK = re.compile(r"127\.0\.0\.1(:\d+)?")

# Plain http to 127.0.0.1 is for the tests only. The test package turns it on; nothing else does.
ALLOW_LOOPBACK_HTTP = False
_KIWIX_SEG = re.compile(r"[A-Za-z0-9_.-]+")


class CatalogError(Exception):
    """str() starts '<file name>: <item id or entry N>: '."""


class PlacesError(Exception):
    """A problem with the person's places file. str() is one sentence that names the
    file and the entry by position, never a place's name or numbers."""


@dataclass(frozen=True)
class Item:
    id: str
    title: str
    section: str
    shelf: str
    kind: str
    tier: str
    source: str
    rights: str
    checked: str
    url: str | None = None
    path: str | None = None
    file: str | None = None
    bytes: int | None = None
    sha256: str | None = None
    unpinned: str | None = None
    kiwix_dir: str | None = None
    kiwix_name: str | None = None
    requires: str | None = None
    pictures_base: str | None = None                       # the folder the page and its pictures sit in
    pictures: Tuple[Tuple[str, int, str], ...] | None = None   # (path under the folder, bytes, sha256)


@dataclass(frozen=True)
class Region:
    id: str
    name: str
    maps: Tuple[str, ...]


@dataclass(frozen=True)
class Reader:
    id: str
    name: str
    internal_gb: int
    card_max_gb: int
    apps: Tuple[str, ...]


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    zoom: int


_COMMON = ("id", "title", "section", "shelf", "kind", "tier", "source", "rights", "checked")
_BOOK = ("url", "path", "file", "bytes", "sha256", "unpinned")
_ARCHIVE = ("kiwix_dir", "kiwix_name")
_OPTIONAL = ("requires",)   # the id of an item this one points to, such as its licence page
_PICTURES = ("pictures",)   # a book that is a web page: the folder it sits in and each picture it shows
_ALLOWED = {"book": set(_COMMON) | set(_BOOK) | set(_OPTIONAL) | set(_PICTURES),
            "archive": set(_COMMON) | set(_ARCHIVE) | set(_OPTIONAL)}
_PICTURE_SEG = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
PICTURE_TYPES = (".jpg", ".jpeg", ".png", ".gif")


def allowed_url(url: str) -> bool:
    """HTTPS, or plain http to 127.0.0.1 when ALLOW_LOOPBACK_HTTP is on (the tests' own server)."""
    if not isinstance(url, str) or any(c in url for c in " \t\r\n\0\\"):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # raises ValueError on a bad port
    except ValueError:
        return False
    if "@" in parts.netloc or not host:
        return False
    if parts.scheme == "https":
        return True
    return ALLOW_LOOPBACK_HTTP and parts.scheme == "http" and bool(_LOOPBACK.fullmatch(parts.netloc))


def _read_json(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise CatalogError("%s: %s" % (path.name, e.strerror or e))
    except UnicodeDecodeError:
        raise CatalogError("%s: not readable text (expected UTF-8)" % path.name)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise CatalogError("%s: line %d: not valid JSON (%s)" % (path.name, e.lineno, e.msg))


def _safe_file_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and not any(bad in name for bad in ("/", "\\", "..", "\0"))


def _check_item(raw: Any, fname: str, n: int) -> Item:
    label = raw.get("id") if isinstance(raw, dict) and isinstance(raw.get("id"), str) and raw.get("id") else "entry %d" % n

    def fail(msg: str) -> CatalogError:
        return CatalogError("%s: %s: %s" % (fname, label, msg))

    if not isinstance(raw, dict):
        raise fail("an item must be a JSON object")
    for key in _COMMON:
        if key not in raw:
            raise fail("missing required field '%s'" % key)
    for key in _COMMON:
        if not isinstance(raw[key], str):
            raise fail("'%s' must be text" % key)
    if not _ID.fullmatch(raw["id"]):
        raise fail("id must use only a-z, 0-9 and '-'")
    kind = raw["kind"]
    if kind not in KINDS:
        raise fail("kind must be one of %s, not '%s'" % (", ".join(KINDS), kind))
    unknown = sorted(set(raw) - _ALLOWED[kind])
    if unknown:
        raise fail("unknown field '%s' for a %s" % (unknown[0], kind))
    if raw["tier"] not in TIERS:
        raise fail("tier must be 'core' or 'extra'")
    if raw["section"] == "maps":
        raise fail("section 'maps' is not for items; map files come from the region")
    if raw["section"] not in dict(SECTIONS):
        raise fail("section '%s' is not one of %s" % (raw["section"], ", ".join(s for s, _ in SECTIONS)))
    if not raw["rights"].strip():
        raise fail("rights is empty; every item needs a rights line")
    for key in ("title", "shelf", "source"):
        if not raw[key].strip():
            raise fail("%s is empty" % key)
    try:
        if not _DATE.fullmatch(raw["checked"]):
            raise ValueError
        datetime.strptime(raw["checked"], "%Y-%m-%d")
    except ValueError:
        raise fail("checked must be a date written YYYY-MM-DD")
    if not allowed_url(raw["source"]):
        raise fail("source must be an https address")
    if "requires" in raw:
        if not isinstance(raw["requires"], str) or not _ID.fullmatch(raw["requires"]):
            raise fail("requires must be one item id")
        if raw["requires"] == raw["id"]:
            raise fail("an item cannot require itself")

    if kind == "archive":
        for key in _ARCHIVE:
            if key not in raw:
                raise fail("missing required field '%s'" % key)
            if not isinstance(raw[key], str) or not raw[key].strip():
                raise fail("'%s' must be non-empty text" % key)
        if not _safe_file_name(raw["kiwix_name"]):
            raise fail("kiwix_name must be a plain name without '/', '\\', '..' or NUL")
        segs = raw["kiwix_dir"].split("/")
        if not all(_KIWIX_SEG.fullmatch(g) and g not in (".", "..") for g in segs):
            raise fail("kiwix_dir must be letters, digits, '_', '.', '-' in segments joined by '/', with no '..'")
        return Item(**raw)

    for key in ("file", "bytes"):
        if key not in raw:
            raise fail("missing required field '%s'" % key)
    if "url" in raw and "path" in raw:
        raise fail("give either url or path, not both")
    if "url" not in raw and "path" not in raw:
        raise fail("missing url or path")
    if "url" in raw and not allowed_url(raw["url"]):
        raise fail("url must be an https address")
    if "path" in raw:
        p = raw["path"]
        if not isinstance(p, str) or not p or p.startswith("/") or "\\" in p or "\0" in p \
                or ".." in p.split("/"):
            raise fail("path must be a repo-relative path without '..'")
    if not isinstance(raw["file"], str) or not _safe_file_name(raw["file"]):
        raise fail("file must be a plain name without '/', '\\', '..' or NUL")
    if isinstance(raw["bytes"], bool) or not isinstance(raw["bytes"], int) or raw["bytes"] < 0:
        raise fail("bytes must be a whole number")
    if "sha256" in raw and "unpinned" in raw:
        raise fail("give either sha256 or unpinned, not both")
    if "sha256" not in raw and "unpinned" not in raw:
        raise fail("a book needs sha256, or unpinned with the reason in words")
    if "sha256" in raw and (not isinstance(raw["sha256"], str) or not _SHA.fullmatch(raw["sha256"])):
        raise fail("sha256 must be 64 lowercase hex characters")
    if "unpinned" in raw and (not isinstance(raw["unpinned"], str) or not raw["unpinned"].strip()):
        raise fail("unpinned must give the reason in words")
    if "pictures" in raw:
        fields = dict(raw)
        fields["pictures_base"], fields["pictures"] = _check_pictures(fields.pop("pictures"), raw, fail)
        return Item(**fields)
    return Item(**raw)


def picture_path_ok(path: Any) -> bool:
    """A picture's path under its book's folder: plain segments joined by '/', ending in a picture type."""
    if not isinstance(path, str) or not path.lower().endswith(PICTURE_TYPES):
        return False
    return all(_PICTURE_SEG.fullmatch(seg) for seg in path.split("/"))


def _check_pictures(pics: Any, raw: dict, fail) -> Tuple[str, Tuple[Tuple[str, int, str], ...]]:
    """A book that is a web page with pictures. The page and every picture carry a checksum,
    and every picture sits under the page's own folder, so the page finds them on the card."""
    if not isinstance(pics, dict):
        raise fail("pictures must be an object with 'base' and 'files'")
    unknown = sorted(set(pics) - {"base", "files"})
    if unknown:
        raise fail("unknown field '%s' in pictures" % unknown[0])
    base, files = pics.get("base"), pics.get("files")
    if "url" not in raw:
        raise fail("a book with pictures needs a url; it cannot come from a path")
    if "sha256" not in raw:
        raise fail("a book with pictures needs sha256 for its page")
    if not isinstance(base, str) or not allowed_url(base):
        raise fail("pictures base must be an https address")
    if not base.endswith("/"):
        raise fail("pictures base must be a folder address that ends with '/'")
    if not raw["url"].startswith(base) or "/" in raw["url"][len(base):] or not raw["url"][len(base):]:
        raise fail("url must be a page directly inside pictures base")
    if not isinstance(files, list) or not files:
        raise fail("pictures needs a list of files with at least one picture")
    seen = {raw["file"].lower()}
    out = []
    for n, f in enumerate(files, 1):
        if not isinstance(f, dict) or sorted(f) != ["bytes", "file", "sha256"]:
            raise fail("picture %d must have exactly 'file', 'bytes' and 'sha256'" % n)
        if not picture_path_ok(f["file"]):
            raise fail("picture %d has a file path that is not a plain path to a picture inside the folder" % n)
        if f["file"].lower() in seen:
            raise fail("picture %d is listed twice or takes the page's name: %s" % (n, f["file"]))
        seen.add(f["file"].lower())
        if isinstance(f["bytes"], bool) or not isinstance(f["bytes"], int) or f["bytes"] <= 0:
            raise fail("picture %d: bytes must be a whole number above 0" % n)
        if not isinstance(f["sha256"], str) or not _SHA.fullmatch(f["sha256"]):
            raise fail("picture %d: sha256 must be 64 lowercase hex characters" % n)
        out.append((f["file"], f["bytes"], f["sha256"]))
    return base, tuple(out)


def load_items(root: Path) -> List[Item]:
    items: List[Item] = []
    seen: Dict[str, str] = {}
    for path in sorted((Path(root) / "items").glob("*.json")):
        data = _read_json(path)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise CatalogError('%s: the file must be {"items": [...]}' % path.name)
        for n, raw in enumerate(data["items"], 1):
            item = _check_item(raw, path.name, n)
            if item.id in seen:
                raise CatalogError("%s: %s: duplicate id (already in %s)" % (path.name, item.id, seen[item.id]))
            seen[item.id] = path.name
            items.append(item)
    for item in items:
        if item.requires is not None and item.requires not in seen:
            raise CatalogError("%s: %s: requires '%s', but '%s' is not an item id"
                               % (seen[item.id], item.id, item.requires, item.requires))
    return items


def _names(folder: Path) -> List[str]:
    return sorted(p.stem for p in folder.glob("*.json")) if folder.is_dir() else []


def _load_named(root: Path, folder: str, name: str, what: str) -> Tuple[Path, Any]:
    if not _MAP.fullmatch(name or ""):
        raise CatalogError("%s '%s' is not a valid name" % (what, name))
    path = Path(root) / folder / (name + ".json")
    if not path.is_file():
        have = _names(Path(root) / folder)
        raise CatalogError("no %s named '%s'. Available: %s" % (what, name, ", ".join(have) or "none"))
    data = _read_json(path)
    if not isinstance(data, dict):
        raise CatalogError("%s: the file must be a JSON object" % path.name)
    return path, data


def _text(data: dict, key: str, fname: str, label: str) -> str:
    v = data.get(key)
    if not isinstance(v, str) or not v.strip():
        raise CatalogError("%s: %s: '%s' must be non-empty text" % (fname, label, key))
    return v


def load_region(root: Path, name: str) -> Region:
    path, data = _load_named(root, "regions", name, "region")
    unknown = sorted(set(data) - {"name", "maps"})
    if unknown:
        raise CatalogError("%s: %s: unknown field '%s'" % (path.name, name, unknown[0]))
    title = _text(data, "name", path.name, name)
    maps = data.get("maps")
    if not isinstance(maps, list):
        raise CatalogError("%s: %s: 'maps' must be a list of map file names" % (path.name, name))
    for m in maps:
        if not isinstance(m, str) or not _MAPFILE.fullmatch(m):
            raise CatalogError("%s: %s: map name %r may use only letters, digits, '_' and '-', with single spaces between words" % (path.name, name, m))
    return Region(id=name, name=title, maps=tuple(maps))


def load_reader(root: Path, name: str) -> Reader:
    path, data = _load_named(root, "readers", name, "reader")
    unknown = sorted(set(data) - {"name", "internal_gb", "card_max_gb", "apps"})
    if unknown:
        raise CatalogError("%s: %s: unknown field '%s'" % (path.name, name, unknown[0]))
    title = _text(data, "name", path.name, name)
    for key in ("internal_gb", "card_max_gb"):
        v = data.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise CatalogError("%s: %s: '%s' must be a whole number" % (path.name, name, key))
    apps = data.get("apps")
    if not isinstance(apps, list) or not all(isinstance(a, str) and a for a in apps):
        raise CatalogError("%s: %s: 'apps' must be a list of names" % (path.name, name))
    return Reader(id=name, name=title, internal_gb=data["internal_gb"],
                  card_max_gb=data["card_max_gb"], apps=tuple(apps))


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_places(path: Optional[Path]) -> List[Place]:
    """The person's places, from a file kept outside the repo. Every problem raises PlacesError."""
    if path is None:
        return []
    path = Path(path)
    name = path.name

    def fail(msg: str) -> PlacesError:
        return PlacesError("The places file %s %s." % (name, msg))

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise fail("could not be read (%s)" % (e.strerror or e.__class__.__name__))
    except UnicodeDecodeError:
        raise fail("could not be read (it is not UTF-8 text)")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise fail("is not valid JSON (line %d)" % getattr(e, "lineno", 1))
    if not isinstance(data, dict) or not isinstance(data.get("places"), list):
        raise fail('must be {"places": [...]}')
    places: List[Place] = []
    for n, raw in enumerate(data["places"], 1):
        if not isinstance(raw, dict) or set(raw) != {"name", "lat", "lon", "zoom"}:
            raise fail("has a problem at entry %d: a place has exactly name, lat, lon and zoom" % n)
        if not isinstance(raw["name"], str) or not raw["name"].strip() or not _number(raw["lat"]) \
                or not _number(raw["lon"]) or not isinstance(raw["zoom"], int) or isinstance(raw["zoom"], bool):
            raise fail("has a problem at entry %d: name must be text, lat and lon numbers, zoom a whole number" % n)
        if not (-90 <= raw["lat"] <= 90 and -180 <= raw["lon"] <= 180):
            raise fail("has a problem at entry %d: lat or lon is out of range" % n)
        places.append(Place(raw["name"], float(raw["lat"]), float(raw["lon"]), raw["zoom"]))
    return places


def _asked_for(items: List[Item], with_ids: List[str], without: List[str]) -> List[Item]:
    """Core items, plus with_ids, minus every id or whole section in without."""
    ids = {i.id for i in items}
    sections = {s for s, _ in SECTIONS}
    for name in with_ids:
        if name not in ids:
            raise CatalogError("--with: '%s' is not an item id" % name)
    for name in without:
        if name not in ids and name not in sections:
            raise CatalogError("--without: '%s' is neither an item id nor a section" % name)
    out = []
    for i in items:
        if i.tier != "core" and i.id not in with_ids:
            continue
        if i.id in without or i.section in without:
            continue
        out.append(i)
    return out


def select(items: List[Item], with_ids: List[str], without: List[str]) -> List[Item]:
    """Core items, plus with_ids, minus every id or whole section in without. An item
    that a selected item requires stays in, whatever without or its tier says."""
    chosen = {i.id for i in _asked_for(items, with_ids, without)}
    by_id = {i.id: i for i in items}
    todo = list(chosen)
    while todo:
        need = by_id[todo.pop()].requires
        if need is not None and need in by_id and need not in chosen:
            chosen.add(need)
            todo.append(need)
    return [i for i in items if i.id in chosen]


def pulled_in(items: List[Item], with_ids: List[str], without: List[str]) -> List[Item]:
    """The items select keeps only because a selected item requires them."""
    asked = {i.id for i in _asked_for(items, with_ids, without)}
    return [i for i in select(items, with_ids, without) if i.id not in asked]
