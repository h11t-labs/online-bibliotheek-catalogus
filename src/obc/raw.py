"""Everything the harvest knows, in one file: ``data/raw/raw.db``.

One row per title, keyed by PPN (or by ISBN for titles added since the library
stopped publishing PPNs in December 2026), holding two different kinds of thing and keeping them apart:

* ``detail_html`` — the detail page **as the library served it**. The source.
* ``record`` — what the parser understood of it, merged with the browse row.
  Derived from that source, and re-derivable at any time (``obc reparse``).

That distinction is the whole point, and it used to be missing: only the parsed
record was kept, so a change to *the parser* — as opposed to the data model — had
nothing to rebuild from. #34 taught ``detail.parse_detail`` to keep the "ook
beschikbaar als" hrefs it had been discarding, and recovering them cost three
hours of re-fetching 17,916 pages that had already carried the answer once.

**One file, not 69k.** The records used to be a file per PPN. At ~1.6 KB of
content each in 4 KB blocks, 259 MB on disk held 111 MB of data — 150 MB lost to
block granularity alone — and the volume's inode table has run out once already.
A row per PPN costs one inode, makes "which titles still need a detail page" an
indexed predicate rather than a directory walk, and makes a write atomic.

**Timestamps are columns, not fields inside the record.** They describe our
dealings with a title rather than the title itself, so a reparse can rewrite the
parse without touching the history.

Deliberately not ``catalog.db``: that one is derived and is thrown away and
rebuilt on every normalize; this one is the source and is only ever added to.
"""

from __future__ import annotations

