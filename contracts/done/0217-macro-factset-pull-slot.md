> ## ⚠ REVISED 2026-12-02 — re-read this file before executing
> The first run correctly reported `BLOCKED`. Criterion 2 dates the template's LATEST row `TEMPLATE_END + 3 days`, which is
> 2 Nov 2026. The equity card's "as of" follows the newest estimate date, so `tests/test_macro_snapshot.py:49`'s
> `endswith("|  as of 30 Oct 2026")` (two spaces after `|`) cannot survive criterion 9. That contradiction was the planner's. **The one allowed
> change** is that this assertion's expected text becomes `"|  as of 02 Nov 2026"`. Keep the two spaces, and change only the date. `tests/test_macro_snapshot.py` is now on the
> file list for that line only. **Everything else from the first run is already in the working tree and was reviewed.**
> Do not redo or revert any of it. Make the one edit, re-run the verification, and report.

# Contract 0217 — Macro inputs: one FactSet pull replaces 13 files; Bloomberg macro must be a values copy

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

**Run after 0216 is accepted.** Both edit `macro_equity.py`.

## Goal

The Macro scorecard has **3 input slots instead of 15**:

| slot | replaces | file | read how |
|---|---|---|---|
| `factset` | `cy1`, `cy2` and the 11 `cons_*` slots | `FactSet_CY_Pull.xlsx` | parsed exactly as the coworker's `factset_pull.py` reads it |
| `macro` | (unchanged) | the Bloomberg macro workbook | now **rejects a workbook that still holds formulas** |
| `pmis` | (unchanged) | `PMIs.xlsx` | `data_through` now means the newest month **with a value** |

The scoring code receives the same `MacroInputs` it does today, with the frames now built from the pull.

## Why

`REBUILD.md`, "Macro: coworker's 2026-11-30 update". His project now reads one FactSet Excel add-in workbook
(`reference files/new integration/Market Scorecards/1_terminal/FactSet_CY_Pull.xlsx`) for both the estimates and the
ETF holdings.

His `code/scorecard/factset_pull.py` is the reference implementation. **Port its reading half (`_dates`,
`_weekly`, `estimates`, `holdings`) faithfully.** The planner holds the port to exact equality against his output on
his real file.

The macro guard exists because our parser accepts his Bloomberg **Live** workbook without complaint. That workbook still
holds BDH formulas, and with no cached value the anchor cell of each series reads as empty, so every series silently
loses its first row. His `run_all.py:92-104` refuses such files. We do the same, at upload time.

`PMIs.xlsx` now pre-fills dates to December 2027, with blanks after the last published month. As written today,
`data_through` would report 2027-12-01.

**Gunnar decided (2026-12-02) that the old slots are purged, not migrated.** Production never received uploads.
`macro_uploads.slot_id` is a free string, so no migration is needed: rows under old ids, if any exist, are simply
never read again, because every consumer iterates `SLOTS`.

## Files

Modify:
- `backend/app/macro_inputs.py`:
  - `MARKETS`;
  - `SLOTS`;
  - a new `factset` parser;
  - the macro formula guard;
  - PMI `data_through`;
  - `parse_inputs`;
  - templates;
  - removal of the dead CY/constituents code.
- `backend/app/macro_equity.py`:
  - `load_estimates` date handling;
  - `load_constituents`;
  - the module docstring's "Data:" paragraph.
- `backend/app/macro_store.py`: the "15 input slots" wording in the docstring, and the `MAX_UPLOAD_BYTES` comment. No logic changes.
- `backend/app/routers/macro.py`: comments saying "15", only. No logic changes.
- `backend/tests/test_macro_inputs.py`, `backend/tests/test_api_macro_data.py`, `backend/tests/test_macro_build.py`, `backend/tests/test_macro_store.py`,
  `backend/tests/test_macro_econ.py`, `backend/tests/test_macro_snapshot.py`, `backend/tests/test_api_macro.py`:
  only as needed for the slot change (see criterion 12).
- `backend/tests/test_macro_snapshot.py`: the equity-card `as of` assertion at about line 49 only. `"|  as of 30 Oct 2026"` becomes `"|  as of 02 Nov 2026"` (two spaces after `|`, as in the file).

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only.** Read `factset_pull.py`, `scorecard.py:56-110` and `run_all.py:60-110` as much as you need.

