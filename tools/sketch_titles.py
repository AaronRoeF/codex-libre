"""Maintainer tool: put the catalog's shelves and titles into the interface sketch.

    python3 tools/sketch_titles.py

The sketch (docs/mock/index.html) carries the catalog's book titles on one
line, `const BOOKS = {...};`. Run this after the catalog changes. A test
fails while the two differ. It reads no network.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(os.path.dirname(os.path.abspath(__file__))).parent
sys.path.insert(0, str(ROOT))
from codexlibre.catalog import load_items  # noqa: E402

SKETCH = ROOT / "docs" / "mock" / "index.html"
LINE = re.compile(r"^const BOOKS = (\{.*\});$", re.M)


def books(catalog: Path) -> Dict[str, Dict[str, List[str]]]:
    """Section id -> shelf -> titles, books only, in the catalog's own order."""
    out: Dict[str, Dict[str, List[str]]] = {}
    for item in load_items(catalog):
        if item.kind == "book":
            out.setdefault(item.section, {}).setdefault(item.shelf, []).append(item.title)
    return out


def in_sketch(text: str) -> Dict[str, Dict[str, List[str]]]:
    return json.loads(LINE.search(text).group(1))


def main() -> int:
    text = SKETCH.read_text(encoding="utf-8")
    line = "const BOOKS = %s;" % json.dumps(books(ROOT / "catalog"), ensure_ascii=False, separators=(",", ":"))
    if "</" in line:
        print("a title holds '</', which would end the sketch's script; nothing written", file=sys.stderr)
        return 1
    new, n = LINE.subn(lambda _: line, text)
    if n != 1:
        print("the sketch has no single `const BOOKS = {...};` line; nothing written", file=sys.stderr)
        return 1
    SKETCH.write_text(new, encoding="utf-8")
    print("%d titles written to %s" % (sum(len(t) for s in books(ROOT / "catalog").values() for t in s.values()), SKETCH))
    return 0


if __name__ == "__main__":
    sys.exit(main())
