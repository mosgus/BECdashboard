import { useEffect, useState } from 'react'
import type { JSX } from 'react'
import { ApiError, getSectorSnapshot } from '../api/client'
import type { SectorSnapshot } from '../api/client'
import { cachedLoader } from '../lib/macroStore'
import { formatAsof } from '../lib/sectorSnapshot'
import { SectorCharts } from './SectorCharts'
import { SectorTable } from './SectorTable'
import { Tooltip } from './Tooltip'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: SectorSnapshot }

// One fetch per page load, like the Markets scorecard: switching tabs back and forth reuses it.
const loadSectorSnapshot = cachedLoader(getSectorSnapshot)

const UNIVERSE_TOOLTIP: Record<string, string> = {
  Sectors: 'Show the 11 S&P 500 sectors, ranked on momentum, revisions, earnings trend and relative value',
  Baskets: 'Show the 10 Goldman Sachs themes, ranked on momentum, revisions and earnings trend',
}

/** The Sectors & Themes view of the Macro page: a Sectors | Themes switch over the rank-coloured scorecard.
 * Data is a fixed snapshot (GET /macro/sectors) until uploads are connected. */
export function SectorsThemes(): JSX.Element {
  const [state, setState] = useState<State>({ status: 'loading' })
  const [universeKey, setUniverseKey] = useState<string | null>(null)

  useEffect(() => {
    loadSectorSnapshot()
      .then((data) => setState({ status: 'ready', data }))
      .catch((err: unknown) => {
        setState({
          status: 'error',
          message: err instanceof ApiError ? err.message : 'Failed to load the sector scorecards.',
        })
      })
  }, [])

  if (state.status === 'loading') return <p className="text-sm text-[var(--color-muted)]">Loading…</p>
  if (state.status === 'error') return <p className="text-sm text-brand-negative">{state.message}</p>

  const universes = state.data.universes
  const universe = universes.find((u) => u.key === universeKey) ?? universes[0]

  return (
    <>
      <div className="tabbar groupbar" role="group" aria-label="Universe">
        {universes.map((u) => (
          <Tooltip key={u.key} label={UNIVERSE_TOOLTIP[u.key] ?? u.title}>
            <button type="button" aria-pressed={u.key === universe.key} onClick={() => setUniverseKey(u.key)}>
              {u.label}
            </button>
          </Tooltip>
        ))}
      </div>
      <p className="text-sm text-[var(--color-muted)] mb-4">
        {`Fixed snapshot, data as of ${formatAsof(universe.asof)}. Weekly updates from uploads are not connected yet.`}
      </p>
      <SectorTable universe={universe}>
        <SectorCharts universe={universe} />
      </SectorTable>
    </>
  )
}
