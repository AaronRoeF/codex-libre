"""Write the three files of our own onto the card.

RIGHTS.md says where every file came from and what its source says about
reusing it. START-HERE.txt tells a person how to use the card with no app of
ours. codex/index.json is the one record of what is on the card; the home
screen app (plan 2) reads it. Format 1 is provisional until device test 6.

Every title, source, rights line and skip reason is text from outside this
module. It is cleaned before it goes into a table or a page, and the list is
written with json.dumps, never built from strings.

Each file is written whole: a temp file in the same folder, then a rename.
"""
from __future__ import annotations

import json
import os
import unicodedata
from collections import OrderedDict
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional

from codexlibre.catalog import SECTIONS, Place, Reader
from codexlibre.fetch import CardStopped, Result, present_size
from codexlibre.plan import human
from codexlibre.resolve import Download, Skip, card_path

OURS = ("RIGHTS.md", "START-HERE.txt", "codex/index.json")   # written in this order; the list is last
STRAY_FOLDERS = ("books", "kiwix", "maps")
APP_NAMES = {"koreader": "KOReader", "kiwix": "Kiwix", "organicmaps": "Organic Maps"}
APP_USES = {"koreader": "reads the books", "kiwix": "opens the archives", "organicmaps": "shows the maps"}
FORMAT = 1


def _readable(text: str) -> str:
    """Text that encodes as UTF-8: bytes of a file name that were not UTF-8 become U+FFFD."""
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        pass
    try:
        return text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    except UnicodeEncodeError:
        return "".join("\ufffd" if "\ud800" <= c <= "\udfff" else c for c in text)


