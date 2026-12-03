# Contract 0228 — Sectors & Themes: build the page snapshot (phase 4)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`backend/app/sector_snapshot.py` turns the ported model's output into one JSON-ready dict holding everything the **Sectors & Themes** tab
draws. It reproduces what the coworker's page (`sector_scorecard.py`) shows:
- the rank-coloured table with its tooltips;
- the pillar bars;
- the 12-month rank history;
- the breadth heatmap and lines;
- forward P/E relative to the S&P 500.

The frontend (phases 6–7) only draws it.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 4. The model is ported and exact (0225–0227). This is the same split the Markets tab uses
(`macro_snapshot.py`): Python computes the values, the colours and the tooltip text, and React renders them.

**One thing his page does that you must reproduce: it re-reads 4-decimal CSVs.** His model writes `bi_scores_weekly.csv` and
`group_revisions_weekly.csv` with `float_format="%.4f"`, and his page **reads those files back**, so every table colour, rank, tooltip and chart
value is computed from 4-dp-rounded numbers. This changes visible output: on the real data, Communication Services' value rank is 7 from the
CSV and 8 unrounded, and 7 of 95 tooltips differ. So the first step is `_csv_round`, applied to both frames. The planner verified that
`float(f"{x:.4f}")` equals his CSV round trip bit for bit.

## Files

Create:
- `backend/app/sector_snapshot.py`
- `backend/tests/test_sector_snapshot.py`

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

`reference files/new integration/Market Scorecards 2/code/breadth/sector_scorecard.py`:
- **verbatim:** the constants `UNIVERSES`, `TAB_LABEL`, `PILLARS`, `METRIC_LABEL` and `SHORT`, and the functions `pillars_of`, `fmt`, `pct`,
  `short`, `statuses`, `tooltip` and `_div_color`;
- **the data parts of `universe_panel`:** everything before `n = len(d)`, plus the range and tick logic inside `small_multiples`. **Port the
  data, not the SVG.** Drop all HTML, SVG, CSS, JS, the logo and the pixel geometry, except the one place it decides data: the tick filter below.

`weights` comes from `app.sector_rotation`.

## Interface

```python
def _csv_round(df: pd.DataFrame) -> pd.DataFrame: ...   # every float64 column: v -> float(f"{v:.4f}"), NaN stays NaN; others unchanged
def sym_range(x: pd.Series, ref: float) -> tuple[float, float]: ...   # his `sym=True` branch
def own_range(x: pd.Series, ref: float) -> tuple[float, float]: ...   # his `not shared` branch (2nd-98th percentile)
def ticks(lo: float, hi: float, ref: float) -> list[float]: ...       # sorted({lo, ref, hi}), then his pixel filter (below)
def build_sector_snapshot(scores: pd.DataFrame, breadth: pd.DataFrame, fwd_pe: pd.DataFrame) -> dict: ...
def build_from_parsed(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> dict: ...
```

- **`build_sector_snapshot`** takes `sector_rotation.scores(...)`, `sector_breadth.group_metrics(...)` and the **unfiltered** forward P/E frame.
  It applies `_csv_round` to `scores` and `breadth` first, then `fwd_pe.where(fwd_pe > 0)`, which is his `load()`. `fwd_pe` is not rounded,
  because his page reads it from the workbooks.
- **`build_from_parsed`** runs the whole chain:
  - `hist, members = load_hist(archive, pulls), load_members(archive, pulls)`;
  - `breadth = group_metrics(hist, members)`;
  - `s = scores(hist, members, archive, pulls)`;
  - `pe = sector_rotation._value_tab("Fwd PE (BDH)", archive, pulls)`, which is his `load()`'s P/E source (pulls newest first, then the main archive);
  - `return build_sector_snapshot(s, breadth, pe)`.
- **`ticks`:** his filter, with his constants `T = 8` and `ih = 120 - 8 - 18`:
  `Y(v) = T + (hi - min(max(v, lo), hi)) / (hi - lo) * ih`. Keep `t` when `t == ref or abs(Y(t) - Y(ref)) > 11`.

