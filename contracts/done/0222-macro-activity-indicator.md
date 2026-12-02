# Contract 0222 — Macro: global "updating" indicator, Data-dialog price row, and two price-job fixes from the 0221 audit

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

**Frontend:**
- **Indicator.** A spinner in the header of every page reads "Downloading Macro prices (7/18)", then "Rebuilding Macro scorecard". It works like the universe
  `SweepIndicator`.
- **Data dialog.** A "Constituent prices" section with coverage, job status and a signed **Download prices** button.
- **`/macro`.** Reloads its scorecard by itself when an update it was watching finishes.

**Backend:** two fixes the 0221 audit found:
- a run that priced fewer than half its tickers is a **failure**, not a success;
- the conftest stub no longer leaks `_running`.

## Why

`REBUILD.md`, "In-app price job". Gunnar wants to keep navigating while prices download, with a spinner on every page like the universe
update. After his first manual price run, `/macro` silently served the old page for the ~2-minute rebuild.

**The 0221 audit's real-subprocess run** recorded `success` with `requested 210 tickers, wrote 11 rows`. A Yahoo throttle of Render's shared IP
would look exactly like that, and as a success it would lock the manual button for 24 h with almost no data. The coder of 0221 also flagged
that the conftest fixture leaves `_running = True` after any test that uploads factset.

## Files

Modify, backend:
- `backend/app/macro_price_job.py`: the low-coverage failure rule only.
- `backend/tests/conftest.py`: the `no_macro_price_job` fixture gains two lines.
- `backend/tests/test_macro_price_job.py`: new tests for the rule.

Create, frontend:
- `frontend/src/lib/macroActivity.ts`: the store and two pure label helpers.
- `frontend/src/lib/macroActivity.test.ts`.
- `frontend/src/components/MacroActivityIndicator.tsx`.

Modify, frontend:
- `frontend/src/api/client.ts`:
  - types `MacroPriceJob` and `MacroActivity`;
  - `MacroDataStatus.price_job`;
  - `getMacroActivity`;
  - `startMacroPriceDownload`.
- `frontend/src/components/Header.tsx`: render `<MacroActivityIndicator />` immediately before `<SweepIndicator />`.
- `frontend/src/components/MacroDataDialog.tsx`:
  - the price section;
  - `macroActivityStore.check()` after a successful upload, revert or download start.
- `frontend/src/pages/MacroPage.tsx`: reload the scorecard on `macroActivityStore.onEnded`.
- `frontend/src/lib/macroData.test.ts`: **only** the `status()` fixture gains a `price_job` value, because the type now requires it.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it.
The one exception is this contract's own `Status:` line, which you set as your prompt instructs.

**Do not reformat existing code.** Edit only the lines this work needs. Criterion 12 checks this.

## Interface

### Backend: low-coverage rule (`macro_price_job.py`)

After a zero exit code, with `detail["result"]` already set, parse the result with
`re.search(r"requested (\d+) tickers, wrote (\d+) rows", result)`. If it matches and `2 * wrote < requested`:

```python
raise RuntimeError(f"Only {wrote} of {requested} tickers came back from Yahoo, so this run counts as failed and can be "
                   f"retried now. The prices that did arrive were saved.")
```

- `record_run` records it as a failure, so no cooldown is started.
- No rebuild is requested, exactly as for any failure. The saved prices still bump `prices_version`, so the next `/macro` visit heals the page.
- No match leaves the behaviour unchanged.

### Backend: conftest

In `no_macro_price_job`, before `return spawned`, add:

```python
monkeypatch.setattr("app.macro_price_job._running", False)
monkeypatch.setattr("app.macro_price_job._pending", False)
```

`monkeypatch` restores these at teardown, so a test that set `_running` through `request_download` no longer leaks it.

### `api/client.ts`

```ts
export interface MacroPriceJob {
  state: 'idle' | 'running' | 'interrupted' | 'failed'
  phase: 'downloading' | 'retrying' | null
  chunk: number | null
  chunks: number | null
  started_at: string | null
  finished_at: string | null
  error: string | null
  requested_by: string | null
  next_manual_at: string | null
}
export interface MacroActivity { prices: MacroPriceJob; rebuild_running: boolean }
// MacroDataStatus gains: price_job: MacroPriceJob

export async function getMacroActivity(): Promise<MacroActivity>   // GET /macro/activity through the existing request()
export async function startMacroPriceDownload(requestedBy: string): Promise<MacroActivity>
```

`startMacroPriceDownload` posts `/macro/prices/download?requested_by=<encoded>`. Its errors mirror `uploadMacroSlot`:
- for a non-OK response, throw `MacroUploadError(status, message, status === 429 ? unlocksAtOf(text) : null)`;
- take `message` from `detail.message`, or from `detail` when it is a string, exactly as the upload path extracts it;
- reuse its helpers.

