# Codex Libre build log

Written as the build happens, failures included. Newest entry last.

The rule for this log: a number appears only if a command produced it on
the day of the entry. Anything read from someone else's page is marked as
read, not measured.

---

## Entry 1, 2026-12-16: Can an official topo map become an e-reader page?

**Why this first.** Everything else in an offline field library already
exists in other people's projects: the manuals, the encyclopedia
archives, the reading app. The piece nobody had done was a topographic
map that reads on a 16-grey screen. If that failed, the project was a
book collection.

**Input.** One US Geological Survey (USGS) US Topo sheet: Boulder,
Colorado. A 47.2 MB PDF from the USGS download service. Public domain.

**Attempt 1: render the PDF as it comes. Failed.**
The sheet carries an aerial photograph under the line work. In 16 greys
the photo turns the page into grey mush. Contours and labels are
unreadable.

**Attempt 2: switch the photo layer off. Failed, twice.**
The PDF has named layers, and the photo is one of them. Turning it off
through the layer settings changed nothing in the render. Turning it off
by layer id changed nothing either. Both outputs were identical to
attempt 1.

**Attempt 3: delete the photo instead of hiding it. Worked.**
The page holds 170 large images. Those are the photo tiles. Deleting them
and rendering what's left gives a clean line map: contours, elevation
labels, roads, trails, woodland tint.

**Measured on this one sheet**

| Render | Pixels | File size (16-grey PNG) |
|---|---|---|
| Full detail (300 dots per inch) | 7200 × 8700 | 5.1 MB |
| Reduced detail (200 dots per inch) | 4800 × 5800 | 2.8 MB |

One sheet at full detail is about 40 screens of a 6-inch reader.

**Not solved**
- Contour lines come out light grey. They need a contrast adjustment
  before anyone judges them on a real screen.
- Nobody has looked at this on e-ink yet. A laptop screen is not the
  test.
- Whether a reading app can pan a 7200 × 8700 image on a small device is
  untested.

**Files.** The script is
[`tools/topo-test/render_topo_test.py`](tools/topo-test/render_topo_test.py).
One reader-sized crop is
[`docs/img/topo-sample-boulder.png`](docs/img/topo-sample-boulder.png).

---

## Entry 2, 2026-12-16: The region is bigger than the plan

**The region.** The western United States, Baja California, and north
through western Canada to Alaska.

**What the official sheets cost.** Counted from the USGS index of every
current US Topo sheet (65,240 rows). Sizes come from the same index. Page
sizes are projected from the single sheet in entry 1.

| Area | Sheets | Raw download | As pages, full detail | As pages, reduced |
|---|---|---|---|---|
| California, Oregon, Washington | 6,079 | 241 GB | 31 GB | 17 GB |
| 11 western states | 21,267 | 801 GB | 108 GB | 60 GB |
| Alaska | 11,177 | 280 GB | 57 GB | 31 GB |

The 11 states are Washington, Oregon, California, Nevada, Idaho, Montana,
Wyoming, Utah, Colorado, Arizona and New Mexico. The page sizes are an
estimate from one mountainous sheet. They aren't a measurement of the
set.

**What broke.** Three things at once.
1. The western states plus Alaska come to 165 GB of pages at full detail,
   and building them means pulling 1,081 GB of PDFs through a laptop
   first.
2. USGS sheets stop at the border. Canada and Baja need other sources.
3. An earlier figure in this project, "West Coast maps, about 9 GB", was
   wrong for the whole coast. It came from another project's priority
   list of 1,729 sheets. All three states are 6,079 sheets.

**What the same region costs as an offline map app's files.** Summed from
a public mirror's file listing for Organic Maps, dated 2026-12-16.

| Area | Files | Size |
|---|---|---|
| California, Oregon, Washington | 18 | 1,648 MiB |
| Nevada, Idaho, Montana, Wyoming, Utah, Colorado, Arizona, New Mexico | 16 | 1,331 MiB |
| Alaska | 1 | 178 MiB |
| British Columbia | 7 | 722 MiB |
| Yukon | 2 | 43 MiB |
| Alberta | 3 | 327 MiB |
| `Mexico_California` | 1 | 58 MiB |
| **Total** | **48** | **4.2 GiB** |

