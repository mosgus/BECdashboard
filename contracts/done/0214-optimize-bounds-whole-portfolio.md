# Contract 0214 — Historical Optimize: Min/Max weight mean shares of the whole portfolio; two-decimal weights

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

This contract makes four changes to Historical Optimize:

1. **Min/Max weight become shares of the whole portfolio (cash included).** That is the basis the trade table shows. The app translates them into invested-money limits for each run.
2. **A run goes stale when Cash to deploy moves.** If the cash slider moves after a run in a way that changes that translation, the run is marked out of date and Apply is blocked.
3. **A visible note shows the translation.** It appears under the sliders.
4. **Two decimals in the weight tables.** Weight and change columns in the Optimize and CAPM tables show two decimals.

## Why

Gunnar's report (2026-12-01) was that Min weight was set to 5%, but the table showed 2.8% for SETM, XLK, MS, SMFG and VRT. The planner checked:
- **The optimizer obeyed the 5%.** SETM's optimized value, $18,937.45, is exactly **5.000%** of invested value ($378,749.00).
- **The table shows a different basis.** `portfolioShareRows` displays weights as a share of the *whole* portfolio, including 44.8% cash. So 5% × 55.2% = 2.76%, which displays as "2.8%".
- **The backend is correct.** `optimize_run.py` applies `min_weight`/`max_weight` to the invested sleeve.

**Decision (Gunnar, 2026-12-01): Min/Max weight are shares of the whole portfolio.** The frontend converts
them: invested-money limit = setting ÷ (100 − cash after deploy). See `REBUILD.md`, "Historical Optimize: Min/Max weight are
whole-portfolio shares".

The same report surfaced a precision problem. SETM moved from 2.74% to 2.78% (+$279.39), but it displayed as
`2.7% → 2.8%`, `0.0 pp`. The change column was right; one decimal is too coarse for this table.

**The cash slider is applied after the run** (`applyPlan` and `portfolioShareRows` use the live `cashAfter`). Its
tooltip says "No re-run needed". Once bounds depend on cash, that is only true when no bound is active.

**Research's Compare is out of scope.** It overrides `max_weight`/`min_weight` itself (`lib/research.ts`), and
has its own settings.

## Files

Modify:
- `frontend/src/lib/optimize.ts`:
  - `buildOptimizeRequest` gains a 4th parameter;
  - new `cashAffectsBounds` and `boundsNote`;
  - `formatWeight` and `formatChangePp` gain a `decimals` parameter;
  - `pinnedBannerLines` gains an `equityPct` parameter.
- `frontend/src/lib/optimize.test.ts`: new tests.
- `frontend/src/pages/analysis/OptimizePage.tsx`: the wiring described below.
- `frontend/src/pages/analysis/outlook/CapmSection.tsx`: weight and change cells pass `2`. Nothing else changes.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

**Do not reformat existing code.** Edit only the lines this work needs. Criterion 12 checks this.

## Interface

### `lib/optimize.ts`

```ts
export function buildOptimizeRequest(portfolio: Portfolio, settings: OptimizeSettings, basis?: TradeBasis, cashAfterPct?: number): OptimizeRequest
```
**When `cashAfterPct` is omitted, the output is exactly as today.** `lib/research.ts` relies on that. When it is given:
- `equity = 100 - cashAfterPct`. If `!(equity > 0)`, behave as if it were omitted.
- `max_weight = Math.min(1, settings.maxWeightPct / equity)`
- `min_weight = settings.allowShort ? 0 : settings.minWeightPct / equity`
- Every other field is unchanged. In particular, `max_short` stays `settings.maxShortPct / 100`.

```ts
/** True when a Min or Max weight is in force, so the cash level changes what the optimizer receives. */
export function cashAffectsBounds(settings: OptimizeSettings): boolean
// = (!settings.allowShort && settings.minWeightPct > 0) || settings.maxWeightPct < 100

/** A sentence explaining the translation, or null when there is nothing to explain. */
export function boundsNote(settings: OptimizeSettings, cashAfterPct: number): string | null
```
`boundsNote` returns `null` when `!cashAffectsBounds(settings)` or `!(cashAfterPct > 0)`. Otherwise, with
`equity = 100 - cashAfterPct`, it builds a list `parts`:
- if `!settings.allowShort && settings.minWeightPct > 0`, push `` `${(settings.minWeightPct / equity * 100).toFixed(1)}% min` ``;
- if `settings.maxWeightPct < 100`, push `` `${Math.min(100, settings.maxWeightPct / equity * 100).toFixed(1)}% max` ``.

It then returns:
`` `Min and Max weight are shares of the whole portfolio. With ${cashAfterPct.toFixed(1)}% in cash, the optimizer applies them to the invested money as ${parts.join(' and ')}.` ``

