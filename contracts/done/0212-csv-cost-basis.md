# Contract 0212 — Canonical CSV carries cost basis and realized gain (portfolios and presets)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

Blue Eagle's own portfolio CSV writes and reads each holding's average cost and the portfolio's realized
gain. After this contract, a shares-based portfolio keeps them through Export → Import, through a preset
saved from the composer, and through creating a portfolio from a preset. The **Edit preset** dialog also
gets an Import CSV control, so the BEC preset can be refreshed from an exported portfolio.

## Why

`REBUILD.md`, "Cost basis: average cost per share, kept current by every trade". Read the whole entry, and
especially "Presets carry the basis too (Gunnar, 2026-11-30)". The BEC preset is how Blue Eagle's real book
is tracked. Presets are canonical CSV (contract 0070), so they get the basis exactly when the CSV does.
Realized gain must travel with the basis; otherwise every re-save of the preset silently resets it to zero.

Importing a **brokerage** cost-basis column is a separate, later contract. It waits on a real file from
Gunnar, so this contract recognises exactly one header name, `cost_basis`.

Today the import path is: CSV → `parsePortfolioCsv` → `DraftSeed` → composer draft rows → `summariseDraft` →
`buildDraftPortfolio`. Draft rows are text fields keyed by row id, and a row's ticker can change while
editing. So the basis travels **beside** the draft, keyed by ticker, and is attached only at build time.
It never goes into `DraftRow`. That keeps `switchEntryMode` and the row editor untouched, and a basis can
never stick to a different ticker after the user changes a row's ticker.

## Files

Modify:
- `frontend/src/lib/portfolio.ts`: the `CarriedBasis` type; an optional 7th parameter on `buildDraftPortfolio`.
- `frontend/src/lib/portfolioCsv.ts`:
  - `DraftSeed.carried`;
  - the parser reads `cost_basis` and the two comment lines;
  - the serializer writes them.
- `frontend/src/components/NewPortfolioDialog.tsx`:
  - holds `carried` and passes it to both `buildDraftPortfolio` calls;
  - shows the carried-data notice;
  - adds Import CSV to Edit preset.
- `frontend/src/lib/portfolioCsv.test.ts`, `frontend/src/lib/presets.test.ts`: the new tests below.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

**Do not reformat existing code.** Edit only the lines this work needs. Criterion 13 checks this.

## Interface

### `lib/portfolio.ts`

```ts
/** Cost-basis data that rides beside a composer draft, keyed by ticker (contract 0212). */
export interface CarriedBasis {
  costBasis?: Record<string, number>
  realizedGain?: number
  realizedGainIncomplete?: true
}

export function buildDraftPortfolio(
  name: string, mode: EntryMode, summary: DraftSummary, byTicker: Map<string, UniverseEntry>,
  id: string, updatedAt: string,
  carried?: CarriedBasis,
): Portfolio | null
```

Build exactly as today. Then, **only if `carried` is given and the built portfolio `isSharesBased`**:
- give each position whose ticker is a key of `carried.costBasis` that `costBasis`;
- copy `realizedGain` and `realizedGainIncomplete` onto the portfolio when they are present in `carried`.

Otherwise, return the built portfolio unchanged. Keys stay absent rather than being set to `undefined`.

### `lib/portfolioCsv.ts`

`DraftSeed` gains `carried?: CarriedBasis`. It is present only when the file supplied at least one surviving
`cost_basis` value or either realized line. Existing files therefore produce seeds identical to today's.

**Writing (`serializePortfolioCsv`).** This applies to shares-based portfolios only. The weight-based branch is unchanged.
- If `realizedGain` is present, the first line is `# realized_gain: ${String(realizedGain)}`.
- If `realizedGainIncomplete === true`, the next line is `# realized_gain_incomplete: true`.
- If **any** position has a `costBasis`:
  - the header is `ticker,shares,cost_basis`;
  - each holding row's third cell is `String(costBasis)`, or empty when absent;
  - the CASH row's third cell is empty.
- Otherwise the header stays `ticker,shares`, with two-cell rows.

A shares-based portfolio with no basis and no realized fields therefore serializes **byte-for-byte as today**.

**Reading (`parsePortfolioCsv`).**
- **Realized lines.** Among the *leading* comment lines (the ones the parser already skips before parsing):
  - `# realized_gain: <v>`: the value is trimmed and must be a finite `Number(v)`. Negative values are allowed.
    Otherwise return `failure('realized_gain must be a number', <that line's 1-based number>)`.
  - `# realized_gain_incomplete: true`: the value is trimmed, and exactly `true` sets the flag. Any other value is ignored.
  - Any other comment line is ignored, as today.
