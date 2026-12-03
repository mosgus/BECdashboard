# Contract 0236 — audit

**Status:** accepted (2026-12-03)

## Verdict

Accepted, first time. The backend for live weekly uploads is complete.

## What the planner re-ran

- `test_sector_routes.py`: 22 passed. The full suite has 1332 passed (1310 + 22).
- The template is byte-identical to his `1_terminal/Sector_Theme_Update.xlsx` (`cmp`). `with heavy_slot("sector_ingest"` appears once in `sector_store.py`.
  No route touches a blob column.
- **The code:** errors map through one `_sector_errors()` context manager exactly as the table says. A refused request never calls `request_update`.
  The status reads metadata columns only.
- **Planner end to end over HTTP** (a `.env`-free `/tmp` copy, a throwaway SQLite database, the archive via the CLI, then TestClient):
  - the three real pulls were uploaded with `POST /macro/sectors/pulls` → **201, 201, 201**;
  - re-uploading the 12-02 pull gave **409** "A pull for 02 Dec 2026 is already stored. Delete it first if this one replaces it.";
  - `sector_job.run_once()` gave `refolded 3`, and `GET /macro/sectors` serves sha **`dae3b4e201a769cb`**;
  - `GET /macro/sectors/data` shows serving `uploads`, last update `success` "refolded 3", 3 pulls, and the gate inside its window;
  - `GET /macro/sectors/template` returns 200 with the attachment named `Sector_Theme_Update.xlsx` (21,808 bytes).

## The coder's decisions, judged

- **A missing template file returns 503,** consistent with `/macro/sectors`. Accepted.
- **`last_run()` duplicates `macro_build.last_build`'s shaping,** because `macro_build.py` was not on the file list. Accepted; a later tidy-up could share it.
- **The upload is not atomic with its update trigger.** A crash in between is healed by `GET /macro/sectors`. Accepted.

## Open for the first production run

- **Postgres is untested.** Every run so far has used SQLite. Watch the first live build through `GET /macro/sectors/data`
  (`last_update`) and `/macro/activity` (`sector_running`).
