"""Runs contract 0220's price download (`python -m app.macro_price_download`) as a background job and
reports what it is doing (contract 0221).

The download is a subprocess for the reason the Macro rebuild is: it holds pandas and about 1,800 Yahoo
histories, and a crash in it must not take the API down. The runner thread reads its output line by line,
turning `chunk i/n:` lines into progress for `GET /macro/activity`, and requests a Macro rebuild when the
download succeeds.

A trigger comes from a FactSet upload or revert (never refused) or from the button (refused while a download
runs, and for COOLDOWN after a successful one). Prices are written once, at the end of the subprocess, so a run
killed by a restart leaves no half-written prices; the `app_state` marker written at the start is what lets
`price_job_status` say "interrupted" afterwards. There is no resume: the next run starts over.

In-process state assumes a single web process (WEB_CONCURRENCY=1), exactly as macro_build and the universe
sweep do.

Tier 3: app.db, app.jobrun, app.macro_build, app.models.
"""

import logging
import re
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app import macro_build
from app.db import session
from app.heavy_jobs import heavy_slot
from app.jobrun import record_run
from app.macro_build import current_inputs_key, request_rebuild
from app.models import AppState, JobRun

logger = logging.getLogger(__name__)

JOB_NAME = "macro_prices"  # job_runs.job_name
STATE_KEY = "macro_prices_started"  # app_state key: started_at of the newest run that began
COOLDOWN = timedelta(hours=24)
WORKER_TIMEOUT_S = 25 * 60  # 0220's 12-minute retry budget plus about 8 minutes of download, with margin
_CHUNK_LINE = re.compile(r"^\s*chunk (\d+)/(\d+):")
_RESULT_LINE = re.compile(r"requested (\d+) tickers, wrote (\d+) rows")
_KEPT_LINES = 20
# record_run keeps the first 500 characters of an exception message, so the message is the output's tail
# trimmed to that: the last line, which carries the real error, must survive the truncation.
_ERROR_CHARS = 500
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_INTERRUPTED = "The last download stopped before it finished (the server restarted). Start it again."


class PriceJobRunning(Exception):
    pass


class PriceJobCooldown(Exception):
    def __init__(self, unlocks_at: datetime):
        super().__init__(f"Prices were downloaded recently. The next manual download is allowed at {unlocks_at.isoformat()}.")
        self.unlocks_at = unlocks_at


# --------------------------------------------------------------------------- state

