"""Tests for the unattended harvest code (obc.scrape).

Everything runs against a FakeClient — no network — with the module-level data
paths monkeypatched to a tmp dir per test. The checkpoint tests below pin the C1
fix at its source: a completed run must not leave its checkpoint behind, because
the next run would then enumerate nothing and wipe the catalog.
"""

from __future__ import annotations

import json
import re
import runpy
import sys
from datetime import date

import httpx
import pytest

from obc import scrape
from obc.client import Client
from obc.listing import NotAResultsPage, UnreadableResults
from obc.util import read_json


def _listing_html(rows: list[tuple[str, str]]) -> str:
    """Minimal ``ul.rich-list`` page parse_listing understands.

    Empty rows give the page *past* the last one, and that is shaped like the
    real thing: the live site drops the whole results block there and returns
    site chrome under ``<title>Zoekresultaten</title>``. This helper used to
    emit an empty ``<ul class="rich-list">`` instead — a page the real server
    never sends — so every test passed while the live walk treated the ordinary
    end of pagination as a blocked page and failed every cell.
    """
    if not rows:
        return "<html><head><title>Zoekresultaten</title></head><body></body></html>"
    items = "".join(
        f'<li><a class="image-link" href="/catalogus/{ppn}/{slug}">t</a></li>'
        for ppn, slug in rows
    )
    return ('<html><head><title>Zoekresultaten</title></head><body>'
            f'<ul class="rich-list">{items}</ul></body></html>')


def _rich_listing_html(items: list[dict]) -> str:
    """Like _listing_html but with optional title/auteur/summary spans, so sync's
    merge/signature logic has real fields to compare. Empty -> the same
    past-the-end page the live site serves (see _listing_html)."""
    if not items:
        return _listing_html([])
    lis = []
    for it in items:
        parts = [f'<a class="image-link" href="/catalogus/{it["ppn"]}/{it["slug"]}">t</a>']
        if it.get("title"):
            parts.append(f'<span class="title">{it["title"]}</span>')
        if it.get("author"):
            parts.append(f'<span class="creator">{it["author"]}</span>')
        if it.get("summary"):
            parts.append(f'<p class="maintext">{it["summary"]}</p>')
        if it.get("cover"):
            src = it["cover"].replace("&", "&amp;")
            parts.append(f'<img class="cover" src="{src}">')
        lis.append(f"<li>{''.join(parts)}</li>")
    return ('<html><head><title>Zoekresultaten</title></head><body>'
            f'<ul class="rich-list">{"".join(lis)}</ul></body></html>')


class FakeClient:
    """Stub for obc.client.Client. Returns the same rows on page 1 of every query
    and an empty page afterwards, logging each call. Works both as a context
    manager (``with Client(...)``) and passed in directly."""

    def __init__(self, rows: list[tuple[str, str]] | None = None):
        self.rows = rows or []
        self.calls: list[tuple[dict, int]] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_listing_html(self, params: dict, page: int = 1) -> str:
        self.calls.append((dict(params), page))
        return _listing_html(self.rows if page == 1 else [])


def _seed_records(_unused, rows: list[tuple[str, str]]) -> None:
    """Put bare records in the store, as a browse pass would."""
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    for ppn, slug in rows:
        raw.put(conn, {"ppn": ppn, "slug": slug})
    conn.close()


def _stored(ppn: str) -> dict | None:
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    try:
        return raw.get(conn, ppn)
    finally:
        conn.close()


@pytest.fixture
def paths(tmp_path, monkeypatch):
    """Point scrape's data paths at a tmp dir; return the tmp dir."""
    monkeypatch.setattr(scrape, "CHECKPOINT", tmp_path / "checkpoint.json")
    monkeypatch.setattr(scrape, "EREADER_FILE", tmp_path / "ereader.json")
    monkeypatch.setattr(scrape, "GENRES_FILE", tmp_path / "genres.json")
    monkeypatch.setattr(scrape, "RECENT_FILE", tmp_path / "recent.json")
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.setattr(scrape, "WALK_MARKER", tmp_path / "last_walk.json")
    monkeypatch.setattr(scrape, "SYNC_MARKER", tmp_path / "last_sync.json")
    return tmp_path


def _all_keys(tag: str, formats) -> set[str]:
    return {f"{tag}:{fmt}:{taal}" for fmt in formats for taal in scrape.LANGS}


def test_a_completed_checkpoint_is_cleared_before_the_walk(paths):
    # C1, at the source. The checkpoint exists so an *interrupted* run can resume.
    # A namespace already covering every cell means the last run finished, so the
    # next one must start fresh — otherwise it skips everything and concludes the
    # catalog is empty. Clearing it on the way *out* is not the same thing: the run
    # that meets a stale checkpoint still does nothing, which is exactly what a
    # June checkpoint did to the first real run of this store.
    fake = FakeClient([("001", "a"), ("002", "b")])
    scrape._save_done(_all_keys("all", scrape.FORMATS))
    seen: set[str] = set()

    assert scrape.browse_all(fake, list(scrape.FORMATS), seen,
                             lambda r: None).complete is True
    assert seen == {"001", "002"}          # it really did enumerate


def test_an_interrupted_run_still_resumes(paths):
    # the other half of the contract: cells a killed run finished are not redone,
    # and the run reports itself incomplete so nothing may be called removed.
    fake = FakeClient([("001", "a")])
    scrape._save_done({"all:ebook:dut"})
    seen: set[str] = set()

    res = scrape.browse_all(fake, list(scrape.FORMATS), seen, lambda r: None)
    assert res.complete is False and res.removal_safe is False
    assert not any(p == {"q": "*", "type": "E-book", "taal": "dut"}
                   for p, _page in fake.calls)


def _full_run(monkeypatch, rows, argv):
    """Drive the --full path with a FakeClient and the side-file passes stubbed."""
    monkeypatch.setattr(scrape, "Client", lambda **kw: FakeClient(rows))
    for name in ("collect_ereader", "collect_genres", "collect_recent"):
        monkeypatch.setattr(scrape, name, lambda client: None)
    scrape.main(argv)


def test_a_resumed_full_run_marks_nothing_removed(paths, monkeypatch):
    # A run that skipped cells has seen only part of the catalog, so "in the store
    # but not seen" is not evidence of removal. Marking it anyway wipes the catalog
    # on the next normalize — the failure the old --reconcile pass was written
    # around, now unexpressible: the stamp is gated on browse_all reporting
    # completeness.
    rows = [("001", "a"), ("002", "b")]
    _seed_records(None, [*rows, ("003", "gone")])
    scrape._save_done({"all:ebook:dut"})

    _full_run(monkeypatch, rows, ["--full"])

    assert "removed_at" not in _stored("003")


