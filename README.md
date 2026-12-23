# Codex Libre: an offline survival library for an e-ink reader

Codex Libre is a free, build-it-yourself offline library for a pocket
e-ink reader. It holds survival and medical manuals, an offline Wikipedia,
and topographic maps of your region. It works with every radio off and
reads in full sun.

Every part is already free: public-domain books, government manuals and
maps, and open archives. This repo is the list of what to load, the
reasons behind each choice, and the build written down as it happens.

> **Status, December 2026: early.** Here today: the checked source lists,
> the kit list, the build log, and one working map test. The one-command
> installer isn't written yet. You can still
> [assemble one by hand](#build-one-by-hand-today), and
> [help is wanted](#contribute).

![A USGS topographic map of Boulder, Colorado, converted to 16 shades of grey at the size of a 6-inch e-reader screen](docs/img/topo-sample-boulder.png)

*One screen of a US Geological Survey topographic map, converted for a
16-grey e-ink display. The script is in
[`tools/topo-test`](tools/topo-test/).*

**On this page:** [Why](#why-build-an-offline-survival-library) ·
[How](#how-it-works) · [What's in it](#whats-in-the-library) ·
[Related projects](#related-projects) · [Contribute](#contribute) ·
[License](#license-and-terms)

---

## Why build an offline survival library

When the power or the network goes down, the answers on your phone go
with it. Is this water safe to drink? How do I stop this bleeding? Where
does this trail come out?

The answers are already written down, and they're free. The US Army, the
Federal Emergency Management Agency (FEMA), the World Health Organization
and a century of public-domain authors wrote the manuals. Wikipedia
without pictures fits on a memory card. The US Geological Survey (USGS)
publishes a topographic map of the whole country, one sheet at a time, in
the public domain.

What's missing is assembly. The manuals sit in a dozen places. The
encyclopedia comes in a format most e-readers can't open. The maps are
drawn for color screens.

An e-ink reader is the right home for all of it. It reads in sunlight,
and reviewers get days of reading from one charge.

I saw the [Survival Codex](https://survivalcodex.com/), a commercial
e-reader built for this. I wanted to build my own, reuse the work other
people have already done, and make it easy for you to build yours. That's
Codex Libre.

Four rules hold the project together:

1. **Radios off.** Nothing on the device needs a network when you read it.
2. **Word for word.** Medical and survival text is carried from named
   sources exactly as published. Nothing is written, summarized or
   translated by AI.
3. **Borrow before building.** If another project has done the work, we
   link to it and use it.
4. **Every item has a receipt.** Source, year and rights are recorded for
   each book, archive and map.

---

## How it works

Your computer does the work. The reader only displays.

```
YOUR COMPUTER                        THE READER (airplane mode)
-------------                        --------------------------
1. pick a device and a region        home     -> our home screen
2. fetch from the public sources     maps     -> offline map app
3. convert for a grey screen   copy  look-up  -> Kiwix (Wikipedia)
4. build the index            ---->  manuals  -> KOReader
5. pack, with a size report          index    -> one search box
```

### The reference build

- **Reader:** an Android e-ink reader with a memory card slot. The
  reference device is the Boox Palma 3: a 6.13-inch black-and-white
  screen, 128 GB built in, and a microSD slot. Details and the rest of
  the kit are in [KIT.md](KIT.md).
- **Three existing apps do the reading:**
  [Organic Maps](https://organicmaps.app/) for maps,
  [Kiwix](https://kiwix.org/) for the encyclopedia archives, and
  [KOReader](https://koreader.rocks/) for books.
- **What this project adds:** the installer, the region picker, one
  index across all of it, map conversion for grey screens, and a small
  home screen of our own. The home screen shows the subject tree and a
  search box, then opens the right app at the right page, book or place.
  It does no reading itself.

We haven't run these apps on the reference device yet. The first device
tests are listed in the [build log](BUILD-LOG.md).

### Build one by hand today

You don't need our installer to get most of the way.

1. **Get the hardware.** A reader, a memory card, a power bank and a
   folding solar panel. See [KIT.md](KIT.md).
2. **Install three apps** while you still have a network. KOReader and
   Organic Maps are on [F-Droid](https://f-droid.org/). Kiwix for Android
   comes from [kiwix.org](https://kiwix.org/).
3. **Download the encyclopedia** from the
   [Kiwix library](https://library.kiwix.org/). Wikipedia's medical
   articles are 1.0 GB. All of English Wikipedia without pictures is
   49 GB. A file over 4 GB reportedly needs a memory card formatted as
   exFAT.
4. **Load the manuals.** The [SHTF](https://github.com/XyraSinclair/SHTF)
   project has a script that rebuilds 135 books from their original
   sources. Copy them to the reader and open them in KOReader.
5. **Download your maps** inside Organic Maps, state by state, before you
   leave coverage. The western US, western Canada and Alaska come to
   4.2 GiB in 48 files.
6. **Turn on airplane mode and test it.** Look up how to purify water.
   Find your house on the map. If either takes more than a minute, fix
   it now.

### What the installer will do

One command, on a machine that isn't mine: pick a device, pick a region,
and it fetches, converts, indexes and packs the library, then reports the
size of each section. The design comes before the code, and both will
land here.

The test for done: in airplane mode, "purify water", "apply a
tourniquet" and the map of home are each five presses or fewer from the
home screen.

---

## What's in the library

The full index, with a link, a size and a rights line for every item, is
in **[LIBRARY.md](LIBRARY.md)**. The short version:

| Shelf | What | Where it comes from | Size |
|---|---|---|---|
| Stay alive | 135 manuals in 11 categories: medical, survival, food and water, herbal medicine, radio, power, sanitation, mechanical, navigation, construction, metalworking | [SHTF](https://github.com/XyraSinclair/SHTF) | 590 MB |
| Look up | English Wikipedia: medical articles, the most-read articles, or all of it, without pictures | [Kiwix](https://library.kiwix.org/) | 1.0, 3.2 or 49 GB |
| Reference | 62 offline archives in 6 categories: medicine, survival, education, repair, agriculture, computing. The video collections are skipped for e-ink | [Project NOMAD](https://github.com/Crosstalk-Solutions/project-nomad) catalog | up to 86 GB |
| Hunt | 9 titles: field care of big game ([copied into this repo](library/hunt/field-care-of-harvested-big-game/)), saving meat, tanning, hides and furs | our additions | about 11 MB |
| Forage | 18 plant and mushroom books, each one checked for pictures that survive a grey screen | our additions | about 650 MB |
| Knots and rope | 5 books of knots, splices and tackle, with the pictures checked in grey. Three come with the manuals above | [SHTF](https://github.com/XyraSinclair/SHTF) and our additions | about 13 MB |
| Rebuild | 30 titles: rules of order, the US Constitution, school readers, machine tools, electricity, paper, glass, concrete, printing | our additions | over 330 MB |
| Maps, whole region | Roads, trails and towns, drawn on the device. Contour lines per the app's description, not yet tested by us | [Organic Maps](https://organicmaps.app/) | 4.2 GiB for the western US, western Canada and Alaska |
| Maps, official sheets | USGS topographic sheets converted to grey pages, for the places that matter most to you | USGS US Topo | about 5 MB per sheet |

The focus region is the west coast of North America: Baja California,
California, Oregon, Washington, British Columbia and Alaska. The installer
will let you pick your own.

**Known gaps.** No modern hunter-education manual with an open license.
No plant identification with line drawings for Baja, the desert
Southwest, Alaska or British Columbia. Nothing yet on metal casting or
making basic chemicals. See [Contribute](#contribute).

---

## Related projects

Codex Libre stands on these. If one of them fits you better, use it.

**Offline libraries and collections**

| Project | What it gives you |
|---|---|
| [SHTF](https://github.com/XyraSinclair/SHTF) | 135 e-reader-ready books, field playbooks, emergency cards, and USGS map download lists. MIT-licensed scripts |
| [Project NOMAD](https://github.com/Crosstalk-Solutions/project-nomad) | An offline knowledge and education server, with a curated catalog of offline archives. Apache-2.0 |
| [Kiwix](https://kiwix.org/) | Offline Wikipedia and many other sites, packed as ZIM archive files. [Library](https://library.kiwix.org/), [downloads](https://download.kiwix.org/zim/) |
| [Project Gutenberg](https://www.gutenberg.org/) | Public-domain books |
| [Internet Archive](https://archive.org/) | Scanned books and government publications |
| [Standard Ebooks](https://standardebooks.org/) | Carefully produced public-domain ebooks |
| [Hesperian Health Guides](https://hesperian.org/) | *Where There Is No Doctor* and its family of health guides |

**Reading apps and tools**

| Project | What it gives you |
|---|---|
| [KOReader](https://github.com/koreader/koreader) | An ebook reader app for e-ink devices: PDF, EPUB, DjVu and more. AGPL-3.0 |
| [Kiwix for Android](https://github.com/kiwix/kiwix-android) | Opens ZIM archives on an Android reader. GPL-3.0 |
| [zim-tools](https://github.com/openzim/zim-tools) and [python-libzim](https://github.com/openzim/python-libzim) | Read and write ZIM archives. GPL-3.0 |
| [zim-converter](https://github.com/Bartvelp/zim-converter) | Converts ZIM archives to a database for a KOReader plugin |
| [CrossPoint Reader](https://github.com/crosspoint-reader/crosspoint-reader) | Open-source e-reader firmware |
| [F-Droid](https://f-droid.org/) | An app store for free and open-source Android apps |

**Maps**

| Project | What it gives you |
|---|---|
| [Organic Maps](https://github.com/organicmaps/organicmaps) | Offline maps for Android and iOS, built on OpenStreetMap data |
| [CoMaps](https://codeberg.org/comaps/comaps) | A community-run fork of Organic Maps |
| [OsmAnd](https://github.com/osmandapp/OsmAnd) | Offline maps and navigation |
| [USGS US Topo](https://tnmaccess.nationalmap.gov/api/v1/docs) | Public-domain topographic maps of the United States, by download service |
| [Natural Resources Canada](https://ftp.maps.canada.ca/pub/nrcan_rncan/raster/) | Canadian topographic map scans |
| [INEGI](https://www.inegi.org.mx/) | Mexico's national mapping agency |
| [Geofabrik](https://download.geofabrik.de/) | OpenStreetMap data extracts by region |
| [Natural Earth](https://www.naturalearthdata.com/) | Public-domain world map data |

**Devices built for this**

| Project | What it gives you |
|---|---|
| [Survival Codex](https://survivalcodex.com/) | A commercial e-ink survival reader. The product that started this project |
| [doba](https://github.com/festchenko/doba) | An offline e-ink survival device on a LilyGo board, with topographic maps and an offline library |

Know one that belongs here? [Add it](#contribute).

---

## Contribute

**Will you add one source?** One good book with a clear rights line helps
more than anything else right now.

Most wanted:

1. **Plant identification with line drawings** and a clear license, for
   Baja California, the desert Southwest, Alaska or British Columbia.
2. **A modern hunter-education manual** with an open license.
3. **Metal casting, charcoal, acids and alkalis.** The chemistry and
   materials shelf is thin.
4. **Device reports.** If you own an Android e-ink reader, tell us how
   Organic Maps, Kiwix and KOReader behave on it: legibility in grey,
   browsing a map with no GPS, battery days in airplane mode.
5. **Official map sources outside the US** that a script can download.
6. **Corrections.** A dead link or a wrong rights line is a bug.

How to add a source, and the checks every item passes, are in
[CONTRIBUTING.md](CONTRIBUTING.md). Open an issue or a pull request.

---

## License and terms

**Not for commercial purposes. Educational purposes only.**

- The lists, documents and scripts in this repo are under
  [Creative Commons Attribution-NonCommercial-ShareAlike 4.0](LICENSE)
  (CC BY-NC-SA 4.0). Copy them, change them and share them for any
  non-commercial purpose. Give credit, and share your changes under the
  same license.
- The books, archives and maps belong to their authors and publishers and
  keep their own terms. This repo links to them and records the rights
  line for each. It doesn't relicense them.
- One guide is copied into this repo under its publisher's own notice:
  [*Field Care of Harvested Big Game*](library/hunt/field-care-of-harvested-big-game/),
  from New Mexico State University, reproduced for educational purposes.
- If you hold rights to something listed here and want it removed, open
  an issue and it comes out.
- The full notice is in [NOTICE](NOTICE).

## Read this before you rely on it

- This is a reference library. It doesn't replace training or a doctor.
- Some of the books are more than a century old. Plant names and
  judgments about what's safe to eat have changed, mushrooms most of
  all. Never eat something on the strength of one old book and a grey
  picture.
- The reference reader has no GPS. The maps show the ground. They don't
  show where you are.

The knowledge is already free. Codex Libre puts it on one device that
still works when the network doesn't.
