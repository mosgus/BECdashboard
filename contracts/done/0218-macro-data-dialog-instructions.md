# Contract 0218 — Macro Data dialog: 3 files, and how to get each one

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

**Run after 0217 is accepted.** The dialog shows whatever slots the API returns. This contract updates the grouping, the copy, and
the per-file instructions for the three slots 0217 creates.

## Goal

The Macro page's Data dialog:
- groups the 3 new slots (`factset`, `macro`, `pmis`);
- says "3 files" everywhere it said 15;
- names the 30 Nov snapshot;
- gives each file a **How to get it** toggle with step-by-step instructions.

## Why

`REBUILD.md`, "Macro: coworker's 2026-11-30 update". Gunnar asked for instructions in the dialog telling users how to get each
piece of data. The text below is the planner's reading of three sources:
- the coworker's `Market_Scorecards_Technical_Guide.pdf` (§4.2–4.4);
- the comments his `build_update_workbook.py` writes into the Settings tab;
- his note to Gunnar.

The "values copy" procedure (Copy, then Paste Special > Values) is **inferred**: the guide only says "save a VALUES copy".
Gunnar approved that wording on 2026-12-02. Transcribe the text exactly; do not reword it.

## Files

Create:
- `frontend/src/lib/macroInstructions.ts`: the instruction text, keyed by slot id.
- `frontend/src/lib/macroInstructions.test.ts`.

Modify:
- `frontend/src/components/MacroDataDialog.tsx`:
  - `GROUPS`;
  - the two "15 files" tooltips;
  - the per-slot toggle and its list;
  - the overview paragraph.
- `frontend/src/lib/macroData.ts`: `SLOT_COUNT = 3`, and "9 Nov" becomes "30 Nov".
- `frontend/src/lib/macroData.test.ts`: only the assertions that encode 15 or "9 Nov" (criterion 7).

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

**Do not reformat existing code.** Coders have collapsed large TSX files into a few very long lines before. Edit only the lines
this work needs. Criterion 9 checks this.

## Interface

### `lib/macroInstructions.ts`

```ts
export interface SlotInstructions {
  where: string
  steps: string[]
  note: string
}

/** Where all three files live in the coworker's scorecard folder, shown once above the file list. */
export const INSTRUCTIONS_OVERVIEW =
  "All three files come from the scorecard folder's 1_terminal. The two Bloomberg files must be refreshed at a Bloomberg terminal; the FactSet pull works on any computer with the FactSet Excel add-in."

export const SLOT_INSTRUCTIONS: Record<string, SlotInstructions> = {
  factset: {
    where: 'Any computer with the FactSet Excel add-in. No Bloomberg terminal needed.',
    steps: [
      'Open 1_terminal/FactSet_CY_Pull.xlsx with the FactSet add-in loaded.',
      'Let it refresh. Wait until no cell shows #Calc and every tab, SPY-US through EWT-US, has filled.',
      'Save it in place, keeping the name. No values copy is needed; the values Excel saves alongside the formulas are what gets read.',
      'Upload that file here.',
    ],
    note: 'Saved before the refresh finished? The upload is refused, naming the tab that is still empty.',
  },
  macro: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/Bloomberg_Macro_Data_Live.xlsx and let the Bloomberg add-in refresh every tab. If a tab stays blank, use Bloomberg ribbon > Refresh Worksheet.',
      'Make a values copy: on each tab, select all, Copy, then Paste Special > Values.',
      "Save As Bloomberg_Macro_Data_Live_<yyyy-mm-dd>.xlsx, with today's date, in 1_terminal/saved pulls. The Credit tab can be deleted.",
      'Upload the dated values copy, not the live file.',
    ],
    note: 'The live file is refused because it still contains formulas. Each pull holds the full history, so only the newest one is needed.',
  },
  pmis: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/PMIs.xlsx and let Bloomberg refresh the newest months.',
      'Save it in place. No values copy is needed.',
      'Upload PMIs.xlsx.',
    ],
    note: 'History through Oct 2026 is pasted S&P Global data; later months come from Bloomberg formulas. A month that did not refresh stays blank and is left out.',
  },
}
```

Strings appear exactly as written: same punctuation, apostrophes, `>` and `<yyyy-mm-dd>`.

### `MacroDataDialog.tsx`

- **`GROUPS`** becomes:
  ```ts
  { heading: 'Earnings estimates and ETF holdings · FactSet', includes: (slot) => slot.id === 'factset' },
  { heading: 'Macro series · Bloomberg, S&P Global', includes: (slot) => slot.id === 'macro' || slot.id === 'pmis' },
  ```
- **Overview paragraph.** Render `<p className="text-xs text-[var(--color-muted)] mb-3">{INSTRUCTIONS_OVERVIEW}</p>` directly before `{GROUPS.map(…)}`.
- **Tooltip copy:**
  - `"Download templates for all 15 files: the real layout with made-up numbers"` becomes `"Download templates for all 3 files: the real layout with made-up numbers"`.
  - `"Upload a new version of this file. The page rebuilds once all 15 files are in"` becomes `"Upload a new version of this file. The page rebuilds once all 3 files are in"`.
