> ## ⚠ REVISED 2026-12-02 — re-read this file before executing
>
> **The implementation is accepted. Do not change `backend/app/sector_breadth.py` at all.** The planner ran the exact check on his real files:
> `group_metrics` is **IDENTICAL** to his pandas-2.2.3 output (4,806 rows, `check_exact=True`, NaN positions included).
> Only `backend/tests/test_sector_breadth.py` is reworked.
>
> **The first run's BLOCKED was half right:**
> - **Case 3 was the contract's fault.** It listed the input dates as quoted strings. In production the dates arrive as datetimes from
>   `load_hist`, and the expected values were computed with `pd.Timestamp`. Build case 3's `date` column with
>   `pd.Timestamp("2026-01-07")` etc. Do **not** add date conversion to `weekly_eps`. The coder was right to stop rather than change it.
> - **The `row.name == "Energy"` failure was a test bug, not a contract conflict.** On a pandas row, `.name` is the index label. Use `row["name"]`.
>
> **Finish every listed assertion.** The first run left these out; each is required:
> - **Case 5:** compare the **full set** of 16 `(group, date, id)` rows exactly as listed, not just the count.
> - **Case 6:**
>   - assert the exact 18-column order;
>   - assert every value listed for the `S5INFT Index` row at 2026-03-13;
>   - assert every value listed for the `S5ENRS Index` row at 2026-06-26: the counts, the nets, the four p25/median per-CY values,
>     and the blended `p25` / `median`.
> - Keep one test function per case (6 functions). Write normal multi-line Python, one statement per line, as in the rest of `backend/tests/`.
>
> Then run the whole verification block and paste it, including criteria 2–5, which the first run skipped.

# Contract 0226 — Sectors & Themes: port the weekly revision breadth (phase 2)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`backend/app/sector_breadth.py` computes the coworker's weekly earnings-revision breadth for the S&P 500, its 11 sectors and the GS themes.
It reproduces his `bbg_groups.group_metrics()` exactly, from the frames contract 0225's `load_hist` / `load_members` produce.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 2. 0225 (accepted) reads his workbooks identically to his code. This contract ports the first
model step. The planner has already found the one place pandas 3 changes his numbers here, and has proven the fix (below).

**The trap: `DataFrame.stack()` changed in pandas 3.**
- pandas 2 (his) drops NaN values when stacking. pandas 3 keeps them.
- His `revisions()` stacks a frame of percentage changes that is full of NaN (the first weeks of every series, and missing estimates).
- On pandas 3 those NaN rows survive, inflate every group's company count `n`, change `up`/`down`/`net`, and add weeks his output does not have.
  On the real files this means 29,000 to 47,000 extra rows and 4 extra dates.
- **Fix:** drop the NaN values right after the stack. With exactly that change, his code on our pandas 3 reproduces his pandas-2 output to
  the bit: 4,806 rows, max difference 0, NaN positions identical. Nothing else in this step differs between the versions.

## Files

Create:
- `backend/app/sector_breadth.py`
- `backend/tests/test_sector_breadth.py`

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs. (`tests/sector_fixtures.py` is not on the list; the fixture for this contract lives inside the new test file.)

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## What you are porting

`reference files/new integration/Market Scorecards 2/code/breadth/bbg_groups.py`, functions `weekly_eps`, `cy1_year`, `cy1_weight`,
`revisions`, `membership_on` and `group_metrics`, plus the constants `UNCH_TOL`, `SHORT`, `LONG` and `NAMES`. **Transcribe them line by line.**

Make **exactly two** changes:
1. **`revisions`:** `chg.stack()` becomes `chg.stack().dropna()`. That is the pandas-3 fix above. Add a one-line comment saying why.
2. **`group_metrics`:** it takes `hist` and `members` frames as arguments instead of calling `load_hist()` / `load_members()` itself.

Do not "improve" anything else: no vectorising, no renaming, no reordering of operations. Exact equality is the requirement, and every
other change is a risk to it.

## Interface

```python
# backend/app/sector_breadth.py
UNCH_TOL = 0.001
SHORT, LONG = 4, 13            # weeks
NAMES: dict[str, str] = {...}  # bbg_groups.NAMES verbatim (22 entries)

def weekly_eps(h: pd.DataFrame) -> dict: ...                         # fpr -> Friday-grid frame (date x id)
def cy1_year(d: pd.Timestamp) -> int: ...
def cy1_weight(dates) -> pd.Series: ...
def revisions(eps: dict, weeks: int) -> pd.DataFrame: ...            # columns date, id, chg, cy
def membership_on(mem: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame: ...   # columns group, date, id
def group_metrics(hist: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame: ...
```

