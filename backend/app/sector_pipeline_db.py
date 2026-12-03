"""The database steps of the Sectors & Themes update chain (contract 0235): `export` and `import`.

    python -m app.sector_pipeline_db export <dir> <state_version> <parse_version>
    python -m app.sector_pipeline_db import <dir>

The update is a chain of short-lived child processes (app/sector_job.py), and no process holds both the database stack and the
model: this module is the database half and the compute half (app/sector_pipeline_compute.py) is the model half. Together they
fit in 512 MB beside the web process; one process doing both peaks at 350-390 MB. So this module never imports pandas, numpy or
anything in `app.sector_*` (the blobs are moved around as bytes and never unpickled), and the compute half never imports SQLAlchemy.

`export` decides what the chain must do and writes the files the compute steps need into <dir>: an unchanged key (nothing to do),
a fold (the stored state is a prefix of the live pulls: write it and the pulls it lacks) or a refold (anything else: write the
archive and every live pull). A pull whose parsed copy is gone (pruned, or from another parse version) is written as its
workbook, for the compute `parse` step. `import` stores the new state (when something was folded) and the new page, keeps the
newest few of each, and prunes the parsed copy of old folded pulls.

Every invocation prints, as its last stdout line, one JSON object {"step", "peak_mb", "seconds", ...}.

Tier 2: app.db, app.models (and the standard library).
"""

import json
import resource
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, select, update

from app.db import session
from app.models import SectorArchive, SectorPull, SectorSnapshot, SectorStateRow

STATES_KEPT = 2
SNAPSHOTS_KEPT = 3
KEEP_WEEKS = 8
_NO_ARCHIVE = "The sector archive has not been loaded yet (developer CLI)."


class Refusal(Exception):
    """The chain cannot run; str() says why. The command prints it as {"error": ...} and exits 2."""


def _peak_mb() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 1e6 if sys.platform == "darwin" else peak / 1e3)  # bytes on macOS, KB on Linux


def make_key(archive_id: int, state_version: int, live_ids: list[int]) -> str:
    """What the page is built from: the archive row, the state version and the live pulls."""
    return f"{archive_id}:{state_version}:{','.join(map(str, live_ids))}"


def _newest_archive_id(db) -> int | None:
    return db.scalar(select(SectorArchive.id).order_by(SectorArchive.loaded_at.desc(), SectorArchive.id.desc()).limit(1))


def _live_pulls(db) -> list[tuple[int, date]]:
    """(id, pulled) of the pulls that are not deleted, oldest pull date first."""
    query = (select(SectorPull.id, SectorPull.pulled).where(SectorPull.deleted_at.is_(None))
             .order_by(SectorPull.pulled, SectorPull.uploaded_at, SectorPull.id))
    return [(row[0], row[1]) for row in db.execute(query)]


def current_key(state_version: int) -> str | None:
    """The key the page should be built from now: light SQL, so the web process can call it on a request. None until an
    archive is loaded."""
    with session() as db:
        archive_id = _newest_archive_id(db)
        return None if archive_id is None else make_key(archive_id, state_version, [pid for pid, _ in _live_pulls(db)])


def _write_pull(db, out: Path, pull_id: int, parse_version: int, xlsx: list[int]) -> None:
    """One pull row, straight to its file: the parsed copy when it is usable, else the workbook for the `parse` step."""
    version, size = db.execute(select(SectorPull.parse_version, func.length(SectorPull.parsed))
                               .where(SectorPull.id == pull_id)).one()
    if version == parse_version and (size or 0) > 0:
        (out / f"pull_{pull_id}.pkl").write_bytes(db.scalar(select(SectorPull.parsed).where(SectorPull.id == pull_id)))
    else:
        (out / f"pull_{pull_id}.xlsx").write_bytes(db.scalar(select(SectorPull.content).where(SectorPull.id == pull_id)))
        xlsx.append(pull_id)