def test_a_narrowed_full_run_marks_nothing_removed(paths, monkeypatch):
    # --formats ebook enumerates no audiobooks, so every audiobook in the store is
    # "missing" from a run that was never looking for one.
    rows = [("001", "a")]
    _seed_records(None, [*rows, ("002", "an-audiobook")])

    _full_run(monkeypatch, rows, ["--full", "--formats", "ebook"])

    assert "removed_at" not in _stored("002")


def test_a_full_run_keeps_what_the_detail_pass_added(paths, monkeypatch):
    # a browse row carries the listing fields only; writing it over a record would
    # drop the ISBN and the cross-links that decide work identity
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "isbn": "978",
                   "related_ppns": ["002"]})
    conn.close()

    _full_run(monkeypatch, [("001", "a")], ["--full"])

    rec = _stored("001")
    assert rec["isbn"] == "978" and rec["related_ppns"] == ["002"]


def test_a_complete_enumeration_marks_what_the_catalog_dropped(paths):
    rows = [("001", "a"), ("002", "b")]
    _seed_records(None, [*rows, ("003", "gone")])
    fake = FakeClient(rows)
    seen: set[str] = set()

    assert scrape.browse_all(fake, list(scrape.FORMATS), seen,
                             lambda r: None).removal_safe is True
    assert scrape.mark_removed(seen) == {"003"}

    assert _stored("003")["removed_at"]
    assert "removed_at" not in _stored("001")


def test_a_full_run_resurrects_a_title_that_came_back(paths, monkeypatch):
    # The stamp used to be permanent: put() never touched removed_at, so a title
    # marked removed by one bad run stayed dropped by normalize forever — the 84
    # pre-1900 titles stayed invisible even after the year-floor fix. A listing
    # row is proof the catalog carries the title again.
    from obc import raw

    rows = [("001", "a")]
    _seed_records(None, rows)
    conn = raw.connect(scrape.RAW_DB)
    raw.mark_removed(conn, {"001"})
    conn.close()
    assert _stored("001")["removed_at"]

    _full_run(monkeypatch, rows, ["--full"])

    assert "removed_at" not in _stored("001")


def test_sync_resurrects_and_does_not_count_ghosts_in_the_streak(paths, monkeypatch):
    # A removed-marked title in the sync listing is news even when its fields are
    # unchanged; counting it in the early-stop streak treats the ghost as
    # evidence to stop looking.
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "title": "Terug"})
    raw.mark_removed(conn, {"001"})
    conn.close()

    monkeypatch.setattr(scrape, "Client", lambda **kw: _OnePageClient(
        [{"ppn": "001", "slug": "a", "title": "Terug"}]))
    scrape.sync(rate=99)

    assert "removed_at" not in _stored("001")


def test_reparse_does_not_resurrect_removed_titles(paths, monkeypatch):
    # reparse walks *stored* pages, including those of genuinely removed titles —
    # an offline pass is not evidence the catalog carries the title again.
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a"})
    raw.put_detail(conn, "001", "<html>x</html>")
    raw.mark_removed(conn, {"001"})
    conn.close()

    monkeypatch.setattr(scrape, "parse_detail",
                        lambda html, ppn: {"ppn": ppn, "isbn": "979"})
    scrape.reparse()

    assert _stored("001")["removed_at"]


def test_mark_removed_refuses_implausible_volumes(paths):
    # The completeness gate can be fooled (soft-200s, a facet value missing from
    # LANGS); this end refuses volumes that smell like an enumeration hole.
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    for i in range(1000):
        raw.put(conn, {"ppn": str(i), "slug": "s"})
    conn.close()
    seen = {str(i) for i in range(900)}  # 10% suddenly "gone"

    assert scrape.mark_removed(seen) == set()
    assert "removed_at" not in _stored("999")
    # an explicit override (the operator says it really happened) still works
    assert len(scrape.mark_removed(seen, max_frac=0.5)) == 100
    assert _stored("999")["removed_at"]


def test_mark_removed_threshold_ignores_historical_removals(paths):
    # The guard measures fresh candidates against *live* rows. Measured against
    # all known rows, history counts again every run: once cumulative removals
    # crossed the threshold, no new removal would ever be stamped again.
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    for i in range(1000):
        raw.put(conn, {"ppn": str(i), "slug": "s"})
    raw.mark_removed(conn, {str(i) for i in range(60)})  # 6% history
    conn.close()

    seen = {str(i) for i in range(60, 999)}  # one live title newly missing
    assert scrape.mark_removed(seen) == {"999"}
    assert _stored("999")["removed_at"]


def test_mark_removed_keeps_the_original_removal_date(paths):
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a"})
    raw.mark_removed(conn, {"001"})
    first = raw.get(conn, "001")["removed_at"]
    import time as _time
    _time.sleep(1.1)
    raw.mark_removed(conn, {"001"})  # every complete run re-reports the full set
    assert raw.get(conn, "001")["removed_at"] == first
    conn.close()


def test_a_broken_listing_page_leaves_the_cell_open(paths):
    # A soft-200 (maintenance page, block interstitial) used to parse as an empty
    # page: the cell was checkpointed as done, the walk looked complete, and
    # everything unseen was marked removed. Now the cell stays open and the run
    # reports itself incomplete.
    class BrokenClient(FakeClient):
        def get_listing_html(self, params, page=1):
            return "<html><body>Er is een storing</body></html>"

    seen: set[str] = set()
    res = scrape.browse_all(BrokenClient(), ["ebook"], seen, lambda r: None)
    assert res.complete is False and res.removal_safe is False
    assert scrape._load_done() == set()


def _total_html(rows, total):
    if not rows:   # past the last page the site states no count
        return _listing_html([])
    return (f'<p class="totalresults">Resultaat 1 - {len(rows)} '
            f'<span class="additional">(van {total})</span></p>'
            + _listing_html(rows))


