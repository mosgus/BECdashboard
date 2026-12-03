# Contract 0234 — Sectors & Themes: the consolidated state (phase 5b-1)

**Status:** in-progress <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The rebuild reads **one consolidated state**, not every weekly pull, as the Markets rebuild reads its three files. The state is the archive with
every pull folded in. It is kept in the database, updated by folding in each new pull, re-folded from scratch when a pull is deleted or
back-filled, and stored compactly. Old pulls' parsed copies are pruned. This contract builds the library, the table and a child-process command.
**It is not wired to uploads or routes yet**; that is 5b-2.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 5. Gunnar ruled out a bigger instance, a separate worker and external compute. The planner measured
on the real archive plus 3 real pulls, and on a synthetic year of 52 pulls:

| Approach | 3 pulls | 52 pulls |
|---|---|---|
| Today's rebuild, all pulls at once (`build_from_parsed`) | 229 MB | **452 MB** |
| Folding pulls one at a time inside the rebuild | 270 MB | 368 MB |
| **Rebuild from a consolidated state** (prototype) | **201 MB** | 238 MB |
| …with compact `id`/`group` in the state | — | **222 MB** |

The budget is ≤ 240 MB, beside a web process of about 230 MB on 512 MB. Every prototype row was **byte-identical** (sha `dae3b4e201a769cb` for the
3 real pulls). The prototype is `/tmp/consolidate_proto.py`; read its `fold`. It is the planner's verified reference for the fold rules below.

Gunnar also asked to keep the database from growing. Each pull's parsed copy (about 1.7 MB) is only needed until it is folded, so it is pruned
after 8 weeks. The original `.xlsx` is kept, so anything can be re-parsed.

## Files

