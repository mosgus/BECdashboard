# Contract 0215 — Historical Optimize: plain-language messages when Min/Max weight can't work; Cash to deploy before the first run

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

When Min or Max weight cannot be satisfied, Historical Optimize explains why in whole-portfolio terms and says what
to change:
- **Live:** under the sliders, before the run.
- **After a run:** in place of the backend's invested-money error.

The Cash to deploy slider moves into the settings panel, so the "deploy some cash" advice can be followed before
the first run.

## Why

Gunnar's report (2026-12-02): a 12-holding portfolio with 44.4% cash and Min weight 5% produced
`min_weight (9.0%) × N (12) = 1.08 > 1.00 — infeasible. Reduce min weight or the number of positions. (422)`.
The cause was 12 × 5% = 60% of the portfolio, while only 55.6% is invested. The backend message is correct, but it
is written in invested-money terms that only make sense after contract 0214's translation. Gunnar asked for wording
like "Minimum weights are not mathematically possible".

Gunnar also proposed forcing every holding to the minimum. **That was rejected.** When the bounds don't fit, no
weighting satisfies them, so "forcing" means either deploying cash he didn't ask for or silently breaking the minimum.
Either way the result is plain equal weight presented as an optimized result.

Since 0214, the Cash to deploy slider renders only inside the results, after a *successful* run. A portfolio whose
Min weight is infeasible at the current cash level can therefore never reach the control that would fix it. Moving the
slider fixes that. It is the same control with the same state, in a different place.

## Files

Modify:
- `frontend/src/lib/optimize.ts`: new `boundsProblem` and `optimizeErrorMessage`.
- `frontend/src/lib/optimize.test.ts`: new tests.
- `frontend/src/pages/analysis/OptimizePage.tsx`: the wiring and the slider move described below.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

**Do not reformat existing code.** Edit only the lines this work needs.

## Interface

### `lib/optimize.ts`

```ts
/** A plain-language explanation when Min or Max weight cannot be met at this cash level, or null when they can.
 *  Mirrors optimize_run.py's two infeasibility checks, in whole-portfolio terms (contract 0215). */
export function boundsProblem(settings: OptimizeSettings, cashWeightPct: number, cashAfterPct: number, holdings: number): string | null
```

Let `equity = 100 - cashAfterPct`, `min = settings.minWeightPct`, `max = settings.maxWeightPct`, and `N = holdings`.
- If `N < 1` or `!(equity > 0)`, return `null`.
- **Minimum check:** applies when `!settings.allowShort && min > 0 && min * N > equity + 1e-6`.
  - `maxMin = Math.floor(equity / N + 1e-9)`
  - The fix clause is `` `Set Min weight to ${maxMin}% or less` ``. When `maxMin === 0`, use `Set Min weight to 0%` instead.
  - If `min * N < 100 && cashWeightPct > 0`, append `` `, or deploy at least ${deploy}% of the cash` ``, where
    `deploy = Math.ceil((1 - (100 - min * N) / cashWeightPct) * 100 / 5 - 1e-9) * 5`. This rounds up to the slider's 5% step.
  - The middle clause is `` `but only ${equity.toFixed(1)}% is invested` ``. If `min * N >= 100`, it is `more than the whole portfolio` instead.
  - Return
    `` `These minimum weights are not mathematically possible: ${N} holdings × ${min}% = ${min * N}% of the portfolio, ${middle}. ${fix}.` ``
- **Maximum check:** only when the minimum check did not fire. It applies when `max < 100 && max * N < equity - 1e-6`.
  - `needed = Math.ceil(equity / N / 5 - 1e-9) * 5`
  - Return
    `` `These maximum weights are not mathematically possible: ${N} holdings × ${max}% = ${max * N}% of the portfolio, but ${equity.toFixed(1)}% is invested and has to be allocated. Set Max weight to ${needed}% or more.` ``
- Otherwise, return `null`.

```ts
/** The message to show for a failed run. */
export function optimizeErrorMessage(message: string, problem: string | null): string
```
- If `problem !== null`, `message` starts with `min_weight (` or `max_weight (`, and `message` does **not** contain
  `after pinning`, return `problem`.
- Otherwise, return `message` unchanged.

The `after pinning` case is excluded on purpose. When holdings are pinned for short history, the backend counts fewer
holdings than the frontend can see, so the frontend's numbers would be wrong. The backend message stands there.

### `OptimizePage.tsx`

- **Page-level value.** `const problem = boundsProblem(settings, current.cashWeight, cashAfter, current.positions.length)`,
  using the live settings and the live `cashAfter`.
- **Live warning.**
  - When `problem !== null`, render `<p className="mt-1 text-xs text-brand-negative">{problem}</p>` inside the Min weight
    `<div>`, after the existing `boundsNote` paragraph.
  - It is a warning only. **Run stays enabled.** Pinned holdings can make the backend accept a run this count rejects.
- **Run error.**
  - The existing `{run.status === 'error' && <p …>{run.message}</p>}` renders `optimizeErrorMessage(run.message, problem)` instead of `run.message`.
  - Its paragraph is unchanged otherwise.
  - The `boundsNote` paragraph that 0214 renders under the error shows **only when `optimizeErrorMessage(run.message, problem) === run.message`**,
    meaning the error was not replaced. The replacement message is self-contained.
