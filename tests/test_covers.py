"""Exercise the cover pass against a temporary raw store and an HTTP stub."""

import sqlite3
import time
from contextlib import closing

import httpx
import pytest

from obc import raw, scrape
from obc.client import Client

NOW = 1_800_000_000
DAY = 86400


def _cover(age: int) -> str:
    return f"https://leibniz.zbkb.nl/assets/id/PPN%3A001?dts={(NOW - age * DAY) * 1000}"


def _detail(age: int) -> httpx.Response:
    return httpx.Response(
        200, text=f'<img class="representative" src="{_cover(age)}"><span class="title">Other</span>',
    )


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.delenv("OBC_COVER_BUDGET", raising=False)
    monkeypatch.setattr(time, "time", lambda: NOW)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    with closing(raw.connect(scrape.RAW_DB)) as conn:
        yield conn


def _stub(monkeypatch, handler):
    def make_client(**kwargs):
        assert kwargs["per_second"] <= 1
        assert kwargs["cache"] is False
        return Client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(scrape, "Client", make_client)


def _put(store, ppn: int, age: int, **fields):
    raw.put(store, {"ppn": f"{ppn:03}", "slug": "a", "cover_url": _cover(age), **fields})


@pytest.mark.parametrize(("budget", "limit", "expected"), [(2, 9, ["003", "002"]),
                                                           (9, 1, ["003"])])
def test_urgent_covers_use_publication_year_and_obey_limits(
        store, monkeypatch, budget, limit, expected):
    _put(store, 1, 60, year=2024)
    _put(store, 2, 90, year=2025, cover_url="https://example.test/unsigned")
    _put(store, 3, 60, year=2026, cover_url=None)
    _put(store, 4, 90, year=2027, slug="")
    _put(store, 5, 90, year=2027, slug=None)
    _put(store, 6, 90, year=2027)
    raw.mark_removed(store, ["006"])
    monkeypatch.setenv("OBC_COVER_BUDGET", str(budget))
    calls = []

    def handler(request):
        calls.append(request.url.path.split("/")[2])
        return _detail(0)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers", "--limit", str(limit), "--rate", "99"]) == 0
    assert calls == expected


def test_top_up_uses_oldest_signatures_and_ceil_of_all_live_rows(store, monkeypatch):
    _put(store, 1, 46, year=2000)
    _put(store, 2, 30, year=2026)
    _put(store, 3, 45, year=1900)
    _put(store, 4, 14)
    for ppn in range(5, 86):
        _put(store, ppn, 1, slug=None)
    # 85 live rows round up to 3, including rows without a slug.
    calls = []

    def handler(request):
        calls.append(request.url.path.split("/")[2])
        return _detail(0)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 0
    assert calls == ["001", "003", "002"]
    assert scrape.main(["--covers"]) == 0
    assert calls == ["001", "003", "002"]


def test_cover_refresh_reads_no_blobs_and_preserves_concurrent_updates(store, monkeypatch):
    _put(store, 1, 65, title="Original")
    _put(store, 2, 60, title="Original")
    _put(store, 3, 60, title="Original")
    raw.put_detail(store, "001", "<html>stored page</html>")
    before = raw.get(store, "001")
    assert before is not None

    def authorize(action, table, column, db, trigger):
        if action == sqlite3.SQLITE_READ and table == "records" and column == "detail_html":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def open_store():
        conn = raw.connect(scrape.RAW_DB)
        conn.set_authorizer(authorize)
        return conn

    monkeypatch.setattr(scrape, "_store", open_store)
    store.execute("PRAGMA busy_timeout = 0")

    def handler(request):
        # Exclusive lock fails immediately if selection left a reader open.
        with store:
            store.execute("BEGIN EXCLUSIVE")
            ppn = request.url.path.split("/")[2]
            rec = raw.get(store, ppn)
            assert rec is not None
            if ppn == "001":
                raw.put(store, {**rec, "title": "Changed during fetch"})
            elif ppn == "002":
                raw.put(store, {**rec, "cover_url": _cover(0)})
            else:
                raw.mark_removed(store, [ppn])
        return _detail(1)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 0
    updated = raw.get(store, "001")
    assert updated is not None
    before.pop("updated_at", None)
    updated.pop("updated_at")
    assert updated == {**before, "title": "Changed during fetch", "cover_url": _cover(1)}
    assert raw.detail_html(store, "001") == "<html>stored page</html>"
    newer = raw.get(store, "002")
    removed = raw.get(store, "003")
    assert newer and newer["cover_url"] == _cover(0)
    assert removed and removed["removed_at"] and removed["cover_url"] == _cover(60)


def test_missing_or_stale_covers_are_retried_after_a_few_days(store, monkeypatch):
    for ppn in range(1, 5):
        _put(store, ppn, 60)
    calls = []

    def handler(request):
        ppn = request.url.path.split("/")[2]
        calls.append(ppn)
        if ppn == "001":
            return httpx.Response(404)
        if ppn == "002":
            return httpx.Response(200, text="<html>No cover</html>")
        return _detail(60 if ppn == "003" else 0)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers", "--limit", "3"]) == 0
    assert calls == ["001", "002", "003"]
    calls.clear()
    hold = scrape.COVER_RETRY_DAYS * DAY
    monkeypatch.setattr(time, "time", lambda: NOW + hold - 1)
    assert scrape.main(["--covers"]) == 0
    assert calls == ["004"]
    calls.clear()
    monkeypatch.setattr(time, "time", lambda: NOW + hold)
    assert scrape.main(["--covers"]) == 0
    assert calls == ["001", "002", "003"]


