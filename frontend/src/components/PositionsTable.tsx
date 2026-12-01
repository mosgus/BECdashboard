import { useRef, useState } from 'react'
import type { JSX } from 'react'
import { parseCostBasis } from '../lib/portfolio'
import type { ValuedPortfolio } from '../lib/portfolio'
import { formatPercent, formatShares } from '../lib/format'
import { formatMoney } from '../lib/optimize'
import { Tooltip } from './Tooltip'

interface PositionsTableProps {
  valued: ValuedPortfolio
  onRemove: (ticker: string) => void
  onCostBasisChange: (ticker: string, basis: number | null) => void
}

const TH = 'text-left font-medium text-[11px] tracking-wide uppercase text-[var(--color-muted)] px-3 py-2 border-b border-brand-border whitespace-nowrap'
const TD = 'px-3 py-2.5 border-b border-brand-border'

function CostBasisInput({ ticker, costBasis, onCommit }: { ticker: string; costBasis: number | null; onCommit: (basis: number | null) => void }): JSX.Element {
  const seeded = costBasis === null ? '' : String(costBasis)
  const [text, setText] = useState(seeded)
  const escapedRef = useRef(false)
  const [lastSeeded, setLastSeeded] = useState(seeded)
  if (lastSeeded !== seeded) {
    setLastSeeded(seeded)
    setText(seeded)
  }

  function commit(): void {
    if (escapedRef.current) {
      escapedRef.current = false
      return
    }
    const parsed = parseCostBasis(text)
    if (!parsed.ok) setText(seeded)
    else if (parsed.value !== costBasis) onCommit(parsed.value)
  }

  return (
    <Tooltip label="Your average cost per share, in dollars. Optional — leave blank if unknown. Press Enter or click away to save; buys through Add update it automatically.">
      <input
        type="text"
        inputMode="decimal"
        placeholder="—"
        aria-label={`Average cost per share of ${ticker}`}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') commit()
          else if (event.key === 'Escape') {
            escapedRef.current = true
            setText(seeded)
            event.currentTarget.blur()
          }
        }}
        className={`text-sm px-3 py-1.5 w-24 text-right tabular-nums rounded-[var(--radius-btn)] border bg-brand-surface text-foreground ${parseCostBasis(text).ok ? 'border-brand-border' : 'border-brand-negative'}`}
      />
    </Tooltip>
  )
}

export function PositionsTable({ valued, onRemove, onCostBasisChange }: PositionsTableProps): JSX.Element {
  const showMissingWarning = valued.missingTickers.length > 0

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr>
              <th className={TH}>Ticker</th>
              <th className={TH}>Name</th>
              <th className={`${TH} text-right`}>Shares</th>
              {valued.cashFixed && <th className={`${TH} text-right`}>Avg cost</th>}
              <th className={`${TH} text-right`}>Weight</th>
              <th className={TH} aria-label="Remove" />
            </tr>
          </thead>
          <tbody>
            {valued.rows.map((row) => (
              <tr key={row.ticker}>
                <td className={`${TD} font-mono text-xs whitespace-nowrap ${row.missing ? 'text-brand-negative' : ''}`}>
                  {row.ticker}
                </td>
                <td className={`${TD} whitespace-nowrap`}>
                  {row.name ?? (row.missing ? 'No longer in Universe' : '—')}
                </td>
                <td className={`${TD} text-right tabular-nums`}>{row.shares === null ? '—' : formatShares(row.shares)}</td>
                {valued.cashFixed && (
                  <td className={`${TD} text-right`}>
                    <CostBasisInput ticker={row.ticker} costBasis={row.costBasis} onCommit={(basis) => onCostBasisChange(row.ticker, basis)} />
                  </td>
                )}
                <td className={`${TD} text-right tabular-nums`}>{formatPercent(row.weight)}</td>
                <td className={`${TD} text-right`}>
                  <Tooltip label={valued.cashFixed
                    ? `Sell some or all of ${row.ticker} at its last close; the proceeds go to cash.`
                    : `Remove ${row.ticker} from this portfolio`}
                  >
                    <button
                      type="button"
                      onClick={() => onRemove(row.ticker)}
                      className="text-xs font-medium px-2 py-1 rounded-[var(--radius-btn)] text-[var(--color-muted)] hover:text-brand-negative hover:bg-brand-border"
                    >
                      Remove
                    </button>
                  </Tooltip>
                </td>
              </tr>
            ))}
            <tr className="bg-brand-positive/10">
              <td className={`${TD} whitespace-nowrap`}>Cash</td>
              <td className={TD} />
              <td className={valued.cashDollars === null ? TD : `${TD} text-right tabular-nums`}>
                {valued.cashDollars === null ? null : (
                  <Tooltip
                    label={valued.cashFixed
                      ? 'Cash in dollars, saved with this portfolio. It stays fixed while holding weights move with prices.'
                      : "Estimated from your share counts at last closing prices: cash is this portfolio's cash weight of its implied total value. It moves with prices; it isn't the amount you originally typed."}
                  >
                    <span>{formatMoney(valued.cashDollars)}</span>
                  </Tooltip>
                )}
              </td>
              {valued.cashFixed && <td className={TD} />}
              <td className={`${TD} text-right tabular-nums`}>{formatPercent(valued.cashWeight)}</td>
              <td className={TD} />
            </tr>
            <tr>
              <td className={`${TD} font-semibold`}>Total</td>
              <td className={TD} />
              <td className={TD} />
              {valued.cashFixed && <td className={TD} />}
              <td className={`${TD} text-right tabular-nums font-semibold`}>{formatPercent(100)}</td>
              <td className={TD} />
            </tr>
          </tbody>
        </table>
      </div>

      {showMissingWarning && (
        <p className="text-xs text-brand-negative mt-2">
          {valued.missingTickers.length === 1
            ? `${valued.missingTickers[0]} is no longer in the Universe.`
            : `${valued.missingTickers.join(', ')} are no longer in the Universe.`}
        </p>
      )}
    </div>
  )
}
