# Contract 0237 — Sectors & Themes: the Data dialog section, freshness and activity (phase 5c)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

A non-developer analyst keeps Sectors & Themes current from the browser:
- the Macro **Data** dialog gets a **Markets | Sectors & Themes** switch;
- the Sectors & Themes section uploads a weekly pull, lists the pulls, deletes the newest (signed), shows the update status and downloads the
  Bloomberg refresh workbook;
- the Sectors & Themes view shows a staleness warning and an honest "data as of" line;
- the header indicator says when the sector page is updating, and the view reloads itself when the update ends.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 5c. The backend is complete and accepted (0233–0236): `GET /macro/sectors/data`,
`POST /macro/sectors/pulls`, `POST /macro/sectors/pulls/delete-newest`, `GET /macro/sectors/template`, and `GET /macro/activity` with `sector_running`.
Gunnar chose to finish the in-app flow (2026-12-03). This mirrors the Markets dialog's patterns (`MacroDataDialog.tsx`) so the two sections feel the same.

## Files

Create:
- `frontend/src/components/SectorDataSection.tsx`
- `frontend/src/lib/sectorData.ts` and `frontend/src/lib/sectorData.test.ts`

Modify:
- `frontend/src/api/client.ts`: the types and functions in §1.
- `frontend/src/components/MacroDataDialog.tsx`: the section switch and an `initialSection` prop (§2). **The Markets content must render exactly as today**
  when the Markets section is selected.
- `frontend/src/pages/MacroPage.tsx`: pass `initialSection={view === 'sectors' ? 'sectors' : 'markets'}` to the dialog. Nothing else.
- `frontend/src/components/SectorsThemes.tsx`: the data line, the freshness warning and the reload on update end (§4).
- `frontend/src/lib/macroActivity.ts`: the sector label (§5).
- `frontend/src/components/MacroActivityIndicator.tsx`: tooltip text only (§5).
- `frontend/src/lib/macroActivity.test.ts`: **add** cases for the sector label. Do not change existing cases.

**Touch nothing else.** No backend change. If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of
editing it. The one exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 `api/client.ts`

- **Types** mirroring the backend's `SectorDataStatus` (`backend/app/schemas.py`): `SectorPullOut`, `SectorArchiveOut` and `SectorDataStatus`. The
  latter has `archive`, `pulls`, `gate: MacroGate`, `last_update: MacroBuild | null`, `update_running`, `serving: 'uploads' | 'snapshot_file'` and
  `snapshot_built_at`.
- **`MacroActivity`** gets `sector_running?: boolean`. It is **optional**, because existing tests build `MacroActivity` literals without it.
- **Functions:**
  - `getSectorData(): Promise<SectorDataStatus>` → `GET /macro/sectors/data`, via `request` as `getMacroData` does.
  - `uploadSectorPull(file: File, uploadedBy: string): Promise<SectorDataStatus>`: a copy of `uploadMacroSlot`'s fetch and error handling (raw body,
    query `uploaded_by` and `filename`, `MacroUploadError` with `unlocksAt` on a 429), to `POST /macro/sectors/pulls`.
  - `deleteNewestSectorPull(deletedBy: string): Promise<SectorDataStatus>` → `POST /macro/sectors/pulls/delete-newest?deleted_by=…`, via `request`.
  - `sectorTemplateUrl(): string` → `` `${VITE_API_URL}/macro/sectors/template` ``.

### §2 `MacroDataDialog.tsx`

- A new prop, `initialSection?: 'markets' | 'sectors'` (default `'markets'`), held as state for as long as the dialog is open.
- Directly under the heading row (the title and ×), a `<div className="flex gap-2 mb-4" role="group" aria-label="Data section">` holds two buttons,
  **Markets** and **Sectors & Themes**, with `aria-pressed`, styled like `SMALL_BUTTON`, the pressed one with
  `bg-brand-primary text-black border-brand-primary`. Each is wrapped in `Tooltip` (§6).
- **The heading** stays "Macro data".
- **Markets selected:** everything below the heading renders **unchanged** (the sample-data row, name field, status, slots and prices), and its polling continues.
- **Sectors & Themes selected:** render the same **Your name** field (extract a small `NameField` component inside this file, used by both sections, with the
  same `NAME_KEY` storage), then `<SectorDataSection name={name} />`.
- The Markets status fetch and poll keep running while the Sectors section is shown. That is simpler and harmless.

### §3 `SectorDataSection.tsx` (props: `name: string`)

**Data:** fetch `getSectorData()` on mount and every 15 s while mounted. A request counter drops stale responses, as the dialog's `requestSeq` does.
- A 503 shows `Uploads are unavailable: the server has no database.`
- Any other failure shows its message and a **Retry** button.

