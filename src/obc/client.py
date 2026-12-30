"""Polite HTTP client for onlinebibliotheek.nl.

Provides a rate-limited, retrying fetcher plus :func:`fetch_detail`, which
downloads and parses a ``/catalogus/…`` page into a record dict.

Etiquette (personal-use scrape): a descriptive User-Agent, ~1 request/second by
default, exponential backoff on server errors, and on-disk HTML caching so
re-runs do not re-hit the server.

:func:`get_listing_html` fetches the faceted browse/result pages used by
:mod:`obc.scrape` for full-catalog enumeration. Those are rate-limited by the
site far more strictly than detail pages, so they are spaced out further.
"""

from __future__ import annotations

import os
import re
import threading
import time
from urllib.parse import urlencode

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .config import (
    HTML_CACHE,  # rebindable module-level path (see obc.config)
    USER_AGENT,
)
from .detail import parse_detail
from .util import catalog_url

# Catalog browse: zoekresultaten.catalogus[.N].html?<facets>
BROWSE_BASE = "https://www.onlinebibliotheek.nl/zoekresultaten.catalogus"

# Seconds between listing pages. Measured December 2026: 10 seconds apart is served,
# 2 seconds apart answers 429.
LISTING_INTERVAL_S = 10.0


class Blocked(Exception):
    """The site refused a request."""

    def __init__(self, response: httpx.Response):
        super().__init__(f"HTTP {response.status_code} ({response.request.url})")


class _RetryLater(Blocked):
    def __init__(self, response: httpx.Response, delay: float):
        super().__init__(response)
        self.delay = delay


_backoff = wait_exponential(multiplier=2, min=2, max=60)


def _retry_wait(state: RetryCallState) -> float:
    error = state.outcome.exception() if state.outcome else None
    return error.delay if isinstance(error, _RetryLater) else _backoff(state)


class RateLimiter:
    """Simple thread-safe minimum-interval limiter."""

    def __init__(self, per_second: float = 1.0):
        self._min_interval = 1.0 / per_second if per_second > 0 else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            sleep = self._next - now
            if sleep > 0:
                time.sleep(sleep)
            self._next = max(time.monotonic(), self._next) + self._min_interval


class Client:
    def __init__(self, per_second: float = 1.0, timeout: float = 30.0,
                 cache: bool = True, transport: httpx.BaseTransport | None = None):
        self.limiter = RateLimiter(per_second)
        interval = float(os.environ.get("OBC_LISTING_INTERVAL_S", LISTING_INTERVAL_S))
        self.listing_limiter = RateLimiter(1 / interval if interval > 0 else 0)
        self.cache = cache
        # transport is an injection seam for tests (httpx.MockTransport); None uses
        # httpx's real network transport.
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT,
                     "Accept": "text/html,application/json,*/*",
                     "Accept-Language": "nl,en;q=0.8"},
            timeout=timeout, follow_redirects=True, transport=transport,
            event_hooks={"request": [self._limit_request]},
        )
        if cache:
            HTML_CACHE.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        self._http.close()

    def __enter__(self): return self
    def __exit__(self, *a): self.close()

    def _limit_request(self, request: httpx.Request) -> None:
        # Per request sent, so retries and redirects wait their turn as well. The
        # listing limiter goes last: its interval counts from the actual send.
        self.limiter.wait()
        if str(request.url).startswith(BROWSE_BASE):
            self.listing_limiter.wait()

    @retry(
        retry=retry_if_exception_type(
            (httpx.TransportError, httpx.HTTPStatusError, _RetryLater)),
        wait=_retry_wait,
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _get(self, url: str) -> httpx.Response:
        r = self._http.get(url)
        if r.status_code == 429:
            retry_after = r.headers.get("Retry-After", "").strip()
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", retry_after):
                delay = float(retry_after)
                if delay <= 120:
                    raise _RetryLater(r, delay)
            raise Blocked(r)
        if r.status_code == 403:
            raise Blocked(r)
        if r.status_code >= 500:
            r.raise_for_status()
        return r

    def get_detail_page(self, page_id: str, slug: str) -> httpx.Response:
        """The answer for a detail page, uncached, for callers that need its status."""
        return self._get(f"{catalog_url(page_id, slug)}.html")

    def get_detail_html(self, ppn: str, slug: str) -> str | None:
        """The page for a PPN or ISBN, or None when it is not there. Prefer the
        ISBN: a PPN link still works but costs a redirect."""
        cache_path = HTML_CACHE / f"{ppn}.html"
        if self.cache and cache_path.exists():
            return cache_path.read_text(encoding="utf-8")
        r = self.get_detail_page(ppn, slug)
        if r.status_code != 200:
            return None
        html = r.text
        if self.cache:
            cache_path.write_text(html, encoding="utf-8")
        return html

    def get_listing_html(self, params: dict[str, str], page: int = 1) -> str:
        """Fetch a catalog browse page. Page 1 has no selector; page N uses
        ``zoekresultaten.catalogus.N.html``.

        Raises on any non-200: a 403/404 listing page is a broken walk, not an
        empty cell — returned as-is it parses to zero records, which reads as
        "cell complete" and ends in everything unseen being marked removed."""
        sel = "" if page <= 1 else f".{page}"
        url = f"{BROWSE_BASE}{sel}.html?{urlencode(params)}"
        r = self._get(url)
        r.raise_for_status()
        return r.text

    def fetch_detail(self, ppn: str, slug: str) -> dict | None:
        html = self.get_detail_html(ppn, slug)
        if not html:
            return None
        rec = parse_detail(html, ppn=ppn)
        return rec or None


if __name__ == "__main__":
    # quick probe: fetch and print one record
    import json
    import sys

    ppn = sys.argv[1] if len(sys.argv) > 1 else "416728413"
    slug = sys.argv[2] if len(sys.argv) > 2 else "moby-dick-herman-melville"
    with Client(cache=False) as c:
        print(json.dumps(c.fetch_detail(ppn, slug), ensure_ascii=False, indent=2))
