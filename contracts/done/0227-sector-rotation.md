# Contract 0227 — Sectors & Themes: port the rotation model (phase 3)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`backend/app/sector_rotation.py` ports the coworker's Bloomberg Intelligence rotation model: momentum, revision breadth (BI style), earnings
trend, relative value, the weighted rank scores and the quarterly backtest. It reproduces his `bi_rotation.scores()` and `backtest()` from
contract 0225's parsed inputs and contract 0226's breadth functions.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 3. 0225 (readers) and 0226 (breadth) are accepted and IDENTICAL to his code. This is the last
model step. After it the page snapshot can be built.

**What the planner measured before writing this:** his `bi_rotation` code, run on our pandas 3 against 0225's parsed inputs, with only the
known `stack()` fix applied:
- `total_return`, `trend_inputs`, `value_inputs` and `backtest` are **identical to the bit**;
- `scores` is identical on every column except `value`.

**Trap 1: `DataFrame.stack()` (same as 0226).** pandas 3 keeps NaN, pandas 2 dropped it. His file stacks twice:
- in `revisions()`, `rev.stack()` (line 121);
- in `scores()`, `momentum(...).stack()` (line 270).

Both become `.stack().dropna()`. Without it, `rev_n` counts companies with no estimate, so the ranks move. That is the "ranks off by
up to 15" seen when his code first ran on pandas 3.

**Trap 2: `value` float noise. Accept it, and do not chase it.** The BI relative-value z-score differs from his in the last bits: 791 of 2,827
values, max 9e-15, rel 7.6e-13. It comes from pandas 3's mean/std reductions; a plain-numpy rewrite matches neither version. Every rank,
`score` and `overall_rank` is identical regardless. So `value` is held to **1e-12**, and everything else must be exact. **Do not** try to
make `value` bit-identical. That is wasted effort and risks the exact columns.

## Files

Create:
- `backend/app/sector_rotation.py`
- `backend/tests/test_sector_rotation.py`

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## What you are porting

`reference files/new integration/Market Scorecards 2/code/breadth/bi_rotation.py`, everything except `_bdh_tab`, `_trend_blocks`
(already in 0225) and `main()`.

Copy these constants verbatim: `SECTORS`, `BASKETS`, `PILLARS`, `SECTOR_PILLARS`, `BI_WEIGHTS`, `VALUE_METRIC`, `VALUE_YEARS`, `MIN_MEMBERS`
and `LS_WEIGHTS`. **Transcribe each function line by line.** The only permitted changes are:

1. **The two `stack()` calls** become `.stack().dropna()`, each with a one-line comment saying why.
2. **Re-plumbing: functions that opened workbooks take parsed inputs instead.** Wherever his code iterates `bg.update_files()`, iterate
   `order_pulls(pulls)` from `app.sector_inputs` (newest first, the same order). Wherever it opens an archive file, read the matching
   `ParsedArchive` field. The order of frames passed to `_newest_first` and the chain-link must be **exactly his order**.

   | His code | Ours |
   |---|---|
   | `total_return()`: the "Total Return" tab of each pull, then BI | `[p.total_return for p in order_pulls(pulls)] + [archive.total_return]` |
   | `_fx(ccy_new)`: the "FX" tab of each pull, then the ADR_FX "FX" + "Currency" | `[p.bdh["FX"] for p in order_pulls(pulls) if "FX" in p.bdh] + [archive.fx]`; `ccy` starts as `dict(archive.currency)` |
   | `trend_inputs()`: BI `IDs` → reit; BI "Trend 20.." tabs with `today` = BI mtime; each pull's "Trend today" dated `update_date` | `reit = set(archive.reit_ids)`; `raw = list(archive.trend)`; then for each pull in `order_pulls(pulls)`: its `trend` (14 items: `items[12]` currency, `items[13]` GICS; append `items[:12]`) |
   | `_value_tab(name)`: each pull's tab if present, then VALUE (MAIN for "Fwd PE (BDH)") if present | `[p.bdh[name] for p in order_pulls(pulls) if name in p.bdh]` + `[archive.fwd_pe]` if `name == "Fwd PE (BDH)"`, else `[archive.value[name]]` if `name in archive.value` |
   | `bg.load_members()`, `bg.load_hist()` inside `scores()` | the `members` / `hist` arguments |
   | `bg.weekly_eps`, `bg.membership_on`, `bg.NAMES` | `weekly_eps`, `membership_on`, `NAMES` from `app.sector_breadth` |
   | `bg.ALIASES`, `bg.HOME` | from `app.sector_inputs` |
   | `bg.ADR_FX.exists()` | always true: the archive requires it. Keep his `if ccy is None` branch as transcribed, even though it is now unreachable. |