def write_whole(path: Path, text: str) -> None:
    """Write text to path so that path is always the old file or the new one, never half of one.

    OSError is raised as it came, after the temp file is removed.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".%s.%d.tmp" % (path.name, os.getpid()))
    try:
        with open(str(tmp), "wb") as f:
            f.write(_readable(text).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    except BaseException:
        try:
            os.unlink(str(tmp))
        except OSError:
            pass
        raise


def _plain(text: str) -> str:
    """Control characters and line breaks become a space, runs of spaces collapse, the ends are trimmed."""
    spaced = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in str(text))
    return " ".join(spaced.split())


def clean_title(text: str) -> str:
    """Safe in one cell of a Markdown table: no control characters, no line break, '\\' written as
    '\\\\' and then '|' as '\\|'."""
    return _plain(text).replace("\\", "\\\\").replace("|", "\\|")


def _on_card(card: Path, results: List[Result]) -> List[Result]:
    """The results whose file is on the card, in the order they arrived."""
    out = []
    for r in results:
        if r.status == "skipped":
            continue
        try:
            if card_path(card, r.download.dest).is_file():
                out.append(r)
        except ValueError:
            continue
    return out


def kept_files(card: Path, known: List[Download], results: List[Result]) -> List[Result]:
    """Files the catalog knows that are whole on the card and that no fetched or present
    result names: kept from an earlier build, with status "kept" and the size on disk.

    The test is fetch's own, so a pinned file must match its checksum. A file
    that fails it is not the catalog's file; it is left for the stray list.
    """
    named = {r.download.dest.as_posix() for r in results if r.status != "skipped"}
    out = []
    for d in known:
        rel = d.dest.as_posix()
        if rel in named:
            continue
        try:
            size = present_size(d, card)
        except CardStopped:
            continue
        if size is not None:
            named.add(rel)
            out.append(Result(d, "kept", bytes=size))
    return out


def unrecorded(card: Path, results: List[Result]) -> List[str]:
    """Files under books/ kiwix/ maps/ that no fetched, present or kept result names, sorted.

    Left out: the .part and .part.tag files of this build's own downloads,
    and dotfiles and dot folders (.DS_Store, ._*, .Trashes and the like),
    which the computer writes.
    """
    named = {r.download.dest.as_posix() for r in results if r.status != "skipped"}
    own_parts = {r.download.dest.as_posix() + end for r in results for end in (".part", ".part.tag")}
    found = []
    for folder in STRAY_FOLDERS:
        root = Path(card) / folder
        if not root.is_dir():
            continue
        for current, dirs, files in os.walk(str(root)):
            dirs[:] = [x for x in dirs if not x.startswith(".")]
            for name in files:
                if name.startswith("."):
                    continue
                rel = PurePosixPath(*Path(current, name).relative_to(card).parts).as_posix()
                if rel not in named and rel not in own_parts:
                    found.append(_readable(rel))
    return sorted(found)


def missing_parts(results: List[Result]) -> List[str]:
    """What the card does not hold: each empty section, then the home screen app, then the index archive."""
    have = {r.download.section for r in results if r.status != "skipped"}
    out = ["%s: nothing on this card" % title for sid, title in SECTIONS if sid not in have]
    out.append("the home-screen app")
    out.append("the index archive")
    return out


def write_rights(card: Path, results: List[Result], built: date, strays: List[str],
                 pages: Optional[Dict[str, str]] = None) -> Path:
    """pages maps an item id to its source address, for a page that rows point to but the card lacks."""
    when = built.isoformat()
    lines = ["# Rights record", "",
             "Built on %s." % when, "",
             "Every file of the library on this card is listed here, with where it came from and what its source says about reusing it. "
             "A file marked \"pinned\" matches the checksum the catalog holds for it. "
             "A file marked \"not pinned\" was compared with nothing. The build rewrote no file.", "",
             "| File | Title | Source | Rights | On card as of | Size | Checksum |",
             "|---|---|---|---|---|---|---|"]
    on_card = _on_card(card, results)
    listed: Dict[str, int] = {}      # a pictured book's id -> how many pictures the catalog lists for it
    for r in results:
        if r.download.part_of:
            listed[r.download.part_of] = listed.get(r.download.part_of, 0) + 1
    for r in on_card:
        d = r.download
        if d.part_of:
            continue                 # a picture is counted in its book's row
        size = r.bytes or d.bytes or 0
        name = clean_title(d.dest.as_posix())
        pinned = bool(d.sha256)
        if d.item_id in listed:
            mine = [p for p in on_card if p.download.part_of == d.item_id]
            size += sum(p.bytes or p.download.bytes or 0 for p in mine)
            pinned = pinned and all(p.download.sha256 for p in mine)
            want = listed[d.item_id]
            count = "%d" % want if len(mine) == want else "%d of %d" % (len(mine), want)
            name += " and %s %s" % (count, "picture" if want == 1 else "pictures")
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            name, clean_title(d.title), clean_title(d.source), clean_title(d.rights),
            when, human(size), "pinned" if pinned else "not pinned"))
    held = {r.download.item_id for r in on_card}
    wanting: Dict[str, int] = OrderedDict()
    for r in on_card:
        need = r.download.requires
        if need and need not in held:
            wanting[need] = wanting.get(need, 0) + 1
    for need, n in wanting.items():
        lines += ["", "The licence page that %d %s above %s to is not on this card. Its address is %s."
                  % (n, "row" if n == 1 else "rows", "points" if n == 1 else "point", _plain((pages or {}).get(need, need)))]
    lines += ["", '"not pinned" means the catalog holds no checksum for that file, because its source rebuilds it or gives none.']
    lines += ["", "## On this card but not put here by this build", ""]
    if strays:
        lines.append("This build makes no claim about the rights to these files.")
        lines.append("")
        lines += ["- %s" % _plain(s) for s in strays]
    else:
        lines.append("None.")
    path = card_path(card, PurePosixPath(OURS[0]))
    write_whole(path, "\n".join(lines) + "\n")
    return path


def _app(app: str) -> str:
    return APP_NAMES.get(app, _plain(app))


def _folder(dest: PurePosixPath) -> str:
    parts = dest.parts
    return "/".join(parts[:2] if parts[0] == "books" and len(parts) > 2 else parts[:1]) + "/"


def write_start_here(card: Path, reader: Reader, results: List[Result], skips: List[Skip],
                     missing: List[str], strays: List[str], places: bool) -> Path:
    on_card = _on_card(card, results)
    used = {r.download.opens_in for r in on_card}
    apps = [a for a in reader.apps if a in used] + sorted(a for a in used if a not in reader.apps)

    lines = ["CODEX LIBRE: START HERE", "",
             "This card is an offline library. Nothing on it needs a network to read.", ""]
    if apps:
        lines.append("Install these apps on the reader first:")
        lines += ["- %s %s." % (_app(a), APP_USES.get(a, "opens part of the card")) for a in apps]
        lines.append("")
    lines += ["What is on the card, by section:"]
    shown = False
    for sid, title in SECTIONS:
        mine = [r for r in on_card if r.download.section == sid]
        if not mine:
            continue
        shown = True
        folders = sorted({_folder(r.download.dest) for r in mine})
        opened = sorted({_app(r.download.opens_in) for r in mine})
        lines.append("- %s: %s (open with %s)" % (title, ", ".join(folders), ", ".join(opened)))
    if not shown:
        lines.append("- Nothing yet.")
    lines += ["", "You can also open any file from the reader's file manager. The card works without an app of ours."]
    if any(r.download.section == "maps" for r in on_card):
        lines.append("The map folder (maps/) is not yet confirmed to work on the reader. "
                     "If the map app does not find the maps, copy them into the map app's own folder.")
    lines += ["", "Files larger than 4 GB need a card formatted as exFAT. FAT32 cannot hold them.", ""]
    if missing:
        lines.append("This card is missing:")
        lines += ["- %s" % _plain(m) for m in missing]
        lines.append("")
    if skips:
        lines.append("These items were skipped, and why:")
        lines += ["- %s: %s" % (_plain(s.title), _plain(s.reason)) for s in skips]
        lines.append("")
    if strays:
        lines.append("These files are on the card, but this build did not put them there:")
        lines += ["- %s" % _plain(s) for s in strays]
        lines.append("")
    lines.append("The rights to every file of the library on this card are in RIGHTS.md.")
    if places:
        lines.append("The card's list, codex/index.json, holds coordinates the builder added. Keep the card private.")
    lines += ["",
              "If you ever set another home screen on the reader, go to the reader's settings and choose its own home screen again.",
              "",
              "The books and guides are word for word what their publishers sent. "
              "The build does not rewrite, summarize or translate them."]
    path = card_path(card, PurePosixPath(OURS[1]))
    write_whole(path, "\n".join(lines) + "\n")
    return path


def write_index(card: Path, results: List[Result], places: List[Place], region: str, reader: str, built: date) -> Path:
    on_card = _on_card(card, results)
    sections: Dict[str, Dict[str, List[dict]]] = {sid: {} for sid, _ in SECTIONS}   # section -> shelf -> items (insertion order)
    for r in on_card:
        d = r.download
        if d.section == "maps" or d.section not in sections or d.part_of:
            continue
        item = {"id": d.item_id, "title": d.title, "opens_in": d.opens_in, "file": d.dest.as_posix()}
        sections[d.section].setdefault(d.shelf, []).append(item)
    if any(r.download.section == "maps" for r in on_card):
        shelf = sections["maps"].setdefault("Maps", [])
        shelf.append({"id": "map-app", "title": "The whole map", "opens_in": "organicmaps"})
        for n, p in enumerate(places, 1):
            shelf.append({"id": "place-%d" % n, "title": p.name, "opens_in": "organicmaps",
                          "place": {"lat": p.lat, "lon": p.lon, "zoom": p.zoom}})
    doc = {"format": FORMAT, "built": built.isoformat(), "region": region, "reader": reader,
           "sections": [{"id": sid, "title": title,
                         "shelves": [{"title": s, "items": items} for s, items in sections[sid].items()]}
                        for sid, title in SECTIONS]}
    path = card_path(card, PurePosixPath(OURS[2]))
    write_whole(path, json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=False) + "\n")
    return path
