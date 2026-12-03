"""Stored Sectors & Themes inputs: the one-time archive and every weekly pull (contract 0233).

Weekly pulls reuse the Markets upload rule (app/macro_store.py): one upload opens a correction window at `T`, further
uploads are allowed for an hour and do not extend it, then uploads are locked until `T + 24 h`. Anyone can upload; the typed
name is attribution, not identity. Deleting the newest pull is signed, always allowed, and never touches `T`.

A pull is validated and parsed by a child process (app/sector_ingest.py), never in this one: the web process does not hand
freed memory back, and the rebuild beside it needs the room. This module stores the child's pickle without opening it.
Pulls are kept forever (each is the only record of its date's membership and trend), so a delete is a soft delete, and the
workbook is kept beside its parse so a parser change can re-parse it. The archive is too big to parse on Render: a developer
loads it once from a laptop (app/sector_archive_load.py), and only its parse is stored.

The readers yield pulls one at a time, oldest first, because the rebuild folds them in one at a time.

Tier 2: app.db, app.models, app.macro_store, app.sector_inputs, app.sector_ingest. No HTTP, no rebuild.
"""

import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select, update

from app import sector_ingest
from app.sector_blob import loads
from app.db import session
from app.heavy_jobs import heavy_slot
from app.macro_store import (
    MAX_UPLOAD_BYTES,
    Gate,
    UploadLocked,
    UploadTooLarge,
    _as_utc,
    _clean_signature,
    _final_component,
    _to_utc,
    gate,
)
from app.models import SectorArchive, SectorPull
from app.sector_inputs import ARCHIVE_DATE, ParsedArchive, ParsedPull, parse_pull
from app.sector_pipeline_db import prune_parsed_rows

PARSE_VERSION = 1  # bump when ParsedPull / ParsedArchive change shape; older pull rows are then re-parsed from `content` on read

_SLOT = "sector_pulls"  # the name UploadLocked carries
INGEST_WAIT_S = 60  # how long an upload waits for the heavy-job slot before it is refused as busy
_DEFAULT_FILENAME = "sector_theme_update.xlsx"

# One process, one writer at a time (see macro_store._LOCK): reading the gate and inserting must be one step. The parse is
# outside it: a child takes seconds, and the lock covers every write here.
_LOCK = threading.Lock()


class DuplicatePull(ValueError):
    """A live pull for this date is already stored. str() is the message for the person who uploaded."""


class HistoryGap(ValueError):
    """The pull starts after the stored history ends. str() is the message for the person who uploaded."""


class NothingToDelete(Exception):
    """There is no live pull to delete."""


@dataclass(frozen=True)
class PullInfo:
    id: int
    pulled: date
    starts: date | None
    filename: str
    size_bytes: int
    uploaded_by: str
    uploaded_at: datetime
    deleted_by: str | None
    deleted_at: datetime | None


@dataclass(frozen=True)
class ArchiveInfo:
    loaded_by: str
    loaded_at: datetime
    size_bytes: int


@dataclass(frozen=True)
class PullsStatus:
    pulls: list[PullInfo]  # every row including deleted ones, newest `pulled` first (ties: newest upload first)
    gate: Gate
    archive: ArchiveInfo | None


_NEWEST_PULLED_FIRST = (SectorPull.pulled.desc(), SectorPull.uploaded_at.desc(), SectorPull.id.desc())
_OLDEST_PULLED_FIRST = (SectorPull.pulled, SectorPull.uploaded_at, SectorPull.id)
_INFO_COLUMNS = (SectorPull.id, SectorPull.pulled, SectorPull.starts, SectorPull.filename, SectorPull.size_bytes,
                 SectorPull.uploaded_by, SectorPull.uploaded_at, SectorPull.deleted_by, SectorPull.deleted_at)


def _window_opened_at(db) -> datetime | None:
    """`T`: the upload time of the newest row that opened a window, deleted or not (as Markets reads its newest opener)."""
    opened = db.scalar(select(SectorPull.uploaded_at).where(SectorPull.opens_window)
                       .order_by(SectorPull.uploaded_at.desc(), SectorPull.id.desc()).limit(1))
    return _as_utc(opened)


