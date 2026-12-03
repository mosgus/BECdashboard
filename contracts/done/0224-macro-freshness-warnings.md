> ## ⚠ REWORK 1 — 2026-12-02 — re-read this file before executing
>
> **The implementation is accepted, and so is the render check. Only the tests are reworked.** See `0224-macro-freshness-warnings.report.md`.
> Do **not** change any line of logic in `macroWarnings.ts`, `MacroWarnings.tsx`, `MacroPage.tsx`, `client.ts` or `macro_snapshot.py`.
>
> Do exactly this:
>
> 1. **`backend/tests/test_macro_snapshot.py`:** delete `test_snapshot_coverage_matches_price_breadth` and `test_snapshot_coverage_without_prices`,
>    and append the two tests from §2 below **verbatim**: same names, same assertions, every line. The planner has run §2's first test
>    against the current code, and it passes.
> 2. **`frontend/src/lib/macroWarnings.test.ts`, case 6** ("reports missing live slot"): replace `toContain(...)` with `toEqual` on the
>    whole array, exactly these four strings in this order:
>    - `The FactSet pull is 15 days old (data through 01/12/26). Pull a fresh copy at the terminal and upload it from Data.`
>    - `The Bloomberg macro file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.`
>    - `No PMI file is live. Upload one from Data.`
>    - `Constituent prices were last downloaded 15 days ago (01/12/26). Download fresh prices from Data.`
> 3. **Same file, case 10** ("suppresses coverage when there are no prices"): pass the case-8 coverage list (all five entries) instead of the one-entry list.
>    The expected result is unchanged.
> 4. **Format, with this command only, run from `frontend/`.** The planner staged prettier at `/tmp/prettier3-0224` and scratch-tested it on both files:
>    `node /tmp/prettier3-0224/bin/prettier.cjs --print-width 120 --single-quote --no-semi --write src/lib/macroWarnings.test.ts src/lib/macroWarnings.ts`
>    Do not reformat by hand, and do not run it on any other file. If the command fails (for example, the path is missing), report `BLOCKED`
>    and do not reformat by hand.
>
> **Rework 1 acceptance criteria (in addition to the original 1–8, which must still pass):**
> - R1. `grep -n "def test_coverage_lists_every_market\|def test_coverage_without_prices" backend/tests/test_macro_snapshot.py` prints exactly 2 lines,
>   and `grep -c "def test_snapshot_coverage" backend/tests/test_macro_snapshot.py` prints `0`.
> - R2. `grep -c 'constituents" in tips' backend/tests/test_macro_snapshot.py` prints `1`.
> - R3. `grep -c "toContain" frontend/src/lib/macroWarnings.test.ts` prints `0`.
> - R4. `awk 'length > 200' frontend/src/lib/macroWarnings.test.ts frontend/src/lib/macroWarnings.ts` prints nothing. Some message strings
>   stay ~180 characters after formatting, because a string literal cannot be wrapped. That is expected; the limit is 200 for that reason.
> - R5. `npx vitest run src/lib/macroWarnings.test.ts` still passes 13 tests, and `DATABASE_URL="" .venv/bin/pytest tests/test_macro_snapshot.py -q` still passes 22.
>
> Report the output of R1–R5 and the original verification block, and state which files you edited.

> ## ⚠ REVISED 2026-12-02 — re-read this file before executing
>
> A first run reported `BLOCKED`, claiming `test_snapshot_has_both_groups` requires the snapshot's top-level keys to be exactly
> `["groups"]`. **That is a misreading. The contract is unchanged and was not wrong.** Line 37 of `backend/tests/test_macro_snapshot.py` is
> `[sorted(g) for g in snapshot["groups"]]`: it checks the keys of **each group**, not of the snapshot. A top-level `"coverage"` key leaves
> it untouched. The planner proved this by running that exact assertion against a template snapshot with `coverage` added: it passes.
> No test in `backend/tests/` asserts the snapshot's top-level keys.
>
> **Do not:** edit that test, nest `coverage` inside each group (that **would** break line 37), or move the data anywhere other than §1 says.
> Implement the contract exactly as written.