def test_a_cell_that_falls_short_of_its_claim_is_incomplete(paths, monkeypatch):
    # The page says "(van 100)" but the walk enumerated 2: a partition hole
    # (the pre-1900 shape). The run must not conclude removals from that.
    monkeypatch.setattr(scrape, "LANGS", ["dut"])

    class ClaimClient(FakeClient):
        def get_listing_html(self, params, page=1):
            rows = [("001", "a"), ("002", "b")] if page == 1 else []
            return _total_html(rows, 100)

    seen: set[str] = set()
    res = scrape.browse_all(ClaimClient(), ["ebook"], seen, lambda r: None)
    assert res.complete is False and res.removal_safe is False


def test_a_shortfall_within_drift_noise_still_blocks_removals(paths, monkeypatch):
    # 100 of the claimed 101: within the diagnostics tolerance (no error logged,
    # the walk counts as complete), but "absent from this walk" is now unproven
    # for at least one live title — removals may not be concluded from it.
    monkeypatch.setattr(scrape, "LANGS", ["dut"])

    class NearClient(FakeClient):
        def get_listing_html(self, params, page=1):
            rows = ([(f"{i:03}", "s") for i in range(100)]
                    if page == 1 and "taal" in params else [])
            return _total_html(rows, 101 if "taal" in params else 100)

    seen: set[str] = set()
    res = scrape.browse_all(NearClient(), ["ebook"], seen, lambda r: None)
    assert res.complete is True
    assert res.removal_safe is False


def test_a_language_missing_from_langs_is_detected(paths, monkeypatch):
    # The unfiltered format count exceeds the sum of the taal cells: a language
    # the library added that LANGS doesn't know about — a permanent hole unless
    # someone is told.
    monkeypatch.setattr(scrape, "LANGS", ["dut"])

    class LangClient(FakeClient):
        def get_listing_html(self, params, page=1):
            rows = [("001", "a")] if page == 1 else []
            total = 1 if "taal" in params else 50
            return _total_html(rows, total)

    seen: set[str] = set()
    assert scrape.browse_all(LangClient(), ["ebook"], seen,
                             lambda r: None).complete is False


def test_collect_ereader_keeps_prior_set_when_resumed(paths):
    # A resumed run skipped cells and so misses their e-books; overwriting the
    # side-file with that partial set would zero the flag on all of them.
    from obc.util import write_json

    write_json(paths / "ereader.json", ["007"])
    scrape._save_done({"er:ebook:dut"})  # an interrupted run finished one cell

    assert scrape.collect_ereader(FakeClient([("001", "a")])) == {"007"}
    assert json.loads((paths / "ereader.json").read_text(encoding="utf-8")) == ["007"]


def test_collect_ereader_rerun_reenumerates(paths):
    # the e-reader pass writes its file only at the very end, so a run that
    # enumerated nothing would write an empty ereader.json and zero the flag on
    # every e-book. Running it twice must give the same answer twice.
    fake = FakeClient([("001", "a"), ("005", "e")])

    assert scrape.collect_ereader(fake) == {"001", "005"}
    assert scrape.collect_ereader(fake) == {"001", "005"}

    written = json.loads((paths / "ereader.json").read_text(encoding="utf-8"))
    assert set(written) == {"001", "005"}


# --------------------------------------------------------------------------- #
# enumerate_from_file (pure function)
# --------------------------------------------------------------------------- #
def test_enumerate_from_file_url_lines(tmp_path):
    p = tmp_path / "urls.txt"
    p.write_text(
        "https://www.onlinebibliotheek.nl/catalogus/123/mijn-boek\n"
        "\n"
        "geen match op deze regel\n", encoding="utf-8")
    assert list(scrape.enumerate_from_file(p)) == [("123", "mijn-boek")]


def test_enumerate_from_file_ppn_slug_lines(tmp_path):
    p = tmp_path / "pairs.txt"
    p.write_text("123, mijn-boek\n456,ander-boek\n", encoding="utf-8")
    assert list(scrape.enumerate_from_file(p)) == [("123", "mijn-boek"), ("456", "ander-boek")]


def test_enumerate_from_file_json_array(tmp_path):
    p = tmp_path / "recs.json"
    p.write_text(json.dumps([
        {"ppn": "1", "slug": "een"},
        {"url": "https://x/catalogus/2/twee"},
        {"nothing": "useful"},
    ]), encoding="utf-8")
    assert list(scrape.enumerate_from_file(p)) == [("1", "een"), ("2", "twee")]


# --------------------------------------------------------------------------- #
# _paginate
# --------------------------------------------------------------------------- #
def test_paginate_dedups_and_stops_on_empty_page():
    fake = FakeClient([("1", "a"), ("2", "b"), ("1", "a")])  # dup within the page
    seen: set[str] = set()
    got: list[str] = []
    last, total = scrape._paginate(fake, {"q": "*"},
                                   lambda r: got.append(r["ppn"]), seen)
    assert got == ["1", "2"]          # duplicate PPN skipped via `seen`
    assert last == 1                  # page 1 had results, page 2 was empty
    assert total is None              # bare test pages claim no count
    assert [pg for _, pg in fake.calls] == [1, 2]


def test_paginate_respects_max_page():
    class AlwaysClient:
        def __init__(self):
            self.pages: list[int] = []

        def get_listing_html(self, params, page=1):
            self.pages.append(page)
            return _listing_html([(f"{page}01", "s")])  # every page has a fresh row

    c = AlwaysClient()
    last, _ = scrape._paginate(c, {"q": "*"}, lambda r: None, set(), max_page=3)
    assert last == 3
    assert c.pages == [1, 2, 3]


# --------------------------------------------------------------------------- #
# browse_all resume (the legitimate behavior step 4 preserved)
# --------------------------------------------------------------------------- #
def test_a_stale_checkpoint_is_ignored_and_cleared(paths):
    """Resume state is only meaningful while a run is still going.

    The live machine carried a checkpoint from 4 July holding every
    ``all:ebook:*`` cell and no audiobook one — the partial state of an
    interrupted run. The "clear when the namespace is complete" rule never
    matched it, so every --full for a month walked audiobooks only, called itself
    incomplete, and never re-enumerated a single e-book.
    """
    import os as _os
    import time as _time

    stale = {f"all:ebook:{taal}" for taal in scrape.LANGS}
    scrape._save_done(stale)
    old = _time.time() - 40 * 24 * 3600
    _os.utime(scrape.CHECKPOINT, (old, old))

    assert scrape._load_done() == set()
    assert json.loads(scrape.CHECKPOINT.read_text(encoding="utf-8")) == []

    # …and a run that meets it walks every cell instead of skipping the e-books
    fake = FakeClient([("1", "a")])
    seen: set[str] = set()
    scrape.browse_all(fake, list(scrape.FORMATS), seen, lambda r: None)
    assert {p.get("type") for p, _page in fake.calls} == {"E-book",
                                                          "Digitaal_luisterboek"}


