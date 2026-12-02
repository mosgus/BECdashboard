# Report — Contract 0216

**Outcome:** COMPLETE
**Agent:** sonnet

**First run:** `BLOCKED`, correctly. Two `test_macro_econ.py` assertions encoded the old econ dictionaries (`len(MISSING) == 5`,
and the old JP retail note). The planner's pre-check had grepped for the wrong strings and missed them.

**Revision (same day):** the contract was revised to allow exactly those two edits. The second run made only them.
- Suite: 1111 passed (1108 + 3 new).
- Greps: all as specified.
- Snapshot: rebuilt, showing "as of 30 Nov 2026".

## Audit

**Accepted.** I re-ran the suite (1111 passed) and confirmed the test diff is exactly the two allowed assertions.

**Criterion 9 (planner-run), 2026-12-02.**
- **Script:** `/tmp/be_0216/check.py`. It builds `MacroInputs` from the coworker's real files:
  - `FactSet_CY_Pull.xlsx` through his own `factset_pull.estimates()`/`holdings()`, with dates re-rendered to the port's current
    `"%d %b '%y"` format, since 0217 has not yet changed the loader;
  - `saved pulls/Bloomberg_Macro_Data_Live_2026-11-30.xlsx` and `PMIs.xlsx` through the port's own parsers.
- **Run:** the port, with `today = 2026-11-30`.
- **Compared against:** the rebuilt `hard_data/macro_scorecard.json`, which comes from his `scorecard.html`.

**Results:**
- **Econ cards: IDENTICAL**, every cell and tooltip in both groups.
- **Full snapshot: 101 differences, and every one depends on Price Breadth.** No price cache was supplied, so I passed an empty price frame. The differences are:
  - the Price Breadth column, `cells[3]`;
  - the Overall Composite, `cells[0]`, reweighted without Price Breadth;
  - the Price Breadth chart, `charts.metrics[4]`;
  - the quadrant's market score and its `pcts.Price Breadth`.

  **Zero differences anywhere else.** That includes Price Momentum, Earnings Revisions Momentum and Earnings Breadth (the two reformulated
  metrics), the Macro Score, and every other chart series, including `rev` and `ebr` with their new subtitles.

  Price Breadth and its dependents can be confirmed only if the coworker supplies `code/scorecard/prices_cache.pkl`.
  Contract 0216 did not change Price Breadth, so a remaining difference there would be a price-data question, not a porting error.

**Notes:**
- `contracts/tools/macro_port_check.py` still points at the deleted `Scorecard_Project_2026-11-09` folder. Repoint it to the new project's
  inputs after 0217, when the port reads `FactSet_CY_Pull.xlsx` natively. Until then, the `/tmp` script above is the record.
- The coder's honest gaps (shallow fixtures; end-to-end validation resting on criterion 9) are closed by the run above.
