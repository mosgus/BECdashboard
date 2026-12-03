"""The consolidated Sectors & Themes state: the archive with every weekly pull folded in (contract 0234).

The rebuild reads this one state, the way the Markets rebuild reads its three files, instead of every pull. Rebuilding from
all pulls at once peaks at ~450 MB for a year of weekly pulls (the model holds each one); from a state it stays at ~220 MB
however many pulls were folded.

A state is archive-shaped, so the existing chain, given no pulls, produces exactly the page it would produce from the archive
and all the pulls: `build_from_state(state)` is `build_from_parsed(state.archive, [])`. `fold` adds the next pull, which must be
newer than everything folded, by the rules his loaders apply across all pulls (newest first, newest wins), applied one pull at
a time and verified byte-identical on the real files. `python -m app.sector_state update` keeps the stored state current in a
child process (like the Markets rebuild): it folds new pulls onto it, or re-folds from the archive when a pull was deleted
or back-filled, and prunes the parsed copy of old pulls (their workbooks stay, so anything can be re-parsed).

The `id` and `group` columns of the stored hist and members are categoricals: ~900 distinct IDs over ~650k rows.

Tier 3: app.sector_inputs, app.sector_rotation, app.sector_snapshot, and (for the stored state, imported where used) app.db, app.models, app.sector_store.
"""

import dataclasses
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone

import pandas as pd

from app.sector_inputs import VALUE_TABS, ParsedArchive, ParsedPull, load_hist, parse_pull
from app.sector_blob import dumps, loads
from app.sector_rotation import trend_table
from app.sector_snapshot import build_from_parsed

STATE_VERSION = 2  # bump when SectorState / fold change what a state holds: stored states are then rebuilt from the archive
STATES_KEPT = 2


@dataclass(frozen=True)  # holds DataFrames: never compare or hash it
class SectorState:
    archive: ParsedArchive  # archive-shaped: every folded pull merged in
    base_currency: dict  # the archive's own currency map, untouched
    pull_currency: dict  # currencies learned from pulls; the OLDEST pull's value wins (his trend loop runs newest first and overwrites)
    pull_ids: tuple[int, ...]  # the sector_pulls ids folded in, oldest pull date first (empty for states built outside the database)
    last_pulled: pd.Timestamp | None


def _compact(archive: ParsedArchive) -> ParsedArchive:
    """The stored frames with their text columns as categoricals. Modifies the frames it is given: call it only on frames this
    module just made. (Recast after every fold: concatenating a categorical with text gives text again.)"""
    archive.hist["id"] = archive.hist["id"].astype("category")
    archive.members["group"] = archive.members["group"].astype("category")
    archive.members["id"] = archive.members["id"].astype("category")
    archive.trend["id"] = archive.trend["id"].astype("category")
    return archive


def initial_state(archive: ParsedArchive) -> SectorState:
    """The archive as a state with nothing folded. `hist` goes through the merge with no pulls, which applies the archive's own
    rename and de-duplication, with its index reset."""
    hist = load_hist(archive, []).reset_index(drop=True)
    shaped = dataclasses.replace(archive, hist=hist, members=archive.members.copy(), trend=trend_table(archive.trend))
    return SectorState(_compact(shaped), dict(archive.currency), {}, (), None)


def fold(state: SectorState, pull: ParsedPull, pull_id: int = 0) -> SectorState:
    """`state` with `pull` folded in. `pull` must be newer than everything already folded, so each part is what his loaders
    give for all the pulls (newest first, the newest value winning), one step at a time."""
    if state.last_pulled is not None and pull.pulled <= state.last_pulled:
        raise ValueError(f"A pull for {pull.pulled:%d %b %Y} cannot be folded into a state that already holds "
                         f"{state.last_pulled:%d %b %Y}.")
    a = state.archive
    # his chain-link of total returns, one step: Bloomberg rebases each pull, so it is rescaled by its median ratio to the series so far
    ratio = (a.total_return.reindex(pull.total_return.index) / pull.total_return).median()
    total_return = pull.total_return.mul(ratio.reindex(pull.total_return.columns)).combine_first(a.total_return).sort_index()
    fx = pull.bdh["FX"].combine_first(a.fx).sort_index() if "FX" in pull.bdh else a.fx
    fwd_pe = pull.bdh["Fwd PE (BDH)"].combine_first(a.fwd_pe).sort_index() if "Fwd PE (BDH)" in pull.bdh else a.fwd_pe
    value = dict(a.value)
    for name in VALUE_TABS:
        if name in pull.bdh:
            value[name] = pull.bdh[name].combine_first(value[name]).sort_index() if name in value else pull.bdh[name]
    pull_currency, reit = dict(state.pull_currency), set(a.reit_ids)
    for date, i, items in pull.trend:
        if isinstance(items[12], str) and len(items[12]) == 3 and i not in pull_currency:
            pull_currency[i] = items[12]  # the oldest pull's value survives, as it does in his newest-first loop
        if str(items[13]).startswith("6010"):
            reit.add(i)

    trend = a.trend if not pull.trend else pd.concat([a.trend, trend_table(pull.trend)], ignore_index=True)  # the pull's items 0-11
    folded = dataclasses.replace(
        a,
        hist=load_hist(a, [pull]).reset_index(drop=True),  # the pull's rows first, then the history so far: newest wins
        members=pd.concat([a.members, pull.members], ignore_index=True).drop_duplicates(),
        total_return=total_return, fx=fx, fwd_pe=fwd_pe, value=value, reit_ids=frozenset(reit), trend=trend,
        currency={**state.base_currency, **pull_currency})
    return SectorState(_compact(folded), state.base_currency, pull_currency, state.pull_ids + (pull_id,), pull.pulled)