## Interface

### `MARKETS` and `SLOTS`

```python
MARKETS = {  # key -> (label, FactSet pull tab)
    "US": ("U.S.", "SPY-US"), "CA": ("Canada", "EWC-US"), "UK": ("U.K.", "EWU-US"), "EZ": ("Eurozone", "EZU-US"),
    "DE": ("Germany", "EWG-US"), "FR": ("France", "EWQ-US"), "JP": ("Japan", "EWJ-US"),
    "CN": ("China", "MCHI-US"), "BR": ("Brazil", "EWZ-US"), "KR": ("South Korea", "EWY-US"), "TW": ("Taiwan", "EWT-US"),
}

SLOTS: tuple[Slot, ...] = (
    Slot("factset", "FactSet CY pull (estimates and ETF holdings)", "FactSet", "FactSet_CY_Pull.xlsx", None),
    Slot("macro", "Bloomberg macro series", "Bloomberg", "Bloomberg_Macro_Data.xlsx", None),
    Slot("pmis", "S&P Global PMIs", "S&P Global", "PMIs.xlsx", None),
)
```

- `MARKETS` values become 2-tuples. Update every destructuring of them in the files listed above.
- `Slot.market` stays in the dataclass, always `None`. Removing the field would ripple into `macro_store`/router serialization, which is out of scope.

### The `factset` parser

Port these functions from `factset_pull.py`, reading from the uploaded bytes instead of a path:
- **`_dates`**: verbatim.
- **`_weekly`:**
  - Read with `pd.read_excel(BytesIO, sheet_name=None)`; the source uses that same call.
  - Rename the tab-named first column to `"Date"`.
  - Keep `Date` + `HEADS`, then apply `_dates`, `dropna(subset=["Date"])` and numeric coercion.
  - Append the `LATEST_DATE`/`*_LATEST` row under the same condition as the source.
- **`estimates(tab, cy)`**: verbatim, including the newest-first `iloc[::-1]` and `reset_index(drop=True)`.
- **`holdings(tab)`:**
  - openpyxl `load_workbook(BytesIO, read_only=True, data_only=True)`.
  - Find the header row's `Tickers` column, case-insensitive and trimmed.
  - Take `(id, ticker)` from the column to its left and from `Tickers` itself.
  - Apply the same `id` filters as the source.

`HEADS = ["FWD_EPS", "FWD_PE", "EPS_CY1", "EPS_CY2", "UP_CY1", "DOWN_CY1", "UNCH_CY1", "UP_CY2", "DOWN_CY2", "UNCH_CY2"]`.

**Validation.** Each check raises `MacroInputError("factset", …)` with this exact text:
- Not a workbook: the existing `_not_xlsx` message.
- A `MARKETS` tab missing: the existing `_require_sheets` message (`FactSet CY pull (estimates and ETF holdings): missing sheet 'EWT-US'.`).
- In a tab, any of `HEADS` missing from row 1:
  `f"{slot.label}: sheet '{tab}' has no {_quoted(missing)} column in row 1."`
- In a tab, no `Tickers` column in row 1:
  `f"{slot.label}: sheet '{tab}' has no 'Tickers' column (ETF holdings)."`
- No weekly row with a date and a numeric `EPS_CY1`:
  `f"{slot.label}: sheet '{tab}' has no dated row with a numeric EPS_CY1. If the file was saved before the FactSet refresh finished, refresh it, wait until no cell shows #Calc, and save again."`
- No holding whose `Tickers` value maps through `yahoo_ticker`:
  `f"{slot.label}: sheet '{tab}' has no holding with a ticker that maps to a Yahoo symbol."`

**Output.** `ParsedSlot("factset", data_through, frames)`:
- `data_through` is the newest `Date` across all 11 tabs after the LATEST append, as a `date`.
- `frames` keys are `f"CY1|{tab}"` and `f"CY2|{tab}"` (from `estimates`) and `f"holdings|{tab}"` (from `holdings`), for every `MARKETS` tab.

**`parse_inputs`** builds:
- `MacroInputs.cy1 = {tab: frames[f"CY1|{tab}"]}`, and `cy2` likewise;
- `constituents = {key: frames[f"holdings|{tab}"] for key, (_label, tab) in MARKETS.items()}`.