```ts
export function formatWeight(fraction: number, decimals: 1 | 2 = 1): string
export function formatChangePp(fraction: number, decimals: 1 | 2 = 1): string
```
With `decimals === 1`, the output is byte-for-byte as today. With `2`, both functions round to two decimals of a percent:
- **Rounding:** `Math.round(fraction * 10000) / 100`.
- **Zero:** a rounded zero gives `'0.00%'` or `'0.00 pp'` (never `-0.00`).
- **Otherwise:** the same shapes as today, with `toFixed(2)`.

```ts
export function pinnedBannerLines(pinned: PinnedHolding[], maxWeightPct: number, equityPct: number = 100): string[]
```
The `held at its current …` figure becomes `formatWeight(holding.weight * equityPct / 100)`. `holding.weight` is a
share of the invested sleeve, so this converts it to the whole portfolio. When `equityPct` is omitted, the output is exactly as today.

### `OptimizePage.tsx`

- **Run state.** The `ready` variant of `RunState` gains `cashDeployPct: number` and `cashAfter: number`. Both are
  captured in `handleRun` at the moment of the run.
- **`handleRun`** calls `buildOptimizeRequest(current, requestSettings, basis, cashAfter)`. Here `cashAfter` is the page's
  existing value computed from the live `cashDeployPct`.
- **Under the Min weight slider,** render `boundsNote(settings, cashAfter)` when it is non-null, as
  `<p className="mt-1 text-xs text-[var(--color-muted)]">…</p>`.
  - These are the live settings and the live `cashAfter`.
  - The note sits after the Min weight `<input>`, inside the same `<div>`.
- **Under the run error.** When `run.status === 'error'` and `boundsNote(settings, cashAfter)` is non-null, render the same muted `<p>` after the
  existing error paragraph. Backend errors quote the translated invested-money numbers (for example "min_weight (9.1%) × N (8)"), and the note explains them.
- **`OptimizeResults`** receives two new props, `runCashDeployPct: number` and `runCashAfter: number`. It computes:
  ```ts
  const cashStale = runCashDeployPct !== cashDeployPct && cashAffectsBounds(settings)
  ```
  `settings` here is the run's settings.
  - **When `cashStale`:**
    - render `<p className="text-sm text-[var(--color-muted)]">Cash to deploy has changed since this run, and Min/Max weight depend on it. Run it again before applying.</p>`
      directly after the existing "Settings have changed…" paragraph;
    - **disable Apply to portfolio**, with Apply tooltip `Run again first: Cash to deploy changed, which changes how Min/Max weight apply.`
  - **Apply tooltip precedence:** `applied` first (existing), then `cashStale`, then `!plan.ok` (existing), then the default (existing).
  - **The Apply button's `disabled`** becomes `applied || cashStale || !plan.ok`.
- **Cash to deploy slider tooltip.** When `cashAffectsBounds(liveSettings)`, the last sentence "No re-run needed." becomes
  "Min/Max weight depend on cash, so a change needs a re-run." Otherwise the copy is unchanged.
- **Pinned banner.** `pinnedBannerLines(response.pinned, settings.maxWeightPct, 100 - runCashAfter)`.
- **Weight tables.**
  - Every `formatWeight(row.current)`, `formatWeight(row.target)` and `formatChangePp(row.change)` call in the two weight/trade tables passes `2`.
  - The Cash-row helpers (`formatWeight(cashWeight / 100)`, `formatWeight(cashAfter / 100)`, `formatChangePp((cashAfter - cashWeight) / 100)`) also pass `2`.
  - `lib/optimize.ts`'s metric formatting (around line 413) is **not** changed.

### `CapmSection.tsx`

Pass `2` to the five existing `formatWeight`/`formatChangePp` calls on rows (lines ~672, 689, 690, 749, 752). Nothing else changes.

## Out of scope

- The backend. It is correct; it receives invested-money bounds as it always has.
- Research's Compare (`lib/research.ts`, `PortfolioSection.tsx`).
- `max_short` translation.
- CAPM bounds. CAPM shows invested-sleeve weights, so its bounds and table already agree.
- `optimizeCsv` and the CSV number format.
- The existing "Settings have changed" behaviour, which warns but does not block Apply. Leave it as is.
- Slider ranges and defaults.

## Acceptance criteria

**`optimize.test.ts`: new `describe('whole-portfolio bounds and two-decimal weights (contract 0214)')`.** Use any existing
two-holding test portfolio from the file as `P`:

1. `buildOptimizeRequest(P, { ...DEFAULT_SETTINGS, minWeightPct: 5, maxWeightPct: 20 }, undefined, 44.8)`:
   - `min_weight` ≈ `5 / 55.2`;
   - `max_weight` ≈ `20 / 55.2`;

   both with `toBeCloseTo(…, 12)`.
2. The same settings with `cashAfterPct` `0`: `min_weight` `toBe(0.05)` and `max_weight` `toBe(0.2)`. The same settings with the 4th
   argument omitted give the same result.