### Output shape

Every date is an ISO `"YYYY-MM-DD"` string. Every NaN becomes `None`. `json.dumps(result, allow_nan=False)` must succeed.

```python
{"universes": [   # exactly two, in UNIVERSES order: "Sectors", then "Baskets"
  {
    "key": "Sectors",                               # his universe name ("Baskets" for themes)
    "label": "Sectors",                             # TAB_LABEL ("Themes" for Baskets)
    "title": "Sector Rotation Scorecard",           # UNIVERSES[key][0]
    "subtitle": "S&P 500 sectors  |  as of 02 Dec 2026",   # f"{sub}  |  as of {asof:%d %b %Y}", two spaces each side of the bar
    "asof": "2026-12-02",
    "n": 11,                                        # len(d)
    "columns": [{"key": "overall", "label": "Overall"}, {"key": "momentum", "label": "Momentum"}, ...],   # "overall" + pillars_of(d)
    "rows": [                                       # d.sort_values("overall_rank") order
      {"group": "S5HLTH Index", "name": "Health Care",
       "members": None,                             # int(members) for "Baskets" only, else None
       "cells": [{"key": "overall", "cls": "g", "pos": 1, "tip": "<tooltip('overall', ...)>"}, ...]}   # same order as columns
    ],
    "bars": [                                       # one per pillars_of(d), in that order
      {"key": "value", "label": "Relative Value (z-score)",   # PILLARS[p], plus " (z-score)" for value only
       "items": [{"group": "...", "name": "...", "short": "...", "value": 3.693, "text": "+3.69", "cls": "g", "pos": 1}]}
                                                    # items in d[p].sort_values(ascending=False) order; text = fmt(p, value)
    ],
    "rank_history": {"dates": ["2025-12-05", ...],  # hist.columns: his `h` window (date > asof - 52 weeks)
                     "rows": [{"group", "name", "short",
                               "ranks": [1, None, ...],   # int(overall_rank) or None
                               "status": ["g", None, ...],# his `stt`, or None where the rank is NaN
                               "latest": 1}]},            # int(last non-NaN rank), or None if there is none; rows in `order`
    "breadth_heatmap": {"months": ["2025-12-26", ...],    # his `me` columns: the last data date in each month
                        "rows": [{"group", "name", "short", "benchmark": False,  # True only for "SPX Index"
                                  "values": [0.12, None, ...], "colors": ["#80B7A1", None, ...]}]},   # _div_color; rows in his `me` order
    "breadth_lines": [                              # his `lines`, in order, skipping panels whose series is empty after dropna()
      {"group": "...", "title": "<short name>", "t": [...], "v": [...], "lo": -0.4, "hi": 0.4, "ticks": [-0.4, 0.0, 0.4]}
                                                    # t/v = the dropna()'d series; lo/hi = sym_range(v, 0.0); ticks(lo, hi, 0.0)
    ],
    "pe_rel": [                                     # his `rel`, in order (groups in `order` that are columns of pe)
      {"group": "...", "title": "<short name>", "t": [...], "v": [...],
       "pe": [...], "spx_pe": [...],                # pe[g] and pe["SPX Index"] at each t (his hover label's two numbers)
       "lo": 0.9, "hi": 1.4, "ticks": [0.9, 1.0, 1.4], "mean": 1.13}
                                                    # lo/hi = own_range(v, 1.0); ticks(lo, hi, 1.0); mean = x.mean()
    ]
  }, ...]}
```

**Do not** precompute hover-label strings for the line panels. There are thousands of points; the frontend formats them from `t`, `v`, `pe` and `spx_pe`.

## Tests (`backend/tests/test_sector_snapshot.py`)

Every expected value came from **his code on pandas 2.2.3**. Use typed literals (`pd.Timestamp(...)`, floats), not date strings. Compare floats
with `pytest.approx(x, rel=1e-12, abs=1e-15)` unless stated.