def _info(raw) -> PullInfo:
    info = PullInfo(*raw)
    return PullInfo(info.id, info.pulled, info.starts, info.filename, info.size_bytes, info.uploaded_by,
                    _as_utc(info.uploaded_at), info.deleted_by, _as_utc(info.deleted_at))


def _status(db, now: datetime) -> PullsStatus:
    pulls = [_info(raw) for raw in db.execute(select(*_INFO_COLUMNS).order_by(*_NEWEST_PULLED_FIRST))]
    newest = db.execute(select(SectorArchive.loaded_by, SectorArchive.loaded_at, SectorArchive.size_bytes)
                        .order_by(SectorArchive.loaded_at.desc(), SectorArchive.id.desc()).limit(1)).first()
    archive = None if newest is None else ArchiveInfo(newest[0], _as_utc(newest[1]), newest[2])
    return PullsStatus(pulls, gate(_window_opened_at(db), now), archive)


def pulls_status(now: datetime) -> PullsStatus:
    with session() as db:
        return _status(db, _to_utc(now))


def _live_dates(db) -> list[date]:
    return list(db.scalars(select(SectorPull.pulled).where(SectorPull.deleted_at.is_(None))))


def store_archive(parsed_blob: bytes, loaded_by: str, now: datetime) -> ArchiveInfo:
    """Keep a pickled ParsedArchive as the live archive (the newest row)."""
    loaded_by = _clean_signature(loaded_by)
    now = _to_utc(now)
    with _LOCK, session() as db:
        db.add(SectorArchive(parsed=parsed_blob, parse_version=PARSE_VERSION, size_bytes=len(parsed_blob),
                             loaded_by=loaded_by, loaded_at=now))
    return ArchiveInfo(loaded_by, now, len(parsed_blob))


def _gap_message(starts: date, prev_end: date, pulled: date) -> str:
    need = (pulled - prev_end).days + 14
    return (f"Gap in the sector history: this pull starts {starts:%d %b %Y}, but the history before it ends "
            f"{prev_end:%d %b %Y}. In the Bloomberg refresh workbook set Settings!B2 (look-back days) to {need} or more, "
            "refresh at the terminal, and save the values copy again.")