def test_cover_pass_stops_after_ten_consecutive_failed_titles(store, monkeypatch):
    for ppn in range(1, 22):
        _put(store, ppn, 60)
    calls = []

    def handler(request):
        ppn = request.url.path.split("/")[2]
        calls.append(ppn)
        if ppn == "010":
            return _detail(0)
        if ppn == "011":
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(500)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 1
    assert calls == [ppn for i in range(1, 21) for ppn in [f"{i:03}"] * (1 if i == 10 else 5)]
    refreshed = raw.get(store, "010")
    assert refreshed and refreshed["cover_url"] == _cover(0)
    assert store.execute("SELECT COUNT(*) FROM cover_attempts").fetchone()[0] == 0


def test_covers_are_a_separate_pass():
    with pytest.raises(SystemExit) as exc:
        scrape.main(["--covers", "--details"])
    assert exc.value.code == 2


@pytest.mark.parametrize(("rate", "interval"), [("0", 1), ("99", 1), ("0.5", 2)])
def test_cover_rate_limit_includes_redirects(store, monkeypatch, rate, interval):
    _put(store, 1, 60)
    _put(store, 2, 60)
    times: list[float] = []
    now = 0.0

    def sleep(seconds):
        nonlocal now
        now += seconds

    def handler(request):
        times.append(now)
        if request.url.path.endswith("/001/a.html"):
            return httpx.Response(302, headers={"Location": "/catalogus/001/b.html"})
        return _detail(0)

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "monotonic", lambda: now)
    _stub(monkeypatch, handler)
    assert scrape.main(["--covers", "--rate", rate]) == 0
    assert times == [0, interval, 2 * interval]


def test_cover_progress_is_logged_every_500_titles(store, monkeypatch):
    for ppn in range(1, 502):
        _put(store, ppn, 60)
    _stub(monkeypatch, lambda request: _detail(0))
    messages = []
    sink = scrape.logger.add(messages.append, level="INFO")
    try:
        assert scrape.main(["--covers"]) == 0
    finally:
        scrape.logger.remove(sink)
    progress = [m for m in messages if "opgehaald" in m]
    assert len(progress) == 1
    assert "500/501 opgehaald" in progress[0]


def test_cover_pass_stops_when_no_page_yields_a_cover(store, monkeypatch):
    # a maintenance page served with 200 must not put the whole budget on hold
    for ppn in range(1, 201):
        _put(store, ppn, 60)
    calls = []

    def handler(request):
        calls.append(request)
        # one good page halfway resets the count
        return _detail(0) if len(calls) == 40 else httpx.Response(200, text="<html></html>")

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 1
    assert len(calls) == 40 + scrape.MAX_BARREN_COVERS


def test_unchanged_covers_do_not_stop_the_pass(store, monkeypatch):
    total = scrape.MAX_BARREN_COVERS + 5
    for ppn in range(1, total + 1):
        _put(store, ppn, 60)
    calls = []

    def handler(request):
        calls.append(request)
        return _detail(60)   # a healthy page that still carries the old signature

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 0
    assert len(calls) == total


def test_retries_come_last_and_never_stop_the_pass(store, monkeypatch):
    retried = scrape.MAX_BARREN_COVERS + 5
    for ppn in range(1, retried + 1):
        _put(store, ppn, 60, year=2026)
        raw.note_cover_attempt(store, f"{ppn:03}", NOW - 4 * DAY)
    store.commit()
    _put(store, 900, 60, year=1990)
    _put(store, 901, 60, year=1980)
    calls = []

    def handler(request):
        ppn = request.url.path.split("/")[2]
        calls.append(ppn)
        return _detail(0) if ppn in ("900", "001") else httpx.Response(200, text="<html></html>")

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 0
    assert calls[:2] == ["900", "901"] and len(calls) == retried + 2
    held = {r[0] for r in store.execute("SELECT ppn FROM cover_attempts")}
    assert "001" not in held and "002" in held   # a success ends the hold


def test_a_small_budget_gets_round_to_every_retry(store, monkeypatch):
    for ppn, days in ((1, 4), (2, 5), (3, 6)):
        _put(store, ppn, 60, year=2030 - ppn)
        raw.note_cover_attempt(store, f"{ppn:03}", NOW - days * DAY)
    store.commit()
    calls = []

    def handler(request):
        calls.append(request.url.path.split("/")[2])
        return httpx.Response(404)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers", "--limit", "2"]) == 0
    assert calls == ["003", "002"]


@pytest.mark.parametrize(("gone", "code"), [(60, 0), (scrape.MAX_MISSING_COVERS, 1)])
def test_dropped_titles_only_stop_the_pass_in_bulk(store, monkeypatch, gone, code):
    for ppn in range(gone + 1):
        _put(store, ppn, 60)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == code
    assert len(calls) == (gone + 1 if code == 0 else gone)


def test_covers_ask_for_the_isbn_page_and_keep_the_ppn(store, monkeypatch):
    _put(store, 1, 60, isbn="9789000000001")
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return _detail(0)

    _stub(monkeypatch, handler)
    assert scrape.main(["--covers"]) == 0
    assert calls == ["/catalogus/isbn/9789000000001/a.html"]
    stored = raw.get(store, "001")
    assert stored and stored["cover_url"] == _cover(0)