Change nothing else: no vectorising, no renaming, no reordering, no "fixing" his `if not frames` guard. Exact equality is the requirement.

## Interface

```python
# backend/app/sector_rotation.py
def weights(group: str, n: int = 4) -> np.ndarray: ...
def _newest_first(frames: list) -> pd.DataFrame: ...
def total_return(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def momentum(tr: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame: ...
def revisions(eps: dict, pit: pd.DataFrame) -> pd.DataFrame: ...
def _fx(ccy_new: dict, archive: ParsedArchive, pulls: Sequence[ParsedPull]): ...
def trend_inputs(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def _growth(new, old): ...
def trend(t: pd.DataFrame, mem: pd.DataFrame) -> pd.DataFrame: ...
def _value_tab(name: str, archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def value_inputs(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def value(rel: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame: ...
def scores(hist: pd.DataFrame, members: pd.DataFrame, archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def ls_weights(sc: pd.Series) -> pd.Series: ...
def backtest(s: pd.DataFrame, tr: pd.DataFrame) -> pd.DataFrame: ...
```

`ParsedArchive` and `ParsedPull` are frozen dataclasses holding DataFrames (0225): **never compare or hash them.** Tests may build them
directly, with small frames, or with `dataclasses.replace`.

## Tests (`backend/tests/test_sector_rotation.py`)

Every expected value below came from **his code on pandas 2.2.3**. Write fixtures with literal, **typed** values (`pd.Timestamp(...)`,
floats), never date strings. Compare floats with `pytest.approx(x, rel=1e-12, abs=1e-15)` unless stated.

1. **`weights`:**
   - `weights("S5ENRS Index")` → `[0.2, 0.4, 0.2, 0.2]`;
   - `weights("S5UTIL Index")` → `[0.3, 0.1, 0.3, 0.3]`;
   - `weights("S5INFT Index", 3)` → three × `0.3333333333333333`;
   - `weights("GSTMTSFT Index", 3)` → three × `0.3333333333333333`.
2. **`ls_weights`:**
   - `pd.Series([5.0, 4, 3, 2, 1, 0], index=list("abcdef"))` → `a 0.5, b 0.3, c 0.2, d -0.2, e -0.3, f -0.5`.
   - Ties: `pd.Series([3.0, 3, 1, 0, -1, -2], index=list("abcdef"))` → `a 0.4166666666666667, b 0.4166666666666667, c 0.16666666666666669,
     d -0.2, e -0.3, f -0.5`.
3. **`_growth`:** `_growth(np.array([12.0, 5.0, -1.0, 30.0]), np.array([10.0, -5.0, -2.0, 10.0]))` → `[0.19999999999999996, 1.0, 0.5, 1.0]`.
4. **`momentum`:** `tr = pd.DataFrame({"X Index": np.linspace(100, 200, 365)}, index=pd.date_range("2026-01-01", "2026-12-31", freq="D"))`.
   `momentum(tr, pd.DatetimeIndex([pd.Timestamp("2026-08-14"), pd.Timestamp("2026-12-25")]))["X Index"]` →
   `[0.4058679706601467, 0.30627306273062715]`.
