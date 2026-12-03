import { describe, expect, it } from 'vitest'
import type { MacroCoverage, MacroDataStatus, MacroSlot, MacroVersion } from '../api/client'
import { daysBetween, localDate, macroWarnings } from './macroWarnings'

function slot(id: string, label: string, dataThrough: string | null, uploadedAt: string, live = true): MacroSlot {
  const version: MacroVersion = {
    id: 1,
    filename: `${id}.xlsx`,
    size_bytes: 1,
    data_through: dataThrough,
    uploaded_by: 'Gunnar',
    uploaded_at: uploadedAt,
    reverted_by: null,
    reverted_at: null,
    live,
  }
  return {
    id,
    label,
    source: 'test',
    filename: version.filename,
    market: null,
    versions: [version],
    gate: { allowed: true, opens_window: true, window_closes_at: null, locked_until: null },
    can_revert: false,
  }
}
const FRESH_SLOTS = [
  slot('factset', 'FactSet CY pull (estimates and ETF holdings)', '2026-12-01', '2026-12-01T15:00:00Z'),
  slot('macro', 'Bloomberg macro series', '2026-10-31', '2026-12-01T15:00:00Z'),
  slot('pmis', 'S&P Global PMIs', '2026-10-01', '2026-12-01T15:00:00Z'),
]
const OK_COVERAGE: MacroCoverage[] = [
  { key: 'US', label: 'U.S.', n_used: 489, n_total: 503 },
  { key: 'CA', label: 'Canada', n_used: 77, n_total: 81 },
]
function status(overrides: Partial<MacroDataStatus> = {}): MacroDataStatus {
  return {
    slots: FRESH_SLOTS,
    slots_filled: 3,
    serving: 'uploads',
    snapshot_built_at: '2026-12-01T15:00:00Z',
    last_build: null,
    prices: { tickers: 1796, newest_fetched_at: '2026-12-01T16:00:00Z' },
    price_job: {
      state: 'idle',
      phase: null,
      chunk: null,
      chunks: null,
      started_at: null,
      finished_at: null,
      error: null,
      requested_by: null,
      next_manual_at: null,
    },
    ...overrides,
  }
}
const run = (s: MacroDataStatus, cov: MacroCoverage[] | undefined, now: string, zone = 'UTC') =>
  macroWarnings(s, cov, new Date(now), zone)
