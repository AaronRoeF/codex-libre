# How each source treats automated readers

Codex Libre fetches files from a few public hosts. Before the catalog
named any address on a host, we read that host's own rule for automated
readers. This page records what each host said and what the build does
about it.

Read on 2026-12-25. Every request made for this page named itself
`codex-libre/0.3.0`, never a browser. Requests went one at a time, at
least one second apart. No login and no token was used.

If a host's rule changes, change this page and the catalog together.

## What the build does with a refusal

A refusal is an answer. A 401, 403 or 429 reply, a robot wall or a
sign-in page means the build stops asking that host for that item. It
lists the item as skipped and moves on. It never retries around the
refusal, never changes its name, and never tries another route to the
same file.

A 429 reply means the host asked the build to slow down. The build then
asks that host for nothing more in that run. It does the same when three
items in a row from one host end in a refusal, a server error or no
answer. Its other items are listed as skipped. Run the build again later.

## The hosts

| Host | Page read | What it says | What the build does |
|---|---|---|---|
| gutenberg.pglaf.org (Project Gutenberg's own mirror) | `www.gutenberg.org/policy/robot_access.html`, `www.gutenberg.org/help/mirroring.html`, `www.gutenberg.org/MIRRORS.ALL`, `gutenberg.pglaf.org/robots.txt` | The main site "is intended for human users only". Automated tools get blocked, with two exceptions: the harvest page, and mirrors. The mirror list names gutenberg.pglaf.org as Project Gutenberg's own "high-speed mirror" that "includes cache/generated files (epub, mobi, etc.)". The mirror has no robots file (the answer was 404). | Every Project Gutenberg book is fetched from gutenberg.pglaf.org, never from www.gutenberg.org. The e-book files it builds are rebuilt monthly, so a row that takes one is `unpinned`. Nine rows take files from the book's own folder instead: four take a page with its pictures, and five take a PDF. Those files are not rebuilt (on 2026-12-27 one page was last changed in 2024 and one PDF in 2010, while the built e-book of that first book was five days old), so each carries a checksum. If Project Gutenberg corrects such a book, its checksum stops matching, and the build skips the file and says so. |
| archive.org (Internet Archive) | `archive.org/robots.txt`, `archive.org/developers/bots.html` | The robots file blocks only `/control/` and `/report/`. The developer page says: "All automated requests to archive.org must include a descriptive User-Agent header that identifies: The tool or bot name; Version number; For AI agents: the model being used". It also asks for delays between bulk requests and for tools to honor a 429 answer. | Files come from `archive.org/download/...`. The server answers with a redirect to one of its own storage hosts, which end in `archive.org`. The build follows that redirect. Each file is pinned by checksum. The 23 checksum reads, and the file-list reads before them, went out as `codex-libre/0.3.0` with no model name. The project owner decides whether to add one. |
| raw.githubusercontent.com and api.github.com (GitHub) | `raw.githubusercontent.com/robots.txt`, `api.github.com/robots.txt`, GitHub's page on REST rate limits | Neither host has a robots file. Public data may be read without a login. Requests must carry a client name. The limit without a login is 60 requests an hour for the application programming interface (API). | The build never calls the API. The maintainer tool `tools/shelf_rows.py` calls it once per collection commit, to read the file list. A saved file list can be passed with `--tree`, which needs no request. Book files come from `raw.githubusercontent.com` at one pinned commit. |
| download.kiwix.org | `download.kiwix.org/robots.txt` | The robots file is `User-agent: *` and `Disallow: /` (read 2026-12-25). The whole host is closed to automated readers. | No archive is in the catalog and none is fetched. We opened no listing and no file there. An archive returns to the catalog only after its rights line is read on the publisher's own page and the project owner settles the robots question. The `kiwix_listing` key stays in `sources.json` for that day. See "Kiwix" below. |
| omaps.webfreak.org (a mirror of Organic Maps files) | `omaps.webfreak.org/robots.txt`, `omaps.webfreak.org/`, `omaps.webfreak.org/maps/README.txt` | No robots file (404). The home page calls it a "freely available mirror for the latest CDN data files for Organic Maps". The Organic Maps project's own README lists this mirror as a place to download maps by hand. | `sources.json` holds the parent address of the map folders. The build reads the newest dated folder under it. Map files are never saved while the catalog is written, only listed. |
| www.fs.usda.gov (United States Forest Service) | `www.fs.usda.gov/robots.txt` | The request was blocked: HTTP 403, "The request is blocked." | Refused. The one book hosted there is a link in `linked-only.json`, not a catalog row, so the build never fetches it. A person can open it in a browser. |

Two hosts appear in `LIBRARY.md` as pages to read, not as files the build
fetches: `www.gutenberg.org` (book pages) and `pubs.nmsu.edu` (the
publisher of the New Mexico guide, which is copied into this repository).
We did not read either with a program.

## Refusals met while writing the catalog

- **www.fs.usda.gov**, 2026-12-25: `robots.txt` returned 403, "The
  request is blocked." We stopped there. We did not try the book's address
  or any other copy of it. *Field Guide to Forest Plants of Northern
  Idaho* is a link in `linked-only.json`, with the address `LIBRARY.md`
  lists. The build does not fetch it.
- **download.kiwix.org**, 2026-12-25: `robots.txt` says `Disallow: /` for
  every automated reader. We stopped there.
- **raw.githubusercontent.com**, 2026-12-25: for most of the day the host
  answered 503 ("Backend.max_conn reached") to book files, though it served
  small files now and then. That is the server being busy, not a refusal.
  The maintainer tool waits and retries a 5xx answer, with longer waits each
  time, and it never retries a 4xx. After several hours, as of 2026-12-25, 79 of the
  135 books and the licence page had a checksum. The other 56 books are `unpinned`
  with the reason "not yet pinned". Run `tools/shelf_rows.py` again to pin
  them. It resumes where it stopped.

## Kiwix

No archive ships in the catalog. `LIBRARY.md` lists the Kiwix project and
its download listing as links, and `linked-only.json` records them with
the reason. A person gets an archive by hand.

Open questions: does Kiwix publish a checksum beside each archive, and
under what name? We could not open the listing to see. Whether a person's
opt-in fetch from this host is proper is for the project owner to settle.

## The Organic Maps listing

The mirror keeps dated folders and drops the old ones. On 2026-12-25 it
held three: `261220`, `261221` and `261222`. We read the listing in
`261222` that day. The folder named in the earlier read, `261216`, was
already gone.

`maps_listing` in `sources.json` is therefore the parent address,
`https://omaps.webfreak.org/maps/`. The build reads the parent and takes
the newest dated folder.

Thirteen map names hold a space, for example `US_California_San Diego`
and `Canada_British Columbia_Far_North`. The loader allows words joined
by one space. The build must percent-quote the name in the address (a
space becomes `%20`). All 48 map names are in
`regions/west-coast-north-america.json`.

## The shelf collection (SHTF)

The 135 books of the SHTF collection come from one commit of
`XyraSinclair/SHTF`, the head of its `main` branch on 2026-12-25:

`7220185da055400fc16524e043b989032b9cc1d3`

The rows are in `catalog/items/shtf.json`, written by
`tools/shelf_rows.py`. Each pinned row carries a SHA-256 checksum (Secure
Hash Algorithm, 256 bits) taken from the file at that commit. The
collection's own licence page, `CONTENT-LICENSES.md`, is one more row,
saved on the card as `SHTF-CONTENT-LICENSES.txt`.

As of 2026-12-25 the licence page and 79 books are pinned. The other 56
books say "not yet pinned". To pin them, a maintainer runs this from the
`codex-libre` folder on a later day:

```
python3 tools/shelf_rows.py --repo XyraSinclair/SHTF \
  --ref 7220185da055400fc16524e043b989032b9cc1d3 \
  --prefix kindle-ready/ --checked 2026-12-25 \
  --out catalog/items/shtf.json
```

The tool keeps every row that already has a checksum, reads only the rest,
and rewrites the file whole after each read. If the host refuses or keeps
failing, it stops and leaves a valid file. Run the same command again.
