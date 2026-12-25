"""Parse a ``zoekresultaten.catalogus[.N].html`` results page.

Each result ``<li>`` in the ``ul.rich-list`` already carries rich metadata, so
the catalog can be built from listing pages alone (~1 request per 20 books)
without fetching every detail page. Detail-page enrichment (ISBN, full subject
list, narrator, audience) is optional and additive.

:func:`parse_listing` returns ``(records, max_page)`` where ``max_page`` is the
highest page number in the pager — used by the scraper as a partition-size
signal (the site caps the pager at 50 pages = 1000 results).
"""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from .htmlutil import node_text
from .util import CATALOG_LINK_RE, catalog_url, is_isbn

_PAGER_RE = re.compile(r"zoekresultaten\.catalogus\.(\d+)\.html")
_YEAR_RE = re.compile(r"\b(1\d{3}|20\d{2})\b")
# "Resultaat 1 - 20 <span class="additional">(van 3124)</span>" — the claimed
# result count, which the scraper checks its enumeration against.
_TOTAL_RE = re.compile(r'class="totalresults"(.*?)</p>', re.S)


class NotAResultsPage(ValueError):
    """The HTML is not a catalog results page at all (maintenance page, block
    interstitial, redesign). Distinct from a results page with zero hits: an
    error page silently parsed as "empty" once terminated an enumeration cell
    early, which marked everything unseen as removed."""


class UnreadableResults(Exception):
    """A results page that holds results we cannot read: the site changed its
    markup. Deliberately not a :class:`NotAResultsPage`. That one is caught per
    page or cell so a walk can carry on, while this one affects every page and
    has to end the run as a failure. When the links moved from PPN to ISBN, every
    page parsed to zero titles and each pass still reported success."""


def _is_results_page(soup: BeautifulSoup) -> bool:
    """Whether this is the catalog's results page — including the one *past* the
    last page, which is a normal and expected response.

    That page is the whole subtlety. It carries no ``ul.rich-list``, no
    ``p.totalresults`` and no sort form — nothing but site chrome — so requiring
    any of those rejected the ordinary end of pagination as an error. Every cell
    of a live full walk then "failed" at the point it had finished, and the
    year-split that reaches the pre-1900 titles died on its first query.

    What it does keep is its identity: ``<title>Zoekresultaten</title>``. A
    maintenance page, a block interstitial or a moved URL does not claim to be
    the search results.
    """
    if soup.select_one("ul.rich-list, p.totalresults"):
        return True
    title = (soup.title.string or "") if soup.title else ""
    return "zoekresultaten" in title.strip().lower()


def max_page(html: str) -> int:
    nums = [int(n) for n in _PAGER_RE.findall(html)]
    return max(nums) if nums else 1


def total_results(html: str) -> int | None:
    """The result count the page claims, or None when the page doesn't say
    ("Resultaat 1 - 20 (van 3124)" -> 3124; "Resultaat 1 - 7" -> 7)."""
    m = _TOTAL_RE.search(html)
    if not m:
        return None
    nums = re.findall(r"\d[\d.]*", m.group(1))
    return int(nums[-1].replace(".", "")) if nums else None


