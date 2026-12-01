# Contract 0211 — Cost basis UI: edit Avg cost, show gains, preview realized gain on sale

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

For shares-based portfolios, three UI changes, all driven by new tested `lib` helpers:
- **`/portfolios`:** each holding's average cost per share is an editable cell.
- **Holdings tab:** shows Avg cost and unrealized gain per holding, plus a summary line with
  unrealized and realized totals.
- **Sell dialog:** previews the gain the sale will realize.

## Why

`REBUILD.md`, "Cost basis: average cost per share, kept current by every trade". Read the whole entry,
especially "Always optional", "entered in one place" and "Gains use the last close". Contracts 0209 and 0210
(in `contracts/done/`) built the data model; nothing displays it yet. The basis is **always optional**:
a blank cell means unknown, and every total must say how many holdings it covers rather than treating
unknown as zero.

## Files

Modify:
- `frontend/src/lib/portfolio.ts`:
  - `ValuedRow.costBasis`
  - `valuePortfolio` fills it in
  - four new helpers (Interface)
- `frontend/src/lib/portfolio.test.ts`: new tests (Acceptance criteria).
- `frontend/src/components/PositionsTable.tsx`:
  - the Avg cost column
  - a `CostBasisInput` component, local to this file
- `frontend/src/pages/PortfoliosPage.tsx`: the `onCostBasisChange` handler, passed to `PositionsTable`.
- `frontend/src/pages/analysis/HoldingsPage.tsx`: the Avg cost and Unrealized columns, and the summary line.
- `frontend/src/components/SellPositionDialog.tsx`: the realized-gain preview line.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

**Do not reformat existing code.** Coders have collapsed large TSX files into a few very long lines
before. Edit only the lines this work needs. Criterion 12 checks this.

## Interface

### `lib/portfolio.ts`

```ts
export interface ValuedRow {
  // ...existing fields unchanged...
  /** The position's saved average cost per share, or null when unknown (contract 0211). */
  costBasis: number | null
}
// valuePortfolio sets it to `position.costBasis ?? null`.

/** Parse the Avg cost field. Trimmed '' → { ok: true, value: null } (clears it). A finite number > 0 → that number.
 *  Anything else ('0', '-1', 'abc', 'NaN', 'Infinity') → { ok: false }. Use Number() on the trimmed text. */
export function parseCostBasis(raw: string): { ok: true; value: number | null } | { ok: false }

/** Set (number) or clear (null) one holding's average cost per share. Returns null when:
 *  the portfolio isn't shares-based (isSharesBased), the ticker isn't held, or basis is neither null
 *  nor a finite number > 0. Weights, shares and cash are untouched: no re-mark, no prices needed.
 *  Clearing removes the key; it never writes `costBasis: undefined`. */
export function withCostBasis(portfolio: Portfolio, ticker: string, basis: number | null): Portfolio | null

export interface HoldingGain {
  dollars: number
  percent: number
}

/** Unrealized gain on one holding at `price`. dollars = (price − costBasis) × shares, and
 *  percent = dollars / (costBasis × shares) × 100. Null when shares or costBasis is absent, or when
 *  price is null or not a finite number > 0. */
export function holdingGain(position: Position, price: number | null): HoldingGain | null

export interface PortfolioGains {
  /** Summed over the holdings where holdingGain is non-null; percent = Σdollars / Σ(costBasis × shares) × 100.
   *  Null when no holding qualifies. */
  unrealized: HoldingGain | null
  /** How many holdings the unrealized total includes. */
  counted: number
  /** portfolio.positions.length */
  holdings: number
  /** portfolio.realizedGain, or null when absent. */
  realized: number | null
  /** portfolio.realizedGainIncomplete === true */
  realizedIncomplete: boolean
}

/** Prices come from positionPrice(byTicker.get(ticker)): the last close, never the live quote. */
export function portfolioGains(portfolio: Portfolio, byTicker: Map<string, UniverseEntry>): PortfolioGains
```

### `PositionsTable.tsx`

