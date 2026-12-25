"""Catalog-refresh runner for the web service.

The refresh must run *inside* the web machine because that's where the SQLite
volume is mounted (a Fly volume attaches to one machine). A stateless external
cron can't do the work itself — it hits the token-protected ``POST /admin/refresh``
endpoint, which calls :func:`trigger_refresh`. The work (incremental sync + lists
+ normalize) runs in a background thread so the HTTP request returns immediately.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import threading
import time
from datetime import UTC, datetime
from typing import TypedDict

from ..log import logger

# The installed console script, not `uv run obc`: `uv run` re-syncs the env on
# every call (including the "dev" group), so each refresh step would re-resolve
# and hit PyPI. Resolved via PATH — the image puts /app/.venv/bin there, and a
# local `uv run obc serve` exports the same venv to child processes.
_OBC = ["obc"]

_lock = threading.Lock()  # ensures only one refresh runs at a time


class RefreshOutcome(TypedDict):
    finished_at: str
    failed: list[str]


last_refresh: RefreshOutcome | None = None


def _seeded() -> bool:
    """True once the volume holds harvested records to refresh from. On a fresh
    volume (first deploy) there are none, so we do a full harvest instead of an
    incremental sync that would only pick up the newest titles.

    A read that *fails* is not an empty volume. Answering False there sends a
    populated 69k-record volume down the full-harvest path — hours of requests at
    the library, off one transient error (a concurrent writer holding the lock
    long enough is exactly such an error, and `raw.connect` writes: it runs the
    schema script). The cheap wrong answer is to sync a fresh volume — visible
    within a day and fixed by one `--full`; the expensive one is unprompted mass
    re-enumeration. So an unreadable store counts as seeded, loudly.
    """
    from .. import raw
    from ..scrape import RAW_DB
    # sqlite3.Error too: SQLite opens lazily, so a corrupt/full/read-only volume
    # surfaces as OperationalError — on connect or on the first query.
    try:
        conn = raw.connect(RAW_DB)
    except (OSError, sqlite3.Error) as e:
        logger.warning(f"[refresh] kan de raw store niet lezen ({e}) — "
                       "aangenomen dat hij gevuld is (incrementele sync)")
        return True
    try:
        return raw.count(conn) > 0
    except sqlite3.Error as e:
        logger.warning(f"[refresh] kan de raw store niet tellen ({e}) — "
                       "aangenomen dat hij gevuld is (incrementele sync)")
        return True
    finally:
        conn.close()


def _schema_stale() -> bool:
    """True when the live DB predates the works schema — then a normalize from
    the records already on disk fixes the shape in minutes, instead of the site
    503ing behind a full sync pipeline."""
    from .. import db
    try:
        conn = sqlite3.connect(f"file:{db.DEFAULT_DB}?mode=ro", uri=True)
        try:
            return not conn.execute("SELECT 1 FROM sqlite_master "
                                    "WHERE type='table' AND name='works'").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return False   # no DB at all -> the full-harvest path handles it


def _walk_due() -> bool:
    """True when the last listing walk over the whole catalog is older than
    ``OBC_WALK_EVERY_DAYS`` (default 14), or there has never been one.

    A complete walk can detect removals and refresh cover signatures. The
    detail-based cover pass can refresh signatures if the walk is refused, which
    it has been since November 2026 (searches with a filter answer 429).
    """
    from ..scrape import WALK_MARKER
    days = float(os.environ.get("OBC_WALK_EVERY_DAYS", "14"))
    try:
        age_s = time.time() - WALK_MARKER.stat().st_mtime
    except OSError:
        return True
    return age_s > days * 86400


def _default_cmds() -> list[list[str]]:
    """The refresh pipeline: harvest (full on an empty volume, else incremental),
    optionally fill in detail-only fields and refresh expiring covers, refresh
    the recency ranking and curated lists, then normalize.

    E-reader/genre facets ride the incremental path via ``--details`` (new titles'
    detail pages carry both), so they no longer need a periodic full re-enumeration.
    Recency is a cheap bounded scan, refreshed here on the incremental path (a
    ``--full`` harvest already collects it).

    Every couple of weeks ``--browse``, the full listing walk, runs as well: it
    concludes removals, which a sync never can. It comes last, after normalize.
    It used to replace the sync, so while the library refused it no new title came
    in either, and at one listing page per ten seconds it takes hours that nothing
    else should wait for. Its findings are published by the next refresh."""
    seeded = _seeded()
    cmds = [["scrape", "--sync" if seeded else "--full"]]
    if seeded and _schema_stale():
        # The deploy that renames the tables finds the old DB on the volume, and
        # the site 503s until the shape matches. Rebuilding from the records
        # already there is minutes; waiting out sync -> lists -> normalize is not.
        cmds.insert(0, ["normalize"])
    if os.environ.get("OBC_ENRICH") == "1":
        cmds.append(["scrape", "--details", "--rate", "1"])
    if seeded:  # --full already ranks recency; the incremental path must refresh it
        cmds.append(["scrape", "--recent"])
    if seeded and os.environ.get("OBC_COVERS") == "1":
        cmds.append(["scrape", "--covers"])
    cmds += [["lists", "update"], ["normalize"]]
    if seeded and _walk_due():
        cmds.append(["scrape", "--browse"])
    return cmds


def _run(cmds: list[list[str]]) -> None:
    global last_refresh
    failed: list[str] = []
    for cmd in cmds:
        command = " ".join(cmd)
        logger.info(f"[refresh] gestart: {command}")
        try:
            subprocess.run(_OBC + cmd, check=True)
        except (subprocess.CalledProcessError, OSError) as e:
            failed.append(command)
            logger.warning(f"[refresh] {command} mislukt: {e}")
    last_refresh = {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "failed": failed,
    }
    if failed:
        logger.error(f"[refresh] mislukte opdrachten: {', '.join(failed)}")


def _run_locked(cmds: list[list[str]]) -> None:
    try:
        # Free disk before scraping so even the incremental sync + lists writes fit
        # on a tight volume (drops stale WAL/journal sidecars + the HTML cache).
        try:
            from .. import db
            from ..normalize import RAW_DIR, _reclaim_disk
            _reclaim_disk(db.DEFAULT_DB, RAW_DIR)
        except Exception as e:  # never let cleanup abort the refresh
            logger.warning(f"[refresh] disk reclaim skipped: {e}")
        _run(cmds)
    finally:
        _lock.release()


def trigger_refresh(cmds: list[list[str]] | None = None) -> bool:
    """Start a refresh in a background thread. Returns False if one is already
    running (so callers can answer 409)."""
    # Built before the lock: an exception in _default_cmds (unreadable volume,
    # say) after acquiring would hold the lock forever — every later refresh
    # would 409 until a restart.
    cmds = cmds or _default_cmds()
    if not _lock.acquire(blocking=False):
        return False
    try:
        threading.Thread(target=_run_locked, args=(cmds,), daemon=True).start()
    except BaseException:  # noqa: BLE001 — the thread never started, so nothing else releases
        _lock.release()
        raise
    return True
