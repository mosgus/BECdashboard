# Contract 0231 — Sectors & Themes: pillar bars, rank history and breadth heatmap (phase 7a)

**Status:** in-progress <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

Below the sector table (0229), the Sectors & Themes view draws three of the coworker's chart sections, as React SVG, from data already in
`sector_snapshot.json`:
1. **Breakdown by pillar:** one horizontal bar chart per pillar.
2. **Overall rank, last 12 months:** a week-by-group grid of rank cells.
3. **Earnings revision breadth: up vs down:** a month-by-group heatmap.

The two line-chart sections (the breadth lines and forward P/E, with hover) are contract 0232.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phases 6–7. The data and its exactness are done (0228: values, colours and labels match his page).
This contract only draws them, porting the geometry of his `bars_svg`, `rank_history_svg` and `breadth_heatmap_svg`
(`reference files/new integration/Market Scorecards 2/code/breadth/sector_scorecard.py`). He drew native SVG with `<title>` hover text. Do the same,
as the Markets grid also does with native titles.

## Files

Create:
- `frontend/src/lib/sectorCharts.ts` and `frontend/src/lib/sectorCharts.test.ts`: pure geometry and formatting (§1).
- `frontend/src/components/SectorCharts.tsx`: the three sections (§2).

Modify:
- `frontend/src/components/SectorTable.tsx`: accept `children?: ReactNode` and render them inside `.sc`, after the `.foot` line. Nothing else changes.
- `frontend/src/components/SectorsThemes.tsx`: render `<SectorTable universe={universe}><SectorCharts universe={universe} /></SectorTable>`.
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

### §1 `lib/sectorCharts.ts`

```ts
export const BAR_FILL = { g: '#0F7B4D', y: '#B8C1CC', r: '#C0152F' } as const   // his BAR
export const RANK_TINT = { g: '#CFE8DC', y: '#F4F5F7', r: '#F5D0D6' } as const  // his TINT
export const CELL_INK = '#1F2933'      // his INK: text on the light heatmap and rank cells, in both themes
export const CELL_WHITE = '#FFFFFF'

/** Python's format(v, '+.0%'): y = v * 100 (one float multiply); round half to even only when y is exactly a half; otherwise
 * round to nearest. Sign '+' for v >= 0 and '-' for v < 0, including when the rounded value is 0 ("-0%"). */
export function pct0(v: number): string

/** His bars_svg geometry for values in display order. W = 330, lw = 128, rh = 21, top = 8, height = top + rh * n + 8.
 * m = max(max |v|, 1e-9). If min(v) < 0: x0 = lw + (W - lw - 50) / 2 and span = (W - lw - 50) / (2m); else x0 = lw and span = (W - lw - 50) / m.
 * Per item, with w = v * span: x = x0 + min(w, 0), width = max(|w|, 1), labelX = x0 + max(w, 0) + 5. */
export function barLayout(values: number[]): { width: number; height: number; x0: number; items: { x: number; width: number; labelX: number }[] }

/** His rank-history month labels: walk the dates in order; at each date whose month differs from the previous label's, emit
 * { index, label: "Mon" }, plus " yy" when the month is January or the index is 0. */
export function monthTicks(isoDates: string[]): { index: number; label: string }[]

export function monthYear(iso: string): string     // "2025-12-26" -> "Dec 2025"  (heatmap hover)
export function monthShortYear(iso: string): string // "2025-12-26" -> "Dec 25"    (heatmap column header)
```

Parse ISO dates by splitting the string. Never use `new Date(iso)`, because a zone would shift the day. For "05 Dec 2025", use `formatAsof` from `lib/sectorSnapshot`.

### §2 `SectorCharts.tsx`, in this order (his `universe_panel` after the table)

Wrap everything in `<div className="sector-charts">`.

