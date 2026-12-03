# Contract 0232 — Sectors & Themes: breadth-line and forward-P/E panels with hover (phase 7b)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The Sectors & Themes view gets the coworker's last two chart sections: weekly revision-breadth lines since 2022, and forward P/E relative to
the S&P 500 since 2010. Each is a grid of small line panels, one per group, with his hover crosshair and value tip. This completes the port of
his page.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 7. 0231 (accepted) drew the bars, rank history and heatmap. The panel data, including each
panel's `lo`/`hi`/`ticks` and the P/E `mean`, is already in `sector_snapshot.json`, computed exactly as his `small_multiples` does (0228).
This contract only draws it, porting the geometry and hover of `small_multiples` and its JS
(`reference files/new integration/Market Scorecards 2/code/breadth/sector_scorecard.py`).

## Files

Create:
- `frontend/src/components/SectorPanels.tsx`

Modify:
- `frontend/src/lib/sectorCharts.ts` and `frontend/src/lib/sectorCharts.test.ts`: add the helpers in §1.
- `frontend/src/components/SectorCharts.tsx`: append the two sections after the heatmap (§2). Change nothing already there.
- `frontend/src/styles/macro.css`: append the block in §3.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 Helpers (add to `lib/sectorCharts.ts`)

```ts
/** Python's format(v, `.${digits}f`). JavaScript's toFixed rounds an exact binary half up (17.25 -> "17.3"); Python rounds it
 * to even ("17.2"). Every other value already agrees with toFixed. */
export function pyFixed(v: number, digits: number): string

/** Day number of an ISO date, via Date.UTC on the split string (never new Date(iso)). */
export function isoDay(iso: string): number

/** His year labels: for each year from (year of t0) + 1 to (year of t1), the Jan-1 tick, but when t1 - t0 > 2500 days only years divisible by 4. */
export function yearTicks(t0Iso: string, t1Iso: string): number[]

/** His panel y-scale: T = 8, ih = 94: T + (hi - clamp(v, lo, hi)) / (hi - lo) * ih. */
export function panelY(v: number, lo: number, hi: number): number

/** His hover search: binary search the sorted px for x, then the nearer of the two neighbours (on a tie, the later one). */
export function nearestIndex(px: readonly number[], x: number): number
```

### §2 `SectorPanels.tsx` and the two sections

`SectorPanels` takes `panels` (either `SectorLinePanel[]` or `SectorPePanel[]`), `kind: 'breadth' | 'pe'` and the universe key.
It renders `<div className="smg">` with one `<div className="smc">` per panel, each holding:
- `<div className="smt">{panel.title}</div>`;
- an `<svg className="sm" viewBox="0 0 240 120" role="img" aria-label={panel.title}>`;
- `<div className="sm-tip">` (hidden unless hovering).

**Shared x-scale (his t0/t1):** within one `SectorPanels` call, `t0` is the earliest first date over all panels and `t1` the latest last date.
`X(day) = 34 + (day - t0) / (t1 - t0) * 160`. `Y` is `panelY(v, panel.lo, panel.hi)`.

**Per panel, in this drawing order:**
1. **For each tick** in `panel.ticks`: a grid line `x1=34 x2=194 y=Y(tick)`, `stroke="var(--grid)"`, and a label `<text x={29} y={Y(tick) + 3} textAnchor="end" className="ax">`
   whose text is `pct0(tick)` for breadth and `` `${pyFixed(tick, 1)}×` `` for P/E (× is U+00D7).
2. **The reference line** at `Y(ref)`, where ref is 0 for breadth and 1 for P/E: `x1=34 x2=194`, `stroke="var(--ink)"`, `strokeWidth={0.8}`.
3. **Year labels** from `yearTicks(t0, t1)`: `<text x={X(isoDay(`${yr}-01-01`))} y={116} textAnchor="middle" className="ax">{yr}</text>`.
4. **P/E only, the mean line** at `Y(panel.mean)`: `x1=34 x2=194`, `stroke="var(--muted)"`, `strokeDasharray="3 3"`.
5. **The line:** a `<path d="M x0 y0 L x1 y1 …">` through every point, `fill="none"`, `stroke="var(--ink)"`, `strokeWidth={1.6}`, `strokeLinejoin="round"`.
   He used navy; `var(--ink)` is that same navy in light theme and stays visible in dark.
6. **The last point:** `<circle r={2.6} fill="var(--ink)">` at it, and `<text x={px + 5} y={py + 3} className="bv">` showing the last value
   (`pct0` for breadth, `` `${pyFixed(v, 1)}×` `` for P/E).
7. **Hover:** a vertical line from `y=8` to `y=102` (`stroke="var(--muted)"`), and a dot (`r=3.5`, `fill="var(--surface)"`, `stroke="var(--ink)"`,
   `strokeWidth={2}`), both shown only while hovering.

**Hover behaviour (his JS):**
- On `pointermove` over the svg, convert the pointer to viewBox x: `(clientX - rect.left) * 240 / rect.width`.
- Pick `nearestIndex(px, x)`, and show the line and dot at that point.
- The tip text is `` `${formatAsof(t)}: ${label}` ``, where label is `pct0(v)` for breadth, and for P/E:
  `` `${pyFixed(v, 2)}× (${pyFixed(pe, 1)}x vs S&P ${pyFixed(spx_pe, 1)}x)` `` (an ASCII "x" inside the parentheses, as his).
