# Report — Contract 0220

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported 14 new tests; suite 1122 passed (1108 + 14). Without `DATABASE_URL` the CLI refuses and exits 1, and it was never
run against a database.

Deviations, all accepted:
- an empty-list guard in `_download`;
- a `_replace` helper, behaviourally identical;
- the database check before the argument check, as in the seed script;
- `time.monotonic` as the default clock.

## Audit

**Accepted.** I re-ran the suite (1122 passed) and read the module: it is a faithful port of his `download_prices`.

**Criterion 11 (planner-run, 2026-12-02), with no database write.** I ran `download(universe(<Market Scorecards 2 FactSet pull>))` against
real Yahoo:
- **1796 of 1796 tickers priced, in 464 s.**
  - 47 came back empty on the first pass and 8 after three retries.
  - All 8 remaining were Korean or Taiwanese, and the secondary board (.KQ / .TWO) recovered them.
- The frame is 392 days × 1796 tickers, ending 2026-12-02.

I then built the snapshot with those prices against his 2 Dec inputs and compared it with his page:
- **The Price Breadth colour is identical in all 11 markets.**
- **The Overall Composite colour is identical in all 11 markets**, and **the row order is identical** in both groups. The U.K./Japan swap seen
  without prices is gone.
- **Breadth percentages are within ±2 points.** Ours price slightly more constituents than his run did, e.g. U.S. 500/503 against his 489/503,
  which is consistent with a fresher download.

Not a defect: yfinance prints "No data found, symbol may be delisted" for the 8 main-board misses before the secondary board picks
them up. It is cosmetic.

**Next:** the in-app "Download prices" button, background job, resume and completion-started cooldown, as already decided in REBUILD.md.
