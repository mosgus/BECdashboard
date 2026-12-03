# Contract 0225 — Sectors & Themes: read the archive and weekly pulls from bytes

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`backend/app/sector_inputs.py` reads the coworker's Sectors & Themes workbooks from bytes:
- the five one-time archive workbooks;
- any number of weekly refresh pulls.

It produces the same frames his loaders produce from his folders. This is phase 1 of the port. It contains no model logic, storage or routes.

## Why

`REBUILD.md`, "Macro: Sectors & Themes (decided 2026-12-02)". The coworker's model (`bbg_groups.py`, `bi_rotation.py`) is being ported
the same way the Countries scorecard was: in phases, each held to exact equality with his own output. The planner reproduced his outputs
**exactly** from his real files on his pinned pandas 2.2.3. On our pandas 3 his code crashes, and with a one-line fix it gives silently
wrong numbers. So this port must reproduce his pandas-2 results, not his code's behaviour on pandas 3.

His loaders find files by folder glob and date two snapshots by **file modification time**, neither of which survives an upload:
- **Pulls** are dated by their own `Settings!B3`, which his code already uses, so ordering by it is exact. The planner checked that it
  equals the date in all three real filenames.
- **The archive's two "today" snapshots** (the membership tabs in the main workbook, and the Trend tabs in the BI workbook) are dated by
  those files' mtimes. Both are 2026-11-11, and the archive is never re-pulled, so this becomes the constant `ARCHIVE_DATE`.

Splitting the work into **per-file parsing** (`parse_pull`, `parse_archive`) and **merging** (`load_hist`, `load_members`) is deliberate.
It may become necessary to parse each upload once, at upload time, because of Render's memory limit. That question is still open with
Gunnar. This split serves either answer, so keep the two layers separate.

## Files

Create:
- `backend/app/sector_inputs.py`: the readers, the per-file parsers and the two merges (Interface).
- `backend/tests/sector_fixtures.py`: builders that write small synthetic workbooks, as bytes, in his exact tab layouts. The real files
  are licensed and are never committed.
- `backend/tests/test_sector_inputs.py`.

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

## Reference: what you are porting

All of it lives in `reference files/new integration/Market Scorecards 2/code/breadth/`. Read these functions before writing anything.
Each one becomes a private reader in `sector_inputs.py` with **identical behaviour**: same rows, same order, same skipping rules.

| His function | File | What it reads |
|---|---|---|
| `_hist_tab(ws, year)` | `bbg_groups.py` | A Hist tab. Row 3 holds IDs and row 4 holds headers; a `DATES` column starts each block; data from row 5. Output columns: `date, eps, id, fpr`. |
| `_members_tab(ws, today)` | `bbg_groups.py` | A Members tab, in 3-column blocks. Row 2 = group, row 3 = date or `"today"`, IDs from row 5. Skips groups in `DROP` and applies `ALIASES`. |
| `update_date(wb)` | `bbg_groups.py` | `Settings!B3` |
| `load_hist()` | `bbg_groups.py` | the merge order and de-duplication, described below |
| `load_members()` | `bbg_groups.py` | the merge, described below |
| `_bdh_tab(ws, field=None)` | `bi_rotation.py` | A BDH tab, in 3-column blocks. Row 2 = ticker and field, data from row 3. Returns a sorted date × ticker frame. |
| `_trend_blocks(ws, today, n_items)` | `bi_rotation.py` | A Trend tab, in 30-column blocks. Row 2 = date or `"today"`, company rows from row 6. |
| the `IDs` / `Currency` comprehensions | `bi_rotation.py` `trend_inputs`, `_fx` | the REIT ID set and the currency map |

Copy `HOME`, `ALIASES`, `YEARS` and `DROP` from `bbg_groups.py` verbatim.

## Interface