def test_a_recent_partial_checkpoint_still_resumes(paths):
    # the other half: state from a run interrupted minutes ago is exactly what
    # the checkpoint is for, and must survive.
    scrape._save_done({"all:ebook:dut"})
    assert scrape._load_done() == {"all:ebook:dut"}


def test_browse_all_says_which_cells_it_skips(paths):
    # Without this the log of a narrowed run is indistinguishable from a full
    # one, which is how a month of e-book-less harvests went unnoticed.
    messages: list[str] = []
    from obc.log import logger as _logger
    sink = _logger.add(lambda m: messages.append(str(m)), level="WARNING")
    try:
        scrape._save_done({"all:ebook:dut"})
        scrape.browse_all(FakeClient([("1", "a")]), ["ebook"], set(), lambda r: None)
    finally:
        _logger.remove(sink)
    assert any("overgeslagen" in m and "all:ebook:dut" in m for m in messages)


def test_browse_all_skips_cells_already_in_checkpoint(paths):
    # a partial namespace is an interrupted run: those cells are not walked again
    fake = FakeClient([("1", "a")])
    skipped = {f"all:ebook:{taal}" for taal in scrape.LANGS}
    scrape._save_done(skipped)
    seen: set[str] = set()

    scrape.browse_all(fake, list(scrape.FORMATS), seen, lambda r: None)

    asked = {p.get("type") for p, _page in fake.calls}
    assert asked == {"Digitaal_luisterboek"}   # every e-book cell was resumed-as-done


# --------------------------------------------------------------------------- #
# sync
# --------------------------------------------------------------------------- #
class _OnePageClient:
    """Rich listing on page 1, empty afterwards (pagination stops naturally)."""

    def __init__(self, items: list[dict]):
        self.items = items

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_listing_html(self, params, page=1):
        return _rich_listing_html(self.items if page == 1 else [])


class _RepeatClient:
    """Same rows on EVERY page, so pagination only stops via streak_stop."""

    def __init__(self, rows: list[tuple[str, str]]):
        self.rows = rows
        self.calls: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_listing_html(self, params, page=1):
        self.calls.append(page)
        return _listing_html(self.rows)


def test_sync_writes_new_and_merge_preserves_old_fields(paths, monkeypatch):
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "title": "Oud", "isbn": "978"})
    conn.close()

    class SyncClient(FakeClient):
        def get_listing_html(self, params, page=1):
            self.calls.append((dict(params), page))
            if page > 1:
                return _rich_listing_html([])
            return _rich_listing_html([
                {"ppn": "001", "slug": "a", "title": "Nieuw"},
                {"ppn": "009", "slug": "i", "title": "Onbekend"}])

    monkeypatch.setattr(scrape, "Client", lambda **kw: SyncClient())
    scrape.sync(rate=99)

    changed = _stored("001")
    assert changed["title"] == "Nieuw"      # the listing refreshes what it knows
    assert changed["isbn"] == "978"         # and leaves the detail fields alone
    assert _stored("009")["title"] == "Onbekend"


def test_an_unchanged_title_in_the_sync_listing_is_not_missing(paths, monkeypatch):
    from obc import raw
    _seed_records(None, [("11", "s1")])
    conn = raw.connect(scrape.RAW_DB)
    raw.note_page_miss(conn, "11", 0)
    conn.commit()
    monkeypatch.setattr(scrape, "Client", lambda *a, **k: _RepeatClient([("11", "s1")]))
    scrape.sync(3.0, min_pages=1, streak_stop=1)
    assert raw.long_missing(conn, 1, 1) == set()
    conn.close()


def test_a_title_hidden_while_the_sync_reads_its_listing_comes_back(paths, monkeypatch):
    # The cover pass can stamp a title between the sync's read and its next step.
    from obc import raw
    _seed_records(None, [("11", "s1")])
    real = raw.get

    def get_then_hide(conn, ppn):
        rec = real(conn, ppn)
        other = raw.connect(scrape.RAW_DB)
        raw.mark_removed(other, [ppn])
        other.close()
        return rec

    monkeypatch.setattr(raw, "get", get_then_hide)
    monkeypatch.setattr(scrape, "Client", lambda *a, **k: _RepeatClient([("11", "s1")]))
    scrape.sync(3.0, min_pages=1, streak_stop=1)
    monkeypatch.setattr(raw, "get", real)
    stored = _stored("11")
    assert stored and not stored.get("removed_at")


def test_sync_stops_after_streak_of_unchanged(paths, monkeypatch):
    records = paths / "records"
    records.mkdir(parents=True, exist_ok=True)
    # two records whose signature the (field-less) listing rows won't change
    for ppn in ("11", "22"):
        (records / f"{ppn}.json").write_text(json.dumps(
            {"ppn": ppn, "slug": ppn, "title": f"T-{ppn}", "format": "ebook"}),
            encoding="utf-8")

    scrape.SYNC_MARKER.write_text('{"finished_at": "x"}')
    client = _RepeatClient([("11", "s1"), ("22", "s2")])  # unchanged, on every page
    monkeypatch.setattr(scrape, "Client", lambda *a, **k: client)

    scrape.sync(3.0, streak_stop=3)

    # It halts on the unchanged streak, not on the page cap or an empty page: only a
    # couple of pages are fetched even though the client would serve them forever.
    assert len(client.calls) <= 3


# --------------------------------------------------------------------------- #
# --details (the pass that replaced --enrich + --relink)
# --------------------------------------------------------------------------- #
def test_details_stamps_and_keeps_what_it_fetched(paths, monkeypatch):
    from obc import raw

    _seed_records(None, [("001", "a")])
    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "002", "slug": "b"})
    raw.put_detail(conn, "002", "<html>already have this one</html>")
    conn.close()

    fetched = []

    class DetailClient(FakeClient):
        def get_detail_html(self, ppn, slug):
            fetched.append(ppn)
            return f"<html>{ppn}</html>"

    monkeypatch.setattr(scrape, "Client", lambda **kw: DetailClient())
    monkeypatch.setattr(scrape, "parse_detail",
                        lambda html, ppn: {"ppn": ppn, "isbn": "979", "ereader": 0})
    scrape.details(rate=99)

    assert fetched == ["001"]                    # 002 already has its page
    rec = _stored("001")
    assert rec["isbn"] == "979" and rec["detail_at"]
    # _merge keeps truthy values only, so an app-only e-book (ereader=0) would
    # lose the flag rather than record it
    assert rec["ereader"] == 0
    # and the page itself is kept, so this fetch never has to happen again
    conn = raw.connect(scrape.RAW_DB)
    assert raw.detail_html(conn, "001") == "<html>001</html>"
    conn.close()




