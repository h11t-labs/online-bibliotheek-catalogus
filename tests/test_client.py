"""Tests for the polite HTTP client (obc.client) — no real network.

RateLimiter spacing is checked with real (short) monotonic timing; the retry and
404 paths use an httpx.MockTransport injected via Client(transport=...)."""

from __future__ import annotations

import time

import httpx
import pytest

from obc import client


def test_rate_limiter_spaces_successive_calls():
    # per_second=50 -> ~20ms minimum interval. First wait() returns immediately and
    # arms the next slot; the second must block ~20ms. Loose bound to avoid flakes.
    rl = client.RateLimiter(per_second=50)
    start = time.monotonic()
    rl.wait()
    rl.wait()
    assert time.monotonic() - start >= 0.015


def test_get_retries_5xx_then_succeeds(monkeypatch):
    # No real sleeping: neutralise both tenacity's backoff and the rate limiter.
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, text="ok")

    c = client.Client(per_second=1000, cache=False,
                      transport=httpx.MockTransport(handler))
    r = c._get("https://example.test/x")
    c.close()
    assert r.status_code == 200
    assert calls["n"] == 3  # 500, 500, 200


def test_get_detail_html_returns_none_on_404(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda *_: None)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="nope")

    c = client.Client(per_second=1000, cache=False,
                      transport=httpx.MockTransport(handler))
    assert c.get_detail_html("123", "een-boek") is None
    c.close()


@pytest.mark.parametrize("detail", [False, True])
@pytest.mark.parametrize(("status", "retry_after"), [
    (403, "15"), (429, None), (429, "121"), (429, "-1"),
    (429, "Wed, 21 Oct 2015 07:28:00 GMT"),
])
def test_refusals_stop_without_retry(detail, status, retry_after, monkeypatch):
    calls = []
    monkeypatch.setattr(time, "sleep", lambda delay: pytest.fail(f"unexpected wait: {delay}"))

    def handler(request):
        calls.append(request)
        headers = {"Retry-After": retry_after} if retry_after is not None else {}
        return httpx.Response(status, headers=headers)

    with (client.Client(cache=False, transport=httpx.MockTransport(handler)) as c,
          pytest.raises(client.Blocked, match=f"HTTP {status}")):
        if detail:
            c.get_detail_html("123", "een-boek")
        else:
            c.get_listing_html({})
    assert len(calls) == 1
    assert calls[0].headers["User-Agent"] == client.USER_AGENT


@pytest.mark.parametrize("statuses", [[429, 200], [429] * 5, [429, 403]])
def test_short_retry_after_respects_attempt_limit(statuses, monkeypatch):
    sleeps = []
    calls = []
    monkeypatch.setattr(time, "sleep", sleeps.append)

    def handler(request):
        status = statuses[len(calls)]
        calls.append(status)
        return httpx.Response(status, headers={"Retry-After": "120"}, text="ok")

    with client.Client(per_second=0, cache=False, transport=httpx.MockTransport(handler)) as c:
        if statuses[-1] == 200:
            assert c.get_listing_html({}) == "ok"
        else:
            with pytest.raises(client.Blocked, match=f"HTTP {statuses[-1]}"):
                c.get_listing_html({})
    assert calls == statuses
    assert sleeps == [120] * (len(statuses) - 1)


def test_transport_errors_retry_with_exponential_backoff(monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", sleeps.append)

    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    with (client.Client(per_second=0, cache=False, transport=httpx.MockTransport(handler)) as c,
          pytest.raises(httpx.ConnectError, match="offline")):
        c.get_listing_html({})
    assert sleeps == [2, 4, 8, 16]


def test_listing_pages_are_spaced_further_apart_than_other_requests(monkeypatch):
    monkeypatch.setenv("OBC_LISTING_INTERVAL_S", "10")
    now, times = 0.0, []

    def sleep(seconds):
        nonlocal now
        now += seconds

    def handler(request):
        times.append((request.url.path, now))
        return httpx.Response(200, text="<title>Zoekresultaten</title>")

    monkeypatch.setattr("obc.client.time.sleep", sleep)
    monkeypatch.setattr("obc.client.time.monotonic", lambda: now)
    with client.Client(per_second=1, cache=False,
                       transport=httpx.MockTransport(handler)) as c:
        c.get_listing_html({"q": "*"})
        c.get_detail_html("9789000000001", "a")
        c.get_listing_html({"q": "*"}, 2)
    assert times == [("/zoekresultaten.catalogus.html", 0),
                     ("/catalogus/isbn/9789000000001/a.html", 1),
                     ("/zoekresultaten.catalogus.2.html", 10)]


def test_a_retried_listing_page_waits_its_turn(monkeypatch):
    monkeypatch.setenv("OBC_LISTING_INTERVAL_S", "10")
    now, times = 0.0, []

    def sleep(seconds):
        nonlocal now
        now += seconds

    def handler(request):
        times.append(now)
        return httpx.Response(500 if len(times) == 1 else 200, text="ok")

    monkeypatch.setattr("obc.client.time.sleep", sleep)
    monkeypatch.setattr("obc.client.time.monotonic", lambda: now)
    with client.Client(per_second=1, cache=False, transport=httpx.MockTransport(handler)) as c:
        c.get_detail_html("001", "a")
        times.clear()
        c.get_listing_html({"q": "*"})
    assert len(times) == 2 and times[1] - times[0] == 10
