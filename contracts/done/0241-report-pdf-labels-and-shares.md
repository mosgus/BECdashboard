# Contract 0241 — Research PDF: method notes, a Shares column, cleaner small percentages

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The research PDF says how each table is measured, so a reader comparing pages isn't left thinking one is wrong. The holdings table gains a
**Shares** column, and tiny percentages read `<0.1%` / `0.0%` instead of `0.0%` / `-0.0%`.

## Why

Gunnar's BEC report (2026-12-03) shows three different answers for the same one-year window: volatility 15.44% (Performance) vs 14.10%
(Holdings and risk), beta 0.88 vs 0.82, and Sharpe 0.05 (Performance) vs 0.19 (Optimizer comparison, current portfolio). All three are correct
but measure different things, and nothing in the report says so. The planner confirmed the methods in the backend:
- **Performance** (`performance_run` → `stress_run`) is buy-and-hold: weights are set at the window's start and drift, and cash returns 0%.
- **Holdings and risk** (`risk_run`) holds today's weights fixed: a covariance of daily returns.
- **Optimizer comparison** (`compare_run`) uses invested holdings only: cash is left out and the weights are rescaled.

Gunnar keeps 1-share positions (FSLR, AS, ABT, LNG). They show as `0.0%`, which reads as "not held", and two risk shares print as `-0.0%`. He
asked for a share-quantity column.

## Files

Modify only:
- `frontend/src/lib/reportPdf.ts`
- `frontend/src/lib/reportPdf.test.ts` (add tests; change no existing test)
- `frontend/src/pages/analysis/research/OverviewSection.tsx` (one added property in the `buildResearchReport({...})` call)

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one
exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Changes

### 1. `ReportInput` gains an optional field (optional, so existing fixtures still compile)

```ts
  /** Shares held per ticker, from the portfolio's positions. Tickers without a share count are absent. */
  shares?: Record<string, number>
```

### 2. A percentage helper, exported for the tests (place it next to `formatMetric`)

```ts
/** A share of the portfolio as "21.9%". A positive value under 0.05% reads "<0.1%" (a held position, not an empty one), and
 * a value that rounds to zero never prints as "-0.0%". */
export function reportPercent(value: number): string {
  const pct = value * 100
  if (pct > 0 && pct < 0.05) return '<0.1%'
  if (Math.abs(pct) < 0.05) return '0.0%'
  return `${pct.toFixed(1)}%`
}
```

### 3. Method notes

Each note is a `ctx.paragraph(text, { fontSize: 8, color: MUTED })`, the same style as the attribution footnote. Use this exact text:

- **`performanceSection`**, after the table:
  `Buy-and-hold: today's weights are set at the start of the window and then drift with prices. Cash is held at a 0% return.`
- **`riskSection`**, after the table:
  `Today's weights held fixed every day of the window, so volatility and beta differ slightly from the buy-and-hold Performance figures. Risk share is each holding's part of the portfolio's volatility; the shares add up to 100%.`
- **`comparisonSection`**, after the table:
  `Invested holdings only: cash is left out and the weights are scaled to 100%, so the current portfolio's Sharpe here differs from the Performance table's.`
- **`attributionSection`**, after the existing footnote, **only when** `input.performance !== null && response.end < input.performance.end`
  (ISO date strings compare correctly):
  `Factor data is published with a delay of a month or two, so this window ends earlier than the others in this report.`

### 4. Holdings and risk table

- If `input.shares` has at least one entry, the head is `['Ticker', 'Shares', 'Weight', 'Volatility', 'Beta', 'Risk share']`. The Shares cell
  is `input.shares[row.ticker]?.toLocaleString('en-US', { maximumFractionDigits: 4 }) ?? '—'`. With no shares at all, the table is
  unchanged: no Shares column.
- Weight cell: `reportPercent(row.weight)`. Risk share cell: `row.riskShare === null ? '—' : reportPercent(row.riskShare)`. The other cells
  are unchanged.

### 5. `OverviewSection.tsx`

In the `buildResearchReport({...})` call, after `cashPct: portfolio.cashWeight,`, add:

```ts
        shares: Object.fromEntries(
          portfolio.positions.flatMap((position) => (position.shares === undefined ? [] : [[position.ticker, position.shares]])),
        ),
```

## Tests (`reportPdf.test.ts`: add, change nothing existing)

1. `reportPercent`: `0.219` → `'21.9%'`, `0.001` → `'0.1%'`, `0.0002` → `'<0.1%'`, `0` → `'0.0%'`, `-0.0004` → `'0.0%'`, `-0.05` → `'-5.0%'`.
2. **Shares column:** `buildResearchReport({ ...fullInput, shares: { MSFT: 10, AAPL: 1 } }).output()` contains `'(Shares) Tj'`.
   `buildResearchReport(fullInput).output()` does not.
3. **Method notes:** `buildResearchReport(fullInput).output()` contains `'Buy-and-hold'`, `'held fixed'` and `'Invested holdings only'`.

## Acceptance criteria

1. From `frontend/`: `npx tsc -p tsconfig.app.json --noEmit` exits 0. `npm run test` passes, 665 + the new cases, 0 failed. `npm run build` passes.
   `npx oxlint` on the three files reports nothing.
2. `awk 'length > 300'` over the three files prints nothing. Format normally, and do not minify.
3. `git diff src/lib/reportPdf.test.ts | grep "^-[^-]"` prints nothing.
4. **Planner-run:** a rendered PDF from the test fixture shows the notes under their tables, the Shares column, and no `-0.0%`.

## Verification to run and paste

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/lib/reportPdf.ts src/lib/reportPdf.test.ts src/pages/analysis/research/OverviewSection.tsx
awk 'length > 300' src/lib/reportPdf.ts src/lib/reportPdf.test.ts src/pages/analysis/research/OverviewSection.tsx
git diff src/lib/reportPdf.test.ts | grep "^-[^-]"
```

State which files you changed. Coders never launch a browser.

## Tooltips

None.

## Human verification — does Gunnar need to run anything?

After deploy, download a fresh BEC report:
- the 1-share holdings read `<0.1%`, with `1` in Shares;
- there is no `-0.0%`;
- each of the Performance, Holdings and Optimizer tables ends with a one-line note;
- the attribution section has its delay note, since its window ends 2026-09-30.

## Open questions

None. Whether cash should earn the risk-free rate in Performance is a separate decision for Gunnar, not part of this contract.

---

## Report (coder, haiku): COMPLETE

Three files changed. tsc, build, oxlint and awk were clean, and the test diff has additions only. 668 tests passed. The PDF render was left for the planner.

## Planner audit (2026-12-03): ACCEPTED

- The diff matches the contract text exactly: the optional `shares`, `reportPercent`, the four notes (the attribution one conditional), the Shares column only when shares exist, and the one added property in OverviewSection.
- Re-ran tsc (OK) and the tests (668 passed, 0 failed).
- **Render:** a temporary vitest built the fixture with `shares: {MSFT: 10, AAPL: 1}`, AAPL's risk share set to -0.0004, and the performance end set past the attribution end. It was rendered with pdf-render.swift
  and deleted afterwards. It showed:
  - the Shares column (10, 1);
  - AAPL's risk share as `0.0%`, not `-0.0%`;
  - all four notes, muted, under their tables, with no overlap and clean breaks.
- Note: the Weight column is `invested_weight` (riskRows), so 1-share holdings hit the `<0.1%` path on real data (FSLR, AS, ABT).