- **Per-slot toggle.** In the slot row component:
  - Add `const [howOpen, setHowOpen] = useState(false)` and `const how = SLOT_INSTRUCTIONS[slot.id]`.
  - **Immediately before** the History `<Tooltip>`, and only when `how !== undefined`, render:
    ```tsx
    <Tooltip label="Show step-by-step instructions for getting this file">
      <button type="button" aria-expanded={howOpen} onClick={() => setHowOpen((value) => !value)} className={SMALL_BUTTON}>
        How to get it
      </button>
    </Tooltip>
    ```
  - **After** the `{historyOpen && (…)}` list, render when `howOpen && how !== undefined`:
    ```tsx
    <div className="mt-2 text-xs text-[var(--color-muted)]">
      <p className="font-semibold text-foreground">{how.where}</p>
      <ol className="list-decimal ml-5 mt-1 flex flex-col gap-0.5">
        {how.steps.map((step) => <li key={step}>{step}</li>)}
      </ol>
      <p className="mt-1">{how.note}</p>
    </div>
    ```
  - Lay this out across lines in the file's existing style; the snippets above are compressed for the contract.

### `lib/macroData.ts`

- `SLOT_COUNT = 3`.
- In `buildStatusText`, `"9 Nov snapshot"` becomes `"30 Nov snapshot"`. Contract 0216 rebuilt the built-in snapshot from the coworker's 30 Nov output.

## Out of scope

- Any backend change.
- The upload, revert, gate or history behaviour.
- Instructions for Sectors & Themes: that is not in the app.
- Price data.
- Any wording change beyond what is listed here.

## Acceptance criteria

**`macroInstructions.test.ts`:**

1. `Object.keys(SLOT_INSTRUCTIONS).sort()` equals `['factset', 'macro', 'pmis']`.
2. Every entry has a non-empty `where` and `note`, and at least 3 `steps`.
3. `SLOT_INSTRUCTIONS.macro.steps[1]` is exactly `'Make a values copy: on each tab, select all, Copy, then Paste Special > Values.'`
   `SLOT_INSTRUCTIONS.factset.steps[1]` contains `'#Calc'`.

**Static and suite checks**, run from `frontend/`:

4. `grep -c "15 files\|all 15" src/components/MacroDataDialog.tsx src/lib/macroData.ts` prints `0` for each file.
5. `grep -c "cy1\|cons_" src/components/MacroDataDialog.tsx` prints `0`.
6. `grep -c "<Tooltip" src/components/MacroDataDialog.tsx` prints `11`: the planner-measured baseline of 10, plus the one new toggle.
   `grep -c "title=" src/components/MacroDataDialog.tsx` prints `0`.
7. `npm run test` passes. The **only** existing assertions you may change are in `macroData.test.ts`, where they encode `15` or
   `9 Nov`: around lines 31, 129–147. Change them to the 3-slot equivalents, for example `'2 of 3 files uploaded. The page shows the 30 Nov snapshot until all 3 are in.'`,
   adjusting `slots_filled` inputs to be below or equal to 3 so that each test checks the same branch it did before. List each one in your report.
   **Any other existing assertion change means you stop and report `BLOCKED`.**
8. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
   `npx oxlint src/components/MacroDataDialog.tsx src/lib/macroData.ts src/lib/macroInstructions.ts` prints nothing. The planner measured a clean baseline.
9. `awk 'length > 300' src/components/MacroDataDialog.tsx src/lib/macroData.ts` prints nothing; the planner checked the baseline is empty.
   `src/lib/macroInstructions.ts` is excluded: its instruction strings are long by design.
   If the check fails on the dialog, run `node /tmp/prettier3b/bin/prettier.cjs --print-width 120 --single-quote --no-semi --write src/components/MacroDataDialog.tsx`
   and say so.

**Planner-run render check:**

10. Against a stub `/macro/data` returning the three slots:
    - the overview line, the two group headings, and the three "How to get it" buttons render;
    - opening the `macro` toggle shows its four steps.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/components/MacroDataDialog.tsx src/lib/macroData.ts src/lib/macroInstructions.ts
awk 'length > 300' src/components/MacroDataDialog.tsx src/lib/macroData.ts
grep -c "15 files\|all 15" src/components/MacroDataDialog.tsx src/lib/macroData.ts
grep -c "cy1\|cons_" src/components/MacroDataDialog.tsx
grep -c "<Tooltip" src/components/MacroDataDialog.tsx
grep -c "title=" src/components/MacroDataDialog.tsx
```

## Tooltips

- **"How to get it" button:** `Show step-by-step instructions for getting this file`.
- **Two copy changes:** "all 15 files" becomes "all 3 files" in the templates-zip and upload tooltips, as given above.

## Human verification — does Gunnar need to run anything?

**After 0216–0218 are deployed:**
1. Open `/macro` → **Data**. It shows 3 files in two groups. Open each "How to get it" and check that the steps match how your coworker actually
   refreshes the files, especially the **Paste Special > Values** step, which was inferred.
2. Upload the three real files: `FactSet_CY_Pull.xlsx`, `saved pulls/Bloomberg_Macro_Data_Live_2026-11-30.xlsx` and `PMIs.xlsx`. The page
   rebuilds. Also try the live `Bloomberg_Macro_Data_Live.xlsx`; it is refused.

## Open questions

None. If one arises, report `BLOCKED`.