```python
ARCHIVE_FILES: dict[str, str] = {            # archive key -> his filename (for messages and the later upload contract)
    "main": "Sector_Basket_Bloomberg_values.xlsx",
    "topup": "Sector_Basket_Topup_values.xlsx",
    "bi": "Sector_Basket_BI_values.xlsx",
    "adr_fx": "Sector_Basket_ADR_FX_values.xlsx",
    "value": "Sector_Value_Pull_values.xlsx",
}
ARCHIVE_DATE = pd.Timestamp("2026-11-11")   # his main and BI archive files' mtime: dates their "today" snapshots
BDH_TABS = ("Fwd PE (BDH)", "Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)", "FX")
VALUE_TABS = ("Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)")
TOTAL_RETURN_FIELD = "TOT_RETURN_INDEX_GROSS_DVDS"
TREND_ITEMS_PULL, TREND_ITEMS_ARCHIVE = 14, 12


class SectorInputError(ValueError):
    """A workbook the Sectors & Themes model cannot read. str(exc) is for the person who uploaded it."""


@dataclass(frozen=True)
class ParsedPull:
    pulled: pd.Timestamp                    # Settings!B3
    starts: pd.Timestamp | None             # Settings!B4, None when it is not a date (used later by the gap check)
    hist: pd.DataFrame                      # every sheet titled "Hist ..." whose B1 is numeric, year = int(B1), in workbook order
    members: pd.DataFrame                   # "Members today", dated `pulled`
    bdh: dict[str, pd.DataFrame]            # each BDH_TABS name present in the file -> its _bdh_tab frame
    total_return: pd.DataFrame              # "Total Return" read with field=TOTAL_RETURN_FIELD
    trend: list[tuple[pd.Timestamp, str, tuple]]   # "Trend today", TREND_ITEMS_PULL items, dated `pulled`


@dataclass(frozen=True)
class ParsedArchive:
    hist: pd.DataFrame          # concat, in this order: bi "Hist 2025" (year 2025); main "Hist {y}" for y in YEARS;
                                #   topup "Hist {y}" for y in YEARS; adr_fx "Hist {y}" for y in YEARS
    members: pd.DataFrame       # main "Members SPX+Sectors" then "Members Baskets", "today" = ARCHIVE_DATE
    fwd_pe: pd.DataFrame        # main "Fwd PE (BDH)"
    total_return: pd.DataFrame  # bi "Total Return", field=TOTAL_RETURN_FIELD
    reit_ids: frozenset[str]    # bi "IDs" rows from row 2: column C where str(column D) starts "6010"
    trend: list[tuple[pd.Timestamp, str, tuple]]   # bi sheets titled "Trend 20...", workbook order, TREND_ITEMS_ARCHIVE items,
                                #   "today" = ARCHIVE_DATE
    currency: dict[str, str]    # adr_fx "Currency" rows from row 3: column C (ends "Equity") -> column D
    fx: pd.DataFrame            # adr_fx "FX"
    value: dict[str, pd.DataFrame]  # value-file VALUE_TABS present -> _bdh_tab frame


def parse_pull(content: bytes) -> ParsedPull: ...
def parse_archive(files: Mapping[str, bytes]) -> ParsedArchive: ...   # keys must be exactly ARCHIVE_FILES' keys
def order_pulls(pulls: Iterable[ParsedPull]) -> list[ParsedPull]: ...  # newest `pulled` first
def load_hist(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
def load_members(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame: ...
```

### Rules

- **Read workbooks with** `load_workbook(BytesIO(content), read_only=True, data_only=True)`, as his code does, and close each one.
  Nothing in this module touches the filesystem.
- **Missing tabs in a pull are normal; skip them.** The real 2026-11-18 pull has no `EBITDA (BDH)`, `Sales (BDH)`, `PB (BDH)` or `Hist Y-1`
  tab. Later pulls have them, and his loaders skip what is absent (`if name in wb.sheetnames`). `bdh` simply lacks those keys.
  A pull with no `Settings` sheet, or a `B3` that is not a date, raises `SectorInputError`.
- **`parse_archive`** raises `SectorInputError` naming the missing filename when a key is absent, and `ValueError` for an unknown key.
- **`order_pulls`** sorts newest `pulled` first. That is his `update_files()` order, because his filenames carry the pull date. Two pulls with
  the same `pulled` raise `SectorInputError("Two pulls for <dd Mon yyyy>. Delete one.")`, mirroring his `run_all` refusal.
- **`load_hist`** equals his `load_hist()`. It concatenates each pull's `hist` (from `order_pulls`, newest first), then `archive.hist`, then:
  - renames IDs with the reversed `HOME` map (home listing → US ID);
  - applies `pd.to_datetime` to `date`;
  - runs `drop_duplicates(["id", "fpr", "date"])`, keeping the first occurrence, so the newest file wins.
  
  **Order is the specification.** The rename happens before de-duplication, exactly as his code does it.
- **`load_members`** equals his `load_members()`: `archive.members` followed by each pull's `members` (newest first), then `drop_duplicates()`.
- **pandas 3 parity, which is the point of this contract.** His `pd.concat(parts)` includes empty parts. pandas 2 (his) ignores them when
  choosing column dtypes; pandas 3 does not. That is where his code first breaks on ours. **Drop empty parts before every concat**, and
  return an empty frame with the right columns when all parts are empty. Output dtypes: `hist.date` and `members.asof` datetime64 (whatever unit pandas 3 picks), `eps` float64,
  `fpr` int64. His own `fpr` comes out `object`. The planner's comparison is on values, so int64 is
  correct and intended here.

## Tests (`backend/tests/test_sector_inputs.py`)

