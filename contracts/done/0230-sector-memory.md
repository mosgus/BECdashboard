# Contract 0230 — Sectors & Themes: cut the rebuild's peak memory to fit Render (≤ 240 MB)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The weekly Sectors & Themes rebuild (`sector_snapshot.build_from_parsed`, run on stored parsed inputs) peaks at **≤ 240 MB RSS**, down from
**506 MB**, with **byte-identical output**.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", memory decision. Render gives 512 MB. Gunnar ruled out a bigger instance and a separate worker, and
Render shows no memory metrics on this plan. The planner measured the web process locally (`import app.main` plus a few requests) at about
**230 MB**, so a rebuild running beside it must stay at about 240 MB. Today it is 506 MB, so phase 5 (uploads and rebuild) cannot ship until this lands.

**Where the memory goes** (planner profile, peak RSS, cumulative; memory is not returned to the OS between steps, so freeing late helps little):

| Stage | Peak |
|---|---|
| imports (pandas etc.) | ~69 MB |
| unpickle the parsed inputs | 146 MB. `archive.hist` alone is ~71 MB, with 650k rows of text IDs |
| `load_hist` + `load_members` | 255 MB (concat, `replace` and `drop_duplicates` copies) |
| `group_metrics` | 474 MB (long revision frames and the membership merges on text keys) |
| `scores` | 504 MB |

**Planner probes:**
- Recoding `id`/`group` as integer codes assigned in **sorted** order, before `group_metrics`, cut that step's growth from +179 MB to +126 MB,
  with the output still 4,806 identical rows.
- Categorical `id` on hist alone: 502 → 478 MB, snapshot identical.
- Categorical `group` on members **broke** a comparison inside the model. Prefer explicit sorted integer codes over pandas categoricals for `group`.

No single change gets there. It takes several together, and 240 MB is tight. **If you cannot reach 240 MB, stop at your best exact result and report
`PARTIAL`** with the per-stage profile. Do not trade exactness for memory.

## Files

Modify (only as needed, behaviour-preserving):
- `backend/app/sector_inputs.py`
- `backend/app/sector_breadth.py`
- `backend/app/sector_rotation.py`
- `backend/app/sector_snapshot.py`

Create, if you add tests for new internal helpers: `backend/tests/test_sector_memory.py`.

**Do not edit any existing test file** (`test_sector_inputs.py`, `test_sector_breadth.py`, `test_sector_rotation.py`, `test_sector_snapshot.py`,
`sector_fixtures.py`). They must pass unmodified, because they are the CI half of the exactness guarantee. If a change you need makes one of
them fail, a public dtype change for instance, **report `BLOCKED`** with the test and the reason instead of editing it.

**Do not edit `contracts/tools/`.** The two planner tools are the judges.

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

## The judges (planner tools; run them, don't edit them)

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py          # peak RSS of the rebuild from parsed inputs; prints the snapshot sha
/tmp/ms2_venv/bin/python ../contracts/tools/sector_port_check.py ref              # once: the pandas-2 reference (only if /tmp/sector_ref.pkl is missing)
for m in inputs breadth rotation page; do DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py $m; done
```

- `sector_mem_check.py` parses the real files with your current code into a pickle (not measured). It then measures, in a fresh process,
  unpickling plus `build_from_parsed`: that is the weekly production path, with the pickle standing in for phase 5's stored parsed frames.
  The baseline today is `peak 506 MB, 3.5 s, snapshot sha dae3b4e201a769cb`.
- `sector_port_check.py` holds every stage to the coworker's output. Its `_norm` already treats categorical columns as their values, so compact
  dtypes in a frame do not register as differences.

## Rules

1. **Exact output.** `sector_mem_check.py` must print the **same snapshot sha `dae3b4e201a769cb`**, and all four port-check modes must stay IDENTICAL.
   The sha is over the sorted-key JSON, so it is the strongest single check: any changed value, order or NaN changes it.
2. **Public signatures stay.** `parse_pull`, `parse_archive`, `order_pulls`, `load_hist`, `load_members`, `weekly_eps`, `revisions`, `membership_on`,
   `group_metrics`, `scores`, `backtest`, `build_sector_snapshot` and `build_from_parsed` keep their names, arguments and return columns, so the
   existing tests pass unmodified. Internal representation is free: integer codes, compact dtypes, private helpers, early `del`.
3. **Sorted codes preserve order.** If you encode `id`/`group` as integers, assign codes in sorted string order (for example
   `pd.Index(sorted(...)).get_indexer(...)`), so every groupby, pivot and sort produces the same order as on strings. Decode back to strings before
   anything leaves a public function, and before `NAMES`/`VALUE_METRIC`/`weights` lookups.
4. **No new dependencies** (no pyarrow, polars or duckdb). No multiprocessing, no chunked re-computation, and no change to which data the model
   reads. The answer must be the same computation, stored and staged more frugally.
5. **Readability.** The code must still read as his model. Keep his function boundaries and comments. Put the encoding and decoding in a few clearly
   named private helpers, not sprinkled through every function.

## Ideas, in the planner's order of expected payoff (not a checklist)

- **`load_hist`:** build the merged frame without the full-width concat, `replace` and `drop_duplicates` copies of text columns, for example by
  coding IDs per part before the concat.
- **`group_metrics` / BI `revisions` / `trend` / `membership_on`:** run the merges and groupbys on integer codes. These long frames (460k revision
  rows, 334k membership rows) are where the 220 MB goes.
- Release large intermediates as soon as they are dead (`del` plus scoping), especially before `scores` starts.
- **Optional:** the parsed `hist` frames themselves (`ParsedPull.hist`, `ParsedArchive.hist`) could hold compact `id`/`fpr` dtypes. That shrinks the
  stored size too. It only works if `test_sector_inputs.py` still passes unmodified; if it does not, leave the parse outputs as they are.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py` prints `peak ≤ 240 MB` and `snapshot sha dae3b4e201a769cb`, and exits 0.
   **`PARTIAL`** is acceptable as an outcome only with the sha unchanged, the best peak reached and a per-stage peak table like the one in Why.
2. All four `sector_port_check.py` modes print `IDENTICAL` / `ALL IDENTICAL`.
3. `DATABASE_URL="" .venv/bin/pytest -q` passes. The baseline is 1214; paste the final summary line.
4. State every file you changed. None of the existing test files and nothing under `contracts/tools/` may be among them (the audit diffs them against `HEAD`).
5. `grep -nE "^\s*(from|import) .*(pyarrow|polars|duckdb|multiprocessing)" app/sector_*.py` prints nothing.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py
for m in inputs breadth rotation page; do DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py $m | tail -1; done
DATABASE_URL="" .venv/bin/pytest -q
grep -nE "^\s*(from|import) .*(pyarrow|polars|duckdb|multiprocessing)" app/sector_*.py
```

Also paste a before/after per-stage peak table, measured the way the planner's table was: cumulative `ru_maxrss` after unpickle, `load_hist`,
`group_metrics`, `scores` and the snapshot.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** The planner re-runs both judges during the audit.

## Open questions

None. If 240 MB is unreachable without breaking a rule, report `PARTIAL` with numbers. Do not relax a rule yourself.