def test_reading_records_leaves_the_pages_on_disk(paths):
    """A record read must not drag its page along.

    The page is 86% of the store — 708 MB against 114 MB of records — and no
    reader of a record ever looks at it. `SELECT *` still pulled it off disk,
    which put 1.6 GB through the page cache per normalize (the store is walked
    twice) on a machine with 132 MB of cache and a 593 MB catalog to serve. The
    live symptom was a nightly rebuild making every aggregate page take 20s.
    """
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "title": "De Ontdekking"})
    raw.put_detail(conn, "001", "<html>" + "x" * 100_000 + "</html>")

    assert "detail_html" not in raw._COLS   # not in the projection at all
    assert raw.get(conn, "001")["title"] == "De Ontdekking"
    assert next(raw.iter_records(conn))["title"] == "De Ontdekking"
    # …and the page is still there for the one reader that does want it
    assert raw.detail_html(conn, "001").startswith("<html>")


def test_the_year_split_reaches_the_classics():
    """`jaar` is the *original* publication year, not the edition's.

    So Moby Dick sits under 1851 and Couperus under 1889, and a range starting at
    1900 put them in no cell at all — reachable only by whatever the maker-sort
    window happened to catch. That silently lost 84 titles from the live catalog,
    found only by comparing against an older copy that no longer exists.

    Only Dutch is split by year (every other language fits under the 10k cap and
    is walked whole), which is why the loss was 88 Dutch titles and one English.

    The ceiling is asserted against the clock, not against a literal. A literal
    was what let the old upper bound rot: `>= 2027` stays true forever, so the
    test would have kept passing through the same loss at the other end.
    """
    assert 1851 in scrape.YEARS, "Moby Dick"
    assert 1889 in scrape.YEARS, "Couperus, Eline Vere"
    assert 1605 in scrape.YEARS, "Don Quijote"
    assert max(scrape.YEARS) >= date.today().year + 1  # and still covers new licences


# --------------------------------------------------------------------------- #
# raw store locking
# --------------------------------------------------------------------------- #
def _hold_write_lock(store, hold_s: float):
    """Run a writer that holds raw.db's write lock for ``hold_s``, in its own
    thread (a sqlite connection belongs to the thread that made it). Returns
    (thread, holding-event)."""
    import threading
    import time as _time

    from obc import raw

    holding = threading.Event()

    def hold():
        c = raw.connect(store)
        c.execute("BEGIN EXCLUSIVE")
        c.execute("INSERT INTO records (ppn, record, first_seen) "
                  "VALUES ('held', '{}', 'now')")
        holding.set()
        _time.sleep(hold_s)
        c.commit()
        c.close()

    t = threading.Thread(target=hold)
    t.start()
    assert holding.wait(5), "writer never took the lock"
    return t, holding


def test_a_second_writer_waits_instead_of_killing_the_harvest(tmp_path):
    """Two writers on raw.db is a normal state: the daily refresh syncs inside the
    web machine while an operator runs a full walk over the same volume. Both
    commit per record, so the lock is held for a moment — but on the driver's 5s
    default one such moment ended a multi-hour harvest outright with "database is
    locked", from the very first cell.
    """
    from obc import raw

    store = tmp_path / "raw.db"
    raw.connect(store).close()
    t, _ = _hold_write_lock(store, 0.5)

    other = raw.connect(store)          # blocks on the lock, then proceeds
    assert raw.put(other, {"ppn": "001", "slug": "a"}) is True
    assert raw.get(other, "001")["slug"] == "a"
    other.close()
    t.join()


def test_without_the_timeout_that_same_overlap_is_fatal(tmp_path, monkeypatch):
    """The other half, so the test above can't pass for the wrong reason: with a
    timeout too short to outlast the other writer, this is the crash that hit
    production."""
    import sqlite3

    from obc import raw

    store = tmp_path / "raw.db"
    raw.connect(store).close()
    monkeypatch.setattr(raw, "_BUSY_TIMEOUT_S", 0.05)
    t, _ = _hold_write_lock(store, 0.6)

    with pytest.raises(sqlite3.OperationalError, match="locked"):
        conn = raw.connect(store)
        raw.put(conn, {"ppn": "001", "slug": "a"})
    t.join()


def test_the_busy_timeout_is_actually_set_on_the_connection(tmp_path):
    from obc import raw

    conn = raw.connect(tmp_path / "raw.db")
    try:
        got = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    finally:
        conn.close()
    assert got == int(raw._BUSY_TIMEOUT_S * 1000) > 5000


# --------------------------------------------------------------------------- #
# cover signatures expire
# --------------------------------------------------------------------------- #
def _cover(dts: int) -> str:
    return ("https://leibniz.zbkb.nl/assets/id/PPN%3A001?aid=kb-online-bibliotheek"
            f"&sid=23&dts={dts}&sig=abc&width=120")


OLD_COVER = _cover(1782128425135)   # signed 2026-06-22
NEW_COVER = _cover(1790452747334)   # signed 2026-09-26


def test_merge_keeps_the_most_recently_signed_cover():
    # leibniz answers 410 once a signature is about two months old, so an older
    # URL must never replace a newer one, whichever side of the merge it is on
    assert scrape._merge({"cover_url": OLD_COVER},
                         {"cover_url": NEW_COVER})["cover_url"] == NEW_COVER
    assert scrape._merge({"cover_url": NEW_COVER},
                         {"cover_url": OLD_COVER})["cover_url"] == NEW_COVER
    unsigned = "https://leibniz.zbkb.nl/assets/id/PPN:001?aid=x&sid=21&width=320"
    assert scrape._merge({"cover_url": NEW_COVER},
                         {"cover_url": unsigned})["cover_url"] == NEW_COVER
    # a record without a cover yet takes whatever comes in
    assert scrape._merge({"ppn": "001"},
                         {"cover_url": OLD_COVER})["cover_url"] == OLD_COVER