import datetime
import gzip
import json
import os
import re
import sqlite3
from collections.abc import Iterable, Iterator
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    ppn         TEXT PRIMARY KEY,
    record      TEXT NOT NULL,
    detail_html BLOB,
    first_seen  TEXT NOT NULL,
    updated_at  TEXT,
    detail_at   TEXT,
    removed_at  TEXT
);
CREATE TABLE IF NOT EXISTS cover_attempts (
    ppn         TEXT PRIMARY KEY,
    attempted_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS page_misses (
    ppn         TEXT PRIMARY KEY,
    misses      INTEGER NOT NULL,
    first_at    REAL NOT NULL,
    last_at     REAL NOT NULL
);
"""

# Columns that belong to the row rather than to the record, folded into the dict
# on the way out so everything downstream keeps seeing one flat record.
_STAMPS = ("first_seen", "updated_at", "detail_at", "removed_at")

# Every column a record is made of — deliberately not ``SELECT *``. The page is
# 86% of the store (708 MB against 114 MB of records) and no reader of a *record*
# ever looks at it, but naming it in the projection still drags it off disk. That
# put 1.6 GB through the page cache per normalize (this is walked twice), on a
# machine with 132 MB of cache and a 593 MB catalog to serve — which is how a
# background rebuild came to make every aggregate page on the live site take 20s.
_COLS = "ppn, record, " + ", ".join(_STAMPS)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


_BUSY_TIMEOUT_S = float(os.environ.get("OBC_SQLITE_TIMEOUT_S", "120"))


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) the raw store.

    Two writers on this file is a normal operating state, not an anomaly: the
    daily refresh runs ``scrape --sync`` inside the web machine while an operator
    may run a full walk over the same volume. Both commit per record, so the lock
    is only ever held for a moment — but on the driver's 5-second default one such
    moment killed a multi-hour harvest outright with "database is locked", from
    the very first cell. Wait the other writer out instead (also set as a PRAGMA:
    the connect() timeout does not survive into every code path that opens a
    transaction).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_S)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(_BUSY_TIMEOUT_S * 1000)}")
    conn.executescript(SCHEMA)
    return conn


def _body(rec: dict) -> str:
    """The record without its stamps, canonically ordered so two equal records
    compare equal as text (which is what makes a no-op write detectable)."""
    return json.dumps({k: v for k, v in rec.items()
                       if k not in _STAMPS},
                      ensure_ascii=False, sort_keys=True)


def _to_record(row: sqlite3.Row) -> dict:
    rec = json.loads(row["record"])
    for stamp in _STAMPS:
        if row[stamp]:
            rec[stamp] = row[stamp]
    return rec


def put(conn: sqlite3.Connection, rec: dict, *, live: bool = False) -> bool:
    """Store a record; returns whether anything actually changed.

    ``first_seen`` is set once and never moves; ``updated_at`` moves only when the
    parsed content differs. A pass that finds nothing new writes nothing at all,
    which is what keeps a full harvest from rewriting 69k rows to say the same
    thing.

    ``live=True`` says the caller just saw this title *in the catalog* (a browse
    or sync listing row), which un-marks a removal: a title can come back, and
    without this the stamp survived every later sighting and normalize dropped
    the record forever. Offline passes (reparse) and detail fetches must not set
    it — they walk stored pages, including those of genuinely removed titles.
    """
    if live:
        clear_page_misses(conn, rec["ppn"])
    ppn, blob, now = rec["ppn"], _body(rec), _now()
    row = conn.execute("SELECT record, removed_at FROM records WHERE ppn = ?",
                       (ppn,)).fetchone()
    if row is None:
        conn.execute("INSERT INTO records (ppn, record, first_seen) VALUES (?, ?, ?)",
                     (ppn, blob, now))
        conn.commit()
        return True
    back = live and row["removed_at"] is not None
    if row["record"] == blob:
        if not back:
            return False
        conn.execute("UPDATE records SET removed_at = NULL WHERE ppn = ?", (ppn,))
        conn.commit()
        return True
    if back:
        conn.execute("UPDATE records SET record = ?, updated_at = ?, "
                     "removed_at = NULL WHERE ppn = ?", (blob, now, ppn))
    else:
        conn.execute("UPDATE records SET record = ?, updated_at = ? WHERE ppn = ?",
                     (blob, now, ppn))
    conn.commit()
    return True


def put_detail(conn: sqlite3.Connection, ppn: str, html: str) -> None:
    """Keep the detail page as served, and stamp when it was fetched.

    Compressed per row: the pages are ~33 KB of which the great majority is
    identical AEM chrome, and gzip takes them to ~10 KB. Committed per page — the
    pass that fills this store runs for hours, and an uncommitted page is a page
    that has to be fetched again.
    """
    conn.execute("UPDATE records SET detail_html = ?, detail_at = ? WHERE ppn = ?",
                 (gzip.compress(html.encode("utf-8"), 6), _now(), ppn))
    conn.commit()


def get(conn: sqlite3.Connection, ppn: str) -> dict | None:
    row = conn.execute(f"SELECT {_COLS} FROM records WHERE ppn = ?",
                       (ppn,)).fetchone()
    return _to_record(row) if row else None


def detail_html(conn: sqlite3.Connection, ppn: str) -> str | None:
    row = conn.execute("SELECT detail_html FROM records WHERE ppn = ?",
                       (ppn,)).fetchone()
    if row is None or row["detail_html"] is None:
        return None
    return gzip.decompress(row["detail_html"]).decode("utf-8")


def iter_records(conn: sqlite3.Connection) -> Iterator[dict]:
    """Every record, in ppn order. Streams: normalize walks this twice, and 69k
    records in memory is not something a 512 MB machine should be asked to hold."""
    for row in conn.execute(f"SELECT {_COLS} FROM records ORDER BY ppn"):
        yield _to_record(row)


def iter_details(conn: sqlite3.Connection) -> Iterator[tuple[str, str]]:
    """``(ppn, html)`` for every stored page — what ``obc reparse`` walks."""
    for row in conn.execute(
            "SELECT ppn, detail_html FROM records "
            "WHERE detail_html IS NOT NULL ORDER BY ppn"):
        yield row["ppn"], gzip.decompress(row["detail_html"]).decode("utf-8")


def without_detail(conn: sqlite3.Connection) -> list[dict]:
    """Records holding no stored page — exactly the ones still to fetch.

    One predicate, where there used to be two passes with two selectors. Keeping
    the page removes the second reason to go back: ``--enrich`` skipped anything
    that already had an ISBN and so could never capture the cross-links, and
    ``--relink`` existed only to walk those same pages again. A record with no
    slug has no URL to fetch, so it is not a candidate.
    """
    return [_to_record(row) for row in conn.execute(
        f"SELECT {_COLS} FROM records WHERE detail_html IS NULL "
        "AND json_extract(record, '$.slug') IS NOT NULL ORDER BY ppn")]


def known_ppns(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT ppn FROM records")}


def live_ppns(conn: sqlite3.Connection) -> set[str]:
    """PPNs not currently marked removed — the base for removal reconciliation:
    measuring "how much disappeared this run" against *all* known rows counts
    every historical removal again, and past a threshold's worth of history no
    fresh removal would ever pass it."""
    return {r[0] for r in conn.execute(
        "SELECT ppn FROM records WHERE removed_at IS NULL")}


def live_count(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM records WHERE removed_at IS NULL").fetchone()[0]


def ppn_by_isbn(conn: sqlite3.Connection) -> dict[str, str]:
    """``{isbn: ppn}`` for every known title, removed ones included.

    The site now links by ISBN, while titles from before that are stored (and
    addressed on our own site) by PPN. A title first seen since then has no PPN
    at all and is stored under its ISBN. If two rows share an ISBN, a live row
    beats a removed one and a PPN beats an ISBN key.
    """
    return {re.sub(r"\D", "", isbn): ppn for ppn, isbn in conn.execute(
        "SELECT ppn, json_extract(record, '$.isbn') AS isbn FROM records "
        "WHERE isbn IS NOT NULL ORDER BY removed_at IS NULL, length(ppn) DESC")}


def cover_candidates(conn: sqlite3.Connection, retry_before: float) -> Iterator[sqlite3.Row]:
    """Stream only the fields needed to select live titles for cover refresh.

    ``attempted_at`` is set for a title whose last attempt gave no newer cover; it is
    left out until that attempt is older than ``retry_before``.
    """
    yield from conn.execute(
        """
        SELECT r.ppn, json_extract(r.record, '$.slug') AS slug,
               CAST(json_extract(r.record, '$.year') AS INTEGER) AS year,
               json_extract(r.record, '$.cover_url') AS cover_url,
               json_extract(r.record, '$.isbn') AS isbn,
               a.attempted_at
        FROM records r LEFT JOIN cover_attempts a ON a.ppn = r.ppn
        WHERE r.removed_at IS NULL AND slug <> ''
          AND (a.ppn IS NULL OR a.attempted_at <= ?)
        """, (retry_before,),
    )


def note_cover_attempt(conn: sqlite3.Connection, ppn: str, attempted_at: float) -> None:
    conn.execute(
        "INSERT INTO cover_attempts (ppn, attempted_at) VALUES (?, ?) "
        "ON CONFLICT(ppn) DO UPDATE SET attempted_at = excluded.attempted_at",
        (ppn, attempted_at),
    )


def clear_cover_attempt(conn: sqlite3.Connection, ppn: str) -> None:
    conn.execute("DELETE FROM cover_attempts WHERE ppn = ?", (ppn,))


def note_page_miss(conn: sqlite3.Connection, ppn: str, at: float) -> None:
    """Count a detail page that does not exist, at most once a day: two passes that
    overlap see the same outage, not two."""
    conn.execute(
        "INSERT INTO page_misses (ppn, misses, first_at, last_at) VALUES (?, 1, ?, ?) "
        "ON CONFLICT(ppn) DO UPDATE SET misses = misses + 1, last_at = excluded.last_at "
        "WHERE excluded.last_at - last_at >= 86400", (ppn, at, at))


def clear_page_misses(conn: sqlite3.Connection, ppn: str) -> None:
    """The title was seen, or its page answered something else: start from zero.
    Commits only when there was something to clear, and joins an open transaction."""
    if conn.execute("SELECT 1 FROM page_misses WHERE ppn = ?", (ppn,)).fetchone():
        outer = conn.in_transaction
        conn.execute("DELETE FROM page_misses WHERE ppn = ?", (ppn,))
        if not outer:
            conn.commit()


def note_listed(conn: sqlite3.Connection, ppn: str) -> None:
    """A listing shows this title, unchanged. The misses go first: once they are gone
    no other pass can mark it removed, so a stamp found after that is an old one."""
    clear_page_misses(conn, ppn)
    if conn.execute("SELECT 1 FROM records WHERE ppn = ? AND removed_at IS NOT NULL",
                    (ppn,)).fetchone():
        conn.execute("UPDATE records SET removed_at = NULL WHERE ppn = ?", (ppn,))
        conn.commit()


def long_missing(conn: sqlite3.Connection, misses: int, first_before: float) -> set[str]:
    """Titles whose page was missing ``misses`` times in a row, since ``first_before``."""
    return {r[0] for r in conn.execute(
        "SELECT ppn FROM page_misses WHERE misses >= ? AND first_at <= ?",
        (misses, first_before))}


def mark_removed(conn: sqlite3.Connection, ppns: Iterable[str]) -> int:
    """Stamp ``removed_at`` on titles the catalog no longer lists (the UI hides
    them). The row stays: the stored page is still the best answer we have about
    that title, and a title can come back (``put(..., live=True)`` un-marks it).
    Already-stamped rows keep their original date — every complete run passes the
    full missing set, and re-stamping would turn "removed since March" into
    "removed since yesterday" and make the daily removal count meaningless."""
    rows = [(_now(), ppn) for ppn in ppns]
    cur = conn.executemany(
        "UPDATE records SET removed_at = ? WHERE ppn = ? AND removed_at IS NULL",
        rows)
    conn.commit()
    return cur.rowcount


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]


def detail_count(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM records WHERE detail_html IS NOT NULL").fetchone()[0]