def store_pull(filename: str, content: bytes, uploaded_by: str, now: datetime, *,
               enforce_gate: bool = True) -> PullsStatus:
    """Validate, parse (in a child process) and store one weekly pull. `enforce_gate=False` is for the developer CLI's
    backfill of existing pulls: it skips the upload rule and opens no window."""
    uploaded_by = _clean_signature(uploaded_by)
    if len(content) > MAX_UPLOAD_BYTES:
        raise UploadTooLarge(f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    now = _to_utc(now)
    if enforce_gate:  # a locked upload is refused before the file is parsed, so it never pays for a child
        with _LOCK, session() as db:
            verdict = gate(_window_opened_at(db), now)
            if not verdict.allowed:
                raise UploadLocked(_SLOT, verdict.locked_until)
    # Outside the store lock; SectorInputError propagates. A parse peaks near 100 MB, which beside the web process and a running
    # rebuild would overflow 512 MB, so it takes the shared heavy-job slot; HeavyBusy (after INGEST_WAIT_S) propagates too.
    with heavy_slot("sector_ingest", timeout_s=INGEST_WAIT_S):
        parsed_blob, pulled, starts = sector_ingest.parse_in_child(content)
    with _LOCK, session() as db:
        # Another upload may have landed during the parse, so the decision that counts is this one, made just before the insert.
        verdict = gate(_window_opened_at(db), now)
        if enforce_gate and not verdict.allowed:
            raise UploadLocked(_SLOT, verdict.locked_until)
        live = _live_dates(db)
        if pulled in live:
            raise DuplicatePull(f"A pull for {pulled:%d %b %Y} is already stored. Delete it first if this one replaces it.")
        prev_end = max([d for d in live if d < pulled] + [ARCHIVE_DATE.date()])
        if starts is not None and starts > prev_end:
            raise HistoryGap(_gap_message(starts, prev_end, pulled))
        db.add(SectorPull(pulled=pulled, starts=starts, filename=_final_component(filename) or _DEFAULT_FILENAME,
                          content=content, parsed=parsed_blob, parse_version=PARSE_VERSION, size_bytes=len(content),
                          uploaded_by=uploaded_by, uploaded_at=now,
                          opens_window=verdict.opens_window if enforce_gate else False))
        db.flush()
        return _status(db, now)


def delete_newest(deleted_by: str, now: datetime) -> PullsStatus:
    """Soft-delete the live pull with the latest pull date (not the latest upload). Never gated."""
    deleted_by = _clean_signature(deleted_by)
    now = _to_utc(now)
    with _LOCK, session() as db:
        newest = db.scalar(select(SectorPull.id).where(SectorPull.deleted_at.is_(None))
                           .order_by(*_NEWEST_PULLED_FIRST).limit(1))
        if newest is None:
            raise NothingToDelete()
        db.execute(update(SectorPull).where(SectorPull.id == newest).values(deleted_by=deleted_by, deleted_at=now))
        db.flush()
        return _status(db, now)


# --------------------------------------------------------------------------- readers for the rebuild


def live_pull_ids() -> list[int]:
    """Ids of the pulls that are not deleted, oldest pull date first: the rebuild's key."""
    with session() as db:
        return list(db.scalars(select(SectorPull.id).where(SectorPull.deleted_at.is_(None)).order_by(*_OLDEST_PULLED_FIRST)))


def load_archive() -> ParsedArchive | None:
    """The live archive, unpickled. The archive's workbooks are not stored, so an archive from an older parser cannot be
    re-parsed: it has to be loaded again with app.sector_archive_load."""
    with session() as db:
        row = db.execute(select(SectorArchive.parsed, SectorArchive.parse_version)
                         .order_by(SectorArchive.loaded_at.desc(), SectorArchive.id.desc()).limit(1)).first()
    if row is None:
        return None
    if row[1] != PARSE_VERSION:
        raise RuntimeError("The stored sector archive was written by an older parser: load it again with app.sector_archive_load.")
    return loads(bytes(row[0]))  # written only by this app's own code into its own database


def iter_live_pulls() -> Iterator[ParsedPull]:
    """The live pulls, oldest pull date first, one row's blob in memory at a time. A row written under another
    PARSE_VERSION is re-parsed from its workbook (this runs in the rebuild child and the CLI, never in a request)."""
    for pull_id in live_pull_ids():
        with session() as db:
            version = db.scalar(select(SectorPull.parse_version).where(SectorPull.id == pull_id))
            if version == PARSE_VERSION:
                blob, content = db.scalar(select(SectorPull.parsed).where(SectorPull.id == pull_id)), None
            else:
                blob, content = None, db.scalar(select(SectorPull.content).where(SectorPull.id == pull_id))
        yield loads(bytes(blob)) if content is None else parse_pull(bytes(content))


def prune_parsed(now: datetime, keep_weeks: int = 8, folded_ids: set[int] | None = None) -> int:
    """Drop the parsed copy of old pulls to keep the database small; returns how many rows were pruned. The rule lives in
    sector_pipeline_db.prune_parsed_rows (which the update chain's import step also calls): a pull is pruned when it is live,
    more than `keep_weeks` weeks older than the newest live pull, still holds a parsed copy, and (when `folded_ids` is given)
    the consolidated state has folded it in. Only `parsed` goes; the uploaded workbook, `content`, is always kept.
    `now` is accepted for symmetry with the other writers and is not used: the cut-off is relative to the newest pull."""
    with _LOCK, session() as db:
        return prune_parsed_rows(db, keep_weeks, folded_ids)
