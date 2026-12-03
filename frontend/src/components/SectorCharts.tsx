import type { JSX } from 'react'
import type { SectorBar, SectorHeatmap, SectorRankHistory, SectorUniverse } from '../api/client'
import {
  BAR_FILL,
  CELL_INK,
  CELL_WHITE,
  RANK_TINT,
  barLayout,
  monthShortYear,
  monthTicks,
  monthYear,
  pct0,
} from '../lib/sectorCharts'
import { formatAsof } from '../lib/sectorSnapshot'
import { SectorPanels } from './SectorPanels'

interface Props {
  universe: SectorUniverse
}

/** One pillar's bars, as sector_scorecard.py's bars_svg draws them: best value first, coloured by rank status. */
function PillarBars({ bar }: { bar: SectorBar }): JSX.Element {
  const layout = barLayout(bar.items.map((item) => item.value ?? 0))
  return (
    <div className="bar">
      <div className="smt">{bar.label}</div>
      <svg viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label={`${bar.label} by group`}>
        <line x1={layout.x0} x2={layout.x0} y1={4} y2={layout.height - 4} stroke="var(--ink)" strokeWidth={1} />
        {bar.items.map((item, k) => {
          if (item.value === null) return null
          const y = 8 + k * 21
          const place = layout.items[k]
          return (
            <g key={item.group}>
              <title>{`${item.name}: ${item.text} (rank ${item.pos} of ${bar.items.length})`}</title>
              <text x={120} y={y + 14} textAnchor="end" className="bl">
                {item.short}
              </text>
              <rect x={place.x} y={y + 4} width={place.width} height={13} rx={2} fill={BAR_FILL[item.cls]} />
              <text x={place.labelX} y={y + 14} className="bv">
                {item.text}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

/** A week-by-group grid of overall-rank cells, tinted by rank status, with the latest rank at the end of each row. */
function RankHistory({ history, n }: { history: SectorRankHistory; n: number }): JSX.Element {
  const { dates, rows } = history
  const labelWidth = 150
  const cellWidth = 13
  const rowHeight = 22
  const top = 22
  const width = labelWidth + cellWidth * dates.length + 30
  const height = top + rowHeight * rows.length + 6
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Overall rank by week">
      {monthTicks(dates).map((tick) => (
        <text key={tick.index} x={labelWidth + tick.index * cellWidth} y={14} className="ax">
          {tick.label}
        </text>
      ))}
      {rows.map((row, i) => {
        const y = top + i * rowHeight
        return (
          <g key={row.group}>
            <text x={labelWidth - 8} y={y + 15} textAnchor="end" className="bl">
              {row.short}
            </text>
            {dates.map((date, j) => {
              const rank = row.ranks[j]
              const status = row.status[j]
              if (rank === null || status === null) return null
              return (
                <rect
                  key={date}
                  x={labelWidth + j * cellWidth}
                  y={y + 2}
                  width={cellWidth - 2}
                  height={rowHeight - 4}
                  rx={1.5}
                  fill={RANK_TINT[status]}
                >
                  <title>{`${row.name}, week of ${formatAsof(date)}: rank ${rank} of ${n}`}</title>
                </rect>
              )
            })}
            {row.latest !== null && (
              <text x={labelWidth + dates.length * cellWidth + 4} y={y + 15} className="bv">
                {`#${row.latest}`}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

/** A month-by-group heatmap of 4-week net revision breadth: the colours and the row order come from the data. */
function BreadthHeatmap({ heatmap }: { heatmap: SectorHeatmap }): JSX.Element {
  const { months, rows } = heatmap
  const labelWidth = 150
  const cellWidth = 54
  const rowHeight = 24
  const top = 24
  const width = labelWidth + cellWidth * months.length + 4
  const height = top + rowHeight * rows.length + 4
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Net revision breadth by month">
      {months.map((month, j) => (
        <text key={month} x={labelWidth + j * cellWidth + cellWidth / 2} y={15} textAnchor="middle" className="ax">
          {monthShortYear(month)}
        </text>
      ))}
      {rows.map((row, i) => {
        const y = top + i * rowHeight
        return (
          <g key={row.group}>
            <text
              x={labelWidth - 8}
              y={y + 16}
              textAnchor="end"
              className="bl"
              fontWeight={row.benchmark ? 700 : undefined}
            >
              {row.short}
            </text>
            {months.map((month, j) => {
              const v = row.values[j]
              const color = row.colors[j]
              if (v === null || color === null) return null
              const x = labelWidth + j * cellWidth
              return (
                <g key={month}>
                  <rect x={x + 1} y={y + 1} width={cellWidth - 2} height={rowHeight - 2} rx={2} fill={color}>
                    <title>{`${row.name}, ${monthYear(month)}: ${pct0(v)}`}</title>
                  </rect>
                  <text
                    x={x + cellWidth / 2}
                    y={y + 16}
                    textAnchor="middle"
                    className="hv"
                    fill={Math.abs(v) > 0.3 ? CELL_WHITE : CELL_INK}
                  >
                    {pct0(v)}
                  </text>
                </g>
              )
            })}
          </g>
        )
      })}
    </svg>
  )
}

/** The chart sections below the rotation table, as sector_scorecard.py's universe_panel draws them: pillar bars,
 * the 12-month rank history, the revision-breadth heatmap, and the breadth-line and forward-P/E panels. Native SVG; the
 * bars, rank cells and heatmap use <title> hover text as on his page, the line panels a crosshair and value tip. */
export function SectorCharts({ universe }: Props): JSX.Element {
  return (
    <div className="sector-charts">
      <h3>Breakdown by pillar</h3>
      <p className="cap">Latest value per group; colors as in the scorecard.</p>
      <div className="bars">
        {universe.bars.map((bar) => (
          <PillarBars key={bar.key} bar={bar} />
        ))}
      </div>
      <h3>Overall rank, last 12 months</h3>
      <div className="scroll">
        <RankHistory history={universe.rank_history} n={universe.n} />
      </div>
      <h3>Earnings revision breadth: up vs down</h3>
      <p className="cap">
        (Companies with estimates revised up − down) / all, 4-week window, current and next calendar year weighted
        toward the next 12 months. Month-end readings, sorted by the latest month.
      </p>
      <div className="scroll">
        <BreadthHeatmap heatmap={universe.breadth_heatmap} />
      </div>
      <p className="cap">
        Weekly since 2022, same measure. Each panel has its own scale, centred on zero. Hover a panel for values.
      </p>
      <SectorPanels universeKey={universe.key} kind="breadth" panels={universe.breadth_lines} />
      <h3>Forward P/E relative to the S&amp;P 500</h3>
      <SectorPanels universeKey={universe.key} kind="pe" panels={universe.pe_rel} />
    </div>
  )
}