- New required prop `onCostBasisChange: (ticker: string, basis: number | null) => void`.
- When `valued.cashFixed` is true, add an **Avg cost** column between Shares and Weight. When it
  is false, render the table exactly as today.
  - Each holding row gets a `CostBasisInput`. The Cash and Total rows get an empty `<td>` in that column.
  - The header is a plain `<th className={\`${TH} text-right\`}>Avg cost</th>`.
- `CostBasisInput` is a small component in this same file. Props:
  `{ ticker: string; costBasis: number | null; onCommit: (basis: number | null) => void }`.
  - `<input type="text" inputMode="decimal">` with `placeholder="—"`, right-aligned, `tabular-nums`, about `w-24`.
    Copy the cash editor's input classes on `PortfoliosPage.tsx`.
  - It keeps local text state, seeded with `costBasis === null ? '' : String(costBasis)`. It re-seeds
    whenever the `costBasis` prop changes, for example after Add updates it.
  - **It commits on blur and on Enter, never per keystroke.** It runs `parseCostBasis(text)`:
    - ok, and the value differs from `costBasis` → `onCommit(value)`;
    - ok and unchanged → do nothing;
    - not ok → reset the text to the seeded value.
  - Escape resets the text to the seeded value and blurs.
  - While the current text fails `parseCostBasis`, the border is `border-brand-negative`.
    Otherwise it uses the normal border.
  - It is wrapped in a `Tooltip` (copy below).

### `PortfoliosPage.tsx`

```ts
function handleCostBasisChange(ticker: string, basis: number | null): void {
  if (current === null) return
  const next = withCostBasis(current, ticker, basis)
  if (next !== null) persist(next)
}
```
Pass it as `onCostBasisChange` to `<PositionsTable>`. The handler doesn't depend on Universe
prices, so don't gate it on `universeState`.

### `HoldingsPage.tsx`

When `valued.cashFixed` is true (otherwise the page is unchanged):

- Add two header cells after **Shares**:
  - **Avg cost**, with a header tooltip;
  - **Unrealized**, with a header tooltip.
  Both are right-aligned and built like the existing Price header (a `Tooltip` around a `<span>`).
- Each holding row gets two cells:
  - **Avg cost:** `formatMoney(row.costBasis)`, or `—` (muted) when null.
  - **Unrealized:** from `holdingGain(position, positionPrice(universeByTicker.get(row.ticker)))`.
    When non-null, show `` `${formatSignedMoney(gain.dollars)} (${signedPercent(gain.percent)})` ``,
    coloured with the file's existing `signedColor(gain.dollars)`. When null, show `—` (muted).
  - `position` is the matching entry in `current.positions`.
- The CASH row gets two more muted `—` cells, in the same positions.
- `signedPercent(v)` is a local helper in this file: `` `${v > 0 ? '+' : ''}${formatPercent(v)}` ``.
- **Summary line.** Show it only when `universe.status === 'ready'`. It is a
  `<p className="text-sm mt-3">` directly after the table card and before `<PortfolioCharts>`, built from
  `const gains = portfolioGains(current, universeByTicker)`. Its text is the concatenation of:
  - `Unrealized: ` + (`gains.unrealized === null` ? `—` : `` `${formatSignedMoney(d)} (${signedPercent(p)})` ``)
  - + (`gains.unrealized !== null && gains.counted < gains.holdings` ? `` ` on ${gains.counted} of ${gains.holdings} holdings` `` : ``)
  - + (`gains.unrealized === null` ? ` (no holding has an avg cost yet)` : ``)
  - + ` · Realized: ` + `formatSignedMoney(gains.realized ?? 0)`
  - + (`gains.realizedIncomplete` ? ` (excludes sales of holdings with no avg cost)` : ``)

  It is plain text with no colour. Example: `Unrealized: +$1,234.56 (+8.20%) on 3 of 5 holdings · Realized: -$40.00`.

`formatSignedMoney` and `formatMoney` are exported from `lib/optimize.ts`, and `formatPercent` from `lib/format.ts`.

### `SellPositionDialog.tsx`

Directly after the existing "Sells …" `<p>`, and only when `sale.ok`:

```ts
const gain = saleGain(sale.sharesSold, held!.costBasis, price!)
```
- `gain !== null` → `<p className="text-sm mt-1">`, with the text
  `` `Realizes ${formatSignedMoney(gain)} against an average cost of ${formatMoney(held!.costBasis!)} per share.` ``
- `gain === null` → `<p className="text-sm mt-1 text-[var(--color-muted)]">`, with the text
  `` `No average cost is set for ${ticker}, so this sale's gain isn't added to realized gain.` ``

`saleGain` is already exported from `lib/portfolio.ts` (contract 0209).

## Out of scope

- The New Portfolio dialog, `summariseDraft`, `switchEntryMode`, `createPortfolio`: there is **no** basis
  input in the composer (decided, REBUILD.md).
- CSV import and export (`lib/portfolioCsv.ts`). Export dropping the basis is a known, accepted gap
  until that contract.
- `AddPositionForm`'s preview.
- Any other tab: Optimize, CAPM, Risk, Research, PDF.
- Showing gains on `/portfolios`. That page only gets the edit cell.
- Weight-based portfolios: no new UI at all.
- Changing any 0209/0210 helper or trade function.

## Acceptance criteria

**`portfolio.test.ts`: new `describe('cost basis UI helpers (contract 0211)')`.** Use the file's
existing `entry()` helper and these literal fixtures:

```ts
const GAINS: Portfolio = {
  id: 'gains', name: 'Gains', updatedAt: '2026-11-30T00:00:00Z',
  cashDollars: 100, cashWeight: 10,
  positions: [
    { ticker: 'AAA', shares: 10, weight: 30, costBasis: 50 },
    { ticker: 'BBB', shares: 20, weight: 30 },
    { ticker: 'CCC', shares: 5, weight: 30, costBasis: 50 },
  ],
  realizedGain: 12.5,
  realizedGainIncomplete: true,
}
const GAIN_PRICES = new Map([['AAA', entry(60)], ['BBB', entry(25)], ['CCC', entry(40)]])
```

1. `parseCostBasis`:
   - `''` and `'  '` → `{ ok: true, value: null }`
   - `'50'` → `{ ok: true, value: 50 }`
   - `' 12.5 '` → `{ ok: true, value: 12.5 }`
   - each of `'0'`, `'-1'`, `'abc'`, `'NaN'`, `'Infinity'` → `{ ok: false }`
2. `withCostBasis(GAINS, 'BBB', 30)`: BBB's `costBasis` is `30`, and every position's `weight` and
   `shares` are `toBe` the same as GAINS's, as are `cashDollars` and `cashWeight`.
   `realizedGain` is `12.5`.
3. `withCostBasis(GAINS, 'AAA', null)`: `'costBasis' in AAA` is `false`.
4. `withCostBasis` returns `null` in each of these cases:
   - ticker `'ZZZ'`;
   - basis `0`;
   - basis `Number.NaN`;
   - a weight-based portfolio, which is `GAINS` with the `cashDollars` key removed.
5. `holdingGain`:
   - `holdingGain({ ticker: 'AAA', shares: 10, weight: 30, costBasis: 50 }, 60)` → `{ dollars: 100, percent: 20 }`
     (`toBeCloseTo(…, 9)` on each);
   - → `null` with price `null`, with price `0`, with no `costBasis`, and with no `shares`.
6. `portfolioGains(GAINS, GAIN_PRICES)`:
   - `unrealized.dollars` ≈ `50`, and `unrealized.percent` ≈ `20 / 3`;
   - `counted` `2`, and `holdings` `3`;
   - `realized` `12.5`, and `realizedIncomplete` `true`.

   The arithmetic: AAA is +100 and CCC is −50, for a total of 50 on a cost of 750.
7. `portfolioGains` of GAINS with BBB and CCC removed, and the realized keys removed:
   - `unrealized.dollars` ≈ `100`, and `counted` `1`;
   - `realized` `null`, and `realizedIncomplete` `false`.

   Then with an empty `Map()`: `unrealized` `null`, and `counted` `0`.