1. **`_csv_round`:** a float column `[0.12345, -0.706695144697498, 2.0, 0.00005, -0.00005, NaN]` → `[0.1235, -0.7067, 2.0, 0.0001, -0.0001, NaN]`,
   compared with `==` and NaN in place. A text column and an int column come back unchanged.
2. **`statuses` (ties share the better slot) and `pillars_of` (an all-NaN pillar is dropped).** Index `A`–`G`:
   - `momentum [0.3, 0.2, 0.2, 0.1, 0.0, -0.1, -0.2]`;
   - `revisions [0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07]`;
   - `trend` all NaN;
   - `score [5.0, 4.0, 4.0, 3.0, 2.0, 2.0, 1.0]`.
   
   `pillars_of` → `["momentum", "revisions"]`. Expected `(pos, cls)`:
   - momentum: A (1, g), B (2, g), C (2, g), D (4, y), E (5, r), F (6, r), G (7, r);
   - revisions: A (7, r), B (6, r), C (5, r), D (4, y), E (3, g), F (2, g), G (1, g);
   - overall: A (1, g), B (2, g), C (2, g), D (4, y), E (5, r), F (5, r), G (7, r).
3. **`tooltip`.** Row: `group "S5ENRS Index", score 6.2, overall_pos 6, momentum 0.0834, momentum_pos 4, revisions -0.0104, rev_median 0.0021,
   rev_n 21.0, revisions_pos 3, trend -0.5689, fwd_growth 0.1, prev_growth 0.6689, trend_date pd.Timestamp("2026-09-30"), trend_pos 10,
   value -1.1482, value_ratio 0.8734, value_metric "EBITDA", value_pos 9`, with `n = 11` and pillars `["momentum", "revisions", "trend", "value"]`.
   Each must equal exactly:
   - overall: `Weighted average of the 4 pillar ranks: 6.20 (momentum 20%, revision breadth 40%, earnings trend 20%, relative value 20%) — rank 6 of 11. Top 3 = BI long bucket, bottom 3 = short bucket.`
   - momentum: `Total return from 180 to 14 days ago: +8.3% — rank 4 of 11`
   - revisions: `25th percentile of companies' 3-month EPS revisions (next 12 months): -1.0%; median +0.2%; 21 companies — rank 3 of 11`
   - trend: `Forward 12M net income growth +10.0% minus previous 12M growth +66.9% = -56.9% (as of 30 Sep 2026) — rank 10 of 11`
   - value: `Relative value (fwd EBITDA / price): yield 0.87x the S&P 500's; z-score vs the last 5 years -1.15 (higher = cheaper than usual) — rank 9 of 11`
   - A theme row (`group "GSTMTSFT Index", score 7.3333, overall_pos 1`, `n = 10`, pillars `["momentum", "revisions", "trend"]`), overall:
     `Weighted average of the 3 pillar ranks: 7.33 (momentum 33%, revision breadth 33%, earnings trend 33%) — rank 1 of 10. Top 3 = BI long bucket, bottom 3 = short bucket.`
4. **`fmt`, `short`, `_div_color`:**
   - `fmt("value", -1.1482)` → `"-1.15"`; `fmt("momentum", 0.0834)` → `"+8.3%"`; `fmt("trend", NaN)` → `"n/a"`.
   - `short` of `["Information Technology", "GS AI Semis", "Energy", "Consumer Staples"]` → `["Info Tech", "AI Semis", "Energy", "Cons Staples"]`.
   - `_div_color` of `[0.0, 0.25, 0.5, 0.9, -0.1, -0.5]` → `["#F1F3F5", "#80B7A1", "#0F7B4D", "#0F7B4D", "#E7C7CD", "#C0152F"]`.
