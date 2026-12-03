import type { MacroCoverage, MacroDataStatus } from '../api/client'
import { formatDateTime, formatShortDate } from './macroData'

export const STALE_DAYS = 14 // the coworker's OLD_DAYS: warn when older than this
export const MIN_COVERAGE = 0.95 // the coworker's breadth-coverage floor

const NAME: Record<string, string> = { factset: 'FactSet pull', macro: 'Bloomberg macro file', pmis: 'PMI file' }

/** The calendar date of `iso` in `timeZone` (default the browser's), as YYYY-MM-DD. */
export function localDate(iso: string, timeZone?: string): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(
    new Date(iso),
  )
}

/** Whole days from `from` to `to`, both YYYY-MM-DD. Computed with Date.UTC, so DST cannot shift it. */
export function daysBetween(from: string, to: string): number {
  const [fy, fm, fd] = from.split('-').map(Number)
  const [ty, tm, td] = to.split('-').map(Number)
  return (Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86400000
}

function plainDate(ymd: string): string {
  const [year, month, day] = ymd.split('-')
  return `${day}/${month}/${year.slice(-2)}`
}

/** Warnings for the Macro page, in display order. An empty list means nothing to warn about. */
export function macroWarnings(
  status: MacroDataStatus,
  coverage: MacroCoverage[] | undefined,
  now: Date,
  timeZone?: string,
): string[] {
  if (status.serving === 'snapshot_file')
    return ['The page shows the bundled 2 Dec snapshot, not your uploads. Open Data to see why.']
  const warnings: string[] = []
  if (status.last_build?.status === 'failure')
    warnings.push(
      `The last rebuild failed (${formatDateTime(status.last_build.started_at, timeZone)}), so the page still shows the previous data. Open Data for the error.`,
    )
  const today = localDate(now.toISOString(), timeZone)
  for (const slot of status.slots) {
    const name = NAME[slot.id] ?? slot.label
    const live = slot.versions.find((v) => v.live)
    if (!live) {
      warnings.push(`No ${name} is live. Upload one from Data.`)
      continue
    }
    if (slot.id === 'factset' && live.data_through !== null) {
      const days = daysBetween(live.data_through, today)
      if (days > STALE_DAYS)
        warnings.push(
          `The ${name} is ${days} days old (data through ${plainDate(live.data_through)}). Pull a fresh copy at the terminal and upload it from Data.`,
        )
    } else if (slot.id !== 'factset') {
      const days = daysBetween(localDate(live.uploaded_at, timeZone), today)
      if (days > STALE_DAYS)
        warnings.push(
          `The ${name} was uploaded ${days} days ago (${formatShortDate(live.uploaded_at, timeZone)}). Pull a fresh copy at the terminal and upload it from Data.`,
        )
    }
  }
  const fetched = status.prices.newest_fetched_at
  if (fetched === null)
    warnings.push('No constituent prices are stored, so Price Breadth shows n/a. Download prices from Data.')
  else {
    const days = daysBetween(localDate(fetched, timeZone), today)
    if (days > STALE_DAYS)
      warnings.push(
        `Constituent prices were last downloaded ${days} days ago (${formatShortDate(fetched, timeZone)}). Download fresh prices from Data.`,
      )
    const low = coverage?.filter((c) => c.n_total > 0 && c.n_used / c.n_total < MIN_COVERAGE) ?? []
    if (low.length)
      warnings.push(
        `Price Breadth is less reliable where under 95% of stocks are priced: ${low.map((c) => `${c.label} ${c.n_used}/${c.n_total}`).join(', ')}. Download prices again from Data.`,
      )
  }
  return warnings
}
