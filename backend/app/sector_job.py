"""Builds the live Sectors & Themes page from the stored archive and weekly pulls, in the background (contract 0235).

The update is a chain of short-lived child processes (`python -m ...`), so that no process holds both the database stack and the
model, and each one's memory goes back to the operating system when it exits. The chain, in a fresh temp folder:

    export                (database)  plan the chain; write the archive or state, and the pulls it needs
    initial               (compute)   refold only: the archive as a state with nothing folded
    parse <id>            (compute)   a pull whose parsed copy was pruned, from its workbook
    fold <id>             (compute)   one pull folded into the state: once per pull, so a refold never holds more than one
    rebuild               (compute)   the state -> the page
    import                (database)  store the new state and page

The slowest step peaks near 220 MB. The whole chain holds the app-wide heavy-job slot (app/heavy_jobs.py), which the Markets
rebuild and price download also take, so two heavy jobs never overlap. A failed step fails the run and the previous page stays
live. The web process only orchestrates: it starts children and reads their last output line.

`request_update` is the trigger. It is non-blocking and coalescing like macro_build.request_rebuild: one run at a time, and any
number of requests during a run schedule exactly one more. The trigger lives in memory, so a restart that kills a run loses it;
GET /macro/sectors heals that by comparing `current_key()` with the newest page's key on every request. A key whose run failed
is not retried for macro_build.RETRY_FAILED_AFTER: the same inputs fail the same way.

In-process state assumes a single web process (WEB_CONCURRENCY=1), as macro_build does.

Tier 3: app.db, app.jobrun, app.heavy_jobs, app.macro_build, app.sector_pipeline_db, app.sector_state, app.sector_store.
"""

import json
import logging
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app import sector_pipeline_db, sector_state, sector_store
from app.db import session
from app.heavy_jobs import heavy_slot
from app.jobrun import record_run
from app.macro_build import RETRY_FAILED_AFTER, BuildRun, _as_utc
from app.models import JobRun, SectorSnapshot

logger = logging.getLogger(__name__)

JOB_NAME = "sector_update"
STEP_TIMEOUT_S = 900
PARSE_TIMEOUT_S = 300
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_TAIL_LINES = 6
_DB = "app.sector_pipeline_db"
_COMPUTE = "app.sector_pipeline_compute"


# --------------------------------------------------------------------------- reading, for the web process


def current_key() -> str | None:
    """What the page should be built from now ("<archive id>:<state version>:<live pull ids>"): light SQL, no pandas work.
    None until an archive is loaded."""
    return sector_pipeline_db.current_key(sector_state.STATE_VERSION)


def latest_snapshot_meta() -> tuple[int, str] | None:
    """(id, inputs_key) of the newest page, without loading its body."""
    with session() as db:
        row = db.execute(select(SectorSnapshot.id, SectorSnapshot.inputs_key).order_by(SectorSnapshot.id.desc()).limit(1)).first()
    return None if row is None else (row.id, row.inputs_key)


def snapshot_body(snapshot_id: int) -> bytes:
    """The exact JSON bytes of one page. KeyError when it no longer exists."""
    with session() as db:
        body = db.scalar(select(SectorSnapshot.body).where(SectorSnapshot.id == snapshot_id))
    if body is None:
        raise KeyError(snapshot_id)
    return bytes(body)


def last_run() -> BuildRun | None:
    """The newest recorded update run, whatever its outcome, shaped like macro_build.last_build."""
    with session() as db:
        row = db.execute(
            select(JobRun.status, JobRun.started_at, JobRun.finished_at, JobRun.detail)
            .where(JobRun.job_name == JOB_NAME).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(1)).first()
    if row is None:
        return None
    detail = row.detail if isinstance(row.detail, dict) else {}
    result = detail.get("result")
    error = detail.get("error")
    message = error.get("message") if isinstance(error, dict) else None
    lines = [line.strip() for line in message.splitlines() if line.strip()] if isinstance(message, str) else []
    return BuildRun(row.status, _as_utc(row.started_at), _as_utc(row.finished_at),
                    result if isinstance(result, str) and result else None, lines[-1] if lines else None)


# --------------------------------------------------------------------------- the chain


def _run_child(args: list[str], timeout_s: float) -> tuple[int, str, str]:
    """One child process: (exit code, stdout, stderr). `args` starts with the module to run. Tests replace this."""
    done = subprocess.run([sys.executable, "-m", *args], cwd=_BACKEND_DIR, capture_output=True, text=True, timeout=timeout_s)
    return done.returncode, done.stdout, done.stderr


def _last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _step(name: str, args: list[str], steps: list[dict]) -> dict:
    """Run one child, check it, and record its final JSON line. RuntimeError names the step."""
    timeout_s = PARSE_TIMEOUT_S if name == "parse" else STEP_TIMEOUT_S
    try:
        code, out, err = _run_child(args, timeout_s)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"The {name} step did not finish within {timeout_s} s") from None
    if code != 0:
        refusal = None
        try:
            refusal = json.loads(_last_line(out)).get("error") if code == 2 else None
        except (ValueError, AttributeError):
            pass
        tail = "\n".join([line for line in (err or out).strip().splitlines() if line.strip()][-_TAIL_LINES:])
        raise RuntimeError(f"The {name} step failed: {refusal or tail or f'exit {code}'}")
    try:
        info = json.loads(_last_line(out))
    except ValueError:
        raise RuntimeError(f"The {name} step printed no result line: {_last_line(out)[:200]!r}") from None
    steps.append(info)
    return info