**(1) Breakdown by pillar**
- `<h3>Breakdown by pillar</h3>`, then `<p className="cap">Latest value per group; colors as in the scorecard.</p>`.
- `<div className="bars">` holds, for each `universe.bars[k]`, a `<div className="bar"><div className="smt">{bar.label}</div><svg …/></div>`.
- The SVG: `viewBox="0 0 330 {height}"`, `role="img"`, `aria-label="{bar.label} by group"`.
  - An axis line at `x0` from `y = 4` to `height - 4`, `stroke="var(--ink)"`, width 1.
  - Per item `k`, with `y = 8 + k * 21`, a `<g>`:
    - `<title>{name}: {text} (rank {pos} of {items.length})</title>`;
    - the short label: `<text x={120} y={y + 14} textAnchor="end" className="bl">` (that is `lw - 8`);
    - the bar: `<rect x y={y + 4} width height={13} rx={2} fill={BAR_FILL[cls]}>`;
    - the value: `<text x={labelX} y={y + 14} className="bv">{text}</text>`.
  - Skip an item whose `value` is `null`, keeping its slot.

**(2) Overall rank, last 12 months**
- `<h3>Overall rank, last 12 months</h3>`, then `<div className="scroll"><svg …/></div>`.
- Geometry: `lw = 150, cw = 13, rh = 22, top = 22`; `W = lw + cw * dates.length + 30`; `H = top + rh * rows.length + 6`; `viewBox="0 0 {W} {H}"`,
  `role="img"`, `aria-label="Overall rank by week"`.
- Month labels from `monthTicks`: `<text x={lw + index * cw} y={14} className="ax">`.
- Per row `i`, with `y = top + i * rh`:
  - the short label at `(lw - 8, y + 15)`, `textAnchor="end"`, `className="bl"`;
  - for each date `j` with a non-null rank, `<rect x={lw + j * cw} y={y + 2} width={cw - 2} height={rh - 4} rx={1.5} fill={RANK_TINT[status]}>` containing
    `<title>{name}, week of {formatAsof(date)}: rank {rank} of {universe.n}</title>`;
  - when `latest !== null`, `<text x={lw + dates.length * cw + 4} y={y + 15} className="bv">#{latest}</text>`.

**(3) Earnings revision breadth: up vs down**
- `<h3>Earnings revision breadth: up vs down</h3>`, then this caption:
  `<p className="cap">(Companies with estimates revised up − down) / all, 4-week window, current and next calendar year weighted toward the next 12 months. Month-end readings, sorted by the latest month.</p>`
  (his text; the "−" is U+2212).
- Then `<div className="scroll"><svg …/></div>`.
- Geometry: `lw = 150, cw = 54, rh = 24, top = 24`; `W = lw + cw * months.length + 4`; `H = top + rh * rows.length + 4`; `aria-label="Net revision breadth by month"`.
- Column headers: `<text x={lw + j * cw + cw / 2} y={15} textAnchor="middle" className="ax">{monthShortYear(month)}</text>`.
- Per row `i`, with `y = top + i * rh`:
  - the short label at `(lw - 8, y + 16)`, `textAnchor="end"`, `className="bl"`, with `fontWeight={700}` when `benchmark`;
  - for each non-null value: `<rect x={lw + j * cw + 1} y={y + 1} width={cw - 2} height={rh - 2} rx={2} fill={colors[j]}>` containing
    `<title>{name}, {monthYear(month)}: {pct0(v)}</title>`;
  - then `<text x={lw + j * cw + cw / 2} y={y + 16} textAnchor="middle" className="hv" fill={Math.abs(v) > 0.3 ? CELL_WHITE : CELL_INK}>{pct0(v)}</text>`.

Use the JSON's colours, texts, statuses and orders as given. Do not recompute ranks, colours or sorting.

### §3 `macro.css`, append exactly

```css
.viz-root .sector-charts h3 { font-family: var(--font-heading); font-size: 15px; font-weight: 700; color: var(--ink); margin: 34px 0 4px; padding-top: 18px; border-top: 1px solid var(--grid); }
.viz-root .sector-charts .cap { font-size: 12px; color: var(--muted); margin: 0 0 10px; line-height: 1.45; }
.viz-root .sector-charts .bars { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; }
.viz-root .sector-charts .smt { font-size: 12.5px; font-weight: 700; margin-bottom: 2px; color: var(--ink); }
.viz-root .sector-charts .bar svg, .viz-root .sector-charts .scroll svg { display: block; width: 100%; height: auto; }
.viz-root .sector-charts .scroll { overflow-x: auto; margin-top: 16px; }
.viz-root .sector-charts .scroll svg { min-width: 640px; }
.viz-root .sector-charts .bl { font: 500 11px var(--font-body); fill: var(--ink); }
.viz-root .sector-charts .bv { font: 600 10.5px var(--font-body); fill: var(--ink); }
.viz-root .sector-charts .ax { font: 500 9.5px var(--font-body); fill: var(--muted); }
.viz-root .sector-charts .hv { font: 600 10.5px var(--font-body); }
```

