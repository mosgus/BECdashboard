# Contract 0226 — audit

**Status:** accepted (2026-12-02), after one revision.

## Verdict

Accepted. `sector_breadth.group_metrics` is **IDENTICAL** to the coworker's pandas-2.2.3 `group_metrics()` on his real archive and 3 pulls:
4,806 rows, `check_exact=True`, NaN positions included, in 1.1 s. The planner checked this with `contracts/tools/sector_port_check.py breadth`.

## Round 1: BLOCKED, half right

- **Case 3 was the contract's fault.** It listed input dates as quoted strings, while the expected values were computed from `pd.Timestamp`s,
  which is what `load_hist` delivers. Keeping `weekly_eps` a pure transcription and stopping was correct.
- **`row.name == "Energy"` was a test bug.** A pandas row's `.name` is its index label. It was not a contract conflict.
- The tests were also incomplete. Case 5 checked only a count. Case 6 lacked the column order, the IT row at 03-13 and the Energy row at 06-26.
- The implementation was already exact, so the revision reworked tests only.

## Round 2: complete

- 6 tests, one per case, with every listed assertion:
  - case 5 compares the full 16-row set;
  - case 6 covers the column order, both 03-13 rows and all twelve 06-26 Energy values at rel 1e-12.
- The planner re-ran:
  - `test_sector_breadth.py`: 6 passed;
  - the full suite: 1189 passed (1183 + 6);
  - criteria 3–5: the only code `stack()` call is `.stack().dropna()`, there are no imports of his modules or `sector_inputs`, and nothing touches files.
- The coder's full-suite run ended without a summary line, so the planner's run is the evidence for criterion 2.
- Two tests act as tripwires for the pandas-3 `stack()` trap: `revisions` must have 148 rows with no NaN, and `group_metrics` must have
  35 rows starting 2026-01-30. A port without the fix gives 43 rows starting 01-02.

## Lesson (planner)

A fixture listed as `("2026-01-07", 1.0, ...)` is a literal of the wrong type. Writing data as literal values (criterion-check rule 7) includes
writing its **types** literally: `pd.Timestamp("2026-01-07")`, not a string the reader has to guess about.
