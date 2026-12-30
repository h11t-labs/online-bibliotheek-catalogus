"""Harvest the catalog into ``data/raw/raw.db`` (see obc.raw), then ``obc normalize``.

Two enumeration modes:

* ``--full`` (default, full catalog): walk the catalog via the faceted browse
  pages ``zoekresultaten.catalogus[.N].html?type=…&jaar=…``. Listing rows already
  carry rich metadata (title, author, summary, language, year, publisher, format,
  pages/duration, cover), so one request covers ~20 books. The site caps the
  pager at 50 pages (≈1000 results); when a (format, year) partition is capped we
  recursively split it by language → category → audience until each piece fits.
  Records are de-duplicated by PPN and the work is resumable per (format, year).
  ``--browse`` is the same walk without the e-reader/genre/recency passes; the
  refresh runs it periodically to detect removals and re-sign covers.

* ``--from-file PATH`` — fetch + parse individual detail pages from a list of
  catalog URLs / ``ppn,slug`` lines / JSON.

``--details`` sits on top of the first mode: it fetches the detail page for every
browsed record still missing something only that page carries — ISBN, the full
subject list, narrator, the e-reader flag, and the cross-edition links that decide
work identity.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
import weakref
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import NamedTuple

import httpx

from . import raw
from .client import Blocked, Client

# Data paths live in obc.config; imported (and rebindable) at module level so
# `scrape.RAW_DB` etc. stay monkeypatchable by tests and the scheduler.
from .config import (
    CHECKPOINT,
    DEFAULT_COVER_BUDGET,
    EREADER_FILE,
    GENRES_FILE,
    RAW_DB,
    RECENT_FILE,
    SYNC_MARKER,
    WALK_MARKER,
)
from .detail import parse_detail
from .listing import NotAResultsPage, UnreadableResults, parse_listing, total_results
from .log import logger
from .util import CATALOG_LINK_RE, is_isbn, read_json, write_json

# The result pager UI caps at 50 links, but deep page URLs work up to ~500
# pages (a hard 10,000-result cap per query). So we partition only enough to
# keep each query under that cap.
PAGE_CAP = 500
# The newest-first list is shorter: since December 2026 the site serves about 50
# pages of it and answers 404 after that. A 404 before this page is a failure.
NEWEST_MIN_PAGES = 25
FORMATS = {"ebook": "E-book", "audiobook": "Digitaal_luisterboek"}
# Every record has a `type` and a `taal` (these facets sum exactly to the total),
# so (type x taal) is an exhaustive partition. Only Dutch exceeds 10k.
LANGS = ["dut", "eng", "fre", "ger", "fry", "spa", "ita", "lat", "gre",
         "pap", "rus", "lim", "mul"]
# Dutch is year-rich (~98% have a `jaar`), so a per-year split keeps each cell
# under the cap; a maker-sort window mops up the few year-less ones.
#
# `jaar` is the *original* publication year, not the edition's. So the classics
# sit where they were written: Moby Dick under 1851, Couperus under 1889. This
# range used to start at 1900 and silently lost every one of them — they fell in
# no year cell at all, and only whatever the maker-sort window happened to catch
# came back. 84 titles on the live catalog, found by comparing against an older
# copy that no longer exists. The floor is 1400 because the oldest Dutch title in
# the catalog is well inside it and 500 extra empty queries cost ~90s against a
# Dutch walk of 26 minutes.
#
# The ceiling comes off the clock for the same reason the floor moved. It used to
# be a hardcoded 2027, written when that was next year, and nothing would have
# bumped it: every 2028 title would have fallen in no cell either, the same loss
# at the other end. Evaluated at import, so a run that spans New Year keeps the
# ceiling it started with — the scheduler restarts often enough for that not to
# matter, and +2 leaves a year of slack anyway.
#
# Only Dutch is split this way — every other language fits under the 10k cap and
# is walked whole, which is why the loss was 88 Dutch titles and one English.
YEARS = list(range(date.today().year + 2, 1399, -1))

# onderwerp (subject) facet code -> genre name, per audience. These ARE the
# site's genres; tagging books via the facet avoids fetching detail pages.
GENRES_VW = {
    "2.0": "Literatuur & Romans", "3.0": "Romantisch", "4.0": "Spanning & Thrillers",
    "7.0": "Biografie & Waargebeurd", "10.0": "Gezin & Gezondheid",
    "16.0": "Filosofie & Religie", "9.0": "Geschiedenis & Politiek",
    "19.0": "Mens & Maatschappij", "1.0": "Fantasy & Sciencefiction",
}
GENRES_JD = {
    "4.0": "Spanning & Avontuur", "3.0": "Liefde & Vriendschap",
    "19.0": "Persoonlijke onderwerpen", "22.0": "Young Adult",
    "5.0": "Fantasy & Sciencefiction", "10.0": "Familie & Gezin", "1.0": "Grappig",
    "23.0": "Dagelijks leven", "2.0": "Natuur & Dieren", "7.0": "Geschiedenis",
    "21.0": "Verhalenboeken", "9.0": "Sport & Vrije tijd", "6.0": "Sprookjes",
    "15.0": "Samenleving",
}


_DTS_RE = re.compile(r"[?&]dts=(\d+)")


def _signed_at(url: str | None) -> int:
    """When leibniz signed a cover URL (``dts``, epoch ms); 0 when unsigned."""
    m = _DTS_RE.search(url or "")
    return int(m.group(1)) if m else 0


def _merge(base: dict, new: dict) -> dict:
    """Overlay only the truthy values of ``new`` onto ``base`` (a shallow copy).

    Except the cover: its URL is signed and leibniz answers 410 once the
    signature is about two months old (measured: 56 days still worked, 68 did
    not). So the most recently signed one wins, whichever side it is on. A
    stored detail page carries the signature of the day it was fetched, and
    without this a reparse or detail pass laid that dead URL over the fresh one
    the last walk brought in.
    """
    merged = {**base, **{k: v for k, v in new.items() if v}}
    if _signed_at(base.get("cover_url")) > _signed_at(new.get("cover_url")):
        merged["cover_url"] = base["cover_url"]
    return merged


# --------------------------------------------------------------------------- #
# reading listing pages
# --------------------------------------------------------------------------- #
# {isbn: ppn} per client, so it is read once per pass.
_ids: weakref.WeakKeyDictionary[Client, dict[str, str]] = weakref.WeakKeyDictionary()


def _known_ids(client: Client) -> dict[str, str]:
    if client not in _ids:
        with closing(_store()) as store:
            _ids[client] = raw.ppn_by_isbn(store)
    return _ids[client]


def _listing(client: Client, params: dict[str, str],
             page: int = 1) -> tuple[list[dict], int | None]:
    """One listing page: its records and the result count it claims.

    Every pass reads listings through here, because this is where the ISBN in the
    site's links becomes the PPN a title is already stored under. A pass that
    skipped it would add known titles a second time, and its side-file would
    match nothing. An ISBN we have never seen stays the title's own key.
    """
    html = client.get_listing_html(params, page)
    recs, _ = parse_listing(html)
    total = total_results(html)
    if total and not recs:   # the page past the last one claims no count
        raise UnreadableResults(f"de site meldt {total} resultaten, geen enkele titel herkend")
    if any(is_isbn(r["ppn"]) for r in recs):
        known = _known_ids(client)
        for r in recs:
            r["ppn"] = known.get(r["ppn"], r["ppn"])
    return recs, total


def _newest(client: Client, page: int) -> list[dict]:
    """A page of the whole catalog, most recently licensed first. Empty past the
    last page, which the site may also answer with a 404."""
    try:
        recs, _ = _listing(client, {"q": "*", "sorteer": "licentie_datum"}, page)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404 and page > NEWEST_MIN_PAGES:
            return []
        raise
    if page == 1 and not recs:
        raise UnreadableResults("de lijst met nieuwste titels is leeg")
    return recs


# --------------------------------------------------------------------------- #
# browse enumeration (full catalog via q=*)
# --------------------------------------------------------------------------- #
def _paginate(client: Client, params: dict[str, str], on_record,
              seen: set[str], max_page: int = PAGE_CAP) -> tuple[int, int | None]:
    """Page through one query, calling on_record for unseen PPNs. Returns the
    last page that had results and the result count the site claims (from
    page 1), which callers check their enumeration against."""
    page, total = 1, None
    while page <= max_page:
        recs, claimed = _listing(client, params, page)
        if page == 1:
            total = claimed
        if not recs:
            break
        for r in recs:
            if r["ppn"] not in seen:
                seen.add(r["ppn"])
                on_record(r)
        page += 1
    return page - 1, total


def _enumerate_cell(client: Client, base: dict[str, str], on_record,
                    seen: set[str]) -> tuple[int, int | None]:
    """Completely enumerate one (type, taal[, leesvorm]) cell, working around
    the 10k cap by adding per-year + a maker-sort window when capped. Returns
    (records added, the total the site claims for the cell) so browse_all can
    tell a covered cell from one with a partition hole."""
    before = len(seen)
    last, total = _paginate(client, {**base, "sorteer": "titel"}, on_record, seen)
    if last >= PAGE_CAP:  # capped (Dutch): add year partitions + author window
        for year in YEARS:
            ylast, _ = _paginate(client, {**base, "jaar": str(year),
                                          "sorteer": "titel"}, on_record, seen)
            if ylast >= PAGE_CAP:
                # a single year past 10k has no further split here — say so
                # loudly instead of losing the tail without a trace
                logger.error(f"  jaar={year} zit zelf aan de 10k-cap "
                             f"({base.get('type')}/{base.get('taal')}) — "
                             "titels voorbij het venster ontbreken")
        _paginate(client, {**base, "sorteer": "maker"}, on_record, seen)
    return len(seen) - before, total


def _shortfall(got: int, claimed: int) -> bool:
    """Did an enumeration fall meaningfully short of what the site claims?
    The catalog changes under a 26-minute walk, so offset pagination drifts by
    a few titles; only a shortfall beyond that noise indicates a hole. This
    tolerance is for *diagnostics only* — removal reconciliation uses the strict
    per-cell comparison in browse_all, because a hole smaller than the noise
    band still holds live titles."""
    return got < claimed - max(20, claimed // 100)


class BrowseResult(NamedTuple):
    """What a browse walk may be trusted for.

    ``complete`` — every cell ran in this walk (nothing skipped by a resumed
    checkpoint, no cell aborted) and none fell short beyond drift noise. Good
    enough for the side-files (e-reader set).

    ``removal_safe`` — stricter: additionally, no counted cell enumerated fewer
    records than the page claimed, at all. Only this may authorize
    ``mark_removed``: "absent from a walk that provably saw everything" is the
    entire evidence base for a removal, and a one-title shortfall is one live
    title stamped removed. Drift makes the strict bound fail some runs — then
    removals simply reconcile on a later run that meets it.
    """
    complete: bool
    removal_safe: bool


def browse_all(client: Client, formats: Iterable[str], seen: set[str],
               on_record, ereader: bool = False) -> BrowseResult:
    """Enumerate the catalog per (format x language). Resumable per cell.

    With ``ereader=True`` only the e-reader-available subset is visited
    (``leesvorm=ereader``) — used to flag which e-books work on an e-reader.

    Returns a :class:`BrowseResult` saying whether ``seen`` ended up covering
    the whole catalog (``complete`` is false when a cell was skipped because a
    previous, interrupted run had already done it) and whether it did so
    provably enough to conclude removals from (``removal_safe``). That is the
    difference between "these are all the PPNs there are" and "these are the
    ones I happened to visit", and only the first may be used to conclude that
    a record on disk has been removed from the catalog.

    The checkpoint describes one run, and a namespace that already covers every
    cell means the last run finished — so it is cleared here, before the walk,
    rather than resumed. Clearing it on the way *out* instead is not the same
    thing and does not work: the run that meets a stale checkpoint still skips
    everything, so a second ``--full`` was needed before the first one did
    anything. Resume state from an *interrupted* run is partial, and survives.
    """
    tag = "er" if ereader else "all"
    cells = {f"{tag}:{fmt}:{taal}" for fmt in formats for taal in LANGS}
    done = _load_done()
    if cells <= done:
        done -= cells
        _save_done(done)
    skipped = cells & done
    if skipped:
        # Say which cells this run will not walk. Without it a resumed run looks
        # exactly like a full one in the log — every --full on the live machine
        # skipped all 13 e-book cells for a month and said nothing.
        logger.warning(f"{len(skipped)} cel(len) overgeslagen (checkpoint van een "
                       f"onderbroken run): {', '.join(sorted(skipped))}")
    complete = True
    removal_safe = True
    for fmt in formats:
        # Σ of the per-taal claimed totals, checked against the unfiltered
        # format count below: LANGS is a hardcoded list, and a language the
        # library adds would otherwise fall in no cell — the exact shape of the
        # pre-1900 hole, one axis over. Only meaningful when every cell ran in
        # this walk and reported a count.
        fmt_total, fmt_counted = 0, True
        for taal in LANGS:
            key = f"{tag}:{fmt}:{taal}"
            if key in done:
                complete = False
                fmt_counted = False
                continue
            base = {"q": "*", "type": FORMATS[fmt], "taal": taal}
            if ereader:
                base["leesvorm"] = "ereader"
            try:
                added, total = _enumerate_cell(client, base, on_record, seen)
            except (httpx.HTTPError, NotAResultsPage) as e:
                # not checkpointed: the next run redoes this cell. `seen` is now
                # partial, so nothing downstream may conclude removals from it.
                logger.error(f"  {key}: enumeratie mislukt ({e}) — cel blijft open")
                complete = False
                fmt_counted = False
                continue
            done.add(key)
            _save_done(done)
            if total is None:
                fmt_counted = False
            else:
                fmt_total += total
                if added < total:
                    # any miss at all disqualifies removal reconciliation: a
                    # one-title shortfall is one live title stamped removed
                    removal_safe = False
                if _shortfall(added, total):
                    logger.error(f"  {key}: {added} van {total} geclaimde "
                                 "resultaten geënumereerd — partitie-gat?")
                    complete = False
            logger.info(f"  {key}: +{added} (total {len(seen)})")
        if fmt_counted:
            probe = {"q": "*", "type": FORMATS[fmt]}
            if ereader:
                probe["leesvorm"] = "ereader"
            try:
                claimed = total_results(client.get_listing_html(probe))
            except httpx.HTTPError:
                claimed = None
            if claimed is not None and _shortfall(fmt_total, claimed):
                logger.error(f"  {fmt}: taal-cellen claimen samen {fmt_total}, "
                             f"de catalogus {claimed} — ontbreekt er een taal "
                             "in LANGS?")
                complete = False
    return BrowseResult(complete, complete and removal_safe)


def _paginate_flat(client: Client, params: dict[str, str], on_record,
                   max_page: int = PAGE_CAP) -> bool:
    """Page straight through a query (no dedup/splitting), cap at the 10k limit.

    Returns whether the walk reached the end of the results or the page limit.
    """
    page = 1
    while page <= max_page:
        try:
            recs, _ = _listing(client, params, page)
        except (httpx.HTTPError, NotAResultsPage) as e:
            logger.error(f"platte walk gestopt op pagina {page} voor {params}: {e}")
            return False
        if not recs:
            break
        for r in recs:
            on_record(r)
        page += 1
    if page > max_page:  # ran into the cap, not out of results
        logger.warning(f"platte walk kapt af op pagina {max_page} voor {params} "
                       "— de staart voorbij 10k ontbreekt")
    return True


def collect_genres(client: Client) -> dict[str, list[str]]:
    """Tag books with genres by paging each subject (onderwerp) facet directly —
    no detail-page fetching. Split by language so the dominant Dutch subjects
    mostly stay under the 10k cap. Writes ppn -> [genre names] to GENRES_FILE."""
    ppn_genres: dict[str, set] = {}
    complete = True
    for fmt in FORMATS:
        for doel, table, param in (("volwassenen", GENRES_VW, "onderwerpVolwassenen"),
                                   ("jeugd", GENRES_JD, "onderwerpJeugd")):
            for code, name in table.items():
                before = len(ppn_genres)
                for taal in LANGS:
                    base = {"q": "*", "type": FORMATS[fmt], "doelgroep": doel,
                            "taal": taal, param: code, "sorteer": "titel"}
                    if not _paginate_flat(client, base,
                                          lambda r, nm=name: ppn_genres.setdefault(
                                              r["ppn"], set()).add(nm)):
                        complete = False
                logger.info(f"  {fmt}/{doel}/{name}: +{len(ppn_genres)-before} "
                      f"(total {len(ppn_genres)})")
    out = {ppn: sorted(g) for ppn, g in ppn_genres.items()}
    if complete and out:
        write_json(GENRES_FILE, out)
        logger.info(f"Genres bijgewerkt voor {len(out)} titels")
    return out


def collect_recent(client: Client, max_page: int = 250) -> dict[str, int]:
    """Rank the most recently licensed titles (newest first) for a
    'Recent toegevoegd' sort. Writes ppn -> rank (0 = newest) to RECENT_FILE.

    Raises when a page fails, which leaves the previous ranking in place."""
    rank: dict[str, int] = {}
    n, page = 0, 1
    while page <= max_page:
        recs = _newest(client, page)
        if not recs:
            break
        for r in recs:
            if r["ppn"] not in rank:
                rank[r["ppn"]] = n
                n += 1
        page += 1
    if rank:
        write_json(RECENT_FILE, rank)
        logger.info(f"Volgorde bijgewerkt voor {len(rank)} recent toegevoegde titels")
    return rank


def collect_ereader(client: Client) -> set[str]:
    """Enumerate e-reader-available e-books; persist the PPN set for normalize.

    This used to clear its own ``er:*`` checkpoint namespace first, because a
    completed prior run left every cell marked done — so the next run enumerated
    nothing and wrote an empty ereader.json, zeroing the flag on every e-book.
    ``browse_all`` clears its namespace when it finishes now, which fixes that
    without also destroying the resume state of a run that was interrupted.
    """
    seen: set[str] = set()
    ppns: set[str] = set()
    res = browse_all(client, ["ebook"], seen, lambda r: ppns.add(r["ppn"]),
                     ereader=True)
    if not res.complete:
        # A resumed run skipped cells a previous, interrupted one finished, so
        # `ppns` misses those cells' e-books — writing it would zero the flag on
        # all of them at the next normalize. Keep the last complete answer.
        prior = set(read_json(EREADER_FILE, default=[]) or [])
        logger.warning(f"e-reader-walk onvolledig — vorige set blijft staan "
                       f"({len(prior)} e-books); draai --ereader opnieuw")
        return prior
    write_json(EREADER_FILE, sorted(ppns))
    logger.info(f"e-reader-available e-books: {len(ppns)}")
    return ppns


# --------------------------------------------------------------------------- #
# file enumeration (detail pages)
# --------------------------------------------------------------------------- #
_PPN_ONLY_RE = re.compile(r"[0-9xX]+")


def enumerate_from_file(path: Path) -> Iterator[tuple[str, str]]:
    text = path.read_text(encoding="utf-8").strip()
    if text.startswith(("[", "{")):
        objs = json.loads(text)
        if isinstance(objs, dict):  # a single object is a one-item list
            objs = [objs]
        for obj in objs:
            if isinstance(obj, dict):
                if obj.get("ppn") and obj.get("slug"):
                    yield str(obj["ppn"]), str(obj["slug"])
                elif obj.get("url"):
                    m = CATALOG_LINK_RE.search(obj["url"])
                    if m:
                        yield m.group(1), m.group(2)
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = CATALOG_LINK_RE.search(line)
        if m:
            yield m.group(1), m.group(2)
        elif "," in line:
            ppn, slug = line.split(",", 1)
            if _PPN_ONLY_RE.fullmatch(ppn.strip()):
                yield ppn.strip(), slug.strip()
            else:
                logger.warning(f"regel zonder geldige ppn overgeslagen: {line!r}")


# --------------------------------------------------------------------------- #
# checkpoint + record writing
# --------------------------------------------------------------------------- #
# The checkpoint records completed browse cells (keys like "all:ebook:dut" /
# "er:audiobook:eng") so a single interrupted run can resume where it stopped.
# Contract: it only ever describes the *current* run. Each consumer that starts a
# fresh enumeration is responsible for clearing its own namespace first — otherwise
# a completed run's checkpoint makes the next run skip everything and enumerate an
# empty catalog (see reconcile() and collect_ereader()).
#
# That clearing only fires when the namespace is *complete*, which left a hole:
# an interrupted run's partial state matches nothing and survives forever. On the
# live machine a checkpoint from 4 July held every `all:ebook:*` cell and no
# audiobook one, so every --full since walked audiobooks only, reported itself
# incomplete, and never re-enumerated a single e-book — a month of silently
# narrowed harvests, and the reason the pre-1900 titles the year-floor fix made
# reachable still never came back. Resume state is only meaningful for a run that
# is still going, so it expires: older than OBC_CHECKPOINT_MAX_AGE_H (default 24h,
# against a full walk of a few hours) is a dead run, not a resumable one.
def _checkpoint_max_age_h() -> float:
    return float(os.environ.get("OBC_CHECKPOINT_MAX_AGE_H", "24"))


def _load_done() -> set[str]:
    done = set(read_json(CHECKPOINT, default=[]) or [])
    if not done:
        return done
    try:
        age_h = (time.time() - Path(CHECKPOINT).stat().st_mtime) / 3600
    except OSError:
        return done
    if age_h > _checkpoint_max_age_h():
        logger.warning(
            f"checkpoint is {age_h / 24:.1f} dagen oud ({len(done)} cellen) — "
            "dat is geen lopende run; genegeerd zodat er niets wordt overgeslagen")
        _save_done(set())
        return set()
    return done


def _save_done(done: set[str]) -> None:
    write_json(CHECKPOINT, sorted(done))


def _store():
    return raw.connect(RAW_DB)


def details(rate: float, limit=None) -> None:
    """Fetch the detail page for every record whose page we have never had.

    ISBN, the full subject/genre list, narrator, audience, age band, series,
    keywords, the e-reader flag and the cross-links all live on that page and
    nowhere else — and now the page itself is kept, so this is the last time any
    of it has to come off the network.
    """
    with closing(_store()) as store:
        todo = raw.without_detail(store)
        logger.info(f"Fetching detail pages for {len(todo)} record(s)")
        n = 0
        # cache=False switches off the loose per-file HTML cache: the store holds the
        # same bytes compressed, in one file, and is not wiped by every normalize.
        with Client(per_second=rate, cache=False) as client:
            for rec in todo:
                # Fetched and parsed in two steps, unlike client.fetch_detail, so the
                # page can be kept: parsing is what we happen to want from it today,
                # and re-deriving that later must not cost another 69k requests.
                html = client.get_detail_html(rec.get("isbn") or rec["ppn"], rec["slug"])
                if not html:
                    continue
                detail = parse_detail(html, ppn=rec["ppn"])
                if not detail:
                    # A soft-200 ("titel niet gevonden", maintenance chrome) parsed
                    # to nothing. Storing it would stamp detail_at and this pass
                    # would never come back for the real page.
                    logger.warning(f"  {rec['ppn']}: pagina parset naar niets — "
                                   "niet opgeslagen")
                    continue
                raw.put_detail(store, rec["ppn"], html)
                merged = _merge(rec, detail)
                # _merge keeps only truthy values, so a detail ereader=0 (app-only)
                # would be dropped — carry the flag through explicitly so app-only
                # e-books aren't left blank.
                if detail.get("ereader") is not None:
                    merged["ereader"] = detail["ereader"]
                raw.put(store, merged)
                n += 1
                if n % 50 == 0:
                    logger.info(f"  …{n} fetched")
                if limit and n >= limit:
                    break
        logger.info(f"Fetched {n} detail page(s); {raw.detail_count(store)} stored")


# How long a title that yielded no newer cover is left alone. Short, because most
# of the first 12,000 turned out to have been a temporary failure.
COVER_RETRY_DAYS = 3
# Consecutive pages without any cover, and consecutive missing pages, after which
# the cover pass gives up. Titles the library dropped sit together, so the second
# is much larger.
MAX_BARREN_COVERS = 50
MAX_MISSING_COVERS = 500
# A title is taken to have left the library when its page was missing this many times
# in a row, over at least this many days, while the site did serve CONTROL_TITLES
# others. The attempts are COVER_RETRY_DAYS apart.
GONE_MISSES = 3
GONE_DAYS = 6
CONTROL_TITLES = 20


def _site_serves(client: Client, titles: list[tuple[str, str, str]]) -> bool:
    """Whether the site still shows titles it showed recently. If not, a missing page
    says something about the site and nothing about the title."""
    served = 0
    for ppn, slug, page_id in titles:
        try:
            html = client.get_detail_html(page_id, slug)
        except (httpx.TransportError, httpx.HTTPStatusError):
            continue
        if html and parse_detail(html, ppn=ppn).get("cover_url"):
            served += 1
    # Not all of them: one of these can be gone as well.
    return bool(titles) and served >= 0.9 * len(titles)


def covers(rate: float, limit: int | None = None) -> int:
    """Refresh signed covers from detail pages without keeping the HTML.

    Also hides titles whose page is gone for good (see ``GONE_MISSES``). The full
    listing walk used to find those, but the site refuses it."""
    budget = int(os.environ.get("OBC_COVER_BUDGET", DEFAULT_COVER_BUDGET))
    if limit is not None:
        budget = min(budget, limit)
    if budget <= 0:
        return 0

    now = time.time()
    retry_before = now - COVER_RETRY_DAYS * 86400
    fresh_after = (now - 14 * 86400) * 1000
    urgent_before = (now - 45 * 86400) * 1000
    with closing(_store()) as store:
        live = raw.live_count(store)
        daily_target = math.ceil(live / 42)
        control: list[tuple[str, str, str]] = []   # random sample of the fresh titles
        n_fresh = 0
        missed: set[str] = set()
        urgent: list[tuple[int, str, str, str]] = []
        top_up: list[tuple[int, str, str, str]] = []
        retries: list[tuple[float, str, str, str]] = []
        for row in raw.cover_candidates(store, retry_before):
            signed = _signed_at(row["cover_url"])
            title = (row["ppn"], row["slug"], row["isbn"] or row["ppn"])
            if signed >= fresh_after:
                n_fresh += 1
                if len(control) < CONTROL_TITLES:
                    control.append(title)
                elif (i := random.randrange(n_fresh)) < CONTROL_TITLES:
                    control[i] = title
                continue
            if row["attempted_at"] is not None:
                # longest ago first, so a small budget gets round to all of them
                retries.append((row["attempted_at"], *title))
            elif signed < urgent_before:
                # "Nieuwste eerst" orders by publication year.
                urgent.append((-(row["year"] or 0), *title))
            else:
                top_up.append((signed, *title))
        urgent.sort()
        top_up.sort()
        retries.sort()
        todo: list[tuple[float, str, str, str]] = [*urgent[:budget]]
        todo += top_up[:max(0, min(daily_target, budget) - len(todo))]
        # Last, and not counted by the guards below: once everything else is
        # fresh, these are mostly titles that will never have a cover.
        first_retry = len(todo) + 1
        todo += retries[:budget - len(todo)]

        logger.info(f"Covers: {len(todo)} titels geselecteerd")
        if not todo:
            return 0
        failures = barren = missing = refreshed = 0
        with Client(per_second=min(rate, 1.0) if rate > 0 else 1.0, cache=False) as client:
            for n, (_, ppn, slug, page_id) in enumerate(todo, 1):
                try:
                    page = client.get_detail_page(page_id, slug)
                except Blocked:
                    raw.clear_page_misses(store, ppn)
                    raise
                except (httpx.TransportError, httpx.HTTPStatusError) as e:
                    failures += 1
                    raw.clear_page_misses(store, ppn)
                    logger.warning(f"  {ppn}: cover ophalen mislukt ({e})")
                else:
                    failures = 0
                    html = page.text if page.status_code == 200 else None
                    cover = parse_detail(html, ppn=ppn).get("cover_url") if html else None
                    if n < first_retry:
                        missing = missing + 1 if html is None else 0
                        if html is not None:
                            barren = 0 if cover else barren + 1
                    # Take the write lock only after the request so another
                    # writer cannot change the record between get and put.
                    with store:
                        store.execute("BEGIN IMMEDIATE")
                        current = raw.get(store, ppn)
                        if current and not current.get("removed_at") and current.get("slug") == slug:
                            if page.status_code in (404, 410):
                                raw.note_page_miss(store, ppn, now)
                                missed.add(ppn)
                            else:
                                raw.clear_page_misses(store, ppn)
                            if _signed_at(cover) > _signed_at(current.get("cover_url")):
                                raw.put(store, _merge(current, {"cover_url": cover}))
                                raw.clear_cover_attempt(store, ppn)
                                refreshed += 1
                            else:
                                raw.note_cover_attempt(store, ppn, time.time())
                if n % 500 == 0:
                    logger.info(f"Covers: {n}/{len(todo)} opgehaald, {refreshed} vernieuwd")
                if failures >= 10:
                    logger.error("Covers: gestopt na 10 opeenvolgende ophaalfouten")
                    return 1
                if barren >= MAX_BARREN_COVERS:
                    # Only about 1 in 1000 titles has no cover, so a run like this
                    # is a maintenance page or a redesign. Going on would put the
                    # whole budget on hold.
                    logger.error(f"Covers: gestopt, {barren} pagina's op rij "
                                 "zonder cover")
                    return 1
                if missing >= MAX_MISSING_COVERS:
                    logger.error(f"Covers: gestopt, {missing} pagina's op rij bestaan niet")
                    return 1
            gone = missed & raw.long_missing(store, GONE_MISSES, now - GONE_DAYS * 86400)
            if gone and not control:
                logger.warning(f"{len(gone)} titels lijken verdwenen, maar er is geen recente "
                               "titel om de site mee te controleren")
            elif gone and not _site_serves(client, control):
                logger.error(f"{len(gone)} titels lijken verdwenen, maar de site toont ook "
                             "bekende titels niet")
                return 1
            elif gone:
                with store:
                    store.execute("BEGIN IMMEDIATE")
                    # Again, under the lock: another pass may have seen one since.
                    gone &= raw.long_missing(store, GONE_MISSES, now - GONE_DAYS * 86400)
                    if _stamp_removed(store, gone, live):
                        logger.info(f"{len(gone)} verdwenen titels verborgen")
    logger.info(f"Covers: {refreshed} vernieuwd")
    return 0


def reparse() -> int:
    """Re-derive every record from its stored page. No network.

    This is what the pages are for: a parser change becomes a local rebuild. #34
    taught ``detail.parse_detail`` to keep the "ook beschikbaar als" hrefs it had
    been discarding, and recovering them cost three hours of re-fetching pages
    that had already said so once.

    Merges rather than replaces: the page is the truth about what the detail page
    says and nothing else, so the browse-row fields on the record stay as they are.
    """
    store = _store()
    n = changed = 0
    for ppn, html in raw.iter_details(store):
        n += 1
        detail = parse_detail(html, ppn=ppn)
        if not detail:
            continue
        rec = raw.get(store, ppn) or {"ppn": ppn}
        merged = _merge(rec, detail)
        if detail.get("ereader") is not None:
            merged["ereader"] = detail["ereader"]
        if raw.put(store, merged):
            changed += 1
        if n % 5000 == 0:
            logger.info(f"  …{n} reparsed ({changed} changed)")
    store.close()
    logger.info(f"Reparsed {n} stored page(s); {changed} record(s) changed")
    return changed


def harvest_details(pairs: Iterable[tuple[str, str]], rate: float, limit):
    with closing(_store()) as store:
        n = 0
        known = raw.ppn_by_isbn(store)
        with Client(per_second=rate) as client:
            for page_id, slug in pairs:
                ppn = known.get(page_id, page_id)
                html = client.get_detail_html(page_id, slug)
                if not html:
                    continue
                rec = parse_detail(html, ppn=ppn)
                if rec:
                    old = raw.get(store, ppn)
                    merged = _merge(old, rec) if old else rec
                    if rec.get("ereader") is not None:
                        merged["ereader"] = rec["ereader"]
                    raw.put(store, merged)
                    raw.put_detail(store, ppn, html)
                    n += 1
                    if n % 50 == 0:
                        logger.info(f"  …{n} detail records")
                if limit and n >= limit:
                    break
    logger.info(f"Harvested {n} detail record(s) into the store")


# --------------------------------------------------------------------------- #
# incremental sync (efficient updates)
# --------------------------------------------------------------------------- #
_SIG_FIELDS = ("title", "author", "year", "publisher", "format", "summary")


def _sig(rec: dict) -> tuple:
    return tuple(rec.get(f) for f in _SIG_FIELDS)


def sync(rate: float, min_pages: int = 300, streak_stop: int = 120) -> None:
    """Pick up new / changed titles cheaply by paging newest-by-license first
    and stopping once we hit a long run of already-known unchanged records.

    Known titles only prove that the rest is known too if the previous sync got
    that far. One that was cut off left a gap behind the titles it did store, so
    ``SYNC_MARKER`` records how far it got. The next one reads at least to there
    (and at least ``min_pages``), and only then starts counting known titles."""
    state = read_json(SYNC_MARKER, default={}) or {}
    floor = 0 if state.get("finished_at") else max(min_pages, state.get("cut_off_at", 0))
    shifted = floor
    if floor:
        logger.warning(f"vorige sync is niet afgerond, deze leest minstens {floor} pagina's")
    with closing(_store()) as store:
        new = updated = streak = 0
        with Client(per_second=rate) as client:
            page = 1
            while page <= PAGE_CAP and (page <= shifted or streak < streak_stop):
                write_json(SYNC_MARKER, {"cut_off_at": max(page, shifted)})
                recs = _newest(client, page)
                if not recs:
                    # Nothing further can be read, so this sync is as finished as
                    # it can be: failing would only repeat the same scan tomorrow.
                    logger.warning(f"sync: de lijst eindigt na pagina {page - 1}, oudere "
                                   "nieuwe titels kunnen ontbreken")
                    break
                for r in recs:
                    old = raw.get(store, r["ppn"])
                    if old is not None:
                        merged = _merge(old, r)
                        # A removed-marked title showing up in a listing is news even
                        # when its fields didn't change: it came back. Counting it in
                        # the unchanged streak would treat the ghost as evidence to
                        # stop looking; put(live=True) clears the stamp instead.
                        if _sig(old) == _sig(merged) and not old.get("removed_at"):
                            raw.note_listed(store, r["ppn"])
                            streak += 1
                            continue
                        raw.put(store, merged, live=True)
                        updated += 1
                    else:
                        raw.put(store, r, live=True)
                        new += 1
                    streak = 0
                # Titles added since the cut pushed what it missed further down.
                if page <= shifted:
                    shifted = floor + math.ceil(new / len(recs)) if floor else 0
                    streak = 0
                page += 1
    if page > PAGE_CAP:
        logger.error(f"sync: gestopt op pagina {PAGE_CAP}, oudere nieuwe titels kunnen ontbreken")
    write_json(SYNC_MARKER, {"finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    logger.info(f"sync: +{new} new, {updated} updated (scanned {page - 1} pages)")


def _stamp_removed(store: sqlite3.Connection, missing: set[str], live: int,
                   max_frac: float | None = None) -> bool:
    """Mark titles removed, unless there are implausibly many. Real removals are a
    trickle, and a large batch is a fault until a human says otherwise
    (``OBC_REMOVAL_MAX_FRAC``)."""
    if max_frac is None:
        max_frac = float(os.environ.get("OBC_REMOVAL_MAX_FRAC", "0.05"))
    if live >= 1000 and len(missing) > max_frac * live:
        sample = ", ".join(sorted(missing)[:5])
        logger.error(
            f"weiger {len(missing)} van {live} live records als verwijderd "
            f"te stempelen (>{max_frac:.0%}; o.a. {sample}) — dat is een "
            "enumeratie-gat, geen massaverwijdering; zet OBC_REMOVAL_MAX_FRAC "
            "hoger als het echt zo is")
        return False
    raw.mark_removed(store, missing)
    return True


def mark_removed(seen: set[str], max_frac: float | None = None) -> set[str]:
    """Stamp ``removed_at`` on records the catalog no longer lists (the UI hides them).

    Only ever called with a ``seen`` set that covers the whole catalog. Concluding
    "absent from this run, therefore gone" from a partial enumeration marks the
    entire catalog removed, and the next normalize then drops it — which is
    precisely what a leftover checkpoint used to cause.

    The completeness gate upstream can still be fooled (a soft-200 that parses as
    an empty page, a facet value missing from LANGS), so :func:`_stamp_removed`
    refuses implausible volumes too.
    """
    store = _store()
    # Fresh candidates against currently-live rows: measured against *all* known
    # rows, every historical removal counts again each run, and once history
    # crosses the threshold no new removal would ever be stamped.
    live = raw.live_ppns(store)
    missing = live - seen
    stamped = _stamp_removed(store, missing, len(live), max_frac)
    store.close()
    if not stamped:
        return set()
    logger.info(f"{len(seen)} live, {len(missing)} newly marked removed")
    return missing


# --------------------------------------------------------------------------- #
# cli
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="obc scrape")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--full", action="store_true",
                     help="complete catalog enumeration + e-reader flags (default)")
    src.add_argument("--ereader", action="store_true",
                     help="only refresh the e-reader-available PPN set")
    src.add_argument("--genres", action="store_true",
                     help="only refresh genre tags (via subject facets)")
    src.add_argument("--recent", action="store_true",
                     help="only refresh the recently-added ranking")
    src.add_argument("--sync", action="store_true",
                     help="incremental: pick up new/changed titles (newest first)")
    src.add_argument("--browse", action="store_true",
                     help="the --full listing walk alone (no e-reader/genre/recency "
                          "passes): re-signs every cover, detects removals")
    src.add_argument("--from-file", type=Path, help="detail pages from a URL list")
    src.add_argument("--details", action="store_true",
                     help="fetch the detail page for every record still missing "
                          "something it provides (ISBN, genres, narrator, "
                          "e-reader flag, cross-links)")
    src.add_argument("--covers", action="store_true",
                     help="refresh expiring cover URLs via detail pages (at most 1 req/s)")
    p.add_argument("--formats", default="ebook,audiobook",
                   help="comma list: ebook,audiobook")
    p.add_argument("--rate", type=float, default=3.0, help="requests/second")
    p.add_argument("--limit", type=int, default=None,
                   help="maximum records for --from-file, --details or --covers")
    args = p.parse_args(argv)
    names = [f.strip() for f in args.formats.split(",") if f.strip()]
    unknown = [n for n in names if n not in FORMATS]
    if unknown:
        # Dropping a typo silently would quietly narrow the run instead
        p.error(f"onbekend formaat: {', '.join(unknown)} "
                f"(kies uit: {', '.join(FORMATS)})")
    formats = names

    try:
        if args.from_file:
            harvest_details(enumerate_from_file(args.from_file), args.rate, args.limit)
        elif args.details:
            details(args.rate, args.limit)
        elif args.covers:
            return covers(args.rate, args.limit)
        elif args.ereader:
            with Client(per_second=args.rate) as client:
                collect_ereader(client)
        elif args.genres:
            with Client(per_second=args.rate) as client:
                collect_genres(client)
        elif args.recent:
            with Client(per_second=args.rate) as client:
                collect_recent(client)
        elif args.sync:
            sync(args.rate)
        else:  # --full (default) or --browse
            walk(formats, args.rate, side_passes=not args.browse)
    except Blocked as e:
        logger.error(f"Scrape gestopt: de bibliotheek weigert het verzoek ({e})")
        return 1
    except (UnreadableResults, NotAResultsPage) as e:
        logger.error(f"Scrape gestopt: de zoekpagina is niet te lezen ({e})")
        return 1
    except httpx.HTTPError as e:
        logger.error(f"Scrape gestopt: ophalen mislukt ({e})")
        return 1
    return 0


def _all_cells_walked() -> bool:
    """Whether every browse cell of every format ran to its end, in this run or
    in the one it resumed (the checkpoint expires within a day).

    That, not ``complete``, is what says every cover was re-signed. A cell that
    fell short of its claimed count still reached its end and still counts:
    gating on ``complete`` would turn a persistent partition hole into a full
    walk every night. A cell that *failed* does not: its tail kept the old
    signatures, so the next refresh walks again, resuming at that cell.
    """
    cells = {f"all:{fmt}:{taal}" for fmt in FORMATS for taal in LANGS}
    return cells <= _load_done()


def walk(formats: list[str], rate: float, *, side_passes: bool = True) -> None:
    """Walk every listing, merge each row into the store, then conclude removals.

    A complete walk also re-signs every cover URL (see :func:`_merge`). ``--full``
    adds the e-reader, genre and recency passes; ``--browse`` (``side_passes``
    off) is the walk alone, which is what the refresh schedules.
    """
    # `seen` starts empty and collects what *this run* enumerates, which is
    # what makes removal detection possible: it used to be seeded with every
    # PPN already on disk, so "on disk but not in the catalog" was empty by
    # construction and a separate --reconcile pass had to re-walk the whole
    # catalog to answer the same question.
    seen: set[str] = set()
    with closing(_store()) as store:
        logger.info(f"Full enumeration of {formats}")

        def on_record(rec: dict) -> None:
            # merge, never overwrite: a browse row carries the listing fields only,
            # and writing it over a record would drop the ISBN, genres and
            # cross-links its detail page put there. live=True: a listing row is
            # proof the catalog carries the title, which un-marks a removal.
            old = raw.get(store, rec["ppn"])
            raw.put(store, _merge(old, rec) if old else rec, live=True)

        with Client(per_second=rate) as client:
            res = browse_all(client, formats, seen, on_record)
            if side_passes:
                collect_ereader(client)
                collect_genres(client)
                try:
                    collect_recent(client)
                except (httpx.HTTPError, Blocked, NotAResultsPage, UnreadableResults) as e:
                    # not worth losing the finished walk over
                    logger.error(f"volgorde van nieuwste titels niet bijgewerkt: {e}")
    whole = set(formats) == set(FORMATS)
    # Ways this run's `seen` can fail to be (provably) the whole catalog,
    # each of which would mark good records removed: a resumed run skipped
    # the cells the previous one finished, --formats narrowed the
    # enumeration to part of the catalog (with `ebook` alone, every
    # audiobook is "missing"), or a cell enumerated fewer records than the
    # site claims it holds.
    if res.removal_safe and whole:
        mark_removed(seen)
    else:
        logger.info("partial enumeration — not checking for removed titles")
    if _all_cells_walked():
        write_json(WALK_MARKER, {"at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    done = _store()
    logger.info(f"Done. {raw.count(done)} records, "
                f"{raw.detail_count(done)} with a stored page")
    done.close()


if __name__ == "__main__":
    sys.exit(main())