- **The `cost_basis` column**, found with `headerIndex(row, ['cost_basis'])`. It is valid in either mode.
  - For a holding row, a blank cell means no basis. Otherwise it must pass the file's existing
    `finitePositive`, or return `failure(\`Cost basis for ${ticker} must be a number greater than zero, or blank\`, row.line)`.
  - **The CASH row's `cost_basis` cell is ignored**, whatever it holds.
- `carried.costBasis` includes **surviving** tickers only. Tickers dropped as not in the Universe are left out.

### `NewPortfolioDialog.tsx`

- State: `const [carried, setCarried] = useState<CarriedBasis | undefined>(() => initialLoad?.ok ? initialLoad.seed.carried : undefined)`.
- `applySeed` also calls `setCarried(seed.carried)`.
- Both `buildDraftPortfolio` calls (`handleCreate` and `handleSave`) pass `carried` as the 7th argument.
- **Notice.** When `carried` is defined, render a `<p className="text-xs text-[var(--color-muted)]">` directly
  after the `importError` paragraph. Its text:
  `` `Average costs for ${n} ${n === 1 ? 'holding' : 'holdings'}${r ? ' and the realized gain' : ''} come with this file. They are kept if the portfolio is shares-based.` ``
  - `n = Object.keys(carried.costBasis ?? {}).length`
  - `r = carried.realizedGain !== undefined || carried.realizedGainIncomplete === true`
- **Import CSV in Edit preset.** The current structure is `{pristine ? (<import + preset select>) : presetEdit === undefined ? (<"Reopen…">) : null}`.
  In its final `null` branch, render the **same Import CSV control** (the existing `Tooltip` + `label` +
  hidden file `input` wired to `handleImport`), **without** the preset `<select>`. You may lift the control into a local
  `const` to avoid duplicating it.
- In `handleImport`, when `presetEdit?.initial` is non-null (editing an existing preset), keep the current
  `name` instead of taking the file's: `name: presetEdit?.initial ? name : (result.seed.name || nameFromFilename(file.name))`.
  Nothing else in `handleImport` changes.

## Out of scope

- Brokerage header aliases such as "Cost Basis", "Average Cost" or "Avg Cost": that's the next contract.
- Any basis input or column in the composer. The basis is edited on `/portfolios` (contract 0211).
- `DraftRow`, `summariseDraft`, `switchEntryMode`, `presetPreview`.
- The backend and the presets API: CSV is opaque text there.
- Changing the seeded BEC/Gunnar preset content. Coding agents never author an allocation (REBUILD.md).
- The weight-based serializer branch.

## Acceptance criteria

**`portfolioCsv.test.ts`: new `describe('cost basis in canonical CSV (contract 0212)')`.**

Use this literal fixture:

```ts
const WITH_BASIS: Portfolio = {
  id: 'b', name: 'Basis', updatedAt: '2026-11-30T00:00:00Z',
  cashDollars: 1000, cashWeight: 25,
  positions: [
    { ticker: 'AAPL', shares: 10, weight: 25, costBasis: 50.25 },
    { ticker: 'MSFT', shares: 20, weight: 25 },
    { ticker: 'GOOG', shares: 5, weight: 25, costBasis: 40 },
  ],
  realizedGain: -12.5,
  realizedGainIncomplete: true,
}
```

1. `serializePortfolioCsv(WITH_BASIS)` is exactly
   `'# realized_gain: -12.5\n# realized_gain_incomplete: true\nticker,shares,cost_basis\nAAPL,10,50.25\nMSFT,20,\nGOOG,5,40\nCASH,1000,\n'`.
2. The same portfolio without the realized keys serializes to exactly
   `'ticker,shares,cost_basis\nAAPL,10,50.25\nMSFT,20,\nGOOG,5,40\nCASH,1000,\n'`.
3. The same portfolio with no `costBasis` on any position and no realized keys serializes to exactly
   `'ticker,shares\nAAPL,10\nMSFT,20\nGOOG,5\nCASH,1000\n'`, which is today's format.
4. `parsePortfolioCsv(<criterion 1's string>, universe)`, using the file's existing `universe`, which holds AAPL, MSFT, GOOG and AMZN:
   - `seed.mode` is `'shares'`, and `seed.cash` is `'1000'`;
   - `seed.carried` equals `{ costBasis: { AAPL: 50.25, GOOG: 40 }, realizedGain: -12.5, realizedGainIncomplete: true }`.
5. `'ticker,shares,cost_basis\nAAPL,10,\nCASH,5,\n'`: `'carried' in seed` is `false`.
   `'ticker,shares\nAAPL,10\nCASH,5\n'`: `'carried' in seed` is `false`.
6. Each of these fails:
   - `'ticker,shares,cost_basis\nAAPL,10,abc\nCASH,5,\n'` returns
     `{ ok: false, error: 'Cost basis for AAPL must be a number greater than zero, or blank', line: 2 }`;
   - the same with `0` in place of `abc` fails the same way.
