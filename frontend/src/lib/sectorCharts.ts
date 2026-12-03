const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Bar fills by rank status (his BAR): top 3 / middle / bottom 3. */
export const BAR_FILL = { g: '#0F7B4D', y: '#B8C1CC', r: '#C0152F' } as const
/** Rank-history cell tints by rank status (his TINT). */
export const RANK_TINT = { g: '#CFE8DC', y: '#F4F5F7', r: '#F5D0D6' } as const
/** Text on the light heatmap and rank cells, in both themes (his INK). */
export const CELL_INK = '#1F2933'
export const CELL_WHITE = '#FFFFFF'

/** Python's format(v, '+.0%'): y = v * 100 (one float multiply); round half to even only when y is exactly a half,
 * otherwise to nearest. The sign is '+' for v >= 0 and '-' for v < 0, including when the rounded value is 0 ("-0%"). */
export function pct0(v: number): string {
  const y = v * 100
  const floor = Math.floor(y)
  const rounded = y - floor === 0.5 ? (floor % 2 === 0 ? floor : floor + 1) : Math.round(y)
  return `${v < 0 ? '-' : '+'}${Math.abs(rounded)}%`
}

export interface BarLayout {
  width: number
  height: number
  x0: number
  items: { x: number; width: number; labelX: number }[]
}

const BAR_W = 330
const BAR_LABEL_W = 128
const BAR_ROW = 21
const BAR_TOP = 8
const BAR_VALUE_ROOM = 50

/** His bars_svg geometry for values in display order: a zero line in the middle when any value is negative, at the
 * label edge otherwise, and a bar is always at least 1 wide. */
export function barLayout(values: number[]): BarLayout {
  const room = BAR_W - BAR_LABEL_W - BAR_VALUE_ROOM
  const m = Math.max(Math.max(...values.map(Math.abs)), 1e-9)
  const negative = Math.min(...values) < 0
  const x0 = negative ? BAR_LABEL_W + room / 2 : BAR_LABEL_W
  const span = negative ? room / (2 * m) : room / m
  return {
    width: BAR_W,
    height: BAR_TOP + BAR_ROW * values.length + 8,
    x0,
    items: values.map((v) => {
      const w = v * span
      return { x: x0 + Math.min(w, 0), width: Math.max(Math.abs(w), 1), labelX: x0 + Math.max(w, 0) + 5 }
    }),
  }
}

function monthIndex(iso: string): number {
  return Number(iso.split('-')[1]) - 1
}

/** "2025-12-26" -> "Dec 2025" (heatmap hover). */
export function monthYear(iso: string): string {
  return `${MONTHS[monthIndex(iso)]} ${iso.split('-')[0]}`
}

/** "2025-12-26" -> "Dec 25" (heatmap column header). */
export function monthShortYear(iso: string): string {
  return `${MONTHS[monthIndex(iso)]} ${iso.split('-')[0].slice(2)}`
}

/** His rank-history month labels: at each date whose month differs from the previous label's, "Mon", plus " yy" when
 * the month is January or it is the first date. */
export function monthTicks(isoDates: string[]): { index: number; label: string }[] {
  const ticks: { index: number; label: string }[] = []
  let last: number | null = null
  isoDates.forEach((iso, index) => {
    const month = monthIndex(iso)
    if (month === last) return
    ticks.push({ index, label: month === 0 || index === 0 ? monthShortYear(iso) : MONTHS[month] })
    last = month
  })
  return ticks
}

const EXACT_DIGITS = 30

/** Python's format(v, `.${digits}f`). JavaScript's toFixed rounds an exact binary half up (17.25 -> "17.3"); Python rounds it
 * to even ("17.2"). Every other value already agrees with toFixed. A value is an exact half when its exact decimal
 * expansion (which toFixed produces, given enough digits) is a 5 followed by zeros at the rounding position. */
export function pyFixed(v: number, digits: number): string {
  const exact = v.toFixed(digits + EXACT_DIGITS)
  if (!exact.endsWith(`5${'0'.repeat(EXACT_DIGITS - 1)}`)) return v.toFixed(digits)
  const truncated = exact.slice(0, exact.length - EXACT_DIGITS).replace(/\.$/, '')
  const lastKept = Number(truncated[truncated.length - 1])
  return lastKept % 2 === 0 ? truncated : v.toFixed(digits)
}

/** Day number of an ISO date, via Date.UTC on the split string (never a Date parsed from the text: a zone would shift the day). */
export function isoDay(iso: string): number {
  const [year, month, day] = iso.split('-').map(Number)
  return Date.UTC(year, month - 1, day) / 86_400_000
}

/** His year labels: for each year from (year of t0) + 1 to (year of t1), the year, but when t1 - t0 > 2500 days only
 * the years divisible by 4. */
export function yearTicks(t0Iso: string, t1Iso: string): number[] {
  const first = Number(t0Iso.slice(0, 4)) + 1
  const last = Number(t1Iso.slice(0, 4))
  const sparse = isoDay(t1Iso) - isoDay(t0Iso) > 2500
  const years: number[] = []
  for (let year = first; year <= last; year++) {
    if (!sparse || year % 4 === 0) years.push(year)
  }
  return years
}

const PANEL_TOP = 8
const PANEL_PLOT = 120 - 8 - 18

/** His panel y-scale: T = 8, ih = 94: T + (hi - clamp(v, lo, hi)) / (hi - lo) * ih. */
export function panelY(v: number, lo: number, hi: number): number {
  return PANEL_TOP + ((hi - Math.min(Math.max(v, lo), hi)) / (hi - lo)) * PANEL_PLOT
}

/** His hover search: binary search the sorted px for x, then the nearer of the two neighbours (on a tie, the later one). */
export function nearestIndex(px: readonly number[], x: number): number {
  let lo = 0
  let hi = px.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (px[mid] < x) lo = mid
    else hi = mid
  }
  return Math.abs(px[lo] - x) < Math.abs(px[hi] - x) ? lo : hi
}