8. `valuePortfolio(GAINS, GAIN_PRICES).rows.map((row) => row.costBasis)` equals `[50, null, 50]`.

**Whole suite and static checks.** Run from `frontend/` unless stated otherwise:

9. `npm run test` passes. **If an existing assertion has to change, stop and report `BLOCKED`, naming the test.**
10. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
11. `npx oxlint src/components/PositionsTable.tsx src/pages/PortfoliosPage.tsx src/pages/analysis/HoldingsPage.tsx src/components/SellPositionDialog.tsx src/lib/portfolio.ts`
    prints no warnings or errors. The planner checked that these files are clean today.
12. `awk 'length > 300' src/components/PositionsTable.tsx src/pages/PortfoliosPage.tsx src/pages/analysis/HoldingsPage.tsx src/components/SellPositionDialog.tsx src/lib/portfolio.ts`
    prints nothing. The planner checked that it prints nothing today. If it prints anything, run
    `node /tmp/prettier3b/bin/prettier.cjs --print-width 120 --single-quote --no-semi --write <file>` on **only** the
    offending file, and re-check.
13. `grep -c "<Tooltip" src/components/PositionsTable.tsx` prints `3`: the two existing ones plus the one around
    `CostBasisInput`. The Avg cost header is a plain `<th>`, with no tooltip. `grep -c "title=" src/components/PositionsTable.tsx`
    prints `0`. The planner measured the baseline at `2` and `0`.
14. `grep -n "costBasis: undefined" src/lib/portfolio.ts` prints nothing.

**Planner-run render checks.** Coders do not run these. I run them myself during the audit, with a
shares-based fixture that has a basis on some holdings:

15. Holdings tab:
    - it renders the Avg cost and Unrealized headers and the summary line;
    - it throws no exception.
16. `/portfolios`:
    - it renders an Avg cost input per holding;
    - an input left blank shows the `—` placeholder.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied**, not only to an undecided
design question. If a criterion contradicts another or the code as it stands, stop and say which. Do not find
a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines
plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/components/PositionsTable.tsx src/pages/PortfoliosPage.tsx src/pages/analysis/HoldingsPage.tsx src/components/SellPositionDialog.tsx src/lib/portfolio.ts
awk 'length > 300' src/components/PositionsTable.tsx src/pages/PortfoliosPage.tsx src/pages/analysis/HoldingsPage.tsx src/components/SellPositionDialog.tsx src/lib/portfolio.ts
grep -c "<Tooltip" src/components/PositionsTable.tsx
grep -c "title=" src/components/PositionsTable.tsx
grep -n "costBasis: undefined" src/lib/portfolio.ts
```

## Tooltips — required for any contract adding interactive elements

Use `Tooltip`, never `title`. Exact copy:

- **Avg cost input** (`PositionsTable`):
  `Your average cost per share, in dollars. Optional — leave blank if unknown. Press Enter or click away to save; buys through Add update it automatically.`
- **Avg cost header** (Holdings):
  `Your average cost per share. Set or change it on the Portfolios page; blank means unknown.`
- **Unrealized header** (Holdings):
  `Gain or loss on shares still held: (last close − avg cost) × shares, and as a percent of their cost. Uses the last close, like Weight %, not the live price.`

## Human verification — does Gunnar need to run anything?

**Run the frontend and look at it**, at desktop width, on one of your shares-based portfolios:

1. On `/portfolios`, type an Avg cost on two holdings and leave the rest blank. Press Enter on one,
   and click away from the other. Reload the page: both values are kept.
2. Type `abc` in a cell: the border turns red, and clicking away restores the old value. Clear a cell
   and click away: it goes back to `—`.
3. Open **Analyze portfolio → Holdings**. The two new columns show values for those two holdings
   only, and the summary says "on 2 of N holdings".
4. Sell part of a holding that has an Avg cost. The dialog previews "Realizes …". After you confirm,
   Holdings' Realized changes by that amount.
5. Export CSV and re-import it: the Avg cost is **gone**. That is the known gap until the CSV contract,
   not a bug in this one.

## Open questions

None. If one arises, report `BLOCKED` and do not resolve it yourself.