### The macro formula guard

Before any other macro parsing, scan the workbook with openpyxl, `read_only=True, data_only=False`. **Any** cell whose value is a
`str` starting with `"="` raises:
`f"{slot.label}: this workbook still contains formulas, so it looks like the live Bloomberg sheet. Open it at the terminal, let it refresh, then save a values copy (copy each sheet, Paste Special > Values) and upload that."`

Scan every sheet; there is no cell cap. The files are about 250 KB. The rest of `_parse_macro` is unchanged.

### PMI `data_through`

For each sheet, it is the newest `Date` on a row where **at least one** of the country columns the slot validates holds a number
(`pd.to_numeric(errors="coerce").notna()`). Take the later of the two sheets, as today. The validation is otherwise unchanged.

### `macro_equity.py`

- **`load_estimates`:**
  - `Date` now arrives as datetimes. Replace `pd.to_datetime(df["Date"], format="%d %b '%y", errors="coerce")` with `pd.to_datetime(df["Date"], errors="coerce")`.
  - Everything after it is unchanged. It is the same as his `scorecard.load_estimates:76-86`.
- **`load_constituents`:** `return sorted({t for t in map(yahoo_ticker, inputs.constituents[key]["ticker"]) if t})`. This is his `:107-110`.
- **Docstring "Data:" paragraph:** describe the one FactSet pull, with one tab per ETF (e.g. `'EWC-US'`) carrying both the estimates and the holdings.

### Removals in `macro_inputs.py`

Delete, because nothing uses them after this change:
- `_parse_cy`, `_parse_constituents`, `_wrong_market`;
- `_EXPECTED_CODES`, `_MIN_EXPECTED_SHARE`, `_EZ_MIN_CODES`, `_EZ_MIN_CODE_SHARE`, `_CODED_TICKER`;
- `_CY_COLUMNS`, `_CY_REQUIRED`, `_CY_DATE_FORMAT`, `_CY_TAB_ORDER`, `_CY_FORMATS`;
- `_cy_template`, `_cons_template`.

Also delete the `Counter`/`re` imports **if** they become unused. **`grep` before deleting anything.** If something outside `macro_inputs.py`
imports one of these, stop and report `BLOCKED`.

### Template for `factset`

`template_workbook("factset")` returns an `.xlsx` with values only, no formulas. It has 11 sheets, in `MARKETS` order, each named after its tab. Each sheet:
- **Row 1 headers:** `[tab, *HEADS, "Cos", "Tickers", "LATEST_DATE", *[h + "_LATEST" for h in HEADS]]`.
- **Weekly rows:**
  - oldest first, every Friday from `2016-01-01` through `TEMPLATE_END`, so the same span as today's `_cy_template`;
  - column A real `datetime`s;
  - synthetic values drawn from `_rng("factset")`, with positive EPS and P/E and integer up/down/unch counts.
  - Generate them however you like, but **the template must build a full snapshot** (criterion 9).
- **Holdings:** `_TEMPLATE_ROWS` rows in the `Cos`/`Tickers` columns starting at row 2. `Cos` holds synthetic ids, and `Tickers` holds synthetic codes using
  `_TEMPLATE_CODES` for that market (e.g. `"ABC1-US"`).
- **The `LATEST_*` block:** one row (row 2), dated `TEMPLATE_END + 3 days`, with values.

The macro and PMI templates are unchanged.

## Out of scope

- Frontend. The Data dialog is contract 0218, including its "15 files" copy and `SLOT_COUNT`.
- Any database migration, or deleting rows.
- Price downloading, `macro_prices.py`, and the `.KQ`/`.TWO` retry.
- Accepting a separate `FactSet_CY_Pull_values.xlsx`. One slot takes whichever pull file is uploaded.
- Scoring formulas (that was contract 0216), Sectors & Themes, and `build_macro_scorecard.py`.

## Acceptance criteria

All of these are tests in `test_macro_inputs.py` unless stated.

1. `[s.id for s in SLOTS] == ["factset", "macro", "pmis"]`.
2. `parse_slot("factset", template_workbook("factset"))`:
   - succeeds;
   - its `data_through` is `TEMPLATE_END + timedelta(days=3)`;
   - it has 33 frame keys;
   - `frames["CY1|SPY-US"].columns.tolist() == ["Date", "EPS", "PE (x)", "Num of Cos Up", "Num of Cos Down", "Num of Cos Unch"]`;
   - the frame's first `Date` is newer than its last (newest first).