def build_from_state(state: SectorState) -> dict:
    """The page: the existing chain over an archive that already holds the pulls."""
    return build_from_parsed(state.archive, [])


# --------------------------------------------------------------------------- the stored state
# The database layer is imported inside these functions, not at the top: SQLAlchemy and the Markets store behind
# app.sector_store add ~35 MB to a process, and the rebuild and the fold above never touch the database. The rebuild
# child has ~10 MB to spare under its 240 MB budget, so a plain `import app.sector_state` must stay as light as the model.


def load_state() -> SectorState | None:
    """The newest stored state, or None when there is none or it was made under another STATE_VERSION."""
    from sqlalchemy import select

    from app.db import session
    from app.models import SectorStateRow

    with session() as db:
        row = db.execute(select(SectorStateRow.blob, SectorStateRow.state_version)
                         .order_by(SectorStateRow.built_at.desc(), SectorStateRow.id.desc()).limit(1)).first()
    if row is None or row[1] != STATE_VERSION:
        return None
    blob = row[0]
    del row  # no copy of the ~20 MB blob (bytes() would hold two): it is unpickled where it was read
    return loads(blob)  # written only by this app's own code into its own database


def _stored_pull_ids() -> list[int] | None:
    """The pull ids the newest stored state holds, read without unpickling it; None when there is no usable state."""
    from sqlalchemy import select

    from app.db import session
    from app.models import SectorStateRow

    with session() as db:
        row = db.execute(select(SectorStateRow.pull_ids, SectorStateRow.state_version)
                         .order_by(SectorStateRow.built_at.desc(), SectorStateRow.id.desc()).limit(1)).first()
    return None if row is None or row[1] != STATE_VERSION else json.loads(row[0])


def _load_pull(pull_id: int) -> ParsedPull:
    """One pull's parse, one row read: its stored copy, or (pruned, or from another PARSE_VERSION) a parse of its workbook."""
    from sqlalchemy import select

    from app.db import session
    from app.models import SectorPull
    from app.sector_store import PARSE_VERSION

    with session() as db:
        version = db.scalar(select(SectorPull.parse_version).where(SectorPull.id == pull_id))
        if version == PARSE_VERSION:
            return loads(db.scalar(select(SectorPull.parsed).where(SectorPull.id == pull_id)))
        return parse_pull(bytes(db.scalar(select(SectorPull.content).where(SectorPull.id == pull_id))))


def _store_state(blob: bytes, pull_ids: tuple[int, ...], pulled_through: date | None, now: datetime) -> None:
    from sqlalchemy import delete, select

    from app.db import session
    from app.models import SectorStateRow

    with session() as db:
        db.add(SectorStateRow(blob=blob, state_version=STATE_VERSION, pull_ids=json.dumps(list(pull_ids)),
                              pulled_through=pulled_through, size_bytes=len(blob), built_at=now))
        db.flush()
        keep = list(db.scalars(select(SectorStateRow.id).order_by(SectorStateRow.built_at.desc(), SectorStateRow.id.desc())
                               .limit(STATES_KEPT)))
        db.execute(delete(SectorStateRow).where(SectorStateRow.id.not_in(keep)))


def update(now: datetime) -> str:
    """Bring the stored state up to the live pulls: "unchanged", "folded N" (the stored state held the first live pulls, so the
    N new ones were folded onto it) or "refolded N" (it did not, because a pull was deleted or back-filled or there was no
    usable state, so all N live pulls were folded onto the archive again). At most the state and one pull are in memory.

    Measured on the real files (macOS, SQLite, `python -m app.sector_state update`): folding one pull onto a stored state peaks
    at ~355 MB and a from-scratch refold at ~390 MB, against ~218 MB for the same fold done on files (sector_mem_check.py
    --fold). The difference is not the fold: it is reading the ~21 MB state blob (the driver and SQLAlchemy each hold a copy
    before it is unpickled), writing it (two more copies), the database imports (+23 MB), and freed memory staying resident."""
    from app.sector_store import live_pull_ids, load_archive, prune_parsed

    live = live_pull_ids()
    stored = _stored_pull_ids()
    if stored is not None and live[:len(stored)] == stored:
        if len(live) == len(stored):
            return "unchanged"
        state, pending, verb = load_state(), live[len(stored):], "folded"
    else:
        archive = load_archive()
        if archive is None:
            raise RuntimeError("No sector archive is stored: load it with app.sector_archive_load first.")
        state, pending, verb = initial_state(archive), live, "refolded"
        del archive
    for pull_id in pending:
        pull = _load_pull(pull_id)
        state = fold(state, pull, pull_id)
        del pull
    # Pickle, then let the state go, then insert: the insert copies the blob, and the state is ~60 MB nobody needs any more.
    blob, folded = dumps(state), set(state.pull_ids)
    through = None if state.last_pulled is None else state.last_pulled.date()
    pull_ids = state.pull_ids
    del state
    _store_state(blob, pull_ids, through, now)
    del blob
    prune_parsed(now, folded_ids=folded)
    return f"{verb} {len(pending)}"


def main(argv: list[str]) -> int:
    from app.db import is_enabled

    if argv != ["update"]:
        print("usage: python -m app.sector_state update", file=sys.stderr)
        return 2
    if not is_enabled():
        print("DATABASE_URL is not set: the sector state lives in the database (no database).", file=sys.stderr)
        return 1
    print(update(datetime.now(timezone.utc)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
