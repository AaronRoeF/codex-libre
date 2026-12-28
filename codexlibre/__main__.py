"""The command line: check, size and build.

Exit codes: 0 built (skips included), 2 usage error or the builder said no,
3 the pack does not fit, 4 the catalog is invalid, 5 the card stopped taking
writes. No expected failure prints a traceback.
"""
from __future__ import annotations

import argparse
import dataclasses
import shutil
import sys
import time
from datetime import date
from pathlib import Path
from typing import List, Optional

from . import __version__
from . import fetch, pack, plan, resolve
from .catalog import (CatalogError, PlacesError, SECTIONS, load_items, load_places, load_reader,
                      load_region, pulled_in, select, _MAP, _names, _read_json)

USAGE = "usage: codex [--version] <check|size|build> ..."
STALE_DAYS = 180
NO_CARD = Path("/nonexistent/codex-libre-no-card")   # size without --to: nothing on a card to count


class _Usage(Exception):
    """A usage error. str() is one plain sentence."""


class _Stop(Exception):
    """argparse wanted to exit (for --help). Carries the exit code."""

    def __init__(self, code: int):
        Exception.__init__(self)
        self.code = code


class _Parser(argparse.ArgumentParser):
    def __init__(self, out, **kw):
        argparse.ArgumentParser.__init__(self, **kw)
        self._out = out

    def _print_message(self, message, file=None):
        if message:
            self._out.write(message)

    def error(self, message):
        raise _Usage(message[0].upper() + message[1:] + ".")

    def exit(self, status=0, message=None):
        if message:
            self._out.write(message)
        raise _Stop(status)


