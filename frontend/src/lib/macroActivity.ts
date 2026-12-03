import { getMacroActivity } from '../api/client'
import type { MacroActivity, MacroPriceJob } from '../api/client'
import { formatDateTime } from './macroData'
import { createSweepStore } from './sweepStore'
import type { SweepStore } from './sweepStore'

/** The header spinner's text, or null when nothing is updating. */
export function macroActivityLabel(activity: MacroActivity | null): string | null {
  if (activity === null) return null
  const { prices } = activity
  if (prices.state === 'running') {
    if (prices.phase === 'retrying') return 'Downloading Macro prices (retrying)'
    if (prices.chunk !== null && prices.chunks !== null) {
      return `Downloading Macro prices (${prices.chunk}/${prices.chunks})`
    }
    return 'Downloading Macro prices'
  }
  if (activity.rebuild_running) return 'Rebuilding Macro scorecard'
  return activity.sector_running ? 'Updating Sectors & Themes' : null
}

/** The Data dialog's status line for the price job. */
export function priceJobText(job: MacroPriceJob, now: Date, timeZone?: string): string {
  switch (job.state) {
    case 'running':
      // Retrying is checked first: the server keeps the last chunk numbers while it retries.
      if (job.phase === 'retrying') return 'Downloading now: retrying the tickers that came back empty.'
      if (job.chunk !== null && job.chunks !== null) return `Downloading now: batch ${job.chunk} of ${job.chunks}.`
      return 'Downloading now.'
    case 'interrupted':
      return job.error ?? 'The last download stopped before it finished. Start it again.'
    case 'failed':
      return `The last download failed: ${job.error ?? 'no error message was recorded'}`
    case 'idle':
      if (job.next_manual_at !== null && new Date(job.next_manual_at) > now) {
        return `Downloads automatically after each FactSet upload. Manual download available after ${formatDateTime(job.next_manual_at, timeZone)}.`
      }
      return 'Downloads automatically after each FactSet upload.'
  }
}

let latest: MacroActivity | null = null
const listeners = new Set<() => void>()

export function latestMacroActivity(): MacroActivity | null {
  return latest
}

export function subscribeMacroActivity(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** One watcher for the whole app, rendered by the header. Polls only while something is updating. */
export const macroActivityStore: SweepStore = createSweepStore({
  poll: async () => {
    const activity = await getMacroActivity()
    const changed = JSON.stringify(activity) !== JSON.stringify(latest)
    latest = activity
    if (changed) for (const listener of [...listeners]) listener()
    return { active: macroActivityLabel(activity) !== null }
  },
  intervalMs: 5_000,
  timeoutMs: 30 * 60_000,
})
