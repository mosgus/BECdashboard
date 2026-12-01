# Contract 0209 — Cost basis: data model and trade rules

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

Shares-based positions carry an average cost per share, and portfolios carry a running realized gain.
Every existing trade path (Add/buy, Sell, Remove, Optimize/CAPM Apply), along with storage and re-marking,
maintains those fields according to fixed rules. No UI changes.

## Why

`REBUILD.md`, "Cost basis: average cost per share, kept current by every trade" (decided 2026-11-30).
Read that entry before starting; it carries the rule table this contract implements.

A cost-basis field the user types in is only correct until the app makes its first trade. The app
changes share counts in five places, and each one must keep the basis correct or the number becomes
silently wrong. This contract is those rules and nothing else. A later contract adds the inputs and
gain columns.

## Files

Modify:
- `frontend/src/lib/portfolio.ts`: the new fields on `Position`/`Portfolio`, validation, the four new helpers, and the trade functions listed below.
- `frontend/src/lib/portfolioStore.ts`: `savePortfolio` keeps the new fields; `normaliseStoredPortfolio` strips invalid values.
- `frontend/src/lib/optimize.ts`: `applyPlan` applies the basis and realized rules.
- `frontend/src/lib/portfolio.test.ts`, `frontend/src/lib/optimize.test.ts`, `frontend/src/lib/portfolioStore.test.ts`: the new tests below.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. `lib/capm.ts`'s `capmApplyPlan` delegates to `applyPlan` and
needs no change.

**`reference files/` is read-only and never belongs on a file list.**

## Interface

### Types (`lib/portfolio.ts`)

```ts
export interface Position {
  ticker: string
  weight: number
  shares?: number
  /** Average cost per share in dollars (contract 0209). Absent = unknown — never 0, never a stand-in. */
  costBasis?: number
}

export interface Portfolio {
  // ...existing fields unchanged...
  /** Running realized gain in dollars from sales at a known basis (contract 0209). May be negative. */
  realizedGain?: number
  /** Set once any sale of shares with an unknown basis has happened; `realizedGain` excludes it. */
  realizedGainIncomplete?: true
}
```

### Helpers (`lib/portfolio.ts`, all exported, all pure)

```ts
/** Average cost per share after buying `bought` shares at `price` on top of `held` shares.
 *  held === 0 → price. heldBasis undefined (and held > 0) → undefined. Otherwise the weighted average
 *  (held × heldBasis + bought × price) / (held + bought). */
export function basisAfterBuy(held: number, heldBasis: number | undefined, bought: number, price: number): number | undefined

/** Dollar gain from selling `sold` shares at `price`: (price − basis) × sold. Null when basis is undefined. */
export function saleGain(sold: number, basis: number | undefined, price: number): number | null

/** Record one sale on the portfolio. A number adds to realizedGain (absent counts as 0).
 *  null leaves realizedGain as it was (absent stays absent) and sets realizedGainIncomplete: true. */
export function recordSale(portfolio: Portfolio, gain: number | null): Portfolio

/** The portfolio's realizedGain / realizedGainIncomplete keys, each present only when set on the input.
 *  For functions that build a Portfolio as an object literal. */
export function realizedFields(portfolio: Portfolio): Pick<Portfolio, 'realizedGain' | 'realizedGainIncomplete'>
```

**Absent means absent.** An unknown basis is a missing key, not `costBasis: undefined`. The tests
check this with `'costBasis' in position`, which is `true` for a key holding `undefined`. The same
applies to `realizedGain` and `realizedGainIncomplete`. Build objects with conditional spreads, as
`savePortfolio` already does for `cashDollars`.

### Validation (`lib/portfolio.ts`)

- `isValidCurrentPosition` additionally requires `costBasis` to be absent or a finite number `> 0`.
- `isValidCurrentPortfolio` additionally requires `realizedGain` to be absent or finite, and
  `realizedGainIncomplete` to be absent or exactly `true`.

### Storage (`lib/portfolioStore.ts`)

- `normaliseStoredPortfolio` runs **before** validation. It must remove three things:
  - each position's `costBasis` that is not a finite number `> 0`;
  - a `realizedGain` that is not a finite number;
  - a `realizedGainIncomplete` that is not exactly `true`.

  The portfolio itself is kept. This matters: `listPortfolios` *drops* records that fail validation,
  so without this step one bad field would make a whole portfolio vanish from the list. Positions that
  are not objects are left as they are, so validation rejects them as it does today.
- `savePortfolio`'s `stamped` literal gains `...realizedFields(portfolio)`. Positions pass through as
  they are, so `costBasis` survives.

### Trade rules