- **Cash to deploy slider.**
  - **Move** the whole `{portfolio.cashWeight > 0 && (<Tooltip …>…</Tooltip>)}` block out of `OptimizeResults` into the settings panel.
    It goes directly after the Min weight `<div>` and before the `target_volatility` block.
  - It renders when `current.cashWeight > 0`.
  - It uses the page's `cashDeployPct`, `setCashDeployPct` and `cashAfter`. The tooltip's `cashAffectsBounds(liveSettings)` becomes
    `cashAffectsBounds(settings)`, because at page level `settings` *are* the live settings.
  - The tooltip text, the label text and the input are otherwise unchanged.
  - Remove the now-unused `onCashDeployChange` prop from `OptimizeResults`, both its type and its call site.
  - Keep `cashDeployPct` on `OptimizeResults`: 0214's `cashStale` still needs it.

## Out of scope

- The backend and its error text.
- Blocking Run on a predicted infeasibility.
- Any "hold at least X% or zero" (semi-continuous) constraint. That needs a mixed-integer solver and is a separate decision.
- CAPM and Research Compare.
- Slider ranges, steps and defaults.

## Acceptance criteria

**`optimize.test.ts`: new `describe('infeasible bounds messages (contract 0215)')`:**

1. `boundsProblem({ ...DEFAULT_SETTINGS, minWeightPct: 5 }, 44.4, 44.4, 12)` is exactly
   `'These minimum weights are not mathematically possible: 12 holdings × 5% = 60% of the portfolio, but only 55.6% is invested. Set Min weight to 4% or less, or deploy at least 10% of the cash.'`
   This is Gunnar's actual case.
2. `boundsProblem({ ...DEFAULT_SETTINGS, minWeightPct: 9 }, 44.4, 44.4, 12)` is exactly
   `'These minimum weights are not mathematically possible: 12 holdings × 9% = 108% of the portfolio, more than the whole portfolio. Set Min weight to 4% or less.'`
3. `boundsProblem({ ...DEFAULT_SETTINGS, minWeightPct: 4 }, 44.4, 44.4, 12)` is `null`, because 48 ≤ 55.6.
4. `boundsProblem({ ...DEFAULT_SETTINGS, minWeightPct: 9 }, 0, 0, 12)` is exactly
   `'These minimum weights are not mathematically possible: 12 holdings × 9% = 108% of the portfolio, more than the whole portfolio. Set Min weight to 8% or less.'`
   With no cash, there is no deploy clause, and the invested share is 100%.
5. `boundsProblem({ ...DEFAULT_SETTINGS, maxWeightPct: 10 }, 44.4, 44.4, 3)` is exactly
   `'These maximum weights are not mathematically possible: 3 holdings × 10% = 30% of the portfolio, but 55.6% is invested and has to be allocated. Set Max weight to 20% or more.'`
6. `boundsProblem({ ...DEFAULT_SETTINGS, allowShort: true, minWeightPct: 5 }, 44.4, 44.4, 12)` is `null`.
   `boundsProblem(DEFAULT_SETTINGS, 44.4, 44.4, 12)` is `null`.
   `boundsProblem({ ...DEFAULT_SETTINGS, minWeightPct: 5 }, 44.4, 44.4, 0)` is `null`.
7. `optimizeErrorMessage`, with `P` = criterion 1's string:
   - `optimizeErrorMessage('min_weight (9.0%) × N (12) = 1.08 > 1.00 — infeasible. Reduce min weight or the number of positions. (422)', P)` returns `P`;
   - the same message with ` (after pinning 3.0% in short-history holdings)` inserted before ` (422)` is returned unchanged;
   - `optimizeErrorMessage('The optimizer request failed.', P)` is returned unchanged;
   - `optimizeErrorMessage('min_weight (9.0%) × N (12) …', null)` is returned unchanged.

**Whole suite and static checks.** Run from `frontend/`:

8. `npm run test` passes. The planner-measured baseline is 563. **If an existing assertion has to change, stop and report `BLOCKED`.**
9. `npx tsc -p tsconfig.app.json --noEmit` exits 0, and `npm run build` succeeds.
10. `awk 'length > 300' src/pages/analysis/OptimizePage.tsx src/lib/optimize.ts` prints nothing.
    `npx oxlint src/pages/analysis/OptimizePage.tsx src/lib/optimize.ts` prints nothing.
11. `grep -c "<Tooltip" src/pages/analysis/OptimizePage.tsx` prints `11`. The slider's tooltip moves; it is not duplicated.
12. `grep -c "onCashDeployChange" src/pages/analysis/OptimizePage.tsx` prints `0`.

**Planner-run render check:**

13. On a 3-holding portfolio with cash, at Min weight 20%:
    - the red warning shows under the sliders **before** any run;
    - Cash to deploy is visible before any run;
    - a run that the stub rejects with a `min_weight (` message shows the plain-language text and no invested-money note.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `frontend/`, and paste the complete, verbatim output. For `npm run test`, the summary lines plus any failures are enough:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
awk 'length > 300' src/pages/analysis/OptimizePage.tsx src/lib/optimize.ts
npx oxlint src/pages/analysis/OptimizePage.tsx src/lib/optimize.ts
grep -c "<Tooltip" src/pages/analysis/OptimizePage.tsx
grep -c "onCashDeployChange" src/pages/analysis/OptimizePage.tsx
```

## Tooltips

No new tooltips. The Cash to deploy tooltip moves with its slider, and its copy is unchanged.

## Human verification — does Gunnar need to run anything?

**Run the frontend** on the 12-holding preset portfolio:

1. Set Min weight to 5% **without running**. A red line under the sliders says 12 × 5% = 60% but only 55.6% is invested,
   and suggests 4% or deploying at least 10% of the cash.
2. Move Cash to deploy, now in the settings panel, to 10%. The red line disappears. Run: it succeeds, and every
   holding shows at least 5.00%.
3. Put Cash to deploy back to 0% and run anyway. The error now reads "These minimum weights are not mathematically
   possible: …" instead of the `min_weight (9.0%) × N (12)` text.

## Open questions

None. If one arises, report `BLOCKED`.
