> ## ⚠ REVISED 2026-12-03 — re-read this file before executing
>
> **Everything already built is accepted as is. Do not change any production file.** The planner re-ran the tests (42 new ones pass), the greps,
> and `sector_pipeline_check.py`: `RESULT: PASS`, with every step at 103–196 MB and the served page equal to sha `dae3b4e201a769cb`.
>
> **The only gap was the contract's own.** §5 adds `sector_running` to `GET /macro/activity`, but two existing tests compare the whole response with
> `_idle_activity()` in `backend/tests/test_macro_price_job.py`. The planner should have found that before issuing. Your call (keep the field always
> present, and report rather than hide it) was correct.
>
> **Do exactly this, and nothing more:**
> 1. In `backend/tests/test_macro_price_job.py`, add `"sector_running": False` to the dict that `_idle_activity()` returns (line ~404). **That one key is the
>    only edit allowed to that file**; no other test or line changes.
> 2. Run `DATABASE_URL="" .venv/bin/pytest -q` from `backend/` and paste the final line. It must show **0 failed**.
> 3. Set `Status:` back to `reported`.
>
> `test_macro_price_job.py` is added to this contract's Files list for that one line only.

# Contract 0235 — Sectors & Themes: the update pipeline, the shared heavy-job slot and serving the live page (phase 5b-2a)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

A background job turns the stored archive and weekly pulls into the live Sectors & Themes page, inside Render's 512 MB:
- it runs as a **chain of short-lived child processes**, in which **no process holds both the database stack and the model**;
- it runs only while it holds an **app-wide heavy-job slot**, which the Markets rebuild and the Markets price download also take;
- the built page is stored, and `GET /macro/sectors` serves it, falling back to the bundled 2 Dec file;
- the endpoint heals a missing or stale build, as the Markets endpoint does.

There are **no upload, delete or status routes yet** (5b-2b) and no UI (5c).

## Why

`REBUILD.md`, "Macro: Sectors & Themes", and `contracts/done/0234-…report.md`, "Binding design for 5b-2". The planner measured each step
as its own process, on the real archive and on a synthetic year of 52 pulls:

| Step | Process | Peak |
|---|---|---|
| export | database, no pandas | 132 MB |
| initial (archive → state) | pandas, no database | 190 MB |
| fold (one pull) | pandas, no database | 218 MB |
| rebuild (state → page) | pandas, no database | 222 MB |
| import | database, no pandas | ~132 MB |

The all-in-one `sector_state.update()` measured **387 MB** for a re-fold and **354 MB** for a fold, which does not fit beside the web process at about 230 MB.
A re-fold of 52 pulls in **one** compute process measured **290 MB**, so a re-fold is **one fold process per pull**.
Two heavy jobs at once would also overflow, so every heavy job takes **one shared slot** (Gunnar, 2026-12-02).

## Files

Create:
- `backend/app/heavy_jobs.py`: the shared slot (§1).
- `backend/app/sector_pipeline_db.py`: the database steps, `export` and `import` (§2). **Never imports pandas, numpy or `app.sector_*`.**
- `backend/app/sector_pipeline_compute.py`: the compute steps, `initial`, `parse`, `fold` and `rebuild` (§3). **Never imports `sqlalchemy`, `app.db` or `app.models`.**
- `backend/app/sector_job.py`: the orchestrator, request coalescing and the heal key (§4).
- `backend/migrations/versions/0016_sector_snapshots.py` (`down_revision = "0015"`).
- `backend/tests/test_sector_pipeline.py`, `backend/tests/test_heavy_jobs.py`.

Modify:
- `backend/app/models.py`: add `SectorSnapshot` (§5), plus a nullable `archive_id: int` column on `SectorStateRow`.
- `backend/app/macro_build.py`: wrap `_run_worker`'s `subprocess.run` in `heavy_slot("macro_rebuild")`. Nothing else.
- `backend/app/macro_price_job.py`: wrap `_run_worker`'s Popen-to-wait block in `heavy_slot("macro_prices")`. Nothing else.
- `backend/app/sector_store.py`: `prune_parsed` delegates to `sector_pipeline_db.prune_parsed_rows` (§2), so the rule lives in one place. Its existing tests must still pass.
- `backend/app/routers/macro.py`: `GET /macro/sectors` serves the stored snapshot and heals (§5), and `GET /macro/activity` adds `sector_running`.
- `backend/app/schemas.py`: `MacroActivity.sector_running: bool = False`.
- `backend/tests/conftest.py`: an autouse guard that stops tests from starting the real sector job thread, mirroring `no_macro_price_job`.