7. `'ticker,shares,cost_basis\nAAPL,10,50\nCASH,5,junk\n'` succeeds; the CASH cell is ignored.
8. `'# realized_gain: abc\nticker,shares\nAAPL,10\nCASH,5\n'` returns
   `{ ok: false, error: 'realized_gain must be a number', line: 1 }`.
9. `'ticker,shares,cost_basis\nAAPL,10,50\nZZZ,4,30\nCASH,5,\n'`:
   - `seed.carried` equals `{ costBasis: { AAPL: 50 } }`;
   - `dropped` lists ZZZ, as today.

**`presets.test.ts`: new `describe('cost basis round trip (contract 0212)')`**, using the file's existing
`pricedByTickerFor` (every last close is 100):

```ts
const BASIS_CSV = '# realized_gain: 250.75\nticker,shares,cost_basis\nXLK,184,201.5\nXLP,559,\nGLD,113,180.25\nCASH,292406.58,\n'
const BASIS_TICKERS = new Set(['XLK', 'XLP', 'GLD'])
```

10. Take the steps the existing BEC round-trip test takes:
    - parse `BASIS_CSV`;
    - `summariseDraft` with rows `id: row.ticker`;
    - `buildDraftPortfolio(…, 'x', '2026-11-30T00:00:00Z', original.seed.carried)`.

    The resulting portfolio:
    - is shares-based;
    - has XLK `costBasis` `201.5` and GLD `costBasis` `180.25`;
    - has `'costBasis' in XLP` `false`;
    - has `realizedGain` `250.75`;
    - has `'realizedGainIncomplete' in portfolio` `false`.

    Then `serializePortfolioCsv(portfolio)` is exactly `BASIS_CSV`. That is the preset re-save round trip.
11. Without the 7th argument, the same build produces no position with a `costBasis` key and no `realizedGain`
    key, as today.
12. A weight-mode build drops everything. Parse `'ticker,weight_pct,cost_basis\nXLK,60,201.5\nCASH,40\n'`, then build with
    `seed.carried`. `seed.carried` itself is `{ costBasis: { XLK: 201.5 } }`. The built portfolio:
    - is **not** shares-based;
    - has no `costBasis` key on any position;
    - has no `realizedGain` key.

**Whole suite and static checks.** Run from `frontend/`:

13. `awk 'length > 300' src/components/NewPortfolioDialog.tsx | wc -l` prints `4`, the planner-measured baseline:
    four existing long lines. `awk 'length > 300' src/lib/portfolioCsv.ts src/lib/portfolio.ts` prints nothing.
    If either check fails because of your edit, run `node /tmp/prettier3b/bin/prettier.cjs --print-width 120 --single-quote --no-semi --write`
    on **only** the offending file, and say so.
14. `npm run test` passes. **If an existing assertion has to change, stop and report `BLOCKED`, naming the test.**
    Criterion 3 exists precisely so that none should.
15. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
16. `npx oxlint src/components/NewPortfolioDialog.tsx src/lib/portfolioCsv.ts src/lib/portfolio.ts` prints nothing.
    The planner measured a clean baseline.
17. `grep -c "<Tooltip" src/components/NewPortfolioDialog.tsx` is the same before and after your edit, or 1 more if
    you duplicated the import control instead of lifting it into a `const`. Report both numbers.

**Planner-run render check.**

18. Open the composer, import a basis-bearing CSV, and confirm the notice renders. Then open Edit preset and
    confirm Import CSV is present.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied**, not only to an undecided
design question. Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/components/NewPortfolioDialog.tsx src/lib/portfolioCsv.ts src/lib/portfolio.ts
awk 'length > 300' src/components/NewPortfolioDialog.tsx | wc -l
awk 'length > 300' src/lib/portfolioCsv.ts src/lib/portfolio.ts
grep -c "<Tooltip" src/components/NewPortfolioDialog.tsx
```

## Tooltips

No new tooltip copy. The Import CSV control in Edit preset reuses the existing control's tooltip unchanged.

## Human verification — does Gunnar need to run anything?

**Run the frontend.** On your BEC portfolio, after entering a few Avg costs on `/portfolios`:

1. **Export CSV**, and open the file in a text editor. Check:
   - the header is `ticker,shares,cost_basis`;
   - the Avg costs are in the third column;
   - if you've sold anything, there is a `# realized_gain:` line at the top.
2. **Re-import it as a new portfolio.** The notice says how many Avg costs came with the file. After Create,
   Holdings shows the same Avg cost, Unrealized and Realized as the original.
3. **Update the preset from it.** Open the admin preset editor, choose **Edit** on the BEC preset, then
   **Import CSV** with that file and Save. The preset keeps its name.
4. **Create from the preset.** Make a new portfolio from the BEC preset. It arrives with the Avg costs and the realized gain.

## Open questions

None. If one arises, report `BLOCKED`.