`group_metrics` output columns, in this order:
`group, name, date, n_CY1, n_CY2, up_CY1, up_CY2, down_CY1, down_CY2, net_CY1, net_CY2, p25_CY1, p25_CY2, median_CY1, median_CY2, net, p25, median`.

Import nothing from `app.sector_inputs`. The functions take plain frames. The planner's check feeds them `load_hist`/`load_members` output.

## Tests (`backend/tests/test_sector_breadth.py`)

### The fixture: copy it into the test file exactly

```python
FRIDAYS = pd.date_range("2026-01-02", "2026-06-26", freq="W-FRI")

def series(start, step):
    return [round(start * (1 + step) ** i, 6) for i in range(len(FRIDAYS))]

SPEC = {  # id -> fpr -> (start, weekly step)
    "AAA UN Equity": {2026: (10.0, 0.01), 2027: (12.0, 0.005)},
    "BBB UN Equity": {2026: (5.0, 0.0), 2027: (6.0, -0.004)},
    "CCC UN Equity": {2026: (8.0, -0.01), 2027: (9.0, 0.0)},
    "DDD UN Equity": {2026: (4.0, 0.0002), 2027: (4.5, 0.02)},
}

def fixture_hist():
    rows = []
    for i, by in SPEC.items():
        for fpr, (s, k) in by.items():
            rows += [(d, e, i, fpr) for d, e in zip(FRIDAYS, series(s, k))]
    return pd.DataFrame(rows, columns=["date", "eps", "id", "fpr"])

def fixture_members():
    rows = [("S5INFT Index", pd.Timestamp("2026-01-02"), i) for i in ("AAA UN Equity", "BBB UN Equity", "CCC UN Equity")]
    rows += [("S5ENRS Index", pd.Timestamp("2026-01-02"), i) for i in ("BBB UN Equity", "CCC UN Equity", "DDD UN Equity")]
    rows += [("S5ENRS Index", pd.Timestamp("2026-05-01"), i) for i in ("BBB UN Equity", "DDD UN Equity")]
    return pd.DataFrame(rows, columns=["group", "asof", "id"])
```

Every expected value below was produced by **his code on pandas 2.2.3** with this fixture. Compare floats with
`pytest.approx(x, rel=1e-12, abs=1e-15)`.

### Required cases

1. **`cy1_year`:** `2026-03-14` → 2025, `2026-03-15` → 2026, `2026-12-31` → 2026, `2026-01-01` → 2025.
2. **`cy1_weight`:** `pd.to_datetime(["2026-03-15", "2026-11-27", "2026-02-01", "2026-03-14"])` →
   `[0.7972602739726027, 0.09315068493150686, 0.0, 0.0]`.
3. **`weekly_eps` grid and `ffill(limit=1)`.** Input rows `(date, eps, id, fpr)`:
   - `("2026-01-07", 1.0, "XXX UN Equity", 2026)`
   - `("2026-01-14", 2.0, "XXX UN Equity", 2026)`
   - `("2026-02-04", 3.0, "XXX UN Equity", 2026)`
   - `("2026-01-09", 7.0, "YYY UN Equity", 2026)`
   
   Build the `date` column with `pd.Timestamp(...)` (datetimes, as `load_hist` delivers them), not strings.
   `weekly_eps(h)[2026]` has index `2026-01-09, 01-16, 01-23, 01-30, 02-04`. Column `XXX UN Equity` = `[1.0, 2.0, NaN, NaN, 3.0]` and column
   `YYY UN Equity` = `[7.0, NaN, NaN, NaN, NaN]`. Note `YYY` at 01-16 is NaN: `limit=1` counts rows of the unioned index, not weeks.
4. **`revisions(weekly_eps(fixture_hist()), 4)`:**
   - exactly **148** rows, columns `["date", "id", "chg", "cy"]`, and **no NaN in `chg`**. The pandas-3 trap would give more rows with NaN.
   - At `2026-06-26`, `(id, cy) → chg`:
     - AAA: (1) `0.04060404811164371`, (2) `0.020150482088572827`
     - BBB: (1) `0.0`, (2) `-0.015904176799939426`
     - CCC: (1) `-0.03940397877496801`, (2) `0.0`
     - DDD: (1) `0.0008001326417770384`, (2) `0.08243209184547937`
