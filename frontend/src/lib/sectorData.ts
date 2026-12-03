import type { SectorDataStatus, SectorPullOut } from '../api/client'
import { formatDateTime, formatShortDate } from './macroData'
import { daysBetween, localDate } from './macroWarnings'
import { formatAsof } from './sectorSnapshot'

/** A newest pull older than this many days is stale (the same limit the Markets warnings use). */
export const STALE_PULL_DAYS = 14

/** "2026-12-02" -> "02 Dec 2026". */
export function pulledText(iso: string): string {
  return formatAsof(iso)
}

/** The newest pull that is not deleted. The input is newest first, as the server sends it. */
export function newestLivePull(pulls: SectorPullOut[]): SectorPullOut | null {
  return pulls.find((pull) => pull.deleted_at === null) ?? null
}

/** One history line: the pull date, who uploaded it and when, and (when deleted) who deleted it and when. */
export function historyLine(pull: SectorPullOut, timeZone?: string): string {
  const line = `${pulledText(pull.pulled)} · ${pull.uploaded_by} uploaded this on ${formatShortDate(pull.uploaded_at, timeZone)}`
  if (pull.deleted_by === null || pull.deleted_at === null) return line
  return `${line} · deleted by ${pull.deleted_by} on ${formatShortDate(pull.deleted_at, timeZone)}`
}

/** The Data dialog's status lines: what the page is built from, and how the last update went. */
export function statusLines(data: SectorDataStatus, timeZone?: string): string[] {
  const { last_update: last } = data
  let first: string
  if (data.update_running) {
    first = 'Updating the page now. This takes a few minutes.'
  } else if (last?.status === 'failure') {
    first = `The last update failed (${formatDateTime(last.started_at, timeZone)}): ${last.error ?? 'no error message was recorded'}. The page still shows the previous data.`
  } else if (data.serving === 'uploads' && data.snapshot_built_at !== null) {
    first = `Page built from the uploaded pulls on ${formatDateTime(data.snapshot_built_at, timeZone)}.`
  } else {
    first = 'The page shows the fixed 2 Dec 2026 snapshot until the first update finishes.'
  }
  if (!data.update_running && last?.status === 'success' && last.result !== null && last.finished_at !== null) {
    return [first, `Last update: ${last.result} (${formatDateTime(last.finished_at, timeZone)}).`]
  }
  return [first]
}

/** A warning when the newest live pull is more than STALE_PULL_DAYS old, else null (also when there is no live pull). */
export function freshnessWarning(pulls: SectorPullOut[], now: Date, timeZone?: string): string | null {
  const newest = newestLivePull(pulls)
  if (newest === null) return null
  const days = daysBetween(newest.pulled, localDate(now.toISOString(), timeZone))
  if (days <= STALE_PULL_DAYS) return null
  return `The newest weekly pull is ${days} days old (${pulledText(newest.pulled)}). Upload a fresh one from Data.`
}

/** The steps for getting a weekly pull, rendered like the Markets instructions. */
export const SECTOR_INSTRUCTIONS = {
  where: 'A Bloomberg terminal.',
  steps: [
    'Open the refresh workbook (download it with Refresh workbook, or use 1_terminal/Sector_Theme_Update.xlsx) and refresh every tab (Shift+F9 on each tab), waiting until every cell has loaded.',
    "File > Save As Sector_Theme_Update_<yyyy-mm-dd>_values.xlsx, with today's date, in 1_terminal/saved pulls. The refresh workbook stays untouched for next week.",
    'In the new copy, on each tab: click the corner square above row 1, press Ctrl+C, then Home > Paste > Paste Values. Then Save.',
    'Upload that values copy here.',
  ],
  note: 'Each pull looks back 120 days (Settings!B2), so a weekly upload leaves no gap. After a longer break the upload is refused and tells you the look-back to set.',
}