def test_a_browse_walk_re_signs_covers_and_stamps_the_marker(paths, monkeypatch):
    # The live failure: every title the incremental sync never reaches kept the
    # cover signed by the walk that first harvested it, until leibniz refused it.
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "cover_url": OLD_COVER, "isbn": "978"})
    conn.close()
    side = []
    for name in ("collect_ereader", "collect_genres", "collect_recent"):
        monkeypatch.setattr(scrape, name, lambda client, n=name: side.append(n))
    monkeypatch.setattr(scrape, "Client", lambda **kw: _OnePageClient(
        [{"ppn": "001", "slug": "a", "cover": NEW_COVER}]))

    scrape.main(["--browse"])

    rec = _stored("001")
    assert rec["cover_url"] == NEW_COVER and rec["isbn"] == "978"
    assert scrape.WALK_MARKER.exists()
    assert side == []                       # the walk alone, no side passes


def test_a_narrowed_walk_does_not_stamp_the_marker(paths, monkeypatch):
    # with `ebook` alone no audiobook cover was re-signed
    monkeypatch.setattr(scrape, "Client", lambda **kw: FakeClient([("001", "a")]))
    scrape.main(["--browse", "--formats", "ebook"])
    assert not scrape.WALK_MARKER.exists()


def test_a_walk_with_a_failed_cell_does_not_stamp_the_marker(paths, monkeypatch):
    # That cell's covers kept their old signatures. Stamping anyway is how a walk
    # in which every cell failed (the end-of-pagination false positive) would
    # have bought itself fourteen days of doing nothing.
    import httpx

    class FailingClient(FakeClient):
        def get_listing_html(self, params, page=1):
            if params.get("taal") == "eng":
                raise httpx.ConnectError("verbinding weg")
            return super().get_listing_html(params, page)

    monkeypatch.setattr(scrape, "Client", lambda **kw: FailingClient([("001", "a")]))
    scrape.main(["--browse"])
    assert not scrape.WALK_MARKER.exists()

    # the next refresh resumes at the open cells, and that run does stamp
    monkeypatch.setattr(scrape, "Client", lambda **kw: FakeClient([("001", "a")]))
    scrape.main(["--browse"])
    assert scrape.WALK_MARKER.exists()


def test_reparse_keeps_a_cover_fresher_than_the_stored_page(paths, monkeypatch):
    # the stored page carries the signature of the day it was fetched
    from obc import raw

    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "cover_url": NEW_COVER})
    raw.put_detail(conn, "001", "<html>x</html>")
    conn.close()
    monkeypatch.setattr(scrape, "parse_detail", lambda html, ppn: {
        "ppn": ppn, "cover_url": OLD_COVER, "isbn": "979"})

    scrape.reparse()

    rec = _stored("001")
    assert rec["cover_url"] == NEW_COVER and rec["isbn"] == "979"


def test_a_full_cell_walk_survives_the_end_of_pagination(paths):
    """End-to-end guard for the live failure: a cell that paginates to its end
    must complete, be checkpointed, and stay removal-safe."""
    class RealisticClient(FakeClient):
        """Rows on page 1; afterwards the past-the-end page the site really
        serves (no results block at all)."""

        def get_listing_html(self, params, page=1):
            self.calls.append((dict(params), page))
            return _listing_html([("001", "a")] if page == 1 else [])

    seen: set[str] = set()
    res = scrape.browse_all(RealisticClient(), ["ebook"], seen, lambda r: None)
    assert res.complete is True and res.removal_safe is True
    assert seen == {"001"}
    assert scrape._load_done() == {f"all:ebook:{t}" for t in scrape.LANGS}


def test_the_genre_pass_survives_a_broken_page(paths):
    """A failing page costs that facet's tail, not the whole --full: the run
    that died in the genre pass threw away hours of finished enumeration."""
    class BrokenGenreClient(FakeClient):
        def get_listing_html(self, params, page=1):
            raise NotAResultsPage("geblokkeerd")

    got: list[str] = []
    scrape._paginate_flat(BrokenGenreClient(), {"q": "*"}, lambda r: got.append(r))
    assert got == []          # returned, did not raise


def test_the_recency_pass_fails_and_keeps_the_old_ranking_when_a_page_breaks(paths):
    class HalfBrokenClient(FakeClient):
        def get_listing_html(self, params, page=1):
            if page > 1:
                raise NotAResultsPage("geblokkeerd")
            return _listing_html([("001", "a"), ("002", "b")])

    scrape.RECENT_FILE.write_text('{"003": 0}')
    with pytest.raises(NotAResultsPage):
        scrape.collect_recent(HalfBrokenClient())
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}


@pytest.mark.parametrize("args", [
    ["--sync"], ["--full"], ["--ereader"], ["--genres"], ["--recent"],
    ["--details"], ["--from-file", "pairs.txt"], ["--covers"],
])
def test_refusal_exits_each_pass_immediately(args, paths, monkeypatch):
    monkeypatch.chdir(paths)
    (paths / "pairs.txt").write_text("001,a\n002,b\n")
    _seed_records(None, [("001", "a"), ("002", "b")])
    scrape.GENRES_FILE.write_text('{"003": ["genre"]}')
    scrape.RECENT_FILE.write_text('{"003": 0}')
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(sys, "argv", ["obc", "scrape", *args])
    errors = []
    sink = scrape.logger.add(errors.append, level="ERROR")
    try:
        with pytest.raises(SystemExit) as exc:
            runpy.run_module("obc.cli", run_name="__main__")
    finally:
        scrape.logger.remove(sink)

    assert exc.value.code == 1
    assert len(calls) == 1
    stored = _stored("002")
    assert stored and stored["slug"] == "b"
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}
    assert json.loads(scrape.GENRES_FILE.read_text()) == {"003": ["genre"]}
    assert len(errors) == 1
    assert "HTTP 429" in errors[0] and "Traceback" not in errors[0]


def test_a_refused_browse_walk_keeps_finished_cells_and_records(paths, monkeypatch):
    monkeypatch.setattr(scrape, "LANGS", ["dut", "eng", "fre"])
    _seed_records(None, [("001", "a"), ("002", "b")])
    calls = []

    def handler(request):
        calls.append(request)
        language = request.url.params["taal"]
        if language != "dut":
            return httpx.Response(403)
        rows = [("003", "c")] if request.url.path.endswith("catalogus.html") else []
        return httpx.Response(200, text=_listing_html(rows))

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    assert scrape.main(["--browse"]) == 1
    assert [r.url.params["taal"] for r in calls] == ["dut", "dut", "eng"]
    assert scrape._load_done() == {"all:ebook:dut"}
    assert not scrape.WALK_MARKER.exists()
    prior, added = _stored("002"), _stored("003")
    assert prior and not prior.get("removed_at")
    assert added and added["slug"] == "c"