_STATE_LOCK = threading.Lock()
_running = False  # a runner thread owns the loop; set only under _STATE_LOCK
_pending = False  # an automatic request arrived while a run was going: exactly one more run follows
_pending_by: str | None = None
_progress: tuple[str, int | None, int | None] | None = None  # (phase, chunk, chunks) of the current run
_requested_by: str | None = None  # of the current run
_trigger = "manual"  # of the current run: "manual" | "upload"
_started_at: datetime | None = None  # of the current run


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    """SQLite (used in tests) hands a DateTime(timezone=True) column back naive; Postgres round-trips it
    tz-aware. Times are written here as UTC, so relabeling a naive read is a relabel, not a guess (the
    same pattern as macro_prices._as_utc)."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _get_state(key: str) -> datetime | None:
    with session() as db:
        row = db.get(AppState, key)
        return _as_utc(row.value_at) if row is not None else None


def _set_state(key: str, value_at: datetime) -> None:
    with session() as db:
        dialect = db.get_bind().dialect.name
        insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
        stmt = insert_fn(AppState).values(key=key, value_at=value_at)
        stmt = stmt.on_conflict_do_update(index_elements=["key"], set_={"value_at": stmt.excluded.value_at})
        db.execute(stmt)


# --------------------------------------------------------------------------- the worker


def _run_worker(detail: dict) -> None:
    """One download: the subprocess, its progress, its outcome. Raises on a non-zero exit or a timeout."""
    global _progress
    with heavy_slot("macro_prices"):  # one heavy child process app-wide (app/heavy_jobs.py)
        process = subprocess.Popen([sys.executable, "-u", "-m", "app.macro_price_download"], cwd=_BACKEND_DIR,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        timed_out = threading.Event()

        def kill() -> None:
            timed_out.set()
            process.kill()

        # The deadline is checked per line below, which a process that goes silent never reaches: the timer
        # covers that, and killing the process ends the read.
        deadline = time.monotonic() + WORKER_TIMEOUT_S
        timer = threading.Timer(WORKER_TIMEOUT_S, kill)
        timer.daemon = True
        timer.start()
        kept: deque[str] = deque(maxlen=_KEPT_LINES)
        retrying = False
        try:
            for raw in process.stdout:
                line = raw.rstrip("\r\n")
                kept.append(line)
                if not retrying and ("retry " in line or "secondary board" in line):
                    retrying = True
                    with _STATE_LOCK:
                        _, chunk, chunks = _progress or ("downloading", None, None)
                        _progress = ("retrying", chunk, chunks)
                elif not retrying:
                    match = _CHUNK_LINE.match(line)
                    if match:
                        with _STATE_LOCK:
                            _progress = ("downloading", int(match.group(1)), int(match.group(2)))
                if time.monotonic() > deadline:
                    kill()
                    break
            returncode = process.wait()
        except BaseException:
            process.kill()
            raise
        finally:
            timer.cancel()
    if timed_out.is_set():
        raise RuntimeError(f"the download did not finish within {WORKER_TIMEOUT_S} s")
    lines = [line for line in kept if line.strip()]
    if returncode != 0:
        detail["returncode"] = returncode
        raise RuntimeError("\n".join(kept)[-_ERROR_CHARS:] or f"the download exited with code {returncode}")
    detail["result"] = lines[-1].strip() if lines else ""
    # A Yahoo throttle of a shared IP looks like a clean exit that wrote almost nothing. That must not count
    # as a success, which would lock the manual button for COOLDOWN with next to no data.
    counted = _RESULT_LINE.search(detail["result"])
    if counted and 2 * int(counted.group(2)) < int(counted.group(1)):
        requested, wrote = counted.group(1), counted.group(2)
        raise RuntimeError(f"Only {wrote} of {requested} tickers came back from Yahoo, so this run counts as failed and can be "
                           f"retried now. The prices that did arrive were saved.")


def _run_once() -> None:
    global _progress, _started_at
    started_at = _now()
    with _STATE_LOCK:
        _started_at = started_at
        _progress = ("downloading", None, None)
        requested_by, trigger = _requested_by, _trigger
    _set_state(STATE_KEY, started_at)
    with record_run(JOB_NAME, started_at) as detail:
        detail["requested_by"] = requested_by
        detail["trigger"] = trigger
        _run_worker(detail)
    # A failed run raised above, so the rebuild is asked for only after a success. It is the router's
    # _rebuild_if_complete: the prices changed, so the inputs key did.
    key = current_inputs_key()
    if key:
        request_rebuild(key)


def _run_loop() -> None:
    global _running, _pending, _progress, _requested_by, _trigger, _started_at
    follow_up = False
    try:
        while True:
            with _STATE_LOCK:
                if follow_up:
                    _requested_by, _trigger = _pending_by, "upload"
                _pending = False
            try:
                _run_once()
            except Exception:  # one failed run must not kill the runner; record_run has recorded it
                logger.exception("app.macro_price_job: the price download failed")
            follow_up = True
            with _STATE_LOCK:
                _progress = None
                if not _pending:
                    _running = False
                    _requested_by = _started_at = None
                    return
    except BaseException:
        with _STATE_LOCK:
            _running = False
            _progress = _requested_by = _started_at = None
        raise


def _spawn(target) -> None:
    """Tests monkeypatch this to run the loop inline."""
    threading.Thread(target=target, name="macro-prices", daemon=True).start()


# --------------------------------------------------------------------------- requests


def _last_success_finished_at() -> datetime | None:
    with session() as db:
        finished = db.scalar(select(JobRun.finished_at).where(JobRun.job_name == JOB_NAME, JobRun.status == "success")
                             .order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(1))
    return _as_utc(finished)


def request_download(requested_by: str, *, manual: bool, now: datetime | None = None) -> None:
    """manual=True (the button):
         - running: raise PriceJobRunning;
         - last *successful* run finished less than COOLDOWN ago: raise PriceJobCooldown(finished_at + COOLDOWN);
         - otherwise: start.
       manual=False (after a FactSet upload or revert):
         - never refused;
         - running: remember ONE follow-up run (like macro_build's _pending);
         - otherwise: start."""
    global _running, _pending, _pending_by, _requested_by, _trigger
    now = _as_utc(now) or _now()
    if manual:
        with _STATE_LOCK:
            running = _running
        if running:
            raise PriceJobRunning()
        finished = _last_success_finished_at()
        if finished is not None and now - finished < COOLDOWN:
            raise PriceJobCooldown(finished + COOLDOWN)
    with _STATE_LOCK:
        if _running:
            if manual:  # a run began between the check above and here
                raise PriceJobRunning()
            _pending, _pending_by = True, requested_by
            return
        _running = True
        _requested_by, _trigger = requested_by, "manual" if manual else "upload"
    try:
        _spawn(_run_loop)
    except BaseException:
        with _STATE_LOCK:
            _running = False
            _requested_by = None
        raise


# --------------------------------------------------------------------------- status


def price_job_status(now: datetime | None = None) -> dict:
    """{"state", "phase", "chunk", "chunks", "started_at", "finished_at", "error", "requested_by", "next_manual_at"}"""
    now = _as_utc(now) or _now()
    with _STATE_LOCK:
        running, progress, current_start, current_by = _running, _progress, _started_at, _requested_by
    with session() as db:
        last = db.execute(
            select(JobRun.status, JobRun.started_at, JobRun.finished_at, JobRun.detail)
            .where(JobRun.job_name == JOB_NAME).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(1)).first()
    marker = _get_state(STATE_KEY)
    last_started = _as_utc(last.started_at) if last is not None else None
    detail = last.detail if last is not None and isinstance(last.detail, dict) else {}

    if running:
        state = "running"
    elif marker is not None and (last is None or last_started < marker):
        state = "interrupted"
    elif last is not None and last.status == "failure":
        state = "failed"
    else:
        state = "idle"

    error = None
    if state == "interrupted":
        error = _INTERRUPTED
    elif state == "failed":
        failure = detail.get("error")
        message = failure.get("message") if isinstance(failure, dict) else None
        lines = [line.strip() for line in message.splitlines() if line.strip()] if isinstance(message, str) else []
        error = lines[-1] if lines else None

    if state == "running":
        started_at = current_start
    elif state == "interrupted":
        started_at = marker
    else:
        started_at = last_started

    success_finished = _last_success_finished_at()
    next_manual_at = success_finished + COOLDOWN if success_finished is not None else None
    if next_manual_at is not None and next_manual_at <= now:
        next_manual_at = None
    phase, chunk, chunks = progress if running and progress is not None else (None, None, None)
    return {
        "state": state, "phase": phase, "chunk": chunk, "chunks": chunks,
        "started_at": started_at, "finished_at": _as_utc(last.finished_at) if last is not None else None,
        "error": error, "requested_by": current_by if running else detail.get("requested_by"),
        "next_manual_at": next_manual_at,
    }


def activity(now: datetime | None = None) -> dict:
    """{"prices": price_job_status(now), "rebuild_running": macro_build.rebuild_running()}"""
    return {"prices": price_job_status(now), "rebuild_running": macro_build.rebuild_running()}