## Tests (`lib/sectorCharts.test.ts`)

Every expected value came from his Python. Compare geometry with `toBeCloseTo(x, 1)`.

1. **`pct0`:** `0.125 → "+12%"`, `0.135 → "+14%"`, `-0.125 → "-12%"`, `0 → "+0%"`, `-0.001 → "-0%"`, `0.3 → "+30%"`, `0.005 → "+0%"`,
   `0.015 → "+2%"`, `-0.015 → "-2%"`, `0.2649 → "+26%"`, `-0.0046 → "-0%"`, `0.5 → "+50%"`.
2. **`barLayout`:**
   - `[0.195, 0.116, -0.065]` → height 79, x0 204, items `(x, width, labelX)` = `(204, 76, 285)`, `(204, 45.2, 254.2)`, `(178.7, 25.3, 209)`.
   - `[0.3, 0.1, 0]` → height 79, x0 128, items `(128, 152, 285)`, `(128, 50.7, 183.7)`, `(128, 1, 133)`: a zero bar is still 1 wide.
   - `[-0.2, -0.4]` → height 58, x0 204, items `(166, 38, 209)`, `(128, 76, 209)`.
3. **`monthTicks(["2025-12-05", "2025-12-12", "2026-01-02", "2026-01-09", "2026-02-06"])`** → `[{index: 0, label: "Dec 25"}, {index: 2, label: "Jan 26"}, {index: 4, label: "Feb"}]`.
4. `monthYear("2025-12-26")` → `"Dec 2025"`; `monthShortYear("2026-01-30")` → `"Jan 26"`.

## Out of scope

- The breadth line panels and the forward-P/E panels, with their hover crosshair: contract 0232.
- Any backend or JSON change. Any change to the table's look.
- Recharts or any chart library. These are small, fixed SVGs, like the Markets charts.
- Custom hover tooltips. The native `<title>` is enough here, as on his page.

## Acceptance criteria

1. `npx tsc -p tsconfig.app.json --noEmit`, `npm run test` (baseline 602, now +4 or more), `npm run build` and `npx oxlint` on every new or modified file pass.
2. `awk 'length > 300'` over the new and modified `.ts`/`.tsx` files prints nothing. Format normally, one JSX element per line, and do not minify.
3. `grep -n "new Date" src/lib/sectorCharts.ts src/components/SectorCharts.tsx` prints nothing.
4. `grep -c "<title>" src/components/SectorCharts.tsx` prints at least `3`, one per chart type.
5. **Planner-run render** on the isolated stack:
   - Sectors shows the 3 headings, 4 bar charts, 11 rank rows and 12 heatmap rows (11 sectors plus the S&P 500);
   - Themes shows 3 bar charts, 10 rank rows and 11 heatmap rows;
   - a sample `<title>` text matches the JSON, e.g. the first heatmap cell's `pct0`;
   - no exception;
   - a dark-theme render is legible: labels use `var(--ink)` and the cell text stays dark on light cells.

## Verification to run and paste

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/lib/sectorCharts.ts src/lib/sectorCharts.test.ts src/components/SectorCharts.tsx src/components/SectorTable.tsx src/components/SectorsThemes.tsx
awk 'length > 300' src/lib/sectorCharts.ts src/lib/sectorCharts.test.ts src/components/SectorCharts.tsx src/components/SectorTable.tsx src/components/SectorsThemes.tsx
grep -n "new Date" src/lib/sectorCharts.ts src/components/SectorCharts.tsx
grep -c "<title>" src/components/SectorCharts.tsx
```

State which files you created or edited. Coders never launch a browser; the render is the planner's.

## Tooltips

No new buttons or controls. The chart marks carry SVG `<title>` hover text, ported from his page, as specified in §2.

## Human verification — does Gunnar need to run anything?

**After deploying:** on Sectors & Themes, scroll below the table, hover a few bars, rank cells and heatmap cells, and check light and dark theme.

## Open questions

None. If a geometry rule above contradicts his Python, report `BLOCKED` with the line; do not choose silently.