def _chain(directory: str, steps: list[dict]) -> str:
    """Plan, fold and rebuild. Returns the result: "unchanged", "folded N", "rebuilt" (the state was current, only the page was
    missing) or "refolded N"."""
    _step("export", [_DB, "export", directory, str(sector_state.STATE_VERSION), str(sector_store.PARSE_VERSION)], steps)
    plan = json.loads((Path(directory) / "plan.json").read_text())
    if plan["mode"] == "unchanged":
        return "unchanged"
    if plan["mode"] == "refold":
        _step("initial", [_COMPUTE, "initial", directory], steps)
    for pull_id in plan["pull_ids"]:  # one process per pull: a refold of a year never holds more than one pull
        if pull_id in plan["xlsx"]:
            _step("parse", [_COMPUTE, "parse", directory, str(pull_id)], steps)
        _step("fold", [_COMPUTE, "fold", directory, str(pull_id)], steps)
    _step("rebuild", [_COMPUTE, "rebuild", directory], steps)
    _step("import", [_DB, "import", directory], steps)
    n = len(plan["pull_ids"])
    return f"refolded {n}" if plan["mode"] == "refold" else (f"folded {n}" if n else "rebuilt")


def run_once(now: datetime | None = None) -> dict:
    """One full update, synchronously: {"result": ..., "steps": [each step's JSON, in order]}. Holds the heavy-job slot for the
    whole chain and is recorded in job_runs; a failure raises (and is recorded) and leaves the live page and state untouched."""
    started_at = now or datetime.now(timezone.utc)
    steps: list[dict] = []
    with heavy_slot("sector_update"):
        with record_run(JOB_NAME, started_at) as detail:
            detail["steps"] = steps  # filled as the chain goes, so a failed run shows how far it got
            directory = tempfile.mkdtemp(prefix="sector_update_")
            try:
                detail["result"] = _chain(directory, steps)
            finally:
                shutil.rmtree(directory, ignore_errors=True)
    return {"result": detail["result"], "steps": steps}


# --------------------------------------------------------------------------- the trigger

_STATE_LOCK = threading.Lock()
_running = False  # a runner thread owns the update loop; set and cleared only under _STATE_LOCK
_pending = False  # a request arrived while an update was running
_failed: dict[str, datetime] = {}  # inputs key -> when its update last failed; in-process, under _STATE_LOCK


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _recently_failed(key: str) -> bool:
    """Caller holds _STATE_LOCK."""
    failed_at = _failed.get(key)
    return failed_at is not None and _now() - failed_at < RETRY_FAILED_AFTER


def _note_attempt(key: str | None, failed: bool) -> None:
    if key is None:
        return
    with _STATE_LOCK:
        now = _now()
        for old in [k for k, failed_at in _failed.items() if now - failed_at >= RETRY_FAILED_AFTER]:
            del _failed[old]
        if failed:
            _failed[key] = now
        else:
            _failed.pop(key, None)


def _attempted_key() -> str | None:
    """The key this run will build, read before it starts. A failure to read it costs only the failure memo, never the run."""
    try:
        return current_key()
    except Exception:
        logger.exception("app.sector_job: could not read the inputs key")
        return None


def _run_loop() -> None:
    global _running, _pending
    follow_up = False
    while True:
        with _STATE_LOCK:
            _pending = False
        key = _attempted_key()
        with _STATE_LOCK:
            # The first run was requested explicitly (request_update already checked its key). A follow-up was requested while
            # a run was going, possibly for the very key that run then failed on.
            skip = follow_up and key is not None and _recently_failed(key)
        if not skip:
            try:
                run_once()
            except Exception:  # one failed update must not kill the runner; record_run has recorded it
                logger.exception("app.sector_job: the update failed")
                _note_attempt(key, failed=True)
            else:
                _note_attempt(key, failed=False)
        follow_up = True
        with _STATE_LOCK:
            if not _pending:
                _running = False
                return


def _spawn(target) -> None:
    """Tests replace this so no test starts the real update."""
    threading.Thread(target=target, name="sector-update", daemon=True).start()


def request_update(key: str | None = None) -> None:
    """Ask for an update without waiting for it. While one runs, any number of requests cause exactly one more run afterwards.
    With a `key` whose update failed less than RETRY_FAILED_AFTER ago, nothing is scheduled; a request without one always is,
    so a manual trigger can force a run."""
    global _running, _pending
    with _STATE_LOCK:
        if key is not None and _recently_failed(key):
            return
        if _running:
            _pending = True
            return
        _running = True
    try:
        _spawn(_run_loop)
    except BaseException:  # the runner never started, so nothing would ever clear the flag
        with _STATE_LOCK:
            _running = False
        raise


def running() -> bool:
    with _STATE_LOCK:
        return _running