Render, in this order:

1. **Archive check:** when `archive === null`, an error line:
   `The sector archive has not been loaded yet. A developer must run the one-time archive load before weekly pulls can update the page.`
2. **Status lines** (`statusLines(data, now)` from `lib/sectorData.ts`; see §3a). The first line is red when the last update failed. While
   `update_running`, it is preceded by the dialog's `Spinner` style.
3. **The upload row,** styled like a Markets `SlotRow`. On the left, `Weekly pull · Bloomberg`, then the newest live pull as
   `Newest pull: <dd Mon yyyy> · <uploaded_by> uploaded this on <dd/mm/yy>` (or `No weekly pull uploaded yet`), then `gateText(gate)`, amber inside the
   window as Markets does. On the right, the same dashed drop zone and hidden file input as `SlotRow` (drop or click, one `.xlsx`), `Locked` when
   `!gate.allowed`, and a **Refresh workbook** link (`href={sectorTemplateUrl()}`, `download`).
   - **Upload flow:** with no name, show `Enter your name above first.`; for anything other than one `.xlsx` file, `Drop one file.` or `Choose an .xlsx file.`.
     Otherwise show the busy text `Uploading and checking… this takes up to a minute`, then call `uploadSectorPull`.
     - On success: `Uploaded. The page updates in a few minutes.`, then `macroActivityStore.check()` and a refresh of the data.
     - On error: `Locked until <formatDateTime(unlocksAt)>` for a 429; otherwise the error's message, which already carries the server's plain-English
       text for formulas, gaps, duplicates and busy. Refresh on a 429.
4. **Buttons below the row:**
   - **Delete newest pull**, with the Markets revert's confirm-on-second-click pattern; the second click reads `Confirm delete (<dd Mon yyyy>)`. It is
     disabled when there is no live pull. It needs the name. On success it calls `macroActivityStore.check()` and refreshes. A 409 shows the server message.
   - **How to get it**, which toggles the steps in §3b.
   - **History (N)**, which toggles the list of every pull, newest first, as `historyLine(pull)`. Deleted pulls are shown with `line-through`.

#### §3a `lib/sectorData.ts`: pure, and tested

```ts
export function pulledText(iso: string): string            // "2026-12-02" -> "02 Dec 2026" (formatAsof)
export function newestLivePull(pulls: SectorPullOut[]): SectorPullOut | null   // first with deleted_at === null (input is newest first)
export function historyLine(pull: SectorPullOut, timeZone?: string): string
//   live:    "02 Dec 2026 · Gunnar Balch uploaded this on 03/12/26"
//   deleted: "02 Dec 2026 · Gunnar Balch uploaded this on 03/12/26 · deleted by Ana on 04/12/26"
export function statusLines(data: SectorDataStatus, timeZone?: string): string[]
export function freshnessWarning(pulls: SectorPullOut[], now: Date, timeZone?: string): string | null
```

**`statusLines`** returns 1–2 lines:
- **line 1, by priority:**
  - `update_running`: `Updating the page now. This takes a few minutes.`
  - else `last_update?.status === 'failure'`: `` `The last update failed (${formatDateTime(started_at)}): ${error ?? 'no error message was recorded'}. The page still shows the previous data.` ``
  - else `serving === 'uploads'`: `` `Page built from the uploaded pulls on ${formatDateTime(snapshot_built_at)}.` ``
  - else: `The page shows the fixed 2 Dec 2026 snapshot until the first update finishes.`
- **line 2, only when** `last_update?.status === 'success'` and not running: `` `Last update: ${result} (${formatDateTime(finished_at)}).` ``

**`freshnessWarning`:** with the newest live pull `p`, `days = daysBetween(p.pulled, localDate(now.toISOString(), tz))`, using `daysBetween` and `localDate`
from `lib/macroWarnings`. When `days > 14`:
`` `The newest weekly pull is ${days} days old (${pulledText(p.pulled)}). Upload a fresh one from Data.` ``. Otherwise, or with no live pull, `null`.

#### §3b "How to get it" (render as the Markets instructions are: `where`, numbered `steps`, `note`)

- **where:** `A Bloomberg terminal.`
- **steps:**
  1. `Open the refresh workbook (download it with Refresh workbook, or use 1_terminal/Sector_Theme_Update.xlsx) and refresh every tab (Shift+F9 on each tab), waiting until every cell has loaded.`
  2. ``File > Save As Sector_Theme_Update_<yyyy-mm-dd>_values.xlsx, with today's date, in 1_terminal/saved pulls. The refresh workbook stays untouched for next week.``
  3. `In the new copy, on each tab: click the corner square above row 1, press Ctrl+C, then Home > Paste > Paste Values. Then Save.`
  4. `Upload that values copy here.`
