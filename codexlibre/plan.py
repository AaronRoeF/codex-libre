"""The size report and the yes before any download.

Nothing here touches the network. The report says how much the pack weighs,
how much of it the card already holds and whether the rest fits. confirm is
the only gate in front of the first download: a pack that does not fit is
refused whatever is typed.
"""
from __future__ import annotations

import os
import stat
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import AbstractSet, List, Optional, Tuple

from codexlibre.catalog import SECTIONS
from codexlibre.resolve import Download, Skip, card_path, whole_on_card

FOUR_GB = 4 * 1024 ** 3


@dataclass(frozen=True)
class Row:
    section: str
    items: int
    bytes: int
    unknown: int


@dataclass(frozen=True)
class Report:
    rows: Tuple[Row, ...]
    total_bytes: int
    needed_bytes: int                   # what is still to download: not whole on the card, less bytes kept in a .part
    unknown: Tuple[str, ...]            # item ids with no known size
    disk_free: int
    over_4gb: Tuple[str, ...]           # item ids

    @property
    def fits(self) -> bool:
        return self.needed_bytes <= self.disk_free


def human(n: int) -> str:
    """1536 -> '1.5 KB'. Powers of 1024."""
    if n < 1024:
        return "%d B" % n
    value = float(n)
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if value < 1024 or unit == "GB":
            return "%.1f %s" % (value, unit)
    return "%d B" % n  # pragma: no cover


def _whole(card: Path, download: Download) -> Optional[int]:
    """The size of the whole file on the card (the test fetch uses, less the checksum), or None."""
    try:
        return whole_on_card(card, download)
    except OSError:
        return None


def _part_bytes(card: Path, download: Download) -> int:
    """How many bytes of this download are already kept in its .part file."""
    try:
        part = card_path(card, download.dest.with_name(download.dest.name + ".part"))
        st = os.stat(str(part))
    except (ValueError, OSError):
        return 0
    return st.st_size if stat.S_ISREG(st.st_mode) else 0


def size_report(downloads: List[Download], card: Path, disk_free: int,
                recheck: AbstractSet[str] = frozenset()) -> Report:
    """recheck holds card paths whose file failed its checksum, so they count as still needed."""
    order = [s for s, _ in SECTIONS]
    for dl in downloads:
        if dl.section not in order:
            order.append(dl.section)
    counts = OrderedDict((s, [0, 0, 0]) for s in order)   # items, bytes, unknown
    total = needed = 0
    unknown = []
    over = []
    for dl in downloads:
        row = counts[dl.section]
        if not dl.part_of:          # a picture is part of its book: its bytes count, the book is one item
            row[0] += 1
        present = None if dl.dest.as_posix() in recheck else _whole(card, dl)
        if present is not None:
            size = present
        elif dl.bytes is None:
            row[2] += 1
            unknown.append(dl.item_id)
            continue
        else:
            size = dl.bytes
            needed += max(dl.bytes - _part_bytes(card, dl), 0)
        row[1] += size
        total += size
        if size >= FOUR_GB:
            over.append(dl.item_id)
    rows = tuple(Row(s, c[0], c[1], c[2]) for s, c in counts.items())
    return Report(rows, total, needed, tuple(unknown), disk_free, tuple(over))


def render(report: Report, region: str, reader: str, skips: List[Skip]) -> str:
    names = dict(SECTIONS)
    lines = ["Card plan for region %s and reader %s." % (region, reader), ""]
    for row in report.rows:
        if row.items:
            lines.append("  %-12s %5d  %10s" % (names.get(row.section, row.section), row.items, human(row.bytes)))
    lines.append("  %-12s %5d  %10s" % ("total", sum(r.items for r in report.rows), human(report.total_bytes)))
    lines.append("")
    on_card = report.total_bytes - report.needed_bytes
    if on_card:
        lines.append("%s is already on the card." % human(on_card))
    lines.append("Still to download: %s." % human(report.needed_bytes))
    lines.append("Free on the card: %s." % human(report.disk_free))
    if not report.fits:
        lines.append("This is %s more than the card has free. Use a bigger card or take something out "
                     "with --without." % human(report.needed_bytes - report.disk_free))
    if report.unknown:
        n = len(report.unknown)
        lines.append("%d %s no size yet, so the total may be low: %s."
                     % (n, "item has" if n == 1 else "items have", ", ".join(report.unknown)))
    if report.over_4gb:
        n = len(report.over_4gb)
        lines.append("%d %s over 4 GB: %s. The card must be formatted exFAT."
                     % (n, "item is" if n == 1 else "items are", ", ".join(report.over_4gb)))
    if skips:
        lines.append("")
        lines.append("Skipped before any download:")
        for s in skips:
            lines.append("  %s: %s" % (s.title, s.reason))
    return "\n".join(lines) + "\n"


def confirm(report: Report, assume_yes: bool, stdin, stdout) -> bool:
    """True only when the pack fits and the person agreed (or --yes was given)."""
    if not report.fits:
        stdout.write("The pack does not fit on this card, so nothing will be downloaded.\n")
        return False
    if assume_yes:
        return True
    stdout.write("Download %s to this card? [y/N] " % human(report.needed_bytes))
    stdout.flush()
    try:
        answer = stdin.readline()
    except (OSError, ValueError):
        return False
    return answer.strip().lower() in ("y", "yes")
