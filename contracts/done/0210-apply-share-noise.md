> ## ⚠ REVISED 2026-11-30 — re-read this file before executing
> The first run was correctly `BLOCKED`: the executor prompt forbade editing any unlisted file, yet
> required setting this contract's `Status:`. Both the prompt and the Files section now allow the
> `Status:` line and nothing else. **The implementation spec, fixture, and criteria are unchanged.**
> Do not alter them in response to this banner.

# Contract 0210 — Apply: ignore float-noise share changes in cost-basis accounting

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`applyPlan` stops treating a share change of float-noise size as a buy or a sale for cost-basis and
realized-gain accounting.

## Why

Contract 0209 (accepted, in `contracts/done/`) has `applyPlan` compare new and old shares with exact
`>` / `<`. Applying a holding at its *own* current weight recomputes shares as
`fraction × sizedValue / close`, which lands about 1e-16 relative off the original. Optimize holds pinned
holdings at their current weight, so this happens on ordinary Applys. A noise "sale" of a holding with
an unknown basis sets `realizedGainIncomplete: true`, and that flag never clears, so float noise would
permanently mark the realized total as incomplete. See `contracts/done/0209-cost-basis-model.report.md`.

## Files

Modify:
- `frontend/src/lib/optimize.ts`: add the constant below, and use it in `applyPlan`'s recomputed branch.
- `frontend/src/lib/optimize.test.ts`: add the tests below to the existing `describe('applyPlan cost basis (contract 0209)')` block.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

## Interface

In `lib/optimize.ts`, next to `APPLY_MIN_FRACTION`:

```ts
/** A recomputed share count within this fraction of the old one is the same holding, not a trade (contract 0210). */
export const SHARE_NOISE = 1e-9
```

In `applyPlan`'s recomputed branch, the current code is:

```ts
let costBasis = position.costBasis
if (shares > oldShares) costBasis = basisAfterBuy(oldShares, position.costBasis, shares - oldShares, close)
else if (shares < oldShares) sales.push(saleGain(oldShares - shares, position.costBasis, close))
```

Change it to skip both branches when `Math.abs(shares - oldShares) <= SHARE_NOISE * oldShares`. In that
case the basis stays as it is and no sale is recorded.

**The saved `shares` value stays the computed `shares`, exactly as today.** Do not snap it to
`oldShares`. Only the accounting changes. Removed tickers are unaffected: removal is always a real sale.

## Out of scope

- Any other trade function: Add, Sell and Remove are user-sized and keep exact arithmetic.
- Snapping or rounding share counts.
- Any change to `cashSplit`, sizing, or weights.

## Acceptance criteria

Add this fixture inside the `applyPlan cost basis (contract 0209)` describe, exactly as written. The
target weights are each holding's own current share of invested value, so the plan is a no-op up to
float noise:

```ts
const INVESTED = 13.7 * 187.31 + 41.25 * 52.07 + 7.333 * 412.66 + 120.5 * 23.19 + 3.9 * 901.4
const NOOP_CLOSES = new Map<string, number | null>([['AAA', 187.31], ['BBB', 52.07], ['CCC', 412.66], ['DDD', 23.19], ['EEE', 901.4]])
const NOOP_POSITIONS: Portfolio['positions'] = [
  { ticker: 'AAA', shares: 13.7, weight: 13.7 * 187.31 / INVESTED * 100 },
  { ticker: 'BBB', shares: 41.25, weight: 41.25 * 52.07 / INVESTED * 100 },
  { ticker: 'CCC', shares: 7.333, weight: 7.333 * 412.66 / INVESTED * 100 },
  { ticker: 'DDD', shares: 120.5, weight: 120.5 * 23.19 / INVESTED * 100 },
  { ticker: 'EEE', shares: 3.9, weight: 3.9 * 901.4 / INVESTED * 100 },
]
const NOOP_PORTFOLIO: Portfolio = {
  id: 'noop', name: 'No-op', updatedAt: '2026-11-30T00:00:00Z', cashDollars: 0, cashWeight: 0,
  positions: NOOP_POSITIONS,
}
const NOOP_RESPONSE = {
  tickers: ['AAA', 'BBB', 'CCC', 'DDD', 'EEE'],
  target_weights: {
    AAA: 13.7 * 187.31 / INVESTED, BBB: 41.25 * 52.07 / INVESTED, CCC: 7.333 * 412.66 / INVESTED,
    DDD: 120.5 * 23.19 / INVESTED, EEE: 3.9 * 901.4 / INVESTED,
  },
  feasible: true,
}
```

Call `applyPlan(…, NOOP_RESPONSE, NOOP_CLOSES)` with no fourth argument.

1. **The fixture really exercises noise.** For `NOOP_PORTFOLIO`, at least one result position's `shares`
   is `!==` its input `shares`. The planner checked this against `applyPlan`'s arithmetic: BBB, DDD and
   EEE come back about 1e-16 relative low. If this assertion fails, the fixture is wrong, not the code:
   report `BLOCKED` and do not adjust the fixture.
2. **Unknown basis: no incomplete flag.** For `NOOP_PORTFOLIO` (no position has a basis):
   `'realizedGainIncomplete' in portfolio` is `false`, and `'realizedGain' in portfolio` is `false`.
3. **Known basis: no realized gain and the basis is unchanged.** Give every position `costBasis: 100`
   (`NOOP_POSITIONS.map((position) => ({ ...position, costBasis: 100 }))`). Then
   `'realizedGain' in portfolio` is `false`, and every result position's `costBasis` is `toBe(100)`.
4. **Real trades still count.** The existing 0209 tests 13–17 pass unchanged.
5. `npm run test` passes in full. **If an existing assertion has to change, stop and report `BLOCKED`,
   naming the test.**
6. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied**, not only to an undecided
design question. Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines
plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
grep -n "SHARE_NOISE" src/lib/optimize.ts
```

## Human verification — does Gunnar need to run anything?

**Nothing to run.** This contract has no visible surface.

## Open questions

None. If one arises, report `BLOCKED`.
