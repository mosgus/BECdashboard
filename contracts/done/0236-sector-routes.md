# Contract 0236 — Sectors & Themes: the upload, delete, status and template routes (phase 5b-2b)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The backend accepts a weekly pull over HTTP, lets someone delete the newest pull with a signature, reports the Sectors & Themes data status, and
serves the coworker's Bloomberg refresh workbook as a template. Every change triggers the update pipeline (0235). An upload's parse child takes
the shared heavy-job slot, so it never overlaps another heavy job. **This is the last backend piece;** the Data dialog is 5c.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 5:
- 0233 built storage and the child-process ingest;
- 0234 built the consolidated state;
- 0235 built the pipeline, the slot and live serving.

What remains is the HTTP surface the non-developer analyst's Data dialog will call. Decisions already made:
- **Upload rule:** the Markets rule (a 1-hour correction window, then a 24-hour lock). Deleting the newest pull is signed and always allowed.
- **Heavy slot for the upload's parse child.** A parse is about 100 MB. Beside the web process (about 230 MB) and a running rebuild (about 200 MB) that overflows
  512 MB, so the parse waits for the slot, **up to 60 s**, then refuses with "busy, try again".
- **Template:** ship his `1_terminal/Sector_Theme_Update.xlsx` as-is. It holds formulas only; Gunnar did not object.

Errors mirror the Markets routes (`POST /macro/slots/{slot_id}` and `/revert`), so the frontend handles both the same way.

## Files

Create:
- `backend/hard_data/sector_theme_update_template.xlsx`: a byte-for-byte copy of
  `reference files/new integration/Market Scorecards 2/1_terminal/Sector_Theme_Update.xlsx`. Reading the reference is allowed; copying it out is the
  point. Do not modify the source.
- `backend/tests/test_sector_routes.py`

Modify:
- `backend/app/routers/macro.py`: the four routes in §1.
- `backend/app/schemas.py`: the response models in §2.
- `backend/app/sector_store.py`: wrap the `sector_ingest.parse_in_child(...)` call in `heavy_slot("sector_ingest", timeout_s=INGEST_WAIT_S)` with
  `INGEST_WAIT_S = 60`, and let `HeavyBusy` propagate. Change nothing else there.
- `backend/app/sector_job.py`: add `last_run() -> BuildRun | None` (the newest `job_runs` row for `JOB_NAME`, shaped like `macro_build.last_build`; reuse
  `macro_build.BuildRun`).

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one
exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it. (A `cp` **from** the reference into `hard_data/` writes only the destination; that is
what is asked. Never write into `reference files/`.)

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 Routes (all under the existing `/macro` router)

| Route | Behaviour |
|---|---|
| `GET /macro/sectors/data` → `SectorDataStatus` | `_require_database()` (same 503 as Markets). Status from `sector_store.pulls_status(now)`, `sector_job.last_run()`, `sector_job.running()` and the newest stored snapshot. |
| `POST /macro/sectors/pulls?uploaded_by=&filename=` (raw body) → 201 `SectorDataStatus` | `async`, as `upload_slot` is: check the declared `Content-Length` against `MAX_UPLOAD_BYTES`, `await request.body()`, then `run_in_threadpool(sector_store.store_pull, filename, content, uploaded_by, now)`. On success, `sector_job.request_update()`, then return the status. |
| `POST /macro/sectors/pulls/delete-newest?deleted_by=` → `SectorDataStatus` | `sector_store.delete_newest(deleted_by, now)`, then `sector_job.request_update()`, then the status. |
| `GET /macro/sectors/template` | Returns `hard_data/sector_theme_update_template.xlsx` as an attachment named `Sector_Theme_Update.xlsx`, with the xlsx media type. It works without a database; Markets' `_attachment` helper may be reused. |

**Error mapping:** `detail` is a string unless shown as an object.

| Exception | Status | `detail` |
|---|---|---|
| `InvalidSignature` | 400 | `str(exc)` |
| `UploadTooLarge`, or a declared length over the limit | 413 | `"The file is larger than 20 MB."` (from `MAX_UPLOAD_BYTES`, as Markets builds it) |
| `SectorInputError` (formulas, refresh not finished, unreadable, no date) | 422 | `str(exc)` |
| `HistoryGap` | 422 | `str(exc)` |
| `DuplicatePull` | 409 | `str(exc)` |
| `NothingToDelete` | 409 | `"There is no weekly pull to delete."` |
| `UploadLocked` | 429 | `{"message": str(exc), "unlocks_at": exc.unlocks_at.isoformat()}` |
| `HeavyBusy` | 503 | `{"message": "The server is busy updating data. Try again in a few minutes."}` |