| function | rule |
|---|---|
| `addPositionBuying`, held ticker | `costBasis = basisAfterBuy(oldShares, oldBasis, shares, price)`. Key absent when that returns undefined |
| `addPositionBuying`, new ticker | the position passed to `addPositionDiluting` carries `costBasis: price` |
| `sellPositionWeight`, partial | `costBasis` unchanged; `recordSale(…, saleGain(sharesSold, costBasis, price))` |
| `removePositionSelling` (full sale) | `recordSale(…, saleGain(position.shares, costBasis, price))` |
| `sellPositionWeight`, full | delegates to `removePositionSelling` as today. **Record the sale once, not twice** |
| `removePositionToCash` | no sale price → realized fields **untouched**, but preserved |
| `remarkPortfolio`, `withCashDollars`, `addPositionDiluting` | realized fields preserved; positions' `costBasis` preserved |
| `applyPlan`, `sharesMode === 'recomputed'` | per kept ticker: new > old shares → `basisAfterBuy(old, basis, new − old, close)`; new < old → basis unchanged, record `saleGain(old − new, basis, close)`; equal → unchanged. Each **removed** ticker records `saleGain(oldShares, basis, close)`. Existing realized fields carry through |
| `applyPlan`, `'cleared'` / `'none'` | no position has a `costBasis` key in the result; realized fields carry through |

`close` in `applyPlan` is the `prices[ticker]` it already builds from `lastCloseByTicker`.

**Literal constructors: add `...realizedFields(portfolio)`, do not convert them to `{ ...portfolio }`.**
`remarkPortfolio`, `addPositionDiluting`, `removePositionToCash` and `applyPlan` build their result as a
literal. `addPositionDiluting` and `removePositionToCash` *intentionally* drop `cashDollars`. The 0131
no-price fallback relies on `removePositionToCash` turning a shares-based portfolio into a weight-based
one. A blanket spread would silently undo that.

## Out of scope

- Any UI: no basis input, no gain column, no Sell-dialog line. That is the next contract.
- CSV import and export of the basis (`lib/portfolioCsv.ts`). That waits on a real brokerage file.
- `createPortfolio` / `summariseDraft` / `NewPortfolioDialog`. New portfolios start with no basis.
- `migrateLegacyPortfolio`. Legacy portfolios have no basis.
- Unrealized gain helpers. The UI contract adds them next to their only consumer.
- Dividends, splits, tax lots, FIFO, a trade log. All deliberately excluded, see REBUILD.md.
- Refactoring any trade function beyond threading these fields through it.

## Acceptance criteria

Fixtures below are literal; use them as written. Float results use `toBeCloseTo(x, 9)` unless
stated otherwise. Where a value is exact by construction (`50`, `40`), `toBe` is used.

**`portfolio.test.ts`: new `describe('cost basis (contract 0209)')`**, with prices AAA 60, BBB 25,
CCC 40 via the file's existing `entry()` helper:

```ts
const BASIS: Portfolio = {
  id: 'basis', name: 'Basis', updatedAt: '2026-11-30T00:00:00Z',
  cashDollars: 1000,
  cashWeight: 1000 / 2100 * 100,
  positions: [
    { ticker: 'AAA', shares: 10, weight: 600 / 2100 * 100, costBasis: 50 },
    { ticker: 'BBB', shares: 20, weight: 500 / 2100 * 100 },
  ],
}
```

1. `addPositionBuying(BASIS, 'AAA', 10, …)`: AAA `costBasis` ≈ `55`, AAA shares `20`.
2. `addPositionBuying(BASIS, 'BBB', 4, …)`: `'costBasis' in BBB` is `false`.
3. `addPositionBuying(BASIS, 'CCC', 5, …)`: CCC `costBasis` `toBe(40)`.
4. `sellPositionWeight(BASIS, 'AAA', 300 / 2100 * 100, …)`: `soldAll` false, AAA `costBasis` `toBe(50)`,
   `realizedGain` ≈ `50` (`toBeCloseTo(50, 6)`), `'realizedGainIncomplete' in portfolio` false.
5. `removePositionSelling(BASIS, 'AAA', …)`: `realizedGain` ≈ `100`.
6. `sellPositionWeight(BASIS, 'AAA', Number.POSITIVE_INFINITY, …)`: `realizedGain` ≈ `100` (not 200).
7. `removePositionSelling(BASIS, 'BBB', …)`: `'realizedGain' in portfolio` false, `realizedGainIncomplete` `toBe(true)`.
8. `removePositionSelling({ ...BASIS, realizedGain: 25 }, 'AAA', …)`: `realizedGain` ≈ `125`.
9. A loss: BASIS with AAA `costBasis: 70`, then `removePositionSelling(…, 'AAA', …)`: `realizedGain` ≈ `-100`.
10. Preservation. With `P = { ...BASIS, realizedGain: 25, realizedGainIncomplete: true }`, each of these results has
    `realizedGain` `toBe(25)` and `realizedGainIncomplete` `toBe(true)`:
    - `remarkPortfolio(P, …)`
    - `withCashDollars(P, 500, …)`
    - `addPositionDiluting(P, { ticker: 'CCC', weight: 1 })`
    - `removePositionToCash(P, 'BBB')`

    `remarkPortfolio`'s AAA keeps `costBasis` `50`.