def export(out_dir: str | Path, state_version: int, parse_version: int) -> dict:
    """Plan the chain and write its input files into `out_dir`; returns this step's JSON object."""
    t0, out = time.perf_counter(), Path(out_dir)
    with session() as db:
        archive_id = _newest_archive_id(db)
        if archive_id is None:
            raise Refusal(_NO_ARCHIVE)
        live = _live_pulls(db)
        ids = [pid for pid, _ in live]
        key = make_key(archive_id, state_version, ids)
        newest_key = db.scalar(select(SectorSnapshot.inputs_key).order_by(SectorSnapshot.id.desc()).limit(1))
        if key == newest_key:
            (out / "plan.json").write_text(json.dumps({"mode": "unchanged", "key": key}))
            return {"step": "export", "mode": "unchanged", "peak_mb": _peak_mb(), "seconds": round(time.perf_counter() - t0, 1)}
        state = db.execute(select(SectorStateRow.id, SectorStateRow.pull_ids, SectorStateRow.archive_id,
                                  SectorStateRow.state_version)
                           .order_by(SectorStateRow.built_at.desc(), SectorStateRow.id.desc()).limit(1)).first()
        held = (json.loads(state.pull_ids) if state is not None and state.archive_id == archive_id
                and state.state_version == state_version else None)
        if held is not None and ids[:len(held)] == held:
            mode, remaining = "fold", ids[len(held):]
            (out / "state.pkl").write_bytes(db.scalar(select(SectorStateRow.blob).where(SectorStateRow.id == state.id)))
        else:
            mode, remaining = "refold", ids
            (out / "archive.pkl").write_bytes(db.scalar(select(SectorArchive.parsed).where(SectorArchive.id == archive_id)))
        xlsx: list[int] = []
        for pull_id in remaining:  # one row at a time, each straight to its file
            _write_pull(db, out, pull_id, parse_version, xlsx)
        (out / "plan.json").write_text(json.dumps({
            "mode": mode, "key": key, "archive_id": archive_id, "state_version": state_version, "pull_ids": remaining,
            "all_pull_ids": ids, "xlsx": xlsx, "pulled_through": live[-1][1].isoformat() if live else None}))
    return {"step": "export", "mode": mode, "pulls": len(remaining), "peak_mb": _peak_mb(),
            "seconds": round(time.perf_counter() - t0, 1)}


def prune_parsed_rows(db, keep_weeks: int, folded_ids: set[int] | None) -> int:
    """Drop the parsed copy of old pulls to keep the database small; returns how many rows were pruned. A pull is pruned when it
    is live, more than `keep_weeks` weeks older than the newest live pull, still holds a parsed copy, and (when `folded_ids` is
    given) the consolidated state has folded it in: never prune a pull the state has not folded. Only `parsed` goes (to b""
    with parse_version 0, which readers re-parse from the workbook); `content` is always kept."""
    newest = db.scalar(select(func.max(SectorPull.pulled)).where(SectorPull.deleted_at.is_(None)))
    if newest is None:
        return 0
    query = select(SectorPull.id).where(SectorPull.deleted_at.is_(None), SectorPull.pulled < newest - timedelta(weeks=keep_weeks),
                                        func.length(SectorPull.parsed) > 0)
    if folded_ids is not None:
        query = query.where(SectorPull.id.in_(folded_ids))
    ids = list(db.scalars(query))
    if ids:
        db.execute(update(SectorPull).where(SectorPull.id.in_(ids)).values(parsed=b"", parse_version=0))
    return len(ids)


def import_(out_dir: str | Path) -> dict:
    """Store what the compute steps left in `out_dir`, in one transaction; returns this step's JSON object."""
    t0, out = time.perf_counter(), Path(out_dir)
    plan = json.loads((out / "plan.json").read_text())
    if plan["mode"] == "unchanged":
        raise Refusal("There is nothing to import: the page is current.")
    body = (out / "snapshot.json").read_bytes()
    now = datetime.now(timezone.utc)
    folded = plan["mode"] == "refold" or bool(plan["pull_ids"])
    with session() as db:
        if folded:  # a fold with nothing to fold only rebuilt the page from a state that is already current
            blob = (out / "state.pkl").read_bytes()
            through = None if plan["pulled_through"] is None else date.fromisoformat(plan["pulled_through"])
            db.add(SectorStateRow(blob=blob, state_version=plan["state_version"], pull_ids=json.dumps(plan["all_pull_ids"]),
                                  archive_id=plan["archive_id"], pulled_through=through, size_bytes=len(blob), built_at=now))
            db.flush()
            keep = select(SectorStateRow.id).order_by(SectorStateRow.built_at.desc(), SectorStateRow.id.desc()).limit(STATES_KEPT)
            db.execute(delete(SectorStateRow).where(SectorStateRow.id.not_in(keep)))
            del blob
        db.add(SectorSnapshot(built_at=now, inputs_key=plan["key"], body=body))
        db.flush()
        db.execute(delete(SectorSnapshot).where(
            SectorSnapshot.id.not_in(select(SectorSnapshot.id).order_by(SectorSnapshot.id.desc()).limit(SNAPSHOTS_KEPT))))
        pruned = prune_parsed_rows(db, KEEP_WEEKS, set(plan["all_pull_ids"]))
    return {"step": "import", "state_stored": folded, "pruned": pruned, "peak_mb": _peak_mb(),
            "seconds": round(time.perf_counter() - t0, 1)}


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 4 and argv[0] == "export":
            result = export(argv[1], int(argv[2]), int(argv[3]))
        elif len(argv) == 2 and argv[0] == "import":
            result = import_(argv[1])
        else:
            print("usage: python -m app.sector_pipeline_db export <dir> <state_version> <parse_version> | import <dir>",
                  file=sys.stderr)
            return 1
    except Refusal as refusal:
        print(json.dumps({"error": str(refusal)}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
