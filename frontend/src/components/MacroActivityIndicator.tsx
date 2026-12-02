import { useEffect, useSyncExternalStore } from 'react'
import type { JSX } from 'react'
import { useLocation } from 'react-router-dom'
import {
  latestMacroActivity,
  macroActivityLabel,
  macroActivityStore,
  subscribeMacroActivity,
} from '../lib/macroActivity'
import { Tooltip } from './Tooltip'

const TOOLTIP =
  'Macro scorecard data is updating in the background: constituent prices download from Yahoo (about 8 minutes), then the scorecard rebuilds (about 2 minutes). You can keep using the app. The Macro page reloads itself when this finishes.'

export function MacroActivityIndicator(): JSX.Element | null {
  const active = useSyncExternalStore(macroActivityStore.subscribe, macroActivityStore.isActive)
  const activity = useSyncExternalStore(subscribeMacroActivity, latestMacroActivity)
  const { pathname } = useLocation()

  // One check on app load and one per navigation. The store ignores checks while a watch runs.
  useEffect(() => {
    macroActivityStore.check()
  }, [pathname])

  const label = macroActivityLabel(activity)
  if (!active || label === null) return null

  return (
    <Tooltip label={TOOLTIP}>
      <span role="status" className="flex items-center gap-2 mx-2 md:mx-4 text-xs text-[var(--color-muted)]">
        <span
          aria-hidden="true"
          className="inline-block h-3.5 w-3.5 shrink-0 rounded-full border-2 border-current border-t-transparent opacity-70 motion-safe:animate-spin"
        />
        <span className="hidden md:inline whitespace-nowrap">{label}</span>
      </span>
    </Tooltip>
  )
}
