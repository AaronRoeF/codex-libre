# Contributing to Codex Libre

The most useful thing you can send is one good source: a book, a manual
or a map set that's free to use, with proof on its own page.

Three ways to help, easiest first.

## Add a source

Open an issue with the "Add a source" form, or send a pull request that
adds a row to [LIBRARY.md](LIBRARY.md). Either way, include:

1. **The link** to the publisher's own page for the item. Not a mirror.
2. **The rights line, quoted** from that page, and the date you read it.
   "Public domain in the USA." "CC BY-SA 4.0." "No known copyright
   restrictions." If the page says nothing, say that.
3. **Title, author or agency, year, and file size.**
4. **Which shelf it fills,** and what it adds that the shelf lacks.
5. **For anything used to identify a plant, mushroom or animal: the
   picture check.** Open the book. Look at eight pages spread across it.
   Tell us what the pictures are (line drawings, photographs, none) and
   how they'd look in 16 shades of grey. Line drawings hold up.
   Photographs on dark backgrounds don't.

### What we take

- Public-domain works and works under an open license.
- Works whose publisher allows free copying for educational or
  non-commercial use, with the permission quoted.
- Government publications that are public domain by law.

### What we don't take

- Anything with no rights statement and no clear public-domain basis.
- Scans of books still in copyright, however useful.
- Text written, summarized or translated by AI. Medical and survival
  text is carried word for word from a named source.
- The files themselves. Don't attach or commit books, archives or maps.
  This repo holds links and records, and the build fetches each item
  from its publisher. A work is copied in only when its publisher's
  notice plainly allows it. Ask in an issue first.

### A book whose pictures are not in any single file

Some books have a page with a folder of pictures at their publisher and
no e-book that carries them. The catalog can list such a book as its
page plus each picture. A maintainer runs `tools/page_rows.py` to make
the row; it reads the page and each picture once and records a checksum
for every file. In your issue, give the address of the page.

## Send a device report

If you own an Android e-ink reader, open an issue with the "Device
report" form and tell us:

- The device, its Android version and its storage.
- How Organic Maps, Kiwix and KOReader install and run on it.
- Whether a map is legible in grey, and whether you can browse it with
  no GPS and the radios off.
- How many days the battery lasts in airplane mode, and how you measured.

A measured number beats an impression. "Six days, one hour of reading a
day, airplane mode, started at 100 percent" is the kind of report that
changes the kit list.

## Fix something

A dead link, a wrong size, or a rights line that doesn't match the page
is a bug. Open an issue or send the fix.

## Most wanted

1. Plant identification with line drawings and a clear license, for Baja
   California, the desert Southwest, Alaska or British Columbia.
2. A modern hunter-education manual with an open license.
3. Metal casting, charcoal, acids and alkalis.
4. A model constitution or charter for a small community.
5. Official topographic map sources outside the US that a script can
   download.
6. Your region. The reference build covers the west coast of North
   America. If you live elsewhere, tell us which map and plant sources
   you'd trust.

## Ground rules

- Be specific and cite the page. Every claim in this repo points to a
  source somebody opened.
- If a site refuses automated reads, leave it alone. Open it in a
  browser or skip it.
- Contributions are accepted under the repo's licenses, for
  non-commercial use only: [CC BY-NC-SA 4.0](LICENSE) for lists and
  documents, [PolyForm Noncommercial 1.0.0](LICENSE-CODE) for code.
- If you hold rights to something listed here and want it removed, open
  an issue and it comes out.