**Touch nothing else.** Do not change `sector_inputs.py`, `sector_breadth.py`, `sector_rotation.py`, `sector_snapshot.py`, `sector_state.py`, `sector_ingest.py`
or any existing test file except `conftest.py`. If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of
editing it. The one exception is this contract's own `Status:` line, which you set as your prompt instructs.

**Do not edit `contracts/tools/`.**

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 `app/heavy_jobs.py`

```python
class HeavyBusy(Exception): ...

@contextmanager
def heavy_slot(name: str, timeout_s: float | None = None) -> Iterator[None]:
    """One heavy child process app-wide. Blocks until free (or raises HeavyBusy after timeout_s)."""

def holder() -> str | None: ...    # the name holding the slot, for status
```

Implement it as one module-level `threading.Lock`; a released slot clears `holder()`. Never nest it, because no heavy job calls another while holding it.

### §2 `app/sector_pipeline_db.py`: database, no pandas

Run as `python -m app.sector_pipeline_db export <dir> <state_version> <parse_version>` and `python -m app.sector_pipeline_db import <dir>`.

**`export`** reads, with SQLAlchemy and no pandas:
- the newest `SectorArchive` row's id (if there is none, print `{"error": "The sector archive has not been loaded yet (developer CLI)."}` and exit 2);
- the live pull ids in `pulled` order, oldest first;
- the newest `SectorStateRow` (id, `pull_ids`, `archive_id`, `state_version`);
- the newest `SectorSnapshot.inputs_key`.

The key is `f"{archive_id}:{state_version}:{','.join(map(str, live_ids))}"`. Then it writes `plan.json` and the files the compute steps need:

- **Unchanged:** the key equals the newest snapshot's `inputs_key`. Write `{"mode": "unchanged", "key": …}` and nothing else.
- **Fold:** a state row exists with the same `archive_id` and `state_version`, and its `pull_ids` are a **prefix** of the live ids. Write
  `state.pkl` (that row's blob) and one file per **remaining** pull. If the remainder is empty, the state is current and only the page
  is missing: still write `state.pkl` for the rebuild, with `pull_ids` empty.
- **Refold:** otherwise. Write `archive.pkl` (the newest archive's blob) and one file per live pull.

**Pull files:** if `parse_version` matches and `parsed` is non-empty, write `pull_<id>.pkl` (the parsed blob). Otherwise write `pull_<id>.xlsx` (`content`),
for the `parse` step. Read **one pull row at a time** and write it straight to its file.

`plan.json` holds `{"mode", "key", "archive_id", "state_version", "pull_ids": [the ids to fold, oldest first], "all_pull_ids": [the live ids], "xlsx": [the ids written as .xlsx], "pulled_through": "YYYY-MM-DD" | null}`, where `pulled_through` is the newest live `pulled`.

**`import`** reads `plan.json`, `state.pkl` and `snapshot.json`. In one transaction it:
1. **only when something was folded** (mode `refold`, or `fold` with non-empty `pull_ids`), inserts a `SectorStateRow` with `blob = state.pkl` bytes, `pull_ids = all_pull_ids`, `archive_id`, `state_version`, `pulled_through` (from `plan.json`) and
   `size_bytes`, keeping only the newest 2 rows;
2. inserts a `SectorSnapshot` (`inputs_key = key`, `body = snapshot.json` bytes, `built_at`), keeping the newest 3;
3. calls `prune_parsed_rows(db, keep_weeks=8, folded_ids=set(all_pull_ids))`.

**`prune_parsed_rows(db, keep_weeks, folded_ids) -> int`:** 0234's `prune_parsed` rule, moved here, in SQL. `sector_store.prune_parsed` calls it.

**Every invocation** prints, as its **last stdout line**, one JSON object `{"step": "<name>", "peak_mb": <int>, "seconds": <float>, …}`. `peak_mb` is
`ru_maxrss` (bytes on macOS, KB on Linux). `export` also includes `"mode"`. A refusal prints `{"error": …}` and exits 2; any other failure exits 1.

### §3 `app/sector_pipeline_compute.py`: pandas, no database

Run as `python -m app.sector_pipeline_compute <step> <dir> [<pull_id>]`:
- **`initial <dir>`:** `archive.pkl` → `sector_state.initial_state` → `state.pkl`.
- **`parse <dir> <id>`:** `pull_<id>.xlsx` → `sector_inputs.parse_pull` → `pull_<id>.pkl`. It runs in its own process because a parse peaks at about 100 MB.
- **`fold <dir> <id>`:** `state.pkl` plus `pull_<id>.pkl` → `sector_state.fold(state, pull, pull_id=id)` → `state.pkl`, written atomically (temp file plus rename).
- **`rebuild <dir>`:** `state.pkl` → `sector_state.build_from_state` → `snapshot.json`, written as
  `json.dumps({"generated_at": <UTC now, ISO seconds>, **snapshot}, allow_nan=False, separators=(",", ":"), ensure_ascii=False)`, the same format as
  `hard_data/sector_snapshot.json`.

Each prints the same final JSON line (`step`, `peak_mb`, `seconds`) and exits non-zero on failure. Importing `app.sector_state` must not pull in
SQLAlchemy; 0234 already made its database imports lazy.

### §4 `app/sector_job.py`

```python
JOB_NAME = "sector_update"

def run_once(now: datetime | None = None) -> dict: ...   # synchronous; returns {"result": str, "steps": [step JSON dicts in order]}
def request_update() -> None: ...                        # non-blocking, coalescing, like macro_build.request_rebuild
def running() -> bool: ...
def current_key() -> str | None: ...                     # the export key, computed in the web process with light SQL (None without an archive)
```

**`run_once`:**
1. **Holds `heavy_slot("sector_update")` for the whole chain.**
2. Inside `jobrun.record_run(JOB_NAME, started_at)`, sets `detail["steps"]` and `detail["result"]`.
3. In a fresh temp dir, runs as child processes (`[sys.executable, "-m", …]`, `cwd` = the backend dir, a timeout per step):
   - `export <dir> {sector_state.STATE_VERSION} {sector_store.PARSE_VERSION}`;
   - then by `plan.mode`:
     - `unchanged`: stop, and the result is `"unchanged"`;
     - `refold`: `initial`, then for each `pull_ids` entry, `parse` (only if it is in `xlsx`) and `fold`; the result is `"refolded N"`;
     - `fold`: for each `pull_ids` entry, `parse` if needed and `fold`; the result is `"folded N"`, or `"rebuilt"` when N is 0;
   - then `rebuild` and `import`.
4. Parses each step's final JSON line into `steps`. A non-zero exit raises `RuntimeError` with the step name and the last stderr or stdout lines, so
   `record_run` records a failure. **The previous snapshot stays live.**
5. Always removes the temp dir.

**`request_update`** copies `macro_build`'s `_running`/`_pending` runner pattern. It keeps a failure memo by key: a key whose run failed is not retried for
`macro_build.RETRY_FAILED_AFTER`, unless `request_update` is called without a key check. Start the thread through a module-level `_spawn(target)`, so the
conftest guard can stub it.

### §5 Storage and serving

`SectorSnapshot` (table `sector_snapshots`):

```python
id: int (PK, autoincrement)
built_at: datetime (tz)
inputs_key: str
body: bytes
```

Migration `0016` creates `sector_snapshots` and adds `sector_states.archive_id` (nullable integer).

**`GET /macro/sectors`:**
1. When the database is enabled, serve the newest `SectorSnapshot.body`, cached by id like Markets' `_stored`, with `ETag` and 304 as today.
2. When there is no stored snapshot, the database is off, or a table is missing, serve the bundled `hard_data/sector_snapshot.json`. A missing table logs once,
   like Markets.
3. **Heal:** when the database is enabled and `current_key()` is not None and differs from the newest stored snapshot's `inputs_key` (or none exists),
   call `sector_job.request_update()`. Never wait for it.

**`GET /macro/activity`:** add `sector_running=sector_job.running()`. Without a database it is `False`.

## Tests

`backend/tests/test_heavy_jobs.py`:
1. Two threads: the second `heavy_slot` waits until the first releases. With `timeout_s=0.1` while held, it raises `HeavyBusy`. `holder()` reports the name and clears on release.
2. **The Markets jobs take the slot:** with the subprocess stubbed, `macro_build._run_worker` and `macro_price_job._run_worker` each acquire `heavy_slot`.
   Show it with a monkeypatched `heavy_slot` that records names.

`backend/tests/test_sector_pipeline.py` (tmp SQLite with `db_mode`; fixture uploads stored via `store_pull(enforce_gate=False)`; archive via `store_archive`):
3. **Import isolation:** run `python -c "import app.sector_pipeline_db, sys; print('pandas' in sys.modules)"` as a subprocess and expect `False`. The
   same for `app.sector_pipeline_compute` with `'sqlalchemy'`.
4. **`export` plans,** invoked in-process through a callable `export(dir, state_version, parse_version)`:
   - no archive gives exit 2 / the error;
   - no state gives `refold` with every live id;
   - a state with prefix ids gives `fold` with only the remainder;
   - a deleted pull gives `refold`;
   - a new archive row gives `refold`;
   - a snapshot with the current key gives `unchanged`;
   - a pruned pull (`parsed == b""`) is written as `.xlsx` and listed in `xlsx`.
5. **`import`** stores the state row and the snapshot row, keeps only 2 states and 3 snapshots, and prunes folded pulls more than 8 weeks old.
6. **`run_once` orchestration,** with the child runner stubbed to simulate each step's files and final JSON line:
   - the step order for a refold is export, initial, fold×N, rebuild, import, with `parse` before the fold of an `.xlsx` pull;
   - for a fold it is export, fold, rebuild, import;
   - for unchanged it is export only;
   - a failing `fold` gives a failed `job_runs` row, no new snapshot or state row, and the temp dir removed.
7. **Serving:**
   - `GET /macro/sectors` returns the newest stored snapshot's body when one exists, and the bundled file when none does (or with no database);
   - a differing `current_key()` calls `request_update` once (stubbed);
   - `GET /macro/activity` includes `sector_running`.

## Out of scope

- The upload, delete and status routes, and calling `request_update` after them: 5b-2b. Taking the heavy slot during an upload's parse child is also 5b-2b.
- The Data dialog, the activity indicator text and the freshness warning: 5c.
- Trend compaction (a later contract) and any model, snapshot or state change.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_pipeline.py tests/test_heavy_jobs.py -q` passes all 7 cases, and `DATABASE_URL="" .venv/bin/pytest -q` passes (baseline 1268). Paste the final line.
2. `grep -nE "^\s*(from|import) .*(pandas|numpy|app\.sector_)" app/sector_pipeline_db.py` prints nothing, and `grep -nE "^\s*(from|import) .*(sqlalchemy|app\.db|app\.models)" app/sector_pipeline_compute.py` prints nothing.
3. `grep -n "with heavy_slot(" app/macro_build.py app/macro_price_job.py app/sector_job.py` shows at least one line in each file (the import lines do not count).
4. The migration has `revision = "0016"` and `down_revision = "0015"`.
5. **Planner-run:** `contracts/tools/sector_pipeline_check.py` prints `RESULT: PASS`. It copies the backend to `/tmp` without `.env`, seeds a throwaway SQLite
   database with the real archive and 3 pulls, and runs `run_once()` three times:
   - a refold, with every step ≤ 240 MB and the served snapshot equal to sha `dae3b4e201a769cb`;
   - `unchanged`;
   - after a synthetic newer pull, `folded 1` with every step ≤ 240 MB.
   
   You may run it yourself; it touches only `/tmp`.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_pipeline.py tests/test_heavy_jobs.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -nE "^\s*(from|import) .*(pandas|numpy|app\.sector_)" app/sector_pipeline_db.py
grep -nE "^\s*(from|import) .*(sqlalchemy|app\.db|app\.models)" app/sector_pipeline_compute.py
grep -n "with heavy_slot(" app/macro_build.py app/macro_price_job.py app/sector_job.py
grep -n "^revision\|^down_revision" migrations/versions/0016_sector_snapshots.py
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_pipeline_check.py
```

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing yet.** The migrations 0014–0016 and the one-time archive load are done once, after 5b-2b, with exact commands from the planner.

## Open questions

None. If a step cannot fit in 240 MB in `sector_pipeline_check.py`, report `PARTIAL` with the step table. Do not merge steps or relax the budget.
