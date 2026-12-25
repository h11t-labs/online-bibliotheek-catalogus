"""Tests for the refresh runner (obc.web.scheduler) — no subprocesses, no network.

The actual work (_run -> subprocess) is stubbed; we only exercise the single-flight
lock and the full-vs-sync command selection."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from datetime import datetime

import pytest

from obc import normalize, scrape
from obc.web import scheduler


@pytest.fixture(autouse=True)
def walk_marker(tmp_path, monkeypatch):
    """A walk that just finished, so a seeded volume takes the plain incremental
    sync unless a test ages or removes this."""
    marker = tmp_path / "last_walk.json"
    marker.write_text("{}")
    monkeypatch.setattr(scrape, "WALK_MARKER", marker)
    monkeypatch.delenv("OBC_WALK_EVERY_DAYS", raising=False)
    monkeypatch.delenv("OBC_COVERS", raising=False)
    return marker


def _wait_until(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


def _seed_store(tmp_path) -> None:
    """One harvested record, which is what "the volume has something to refresh
    from" means."""
    from obc import raw
    conn = raw.connect(tmp_path / "raw.db")
    raw.put(conn, {"ppn": "1", "slug": "a"})
    conn.close()


def test_trigger_refresh_is_single_flight(monkeypatch):
    # Never touch real data: neutralise the disk-reclaim step _run_locked runs.
    monkeypatch.setattr(normalize, "_reclaim_disk", lambda *a, **k: None)

    started = threading.Event()
    release = threading.Event()

    def blocking_run(cmds):
        started.set()
        release.wait(timeout=5)

    monkeypatch.setattr(scheduler, "_run", blocking_run)

    # First trigger acquires the lock and starts the (blocked) worker.
    assert scheduler.trigger_refresh(["scrape", "--sync"]) is True
    assert started.wait(timeout=5)
    # While it holds the lock, a second trigger is refused (-> caller answers 409).
    assert scheduler.trigger_refresh(["scrape", "--sync"]) is False

    # Let the worker finish; the lock is released in _run_locked's finally.
    release.set()
    assert _wait_until(lambda: not scheduler._lock.locked())
    # A fresh trigger now succeeds again (release is set, so this worker exits fast).
    assert scheduler.trigger_refresh(["scrape", "--sync"]) is True
    assert _wait_until(lambda: not scheduler._lock.locked())


def test_trigger_refresh_releases_the_lock_when_the_command_build_fails(monkeypatch):
    """_default_cmds used to run *after* the lock was acquired: one exception there
    (an unreadable volume, say) held the lock forever, and every later refresh
    answered 409 until a restart."""
    import pytest

    def boom():
        raise RuntimeError("volume unreadable")

    monkeypatch.setattr(scheduler, "_default_cmds", boom)
    with pytest.raises(RuntimeError):
        scheduler.trigger_refresh()
    assert not scheduler._lock.locked()

    # and the next refresh still goes through (explicit cmds, stubbed run)
    monkeypatch.setattr(normalize, "_reclaim_disk", lambda *a, **k: None)
    monkeypatch.setattr(scheduler, "_run", lambda cmds: None)
    assert scheduler.trigger_refresh([["scrape", "--sync"]]) is True
    assert _wait_until(lambda: not scheduler._lock.locked())


def test_seeded_treats_an_unreadable_raw_store_as_seeded(monkeypatch):
    """A failed read must not read as "empty volume".

    raw.connect raises sqlite3.OperationalError (not OSError) on a corrupt or
    read-only volume — and on a locked one, since it runs the schema script. It
    must not crash out of the refresh, but answering "unseeded" sends a populated
    volume down the full-harvest path: hours of requests off one transient lock.
    """
    import sqlite3

    from obc import raw

    def boom(path):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(raw, "connect", boom)
    assert scheduler._seeded() is True
    assert scheduler._default_cmds()[0] == ["scrape", "--sync"]


def test_default_cmds_full_on_empty_sync_when_seeded(tmp_path, monkeypatch):
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.delenv("OBC_ENRICH", raising=False)

    # empty store -> a full harvest
    assert scheduler._default_cmds()[0] == ["scrape", "--full"]

    # once a record file exists -> an incremental sync
    _seed_store(tmp_path)
    assert scheduler._default_cmds()[0] == ["scrape", "--sync"]


def test_default_cmds_refreshes_recency_on_incremental_path(tmp_path, monkeypatch):
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.delenv("OBC_ENRICH", raising=False)

    # a full harvest already collects recency -> no separate --recent step
    assert ["scrape", "--recent"] not in scheduler._default_cmds()

    # incremental path can't re-derive recency from --sync, so it runs --recent
    _seed_store(tmp_path)
    assert ["scrape", "--recent"] in scheduler._default_cmds()


