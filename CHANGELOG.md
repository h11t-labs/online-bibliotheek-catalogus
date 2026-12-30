# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.9](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.8...v3.0.9) (2026-12-30)


### Bug Fixes

* **scrape:** hide titles whose page is gone from the library ([#69](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/69)) ([4e6b8cc](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/4e6b8ccd670b7754df82814f9a1ee216a9793f1a))

## [3.0.8](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.7...v3.0.8) (2026-12-29)


### Bug Fixes

* **scrape:** read a 404 after the last page as the end of the newest list ([#67](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/67)) ([d137b52](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/d137b52fa7b9ba315da8fda5adc23de4717fddd0))

## [3.0.7](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.6...v3.0.7) (2026-12-25)


### Bug Fixes

* **scrape:** read listings that link by ISBN ([#65](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/65)) ([c7bb7c9](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/c7bb7c93fe8acd1bc28ab39e06a94721d99ff864))

## [3.0.6](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.5...v3.0.6) (2026-12-22)


### Bug Fixes

* **covers:** re-sign covers from detail pages and hide expired ones ([#63](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/63)) ([7cd2b13](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/7cd2b13244f72538efea4feac0b726c497c9c346))

## [3.0.5](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.4...v3.0.5) (2026-12-21)


### Miscellaneous Chores

* **deps:** upgrade all dependencies, Python 3.15 and uv 0.14 ([#61](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/61)) ([c9ec291](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/c9ec2919f6e24f2f1c3b117dc1308ee356e910c0))

## [3.0.4](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.3...v3.0.4) (2026-10-17)


### Performance Improvements

* **covers:** let the browser pick the cover size and load the first row first ([#57](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/57)) ([e36d345](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/e36d345dfd83b9fb7150a330e5b0e7bf8b602840))

## [3.0.3](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.2...v3.0.3) (2026-10-17)


### Bug Fixes

* **covers:** re-sign cover URLs before leibniz expires them ([#54](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/54)) ([e29e6df](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/e29e6dfd9ff42773482077d494fba156801122ab))
* **scrape:** the page past the last one is not a blocked page ([#52](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/52)) ([3cde01e](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/3cde01e5b0c61ba3e4d0465997a8123c5a6a5149))

## [3.0.2](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.1...v3.0.2) (2026-08-09)


### Bug Fixes

* **scrape:** expire stale resume state and wait out a concurrent writer ([#50](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/50)) ([5c65dae](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/5c65dae0ada51c65e08ee86864552826c023fcec))

## [3.0.1](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v3.0.0...v3.0.1) (2026-08-09)


### Bug Fixes

* close the removal-pipeline data-loss paths, plus review fixes across the board ([#48](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/48)) ([4bf892a](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/4bf892a850c3a06760eef254de2ed5368d748788))

## [3.0.0](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v2.0.2...v3.0.0) (2026-08-08)


### ⚠ BREAKING CHANGES

* **web:** Dutch URLs, and one redirect layer instead of six ([#46](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/46))

### Features

* **web:** Dutch URLs, and one redirect layer instead of six ([#46](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/46)) ([306a3c8](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/306a3c87ec173f875ef3c018a7475a0185c7eb89))


### Bug Fixes

* **scrape:** enumerate the years before 1900 ([#45](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/45)) ([5392df7](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/5392df7d37e343ece0dbf059f4124faaa5756b57))

## [2.0.2](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v2.0.1...v2.0.2) (2026-07-30)


### Performance Improvements

* **web:** pages that cost what they show ([#43](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/43)) ([cb378f0](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/cb378f03fe4e8ee2a227dbcb6a803879fbfe571c))

## [2.0.1](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v2.0.0...v2.0.1) (2026-07-29)


### Bug Fixes

* **scrape:** read records without dragging their pages off disk ([#39](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/39)) ([527f4c2](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/527f4c24919ca3ee6ed701d53cda77a79f61cd6e))


### Performance Improvements

* **db:** index the format flags the site filters on most ([#42](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/42)) ([5c65898](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/5c658988a4f7ee7442c12a4b8e5472db68a4a15b))
* **web:** the author hub orders on the keys the build already stamped ([#41](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/41)) ([49ff4ac](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/49ff4ac418f5bef008f63effb77186f872db1d28))

## [2.0.0](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.2.0...v2.0.0) (2026-07-29)


### ⚠ BREAKING CHANGES

* **scrape:** one raw store, and the pages that make a parser change free ([#38](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/38))
* **scrape:** one detail pass, and --full sees removals itself ([#37](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/37))
* **catalog:** `books` becomes `editions` and a derived `works` table above it; `book_genres`/`book_authors`/`book_lists`/`books_fts` hang off the work. No migration to write — normalize rebuilds into a temp DB and swaps it in.

### Features

* **catalog:** model works with editions (e-book + luisterboek = one book) ([#34](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/34)) ([c5938d8](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/c5938d89daf497335acde5c648773ffc44ecf71a))
* **scrape:** one raw store, and the pages that make a parser change free ([#38](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/38)) ([8f11752](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/8f1175246fe352a2a38f7f1bed2f7fd523524e95))


### Code Refactoring

* **scrape:** one detail pass, and --full sees removals itself ([#37](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/37)) ([03a8196](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/03a81965c08a53e83349d26ac927647b1322e42c))

## [1.2.0](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.1.2...v1.2.0) (2026-07-26)


### Features

* **seo:** an /authors hub, author+series pages in a sitemap, consistent URLs ([#26](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/26)) ([d15735f](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/d15735f22673f967d17d63827d335f4d926e0859))
* **seo:** claim the site name, add structured data, rework the author page ([#24](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/24)) ([9829c01](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/9829c014d1079cd0b66578afc3dc1e1503601f5f))
* **seo:** genre landing pages, an audience-aware hub, and a taxonomy that reads ([#27](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/27)) ([70d5ac3](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/70d5ac325e79b613971daea488b4d2ffae7303f3))
* **web:** a real 404 page that helps you find the book anyway ([#31](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/31)) ([a0805ac](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/a0805ac6f05883d0fd1426b2ccec23301d9cf036))


### Bug Fixes

* **seo:** answer HEAD, 301 the host aliases, and let Bing finish a crawl ([#25](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/25)) ([d0b8504](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/d0b850451f0b0b55763a0d3c42a0e2145afa3086))


### Performance Improvements

* **db:** index browse sorts and collect query statistics ([#29](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/29)) ([9248453](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/9248453ca787873f3d526b7e470dfb9387cb0937))

## [1.1.2](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.1.1...v1.1.2) (2026-07-19)


### Bug Fixes

* **refresh:** stream progress logs live (unbuffered + normalize heartbeat) ([#22](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/22)) ([fa871ed](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/fa871ede6f35e47601ed4f3fe7cf8dad0b14264d))
* **web:** open read-only connections with check_same_thread=False ([#21](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/21)) ([eb58dc9](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/eb58dc92560e3b4c76e07b364a111bda85f666e3))

## [1.1.1](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.1.0...v1.1.1) (2026-07-18)


### Bug Fixes

* **deploy:** put swap_size_mb at fly.toml top level so it actually applies ([#19](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/19)) ([d1889cd](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/d1889cdedc1bef2843106a6195528017881286ba))

## [1.1.0](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.0.4...v1.1.0) (2026-07-16)


### Features

* **web:** similar-book recommendations, merged editions and a list view ([#17](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/17)) ([dd17add](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/dd17addb67cf2fa11074977c551f452920915dd6))

## [1.0.4](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.0.3...v1.0.4) (2026-07-15)


### Bug Fixes

* **deploy:** don't wrap the runtime in `uv run` (boot needs no network) ([#15](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/15)) ([883577e](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/883577ea1b487f6a84ba337000d4b2ecdae04218))

## [1.0.3](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.0.2...v1.0.3) (2026-07-15)


### Bug Fixes

* **deploy:** listen on IPv6 too so the daily refresh cron reaches the app ([#13](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/13)) ([e60e3c5](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/e60e3c5e3bddabb0df1f487e6fad34656368cb78))

## [1.0.2](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.0.1...v1.0.2) (2026-07-13)


### Bug Fixes

* **deploy:** target web process group for cron refresh ([#11](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/11)) ([cb11130](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/cb1113033bcbd9e9f201e9ebf0a88171f24bce01))

## [1.0.1](https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v1.0.0...v1.0.1) (2026-07-05)


### Documentation

* **deploy:** finish release-please migration in DEPLOY.md ([#3](https://github.com/h11t-labs/online-bibliotheek-catalogus/issues/3)) ([e568a2e](https://github.com/h11t-labs/online-bibliotheek-catalogus/commit/e568a2e2b9355129f5f70ee4e84b6fd045385533))

## [1.0.0] - 2026-07-05

### Changed
- First stable release. Versioning and the changelog are now maintained
  automatically by [release-please](https://github.com/googleapis/release-please)
  from Conventional Commit messages on `main`; releases are cut by merging the
  bot's "release" pull request. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## [0.3.29] - 2026-07-05

### Fixed
- The **"voor e-reader"** statistic (and the e-reader filter) no longer collapse to
  zero when the `ereader.json` side-file is missing at rebuild time. `normalize`
  now resolves the flag as **per-title detail-page flag → side-file → the value
  already in the live DB**, so a missing side-file preserves the facet instead of
  blanking every e-book.

### Changed
- The e-reader flag and genres now ride the incremental refresh: new e-books pick
  them up from their detail page during the weekly `--enrich` pass, so those facets
  stay fresh via the delta without a full re-enumeration. The incremental refresh
  also re-ranks recency (`scrape --recent`), which only `scrape --full` did before.

## [0.3.28] - 2026-07-04

### Security
- Every response now sends `X-Content-Type-Options: nosniff`, a
  `Referrer-Policy`, and a `Content-Security-Policy` (allowing the inline
  template scripts/styles, GoatCounter, and hotlinked cover images).

### Fixed
- Search relevance ranking now weights the right columns. The bm25 weight list was
  missing the leading (UNINDEXED `ppn`) column, so the big title weight landed on
  `ppn` and subjects/summary matches were weighted equally. Title and author hits
  now rank correctly above subjects, and subjects above summary.
- Harvest checkpoint no longer leaks between runs: after a completed full harvest,
  `scrape --reconcile` used to enumerate nothing and mark **every** title removed
  (wiping the catalog on the next normalize), and `scrape --ereader` (or the
  ereader pass of a re-run `--full`) wrote an empty set that cleared the e-reader
  flag on every e-book. Reconcile now clears the resume state and the ereader pass
  re-enumerates its own namespace; a single interrupted run still resumes.
- The site footer is reachable again while browsing. Infinite scroll used to keep
  auto-loading the next page as you neared the bottom, so the footer was pushed out
  of reach; it now auto-loads a few pages, then pauses with a **"Meer laden"** button.
  (This also fixes a latent bug that left the numbered pager visible under the button.)

### Added
- `OBC_DATA` environment variable: one root directory for **all** catalog data
  (records, HTML cache, side files, checkpoint, and the DB). Defaults to `./data`,
  so behaviour is unchanged unless set — point it at a mounted volume to relocate
  everything with a single variable. `OBC_DB` still overrides the DB path alone.
- Search is now a **full-screen overlay** with larger, easier-to-scan autocomplete
  results (covers, format badges, grouped titles/authors/genres/publishers/lists).
  Open it from the header search box, the mobile search icon, or the **`/`** key;
  navigate with the arrow keys and close with `Esc`. A `<noscript>` form keeps
  search working without JavaScript.

### Changed
- The site is now called **Online Bibliotheek Catalogus** — the header wordmark and
  every page's browser/SEO title use the full name (body copy still refers to the
  real "online Bibliotheek" it links out to).
- The header search box is always visible (including on mobile) and centered on the
  page, since search is the app's primary action.
- Reworded the homepage hero to "Ontdek alle e-books & luisterboeken uit de catalogus
  van de online Bibliotheek".

## [0.3.27] - 2026-07-01

### Added
- Search-bar autocomplete now matches **all indexed fields** (subjects/keywords/summary/
  author), not just the title — a term that only appears in "Trefwoorden" used to show
  nothing in the live dropdown even though the full search page already found it.
- Autocomplete title suggestions show a small **e-book/luisterboek badge** on the cover
  thumbnail, so the edition is clear before you click through.

### Changed
- Statistics page's genre bars now show the hierarchy too — a sub-genre reads
  "Parent › Kind" (e.g. "Literatuur & Romans › Vertaald"), matching the book page.

### Fixed
- Book pages no longer show a top-level genre as its own chip when a more specific
  "parent › child" chip for it is already shown (e.g. a standalone "Literatuur & Romans"
  chip disappears once "Literatuur & Romans › Sociale romans" is on the same book) — the
  child chip already conveys the top-level genre, so the plain one was redundant.
- Autocomplete's edition badge overhung the cover's corner (half off the edge) instead
  of sitting inset like every other format badge in the app; now a clean 2px inset,
  matching the existing convention.
- Bestseller 60's shown week silently went stale after the source site's redesign
  changed its date marker from "Week N - YYYY" to "YYYY week N" — our parser only
  recognised the old order, so it kept displaying an old week (e.g. week 26 well into
  week 27) even though "bijgewerkt op" kept advancing on every successful refresh. Now
  matches either order.

## [0.3.26] - 2026-07-01

### Added
- Mobile menu: **Lijsten**, **Statistieken** and **Over** now show a one-line
  explanation under each title (e.g. "Bestsellers, prijzen & nominaties") — richer,
  since the full-page menu has the room and nothing else competes for attention.
- Mobile theme switcher: an explicit **3-way segmented control** (Systeem / Licht /
  Donker) in the full-page menu, replacing the guess-and-tap cycling icon. Desktop
  keeps the compact cycling icon button.
- Search/author/series result cards now show which **specific edition** (e-book or
  audiobook) each card is: its own format gets a solid badge, and if the same work
  also exists in the other format, a dim "also available as…" badge hints at it —
  so two cards for the same title no longer look identical.

### Changed
- Renamed the **Statistiek** menu item and page to **Statistieken** (plural).
- Book detail page on mobile: the cover + "Lenen op…" button are now a centered hero
  group (a properly sized, centered cover and a full-width primary button), instead of
  a small cover stuck to the left edge with a tiny button matching its width.
- The page behind a full-page search or menu overlay no longer scrolls while the
  overlay is open.
- The app name ("Bibliotheek") is shown again next to the 📖 mark on phones — the
  icon-only search freed up the room; it only hides below 380px.

### Fixed
- Mobile full-page search/menu overlays were trapped inside the header's own box
  (background missing / capped at the header's height) instead of covering the full
  screen: `backdrop-filter` on `.site-header` was establishing a CSS containing block
  for its `position:fixed` descendants. Moved the blur to a `::before` pseudo-element
  so the header no longer traps its fixed-position children.

## [0.3.25] - 2026-06-30

### Fixed
- Mobile header: the search bar was squeezed to a sliver by the 3-column header. On
  phones/tablets (≤720px) the search bar now spans the full width, the brand shrinks to
  just the 📖 mark, and the nav (Lijsten, Statistiek, Over, theme) collapses into a
  **hamburger menu** that drops down on tap.

## [0.3.24] - 2026-06-30

### Added
- **Infinite scroll**: the search/browse page auto-loads the next page of covers as you
  approach the bottom. Progressive enhancement — the numbered pager stays in the HTML as
  a no-JS / crawler fallback, and `rel="prev"`/`rel="next"` are added for search engines.

## [0.3.23] - 2026-06-30

### Changed
- Mobile filters: the filter block is now its own **collapsible card** — tap the
  "Filters" header (with a chevron) to expand/collapse the whole block. The separate
  Filters button next to the sort dropdown is gone; sort + per-page stay in the toolbar.

## [0.3.22] - 2026-06-30

### Changed
- Search/browse layout: **sort** and **items-per-page** now sit in a toolbar **above the
  results** (instead of in the filter sidebar). On phones the filter sidebar is
  **collapsed** behind a "Filters" button that toggles it open.

## [0.3.21] - 2026-06-30

### Added
- An **items-per-page** selector on the search/browse page (12 / 24 / 48 / 96, default
  24), preserved across filters and pagination.

### Changed
- Mobile: the results grid shows **two covers per row** on phones (≤480px) instead of
  one oversized cover.

## [0.3.20] - 2026-06-30

### Fixed
- Genre hierarchy: the top genre for an *(audience, code)* is now the **most common**
  name there, so a genre name that leaks across audiences in the source data (e.g. a
  jeugd *Spanning & Avontuur* tag on a volwassenen book) can't hijack a sub-genre's
  parent — volwassenen *True crime* kept showing the jeugd parent *Spanning & Avontuur*
  instead of *Spanning & Thrillers*. Refines v0.3.19. Takes effect on the next normalize.

## [0.3.19] - 2026-06-30

### Fixed
- Genre hierarchy parent is now resolved **per book's audience**. A genre name can exist
  in both jeugd and volwassenen with a *different* parent (e.g. *Misdaad & Mysterie* is a
  jeugd sub of *Spanning & Avontuur* but a volwassenen sub of *Spanning & Thrillers*), so
  a single name-keyed parent was always wrong for one audience. The parent moved off the
  genre row onto the per-book `book_genres.parent_id`, resolved within that book's
  audience. Supersedes the v0.3.18 code-namespacing. Takes effect on the next normalize.

## [0.3.18] - 2026-06-30

### Fixed
- Genre hierarchy showed the **wrong parent** (and duplicate chips): the jeugd and
  volwassenen subject facets reuse the same numbers (2.0 = jeugd *Natuur & Dieren* vs
  volwassenen *Literatuur & Romans*), so a sub-genre's parent code matched both
  audiences' top genres — e.g. jeugd *Wilde dieren* showed under *Literatuur & Romans*,
  and *Misdaad & Mysterie* appeared twice. Genre facet codes are now namespaced by
  audience, so a parent resolves within its own audience. Takes effect on the next
  `normalize` (no re-scrape needed — records already carry the audience).

## [0.3.17] - 2026-06-30

### Fixed
- Award lists marked **every** book as "gewonnen" (e.g. the Boekenbon Literatuurprijs):
  the Wikipedia parser only recognised a separate "Genomineerden" *section* as nominees,
  but that prize lists winner + nominees together per year in a table — recent years even
  spread the cells over separate lines. Now the first title each year is the winner and
  the rest are nominees, and trailing prose (Trivia) is skipped, so each year has exactly
  one winner. Takes effect on the next `lists update` + `normalize`.

## [0.3.16] - 2026-06-29

### Added
- Lighter load on the single small Fly VM (it was CPU-saturated by a bot crawling the
  68k-page sitemap): `Crawl-delay: 10` in `robots.txt` throttles well-behaved crawlers,
  and `Cache-Control: public` is set on the stable content pages (book/author/series/
  list/stats/over for an hour, the browse home for 10 min) so repeat + crawler hits are
  served from cache instead of recomputed each time.

## [0.3.15] - 2026-06-29

### Fixed
- Book pages were slow (~3–4s) on Fly while snappy locally: the "other editions of this
  work" lookup ran `lower(title)=… AND lower(author)=…`, which **full-scans the whole
  books table** on every page load — negligible on a fast local CPU, ~4s on Fly's
  shared-cpu-1x. Added a case-insensitive `(title, author)` expression index, turning it
  into an index lookup (~3 ms, ~150× faster). Applied on the next catalog rebuild.

## [0.3.14] - 2026-06-27

### Added
- Custom domain wired into the deploy pipeline: with the `OBC_DOMAIN` repo variable set,
  the deploy stages `OBC_SITE_URL=https://<domain>` (canonical/sitemap/OG) and
  idempotently requests Fly TLS certificates for the apex + `www`. DNS (A/AAAA on the
  apex, CNAME on `www`) is set once at the registrar.

## [0.3.13] - 2026-06-27

### Fixed
- Book detail pages showed "de catalogus wordt opgebouwd" (503) on a catalog DB built
  before the v0.3.12 `genres.code/parent` columns: the genre query referenced columns
  the not-yet-rebuilt DB lacked, raising `OperationalError`. `book_detail` now falls
  back to a flat genre list on the old schema, so detail pages keep working during the
  window between a schema-changing deploy and the next rebuild.

## [0.3.12] - 2026-06-27

### Added
- **Genre hierarchy**: the curated genres form a tree (e.g. *Natuur & Dieren* →
  *Dolfijnen & Walvissen* / *Wilde dieren*), derived from the detail-page facet codes
  (`major.minor` — `X.0` is a top-level genre, `X.Y` a sub-genre of `X.0`). Genres now
  carry a `code` + `parent`; book pages show the parent (*Natuur & Dieren › Wilde
  dieren*). The previously empty genre facet also fills itself via the enrich pass
  (the detail pages carry the genre names).

## [0.3.11] - 2026-06-27

### Added
- **Detail-page enrichment**: books now carry **Leeftijd** (reading age), an explicit
  **Serie** (name + number, more reliable than guessing it from the title),
  **keywords**, and fiction/non-fiction — parsed from the detail pages. New
  `age` / `keywords` / `category` columns; keywords are searchable. The refresh runs
  `scrape --enrich` when `OBC_ENRICH=1` (a one-time pass over every detail page —
  hours, resumable, zero-downtime, no HTML cache kept; then only new titles).

## [0.3.10] - 2026-06-27

### Fixed
- No more "de catalogus wordt opgebouwd" page during a routine refresh/deploy:
  `normalize` now builds a **temp DB and swaps it in atomically** (`os.replace`), so
  the web app keeps serving the old, complete catalog throughout the ~2–3 min rebuild
  instead of 503-ing while the tables are dropped/recreated. (The very first build on
  an empty volume still shows the page until there's data to serve.)

## [0.3.9] - 2026-06-27

### Changed
- GoatCounter now points to its own site (`obc.goatcounter.com`); dropped the
  host-prefix `path` config (a dedicated GoatCounter site per project is cleaner).

## [0.3.8] - 2026-06-27

### Changed
- GoatCounter is now wired to the `h11t-labs` counter with the host-prefixed `path`
  config (so one account can tell sites apart by host), replacing the env-driven
  placeholder. count.js skips localhost, so dev stays out of the stats.

## [0.3.7] - 2026-06-27

### Added
- **Privacy-friendly analytics**: an optional GoatCounter snippet, emitted only when
  `OBC_GOATCOUNTER` (the counter URL) is set — so nothing loads in dev or tests, and
  there are no cookies / consent banner.
- **SEO**: per-page `<meta name="description">`, `<link rel="canonical">`, Open Graph
  + Twitter cards (book covers as `og:image`), `schema.org/Book` JSON-LD on book
  pages, a `robots.txt`, and a paginated `sitemap.xml` (index → static + book
  sitemaps). Filtered search URLs are `noindex,follow` to keep the infinite facet
  space out of the index. `OBC_SITE_URL` sets the absolute origin for these URLs.

## [0.3.6] - 2026-06-27

### Added
- The NYT bestseller lists now work on Fly: the deploy pipeline syncs `NYT_API_KEY`
  (from CI secrets) to the app before deploy, so the on-box refresh fetches them.

### Changed
- The deployed image is tagged with the release version (e.g. `v0.3.6`) so it shows in
  `fly image show` / the Fly dashboard. (Fly's own `v1, v2, …` release counter in
  `fly status` is internal and can't be set to our semver.)

## [0.3.5] - 2026-06-27

### Added
- "Last updated" dates: the footer shows when the catalogus was last (re)built, and
  each list (on `/lists` and the list page) shows its `Bijgewerkt op` date.
- The Bestseller 60 lists now show the **week + date range** they cover
  (e.g. "week 26 · 22 t/m 28 juni 2026").
- Award lists now distinguish **winners from nominees** — entries show
  "· gewonnen" / "· genomineerd" on book, author and list pages (parsed from the
  Wikipedia section structure).

### Changed
- The **About page** (`/over`) is rewritten for visitors: plain language about what
  the site is and how to borrow, without the technical jargon.

## [0.3.4] - 2026-06-27

### Fixed
- Root cause of the persistent `ENOSPC`: the ~64k per-book record files exhausted the
  **inode table** of the 1GB ext4 volume (plenty of free blocks, but no free inodes),
  so any new file write failed. The deploy pipeline now ensures the catalog volume is
  **≥ 2GB** (idempotent — extend only when smaller, before deploy so the machine
  remounts the grown filesystem), and `fly.toml` sizes a fresh volume at 2GB.

## [0.3.3] - 2026-06-27

### Fixed
- Refresh still hit `ENOSPC` on the 1GB volume because the old `catalog.db` (~DB-sized)
  sat next to the rebuild. The reclaim step now also drops the DB file itself up front
  (it is rebuilt from `data/raw`), and logs free space + record count so a stubborn
  full volume is diagnosable.

## [0.3.2] - 2026-06-27

### Fixed
- The Fly volume stayed full across refreshes (so even the incremental sync + lists
  writes hit `ENOSPC`): earlier interrupted WAL-mode rebuilds had left a ~DB-sized
  `catalog.db-wal` behind. Every refresh now **reclaims disk first** — dropping stale
  WAL/journal sidecars and the on-disk HTML cache — so the sync and the journal-less
  rebuild fit the 1GB volume without growing it.

## [0.3.1] - 2026-06-27

### Fixed
- The on-box catalog rebuild ran out of disk on the 1GB Fly volume (`ENOSPC`): a
  full rebuild now runs with `PRAGMA journal_mode = OFF`, so peak disk is ~the DB
  size instead of the DB **plus** an equal-size WAL. It fits without growing (or
  paying for) a bigger volume. Safe because the rebuild is re-runnable from `data/raw`.
- The weekly cron machine restart-looped: its `curl -f` exited non-zero on a 409
  ("refresh already running") or a brief connection error, so Fly kept restarting it.
  It now uses `curl -sS … || true`, and the deploy pipeline destroy+recreates the
  `catalog-cron` machine so command changes land.

## [0.3.0] - 2026-06-27

### Added
- Header **theme switcher** cycling System / Light / Dark, persisted in
  localStorage. The dark palette now applies via an explicit `data-theme` override
  too (not only `prefers-color-scheme`), so a theme can be forced.
- **`/over`** — a static About page (project, data source, how it works), rendered
  independently of the catalog DB.

### Changed
- The catalog now **builds/refreshes itself** — no manual seeding:
  - **After every deploy**: the new machine triggers a refresh on startup
    (`OBC_REFRESH_ON_STARTUP=1`), self-seeding — a full harvest on a fresh volume,
    otherwise an incremental sync, then lists + normalize, in a background thread.
  - **On a schedule**: a weekly Fly **cron machine** (`catalog-cron`) POSTs the
    token-protected `/admin/refresh` over Fly's private network. It is provisioned
    **by the deploy pipeline** (idempotently), not by hand.

## [0.2.0] - 2026-06-26

### Added
- Fly.io deploy config (`fly.toml`): private image via Fly's registry, SQLite on a
  Fly Volume, region Amsterdam (EU). DEPLOY.md documents it as the primary target.
- Token-protected `POST /admin/refresh` endpoint + `scripts/fly-cron.sh`: a stateless
  Fly scheduled (cron) machine triggers the weekly refresh, which runs in-process
  (where the volume is). Guarded by `OBC_REFRESH_TOKEN`.
- `ruff` lint/format config and a **hermetic** test suite: a tiny fixture catalog is
  built in-memory via `db.bulk_load` (see `tests/conftest.py`/`tests/sampledata.py`),
  so the db, normalize, query and web tests run anywhere without the real
  `catalog.db`. New `test_db`, `test_normalize`, `test_queries`, `test_lists`.

### Changed
- `normalize` now streams records in batches (`db.stream_rebuild`) instead of loading
  the whole catalog into memory — peak RSS ~190MB instead of ~600MB, so the weekly
  refresh runs on a 512MB box. Output is identical.
- Web layer restructured for single-responsibility: all SQL moved to `obc.web.queries`
  (a read-only repository), the Wikipedia author-bio to `obc.web.bio`, leaving
  `obc.web.app` as thin routes. FastAPI `on_event` → `lifespan`. Shared helpers
  `obc.htmlutil.node_text` and `obc.util.read_json`/`write_json` de-duplicate the
  listing/detail parsers and the harvest/load pipeline. No behaviour change.

### Fixed
- List detail pages: a generic `.row` CSS rule leaked the card border/background onto
  the site header; scoped it under `.booklist`.
- Author pages now show the curated-list / prize ribbon on book covers, matching the
  search overview (the route already provided the data; only the template lacked it).

### Removed
- In-process interval scheduler — the weekly refresh is cron-triggered only (a Fly
  scheduled machine → `POST /admin/refresh`), so the web process holds no timers.

## [0.1.2] - 2026-06-25

### Added
- Render (EU/Frankfurt) deployment via `render.yaml` Blueprint, with a persistent
  disk for the catalog and an in-process refresh scheduler.
- `/healthz` liveness endpoint and a friendly "wordt opgebouwd" page shown while the
  catalog database isn't present yet.

### Removed
- Railway deployment (CI jobs, `railway.json`, `infrastructure/`) — replaced by Render.

## [0.1.1] - 2026-06-25

### Added
- Declarative, idempotent Railway provisioning via `infrastructure/railway-setup.sh`
  (creates only what's missing; upserts variables). Runs as the CI `infra` step.

### Changed
- CI/CD: versioned image tags only (no `latest`); GitHub Releases generated from the
  changelog; `infra`/`deploy` run on version tags only and skip cleanly when
  `RAILWAY_TOKEN` is unset; service name hardcoded to `web`.
- Bump GitHub Actions runner actions to Node 24 (`checkout@v5`, `setup-uv@v6`).

## [0.1.0] - 2026-06-25

First tagged release.

### Added
- Catalog harvester (`obc scrape`) enumerating onlinebibliotheek.nl via faceted
  browse pages, with resumable raw-JSON caching and an incremental `obc sync`.
- SQLite + FTS5 store (`obc normalize`) with diacritics-folded search.
- FastAPI + Jinja server-rendered UI: faceted search, book/author/series/list/stats
  pages, and search-bar autocomplete across every facet (titles, authors,
  publishers, genres, languages, lists).
- Curated lists: Bestseller 60, NYT bestsellers (needs `NYT_API_KEY`), and Dutch
  literary prizes via Wikipedia (Libris, Boekenbon, NS Publieksprijs). Award lists
  show the year; the `/lists` overview is sortable (name, availability, coverage).
- "Recently added" sort, conservative series detection, genre tagging via subject
  facets, publisher canonicalisation, and author-alias merging (e.g. Bernlef →
  J. Bernlef).
- Author pages with a Wikipedia bio block and the lists/awards the author appears on.
- loguru logging, web integration tests, and Railway deploy config (Dockerfile,
  volume, in-app scheduler for periodic refresh).
- CI/CD via GitHub Actions: test, build the Docker image, push to GHCR, deploy to
  Railway.

### Fixed
- `book_genres` was never populated (inverted id map), leaving genres empty.
- Non-language values ("Fictie", "Verzameld werk", …) polluting the language facet.

[Unreleased]: https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v0.1.2...HEAD
[0.1.2]: https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/h11t-labs/online-bibliotheek-catalogus/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/h11t-labs/online-bibliotheek-catalogus/releases/tag/v0.1.0