def test_recent_preserves_old_ranks_when_empty_and_publishes_at_page_limit(paths):
    scrape.RECENT_FILE.write_text('{"003": 0}')

    def handler(request):
        rows = [("002", "b"), ("001", "a")] if request.url.path.endswith("catalogus.html") else []
        return httpx.Response(200, text=_listing_html(rows))

    empty = httpx.MockTransport(lambda request: httpx.Response(200, text=_listing_html([])))
    with Client(cache=False, transport=empty) as client, pytest.raises(UnreadableResults):
        scrape.collect_recent(client)
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}
    with Client(cache=False, transport=httpx.MockTransport(handler)) as client:
        scrape.collect_recent(client, max_page=1)
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"002": 0, "001": 1}


@pytest.mark.parametrize("result", ["empty", "partial", "complete", "blocked"])
def test_genres_only_writes_a_complete_nonempty_result(result, paths, monkeypatch):
    monkeypatch.setattr(scrape, "FORMATS", {"ebook": "E-book"})
    monkeypatch.setattr(scrape, "LANGS", ["dut"])
    monkeypatch.setattr(scrape, "GENRES_VW", {"2.0": "Literatuur & Romans"})
    monkeypatch.setattr(scrape, "GENRES_JD", {})
    scrape.GENRES_FILE.write_text('{"003": ["genre"]}')

    def handler(request):
        if request.url.path.endswith(".2.html"):
            if result == "partial":
                return httpx.Response(404)
            if result == "blocked":
                return httpx.Response(403)
            return httpx.Response(200, text=_listing_html([]))
        rows = [] if result == "empty" else [("001", "a")]
        return httpx.Response(200, text=_listing_html(rows))

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    assert scrape.main(["--genres", "--formats", "ebook"]) == (1 if result == "blocked" else 0)
    expected = {"001": ["Literatuur & Romans"]} if result == "complete" else {"003": ["genre"]}
    assert json.loads(scrape.GENRES_FILE.read_text()) == expected


# --------------------------------------------------------------------------- #
# listings that link by ISBN (since December 2026)
# --------------------------------------------------------------------------- #
KNOWN, GONE, NEW = "9789000000001", "9789000000002", "9789000000003"


def _isbn_client(monkeypatch, isbns=(KNOWN, NEW)):
    """One page linking by ISBN per query, over a store that knows two by PPN."""
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "isbn": KNOWN})
    raw.put(conn, {"ppn": "002", "slug": "b", "isbn": GONE})
    conn.close()

    def handler(request):
        rows = [(f"isbn/{i}", "x") for i in isbns]
        first = request.url.path.endswith("catalogus.html")
        return httpx.Response(200, text=_listing_html(rows if first else []))

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))


def _sync_finished() -> bool:
    return "finished_at" in (read_json(scrape.SYNC_MARKER) or {})


def _ppns() -> set[str]:
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    try:
        return raw.known_ppns(conn)
    finally:
        conn.close()


@pytest.mark.parametrize("flag", ["--sync", "--browse"])
def test_an_isbn_link_updates_the_title_stored_by_ppn(flag, paths, monkeypatch):
    _isbn_client(monkeypatch)
    assert scrape.main([flag]) == 0
    assert _ppns() == {"001", "002", NEW}
    known, new = _stored("001"), _stored(NEW)
    assert known and known["isbn"] == KNOWN
    assert new and new["url"].endswith(f"/catalogus/isbn/{NEW}/x")


def test_a_walk_by_isbn_only_removes_what_is_really_gone(paths, monkeypatch):
    _isbn_client(monkeypatch)
    seen: set[str] = set()
    with scrape.Client() as client:
        scrape.browse_all(client, scrape.FORMATS, seen, lambda r: None)
    assert seen == {"001", NEW}
    assert scrape.mark_removed(seen) == {"002"}


def test_side_files_name_known_titles_by_ppn(paths, monkeypatch):
    _isbn_client(monkeypatch)
    for flag in ("--recent", "--genres", "--ereader"):
        assert scrape.main([flag]) == 0
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"001": 0, NEW: 1}
    assert set(json.loads(scrape.GENRES_FILE.read_text())) == {"001", NEW}
    assert set(json.loads(scrape.EREADER_FILE.read_text())) == {"001", NEW}


def test_a_live_ppn_wins_when_two_rows_share_an_isbn(paths):
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    for ppn in ("001", KNOWN, "003"):
        raw.put(conn, {"ppn": ppn, "slug": "a", "isbn": KNOWN})
    raw.mark_removed(conn, ["003"])
    assert raw.ppn_by_isbn(conn) == {KNOWN: "001"}
    raw.mark_removed(conn, ["001", KNOWN])
    raw.put(conn, {"ppn": KNOWN, "slug": "a", "isbn": KNOWN}, live=True)
    assert raw.ppn_by_isbn(conn) == {KNOWN: KNOWN}
    conn.close()


@pytest.mark.parametrize("args", [["--sync"], ["--recent"], ["--genres"], ["--browse"],
                                  ["--ereader"]])
@pytest.mark.parametrize("page", [
    _listing_html([("nieuw-schema/1", "a")]),
    '<p class="totalresults">Resultaat 1 - 20 (van 71364)</p>',
], ids=["unknown links", "no list"])
def test_a_page_with_unreadable_results_fails_the_pass(args, page, paths, monkeypatch):
    scrape.RECENT_FILE.write_text('{"003": 0}')
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, text=page)

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    assert scrape.main(args) == 1
    assert len(calls) == 1
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}
    assert not scrape.WALK_MARKER.exists() and not _sync_finished()


def test_a_sync_after_a_cut_off_one_reads_past_known_titles(paths, monkeypatch):
    _seed_records(None, [("11", "s1"), ("22", "s2")])
    client = _RepeatClient([("11", "s1"), ("22", "s2")])
    monkeypatch.setattr(scrape, "Client", lambda *a, **k: client)
    scrape.sync(3.0, min_pages=10, streak_stop=3)
    assert len(client.calls) == 12 and _sync_finished()
    client.calls.clear()
    scrape.sync(3.0, min_pages=10, streak_stop=3)
    assert len(client.calls) < 10