def parse_listing(html: str) -> tuple[list[dict[str, Any]], int]:
    """``ppn`` is the id in the link: an ISBN on the current site. The scraper
    maps it to the PPN we already know the title by (``scrape._listing``)."""
    soup = BeautifulSoup(html, "lxml")
    if not _is_results_page(soup):
        raise NotAResultsPage(
            "geen resultatenpagina (geblokkeerd, verplaatst of foutpagina?)")
    records: list[dict[str, Any]] = []

    items = soup.select("ul.rich-list > li")
    for li in items:
        link = li.find("a", class_="image-link") or li.find("a", href=True)
        href = link.get("href") if link else None
        if not href:
            continue
        m = CATALOG_LINK_RE.search(href)
        if not m:
            continue
        ppn, slug = m.group(1), m.group(2)

        rec: dict[str, Any] = {
            "ppn": ppn,
            "slug": slug,
            "url": catalog_url(ppn, slug),
            "title": node_text(li.select_one("span.title")) or None,
            "author": (node_text(li.select_one("span.creator")).rstrip(" |").strip()
                       or None),
            "summary": node_text(li.select_one("p.maintext")) or None,
            "source": "listing",
        }

        if is_isbn(ppn):
            rec["isbn"] = ppn

        img = li.select_one("img.cover, img.viz")
        if img and img.get("src"):
            rec["cover_url"] = img["src"]

        # format from the "medium" line classes / text
        medium = li.select_one("p.additional.medium, p[class*='medium']")
        cls = " ".join(medium.get("class", [])) if medium else ""
        mtext = node_text(medium).lower() if medium else ""
        if "digitalaudiobook" in cls or "luisterboek" in mtext:
            rec["format"] = "audiobook"
        elif "ebook" in cls or "e-book" in mtext:
            rec["format"] = "ebook"

        _parse_additional(li, rec)
        records.append(rec)

    if items and not records:
        raise UnreadableResults(
            f"{len(items)} resultaten op de pagina, geen enkele titel herkend")
    return records, max_page(html)


def _parse_additional(li, rec: dict[str, Any]) -> None:
    """Parse the ``p.additional`` lines: category + 'lang | extent | pub | year'."""
    for p in li.select("p.additional"):
        txt = node_text(p)
        if not txt:
            continue
        low = txt.lower()
        if low in ("fictie", "non-fictie", "nonfictie"):
            rec["category"] = "nonfictie" if "non" in low else "fictie"
            continue
        if "|" not in txt:
            continue
        parts = [s.strip() for s in txt.split("|")]
        # parts[0] is the language, unless this item has no language and the line
        # starts with the category ("Fictie | 320 pagina's | …") or the extent
        # itself ("47 pagina's (ePub3) | Uitgeverij X | 2020") instead.
        rest = parts[1:]
        if parts[0].lower() in ("fictie", "non-fictie", "nonfictie"):
            rec.setdefault("category", "nonfictie" if "non" in parts[0].lower() else "fictie")
        elif _EXTENT_HINT.search(parts[0]):
            rest = parts
        elif len(parts[0]) <= 24:
            rec.setdefault("language", parts[0] or None)
        for part in rest:
            _parse_extent(part, rec)
        # publisher = second-to-last, year = last (when 4 parts present)
        if len(parts) >= 3:
            ym = _YEAR_RE.search(parts[-1])
            if ym:
                rec["year"] = int(ym.group())
                pub = parts[-2]
            else:
                pub = parts[-1]
            if pub and "pagina" not in pub.lower() and "uur" not in pub.lower():
                rec.setdefault("publisher", pub)


_EXTENT_HINT = re.compile(r"pagina|\buur\b|minuten|\d\s*[KMGT]B", re.I)


def _parse_extent(part: str, rec: dict[str, Any]) -> None:
    """e.g. "47 pagina's (ePub3, 9,8 MB)" or "6 uur 54 minuten (596 MB)"."""
    low = part.lower()
    inner = re.search(r"\(([^)]*)\)", part)
    size_m = re.search(r"\d+(?:[.,]\d+)?\s*[KMGT]B", part, re.I)
    if "pagina" in low:
        pm = re.search(r"\d+", part)
        if pm:
            rec["pages"] = int(pm.group())
        if inner:
            feat = re.search(r"ePub\w*|pdf|mp3|daisy|html", inner.group(1), re.I)
            if feat:
                rec.setdefault("features", feat.group(0))
        if size_m:
            rec.setdefault("size", size_m.group(0).strip())
    elif "uur" in low or "minuten" in low or re.match(r"\d+:\d+", part):
        dur = re.sub(r"\s*\(.*\)", "", part).strip()
        rec.setdefault("duration", dur)
        if size_m:
            rec.setdefault("size", size_m.group(0).strip())