**No route may load a pull or a state blob into the web process.** Uploads go through `store_pull`'s child, and status reads only metadata columns.

### §2 Schemas (`app/schemas.py`)

```python
class SectorPullOut(BaseModel):
    id: int; pulled: date; starts: date | None; filename: str; size_bytes: int
    uploaded_by: str; uploaded_at: datetime; deleted_by: str | None; deleted_at: datetime | None

class SectorArchiveOut(BaseModel):
    loaded_by: str; loaded_at: datetime; size_bytes: int

class SectorDataStatus(BaseModel):
    archive: SectorArchiveOut | None
    pulls: list[SectorPullOut]          # pulls_status order: newest pulled first, deleted ones included
    gate: MacroGate                      # the shared upload rule's state
    last_update: MacroBuild | None       # the newest sector_update job run
    update_running: bool                 # sector_job.running()
    serving: str                         # "uploads" when a stored sector snapshot exists, else "snapshot_file"
    snapshot_built_at: datetime | None   # the newest stored sector snapshot's built_at
```

## Tests (`backend/tests/test_sector_routes.py`)

Use `db_mode`-style tmp SQLite. Fixture pulls come from `tests/sector_fixtures.pull(...)`, with typed literal dates. Stub `sector_job.request_update` to
record calls (the conftest guard already stops real threads). Required cases:
1. **`GET /macro/sectors/data`:**
   - with no database, 503;
   - with an archive stored and one pull, 200, with `archive` set, one pull, `gate` inside the window, `serving == "snapshot_file"` and `update_running == False`.
2. **Upload happy path:** `POST /macro/sectors/pulls` returns 201 and the new pull is listed. `request_update` was called once.
3. **Upload errors**, each with the exact status and `detail`, and **no** `request_update` call:
   - a blank signature gives 400;
   - a declared over-limit `Content-Length` gives 413;
   - a formula workbook gives 422 with the formula message;
   - a duplicate date gives 409;
   - a gap gives 422 with the gap message;
   - a locked gate gives 429 with an `unlocks_at`.
4. **Busy:** with `heavy_slot` held by another thread (or `HeavyBusy` monkeypatched in), an upload returns 503 with the exact busy message, and nothing is stored.
5. **Delete:**
   - `delete-newest` returns 200, the pull shows `deleted_by`, and `request_update` was called;
   - with none left, 409 `"There is no weekly pull to delete."`;
   - a blank signature gives 400.
6. **Template:** `GET /macro/sectors/template` returns 200 with an xlsx content type and `filename="Sector_Theme_Update.xlsx"`. The body equals the bytes of
   `hard_data/sector_theme_update_template.xlsx`. It also works with no database.
7. **The slot is taken for the parse:** with `heavy_slot` monkeypatched to record names, a successful upload records `"sector_ingest"` once.

## Out of scope

- The Data dialog UI, the activity indicator text and the freshness warning: 5c.
- Any change to the pipeline, state, model or snapshot modules, or to `GET /macro/sectors`.
- Running migrations or loading production data. That comes after acceptance, with the planner's commands.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_routes.py -q` passes all 7 cases, and `DATABASE_URL="" .venv/bin/pytest -q` passes (baseline 1310). Paste the final line.
2. `cmp "../reference files/new integration/Market Scorecards 2/1_terminal/Sector_Theme_Update.xlsx" hard_data/sector_theme_update_template.xlsx` prints nothing (the files are identical).
3. `grep -n "with heavy_slot(\"sector_ingest\"" app/sector_store.py` prints one line.
4. `grep -nE "\.parsed|\.blob|\.content\b" app/routers/macro.py` prints nothing: no route touches a blob column.
5. **Planner-run:**
   - on a `.env`-free `/tmp` copy with a throwaway SQLite database, the archive loaded by the CLI;
   - uploading the three real pulls over HTTP (TestClient) in date order gives 201 each;
   - `sector_job.run_once()` then serves sha `dae3b4e201a769cb`;
   - re-uploading the 12-02 pull gives 409.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_routes.py -q
DATABASE_URL="" .venv/bin/pytest -q
cmp "../reference files/new integration/Market Scorecards 2/1_terminal/Sector_Theme_Update.xlsx" hard_data/sector_theme_update_template.xlsx
grep -n "with heavy_slot(\"sector_ingest\"" app/sector_store.py
grep -nE "\.parsed|\.blob|\.content\b" app/routers/macro.py
```

State which files you created or edited.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**After acceptance, the planner gives the exact production steps:**
1. back up and migrate (0014–0016);
2. the one-time archive and pull load with the developer CLI;
3. watching the first live build.

Nothing to run as part of this contract.

## Open questions

None. If an error's status or message here conflicts with existing Markets behaviour you are told to mirror, report `BLOCKED` with both.
