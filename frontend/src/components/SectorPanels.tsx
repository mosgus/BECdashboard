import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { JSX, PointerEvent } from 'react'
import type { SectorLinePanel, SectorPePanel } from '../api/client'
import { isoDay, nearestIndex, panelY, pct0, pyFixed, yearTicks } from '../lib/sectorCharts'
import { formatAsof } from '../lib/sectorSnapshot'

type Props = { universeKey: string } & (
  | { kind: 'breadth'; panels: SectorLinePanel[] }
  | { kind: 'pe'; panels: SectorPePanel[] }
)

// His small_multiples panel: a 240 x 120 viewBox, the plot from x = 34 to 194 and from y = 8 to 102.
const WIDTH = 240
const LEFT = 34
const PLOT_WIDTH = 160
const RIGHT = LEFT + PLOT_WIDTH
const PLOT_TOP = 8
const PLOT_BOTTOM = 102
const YEAR_LABEL_Y = 116

const round1 = (v: number): number => Math.round(v * 10) / 10

/** The time axis the panels of one section share: the earliest first and latest last day over all of them. */
interface Axis {
  t0: number
  t1: number
  /** The year labels along the bottom. */
  years: number[]
}

function sharedAxis(panels: SectorLinePanel[]): Axis | null {
  const starts = panels.map((p) => p.t[0])
  const ends = panels.map((p) => p.t[p.t.length - 1])
  if (starts.length === 0) return null
  const first = starts.reduce((a, b) => (a < b ? a : b))
  const last = ends.reduce((a, b) => (a > b ? a : b))
  return { t0: isoDay(first), t1: isoDay(last), years: yearTicks(first, last) }
}

interface PanelProps {
  kind: 'breadth' | 'pe'
  panel: SectorLinePanel | SectorPePanel
  axis: Axis
}

/** One line panel with his hover: a crosshair, a dot and a value tip that follow the pointer. The pixel arrays are built
 * once, and the hover index lives here, so moving over one panel redraws only that panel. */
function Panel({ kind, panel, axis }: PanelProps): JSX.Element {
  const isPe = kind === 'pe'
  const [hover, setHover] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const tipRef = useRef<HTMLDivElement>(null)

  const { px, py, path } = useMemo(() => {
    const xs = panel.t.map((t) => round1(LEFT + ((isoDay(t) - axis.t0) / (axis.t1 - axis.t0)) * PLOT_WIDTH))
    const ys = panel.v.map((v) => round1(panelY(v, panel.lo, panel.hi)))
    return { px: xs, py: ys, path: xs.map((x, k) => `${k === 0 ? 'M' : 'L'}${x} ${ys[k]}`).join('') }
  }, [panel, axis])

  const y = (v: number): number => panelY(v, panel.lo, panel.hi)
  const label = (v: number): string => (isPe ? `${pyFixed(v, 1)}×` : pct0(v))
  const last = px.length - 1

  function tipText(i: number): string {
    const date = formatAsof(panel.t[i])
    if (!('pe' in panel)) return `${date}: ${pct0(panel.v[i])}`
    return `${date}: ${pyFixed(panel.v[i], 2)}× (${pyFixed(panel.pe[i], 1)}x vs S&P ${pyFixed(panel.spx_pe[i], 1)}x)`
  }

  // Centre the tip on the point's screen x and keep it inside the panel, as his script does once the tip is showing.
  useLayoutEffect(() => {
    const svg = svgRef.current
    const tip = tipRef.current
    if (hover === null || !svg || !tip) return
    const width = svg.getBoundingClientRect().width
    const half = tip.offsetWidth / 2
    tip.style.left = `${Math.min(Math.max((px[hover] / WIDTH) * width, half), width - half)}px`
  }, [hover, px])

  function handleMove(event: PointerEvent<SVGSVGElement>): void {
    const box = event.currentTarget.getBoundingClientRect()
    setHover(nearestIndex(px, ((event.clientX - box.left) * WIDTH) / box.width))
  }

  return (
    <div className="smc">
      <div className="smt">{panel.title}</div>
      <svg
        ref={svgRef}
        className="sm"
        viewBox={`0 0 ${WIDTH} 120`}
        role="img"
        aria-label={panel.title}
        onPointerMove={handleMove}
        onPointerLeave={() => setHover(null)}
      >
        {panel.ticks.map((tick) => (
          <g key={tick}>
            <line x1={LEFT} x2={RIGHT} y1={y(tick)} y2={y(tick)} stroke="var(--grid)" />
            <text x={LEFT - 5} y={y(tick) + 3} textAnchor="end" className="ax">
              {label(tick)}
            </text>
          </g>
        ))}
        <line x1={LEFT} x2={RIGHT} y1={y(isPe ? 1 : 0)} y2={y(isPe ? 1 : 0)} stroke="var(--ink)" strokeWidth={0.8} />
        {axis.years.map((year) => (
          <text
            key={year}
            x={LEFT + ((isoDay(`${year}-01-01`) - axis.t0) / (axis.t1 - axis.t0)) * PLOT_WIDTH}
            y={YEAR_LABEL_Y}
            textAnchor="middle"
            className="ax"
          >
            {year}
          </text>
        ))}
        {'mean' in panel && (
          <line
            x1={LEFT}
            x2={RIGHT}
            y1={y(panel.mean)}
            y2={y(panel.mean)}
            stroke="var(--muted)"
            strokeDasharray="3 3"
          />
        )}
        <path d={path} fill="none" stroke="var(--ink)" strokeWidth={1.6} strokeLinejoin="round" />
        <circle cx={px[last]} cy={py[last]} r={2.6} fill="var(--ink)" />
        <text x={px[last] + 5} y={py[last] + 3} className="bv">
          {label(panel.v[last])}
        </text>
        {hover !== null && (
          <>
            <line x1={px[hover]} x2={px[hover]} y1={PLOT_TOP} y2={PLOT_BOTTOM} stroke="var(--muted)" />
            <circle cx={px[hover]} cy={py[hover]} r={3.5} fill="var(--surface)" stroke="var(--ink)" strokeWidth={2} />
          </>
        )}
      </svg>
      <div ref={tipRef} className="sm-tip" style={hover === null ? { display: 'none' } : undefined}>
        {hover === null ? null : tipText(hover)}
      </div>
    </div>
  )
}

/** A grid of small line panels, one per group, on one shared time axis. `breadth` panels are 4-week net revision breadth
 * centred on zero, `pe` panels forward P/E relative to the S&P 500 centred on 1 with a dashed mean. Hover a panel for values. */
export function SectorPanels(props: Props): JSX.Element {
  const { kind, universeKey } = props
  const panels: SectorLinePanel[] = props.panels
  const axis = useMemo(() => sharedAxis(panels), [panels])
  if (axis === null) return <div className="smg" />
  return (
    <div className="smg">
      {panels.map((panel) => (
        <Panel key={`${universeKey}-${kind}-${panel.group}`} kind={kind} panel={panel} axis={axis} />
      ))}
    </div>
  )
}