### `lib/macroActivity.ts`

```ts
/** The header spinner's text, or null when nothing is updating. */
export function macroActivityLabel(activity: MacroActivity | null): string | null
//  null                                            when activity is null, or prices.state !== 'running' and !rebuild_running
//  'Downloading Macro prices (retrying)'           when prices.state === 'running' && phase === 'retrying'
//  `Downloading Macro prices (${chunk}/${chunks})` when running with both numbers set
//  'Downloading Macro prices'                      when running otherwise
//  'Rebuilding Macro scorecard'                    when not running a download and rebuild_running

/** The Data dialog's status line for the price job. Times use the existing macroData.formatDateTime(iso, timeZone). */
export function priceJobText(job: MacroPriceJob, now: Date, timeZone?: string): string
//  running, chunk set:   `Downloading now: batch ${chunk} of ${chunks}.`
//  running, retrying:    'Downloading now: retrying the tickers that came back empty.'
//  running, otherwise:   'Downloading now.'
//  interrupted:          job.error ?? 'The last download stopped before it finished. Start it again.'
//  failed:               `The last download failed: ${job.error ?? 'no error message was recorded'}`
//  idle, next_manual_at after `now`: `Downloads automatically after each FactSet upload. Manual download available after ${formatDateTime(next_manual_at, timeZone)}.`
//  idle, otherwise:      'Downloads automatically after each FactSet upload.'

/** One watcher for the whole app, built with lib/sweepStore's createSweepStore. */
export const macroActivityStore: SweepStore
export function latestMacroActivity(): MacroActivity | null
export function subscribeMacroActivity(listener: () => void): () => void
```

**`macroActivityStore`:**
- It is `createSweepStore({ poll, intervalMs: 5_000, timeoutMs: 30 * 60_000 })`.
- `poll` awaits `getMacroActivity()`, saves the result as the latest activity, notifies `subscribeMacroActivity` listeners when the result changes
  (compare with `JSON.stringify`), and returns `{ active: label !== null }`. The label comes from `macroActivityLabel`.
- **Do not modify `sweepStore.ts`.** `createSweepStore` and the `SweepStore` type are already exported from it.

### `MacroActivityIndicator.tsx`

Copy `SweepIndicator`'s structure and markup exactly: the same spinner span, classes and `role="status"`. The differences:
- the active flag comes from `useSyncExternalStore(macroActivityStore.subscribe, macroActivityStore.isActive)`;
- `macroActivityStore.check()` runs on mount and on each `pathname` change;
- the text is `useSyncExternalStore(subscribeMacroActivity, latestMacroActivity)` passed through `macroActivityLabel`, in the same `hidden md:inline` span;
- render `null` when not active or when the label is null;
- the `Tooltip` label is:
  `'Macro scorecard data is updating in the background: constituent prices download from Yahoo (about 8 minutes), then the scorecard rebuilds (about 2 minutes). You can keep using the app. The Macro page reloads itself when this finishes.'`

### `MacroDataDialog.tsx`

- **After a successful upload, a successful revert, and a successful `startMacroPriceDownload`,** call `macroActivityStore.check()`.
  The upload of `factset` starts the job on the server, and the header should show it at once.
- **A new section after the slot groups,** using the groups' existing `<section>`/`<h3>` markup and classes. Heading: `Constituent prices · Yahoo Finance`.
  - **Coverage line** (`text-xs text-[var(--color-muted)]`):
    - with `data.prices.tickers > 0`: `` `${data.prices.tickers.toLocaleString('en-US')} stocks · downloaded ${formatDateTime(data.prices.newest_fetched_at!)}` ``;
    - otherwise: `'No prices downloaded yet. Price Breadth shows n/a until they are.'`
  - **Status line:** `priceJobText(data.price_job, new Date())`, in the same classes. Use `text-brand-negative` when the state is `failed` or `interrupted`.
  - **Button:** a `SMALL_BUTTON` labelled `Download prices`. Its tooltip is `'Download fresh closing prices for every ETF holding from Yahoo (about 8 minutes). Signed with your name above.'`
    - It is disabled while `price_job.state === 'running'`, or while `next_manual_at` is in the future.
    - On click with an empty name, show the existing `NAME_REQUIRED` message, the way the upload path does.
    - Otherwise call `startMacroPriceDownload(name)`. On success, re-fetch the dialog data and call `macroActivityStore.check()`.
    - On a `MacroUploadError`, show its message in the section, in `text-xs text-brand-negative`.

### `MacroPage.tsx`

Subscribe in a `useEffect`: `return macroActivityStore.onEnded(reloadScorecard)`, using the page's existing `reloadScorecard` callback.