3. `{ ...DEFAULT_SETTINGS, maxWeightPct: 60 }` with `44.8`: `max_weight` `toBe(1)` (capped).
4. `{ ...DEFAULT_SETTINGS, allowShort: true, minWeightPct: 5 }` with `44.8`: `min_weight` `toBe(0)`.
5. `cashAffectsBounds` returns:
   - `DEFAULT_SETTINGS` → `false`;
   - `minWeightPct: 5` → `true`;
   - `maxWeightPct: 90` → `true`;
   - `{ allowShort: true, minWeightPct: 5, maxWeightPct: 100 }` → `false`.
6. `boundsNote({ ...DEFAULT_SETTINGS, minWeightPct: 5, maxWeightPct: 20 }, 44.8)` is exactly
   `'Min and Max weight are shares of the whole portfolio. With 44.8% in cash, the optimizer applies them to the invested money as 9.1% min and 36.2% max.'`
   - With `maxWeightPct: 100`, the text ends `… as 9.1% min.`
   - `boundsNote(DEFAULT_SETTINGS, 44.8)` is `null`.
   - `boundsNote({ ...DEFAULT_SETTINGS, minWeightPct: 5 }, 0)` is `null`.
7. `formatWeight`:
   - `formatWeight(0.027409, 2)` → `'2.74%'`;
   - `formatWeight(0.027409)` → `'2.7%'` (unchanged);
   - `formatWeight(0, 2)` → `'0.00%'`.
8. `formatChangePp`:
   - `formatChangePp(0.00041, 2)` → `'+0.04 pp'`;
   - `formatChangePp(-0.094, 2)` → `'-9.40 pp'`;
   - `formatChangePp(0.00004, 2)` → `'0.00 pp'`;
   - `formatChangePp(-0.00004, 2)` → `'0.00 pp'`;
   - `formatChangePp(0.00041)` → `'0.0 pp'` (unchanged).
9. `pinnedBannerLines([{ ticker: 'NEW', first_bar: '2026-01-02', weight: 0.1, exceeds_max: false }], 10, 55.2)[0]` contains
   `'held at its current 5.5%'`. With the 3rd argument omitted, it contains `'held at its current 10.0%'`.

**Whole suite and static checks.** Run from `frontend/`:

10. `npm run test` passes. **If an existing assertion has to change, stop and report `BLOCKED`, naming the test.** Every
    existing behaviour is preserved by the defaults.
11. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
12. `awk 'length > 300' src/pages/analysis/OptimizePage.tsx src/pages/analysis/outlook/CapmSection.tsx src/lib/optimize.ts`
    prints nothing. The planner checked that this baseline is empty.
13. `npx oxlint src/pages/analysis/OptimizePage.tsx src/pages/analysis/outlook/CapmSection.tsx src/lib/optimize.ts` prints
    nothing. The planner checked that this baseline is clean.
14. `grep -c "<Tooltip" src/pages/analysis/OptimizePage.tsx` prints `11`, the planner-measured baseline. No new tooltip
    elements are added; only copy changes.
15. `grep -n "No re-run needed" src/pages/analysis/OptimizePage.tsx` still finds the original sentence. It stays the copy for the
    no-bounds case.

**Planner-run render check.** With a stub API returning an optimize response:

16. With Min weight at 5%:
    - the translation note renders under the slider;
    - the table shows two-decimal weights;
    - moving Cash to deploy after the run shows the stale line and disables Apply.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
awk 'length > 300' src/pages/analysis/OptimizePage.tsx src/pages/analysis/outlook/CapmSection.tsx src/lib/optimize.ts
npx oxlint src/pages/analysis/OptimizePage.tsx src/pages/analysis/outlook/CapmSection.tsx src/lib/optimize.ts
grep -c "<Tooltip" src/pages/analysis/OptimizePage.tsx
grep -n "No re-run needed" src/pages/analysis/OptimizePage.tsx
```

## Tooltips

No new tooltip elements. The copy changes are:
- **Apply to portfolio, when `cashStale`:** `Run again first: Cash to deploy changed, which changes how Min/Max weight apply.`
- **Cash to deploy, when `cashAffectsBounds(liveSettings)`:** the existing text, with its last sentence replaced by
  `Min/Max weight depend on cash, so a change needs a re-run.`

## Human verification — does Gunnar need to run anything?

**Run the frontend.** Use the same portfolio you reported, at Min weight 5% and 0% Cash to deploy:

1. Under the Min weight slider, the note says the optimizer applies it as about 9.1% of the invested money.
2. Run. SETM, XLK, MS, SMFG and VRT now show **at least 5.00%** in the Optimized column, not 2.8%.
   The Change column has two decimals.
3. Move Cash to deploy to 50%. The "Cash to deploy has changed…" line appears, and Apply is disabled. Run again, and
   Apply is enabled.
4. Set Min weight high enough to be impossible: try 12% with 8 holdings and 44.8% cash. The run fails, and the note under
   the error explains the invested-money numbers in the message.

## Open questions

None. If one arises, report `BLOCKED`.
