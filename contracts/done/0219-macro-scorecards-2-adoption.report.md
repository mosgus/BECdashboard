# Report — Contract 0219

**Outcome:** COMPLETE
**Agent:** haiku

**First run:** `BLOCKED`, correctly, on `test_macro_store.py::test_an_empty_filename_falls_back_to_the_slots_conventional_name`.
That test checks the fallback to the slot's conventional file name, which this contract renames; the planner had misread it.
After a two-line revision, the second run made only that edit.
- Backend: 1108 passed.
- Frontend: 573 passed; tsc and build pass.
- Greps: as specified.

## Audit

**Accepted.** I re-ran both suites (1108 and 573 passed) and confirmed the store-test diff is exactly the two allowed lines.

**Planner-run checks (2026-12-02):**
- **Criterion 10.** `contracts/tools/macro_port_check.py` is repointed to Market Scorecards 2: the three files below, today = 2026-12-02.
  - `econ`: **IDENTICAL** to his 2 Dec output.
  - `/tmp/be_ms2/check.py` matched the equity scorecard market by market: **0 differences** in Macro, Momentum, Revisions and Breadth.
  - The only differences are Price Breadth and its dependents, because no price cache was supplied. They include U.K. and Japan swapping
    places in the composite-sorted rows.
  - `hard_data/macro_scorecard.json` equals the extractor's output for his `scorecard.html`, apart from `generated_at`.
- **Criterion 11.** The live `1_terminal/PMIs.xlsx` is **refused** with the PMI formulas message, and the live Bloomberg workbook is refused too.
  - `saved pulls/PMIs_Values_2026-12.xlsx` parses, with `data_through` 2026-11-01.
  - `saved pulls/Bloomberg_Macro_Data_Values_2026-12-02.xlsx` parses, with `data_through` 2026-11-30.

**Process note:** this was the third BLOCKED in a row caused by the planner's test pre-check (0216, 0217, 0219). Criterion check 9 in
`agent_prompts/planner-opus.md` now requires grepping the tests for the old value itself, then reading each hit's test name.