The fixtures must be **literal values** written into workbooks by `sector_fixtures.py`, so a test can state its expected frame literally.
Do not describe data in prose; write it out. Required cases:

1. **Hist tab.** Two blocks, a `DATES` column with 2 IDs and then a `DATES` column with 1 ID. Include a header column whose ID does not end
   in " Equity" (ignored), a row whose date cell is text (skipped) and a non-numeric EPS cell (skipped). Assert the exact long frame.
2. **Pull Hist sheets.** A sheet titled `Hist Y` with `B1 = 2026`, read as `fpr` 2026. A sheet titled `Hist Junk` with `B1 = "x"` is skipped.
3. **Members.** Two groups in 3-column blocks:
   - one dated `"today"`, which takes the pull date;
   - one group in `DROP`, which is skipped;
   - one ID in `ALIASES`, which comes out mapped.
4. **BDH.** Two ticker blocks, read with no field filter. Then `Total Return` with one block whose field is not `TOT_RETURN_INDEX_GROSS_DVDS`;
   that block is excluded. Text values are skipped, and the index comes out sorted.
5. **Trend.** Two 30-column blocks, one dated `"today"`. Company rows start at row 6, only IDs ending "Equity" are kept, and each item tuple
   has exactly `n_items` entries.
6. **A pull without the optional tabs** (no `EBITDA (BDH)`, `Sales (BDH)`, `PB (BDH)` or `Hist Y-1`) parses, and `bdh` lacks those keys.
7. **Precedence.** The same `(id, fpr, date)` carries 1.0 in the newer pull, 2.0 in the older pull and 3.0 in the archive, and `load_hist`
   keeps 1.0. Then a home-listing ID (e.g. `"2330 TT Equity"`) in an older file and its US ID (`"TSM UN Equity"`) in a newer file, with the
   same key, de-duplicate to the newer row under `"TSM UN Equity"`.
8. **`order_pulls`.** Three pulls given out of order come back newest first. Two pulls with the same date raise `SectorInputError`.
9. **`load_members`.** The archive snapshot is dated `ARCHIVE_DATE`, plus one snapshot per pull dated `pulled`, with duplicates dropped.
10. **Empty parts.** A pull with a `Hist Y` sheet that has no data rows leaves `load_hist`'s dtypes unchanged: `fpr` int64, `eps` float64.
11. **`parse_archive`** with the `"value"` key missing raises `SectorInputError`, and its message contains `Sector_Value_Pull_values.xlsx`.

## Out of scope

- **No model logic:** no `weekly_eps` or revisions; no total-return chain-linking, FX merge, `trend_inputs` or `value_inputs`. Those arrive in
  contracts 2 and 3. This contract only parses the raw content those functions need.
- **No upload validation:** formula refusal, required-tab checks and the gap check come with the storage contract.
- No database, routes, snapshot or frontend.
- Do not import anything from `reference files/`, and do not vendor his files.
- No new dependencies. `openpyxl` and `pandas` are already in the backend.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_inputs.py -q` passes all 11 cases (from `backend/`).
2. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1158, and this adds at least 11.
3. `grep -nE "stat\(|glob|Path\(|open\(" app/sector_inputs.py` prints nothing: no filesystem access.
4. `grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|paths)" app/sector_inputs.py tests/test_sector_inputs.py tests/sector_fixtures.py` prints nothing: none of his modules are imported. Citing his files in a comment or docstring is fine.
5. **Planner-run (exact).** On his real archive and all three real pulls:
   - `load_hist` and `load_members` equal his `bbg_groups.load_hist()` / `load_members()` from the pandas 2.2.3 reference run, with the
     same rows in the same order and values equal (string vs object, and `fpr`'s object vs int64, are ignored);
   - every `bdh` frame, `total_return`, `fx`, `fwd_pe`, the `value` frames, `trend`, `currency` and `reit_ids` equal his readers' output.
   
   The planner also records parse time and peak memory for Render.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.
>
> **`DATABASE_URL=""` is the only ambient value that works.** Setting it to a real throwaway URL raises at import (the
> config conflict guard). If you need a real database for a probe, use the pytest fixtures.

From `backend/`. For the full suite, the summary line plus any failures are enough:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_inputs.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -nE "stat\(|glob|Path\(|open\(" app/sector_inputs.py
grep -nE "^\s*(from|import) .*(bbg_groups|bi_rotation|paths)" app/sector_inputs.py tests/test_sector_inputs.py tests/sector_fixtures.py
```

State which files you created. If you could not reproduce one of his readers exactly (an ambiguous skip rule, say), list it under "Uncertain"
rather than guessing silently.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** This contract has no visible surface. The planner runs the exact comparison against the real files during the audit.

## Open questions

None for this contract. If the real-file behaviour of one of his readers can't be determined from his code, report `BLOCKED`.