- **note:** `Each pull looks back 120 days (Settings!B2), so a weekly upload leaves no gap. After a longer break the upload is refused and tells you the look-back to set.`

### §4 `SectorsThemes.tsx`

- On mount, also fetch `getSectorData()`. Ignore failures: no database means no line change and no warning.
- **The data line under the universe switch:** when `serving === 'uploads'`, render `` `Data as of ${formatAsof(universe.asof)}.` `` instead of the fixed-snapshot sentence.
  Otherwise keep today's sentence unchanged.
- **The warning:** when `freshnessWarning(...)` is non-null, render `<MacroWarnings warnings={[warning]} />` above the universe switch.
- **The reload:** subscribe to `macroActivityStore.onEnded`, as MacroPage does for Markets. On end, refetch the snapshot with `getSectorSnapshot()` directly
  (bypassing the cached loader) and refetch `getSectorData()`. A failure keeps what is shown.

### §5 Activity

- **`macroActivityLabel`:** after the existing price and rebuild checks, `if (activity.sector_running) return 'Updating Sectors & Themes'`. A Markets job
  still takes precedence when both run.
- **The `MacroActivityIndicator` tooltip:**
  `Macro data is updating in the background (Markets prices and scorecard, or the Sectors & Themes page). You can keep using the app. The Macro page reloads itself when this finishes.`

## Tests

`lib/sectorData.test.ts` uses literal typed fixtures and `'UTC'` for every time zone:
1. **`historyLine`:** a live pull uploaded `2026-12-03T10:00:00Z` → `"02 Dec 2026 · Gunnar Balch uploaded this on 03/12/26"`. A deleted one, by `Ana` at
   `2026-12-04T09:00:00Z`, appends `" · deleted by Ana on 04/12/26"`.
2. **`newestLivePull`:** it skips a deleted first entry.
3. **`statusLines`:**
   - running gives exactly `['Updating the page now. This takes a few minutes.']`;
   - a failure gives the exact failure line;
   - uploads plus a success at `finished_at 2026-12-03T10:05:00Z`, result `refolded 3`, `snapshot_built_at 2026-12-03T10:05:00Z` gives
     `['Page built from the uploaded pulls on 03/12/26 10:05.', 'Last update: refolded 3 (03/12/26 10:05).']`;
   - `snapshot_file` with no update gives the fixed-snapshot line only.
4. **`freshnessWarning`:**
   - newest live `pulled 2026-12-02`, now `2026-12-16T12:00:00Z` (14 days) gives `null`;
   - now `2026-12-17T12:00:00Z` gives `'The newest weekly pull is 15 days old (02 Dec 2026). Upload a fresh one from Data.'`;
   - with no live pulls, `null`.

`lib/macroActivity.test.ts` (added cases):
5. `sector_running: true` with idle prices and no rebuild gives `'Updating Sectors & Themes'`. With the prices running too, the prices label wins.
   With `sector_running` absent, `null`, which is today's behaviour.

## Out of scope

- Backend changes of any kind.
- The trend compaction (a later contract), and a Sectors & Themes Help guide.
- Changing the Markets dialog content, its wording or its behaviour.

## Acceptance criteria

1. `npx tsc -p tsconfig.app.json --noEmit`, `npm run test` (baseline 646, plus the new cases), `npm run build` and `npx oxlint` on every new or modified file pass.
2. `awk 'length > 300'` over every new or modified `.ts`/`.tsx` file prints nothing. Format normally, and do not minify.
3. `grep -n "new Date(" src/lib/sectorData.ts` prints nothing. Use the existing date helpers.
4. `grep -c "<SectorDataSection" src/components/MacroDataDialog.tsx` prints `1`.
5. **Planner-run render** against a stub API:
   - **The dialog opened from Markets:** the switch shows Markets pressed, and the Markets content is unchanged.
   - **The dialog opened from Sectors & Themes:** the Sectors section shows the status lines, the upload row with the gate text, the pull history and
     **Refresh workbook**.
   - **The view:** the warning appears with a stub newest pull more than 14 days old, and "Data as of …" appears when `serving` is `uploads`.
   - The header label reads "Updating Sectors & Themes" with `sector_running: true`.
   - No exception.