5. **`membership_on(fixture_members(), pd.DatetimeIndex(["2025-12-26", "2026-04-24", "2026-05-01", "2026-06-26"]))`** returns exactly these
   16 `(group, date, id)` rows (compare as a sorted set):
   - S5ENRS: 2025-12-26 BBB/CCC/DDD; 2026-04-24 BBB/CCC/DDD; 2026-05-01 BBB/DDD; 2026-06-26 BBB/DDD.
   - S5INFT: 2025-12-26 AAA/BBB/CCC; 2026-04-24 AAA/BBB/CCC.
   
   A date before the first snapshot uses the first one. **From 2026-05-01, S5INFT has no rows**, because the latest snapshot replaces
   every group's membership. That is his semantics; keep it.
6. **`group_metrics(fixture_hist(), fixture_members())`:**
   - shape **(35, 18)**, the column order above, `date` from **2026-01-30** to **2026-06-26**. The pandas-3 trap gives 43 rows starting 2026-01-02.
   - **No `S5INFT Index` row on 2026-06-26** (case 5's semantics).
   - Row `S5ENRS Index` at `2026-03-13` (before the mid-March CY1 roll, so CY1 is fiscal 2025, which has no data):
     - `name` "Energy";
     - `n_CY1`, `up_CY1`, `down_CY1`, `net_CY1`, `p25_CY1`, `median_CY1`, `p25`, `median`, `p25_CY2` and `median_CY2` all NaN;
     - `n_CY2` 3, `up_CY2` 0, `down_CY2` 1;
     - `net_CY2` `-0.3333333333333333`, `net` `-0.3333333333333333`.
   - Row `S5INFT Index` at `2026-03-13`: `n_CY2` 3, `up_CY2` 1, `down_CY2` 1, `net_CY2` 0.0, `net` 0.0.
   - Row `S5ENRS Index` at `2026-06-26`:
     - `n_CY1` 2, `n_CY2` 2, `up_CY1` 0, `up_CY2` 1, `down_CY1` 0, `down_CY2` 1, `net_CY1` 0.0, `net_CY2` 0.0, `net` 0.0;
     - `p25_CY1` `0.0006507489130492007`, `p25_CY2` `0.03532411760894088`;
     - `median_CY1` `0.0013014978260984015`, `median_CY2` `0.12141829571888797`;
     - `p25` `0.017464957842289824`, `median` `0.05954991762616348`.

## Out of scope

- The rotation model (`bi_rotation.py`: momentum, BI revisions, trend, value, scores, backtest). That is phase 3, and it has the same `stack()`
  trap, which does not need fixing here.
- His `main()` and the CSV writing. Nothing writes files.
- Any change to `sector_inputs.py` or `sector_fixtures.py`.
- Storage, routes, snapshot and frontend.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_breadth.py -q` passes all 6 cases (from `backend/`).
2. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1183.
3. `grep -n "stack()" app/sector_breadth.py`: every printed line that is code (not a comment) reads `.stack().dropna()`, and there is at least one.
   A comment that mentions `stack()` is fine.
4. `grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|sector_inputs)" app/sector_breadth.py` prints nothing.
5. `grep -nE "to_csv|open\(|Path\(" app/sector_breadth.py` prints nothing.
6. **Planner-run (exact):** `sector_port_check.py breadth`. `group_metrics(load_hist(...), load_members(...))` on his real archive and 3 pulls
   must equal his unrounded pandas-2.2.3 `group_metrics()` with `check_exact=True`: 4,806 rows, NaN positions included.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`. For the full suite, the summary line plus any failures are enough:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_breadth.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n "stack()" app/sector_breadth.py
grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|sector_inputs)" app/sector_breadth.py
grep -nE "to_csv|open\(|Path\(" app/sector_breadth.py
```

State which files you created. If any line of his code could not be transcribed as-is on pandas 3 (an error, or a warning that changes a
result), report it under "Uncertain" with the line. Do not work around it silently.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** The planner runs the exact comparison against the real files during the audit.

## Open questions

None. If a required value cannot be reproduced by a line-by-line transcription plus the one `dropna()`, report `BLOCKED` with the case
and the value you got. Do not adjust the code toward the number.
