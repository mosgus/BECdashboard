import type { JSX, ReactNode } from 'react'
import type { SectorUniverse } from '../api/client'
import { membersLabel } from '../lib/sectorSnapshot'

interface Props {
  universe: SectorUniverse
  /** Rendered inside the card, after the source line (the chart sections). */
  children?: ReactNode
}

/** The rank-coloured rotation scorecard, as sector_scorecard.py's table_html draws it: Overall plus the
 * Bloomberg Intelligence pillars, top 3 green and bottom 3 red within the universe. The cells are colour only;
 * hover one for its value and rank (native title tooltip, like the Markets grid). */
export function SectorTable({ universe, children }: Props): JSX.Element {
  const gridStyle = {
    gridTemplateColumns: `230px repeat(${universe.columns.length}, minmax(110px, 1fr))`,
    minWidth: 720,
  }

  return (
    <div className="sc">
      <div className="top">
        <h2>{universe.title}</h2>
        <div className="sub">{universe.subtitle}</div>
      </div>
      <div className="scroll">
        <div className="grid" style={gridStyle}>
          <div />
          {universe.columns.map((column) => (
            <div key={column.key} className="hd">
              {column.label}
            </div>
          ))}
          {universe.rows.map((row) => [
            <div key={row.group} className="lb">
              {row.name}
              {row.members !== null && <span className="mem">{membersLabel(row.members)}</span>}
            </div>,
            ...row.cells.map((cell) => (
              <div
                key={`${row.group}-${cell.key}`}
                className={`c ${cell.cls}${cell.key === 'overall' ? ' cp' : ''}`}
                title={cell.tip}
              />
            )),
          ])}
        </div>
      </div>
      <div className="lg">
        <b>Legend</b>
        <span className="g">Top 3</span>
        <span className="y">Middle</span>
        <span className="r">Bottom 3</span>
        <i>Hover a cell for its value and rank</i>
      </div>
      <div className="foot">Source: Bloomberg</div>
      {children}
    </div>
  )
}