5. **Ranges and ticks** (exact `==`):
   - `sym_range(pd.Series([-0.12, 0.05, 0.31, -0.02, 0.08, 0.15]), 0.0)` → `(-0.4, 0.4)`, and `ticks(-0.4, 0.4, 0.0)` → `[-0.4, 0.0, 0.4]`.
   - `sym_range(pd.Series([0.01, 0.02, -0.03]), 0.0)` → `(-0.1, 0.1)`: the minimum half-range is 0.05, rounded up to 0.1.
   - `own_range(pd.Series([1.05, 1.12, 1.31, 0.98, 1.02, 1.18, 1.25]), 1.0)` → `(0.9, 1.4)`, and `ticks(0.9, 1.4, 1.0)` → `[0.9, 1.0, 1.4]`.
   - `own_range(pd.Series([0.95, 1.2, 1.5, 1.85]), 1.0)` → `(0.9, 1.9)`, and **`ticks(0.9, 1.9, 1.0)` → `[1.0, 1.9]`**. The 0.9 tick would print
     9.4 px from the reference line, so it is dropped.
6. **Shape and JSON safety.** `build_sector_snapshot` on a small synthetic `scores` / `breadth` / `fwd_pe` you construct, with at least 6 sectors
   and 6 themes over at least 3 weekly dates, and some NaN:
   - the two universes come back in order `Sectors`, `Baskets`;
   - every key in the shape above is present;
   - `members` is None for Sectors and an int for Baskets;
   - the value bar's label is `"Relative Value (z-score)"`;
   - `json.dumps(result, allow_nan=False)` succeeds.

## Out of scope

- Storage, the rebuild job and routes. Phase 5 decides where this runs, given Render's 512 MB.
- Frontend: phases 6 and 7.
- Memory optimisation. Exactness first.
- Any change to `sector_inputs.py`, `sector_breadth.py`, `sector_rotation.py` or the Markets snapshot.
- His backtest output, his values workbook and his combined iframe page.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_snapshot.py -q` passes all 6 cases (from `backend/`).
2. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1198. Paste the final summary line, re-running if it is cut off.
3. `grep -nE "<svg|<div|<rect|<text|escape\(|base64" app/sector_snapshot.py` prints nothing. Data only, no markup.
4. `grep -nE "^\s*(from|import) .*(sector_scorecard|bbg_groups|bi_rotation|openpyxl)" app/sector_snapshot.py` prints nothing.
5. `grep -c "_csv_round(" app/sector_snapshot.py` prints at least `2`: the definition and at least one call. The audit reads that both `scores` and `breadth` are rounded.
6. **Planner-run (exact):** `sector_port_check.py page`. `build_from_parsed` on the real archive and 3 pulls must match, field for field, what
   his page functions received on pandas 2.2.3 (from his own CSVs):
   - the subtitles, row order, members, every cell's `cls`/`pos`/`tip`, and the bar order and texts;
   - the rank-history dates, ranks and statuses;
   - the heatmap months, row order, values and colours;
   - every line and P/E panel's `t`, `v`, `lo`/`hi`/`ticks`, `mean`, `pe` and `spx_pe`.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_snapshot.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -nE "<svg|<div|<rect|<text|escape\(|base64" app/sector_snapshot.py
grep -nE "^\s*(from|import) .*(sector_scorecard|bbg_groups|bi_rotation|openpyxl)" app/sector_snapshot.py
grep -c "_csv_round(" app/sector_snapshot.py
```

If `/tmp/ms2_venv` and `/tmp/ms2_probe` exist, you may run the planner's check yourself:
`/tmp/ms2_venv/bin/python ../contracts/tools/sector_port_check.py ref`, then `DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py page`.
Do not edit the tool. State which files you created, and list anything you could not reproduce exactly under "Uncertain".

## Tooltips

None in this contract. The tooltip **text** is data here; the hover UI comes with the frontend contracts.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** The planner runs the exact comparison during the audit.

## Open questions

None. If a field cannot be made to match his page by porting his code, report `BLOCKED` with the field and both values.