def _parser(out) -> argparse.ArgumentParser:
    top = _Parser(out, prog="codex", add_help=True,
                  description="Build an offline library card for an e-ink reader.")
    top.add_argument("--version", action="store_true", help="print the version and stop")
    sub = top.add_subparsers(dest="command", parser_class=lambda **kw: _Parser(out, **kw))
    sub.add_parser("check", help="load the whole catalog and report what it holds")
    for name, text in (("size", "print the size report and stop"), ("build", "fill a card")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--region", required=True, help="a file name in catalog/regions, without .json")
        p.add_argument("--reader", required=True, help="a file name in catalog/readers, without .json")
        p.add_argument("--to", required=(name == "build"), help="the card folder; it must already exist")
        p.add_argument("--with", dest="with_ids", action="append", default=[], metavar="ID",
                       help="add an extra item")
        p.add_argument("--without", dest="without", action="append", default=[], metavar="ID-OR-SECTION",
                       help="leave out an item or a whole section")
        if name == "build":
            p.add_argument("--places", help="your private places file; its contents go only into the card's list")
            p.add_argument("--yes", action="store_true", help="skip the question and download")
    return top


def _sources(root: Path) -> dict:
    data = _read_json(root / "sources.json")
    if not isinstance(data, dict):
        raise CatalogError("sources.json: the file must be a JSON object")
    return data


def _named(root: Path, folder: str, what: str, name: str) -> None:
    """A name the person typed must be a file in the catalog, or it is a usage error."""
    if not _MAP.fullmatch(name or "") or not (root / folder / (name + ".json")).is_file():
        have = ", ".join(_names(root / folder)) or "none"
        raise _Usage("There is no %s named '%s'. Available: %s." % (what, name, have))


def _count(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _check(root: Path, out, today: date) -> int:
    items = load_items(root)
    _sources(root)
    regions = [load_region(root, n) for n in _names(root / "regions")]
    readers = [load_reader(root, n) for n in _names(root / "readers")]
    print("The catalog loads: %s, %s, %s." % (_count(len(items), "item"), _count(len(regions), "region"),
                                             _count(len(readers), "reader")), file=out)
    for sid, title in SECTIONS:
        n = sum(1 for i in items if i.section == sid)
        if n:
            print("  %-12s %5d" % (title, n), file=out)
    stale = []
    for i in items:
        y, m, d = (int(x) for x in i.checked.split("-"))
        if (today - date(y, m, d)).days > STALE_DAYS:
            stale.append("%s (%s)" % (i.id, i.checked))
    if stale:
        print("Note: %d %s read more than %d days ago, so the rights line may have changed: %s."
              % (len(stale), "entry was" if len(stale) == 1 else "entries were", STALE_DAYS, ", ".join(stale)), file=out)
    return 0


def _whole(d: resolve.Download, card: Path) -> bool:
    """The present test fetch uses, checksum included. A card that fails here counts as not whole."""
    try:
        return fetch.present_size(d, card) is not None
    except fetch.CardStopped:
        return False


def _plan(args, root: Path, out, listings, sleep):
    """Load, select, resolve and print the size report.

    Returns (downs, skips, report, region, reader, places, card, items, known, all_whole):
    all_whole is True only for a build whose plan holds at least one download
    and every download is already whole on the card, checksum included.
    """
    if args.to is not None and not Path(args.to).is_dir():
        raise _Usage("The card folder does not exist. Make it first, then run the command again.")
    _named(root, "regions", "region", args.region)
    _named(root, "readers", "reader", args.reader)
    items = load_items(root)
    sources = _sources(root)
    region = load_region(root, args.region)
    reader = load_reader(root, args.reader)
    known = resolve.known_files(items, [load_region(root, n) for n in _names(root / "regions")])
    try:
        chosen = select(items, args.with_ids, args.without)
    except CatalogError as e:
        raise _Usage(str(e).rstrip(".") + ".")
    for page in pulled_in(items, args.with_ids, args.without):
        n = sum(1 for i in chosen if i.requires == page.id)
        print("Kept %s in the plan, because %d %s in the plan %s it."
              % (pack.clean_title(page.title), n, "item" if n == 1 else "items", "needs" if n == 1 else "need"), file=out)
    try:
        places = load_places(Path(args.places)) if getattr(args, "places", None) else []
    except PlacesError as e:
        raise _Usage(str(e))
    if listings is None:
        listings = fetch.HttpListings(sleep=sleep)
    planned = dataclasses.replace(region, maps=()) if "maps" in args.without else region   # --without maps
    downs, skips = resolve.resolve(chosen, planned, root.parent, sources, listings)
    card = Path(args.to) if args.to is not None else NO_CARD
    free = shutil.disk_usage(str(card)).free if args.to is not None else 0
    report = plan.size_report(downs, card, free)
    all_whole = False
    if args.command == "build" and downs and report.needed_bytes == 0 and not report.unknown:
        failing = frozenset(d.dest.as_posix() for d in downs if not _whole(d, card))
        if failing:
            report = plan.size_report(downs, card, free, recheck=failing)
        else:
            all_whole = True
    text = plan.render(report, region.id, reader.id, skips)
    if args.to is None:
        text = "".join(l + "\n" for l in text.splitlines() if not l.startswith(("Free on the card", "This is "))) \
            + "No card folder was named, so the fit was not checked. Add --to to check it.\n"
    out.write(text)
    return downs, skips, report, region, reader, places, card, items, known, all_whole


def _catalog_order(results: List[fetch.Result], known: List[resolve.Download]) -> List[fetch.Result]:
    """The records list files in catalog order, whichever run put them on the card."""
    where = {d.dest.as_posix(): n for n, d in enumerate(known)}
    return sorted(results, key=lambda r: where.get(r.download.dest.as_posix(), len(where)))


def _picture_skips(results: List[fetch.Result], kept: List[fetch.Result]) -> List[resolve.Skip]:
    """One line for each book that lacks pictures, however many: how many, and the first reason."""
    on_card = {r.download.dest for r in kept}
    wanted: dict = {}
    lacking: dict = {}
    for r in results:
        d = r.download
        if not d.part_of:
            continue
        wanted[d.part_of] = wanted.get(d.part_of, 0) + 1
        if r.status == "skipped" and d.dest not in on_card:
            lacking.setdefault(d.part_of, []).append(r)
    return [resolve.Skip(book, rs[0].download.title, "%d of its %d pictures are not on the card. %s"
                         % (len(rs), wanted[book], rs[0].reason))
            for book, rs in lacking.items()]


def _run(args, root: Path, out, stdin, listings, today, sleep) -> int:
    downs, skips, report, region, reader, places, card, items, known, all_whole = _plan(args, root, out, listings, sleep)
    if args.to is not None and not report.fits:
        print("The pack does not fit on this card, so nothing will be downloaded.", file=out)
        return 3
    if args.command == "size":
        return 0
    if not downs:
        print("Nothing in this plan can be downloaded.", file=out)
    elif all_whole:
        print("Everything in this plan is already on the card.", file=out)
    elif not plan.confirm(report, args.yes, stdin, out):
        print("Nothing was downloaded.", file=out)
        return 2

    stopped = False
    try:
        results, why = fetch.fetch_all(downs, card, lambda line: print(line, file=out), sleep=sleep)
    except KeyboardInterrupt as e:      # Ctrl-C: the card's three files are still written for what is on it
        stopped, why = True, ""
        results = getattr(e, "results", None) or [
            fetch.Result(d, "skipped", "The build was stopped before this file was finished.") for d in downs]
    kept = pack.kept_files(card, known, results)
    kept_ids = {r.download.item_id for r in kept if not r.download.part_of}
    recorded = _catalog_order(list(results) + kept, known)
    strays = pack.unrecorded(card, recorded)
    missing = pack.missing_parts(recorded)
    all_skips = [s for s in skips if s.item_id not in kept_ids] + \
        [resolve.Skip(r.download.item_id, r.download.title, r.reason)
         for r in results if r.status == "skipped" and not r.download.part_of and r.download.item_id not in kept_ids] + \
        _picture_skips(results, kept)
    map_on_card = any(r.download.section == "maps" for r in pack._on_card(card, recorded))
    try:
        pack.write_rights(card, recorded, today, strays, {i.id: i.source for i in items})
        pack.write_start_here(card, reader, recorded, all_skips, missing, strays, bool(places) and map_on_card)
        pack.write_index(card, recorded, places, region.id, reader.id, today)
    except OSError as e:
        if not why:
            why = "the card stopped taking writes (%s)" % (e.strerror or e.__class__.__name__)

    fetched = [r for r in results if r.status == "fetched"]
    present = [r for r in results if r.status == "present"]
    print("", file=out)
    print("%d fetched (%s), %d already there, %d skipped." % (
        len(fetched), plan.human(sum(r.bytes for r in fetched)), len(present), len(all_skips)), file=out)
    if kept:
        print("%d %s from an earlier build %s on the card and in the records."
              % (len(kept), "file" if len(kept) == 1 else "files", "is" if len(kept) == 1 else "are"), file=out)
    for s in all_skips:
        print("  skipped, %s: %s" % (s.title, s.reason), file=out)
    print("This card is missing:", file=out)
    for m in missing:
        print("  %s" % m, file=out)
    if strays:
        print("On the card, but not put there by this build:", file=out)
        for s in strays:
            print("  %s" % s, file=out)
    if why:
        print("The card was not finished: %s." % why, file=out)
        return 5
    if stopped:
        print("The build was stopped. The card is unfinished, and a rerun continues from what is on it.", file=out)
        return 2
    if all_skips:
        n = len(all_skips)
        print("The rights record, the start page and the list are written, %d %s skipped, and a rerun tries %s again."
              % (n, "item was" if n == 1 else "items were", "it" if n == 1 else "them"), file=out)
        return 0
    print("The card is built. The rights record, the start page and the list are on it.", file=out)
    return 0


def main(argv: List[str], stdin=None, stdout=None, listings=None,
         catalog_root: Optional[Path] = None, today: Optional[date] = None, sleep=time.sleep) -> int:
    out = stdout if stdout is not None else sys.stdout
    stdin = stdin if stdin is not None else sys.stdin
    today = today or date.today()
    root = Path(catalog_root) if catalog_root is not None else Path(__file__).resolve().parent.parent / "catalog"
    try:
        args = _parser(out).parse_args(argv)
        if args.version:
            print("codex-libre %s" % __version__, file=out)
            return 0
        if args.command is None:
            print(USAGE, file=out)
            return 2
        if args.command == "check":
            return _check(root, out, today)
        return _run(args, root, out, stdin, listings, today, sleep)
    except _Stop as e:
        return e.code
    except _Usage as e:
        print(str(e), file=out)
        return 2
    except CatalogError as e:
        print("The catalog has a problem. %s" % str(e).rstrip(".") + ".", file=out)
        return 4
    except OSError as e:
        print("The card could not be used (%s)." % (e.strerror or e.__class__.__name__), file=out)
        return 5
    except KeyboardInterrupt:
        print("Stopped by Ctrl-C. Files already on the card are kept, and a rerun continues from them.", file=out)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