# Contract 0224 — Macro: data-freshness warnings on the page

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

When the Macro page's data is out of date or incomplete, the page shows a short list of warnings under its header. Today you
only find this out by opening the Data dialog. Each warning says what is wrong and what to do about it.

## Why

The coworker's `run_all.py` ends every run with a warnings list (see `reference files/new integration/Market Scorecards 2/code/run_all.py`,
`age_check` and `check_results`):
- a pull older than 14 days;
- a market where fewer than 95% of constituents are priced.

Our port dropped both. Gunnar approved the rules on 2026-12-02; the planner then adjusted them against the real files, as follows.

**Which date each rule uses is deliberate. Do not "simplify" it to one date for every file.** The coworker dates a pull by the date in
its filename, which is when it was pulled. Our closest equivalents:
- **FactSet pull:** its `data_through` is the pull date in practice (the real file's is 2026-12-01), so age it by `data_through`.
- **Bloomberg macro file and PMI file:** their `data_through` lags by design. The real files pulled on 2026-12-01 read
  `2026-10-31` and `2026-10-01`, because those series are monthly and published late. Ageing them by `data_through` would warn on
  a file pulled this morning. Age them by `uploaded_at` instead. Readings that are genuinely old are already flagged per cell in
  the economic grid (the `*` and "STALE" tooltip, from `macro_econ.STALE_MONTHS`). This contract does not repeat that.
- **Prices:** `prices.newest_fetched_at`.
- **Coverage:** the coworker's own figure, `n_used / n_total` from `macro_equity.price_breadth`. Until now it existed only inside the
  Price Breadth tooltip text, so this contract adds it to the snapshot as data.

## Files

Modify:
- `backend/app/macro_snapshot.py`: `build_snapshot` adds a top-level `"coverage"` list (Interface §1).
- `backend/tests/test_macro_snapshot.py`: add the two tests in Interface §2. Do not edit any existing test.
- `frontend/src/api/client.ts`: add `MacroCoverage` and the optional `coverage` field on `MacroScorecardResponse` (Interface §3).
- `frontend/src/pages/MacroPage.tsx`: fetch `GET /macro/data`, compute the warnings, render `MacroWarnings` (Interface §6).

Create:
- `frontend/src/lib/macroWarnings.ts`: the pure rules (Interface §4).
- `frontend/src/lib/macroWarnings.test.ts`: the tests in Interface §5.
- `frontend/src/components/MacroWarnings.tsx`: the banner (Interface §6).

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

`contracts/tools/macro_port_check.py` already ignores the new key. The planner made that change. Do not touch it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 Backend: `build_snapshot` gains `coverage`

In `backend/app/macro_snapshot.py`, `build_snapshot` builds this list right after `metrics = build_metrics(...)`:

```python
    coverage = [{"key": key, "label": MARKETS[key][0], "n_used": detail[key]["Price Breadth"]["n_used"],
                 "n_total": detail[key]["Price Breadth"]["n_total"]}
                for _, detail, _ in metrics.values() for key in detail]
```

Its return becomes `return {"groups": groups, "coverage": coverage}`. Change nothing else in the file. `MARKETS` is already imported.

The order is `GROUPS` order: `US, CA, UK, EZ, DE, FR, JP, CN, BR, KR, TW`.

Snapshots already stored in production lack the key until the next rebuild, and so does the bundled `backend/hard_data/macro_scorecard.json`.
That is expected. The frontend treats the field as optional.

### §2 Backend tests (append to `backend/tests/test_macro_snapshot.py`)

```python
def test_coverage_lists_every_market(snapshot):
    coverage = snapshot["coverage"]
    assert [c["key"] for c in coverage] == ["US", "CA", "UK", "EZ", "DE", "FR", "JP", "CN", "BR", "KR", "TW"]
    tips = " ".join(row["cells"][3]["tip"] for group in snapshot["groups"] for row in group["equity"]["rows"])
    for c in coverage:
        assert sorted(c) == ["key", "label", "n_total", "n_used"]
        assert c["label"] == MARKETS[c["key"]][0]
        assert isinstance(c["n_used"], int) and isinstance(c["n_total"], int)
        assert 0 < c["n_used"] <= c["n_total"]
        assert f"{c['n_used']}/{c['n_total']} constituents" in tips


def test_coverage_without_prices(inputs):
    result = build_snapshot(inputs, EMPTY_PRICES, TODAY)

    assert len(result["coverage"]) == 11
    assert all(c["n_used"] == 0 and c["n_total"] > 0 for c in result["coverage"])
```

### §3 Frontend types (`frontend/src/api/client.ts`)

Add, directly above `MacroScorecardResponse`:

```ts
export interface MacroCoverage {
  key: string
  label: string
  n_used: number
  n_total: number
}
```

Add the field to `MacroScorecardResponse` after `groups`:

```ts
  // Absent from the bundled snapshot file and from snapshots built before contract 0224.
  coverage?: MacroCoverage[]
```

### §4 `frontend/src/lib/macroWarnings.ts`

```ts
import type { MacroCoverage, MacroDataStatus } from '../api/client'
import { formatDateTime, formatShortDate } from './macroData'

export const STALE_DAYS = 14 // the coworker's OLD_DAYS: warn when older than this
export const MIN_COVERAGE = 0.95 // the coworker's breadth-coverage floor

const NAME: Record<string, string> = { factset: 'FactSet pull', macro: 'Bloomberg macro file', pmis: 'PMI file' }

/** The calendar date of `iso` in `timeZone` (default the browser's), as YYYY-MM-DD. */
export function localDate(iso: string, timeZone?: string): string

/** Whole days from `from` to `to`, both YYYY-MM-DD. Computed with Date.UTC, so DST cannot shift it. */
export function daysBetween(from: string, to: string): number

/** Warnings for the Macro page, in display order. An empty list means nothing to warn about. */
export function macroWarnings(
  status: MacroDataStatus,
  coverage: MacroCoverage[] | undefined,
  now: Date,
  timeZone?: string,
): string[]
```

- `localDate`: `new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(iso))`.
- A private `plainDate(ymd: string): string` turns `2026-12-01` into `01/12/26` by splitting the string, the same way `dataThroughText` does.
  Do not build a `Date` from a plain date, because that shifts it by time zone. Do not modify `macroData.ts`.
- `today = localDate(now.toISOString(), timeZone)`. "Older than 14 days" means `days > STALE_DAYS`, exactly as the coworker's `days > OLD_DAYS`.
- `name = NAME[slot.id] ?? slot.label`.

The rules run in this order, and the list keeps that order:

| # | Condition | Exact message |
|---|---|---|
| 0 | `status.serving === 'snapshot_file'`. Return **only** this message, and skip every rule below. | `The page shows the bundled 2 Dec snapshot, not your uploads. Open Data to see why.` |
| 1 | `status.last_build?.status === 'failure'` | `` `The last rebuild failed (${formatDateTime(last_build.started_at, timeZone)}), so the page still shows the previous data. Open Data for the error.` `` |
| 2 | For each slot, in `status.slots` order, with `live = slot.versions.find((v) => v.live)`: | |
| 2a | `live` is undefined. Then skip 2b and 2c for this slot. | `` `No ${name} is live. Upload one from Data.` `` |
| 2b | `slot.id === 'factset'`, `live.data_through !== null`, and `daysBetween(live.data_through, today) > STALE_DAYS` | `` `The ${name} is ${days} days old (data through ${plainDate(live.data_through)}). Pull a fresh copy at the terminal and upload it from Data.` `` |
| 2c | `slot.id !== 'factset'` and `daysBetween(localDate(live.uploaded_at, timeZone), today) > STALE_DAYS` | `` `The ${name} was uploaded ${days} days ago (${formatShortDate(live.uploaded_at, timeZone)}). Pull a fresh copy at the terminal and upload it from Data.` `` |
| 3a | `status.prices.newest_fetched_at === null`. When this fires, skip rule 4, because coverage would then be 0 everywhere and say the same thing. | `No constituent prices are stored, so Price Breadth shows n/a. Download prices from Data.` |
| 3b | otherwise, `daysBetween(localDate(newest_fetched_at, timeZone), today) > STALE_DAYS` | `` `Constituent prices were last downloaded ${days} days ago (${formatShortDate(newest_fetched_at, timeZone)}). Download fresh prices from Data.` `` |
| 4 | `coverage !== undefined`, and `low = coverage.filter((c) => c.n_total > 0 && c.n_used / c.n_total < MIN_COVERAGE)` is non-empty | `` `Price Breadth is less reliable where under 95% of stocks are priced: ${low.map((c) => `${c.label} ${c.n_used}/${c.n_total}`).join(', ')}. Download prices again from Data.` `` |

### §5 `frontend/src/lib/macroWarnings.test.ts`

Write the fixtures as literal values, as below. Build `MacroDataStatus` with a local `status(overrides)` helper copied from
`macroData.test.ts`, with its defaults changed to `prices: { tickers: 1796, newest_fetched_at: '2026-12-01T16:00:00Z' }`. Every
call passes `timeZone` explicitly.

```ts
function slot(id: string, label: string, dataThrough: string | null, uploadedAt: string, live = true): MacroSlot // every other MacroSlot/MacroVersion field filled with any valid value
const FRESH_SLOTS = [
  slot('factset', 'FactSet CY pull (estimates and ETF holdings)', '2026-12-01', '2026-12-01T15:00:00Z'),
  slot('macro', 'Bloomberg macro series', '2026-10-31', '2026-12-01T15:00:00Z'),
  slot('pmis', 'S&P Global PMIs', '2026-10-01', '2026-12-01T15:00:00Z'),
]
const OK_COVERAGE: MacroCoverage[] = [
  { key: 'US', label: 'U.S.', n_used: 489, n_total: 503 },
  { key: 'CA', label: 'Canada', n_used: 77, n_total: 81 },
]
```

Required cases. Each asserts the **whole returned array** with `toEqual`:

1. **Fresh data, and lagging data dates do not warn.** `FRESH_SLOTS`, `OK_COVERAGE`, now `2026-12-10T12:00:00Z`, `'UTC'` → `[]`.
   This is the case that proves the macro and PMI files are aged by upload, not by their October `data_through`.
2. **Exactly 14 days is not stale.** Same, now `2026-12-15T12:00:00Z` → `[]`.
3. **15 days is stale.** Same, now `2026-12-16T12:00:00Z` → exactly these four strings, in this order:
   - `The FactSet pull is 15 days old (data through 01/12/26). Pull a fresh copy at the terminal and upload it from Data.`
   - `The Bloomberg macro file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.`
   - `The PMI file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.`
   - `Constituent prices were last downloaded 15 days ago (01/12/26). Download fresh prices from Data.`
4. **Bundled snapshot wins alone.** Overrides `{ serving: 'snapshot_file', slots_filled: 1 }`, with `FRESH_SLOTS`, `OK_COVERAGE` and now
   `2026-12-16T12:00:00Z` (which would otherwise give 4 warnings) → `['The page shows the bundled 2 Dec snapshot, not your uploads. Open Data to see why.']`.
5. **Failed rebuild comes first.** `last_build: { status: 'failure', started_at: '2026-12-09T14:05:00Z', finished_at: '2026-12-09T14:06:00Z', result: null, error: 'boom' }`,
   now `2026-12-10T12:00:00Z`, `'UTC'` → `['The last rebuild failed (09/12/26 14:05), so the page still shows the previous data. Open Data for the error.']`.
6. **No live version.** The `pmis` slot built with `live = false`, now `2026-12-16T12:00:00Z` → the FactSet and macro messages from case 3, then
   `No PMI file is live. Upload one from Data.`, then the prices message. There is **no** "PMI file was uploaded" message.
7. **FactSet with no data date.** The factset slot with `dataThrough: null`, now `2026-12-10T12:00:00Z` → `[]`.
8. **Coverage.** Now `2026-12-10T12:00:00Z`, with coverage
   `[{key:'CA',label:'Canada',n_used:76,n_total:81}, {key:'US',label:'U.S.',n_used:489,n_total:503}, {key:'JP',label:'Japan',n_used:95,n_total:100}, {key:'UK',label:'U.K.',n_used:60,n_total:65}, {key:'XX',label:'Nowhere',n_used:0,n_total:0}]`
   → `['Price Breadth is less reliable where under 95% of stocks are priced: Canada 76/81, U.K. 60/65. Download prices again from Data.']`.
   Japan at exactly 95% is not listed, and `n_total: 0` is skipped.
9. **No coverage field.** `coverage` `undefined`, now `2026-12-10T12:00:00Z` → `[]`.
10. **No prices at all.** `prices: { tickers: 0, newest_fetched_at: null }`, coverage = the case 8 list, now `2026-12-10T12:00:00Z` →
    `['No constituent prices are stored, so Price Breadth shows n/a. Download prices from Data.']`. The coverage message is suppressed.
11. **Time zone decides the calendar day.** One slot only: `slot('macro', 'Bloomberg macro series', '2026-10-31', '2026-12-01T03:00:00Z')`, with `prices.newest_fetched_at`
    `'2026-12-14T16:00:00Z'` and coverage `undefined`, now `2026-12-15T12:00:00Z`:
    - `'UTC'` → `[]` (1 Dec to 15 Dec is 14 days);
    - `'America/New_York'` → `['The Bloomberg macro file was uploaded 15 days ago (30/11/26). Pull a fresh copy at the terminal and upload it from Data.']`
      (03:00 UTC is 30 Nov in New York).
12. **`daysBetween`:** `('2026-11-01', '2026-12-01') === 30`, `('2026-03-07', '2026-03-09') === 2` (US DST starts 8 Mar 2026), `('2026-12-01', '2026-12-01') === 0`.
13. **`localDate`:** `localDate('2026-12-01T03:00:00Z', 'UTC') === '2026-12-01'` and `localDate('2026-12-01T03:00:00Z', 'America/New_York') === '2026-11-30'`.

### §6 Banner and page

`frontend/src/components/MacroWarnings.tsx`, exactly:

```tsx
import type { JSX } from 'react'

/** The Macro page's data-freshness warnings (lib/macroWarnings). Renders nothing when there are none. */
export function MacroWarnings({ warnings }: { warnings: string[] }): JSX.Element | null {
  if (warnings.length === 0) return null
  return (
    <div role="status" className="mb-6 rounded-[var(--radius-btn)] border border-brand-border px-4 py-3">
      <p className="text-sm font-medium text-foreground">Check the data</p>
      <ul className="mt-1 space-y-1">
        {warnings.map((warning) => (
          <li key={warning} className="text-sm text-[var(--color-muted)]">
            {warning}
          </li>
        ))}
      </ul>
    </div>
  )
}
```

`frontend/src/pages/MacroPage.tsx`:
- Import `getMacroData` and the type `MacroDataStatus` from `../api/client`, `macroWarnings` from `../lib/macroWarnings`, and `MacroWarnings` from `../components/MacroWarnings`.
- Add state: `const [dataStatus, setDataStatus] = useState<MacroDataStatus | null>(null)`.
- Add, above `reloadScorecard`:
  ```tsx
  // GET /macro/data, for the freshness warnings. A failure (e.g. no database) keeps what is shown, and the first one shows nothing.
  const loadDataStatus = useCallback(() => {
    getMacroData()
      .then(setDataStatus)
      .catch(() => {})
  }, [])

  useEffect(() => {
    loadDataStatus()
  }, [loadDataStatus])
  ```
- `reloadScorecard` also calls `loadDataStatus()`. Add `loadDataStatus` to its dependency list. This covers both callers, the Data dialog's `onSnapshotChanged` and `macroActivityStore.onEnded`.
- Next to `const groups = …`, add:
  ```tsx
  const warnings =
    dataStatus === null ? [] : macroWarnings(dataStatus, state.status === 'ready' ? state.data.coverage : undefined, new Date())
  ```
- Render `<MacroWarnings warnings={warnings} />` immediately after the closing `</div>` of the header block (the one holding the
  `<h1>` and the Help/Data buttons), before the `Loading…` line.

## Out of scope

- No new backend route, and no change to `GET /macro/data` or `GET /macro/scorecard`.
- Do not list the economic grid's per-cell stale readings in the banner. They are already marked in the grid.
- Do not change `backend/hard_data/` or `build_macro_scorecard.py`. The bundled file goes without `coverage`.
- Do not change the Data dialog, `macroData.ts` or `buildStatusText`.
- Do not change the Help guide text (`macroGuide.ts`).
- No dismiss button and no colour change. The banner is plain text in a bordered box.
- No polling. The banner refreshes on page load and whenever the scorecard reloads.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_macro_snapshot.py -q` passes, including the two new tests (from `backend/`).
2. `DATABASE_URL="" .venv/bin/pytest -q` passes (from `backend/`).
3. `grep -n '"coverage": coverage' backend/app/macro_snapshot.py` prints exactly one line.
4. `npx tsc -p tsconfig.app.json --noEmit`, `npm run test` and `npm run build` pass (from `frontend/`).
5. `npx vitest run src/lib/macroWarnings.test.ts` runs all 13 cases from §5 and passes.
6. `grep -c "<MacroWarnings" src/pages/MacroPage.tsx` prints `1`, and `grep -n "loadDataStatus()" src/pages/MacroPage.tsx` prints exactly two lines:
   one in the mount effect and one in `reloadScorecard`.
7. `grep -rn "macroWarnings\|MacroWarnings" src --include=*.ts --include=*.tsx -l` lists exactly `macroWarnings.ts`, `macroWarnings.test.ts`,
   `MacroWarnings.tsx` and `MacroPage.tsx`.
8. `awk 'length > 300' src/pages/MacroPage.tsx src/components/MacroWarnings.tsx src/lib/macroWarnings.ts` prints nothing. Format TSX normally,
   one JSX element per line as in §6, and do not minify.
9. **Planner-run:** render `/macro` against a throwaway SQLite backend holding the three template uploads with old `uploaded_at` values.
   The PAGE TEXT shows "Check the data" and the age messages.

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
DATABASE_URL="" .venv/bin/pytest tests/test_macro_snapshot.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n '"coverage": coverage' app/macro_snapshot.py
```

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npx vitest run src/lib/macroWarnings.test.ts
npm run test
npm run build
npx oxlint src/pages/MacroPage.tsx src/components/MacroWarnings.tsx src/lib/macroWarnings.ts src/lib/macroWarnings.test.ts
awk 'length > 300' src/pages/MacroPage.tsx src/components/MacroWarnings.tsx src/lib/macroWarnings.ts
grep -c "<MacroWarnings" src/pages/MacroPage.tsx
grep -n "loadDataStatus()" src/pages/MacroPage.tsx
grep -rln "macroWarnings\|MacroWarnings" src
```

Also state which files you edited or created.

## Tooltips

None. This contract adds no clickable or focusable element.

## Human verification — does Gunnar need to run anything?

**After deploying:**
- `/macro` should show **no** banner while the uploads are fresh (FactSet, macro and PMIs uploaded 2026-12-01; prices 2026-12-02).
- The coverage line appears only after the next rebuild, because stored snapshots predate the `coverage` key. The coworker's own data
  sits close to the 95% floor (Canada 95.1%, U.K. 95.4%), so one more unpriced Canadian stock will make that line appear. Expect it
  to show up occasionally, and say if it is noise.
- From 2026-12-16, if nothing has been re-uploaded, the four age warnings should appear.

## Open questions

None. If one arises, report `BLOCKED`.