- The tip is centred on the point's screen x and clamped so it stays inside the panel.
- `pointerleave` hides everything.
- Keep the hover state per panel. Nothing re-renders the other panels.

**The sections**, appended to `SectorCharts` after the heatmap's `.scroll`:
- `<p className="cap">Weekly since 2022, same measure. Each panel has its own scale, centred on zero. Hover a panel for values.</p>`, then
  `<SectorPanels panels={universe.breadth_lines} kind="breadth" …/>`.
- `<h3>Forward P/E relative to the S&amp;P 500</h3>` (renders "S&P 500"), then `<SectorPanels panels={universe.pe_rel} kind="pe" …/>`.

Precompute the pixel arrays once per panel (`useMemo`), not on every pointer move.

### §3 `macro.css`, append exactly

```css
.viz-root .sector-charts .smg { display: grid; grid-template-columns: repeat(auto-fill, minmax(225px, 1fr)); gap: 14px 18px; }
.viz-root .sector-charts .smc { position: relative; }
.viz-root .sector-charts .smc svg { display: block; width: 100%; height: auto; overflow: visible; }
.viz-root .sector-charts .sm-tip { position: absolute; top: 18px; pointer-events: none; background: #012169; color: #ffffff; font-size: 11px; font-weight: 600; padding: 4px 7px; border-radius: 4px; white-space: nowrap; transform: translateX(-50%); z-index: 2; }
```

Do **not** name it `.tip`: `macro.css` already styles `.viz-root .tip` for the Markets charts.

## Tests (add to `lib/sectorCharts.test.ts`; expected values from Python)

1. **`pyFixed`:** `(17.25, 1) → "17.2"`, `(1.125, 2) → "1.12"`, `(2.675, 2) → "2.67"`, `(0.125, 2) → "0.12"`, `(17.35, 1) → "17.4"`, `(1.0, 2) → "1.00"`,
   `(22.45, 1) → "22.4"`, `(0.995, 2) → "0.99"`, `(21.75, 1) → "21.8"`, `(1.25, 1) → "1.2"`.
2. **`yearTicks`:** `("2010-01-01", "2026-12-02") → [2012, 2016, 2020, 2024]`; `("2022-01-07", "2026-12-02") → [2023, 2024, 2025, 2026]`.
3. **`panelY`** (`toBeCloseTo(x, 6)`):
   - `(0, -0.4, 0.4) → 55`, `(0.4, -0.4, 0.4) → 8`, `(-0.4, -0.4, 0.4) → 102`, `(0.6, -0.4, 0.4) → 8` (clamped), `(0.1, -0.4, 0.4) → 43.25`;
   - `(1.0, 0.9, 1.4) → 83.2`.
4. **`nearestIndex([10, 20, 30, 40], x)`:** `x = 24 → 1`, `x = 26 → 2`, `x = 25 → 2` (a tie takes the later one), `x = 0 → 0`, `x = 99 → 3`.
5. **`isoDay`:** `isoDay("2026-01-02") - isoDay("2025-12-26") === 7`.

## Out of scope

- Any change to the table, the bars, the rank history or the heatmap from 0231.
- Keyboard-driven hover. His page is pointer-only; this matches it.
- Any backend or JSON change, and any chart library.

## Acceptance criteria

1. `npx tsc -p tsconfig.app.json --noEmit`, `npm run test` (baseline 619, plus the new cases), `npm run build` and `npx oxlint` on every new or modified file pass.
2. `awk 'length > 300'` over the new and modified `.ts`/`.tsx` files prints nothing. Format normally, and do not minify.
3. `grep -n "new Date(" src/lib/sectorCharts.ts src/components/SectorPanels.tsx` prints nothing.
4. `grep -n "className=\"tip\"\|className='tip'" src/components/SectorPanels.tsx` prints nothing (use `sm-tip`).
5. **Planner-run render:**
   - Sectors shows 12 breadth panels and 11 P/E panels, and Themes 11 and 10;
   - the P/E panels show the year labels 2012, 2016, 2020 and 2024;
   - a simulated pointer move over the first P/E panel shows a tip that starts with a date and contains "× (" and "x vs S&P";
   - leaving hides it;
   - no exception;
   - in dark theme, the line stroke resolves to white.

## Verification to run and paste

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/lib/sectorCharts.ts src/lib/sectorCharts.test.ts src/components/SectorPanels.tsx src/components/SectorCharts.tsx
awk 'length > 300' src/lib/sectorCharts.ts src/lib/sectorCharts.test.ts src/components/SectorPanels.tsx src/components/SectorCharts.tsx
grep -n "new Date(" src/lib/sectorCharts.ts src/components/SectorPanels.tsx
grep -n "className=\"tip\"\|className='tip'" src/components/SectorPanels.tsx
```

State which files you created or edited. Coders never launch a browser.

## Tooltips

No new buttons. The hover tip described in §2 is the panels' value readout, ported from his page.

## Human verification — does Gunnar need to run anything?

**After deploying:** on Sectors & Themes, scroll to the bottom and move the pointer across a few breadth and P/E panels, in light and dark theme.
Check the tip stays inside the panel at both edges.

## Open questions

None. If a geometry or label rule above contradicts his Python or JS, report `BLOCKED` with the line.