@pytest.mark.parametrize("cut_off", [4, 9])
def test_a_cut_off_sync_is_made_up_for_by_the_next(cut_off, paths, monkeypatch):
    # One title per page. Page 1 to 10 are new, the rest was known already. After
    # the cut, six more arrive on top (more than the streak that stops a sync), so
    # what was missed sits six pages deeper.
    titles, refuse, calls = [f"{p:03}" for p in range(1, 31)], True, []

    def handler(request):
        calls.append(request)
        page = len(calls)
        if refuse and page == cut_off:
            return httpx.Response(429)
        rows = [(titles[page - 1], "a")] if page <= len(titles) else []
        return httpx.Response(200, text=_listing_html(rows))

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    _seed_records(None, [(p, "a") for p in titles[10:]])
    scrape.SYNC_MARKER.write_text('{"finished_at": "x"}')
    assert scrape.main(["--sync"]) == 1
    assert not _sync_finished() and _stored(titles[cut_off - 1]) is None
    refuse = False
    calls.clear()
    titles[:0] = [f"10{i}" for i in range(6)]
    scrape.sync(0, min_pages=4, streak_stop=3)
    assert _sync_finished() and _ppns() == set(titles)
    assert len(calls) < len(titles)


def _newest_list_of(pages, monkeypatch, status=404):
    """One title per page, and ``status`` for every page after the last."""
    calls = []

    def handler(request):
        m = re.search(r"catalogus\.(\d+)\.html", request.url.path)
        page = int(m[1]) if m else 1
        calls.append(page)
        if page > pages:
            return httpx.Response(status)
        return httpx.Response(200, text=_listing_html([(f"{page:03}", "a")]))

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    return calls


def test_a_404_after_the_last_page_ends_the_newest_list(paths, monkeypatch):
    # The live failure: the site stopped serving pages after 50. Every sync failed
    # there, and the ranking was thrown away without the step counting as failed.
    scrape.SYNC_MARKER.write_text('{"cut_off_at": 359}')
    calls = _newest_list_of(50, monkeypatch)
    warnings = []
    sink = scrape.logger.add(warnings.append, level="WARNING")
    try:
        assert scrape.main(["--sync"]) == 0
    finally:
        scrape.logger.remove(sink)
    assert any("eindigt na pagina 50" in w for w in warnings)
    assert calls == list(range(1, 52)) and _sync_finished()
    assert _ppns() == {f"{p:03}" for p in range(1, 51)}
    assert scrape.main(["--recent"]) == 0
    ranks = json.loads(scrape.RECENT_FILE.read_text())
    assert ranks == {f"{p:03}": p - 1 for p in range(1, 51)}


@pytest.mark.parametrize(("pages", "status"), [(0, 404), (24, 404), (50, 410)])
def test_any_other_missing_page_fails_the_newest_passes(pages, status, paths, monkeypatch):
    scrape.RECENT_FILE.write_text('{"003": 0}')
    _newest_list_of(pages, monkeypatch, status)
    assert scrape.main(["--recent"]) == 1 and scrape.main(["--sync"]) == 1
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}
    assert not _sync_finished()


def test_the_newest_list_may_end_right_after_the_minimum(paths, monkeypatch):
    _newest_list_of(25, monkeypatch)
    assert scrape.main(["--recent"]) == 0
    assert len(json.loads(scrape.RECENT_FILE.read_text())) == 25


@pytest.mark.parametrize("response", [
    httpx.Response(404), httpx.Response(429),
    httpx.Response(200, text='<p class="totalresults">Resultaat 1 - 20 (van 90)</p>'),
    httpx.Response(200, text="<p>onderhoud</p>"),
], ids=["missing", "refused", "unreadable", "no results page"])
def test_a_full_walk_survives_a_failing_recency_pass(response, paths, monkeypatch):
    monkeypatch.setattr(scrape, "browse_all",
                        lambda *a, **k: scrape.BrowseResult(True, True))
    for name in ("collect_ereader", "collect_genres"):
        monkeypatch.setattr(scrape, name, lambda client: None)
    removed = []
    monkeypatch.setattr(scrape, "mark_removed", removed.append)
    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(lambda request: response)))
    assert scrape.main(["--full"]) == 0
    assert removed == [set()]


def test_unreadable_results_further_on_publish_nothing(paths, monkeypatch):
    scrape.RECENT_FILE.write_text('{"003": 0}')

    def handler(request):
        if request.url.path.endswith("catalogus.html"):
            return httpx.Response(200, text=_listing_html([("001", "a")]))
        return httpx.Response(200, text='<p class="totalresults">Resultaat 21 - 40 (van 90)</p>')

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    assert scrape.main(["--recent"]) == 1 and scrape.main(["--sync"]) == 1
    assert json.loads(scrape.RECENT_FILE.read_text()) == {"003": 0}
    assert not _sync_finished()


def test_importing_a_known_isbn_keeps_what_was_stored(paths, monkeypatch):
    from obc import raw
    conn = raw.connect(scrape.RAW_DB)
    raw.put(conn, {"ppn": "001", "slug": "a", "isbn": KNOWN, "source": "listing",
                   "url": "https://x/isbn", "cover_url": _cover(2_000)})
    conn.close()
    html = f'<span class="title">Titel</span><img class="representative" src="{_cover(1_000)}">'
    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=html))))
    urls = paths / "urls.txt"
    urls.write_text(f"https://www.onlinebibliotheek.nl/catalogus/isbn/{KNOWN}/a\n")
    assert scrape.main(["--from-file", str(urls)]) == 0
    stored = _stored("001")
    assert stored and stored["title"] == "Titel" and stored["source"] == "listing"
    assert stored["cover_url"] == _cover(2_000) and stored["url"] == "https://x/isbn"
    assert _ppns() == {"001"}


def test_details_fetch_a_new_title_by_isbn(paths, monkeypatch):
    _seed_records(None, [(NEW, "x")])
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, text='<span class="title">Nieuw</span>')

    monkeypatch.setattr(scrape, "Client", lambda **kw: Client(
        per_second=0, cache=False, transport=httpx.MockTransport(handler)))
    assert scrape.main(["--details"]) == 0
    assert calls == [f"/catalogus/isbn/{NEW}/x.html"]
    stored = _stored(NEW)
    assert stored and stored["title"] == "Nieuw"