Not checked: that `Mexico_California` covers both Baja states; that these
files carry contour lines for Alaska and the Yukon; that the app is
usable on a grey screen; that it lets you browse with no GPS.

**Consequence.** 4.2 GiB against 165 GB. A map app that draws the map on
the device covers the whole region, both borders included, in the space
that fewer than 900 of the 32,444 scanned sheets would take. That only
works on an e-ink device that runs Android apps. The scanned official
sheets stay worth having for the places that matter most, and they're the
only option on a plain reader.

**Decision.** Build for an Android e-ink reader first: the map app for
the whole region, official sheets as an add-on for chosen places.

---

## Entry 3, 2026-12-17: Looking inside the plant books

**Why.** The borrowed library is thin on foraging, and a research pass
found ten free plant and mushroom books to add. A book list says nothing
about whether the pictures survive a 16-grey screen. So each book got
eight sampled pages or images, viewed in grey.

**What held up**
- *An Illustrated Flora of the Pacific States*, volume 1 (1923): a line
  drawing beside nearly every species. Covers Washington, Oregon and
  California.
- *Field Guide to Forest Plants of Northern Idaho* (US Forest Service,
  2004): a full-page line drawing per species, with notes such as
  "Poisonous" or "Eaten raw or cooked".
- *The Wild Flowers of California* (1909), *Poisonous Plants of Central
  Idaho* (1997) and McIlvaine's mushroom book: line drawings.

**What didn't**
- *Food Plants of the North American Indians* (USDA, 1936) has no
  pictures at all. It's a list: species, part eaten, region, source.
  Useful to look things up, useless to identify anything.
- Atkinson's *Studies of American Fungi* and *Alpine Flora of the
  Canadian Rocky Mountains* are photographs, many on black backgrounds.
  Poor candidates for a grey screen.
- One Forest Service guide couldn't be checked. Its site refused the
  automated read, and we left the refusal alone.

**Still missing.** Nothing with line drawings and a clear license for
Baja, the desert Southwest, Alaska or British Columbia.

**The rule this produced.** A plant or mushroom book goes on the list
only after someone has looked at its pictures in grey.

---

## Entry 4, 2026-12-20: Published before it's finished

**Why now.** The lists are useful without the installer. Somebody else
may already own the reader, know the missing plant book, or have solved
the map problem. They can't help with a project they can't find.

**Recounted today, from the sources themselves**
- [SHTF](https://github.com/XyraSinclair/SHTF): 135 books (100 EPUB,
  35 PDF) in 11 categories, 590 MB.