3. **PE is rebuilt from the forward figures.** For one template row, `PE (x)` equals `FWD_EPS * FWD_PE / EPS_CY1` exactly. Read the three values back with openpyxl in the test.
4. Each rejection gives its exact message:
   - **A tab removed:** load the template with openpyxl, `del wb["EWT-US"]`, and save to bytes. The error is `"FactSet CY pull (estimates and ETF holdings): missing sheet 'EWT-US'."`
   - **The `Tickers` header blanked on `SPY-US`:** the 'Tickers' message for `SPY-US`.
   - **Every `EPS_CY1` cell on `EWC-US` blanked, LATEST included:** the #Calc message for `EWC-US`.
5. **Macro guard.** The macro template with one cell set to the string `"=BDH(\"X\",\"PX_LAST\")"` raises the formula message, exactly.
   The unmodified macro template still parses.
6. **PMI `data_through`.** In the PMI template, append rows dated through `2027-12-01` with blank country cells.
   `data_through` must be unchanged from the unmodified template's.
7. `load_constituents` on the template inputs returns a non-empty sorted list, and every entry is a Yahoo symbol.
8. `grep -c "_parse_cy\|_parse_constituents\|_EXPECTED_CODES\|_cy_template\|_cons_template\|-USA" app/macro_inputs.py app/macro_equity.py`
   prints `0` for each file.
9. **The build still runs on templates.** The existing build-from-templates test or tests in `test_macro_build.py` and `test_api_macro_data.py` pass with 3 slots, unchanged in
   what they assert about the snapshot.
10. `grep -rn "15 input slots\|all 15" app/` prints nothing.
11. `DATABASE_URL="" .venv/bin/pytest -q` passes.
12. **Test edits allowed.** You may delete or rewrite existing tests **only** where they exercise:
    - the removed CY or constituents parsers;
    - the wrong-market guard;
    - the removed templates;
    - a slot count or slot ids of 15, `cy1`, `cy2` or `cons_*`.

    **Two files are known to need this.** `tests/test_macro_store.py:32` and `tests/test_api_macro_data.py:19` use
    `SLOT = "cons_spx"` as their small test workbook. Switch both to `"pmis"`, which is also small and fast to parse. Then adjust **only**
    the assertions that follow from the slot's nature:
    - `"SPXCONS.xlsx"` filenames become `"PMIs.xlsx"`;
    - `data_through is None` becomes the PMI template's actual date;
    - `test_macro_store._variant` may write to a different cell, if needed, so that each variant stays a valid PMI workbook
      with different bytes. It must never write a string starting with `=`.

    List every deleted or changed test in your report, each with a one-line reason. **Any other change to an existing assertion means you stop and report `BLOCKED`.**

**Planner-run (do not attempt):**

13. The planner parses his real `FactSet_CY_Pull.xlsx` through `parse_slot("factset", …)` and compares every frame with his
    `factset_pull.estimates()`/`holdings()` output. They must be `DataFrame.equals`-identical. He also runs the full port check against the 0216 snapshot.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `backend/`. `DATABASE_URL=""` is mandatory:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_macro_inputs.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -c "_parse_cy\|_parse_constituents\|_EXPECTED_CODES\|_cy_template\|_cons_template\|-USA" app/macro_inputs.py app/macro_equity.py
grep -rn "15 input slots\|all 15" app/
DATABASE_URL="" .venv/bin/python -c "from app.macro_inputs import SLOTS; print([s.id for s in SLOTS])"
```

## Human verification — does Gunnar need to run anything?

**Not until 0218 ships the dialog.** After both are deployed, upload the three real files:
- `1_terminal/FactSet_CY_Pull.xlsx`;
- `1_terminal/saved pulls/Bloomberg_Macro_Data_Live_2026-11-30.xlsx`;
- `1_terminal/PMIs.xlsx`.

The page should rebuild to his 30 Nov scorecard. **Also try uploading `1_terminal/Bloomberg_Macro_Data_Live.xlsx`, the live one:** it must be refused with the "still contains formulas" message.

## Open questions

None. If one arises, report `BLOCKED`.