describe('macroWarnings', () => {
  it('fresh dates and lagging readings do not warn', () =>
    expect(run(status(), OK_COVERAGE, '2026-12-10T12:00:00Z')).toEqual([]))
  it('exactly 14 days is not stale', () => expect(run(status(), OK_COVERAGE, '2026-12-15T12:00:00Z')).toEqual([]))
  it('reports all 15-day ages in order', () =>
    expect(run(status(), OK_COVERAGE, '2026-12-16T12:00:00Z')).toEqual([
      'The FactSet pull is 15 days old (data through 01/12/26). Pull a fresh copy at the terminal and upload it from Data.',
      'The Bloomberg macro file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.',
      'The PMI file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.',
      'Constituent prices were last downloaded 15 days ago (01/12/26). Download fresh prices from Data.',
    ]))
  it('snapshot serving suppresses other warnings', () =>
    expect(run(status({ serving: 'snapshot_file', slots_filled: 1 }), OK_COVERAGE, '2026-12-16T12:00:00Z')).toEqual([
      'The page shows the bundled 2 Dec snapshot, not your uploads. Open Data to see why.',
    ]))
  it('reports failed rebuild first', () =>
    expect(
      run(
        status({
          last_build: {
            status: 'failure',
            started_at: '2026-12-09T14:05:00Z',
            finished_at: '2026-12-09T14:06:00Z',
            result: null,
            error: 'boom',
          },
        }),
        OK_COVERAGE,
        '2026-12-10T12:00:00Z',
      ),
    ).toEqual([
      'The last rebuild failed (09/12/26 14:05), so the page still shows the previous data. Open Data for the error.',
    ]))
  it('reports missing live slot', () =>
    expect(
      run(
        status({
          slots: [
            ...FRESH_SLOTS.slice(0, 2),
            slot('pmis', 'S&P Global PMIs', '2026-10-01', '2026-12-01T15:00:00Z', false),
          ],
        }),
        OK_COVERAGE,
        '2026-12-16T12:00:00Z',
      ),
    ).toEqual([
      'The FactSet pull is 15 days old (data through 01/12/26). Pull a fresh copy at the terminal and upload it from Data.',
      'The Bloomberg macro file was uploaded 15 days ago (01/12/26). Pull a fresh copy at the terminal and upload it from Data.',
      'No PMI file is live. Upload one from Data.',
      'Constituent prices were last downloaded 15 days ago (01/12/26). Download fresh prices from Data.',
    ]))
  it('ignores FactSet with no data date', () =>
    expect(
      run(
        status({ slots: [slot('factset', 'FactSet', null, '2026-12-01T15:00:00Z')] }),
        undefined,
        '2026-12-10T12:00:00Z',
      ),
    ).toEqual([]))
  it('reports only below-floor positive coverage', () =>
    expect(
      run(
        status(),
        [
          { key: 'CA', label: 'Canada', n_used: 76, n_total: 81 },
          { key: 'US', label: 'U.S.', n_used: 489, n_total: 503 },
          { key: 'JP', label: 'Japan', n_used: 95, n_total: 100 },
          { key: 'UK', label: 'U.K.', n_used: 60, n_total: 65 },
          { key: 'XX', label: 'Nowhere', n_used: 0, n_total: 0 },
        ],
        '2026-12-10T12:00:00Z',
      ),
    ).toEqual([
      'Price Breadth is less reliable where under 95% of stocks are priced: Canada 76/81, U.K. 60/65. Download prices again from Data.',
    ]))
  it('allows absent coverage', () => expect(run(status(), undefined, '2026-12-10T12:00:00Z')).toEqual([]))
  it('suppresses coverage when there are no prices', () =>
    expect(
      run(
        status({ prices: { tickers: 0, newest_fetched_at: null } }),
        [
          { key: 'CA', label: 'Canada', n_used: 76, n_total: 81 },
          { key: 'US', label: 'U.S.', n_used: 489, n_total: 503 },
          { key: 'JP', label: 'Japan', n_used: 95, n_total: 100 },
          { key: 'UK', label: 'U.K.', n_used: 60, n_total: 65 },
          { key: 'XX', label: 'Nowhere', n_used: 0, n_total: 0 },
        ],
        '2026-12-10T12:00:00Z',
      ),
    ).toEqual(['No constituent prices are stored, so Price Breadth shows n/a. Download prices from Data.']))
  it('uses the requested calendar time zone', () => {
    const one = status({
      slots: [slot('macro', 'Bloomberg macro series', '2026-10-31', '2026-12-01T03:00:00Z')],
      prices: { tickers: 1796, newest_fetched_at: '2026-12-14T16:00:00Z' },
    })
    expect(run(one, undefined, '2026-12-15T12:00:00Z', 'UTC')).toEqual([])
    expect(run(one, undefined, '2026-12-15T12:00:00Z', 'America/New_York')).toEqual([
      'The Bloomberg macro file was uploaded 15 days ago (30/11/26). Pull a fresh copy at the terminal and upload it from Data.',
    ])
  })
  it('counts whole calendar days through DST', () => {
    expect(daysBetween('2026-11-01', '2026-12-01')).toBe(30)
    expect(daysBetween('2026-03-07', '2026-03-09')).toBe(2)
    expect(daysBetween('2026-12-01', '2026-12-01')).toBe(0)
  })
  it('formats local dates', () => {
    expect(localDate('2026-12-01T03:00:00Z', 'UTC')).toBe('2026-12-01')
    expect(localDate('2026-12-01T03:00:00Z', 'America/New_York')).toBe('2026-11-30')
  })
})