11. Validation: `isValidCurrentPortfolio` is `false` for BASIS with AAA `costBasis: 0`, with AAA `costBasis: -1`,
    and with `realizedGain: Number.NaN`; it is `true` for BASIS as written.
12. Helpers directly:
    - `basisAfterBuy(0, undefined, 5, 40)` → `40`
    - `basisAfterBuy(10, undefined, 5, 40)` → `undefined`
    - `saleGain(5, undefined, 60)` → `null`
    - `saleGain(5, 50, 60)` → `50`

**`optimize.test.ts`: new `describe('applyPlan cost basis (contract 0209)')`:**

```ts
const APPLY_BASIS: Portfolio = {
  id: 'apply-basis', name: 'Apply basis', updatedAt: '2026-11-30T00:00:00Z',
  cashDollars: 0, cashWeight: 0,
  positions: [
    { ticker: 'AAA', shares: 10, weight: 600 / 1100 * 100, costBasis: 50 },
    { ticker: 'BBB', shares: 20, weight: 500 / 1100 * 100, costBasis: 30 },
  ],
}
const BASIS_CLOSES = new Map<string, number | null>([['AAA', 60], ['BBB', 25]])
const HALF = { tickers: ['AAA', 'BBB'], target_weights: { AAA: 0.5, BBB: 0.5 }, feasible: true }
const ALL_AAA = { tickers: ['AAA', 'BBB'], target_weights: { AAA: 1, BBB: 0 }, feasible: true }
```

13. `applyPlan(APPLY_BASIS, HALF, BASIS_CLOSES)`:
    - AAA `costBasis` `toBe(50)`
    - BBB `costBasis` ≈ `650 / 22`
    - `realizedGain` ≈ `25 / 3`
14. `applyPlan(APPLY_BASIS, ALL_AAA, BASIS_CLOSES)`: `removed` equals `['BBB']`, AAA `costBasis` ≈ `600 / 11`,
    `realizedGain` ≈ `-100`.
15. `applyPlan({ ...APPLY_BASIS, realizedGain: 10 }, HALF, BASIS_CLOSES)`: `realizedGain` ≈ `10 + 25 / 3`.
16. APPLY_BASIS with AAA's `costBasis` key removed, then `HALF`:
    - `'costBasis' in AAA` is false
    - `'realizedGain' in portfolio` is false
    - `realizedGainIncomplete` `toBe(true)`
    - BBB `costBasis` ≈ `650 / 22`
17. `'cleared'` mode, with
    `{ id: 'c', name: 'C', updatedAt: '2026-11-30T00:00:00Z', cashWeight: 0, realizedGain: 25, positions: [{ ticker: 'AAA', shares: 10, weight: 50, costBasis: 50 }, { ticker: 'BBB', weight: 50 }] }`
    and `HALF`:
    - `sharesMode` is `'cleared'`
    - no result position has a `costBasis` key
    - `realizedGain` `toBe(25)`

**`portfolioStore.test.ts`: new `describe('cost basis storage (contract 0209)')`**, using the file's
existing `stubStorage`:

18. `savePortfolio` of a valid portfolio holding `{ ticker: 'AAPL', weight: 100, shares: 2, costBasis: 50 }`, with
    `cashWeight: 0`, `cashDollars: 0`, `realizedGain: 12.5` and `realizedGainIncomplete: true`. Parse the JSON passed
    to `setItem`: it contains `costBasis: 50`, `realizedGain: 12.5` and `realizedGainIncomplete: true`.
19. Stored as `{ ...storedPortfolio(0), positions: [{ ticker: 'AAPL', weight: 100, shares: 2, costBasis: 0 }], realizedGain: null, realizedGainIncomplete: false }`.
    Then `listPortfolios()`:
    - returns exactly one portfolio
    - its position has no `costBasis` key
    - the portfolio has neither `realizedGain` nor `realizedGainIncomplete` key
20. The same with `costBasis: '50'` (a string): the portfolio is listed and the position has no `costBasis` key.
    With `costBasis: 50`, the key is kept, with value `50`.

**Whole suite:**

21. `npm run test` passes in full. **If an existing assertion has to change for the suite to pass, stop
    and report `BLOCKED`, naming the test.** Nothing in this contract should alter existing behaviour for
    portfolios without the new fields.
22. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
23. `grep -n "costBasis: undefined\|realizedGain: undefined\|realizedGainIncomplete: undefined" frontend/src/lib/*.ts`
    prints nothing.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied**, not only to an undecided
design question. If a criterion above contradicts another one or the code as it stands, stop and say
which one. Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output, failures included:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
grep -n "costBasis: undefined\|realizedGain: undefined\|realizedGainIncomplete: undefined" src/lib/*.ts
```

In the report, list the files you edited, and the names of the new tests by criterion number.

## Human verification — does Gunnar need to run anything?

**Nothing to run.** This contract has no visible surface. One side effect becomes real at once: buying
a *new* ticker through Add on a shares-based portfolio now stores its basis (the last close). Nothing
displays it until the UI contract lands.

## Open questions

None expected. If one arises, report `BLOCKED` and do not resolve it yourself.