5. **`_newest_first`:** the newer frame `{"X": [1.0, NaN]}` at `2026-01-02, 2026-01-05`; the older frame `{"X": [9.0, 8.0, 7.0]}` at
   `2026-01-01, 2026-01-02, 2026-01-05`. Result `[9.0, 1.0, 7.0]` at `01-01, 01-02, 01-05`: the newer value wins, but its NaN is filled by the older one.
6. **`total_return` chain-link:**
   - the archive's `total_return` = `{"X Index": [100.0, 101.0, 102.0, 103.0]}` at `2026-01-05` to `2026-01-08`;
   - one pull's `total_return` = `{"X Index": [50.5, 51.0, 51.5, 52.0, 52.5]}` at `2026-01-06, 01-07, 01-08, 01-09, 01-12` (Bloomberg rebased it).
   
   The result is `[100.0, 101.0, 102.0, 103.0, 104.0, 105.0]` at `01-05` to `01-09` and `01-12`: the pull is rescaled by its median overlap ratio.
7. **`revisions` NaN trap (the tripwire).**
   - `F = pd.date_range("2026-01-02", periods=20, freq="W-FRI")`.
   - `eps = {2026: frame(1.0..20.0), 2027: frame(2.0..40.0 step 2)}`, where each frame has column `"AAA UN Equity"` with those values and
     column `"BBB UN Equity"` all NaN, indexed by `F`.
   - `pit` = two rows, `("S5INFT Index", F[-1], "AAA UN Equity")` and `("S5INFT Index", F[-1], "BBB UN Equity")`.
   - Expect exactly one row, `(S5INFT Index, 2026-05-15)`: `revisions` `1.8571428571428572`, `rev_median` `1.8571428571428572`, **`rev_n` 1**.
   
   Without the `dropna()`, pandas 3 gives `rev_n` 2.
8. **Re-plumbing order.** Two pulls given oldest first, each with an `"FX"` bdh frame holding a different value on the same date. `_fx({}, archive, pulls)`
   returns the **newer** pull's value for that date, and the archive's value for a date only the archive has.

## Out of scope

- The page snapshot (pillar bars, rank history, breadth heatmap, Fwd PE relative). That is phase 4.
- **Memory optimisation.** The planner measured the breadth step alone peaking near 470 MB on the real data, against Render's 512 MB. That is
  phase 5's problem and is being decided with Gunnar separately. **Do not** add categoricals, `del`/`gc` calls or chunking here; exactness first.
- Any change to `sector_inputs.py`, `sector_breadth.py` or the fixtures.
- Storage, routes and frontend.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_rotation.py -q` passes all 8 cases (from `backend/`).
2. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1189.
3. `grep -n "stack()" app/sector_rotation.py`: every code line printed reads `.stack().dropna()`, and there are exactly two such code lines.
   Comments mentioning `stack()` are fine.
4. `grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|paths|openpyxl)" app/sector_rotation.py` prints nothing.
5. `grep -nE "to_csv|open\(|Path\(|update_files|load_workbook" app/sector_rotation.py` prints nothing.
6. **Planner-run (exact):** `sector_port_check.py rotation` on the real archive and 3 pulls:
   - `scores` (4,668 rows) equals his unrounded output **exactly** on every column but `value`, and `value` is within 1e-12 with identical NaN positions;
   - `backtest` (27 rows) is exact.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`. For the full suite, paste the final summary line. If it does not print, re-run until it does; a missing summary is not a result.

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_rotation.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n "stack()" app/sector_rotation.py
grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|paths|openpyxl)" app/sector_rotation.py
grep -nE "to_csv|open\(|Path\(|update_files|load_workbook" app/sector_rotation.py
```

State which files you created. If a line of his code could not be transcribed as-is on pandas 3, list it under "Uncertain" with the line
number. Do not work around it silently.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** The planner runs the exact comparison on the real files during the audit.

## Open questions

None. If a test value cannot be reproduced by transcription plus the two permitted changes, report `BLOCKED` with the case and the value you
got. Do not adjust the code toward the number.
