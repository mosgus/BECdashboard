import { useCallback, useEffect, useState } from 'react'
import type { JSX } from 'react'
import { ApiError, getMacroData, getMacroScorecard } from '../api/client'
import type { MacroDataStatus, MacroScorecardResponse } from '../api/client'
import { MacroDataDialog } from '../components/MacroDataDialog'
import { MacroWarnings } from '../components/MacroWarnings'
import { MacroFundamentals } from '../components/MacroFundamentals'
import { HelpButton } from '../components/GuidePanel'
import { MacroGuide } from '../components/MacroGuide'
import { MacroQuadrant } from '../components/MacroQuadrant'
import { MacroScorecard } from '../components/MacroScorecard'
import { SectorsThemes } from '../components/SectorsThemes'
import { Tooltip } from '../components/Tooltip'
import { macroActivityStore } from '../lib/macroActivity'
import { cachedLoader } from '../lib/macroStore'
import { macroWarnings } from '../lib/macroWarnings'
import '../styles/macro.css'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: MacroScorecardResponse }

type Tab = 'equity' | 'econ'
type View = 'markets' | 'sectors'

// One fetch per page load. Coming back to the tab reuses it, and a reload asks the server, which
// answers 304 when the snapshot is unchanged.
const loadMacroScorecard = cachedLoader(getMacroScorecard)

/** The scorecard project's Market Scorecards page (scorecard.html), rendered natively: a
 * Developed / Emerging switch, then the equity scorecard with its macro-vs-market quadrant and
 * fundamentals charts, or the economic scorecard. Data is a static snapshot (GET /macro/scorecard). */
export function MacroPage(): JSX.Element {
  const [state, setState] = useState<State>({ status: 'loading' })
  const [dataStatus, setDataStatus] = useState<MacroDataStatus | null>(null)
  const [groupKey, setGroupKey] = useState<string | null>(null)
  const [view, setView] = useState<View>('markets')
  const [tab, setTab] = useState<Tab>('equity')
  const [dataOpen, setDataOpen] = useState(false)
  const [guideOpen, setGuideOpen] = useState(false)

  useEffect(() => {
    loadMacroScorecard()
      .then((data) => setState({ status: 'ready', data }))
      .catch((err: unknown) => {
        setState({
          status: 'error',
          message: err instanceof ApiError ? err.message : 'Failed to load the macro scorecard.',
        })
      })
  }, [])

  // GET /macro/data, for the freshness warnings. A failure (e.g. no database) keeps what is shown, and the first one shows nothing.
  const loadDataStatus = useCallback(() => {
    getMacroData()
      .then(setDataStatus)
      .catch(() => {})
  }, [])

  useEffect(() => {
    loadDataStatus()
  }, [loadDataStatus])

  // A new snapshot was built while the Data dialog was open. Refreshes the load-once cache; the server
  // answers 304 when nothing changed. A failure keeps the data already on screen.
  const reloadScorecard = useCallback(() => {
    loadMacroScorecard.refresh()
      .then((data) => setState({ status: 'ready', data }))
      .catch(() => {})
    loadDataStatus()
  }, [loadDataStatus])

  // A price download and rebuild this page was watching has finished: pick up the new snapshot.
  useEffect(() => macroActivityStore.onEnded(reloadScorecard), [reloadScorecard])

  // The snapshot carries licensed vendor data (FactSet, Bloomberg, S&P Global); the scorecard
  // project asks for the page to be kept out of search indexes at minimum.
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex'
    document.head.appendChild(meta)
    return () => meta.remove()
  }, [])

  const groups = state.status === 'ready' ? state.data.groups : []
  const warnings =
    dataStatus === null ? [] : macroWarnings(dataStatus, state.status === 'ready' ? state.data.coverage : undefined, new Date())
  const group = groups.find((g) => g.key === groupKey) ?? groups[0]

  return (
    <div className="min-h-screen bg-background text-foreground">
      <main className="viz-root max-w-[1120px] mx-auto px-4 sm:px-6 pt-10 pb-20">
        <div className="flex items-end justify-between gap-6 flex-wrap mb-7">
          <div>
            <h1 className="text-[1.875rem] font-bold tracking-tight text-brand-primary">Macro</h1>
            <p className="text-[0.9375rem] font-light text-[var(--color-muted)] mt-1.5">
              Macro analysis of the broader economy & financial markets.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <HelpButton
              tooltip="Open a guide to reading the Macro scorecard: what each colour and column means"
              onClick={() => setGuideOpen(true)}
            />
            <Tooltip label="Download sample data and upload new files to update this page">
            <button
              type="button"
              onClick={() => setDataOpen(true)}
              className="inline-flex items-center gap-2 text-sm font-medium px-4 py-2 rounded-[var(--radius-btn)] bg-brand-primary text-black hover:opacity-90"
            >
              <svg aria-hidden="true" width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
              Data
            </button>
            </Tooltip>
          </div>
        </div>

        <div className="tabbar viewbar" role="group" aria-label="Macro view">
          <Tooltip label="Show the country scorecards: equity and economic conditions by market">
            <button type="button" aria-pressed={view === 'markets'} onClick={() => setView('markets')}>
              Markets
            </button>
          </Tooltip>
          <Tooltip label="Show the sector and theme rotation scorecards (Bloomberg Intelligence model)">
            <button type="button" aria-pressed={view === 'sectors'} onClick={() => setView('sectors')}>
              Sectors & Themes
            </button>
          </Tooltip>
        </div>

        {view === 'markets' ? (
          <>
            <MacroWarnings warnings={warnings} />

            {state.status === 'loading' && <p className="text-sm text-[var(--color-muted)]">Loading…</p>}
            {state.status === 'error' && <p className="text-sm text-brand-negative">{state.message}</p>}

            {group && (
              <>
                <div className="tabbar groupbar" role="group" aria-label="Market group">
                  {groups.map((g) => (
                    <button key={g.key} type="button" aria-pressed={g.key === group.key} onClick={() => setGroupKey(g.key)}>
                      {g.label}
                    </button>
                  ))}
                </div>
                <div className="tabbar" role="group" aria-label="Scorecard">
                  <button type="button" aria-pressed={tab === 'equity'} onClick={() => setTab('equity')}>
                    Equity Scorecard
                  </button>
                  <button type="button" aria-pressed={tab === 'econ'} onClick={() => setTab('econ')}>
                    Economic Scorecard
                  </button>
                </div>

                {tab === 'equity' ? (
                  <div key={group.key}>
                    <MacroScorecard scorecard={group.equity} />
                    <MacroQuadrant groupKey={group.key} groupLabel={group.label} points={group.quadrant} />
                    <MacroFundamentals
                      groupLabel={group.label}
                      regions={group.charts.regions}
                      metrics={group.charts.metrics}
                    />
                  </div>
                ) : (
                  <MacroScorecard key={group.key} scorecard={group.econ} econ />
                )}
              </>
            )}
          </>
        ) : (
          <SectorsThemes />
        )}
      </main>
      <MacroDataDialog
        open={dataOpen}
        onClose={() => setDataOpen(false)}
        onSnapshotChanged={reloadScorecard}
        initialSection={view === 'sectors' ? 'sectors' : 'markets'}
      />
      {guideOpen && <MacroGuide onClose={() => setGuideOpen(false)} />}
    </div>
  )
}
