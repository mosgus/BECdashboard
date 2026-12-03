# Contract 0234 — audit

**Status:** accepted (2026-12-03), with a binding design finding for 5b-2.

## Verdict

Accepted. The consolidated state, the fold rules, compaction, `update`'s incremental-vs-refold decision and `prune_parsed` are correct and exact.
Every criterion passes. But the coder found, and the planner confirmed, that **the all-in-one `update()` process does not fit Render's memory.**
The gap was in the planner's judge, not in the coder's work.

## What the planner re-ran

- `test_sector_state.py`: 19 passed. The full suite has 1268 passed (1249 + 19). The forbidden files are unchanged against HEAD.
- `sector_mem_check.py`:
  - `--state`: 193 MB, sha **`dae3b4e201a769cb`**;
  - `--state --pulls 52`: 222 MB;
  - `--fold --pulls 52`: 218 MB.
  
  All are within the 240 MB budget.
- **The real `update()`, measured by the planner** (a throwaway SQLite file, the real archive plus 3 real pulls via the CLI, then a synthetic 2026-12-09 pull):
  - a re-fold of 3 pulls: `refolded 3`, **387 MB**;
  - a weekly fold: `folded 1`, **354 MB**.
  
  That matches the coder's numbers: about 105–135 MB of SQLAlchemy and driver imports and blob copies sit on top of the compute. Neither fits beside the web process at about 230 MB.

## Why the judge missed it (planner's error)

`sector_mem_check.py --state/--fold` measures the compute on pickled files, with no database in the process. The production process also imports the
database stack and reads and writes 20–26 MB blobs through the driver and SQLAlchemy, each holding copies. Lesson: **a memory judge must
measure the process exactly as production runs it, I/O included.**

## Binding design for 5b-2 (planner, measured 2026-12-03)

**No single process may hold both the database stack and the model.** Run each update as a chain of short-lived processes:

| Step | What it does | Peak measured |
|---|---|---|
| **export** | SQLAlchemy, no pandas: writes the state or archive blob and the needed pull blobs to temp files | 132 MB (26 MB blob written and read back) |
| **initial** | no database: archive file → initial state file | 190 MB |
| **fold** | no database: one process **per pull**, state file plus pull file → state file | 218 MB (52-pull state) |
| **rebuild** | no database: state file → snapshot JSON file | 222 MB (52 pulls) |
| **import** | SQLAlchemy, no pandas: stores the state row and the snapshot row, then prunes | ~132 MB |

- **A full re-fold must also be a chain of per-pull fold processes.** Re-folding 52 pulls in **one** compute process measured **290 MB**, because each
  fold's freed memory stays resident.
- The `update()` in this contract remains useful as a developer and test path. It must **not** be the production entry point.
- `sector_mem_check.py` must be extended to run this exact chain against a throwaway SQLite database, with the I/O included.

## The coder's decisions, judged

- **Lazy database imports in `sector_state.py`:** correct and necessary, because the compute children must import it without SQLAlchemy.
- **Tests 6 and 7 stub the model**, because the fixtures are too small for the real one. That is acceptable: the real page's exactness rests on the planner's
  sha runs through both paths.
- **`update` raises when there is no archive,** rather than storing an empty state: correct.