## Out of scope

- Backend changes beyond the two fixes.
- Universe sweep code, `sweepStore.ts` and `SweepIndicator.tsx`.
- Polling `/macro/activity` from anywhere other than the store.
- Any change to the slot rows or upload behaviour beyond the `check()` calls.

## Acceptance criteria

**Backend** (`test_macro_price_job.py`, with the existing fakes), run from `backend/`:

1. A fake whose last line is `requested 210 tickers, wrote 11 rows`, with exit 0, records a `failure` row:
   - its error contains `Only 11 of 210 tickers came back from Yahoo`;
   - `request_rebuild` is not called;
   - `price_job_status()["state"] == "failed"`, and `next_manual_at` is `None` when there was no earlier success.
2. `wrote 105 rows` of 210 is still a success, because 2 × 105 is not less than 210.
3. After any existing test that uploads factset, `app.macro_price_job._running` is `False`. Add one test that calls
   `request_download("x", manual=False)` under the autouse stub, then a second test, ordered after it in the file, that asserts `_running is False`.
   Name both tests in the report.
4. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1151. No existing assertion changes.

**Frontend** (`macroActivity.test.ts`), run from `frontend/`:

5. `macroActivityLabel` returns each of these, built from literal `MacroActivity` objects:
   - `null` for `null`;
   - `null` for idle with `rebuild_running: false`;
   - `'Downloading Macro prices (7/18)'` for running with `chunk: 7, chunks: 18, phase: 'downloading'`;
   - `'Downloading Macro prices (retrying)'` for running with `phase: 'retrying'`;
   - `'Downloading Macro prices'` for running with no numbers;
   - `'Rebuilding Macro scorecard'` for idle with `rebuild_running: true`.
6. `priceJobText` produces every branch's exact string. For the cooldown branch, use `next_manual_at: '2026-12-03T19:59:34Z'`,
   `now = new Date('2026-12-02T20:00:00Z')` and `timeZone 'UTC'`, and assert the string equals the template filled with `formatDateTime('2026-12-03T19:59:34Z', 'UTC')`.
   With `now` after `next_manual_at`, the idle text is the plain one.
7. `npm run test` passes. The planner-measured baseline is 573. The only existing test edit allowed is the `price_job` field in `macroData.test.ts`'s `status()` fixture.
8. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
9. `npx oxlint src/components/MacroActivityIndicator.tsx src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/lib/macroActivity.ts src/components/Header.tsx` prints nothing.
10. `grep -c "<Tooltip" src/components/MacroDataDialog.tsx` prints `12`: the planner-measured baseline of 11, plus the Download prices button.
11. `grep -n "MacroActivityIndicator" src/components/Header.tsx` shows the import and one element, the element on the line before `<SweepIndicator />`.
12. `awk 'length > 300' src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/components/Header.tsx src/components/MacroActivityIndicator.tsx` prints nothing.
    If it prints anything, run `node /tmp/prettier3b/bin/prettier.cjs --print-width 120 --single-quote --no-semi --write` on the offending file only.

**Planner-run:**

13. Against a stub API whose `/macro/activity` steps through running 1/18 → 2/18 → rebuilding → idle, check that:
    - the header label changes on a non-Macro page;
    - the Data dialog shows the price section and its button;
    - `/macro` re-fetches the scorecard when the stub goes idle.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Backend, from `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_macro_price_job.py -q
DATABASE_URL="" .venv/bin/pytest -q
```

Frontend, from `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/components/MacroActivityIndicator.tsx src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/lib/macroActivity.ts src/components/Header.tsx
grep -c "<Tooltip" src/components/MacroDataDialog.tsx
grep -n "MacroActivityIndicator" src/components/Header.tsx
awk 'length > 300' src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/components/Header.tsx src/components/MacroActivityIndicator.tsx
```

For `pytest` and `npm run test`, the summary lines plus any failures are enough.

## Tooltips

- **Header indicator:** the text given in the `MacroActivityIndicator` section.
- **Download prices button:** `Download fresh closing prices for every ETF holding from Yahoo (about 8 minutes). Signed with your name above.`

## Human verification — does Gunnar need to run anything?

**After deploying 0221 and 0222 together:**
1. In the Data dialog, upload `FactSet_CY_Pull.xlsx`. Within a few seconds, the header on every page shows the spinner with "Downloading Macro prices (1/18)",
   and the count rises. Navigate around: it stays. After about 8 minutes it changes to "Rebuilding Macro scorecard", then disappears, and `/macro` reloads by itself.
2. Reopen Data. The price section shows "1,796 stocks · downloaded …". Download prices is disabled, with "Manual download available after …" about 24 h later.

## Open questions

None. If one arises, report `BLOCKED`.