Create:
- `backend/app/sector_state.py`
- `backend/migrations/versions/0015_sector_states.py` (follow `0014`'s format; `down_revision = "0014"`)
- `backend/tests/test_sector_state.py`

Modify:
- `backend/app/models.py`: add `SectorStateRow` (§2).
- `backend/app/sector_store.py`: add `prune_parsed` (§4) and nothing else.

**Touch nothing else.** In particular, do not change `sector_inputs.py`, `sector_breadth.py`, `sector_rotation.py` or `sector_snapshot.py`.
`build_from_state` must reach the exact page through the **existing** `build_from_parsed`. If the work appears to require editing a file not on
this list, stop and report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**Do not edit `contracts/tools/`.** The planner tools are the judges.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 `app/sector_state.py`

```python
STATE_VERSION = 1

@dataclass(frozen=True)          # holds DataFrames: never compare or hash it
class SectorState:
    archive: ParsedArchive       # archive-shaped: every folded pull merged in (rules below)
    base_currency: dict          # the archive's own currency map, untouched
    pull_currency: dict          # currencies learned from pulls; the OLDEST pull's value wins (see the trend rule)
    pull_ids: tuple[int, ...]    # the sector_pulls ids folded in, oldest pulled first (empty for plain archive states in tests)
    last_pulled: pd.Timestamp | None

def initial_state(archive: ParsedArchive) -> SectorState: ...
def fold(state: SectorState, pull: ParsedPull, pull_id: int = 0) -> SectorState: ...   # pull.pulled must be > state.last_pulled, else ValueError
def build_from_state(state: SectorState) -> dict: ...  # == build_from_parsed(original archive, all folded pulls)
```

- **`initial_state`:** `archive.hist` becomes `load_hist(archive, [])` with its index reset, which applies the archive's own rename and de-duplication.
  Everything else in the archive is kept as-is.
- **`build_from_state(state)`:** `return build_from_parsed(state.archive, [])`, nothing more. The state is shaped so that the existing chain, given no
  pulls, produces the exact page.

**Fold rules.** This is exactly the planner prototype's `fold`, verified byte-identical. The pull `p` is newer than everything already folded.

| Part | Rule |
|---|---|
| `hist` | `load_hist(state.archive, [p])` with the index reset: the pull's rows first, then the merged history, then rename and de-duplication. The planner verified this equals `load_hist(archive, all pulls)` in values **and row order**. |
| `members` | `pd.concat([state.members, p.members], ignore_index=True).drop_duplicates()` |
| `total_return` | his chain-link, one step: `ratio = (state_tr.reindex(p_tr.index) / p_tr).median()`, then `p_tr.mul(ratio.reindex(p_tr.columns)).combine_first(state_tr).sort_index()`. This is `sector_rotation.total_return`'s loop applied one pull at a time. |
| `fx` | if `"FX" in p.bdh`: `p.bdh["FX"].combine_first(state.fx).sort_index()` |
| `fwd_pe` | if `"Fwd PE (BDH)" in p.bdh`: `p.bdh["Fwd PE (BDH)"].combine_first(state.fwd_pe).sort_index()` |
| `value[name]` | for `name` in `VALUE_TABS` present in `p.bdh`: `p.bdh[name].combine_first(state.value[name]).sort_index()` (or the pull's frame if the state lacks that name) |
| `trend` | append `(date, i, tuple(items[:12]))` for each of `p.trend`'s entries, in order. If `items[12]` is a 3-letter string and `i` is **not yet** in `pull_currency`, set it there: his trend loop runs newest first and overwrites, so the **oldest** pull's value survives. If `str(items[13])` starts with `"6010"`, add `i` to `reit_ids`. |
| `currency` | always `{**base_currency, **pull_currency}` |

**Compact storage, after `initial_state` and after every `fold`:** cast `archive.hist["id"]`, `archive.members["group"]` and `archive.members["id"]` to
pandas `category`. The planner measured the 52-pull rebuild at 238 → 222 MB with the sha unchanged. Do not compact `trend` here; that is contract 0235.

**Child command:** `python -m app.sector_state update`, which logs one summary line to stdout. It:
1. loads the newest `SectorStateRow` (if any) and `live_pull_ids()`;
2. folds incrementally when the stored state's `pull_ids` is a **prefix** of the live ids. It folds only the remaining pulls, oldest first, each loaded
   one at a time from `sector_store` (a single-row read of `parsed`, with `content` re-parsed when the parsed copy was pruned). This is the normal weekly case.
3. otherwise **re-folds from scratch**: `load_archive()` and every live pull, one at a time, oldest first. That covers a deleted pull, a back-filled older
   pull, a missing state or a `STATE_VERSION` change.
4. stores a new `SectorStateRow` (keep the newest 2 rows; delete older), then calls `sector_store.prune_parsed(...)`.

It exits 0 when nothing changed or on success, and non-zero on failure. Expose `update(now) -> str` as the in-process function the command calls,
returning `"unchanged"`, `"folded N"` or `"refolded N"`. Also expose `load_state() -> SectorState | None`.

**Memory in `update`:** never hold more than the state plus one pull. Use `sector_store`'s existing one-row-at-a-time access, extending it with
a by-id single-row reader if needed, but **inside `sector_state.py`** (a private query helper is fine there) or as the one allowed `prune_parsed`
addition. Do not widen `sector_store.py` further.

### §2 `SectorStateRow` (table `sector_states`, migration `0015`)

```python
id: int (PK, autoincrement)
blob: bytes            # pickle of SectorState
state_version: int
pull_ids: str          # JSON list of the folded pull ids, oldest first (readable without unpickling)
pulled_through: date | None
size_bytes: int
built_at: datetime (tz)
```

### §3 Exactness rules

- An incremental fold and a from-scratch re-fold of the same pulls must give the **same** `build_from_state` output (equal JSON).
- For the archive plus the 3 real pulls, `build_from_state` must give sha `dae3b4e201a769cb`, through both paths.

### §4 `sector_store.prune_parsed(now, keep_weeks: int = 8, folded_ids: set[int] | None = None) -> int`

- **What it prunes:** every live pull whose `pulled` is more than `keep_weeks` weeks older than the newest live `pulled`, **and** whose id is in
  `folded_ids` when that set is given.
- **How:** set `parsed = b""` and `parse_version = 0`. `iter_live_pulls` already re-parses those from `content`. Keep `content`, always.
- **Returns:** the number of rows pruned.
- **The rule:** never prune a pull that the current state has not folded.

## Tests (`backend/tests/test_sector_state.py`)

Use the `sector_fixtures` builders (read them, don't edit them) and typed literals. Required cases:

1. **The hist fold equals `load_hist`:** folding 3 fixture pulls one at a time gives `state.archive.hist` with the same values and order as
   `load_hist(archive, those pulls)`, compared after reset and string-casting `id`.
2. **Currency, oldest wins:** two pulls give the same company different 3-letter currencies, and the older one's survives in `archive.currency`.
   A REIT GICS code in either pull adds the id to `reit_ids`.
3. **The total-return chain-link:** after folding 2 fixture pulls, `state.archive.total_return` equals
   `sector_rotation.total_return(archive, those pulls)` (`assert_frame_equal`).
4. **Order guard:** folding a pull whose `pulled` is ≤ `last_pulled` raises `ValueError`.
5. **`update` decides correctly** (tmp SQLite with `db_mode` and fixture uploads stored via `store_pull(enforce_gate=False)`):
   - no state gives `"refolded N"`;
   - one new pull gives `"folded 1"`;
   - no change gives `"unchanged"`;
   - after `delete_newest` it gives `"refolded"`;
   - after storing a back-filled older pull it gives `"refolded"`.
   
   Only the 2 newest state rows remain.
6. **Incremental equals scratch:** `build_from_state` after three incremental updates equals it after one from-scratch re-fold (equal JSON dicts).
7. **Prune:** pulls more than 8 weeks older than the newest, and folded, get `parsed == b""`, and `content` is untouched. An unfolded pull is never pruned.
   A from-scratch re-fold after pruning still gives the same `build_from_state` output (via re-parse from `content`).
8. **Compact dtypes:** after `fold`, the hist `id` and members `group`/`id` are `category`.

## Out of scope

- Wiring `update` to uploads or deletes, the shared job queue, routes, snapshot storage and serving: 5b-2.
- **Trend compaction** (contract 0235). Any change to the model or snapshot modules.
- The Data dialog: 5c.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_state.py -q` passes all 8 cases, and `DATABASE_URL="" .venv/bin/pytest -q` passes (baseline 1249). Paste the final line.
2. **Planner tools** (run them yourself too; `/tmp/ms2_probe` exists):
   - `sector_mem_check.py --state` prints the sha **`dae3b4e201a769cb`** and a peak ≤ 240 MB (prototype: 201 MB).
   - `sector_mem_check.py --state --pulls 52` peaks at ≤ 240 MB (prototype with compact ids: 222 MB).
   - `sector_mem_check.py --fold --pulls 52` (the upload-time fold child: stored state plus the newest pull, then a new state blob) peaks at ≤ 240 MB.
3. `grep -nE "^\s*(from|import) .*(pyarrow|polars|duckdb|multiprocessing)" app/sector_state.py` prints nothing.
4. The migration has `revision = "0015"` and `down_revision = "0014"`.
5. State every file you changed. None of `sector_inputs.py`, `sector_breadth.py`, `sector_rotation.py`, `sector_snapshot.py`, an existing test file or
   `contracts/tools/` may be among them.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_state.py -q
DATABASE_URL="" .venv/bin/pytest -q
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --state
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --state --pulls 52
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --fold --pulls 52
grep -nE "^\s*(from|import) .*(pyarrow|polars|duckdb|multiprocessing)" app/sector_state.py
grep -n "^revision\|^down_revision" migrations/versions/0015_sector_states.py
```

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing yet.** The migrations and the one-time load come after 5b-2.

## Open questions

None. If a fold rule cannot be made exact, report `BLOCKED` with the part and the first differing value. Do not loosen exactness.
