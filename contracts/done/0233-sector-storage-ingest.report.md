# Contract 0233 — audit

**Status:** accepted (2026-12-03)

## Verdict

Accepted, first time.

## What the planner re-ran

- `test_sector_store.py`: 22 passed (10 cases, some split, plus CLI tests). The full suite has 1249 passed (1227 + 22).
- **Criterion 2:** the only parse call in `sector_store.py` is line 223, `iter_live_pulls`'s re-parse branch. **Criterion 3:** there is no `.all()`. **Criterion 4:** the migration is `0014` → `0013`.
- **The code:** `store_pull` follows the contract's order exactly: signature and size, the gate before parsing, then the parse in a child,
  then the gate, duplicate and gap checks under the lock. The gate's `T` comes from the newest opener, deleted or not. `iter_live_pulls` loads one row's blob per session.
- **Criterion 5, planner-run end to end** (a throwaway `/tmp` SQLite file, set after import; `create_all`):
  - `sector_archive_load.main(...)` stored the real archive (23.0 MB pickle) and the 3 real pulls, oldest first, with exit 0.
  - The backfill opened **no** correction window; the gate is still `opens_window=True`.
  - `build_from_parsed(load_archive(), iter_live_pulls())` gives snapshot sha **`dae3b4e201a769cb`**, byte-identical to the page.
  - Re-uploading the 12-02 pull raises `DuplicatePull: "A pull for 02 Dec 2026 is already stored. Delete it first if this one replaces it."`
  - The database was deleted afterwards.

## The coder's decisions, judged

- **`load_archive` raises on an old `parse_version`:** correct. The archive's workbooks are not stored, so it cannot be re-parsed, and a silent
  wrong-shape unpickle would be worse.
- **A stale pull is re-parsed on read but not rewritten:** acceptable for now. If the parse version is ever bumped, a later contract can write it back.
- **Single-process lock:** Render runs one web process, so this is the same limitation Markets has. Accepted.

## Notes for 5b

- The stored archive pickle is 23 MB. Unpickling it is part of the rebuild's measured budget (0230 measured unpickle plus build at 226–230 MB).
- **`build_from_parsed` still takes all pulls as one list.** 5b must add a streaming entry that folds pulls in one at a time (0230's binding
  finding), and the memory check must stress it with many pulls.