def test_default_cmds_normalizes_first_when_the_schema_is_stale(tmp_path, monkeypatch):
    """The deploy that renames the tables finds the old DB on the volume, and the
    site 503s until the shape matches. Rebuilding from the records already there is
    minutes; waiting out sync -> lists -> normalize is not."""
    import sqlite3

    from obc import db

    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    _seed_store(tmp_path)   # seeded volume
    monkeypatch.delenv("OBC_ENRICH", raising=False)

    stale = tmp_path / "stale.db"
    conn = sqlite3.connect(stale)
    conn.executescript("CREATE TABLE books (ppn TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB", stale)
    assert scheduler._schema_stale() is True
    assert scheduler._default_cmds()[0] == ["normalize"]

    current = tmp_path / "current.db"
    conn = sqlite3.connect(current)
    conn.executescript("CREATE TABLE works (work_id TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB", current)
    assert scheduler._schema_stale() is False
    assert scheduler._default_cmds()[0] == ["scrape", "--sync"]

    # no DB at all is the fresh-volume case: the full-harvest path handles it
    monkeypatch.setattr(db, "DEFAULT_DB", tmp_path / "absent.db")
    assert scheduler._schema_stale() is False
    assert ["normalize"] not in scheduler._default_cmds()[:1]


def test_default_cmds_walks_the_listing_before_covers_expire(tmp_path, monkeypatch,
                                                              walk_marker):
    """Cover signatures expire about two months after signing, and --sync only
    reaches the newest titles, so the refresh has to walk everything regularly."""
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.delenv("OBC_ENRICH", raising=False)
    _seed_store(tmp_path)
    assert scheduler._default_cmds()[0] == ["scrape", "--sync"]

    fifteen_days_ago = time.time() - 15 * 86400
    os.utime(walk_marker, (fifteen_days_ago, fifteen_days_ago))
    cmds = scheduler._default_cmds()
    # after everything else: a refused or hours-long walk must not hold up new titles
    assert cmds[0] == ["scrape", "--sync"]
    assert cmds[-2:] == [["normalize"], ["scrape", "--browse"]]

    monkeypatch.setenv("OBC_WALK_EVERY_DAYS", "30")
    assert ["scrape", "--browse"] not in scheduler._default_cmds()

    # a volume from before the marker existed heals on its first refresh
    walk_marker.unlink()
    assert scheduler._default_cmds()[-1] == ["scrape", "--browse"]


def test_covers_are_gated_and_follow_the_harvest_and_details(tmp_path, monkeypatch, walk_marker):
    monkeypatch.setattr(scrape, "RAW_DB", tmp_path / "raw.db")
    monkeypatch.setattr(scheduler, "_schema_stale", lambda: False)
    monkeypatch.setenv("OBC_ENRICH", "1")
    monkeypatch.setenv("OBC_COVERS", "1")
    assert ["scrape", "--covers"] not in scheduler._default_cmds()
    _seed_store(tmp_path)
    walk_marker.unlink()
    assert scheduler._default_cmds() == [
        ["scrape", "--sync"], ["scrape", "--details", "--rate", "1"], ["scrape", "--recent"],
        ["scrape", "--covers"], ["lists", "update"], ["normalize"], ["scrape", "--browse"],
    ]
    monkeypatch.setenv("OBC_COVERS", "0")
    assert ["scrape", "--covers"] not in scheduler._default_cmds()


def test_refresh_records_failures_and_runs_the_remaining_commands(monkeypatch):
    monkeypatch.setattr(scheduler, "last_refresh", None)
    cmds = [["scrape", "--browse"], ["scrape", "--details"], ["scrape", "--covers"],
            ["lists", "update"], ["normalize"]]
    calls = []

    def run(argv, *, check):
        assert check is True
        assert argv[0] == "obc"
        cmd = argv[1:]
        calls.append(cmd)
        if cmd == ["scrape", "--browse"]:
            raise subprocess.CalledProcessError(1, argv)
        if cmd == ["lists", "update"]:
            raise OSError("failed to start")

    monkeypatch.setattr(scheduler.subprocess, "run", run)
    errors = []
    sink = scheduler.logger.add(errors.append, level="ERROR")
    try:
        scheduler._run(cmds)
        outcome = scheduler.last_refresh
        assert outcome is not None
        assert outcome["failed"] == ["scrape --browse", "lists update"]
        assert datetime.fromisoformat(outcome["finished_at"]).tzinfo is not None
        assert calls == cmds
        assert len(errors) == 1
        assert "scrape --browse, lists update" in errors[0]

        scheduler._run([["normalize"]])
        assert scheduler.last_refresh and scheduler.last_refresh["failed"] == []
        assert len(errors) == 1
    finally:
        scheduler.logger.remove(sink)
