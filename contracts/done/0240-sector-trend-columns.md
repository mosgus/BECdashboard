# Contract 0240 — Sectors & Themes: store trend rows as columns (memory headroom)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The consolidated state holds its earnings-trend rows as a compact column table, not as a list of Python tuples, and `trend_inputs` reads
them with array operations. The page output stays **byte-identical**. Also fix 4 tests left at the old 24 h lock by Gunnar's commit `0482b09`.

## Why

Each weekly pull adds about 930 trend rows (`(date, id, 12 items)` tuples). As Python objects they dominate the growth of the
rebuild and fold steps. The planner re-measured with `contracts/tools/sector_mem_check.py`, which since today re-dates each synthetic pull's
trend rows as real pulls are dated. Then the planner prototyped this exact change in a `/tmp` copy:

| Pulls | Rebuild: now → columns | Fold: now → columns |
|---|---|---|
| 3 | 194 → 184 MB | 189 → 184 MB |
| 52 (~1 year) | 231 → **200** | 218 → **197** |
| 104 (~2 years) | 290 → **236** | 258 → **223** |

The production pipeline adds ~17 MB on top of the check's numbers. Without this, the 240 MB budget is reached at roughly 45 pulls (about
Sept–Oct 2027). The prototype also passed `sector_pipeline_check.py` (sha `dae3b4e201a769cb`, rebuild 211 → 202 MB) and `sector_port_check.py
rotation` / `page` (IDENTICAL to the coworker's code). With the test edits below, the full suite gave **1338 passed, 0 failed**.

The archive and pulls as parsed (`ParsedArchive.trend` / `ParsedPull.trend` lists) do **not** change. Only the state's copy becomes a table, and
`trend_inputs` accepts either form.

## Files

Modify only:
- `backend/app/sector_rotation.py`
- `backend/app/sector_state.py`
- `backend/app/sector_inputs.py` (one annotation comment only, see 3)
- `backend/tests/test_sector_state.py`
- `backend/tests/test_api_macro_data.py`, `backend/tests/test_sector_routes.py`, `backend/tests/test_sector_store.py` (the lock edits in 6 only)

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one
exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Changes

### 1. `app/sector_rotation.py`: replace the whole of `trend_inputs` (from `def trend_inputs` up to, not including, `def _growth`) with exactly:

```python
TREND_VALUES = [f"v{k}" for k in range(12)]


def trend_table(rows) -> pd.DataFrame:
    """(date, id, items) trend rows as columns: date, id, the GAAP flag (item 6) and items 0-11 as float, read as his loop's
    num() reads them (int or float -> float, anything else -> NaN). The consolidated state stores its trend rows this way:
    as tuples they were the largest part of its memory."""
    num = lambda v: float(v) if isinstance(v, (int, float)) else np.nan
    rows = list(rows)
    cols = {"date": [r[0] for r in rows], "id": [r[1] for r in rows],
            "gaap": [isinstance(r[2][6], str) and r[2][6].upper().startswith("GAAP") for r in rows]}
    for k, c in enumerate(TREND_VALUES):
        cols[c] = [num(r[2][k]) for r in rows]
    return pd.DataFrame(cols)


def trend_inputs(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """Per company and calculation date: prev / cur / fwd net income in USD (REITs: FFO x shares). Archive
    quarter-ends + one 'today' per refresh pull (which also carries currency and industry group). `archive.trend` is
    either the parsed rows or, in a consolidated state, already a trend_table."""
    reit = set(archive.reit_ids)
    parts = [archive.trend if isinstance(archive.trend, pd.DataFrame) else trend_table(archive.trend)]
    ccy_new = {}
    for p in order_pulls(pulls):
        for date, i, items in p.trend:
            if isinstance(items[12], str) and len(items[12]) == 3:
                ccy_new[i] = items[12]
            if str(items[13]).startswith("6010"):
                reit.add(i)
        parts.append(trend_table(p.trend))
    nonempty = [part for part in parts if len(part)]
    f = pd.concat(nonempty, ignore_index=True) if nonempty else parts[0]

    v = f[TREND_VALUES].to_numpy(dtype=float)
    ni = np.where(f["gaap"].to_numpy(dtype=bool)[:, None], v[:, 3:6], v[:, 0:3])
    ids = f["id"].astype(object)
    is_reit = ids.isin(reit).to_numpy() & ~np.isnan(v[:, 8])
    ni = np.where(is_reit[:, None], np.column_stack([v[:, 7] * v[:, 11], v[:, 8] * v[:, 10], v[:, 9] * v[:, 10]]), ni)
    # re-domiciled companies appear under the old and the current ID: count them once, preferring the current ID
    t = (pd.DataFrame({"date": f["date"].to_numpy(), "id": ids.map(lambda i: ALIASES.get(i, i)).to_numpy(),
                       "old_id": ids.isin(set(ALIASES)).to_numpy(), "prev": ni[:, 0], "cur": ni[:, 1], "fwd": ni[:, 2]})
         .sort_values("old_id", kind="stable").drop_duplicates(["date", "id"]).drop(columns="old_id"))
    ccy, fx = _fx(ccy_new, archive, pulls)
    if ccy is None:     # no currency data yet: leave out the foreign reporters rather than mix currencies
        t = t[~t["id"].isin(set(HOME) - {"BRK/B UN Equity"})]
    else:
        c = t["id"].map(ccy).fillna("USD")
        rate = [1.0 if k == "USD" or k not in fx else fx[k].asof(d) for k, d in zip(c, t["date"])]
        t[["prev", "cur", "fwd"]] = t[["prev", "cur", "fwd"]].div(rate, axis=0)
    return t.dropna()
```

### 2. `app/sector_state.py`

- `STATE_VERSION = 1` → `STATE_VERSION = 2`. Stored states made under 1 are then rebuilt from the archive automatically, so production
  heals itself on the first update after deploy.
- Add `from app.sector_rotation import trend_table` directly above `from app.sector_snapshot import build_from_parsed`. Add
  `app.sector_rotation` to the module docstring's `Tier 3:` line.
- In `_compact`, after the `members["id"]` line, add: `archive.trend["id"] = archive.trend["id"].astype("category")`.
- In `initial_state`: `shaped = dataclasses.replace(archive, hist=hist, members=archive.members.copy())` →
  `shaped = dataclasses.replace(archive, hist=hist, members=archive.members.copy(), trend=trend_table(archive.trend))`.
- In `fold`:
  - `pull_currency, reit, trend = dict(state.pull_currency), set(a.reit_ids), list(a.trend)` →
    `pull_currency, reit = dict(state.pull_currency), set(a.reit_ids)`
  - delete the line `trend.append((date, i, tuple(items[:12])))` (the loop keeps its currency and REIT lines).
  - Before `folded = dataclasses.replace(`, add:
    `trend = a.trend if not pull.trend else pd.concat([a.trend, trend_table(pull.trend)], ignore_index=True)  # the pull's items 0-11`
    The `trend=trend,` argument stays as it is.

### 3. `app/sector_inputs.py`

Only the `ParsedArchive.trend` annotation line: `trend: list[tuple[pd.Timestamp, str, tuple]]` → `trend: list[tuple[pd.Timestamp, str, tuple]] | pd.DataFrame`.
Append to its comment: `; a SectorState's archive holds it as sector_rotation.trend_table columns`. Change nothing else.

### 4. `tests/test_sector_state.py`

- Imports: add `from app.sector_rotation import TREND_VALUES, trend_inputs, trend_table` directly above `from tests.sector_fixtures import ...`.
- In `test_the_oldest_pulls_currency_wins_and_reits_are_collected`, replace the two assertions on `state.archive.trend` (the
  `[(t[1], len(t[2])) ...]` one and the `state.archive.trend[1][0] ...` one) with:
  ```python
      trend = state.archive.trend                                                               # columns since 0240, one row per item row
      assert list(trend.columns) == ["date", "id", "gaap", *TREND_VALUES]
      assert list(trend["id"].astype(str)) == ["PLD UN Equity", "AAA UN Equity", "AAA UN Equity", "REIT UN Equity"]
      assert trend["date"].iloc[1] == pd.Timestamp("2026-11-18") and trend["date"].iloc[3] == pd.Timestamp("2026-11-30")
  ```
  Keep its last line (`assert arch.currency == ... and len(arch.trend) == 1`).
- In `digest`: `"trend": [[str(t), i, [str(x) for x in items]] for t, i, items in archive.trend],` → `"trend": rows(archive.trend, False),`
- Add these two tests directly above the `# ---... the DB: fixtures` comment line:
  ```python
  def test_the_state_s_trend_columns_give_the_same_trend_inputs_as_the_rows():
      arch, pulls = make_archive(), three_pulls()
      by_rows = trend_inputs(arch, pulls).sort_values(["date", "id"]).reset_index(drop=True)
      by_state = trend_inputs(fold_all(arch, pulls).archive, []).sort_values(["date", "id"]).reset_index(drop=True)
      pd.testing.assert_frame_equal(by_state, by_rows)


  def test_trend_table_reads_items_as_his_num_does():
      items = (1, 2.5, True, "x", None, 4, "gaap ", 7, 8, 9, 10, 11)
      ifrs = items[:6] + ("IFRS",) + items[7:]
      t = trend_table([(pd.Timestamp("2026-12-02"), "A UN Equity", items), (pd.Timestamp("2026-12-02"), "B UN Equity", ifrs)])
      assert t["v0"].tolist() == [1.0, 1.0] and t["v1"].tolist() == [2.5, 2.5] and t["v2"].tolist() == [1.0, 1.0]
      assert t[["v3", "v4", "v6"]].isna().all().all() and t["gaap"].tolist() == [True, False]
  ```

### 5. No other test changes for 0240.

### 6. The 12 h lock (Gunnar's `0482b09` set `UPLOAD_LOCK` to 12 h and updated only `test_macro_store.py`). These 4 tests fail on the current tree:
- `tests/test_api_macro_data.py`: `(T + timedelta(hours=24)).isoformat()` → `(T + timedelta(hours=12)).isoformat()`
- `tests/test_sector_routes.py`: `(opened + timedelta(hours=24)).isoformat()` → `(opened + timedelta(hours=12)).isoformat()`
- `tests/test_sector_store.py`: all 3 occurrences of `T + 24 * H` → `T + 12 * H`

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest -q` gives **0 failed** and **1338 passed**. Paste the final line of a run made after your last edit.
2. `grep -n "list(a.trend)\|trend.append" app/sector_state.py` prints nothing. `grep -n "STATE_VERSION = 2" app/sector_state.py` prints one line.
3. `grep -n "24 \* H\|hours=24" tests/test_api_macro_data.py tests/test_sector_routes.py tests/test_sector_store.py` prints nothing.
4. **Planner-run:**
   - `sector_pipeline_check.py`: PASS, sha `dae3b4e201a769cb`, every step ≤ 210 MB.
   - `sector_port_check.py rotation` and `page`: IDENTICAL.
   - `sector_mem_check.py --state --pulls 104` ≤ 240 MB and `--fold --pulls 104` ≤ 230 MB.

   You may run these yourself; they touch only `/tmp`.

## Verification to run and paste

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest -q
grep -n "list(a.trend)\|trend.append" app/sector_state.py
grep -n "STATE_VERSION = 2" app/sector_state.py
grep -n "24 \* H\|hours=24" tests/test_api_macro_data.py tests/test_sector_routes.py tests/test_sector_store.py
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_pipeline_check.py
```

State which files you changed.

## Tooltips

None.

## Human verification — does Gunnar need to run anything?

**Commit and deploy only.** No migration and no CLI command. After deploy, the next page visit's update sees the new STATE_VERSION and refolds
from the stored archive. Then `/macro/sectors/data` shows a new `last_update` with "refolded 3", or "refolded N" for however many pulls exist, and the page is unchanged.

## Open questions

None.

---

## Report (coder, haiku): COMPLETE

Six listed files changed. Suite 1338 passed. All greps were clean (STATE_VERSION = 2 on line 32). Pipeline check PASS: sha identical, steps ≤203 MB. The coder did not run the port or
104-pull memory checks (they are planner-run).

## Planner audit (2026-12-03): ACCEPTED

- I diffed the code against the planner's validated prototype (/tmp/be_trend). The only differences are the contract's own clean-ups: the full docstrings, the restored
  comments, `nonempty`, the empty-pull guard in `fold`, and the Tier line. The `sector_inputs.py` change is the annotation line only.
- My re-run of the full suite: **1338 passed, 0 failed**.
- `sector_port_check.py rotation` and `page`: **IDENTICAL**.
- `sector_mem_check.py`: `--state --pulls 3` 185 MB, sha IDENTICAL; `--state --pulls 104` **238 MB** (≤240); `--fold --pulls 104` **224 MB** (≤230).
- The coder's pipeline check: PASS, sha `dae3b4e201a769cb`, rebuild 203/202, folds ≤184 (all ≤210).
- Gunnar commits and deploys. Production refolds once on the first page visit (STATE_VERSION 2 changes the key).
