# online bibliotheek — eigen catalogus

A self-owned, fast, searchable catalog of the Dutch online library
([onlinebibliotheek.nl](https://www.onlinebibliotheek.nl/)), built because the
official search is poor.

Pipeline: **enumerate** every title → **fetch + parse** each detail page →
**normalize** into SQLite (+FTS5) → **search** in a minimal web UI.

## Stack

- Python 3.11+, all in `src/obc/`
- `httpx` + `beautifulsoup4`/`lxml` for fetching/parsing, `tenacity` for retries
- **SQLite + FTS5** storage & search (single file, no server)
- **FastAPI + Jinja2** server-rendered UI

## Setup

This project uses **[uv](https://docs.astral.sh/uv/)** for package management
(`uv.lock` is committed).

```bash
uv sync          # creates .venv and installs deps + the project
cp .env.example .env   # optional: configure secrets (see below)
```

### Configuration (`.env`)

The `obc` CLI auto-loads a `.env` file (copy from `.env.example`). Keys:

- `NYT_API_KEY` — to enable the New York Times Best Sellers lists. Get a **free**
  key at <https://developer.nytimes.com>: sign in → "Apps" → create an app →
  enable the **Books API** → copy the key into `.env`. Without it the NYT list
  provider simply skips (no error). After setting it:
  `uv run obc lists update && uv run obc normalize`.
- `OBC_DATA` — optional root directory for **all** catalog data (records, HTML
  cache, side files, checkpoint, and the DB). Defaults to `./data`; point it at a
  mounted volume to keep everything on persistent storage with one setting.
- `OBC_DB` — optional path to the SQLite catalog file specifically. Defaults to
  `$OBC_DATA/catalog.db`; set it only if you want the DB somewhere other than the
  data root.
`.env` is gitignored; never commit your key.

Search Console is verified with a **DNS TXT record on the apex domain**, so the
app renders no verification tag — a domain property covers every host and path,
which a per-URL HTML tag does not.

## Usage

Run commands with `uv run` (no manual venv activation needed):

```bash
uv run obc scrape --full      # complete catalog enumeration + e-reader flags (resumable)
uv run obc normalize          # load data/raw/raw.db into data/catalog.db (~2 min)
uv run obc serve              # http://127.0.0.1:8000

# keep it fresh without re-downloading everything
uv run obc scrape --sync      # daily: new/changed titles (newest-by-license first)
uv run obc scrape --browse    # full listing walk for removals and cover signatures
uv run obc scrape --covers    # refresh expiring covers via detail pages, at most 1 req/s

# optional / periodic
uv run obc scrape --genres    # tag books with genres via subject facets (slow, ~1h)
uv run obc scrape --recent    # rank recently-added titles (for the 'Recent toegevoegd' sort)
uv run obc scrape --ereader   # refresh only the e-reader-available flag set
uv run obc scrape --details   # detail pages, for records still missing what only
                              # they carry: ISBN, genres, narrator, doelgroep,
                              # leeftijd, reeks, trefwoorden, e-reader flag, and
                              # the 'ook beschikbaar als' cross-links
uv run obc reparse            # re-derive records from the stored pages (no network)
uv run obc lists update       # refresh curated lists (Bestseller 60, NYT, prizes)
uv run obc similar            # rebuild only the "meer zoals dit" recommendations
uv run obc stats
uv run obc works --report     # audit the edition -> work grouping (see below)
```

`obc normalize` already precomputes the recommendations, so `obc similar` is only
for rebuilding them on their own (a different `-k` or `--lsa-dim`). Both need the
optional `recommend` extra — `uv sync --extra recommend` — and without it the
catalog is built exactly as usual, just with the "meer zoals dit" strip omitted.

`obc scrape --full` runs browse + ereader + genres + recent in one go. Cover images
are hotlinked straight from the library's CDN (`leibniz.zbkb.nl`); nothing is
cached locally. The search bar autocompletes titles, authors, publishers, genres,
languages and lists. Logs use loguru.

### Pages

| URL | What it is |
|---|---|
| `/` | search + faceted browse (grid or list, 12–96 per page) |
| `/boek/{titel}--{auteur}--{id}` | one title: editions, genres, curated lists, "meer zoals dit" |
| `/auteurs`, `/auteurs/{letter}` | A-Z author hub, sortable by surname or first name |
| `/auteur/{slug}` | everything by one author, with a Wikipedia blurb when there is one |
| `/reeks/{slug}` | one series, in reading order |
| `/genres`, `/genre/{slug}` | genre hub per audience (jeugd / volwassenen), and one genre |
| `/lijsten`, `/lijst/{slug}` | curated lists (Bestseller 60, NYT, prizes) |
| `/statistieken`, `/over` | catalog dashboard, and what this thing is |
| `/extensie`, `/extensie/privacy` | the browser extension that puts a borrowed e-book on an e-reader, and its privacy statement (the public URL the extension stores ask for) |
| `/suggesties`, `/facetten` | JSON for the autocomplete and the searchable facets |
| `/robots.txt`, `/sitemap.xml` | crawler-facing; the sitemap is an index over paginated children |
| `/healthz`, `/admin/refresh` | liveness probe, and the token-protected refresh trigger |

The URLs are Dutch, like everything else the site says. Query parameters are too:
`?zoek=`, `?formaat=`, `?taal=`, `?uitgever=`, `?auteur=`, `?lijst=`, `?jaar_van=`,
`?jaar_tot=`, `?sortering=`, `?weergave=`, `?pagina=`, `?per_pagina=`.

Author, series and genre pages are addressed by **slug** (`/auteur/lisbeth-imbo`),
and that slug is the *only* spelling that answers: a percent-encoded name, a stale
book slug or a capitalised letter is a 404, not a redirect, so no page is reachable
at a second address. Spelling variants that fold together share one page. The one
redirect the site keeps is the English→Dutch rename below. Unknown URLs get a real
404 page that suggests close matches from the catalog rather than a bare "not found".

The English paths (`/author`, `/authors`, `/series`, `/list`, `/lists`, `/about`,
`/stats`, `/suggest`, `/facet`) 301 to their Dutch names — ~11.3k of them were
indexed, so they move over rather than being dropped. `_RENAMED` in `web/app.py`
is that whole layer and is deletable in one commit once Search has caught up.
`/book/{ppn}`, the old per-edition URL space, is gone outright.

Add dependencies with `uv add <pkg>`; run tests with `uv run pytest`. Run
`obc normalize` after any scrape to refresh what the UI serves. Set `OBC_DB` to
point at a different DB.

### Data cleanup & curated lists

- **Publishers** are canonicalised at normalize time: spellings differing only in
  case/brackets/spacing collapse to the most-common variant. For imprints that
  share no words (e.g. *Prometheus* / *Bert Bakker*, or the many *Das Mag* forms)
  there's a curated alias list — `textnorm.PUBLISHER_ALIASES` — extend it as needed.
- **Authors** are split on `|` / `;` into individual people (`authors` /
  `book_authors` tables), so a co-author like *Ron Schröder* is searchable on their
  own. The joined string is still shown for display.
- **Curated lists** (`lists` / `list_items` / `book_lists`): pluggable *providers*
  under `src/obc/lists/` each return one or more lists → `data/raw/lists/{slug}.json`;
  `obc normalize` matches items to catalog PPNs (by ISBN, else title + author surname).
  Providers: **debestseller60.nl** (weekly Bestseller 60 + genre toplists Fictie,
  Non-fictie, Jeugd, Spannend, Koken) and the **New York Times** Best Sellers (all
  current lists via the official Books API — set a free `NYT_API_KEY` from
  developer.nytimes.com; without it the NYT provider just skips). The full list (incl. titles
  *not* in the library) is kept in `list_items`; matched ones go to `book_lists`.
  UI: a `/lijsten` overview, a `/lijst/{slug}` page showing every title in rank order
  (unavailable ones greyed out), a "Lijsten" filter, a cover ribbon, and detail badges.
  - **Add an automated list**: write a `fetch_all()` provider and append it to
    `lists/__init__.py:PROVIDERS`.
  - **Add a one-off / manual list** (e.g. a prize shortlist, or anything that can't be
    scraped): drop a JSON file in `data/raw/lists/` shaped like
    `{"slug","name","url","description","items":[{"position","title","author","isbn","cover_url"}]}`
    and run `obc normalize`. `obc lists update` only rewrites provider slugs, so manual
    files are preserved.
  - Note: bol.com's "Boeken Top 10" page is marketing banner *images* + category links
    (no structured ranking) and is bot-protected, so it isn't auto-scrapeable; use the
    manual-list route if you want a bol-derived list.

### Enumeration & refresh (how completeness is achieved)

The result pager *displays* only 50 pages but deep page URLs work to a hard
**10,000-result cap per query**. `--full` enumerates per **`type × taal`** (both
exhaustive — every title has a format and a language); foreign-language cells fit
under the cap and paginate fully, while Dutch (the only >10k language) is split by
**year** (Dutch is ~98% year-filled) with a maker-sort window to mop up the rest.
`leesvorm=ereader` is captured as the e-reader-availability flag.

Refresh: the catalog sorts by `licentie_datum`, so new/relicensed titles appear
first. `--sync` pages newest-first and stops after a long run of already-known
unchanged titles (usually a few pages). The site serves about 50 pages of that list
(1,000 titles) since December 2026 and answers 404 after them, which `--sync` and
`--recent` read as its end. A sync can't see removals; a completed
`--full` stamps `removed_at` on titles no longer present (the UI hides them).
That check is skipped when the run resumed from an interrupted one or was
narrowed with `--formats`, because neither has seen the whole catalog — and
"absent from a partial scan" is not evidence that a title is gone.

Cover signatures from `leibniz.zbkb.nl` expire 56–66 days after the timestamp
in `dts`, after which the image requests return HTTP 410. A complete
`--browse` walk can refresh all signatures and detect removals. The library
has refused our listing requests since November 9, 2026. A scrape stops with
a nonzero exit status on HTTP 403 or 429. A 429 with a numeric `Retry-After`
of at most 120 seconds can be retried within the normal attempt limit.

`--covers` uses the project's existing User-Agent to refresh signatures from
detail pages at up to one request per second. It prioritizes live titles with
missing signatures or signatures over 45 days old, in publication-year order
with the newest first. If fewer titles are urgent, it fills a daily target of
one forty-second of the live catalog, rounded up, with the oldest signatures
over 14 days old. The pass keeps only newer signatures and waits three days
before revisiting a title that yielded no newer cover. `--limit` can reduce
the number of titles selected for one run.

The pass also hides titles that left the library. A title gets `removed_at` when its
detail page was missing three times in a row over at least six days, while the site did
serve a sample of titles with a recent cover. More than 5% of the catalog at once is
refused (`OBC_REMOVAL_MAX_FRAC`). A title comes back when a listing shows it again.

| Variable | Default | Purpose |
|---|---|---|
| `OBC_COVERS` | Off | Set to `1` to run `--covers` during refreshes on seeded volumes |
| `OBC_COVER_BUDGET` | `20000` | Maximum titles selected by `--covers` per run |
| `OBC_WALK_EVERY_DAYS` | `14` | Days between complete listing walks |
| `OBC_LISTING_INTERVAL_S` | `10` | Seconds between two listing pages; faster is refused with a 429 |

## How it works

- **Enumeration** (`scrape.py --browse`): the catalog is walked via the faceted
  browse pages `zoekresultaten.catalogus[.N].html?type=…&jaar=…`. Each result
  `<li>` already carries rich metadata, so one request covers ~20 books
  (`listing.parse_listing`). The site **caps the pager at 50 pages (~1000
  results)**, so we partition by `type` (E-book / Digitaal_luisterboek) × `jaar`
  (original publication year) and, whenever a partition is still capped,
  recursively split it by `taal` → `nbcHoofdCategorie` → `doelgroep` → subject
  code until every piece fits. Records are de-duplicated by PPN and the run is
  resumable per `(format, year)` via `data/checkpoint.json`.
- **Listing vs detail metadata**: listing rows give title, author, summary,
  language, year, publisher, format, pages/duration, size, cover. `--details`
  then fetches **detail pages** (`/catalogus/isbn/{isbn}/{slug}.html`,
  `detail.parse_detail`) to add ISBN, the full subject/genre list, narrator,
  audience (doelgroep), age band, series, keywords and the "ook beschikbaar als"
  cross-links. `client.Client` fetches politely (descriptive UA, configurable
  rate, backoff, on-disk HTML cache in `data/raw/html/`).
- **One raw store, two kinds of thing in it** (`raw.py`): `data/raw/raw.db` holds
  one row per title (keyed by PPN, or by ISBN for titles first seen since December
  2026, when the library stopped showing PPNs) with the detail page **as the library served it** (gzipped) and
  the parsed record derived from it. Keeping only the parse means a change to the
  *parser* forces a re-scrape — which is what happened when the parser learned to
  keep the "ook beschikbaar als" hrefs it had been discarding, and recovering them
  cost three hours of re-fetching 17,916 pages that had already said so once. With
  the page kept that is `obc reparse`: local, no network. A *model* change never
  needed the network anyway — `obc normalize` rebuilds the catalog from the store.
  It replaced a file per PPN, where 259 MB on disk held 111 MB of data (1.6 KB
  records in 4 KB blocks) and the volume's inode table had run out once already.
- **Storage** (`db.py`): two grains, because the library has two. `editions` holds
  one row per PPN — the faithful per-item mirror, and what you actually borrow.
  `works` holds one row per *book*: an e-book and its audiobook are two editions of
  one work, and the work owns everything a reader searches, filters, sorts or links
  to (`genres`/`work_genres`, `work_authors`, `work_lists`, and an FTS5 table over
  the *pooled* text of its editions, so a summary carried only by the audiobook
  still finds the book). Which PPNs are one book is decided by `work.py` — the
  library's own "ook beschikbaar als" cross-links first, then a conservative
  title + surname + language key, then `data/raw/work_overrides.json` — and audited
  with `obc works --report`. Each book has exactly **one URL**,
  `/boek/{titel}--{auteur}--{work_id}`; the old `/book/{ppn}` space is retired.
  The DB is written by **full rebuild**, never per-row: `normalize` streams the
  records into a temporary DB and atomically swaps it over the live file, so
  readers keep seeing the old catalog until the swap.
- **Recommendations** (`similar.py`): "meer zoals dit" is content-based — an LSA
  (TF-IDF + truncated SVD) over each work's text, with the nearest neighbours
  stored in `work_similar`. Built inside `normalize`, into the temp DB, so the
  swap publishes a catalog and its recommendations together.
- **UI** (`web/app.py` + `web/queries.py`): FTS5 `bm25` ranking weighted toward
  title/author, plus facet filters (format, language, genre, year) and sorting.
  `?formaat=` means "available as", so it counts books rather than files — which is
  what makes the `/e-books` and `/luisterboeken` landing pages honest. Routes stay
  thin: every SQL statement lives in `queries.py`. Pages: the search/browse home,
  `/boek/…`, `/e-books`, `/luisterboeken`, `/genres` + `/genre/{slug}`, `/auteurs`
  + `/auteur/{slug}`, `/reeks/{slug}`, `/lijsten` + `/lijst/{slug}`,
  `/statistieken`, `/over`.
- **E-reader extension** (`templates/book.html`): the book page serves *contract 2*
  for the "Online Bibliotheek Catalogus" browser extension — `data-ereader-contract="2"`
  on `<body>`, and around each borrowable e-book edition a container with its own
  `data-ppn`, `data-ebook="1"` (an e-reader can read it) or `"0"` (app only), and an
  `.ereader-slot` under its borrow button holding a quiet invitation to install the
  extension. The extension marks `<html>` with `data-ereader-extension`, which hides
  the invitation so it can fill the slot with its own button. The attributes and the
  slot are a public API of the page: the extension breaks silently without them. The
  agreement itself is `CATALOGUS-CONTRACT.md` in the extension's repository
  (`h11t-labs/online-bibliotheek-catalogus-extension`).
- **No derived state in the web process** (`web/indexes.py`): everything derivable
  from the catalog is derived in the rebuild — facet counts, author sort keys, the
  series map, the genre taxonomy — so the read path does indexed lookups only.
  What is left in `indexes.py` is the connection and the A-Z letter bucketing,
  which is shaping rather than counting.
- **SEO** (`web/seo.py`): canonical slug URLs with 301s from the older ones, a
  paginated sitemap (`/sitemap.xml` → static / browse / book children), schema.org
  `Book` (one per work, a `workExample` per edition) + `BreadcrumbList` + `WebSite`
  markup, `HEAD` on every route, and public `Cache-Control` on the pages that only
  change on a rebuild. Filtered search URLs are `noindex` and robots-disallowed —
  that URL space is effectively infinite.

### Notes & limits

- `jaar` filters by **original** publication year, not the edition year shown in
  listings — good for coverage (classic reprints are included), and dedup keeps
  it clean. Records with no original-year value (rare) won't be reached by year
  partitioning; widen `--year-from` for old classics (content starts ~1850).
- The full run is large (tens of thousands of titles at ~20/page). Keep the rate
  modest; the HTML cache + per-(format,year) checkpoint make it safe to stop and
  resume.

### Alternative: detail-only from a URL list

`obc scrape --from-file urls.txt` fetches + parses individual detail pages from a
list of catalog URLs / `ppn,slug` lines / a JSON array — handy for spot updates.

## Etiquette / legal

Personal-use harvesting of factual catalog metadata. `robots.txt` blocks named
bots and disallows `/*.do`; `/catalogus/` is allowed for normal browsers. Keep it
polite: low request rate, your own session, cache responses, no parallel
hammering. No login/borrow actions are automated.

## Layout

The modules layer by domain — *acquire* (`client`/`listing`/`detail`/`scrape`) →
*build* (`work`/`textnorm`/`normalize`/`db`/`similar`) → *read* (`web/queries`) →
*present* (`web/app` + templates) — and each layer only depends on the ones to its
left.

```
src/obc/
  client.py       polite fetcher + get_listing_html() + fetch_detail()
  listing.py      results-page HTML -> record dicts + pager size
  detail.py       detail-page HTML -> record dict (enrichment)
  scrape.py       browse/details -> data/raw/raw.db (resumable)
  raw.py          the raw store: parsed record + the page it came from
  work.py         which PPNs are one book (+ `obc works --report`)
  normalize.py    raw records -> SQLite (temp build + atomic swap)
  db.py           schema + the whole build: works, FTS5, every derived table
  similar.py      "meer zoals dit": LSA neighbours -> work_similar
  textnorm.py     folding, slugs, surname keys, publisher/author canonicalisation
  htmlutil.py     shared BeautifulSoup helpers
  config.py       data paths + user agent      log.py  loguru setup
  lists/          curated-list providers (bestseller60, nyt, wikiprize)
  web/app.py      page routes + presentation (+ templates/, static/)
  web/queries.py  every read-only SQL statement the UI runs
  web/indexes.py  the connection, and the A-Z author bucketing
  web/seo.py      canonical URLs, breadcrumbs, robots.txt, sitemaps
  web/bio.py      best-effort Wikipedia author blurb
  web/scheduler.py  the refresh POST /admin/refresh kicks off
  cli.py          `obc` entry point
tests/fixtures/   sample detail pages for parser tests
tests/sampledata.py  the hermetic catalog every db/queries/web test builds on
```
