# Contract 0235 — audit

**Status:** accepted (2026-12-03), after one revision. The revision fixed a planner error.

## Verdict

Accepted. The update pipeline, the app-wide heavy-job slot and the live serving of the Sectors & Themes page work as designed, and fit the memory budget.

## What the planner re-ran

- `test_sector_pipeline.py` and `test_heavy_jobs.py`: 42 passed. **The full suite has 1310 passed, 0 failed,** after the revision.
- **Isolation greps:** `sector_pipeline_db` imports no pandas, numpy or `app.sector_*`, and `sector_pipeline_compute` imports no SQLAlchemy, `app.db` or `app.models`.
  The coder's subprocess tests also prove it at runtime.
- **`with heavy_slot(`** is present in `macro_build.py`, `macro_price_job.py` and `sector_job.py`. The model, state and ingest modules are unchanged against HEAD.
- **`contracts/tools/sector_pipeline_check.py`** (a `.env`-free `/tmp` copy, a throwaway SQLite database, the real archive plus 3 pulls): **PASS**.
  - **Run 1, `refolded 3`:** export 103 MB, initial 184, folds 174/181/180, rebuild 194, import 119. The served snapshot sha is **`dae3b4e201a769cb`**, identical to the real page.
  - **Run 2, `unchanged`:** export only, at 54 MB.
  - **Run 3**, after a synthetic 2026-12-09 pull: `folded 1`, with steps at 99/174/196/119 MB.
- **The code:** `run_once` holds the slot for the whole chain inside `record_run` and always removes the temp dir. `GET /macro/sectors` serves the stored
  page, cached by id, falls back to the bundled file without a database or with missing tables, and heals with a non-blocking `request_update(key)`.

## The revision: the planner's error

§5 added `sector_running` to `GET /macro/activity`, but `tests/test_macro_price_job.py::_idle_activity()` compares the whole response, exactly, in
two tests. The planner had not searched the tests for exact response dicts before changing an API shape; checklist item 9 exists for exactly this. The
coder implemented the field as specified, always present, and reported rather than hiding the field when false. The revision allowed the single
key addition, and the coder made exactly that one-line change.

## The coder's decisions, judged

- **`_is_missing_table(exc, table=...)`:** generalised without changing the Markets default. Accepted.
- **Step timeouts of 900 s, and 300 s for parse:** reasonable defaults where the contract was silent.
- **A rebuild-only run stores no new state row:** correct, because the key then matches next time.
- **Concurrency:** an upload landing mid-chain is picked up by the next heal, through the key mismatch. That is acceptable with Render's single web process.

## Still open, for 5b-2b and later

- The upload, delete and status routes. Each must call `request_update`, and an upload's parse child must take `heavy_slot` with a timeout and a
  "busy, try again" message.
- **Postgres is untested.** The first production run, after the migrations and the archive load, should be watched through `job_runs` and `/macro/activity`.