## Verification to run and paste

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/components/SectorDataSection.tsx src/lib/sectorData.ts src/lib/sectorData.test.ts src/api/client.ts src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/components/SectorsThemes.tsx src/lib/macroActivity.ts src/components/MacroActivityIndicator.tsx src/lib/macroActivity.test.ts
awk 'length > 300' src/components/SectorDataSection.tsx src/lib/sectorData.ts src/lib/sectorData.test.ts src/components/MacroDataDialog.tsx src/pages/MacroPage.tsx src/components/SectorsThemes.tsx src/lib/macroActivity.ts src/components/MacroActivityIndicator.tsx src/lib/macroActivity.test.ts
grep -n "new Date(" src/lib/sectorData.ts
grep -c "<SectorDataSection" src/components/MacroDataDialog.tsx
```

State which files you created or edited. Coders never launch a browser.

## Tooltips

- **Markets** (section switch): `Show the Markets data files: FactSet, Bloomberg, PMIs and prices`
- **Sectors & Themes** (section switch): `Show the weekly Sectors & Themes pull: upload, history and status`
- **The drop zone,** unlocked: `Upload this week's Sectors & Themes pull (the values copy). The page updates a few minutes after it is accepted`
- **The drop zone,** locked: `A pull was uploaded recently. New uploads open again at the time shown`
- **Refresh workbook:** `Download the Bloomberg refresh workbook (formulas only) to pull new data at the terminal`
- **Delete newest pull,** first click: `Delete the most recent weekly pull, for example if the wrong file was uploaded. Signed with your name`
- **Delete newest pull,** confirming: `Click again to delete it. The page then updates without it`
- **How to get it:** `Show step-by-step instructions for getting the weekly pull`
- **History:** `Show every weekly pull, including deleted ones`
- **Retry:** `Try loading the Sectors & Themes status again`

## Human verification — does Gunnar need to run anything?

**After deploying** (with migrations 0014–0016 run and the archive loaded):
- Open **Data** from Sectors & Themes. The status should read "Page built from the uploaded pulls…".
- Next week, the analyst uploads a pull. The header shows "Updating Sectors & Themes", and the page reloads with the new date.

## Open questions

None. If a backend response does not match these types, report `BLOCKED` with the field. Do not change the backend.

---

## Report (coder, sonnet): COMPLETE

tsc exit 0; 663 tests passed (baseline 646, plus 17); the build passed; oxlint was clean; awk and both greps were clean. Created SectorDataSection.tsx, sectorData.ts and sectorData.test.ts.
Modified client.ts, MacroDataDialog.tsx (section switch and shared NameField), MacroPage.tsx (initialSection), SectorsThemes.tsx, macroActivity.ts,
MacroActivityIndicator.tsx (tooltip) and macroActivity.test.ts (3 added). Deviations:
- SECTION_BUTTON/ON/OFF constants instead of layering SMALL_BUTTON;
- UploadIcon and Spinner copied, to avoid an import cycle;
- no duplicate heading;
- the saved message persists;
- STALE_PULL_DAYS = 14 is its own constant.

## Planner audit (2026-12-03): ACCEPTED

- Re-ran tsc (OK), `npm run test` (663 passed) and `npm run build` (OK). The only >300-char line is a pre-existing one in client.ts (AttributionResponse).
- `git diff -w MacroDataDialog.tsx`: the only removed lines are the old props/DialogBody signature and the name-field block, which moved to NameField.
- **Render (criterion 5)** ran on an isolated stack: a stub API on :8766 serving prod's real `/macro/data` (read-only copy) and prod's `/macro/sectors/data`, with
  pulls 2 and 3 marked deleted so the newest live pull is 15 days old, and `sector_running: true`. Vite ran on :5180 with headless Chrome.
  - **Opened from Markets:** Markets=true, Sectors=false; one name field; the Markets content was intact (sample data, status, the 3 slots, prices).
  - **Opened from the Sectors view:** Sectors=true; one name field. Shown: "Page built from the uploaded pulls on 03/12/26 13:21.", "Last update: refolded 3 (…)",
    "Weekly pull · Bloomberg", the newest live pull 18 Nov 2026, "Open for upload", Drop zone, Refresh workbook (href /macro/sectors/template), Delete newest pull,
    How to get it, and History (3), with 2 struck-through deleted rows.
  - **View:** the warning "The newest weekly pull is 15 days old (18 Nov 2026)…" and "Data as of 02 Dec 2026." appeared.
  - **Header:** "Updating Sectors & Themes".
  - **Delete:** the first click shows "Confirm delete (18 Nov 2026)".
  - No EXCEPTION and no console error.
- **Not checked:** dark/light colours. Only existing tokens are used.
- **Gap found (contract omission, not coder error):** `cachedLoader` is never refreshed. The onEnded reload fetches fresh data, but toggling Markets →
  Sectors & Themes remounts SectorsThemes and serves the cached pre-update snapshot. MacroPage's reloadScorecard has the same latent bug, seen on
  navigating away and back. Fixed by **0239**.