- [Project NOMAD](https://github.com/Crosstalk-Solutions/project-nomad)'s
  archive catalog: 62 archives in 6 categories, 86 GB.
- Kiwix's Wikipedia listing: medical articles 1.0 GB, most-read articles
  3.2 GB, every article without pictures 49 GB.

**What exists**
- The checked source lists ([LIBRARY.md](LIBRARY.md)).
- The kit list ([KIT.md](KIT.md)), from listings and reviews.
- One map test that works on a laptop screen.

**What doesn't exist yet**
- The installer. No code fetches, converts or packs anything.
- Any test on a real e-ink screen. We don't have the reader in hand.
- The index that ties the shelves together.

**Next tests, in order, once the reader is in hand**
1. Battery: days in airplane mode with an hour of reading a day.
2. The map app on a grey screen: legible or not.
3. Browsing the map with no GPS.
4. Contour lines north of 60 degrees.
5. The test map sheet on real e-ink: contrast and panning.

---

## Entry 5, 2026-12-23: A new license, one guide copied in, a new reader

**The license is now Creative Commons.** Version 0.1.0 went out under
PolyForm Noncommercial 1.0.0. From this version the lists, documents and
scripts are under [CC BY-NC-SA 4.0](LICENSE): copy, change and share,
with credit, for non-commercial use, and share changes the same way.
Creative Commons is the license most people already know for documents.

**A mistake caught before release.** Briefly today the working
copy carried the open version of the license, the one that allows
selling. That was wrong for this project. The library builds in other
people's non-commercial work, and the notice has said "not for commercial
purposes" since the first release. Non-commercial stays.

**The first work copied into the repo.** Until today the repo held links
and never the works. Now it holds one:
[*Field Care of Harvested Big Game*](library/hunt/field-care-of-harvested-big-game/),
New Mexico State University's Circular 507. Its publisher's notice says
the contents "may be freely reproduced for educational purposes".
- The folder carries the publisher's PDF unchanged, a reading copy, the
  eight line drawings, and a page recording the source, the date and the
  rights line.
- The reading copy was compared with the publisher's page word for word
  by a program. The words match. One picture was left out, the author's
  portrait.
- The rule from here: a work is copied in only when its publisher's
  notice plainly allows it. Everything else stays a link.

**The reference reader changed before we bought one.**
- Read today in [The eBook Reader's report](https://blog.the-ebook-reader.com/2026/11/18/new-boox-palma-3-now-available-to-order-via-amazon/)
  of November 18: the black-and-white Boox Palma 2 has been out of stock
  for most of the year, and the Palma 3 is on sale at $339.
- The Palma 3 has the same battery size (3,950 mAh), 128 GB built in and
  a card slot for cards up to 2 TB. The report doesn't mention GPS or a
  water rating.
- So the kit list now names the Palma 3. It costs about $89 more than the
  Palma 2 did. We still haven't held either.

**Kit prices, read today on the sellers' and reviewers' own pages**
- Power bank, Nitecore NB10000 Gen 4: $83.95, 5.04 oz.
- Solar panel, BigBlue SolarPowa 28: $100 list, 26.1 oz as weighed by
  OutdoorGearLab.
- Memory card: not confirmed. The stores that list it refused the
  automated read, and we left the refusals alone. The range in
  [KIT.md](KIT.md) comes from search results.

**Still missing.** Plant identification with line drawings for Baja, the
desert Southwest, Alaska and British Columbia. The search is running.

---

## Entry 6, 2026-12-23: Plant books for Alaska and the Southwest

**The question.** Entry 3 ended with nothing for Baja, the desert
Southwest, Alaska or British Columbia. Is there anything with line
drawings and a clear rights line?

**What we did.** Searched the Internet Archive for government plant
guides, read the catalog record of each candidate, and looked at two
pages of each in grey.

**Found: five, all US Forest Service**
- Alaska: a 2001 identification guide for the Chugach National Forest,
  a 1977 guide to the plants of the hemlock and spruce forests, and a
  1929 pocket guide to Alaska trees.
- The Southwest: a 1950 guide to the trees of New Mexico and Arizona.
- The whole West: the 1937 *Range Plant Handbook*, 854 pages, with a
  full-page labeled drawing per plant.
- All five are line drawings and read cleanly in grey. Together they add
  about 112 MB. The rows are in [LIBRARY.md](LIBRARY.md#forage).

**Not found**
- Baja California: nothing. The old floras we found carry no figure
  captions in their text, so they look like lists without pictures. We
  didn't page through them.
- British Columbia: nothing with a license we could use. The Canadian
  government guides we found are marked as copyrighted.
- A book on what to eat in Alaska. The one everybody cites, from the
  University of Alaska's extension service, has no free copy we could
  find.

**Left off on purpose.** Volumes 2 to 4 of the Pacific States flora,
whose first volume is our best plant book. They were published in 1944,
1951 and 1960. We couldn't confirm their copyrights have lapsed, so they
stay off the list until someone can.

**Refused.** Two library sites and one copyright database turned away
the automated read. We left them alone.

**What this doesn't fix.** These five tell you what a plant is. They
don't tell you whether to eat it. The safety note in the library
stands.

---

## Entry 7, 2026-12-23: The flora goes in after all, and the knots we already had

**Reversed the same day.** Entry 6 left volumes 2 to 4 of the Pacific
States flora off the list. They go in. Their drawings are as good as
volume 1's: we looked at two pages of each in grey. The index links to
the libraries' scans and quotes each library's rights line, and it says
plainly what we haven't confirmed. They are links, not copies.

**Knots.** We went looking for a knot book with drawings and found three
already in the base set. They sit in the Survival category, and nothing
in our index said so. That's the lesson: a book nobody can find is the
same as a book we don't have.
- Now there is a Knots and rope shelf in [LIBRARY.md](LIBRARY.md#knots-and-rope)
  with five books: the three we had, plus two more from Project
  Gutenberg.
- All five show "Public domain in the USA" on their catalog pages. We
  looked at two pictures from each in grey. Three are line engravings
  and read cleanly. One is photographs of rope, still clear. One is
  engravings scanned on a grey page, fine but softer.
- The one to carry is Verrill's *Knots, Splices and Rope Work*.

---

## Entry 8, 2026-12-23: One front door

**The question.** Three apps do the reading. How do you get from the
home screen to "purify water" without hunting through all three?

**What we did.** Built a clickable mock of three answers and counted
presses in each, from the home screen to the page.

| Task | No new app | A small home screen of ours | One full app |
|---|---|---|---|
| Purify water | 5 | 3 | 2 |
| Apply a tourniquet | 5 | 3 | 2 |
| Home map | 3 | 2 | 1 |

**Decision: the small home screen.** It shows the subject tree and one
search box, and hands off to the app that does the reading. The full app
is fastest in the mock and would take months, rebuilding what three
projects already maintain. That breaks our third rule.

**What makes it possible.** Each app has to accept an "open this"
request from another app. Read today in each app's own manifest file:
- Kiwix accepts archive files and has a link type of its own for pages.
- Organic Maps accepts place links.
- KOReader accepts book and image files.

**What we don't know**
- The exact form of a link to one page inside a Kiwix archive.
- Whether the reference reader lets another app be its home screen.
  Reviews say people do it. We haven't.
- KOReader opens a book where you left it. We can't send it to a page.

**The fallback is built in.** The same index is also an archive Kiwix
opens by itself. If our home screen is missing or a hand-off fails, the
card still works, in more presses.

**No code yet.** The mock is a sketch on a laptop screen. The reader
tests come first.

---

## Entry 9, 2026-12-25: One command fills a card

**The question.** Can one command turn the catalog into a card, and does
it behave when a source says no?

**What we did.** Wired the pieces into a command line with three
commands: `check`, `size` and `build`. Then ran it once for real, on
Python 3.9.6, the version Apple's command line tools install on a Mac.
The run was trimmed to a
small pack: one small map (Tokelau), four Project
Gutenberg books and the one guide copied into this repo.

**The size report, before any download**
- Maps: 1 file, 406.5 KB.
- Hunt: 5 files, 9.0 MB.
- Total: 6 files, 9.4 MB, with 23.0 GB free on the target folder.

**First run, 2026-12-25**
- We answered yes at the question. It fetched 6 files, 9.4 MB, and
  skipped none.
- It took about two minutes. Most of that was one 3.6 MB book from
  Project Gutenberg's own mirror, which took about a minute. The build
  waits at least a second between requests to one host.
- The pack's files and listings sit on two hosts: `omaps.webfreak.org`
  and `gutenberg.pglaf.org`. We trimmed the pack so the run needed no
  other host.

**Second run**
- It fetched nothing. All 6 files were already there, and it finished in
  about two seconds. No file whose catalog size had drifted from the
  server's was in this pack, so the known open item (a drifted book is
  fetched again) did not show.

**What we read on the card, by eye**
- `START-HERE.txt` reads right. It names KOReader and Organic Maps, lists
  the Maps and Hunt shelves, and lists what the card is missing: four
  empty sections, the home-screen app and the index archive.
- `codex/index.json` reads right. Five books and the map, two levels
  deep, no link strings.
- `RIGHTS.md` had two things to fix, and both were fixed the same day.
  Its date column held the day the file was put on the card but was
  headed "Checked on", which claims something else. The header now reads
  "On card as of". And the map row said "not pinned", which is true but
  reads like a book's missing checksum. A line under the table now says
  what "not pinned" means.

**What this does not settle**
- No archive is in the catalog. The Kiwix download host's robots file
  closes it to automated readers, so a person downloads one by hand.
- 56 of the 135 collection books have no checksum yet, as of today.
  They still download, and the rights record marks them "not pinned".
- Nothing here ran on the reader. The card opens books, not pages, and
  there is no home screen yet.
- The Linux check is a workflow file. It has not run yet, because it
  runs on GitHub after a push.

**The license.** On 2026-12-25 the code moved to PolyForm Noncommercial
1.0.0, in `LICENSE-CODE`. The lists and documents stay under CC BY-NC-SA
4.0, in `LICENSE`.

## Entry 10, 2026-12-25: A review of the whole build

**The question.** A second reader went over every change since the
work on the build began. What did it find, and what changed?

**What it found.** Plan, fetch and the rights record each had their own
idea of when a file is already on the card, and they did not agree. A
web page saved under a map's name could count as a map. The rights
record only listed files in this run's plan, so a file an earlier run
left on the card had no row. A resume could join the start of one
version of a file to the end of another. A host that refused kept
being asked, file after file. The 135 rows from the SHTF collection point to its licence page,
but `--without look-up` could leave that page off the card. And
`--without maps` did nothing.

**What changed.**
- One test now decides whether a file is on the card, and plan, fetch
  and the rights record all use it. A file with a checksum must have
  the catalog's size, and fetch also checks the checksum. A file
  without one must hold something and start the way its type should.
- The rights record lists every file of the library on the card. A
  file an earlier run left there gets a row too, and the build counts
  it as kept. The header reads "On card as of".
- A resume asks for the rest of the same version. If the server names
  another version, the build starts the file again.
- A host that answers 429 is asked for nothing more in that run. So is
  a host that fails three items in a row.
- Each SHTF row now says it requires the licence page, so the page
  stays on the card whenever a row that needs it does. The build says
  so when it keeps it.
- The Forest Service's copy of the Northern Idaho plant guide moved to
  the linked list, because that host refused automated reads. The
  catalog now has 197 items.
- `--without maps` leaves the maps out. A bad places file gives one
  sentence that names the file and the entry by number. Ctrl-C still
  writes the rights record, the start page and the list.

**What we checked, and how.** The tests run against a small server on
this computer, never the real hosts. They pass on Python 3.9.6 and on
the newer Python here: 190 tests, with one skipped on 3.9.6. No build
ran against the real catalog for this entry.

**Added on 2026-12-26, before the release.** Three more things.

- One real run after the fixes: one small map from the map mirror onto
  an empty folder, on Python 3.9.6. It arrived at 416,279 bytes, the
  size the mirror's listing gave. A second run asked nothing and fetched
  nothing. No run has yet read archive.org or the collection's host
  through the builder.
- The rights record's opening lines now say only what was checked. A
  file marked "pinned" matches the catalog's checksum. A file marked
  "not pinned" was compared with nothing.
- The clickable sketch from entry 8 is in the repo, at
  `docs/mock/index.html`. It shows the three interfaces as they stood on
  2026-12-23.

**After the release, same day.** The repo's test run on GitHub failed on
its first try. GitHub's newest Ubuntu image offers no Python 3.9, so the
3.9 leg could not start. That leg now runs on Ubuntu 24.04, which still
has 3.9. Entry 9 had said this check had never run. Now it has.

**The sketch, same day.** The sketch in the repo now shows one
interface: the home-screen app we chose, as the design stands. It has
one search box, one kind of list, and the two screens for when a
hand-off fails or the card's list can't be read. Its shelves and titles
are the catalog's. The three-option version from entry 8 is in the
repo's history, at the tag `v0.3.2`.

Trying it on the real shelves changed two rules. Big shelves now come
first in a section, so Medical is on the first screen of Stay alive. A
section with one shelf opens straight to its titles, so the
field-dressing guide is two presses from Home and no longer three.

**Three rope books came twice.** The sketch's search showed it. The
catalog listed Verrill, Jutsum, and Dana and Pearl once from the
collection, under Survival, and once from Project Gutenberg, on the
Knots and rope shelf. We fetched all six files and compared them.

- Each pair is one Project Gutenberg book. The collection's files name
  the same book numbers: 13510, 30983 and 56585.
- Verrill and Jutsum match: the same text, 149 and 111 pictures in
  both.
- *The Use of Ropes and Tackle* does not match. Project Gutenberg's
  file on 2026-12-26 had no pictures at all. The collection's copy has
  58. Our list had said "58 pictures" beside a file that had none.
- Now each book is on the card once, on the Knots and rope shelf, from
  the collection's copy. Those three files carry checksums. The catalog
  has 194 items.
- Not yet checked: eleven other Project Gutenberg files in the catalog
  are under 400 KB. Some are plain text by nature. Some are school
  readers that ought to have pictures.

A test now fails when the sketch's titles and the catalog differ.

**Four more books lost their pictures, 2026-12-27.** We opened the
small Project Gutenberg files the last entry left unchecked, and five
more beside them.

- *The Art of Paper-Making*, *A Text-book of Paper-making*, *Concrete
  Construction for the Home and the Farm* and *Glass and Glass
  Manufacture* have no pictures in the file. Project Gutenberg's own
  pages for them hold 82, 90, 146 and 21.
- Our list had the first at 5.0 MB and the third at 10.5 MB, measured
  on 2026-12-17. The mirror made the four files again between 22 and 25
  December. Those two are 0.5 MB and 0.2 MB now. The older edition of each file is
  about as small, so there is no other file to point at.
- The catalog's sizes were read from the mirror on 2026-12-25, after
  the change. That is why the size check did not catch it.
- The Primer and McGuffey's Readers 1, 3, 4 and 6 are words only.
  Project Gutenberg keeps their pictured pages as a PDF inside a zip.
- Whole and as listed: *How to Stuff Birds and Animals* (18 pictures),
  *How to Make Electrical Machines* (40), and the text-only books
  (the Constitution, the Bill of Rights, *The Government Class Book*,
  *American Big Game in Its Haunts*, the Fifth Reader).

[LIBRARY.md](LIBRARY.md) now says which books come without pictures.
The lesson: a size read after a file changed proves nothing. Open the
file and count.

Open: the builder copies a file as its publisher made it. The pictured
form of these books is a web page with a folder of pictures. Fetching
that is a new kind of item, and nobody has decided to build it.

**The builder learns a book that is a page with pictures, same day.**
"Build with pictures."

- A catalog row may now list a book's page and every picture the page
  shows, each with its size and checksum. The builder fetches them into
  one folder: `books/<section>/<shelf>/pg55757/pg55757.html`, with the
  pictures beside it at the paths the page already uses.
- `tools/page_rows.py` makes such a row. It read the four pages and
  their 339 pictures once each, a second apart: 82, 90, 146 and 21, the
  same counts as the folders. 27 MB in all.
- The card's list names each book once. The rights record gives it one
  row, "and 82 pictures". If some pictures cannot be fetched the book
  still goes on the card, the build says how many are missing in one
  line, and a rerun fetches only those.
- No file is rewritten. That was the reason not to make our own e-book
  out of the page.
- The five McGuffey books needed no new code. Project Gutenberg keeps a
  pictured PDF of each as one file. Those rows now point at it and
  carry checksums. We rendered one Primer page in grey and looked: the
  engraving is clear.
- Not tested: these pages on the reader itself. Nobody has it in hand.

