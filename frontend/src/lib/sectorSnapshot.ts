const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-02" -> "02 Dec 2026". Splits the string rather than parsing a Date: an ISO date parses as UTC, and a local zone could shift the day. */
export function formatAsof(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day} ${MONTHS[Number(month) - 1]} ${year}`
}

/** A theme's company count as his table prints it: 81 -> "81 cos" (1 -> "1 cos"). */
export function membersLabel(n: number): string {
  return `${n} cos`
}
