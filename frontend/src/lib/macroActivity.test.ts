import { describe, expect, it } from 'vitest'
import type { MacroActivity, MacroPriceJob } from '../api/client'
import { macroActivityLabel, priceJobText } from './macroActivity'
import { formatDateTime } from './macroData'

const IDLE_JOB: MacroPriceJob = {
  state: 'idle',
  phase: null,
  chunk: null,
  chunks: null,
  started_at: null,
  finished_at: null,
  error: null,
  requested_by: null,
  next_manual_at: null,
}

function activity(prices: Partial<MacroPriceJob>, rebuild_running = false): MacroActivity {
  return { prices: { ...IDLE_JOB, ...prices }, rebuild_running }
}

describe('macroActivityLabel', () => {
  it('is null when there is no activity or nothing is running', () => {
    expect(macroActivityLabel(null)).toBeNull()
    expect(macroActivityLabel(activity({}))).toBeNull()
    expect(macroActivityLabel(activity({ state: 'failed', error: 'boom' }))).toBeNull()
  })

  it('shows the batch count while downloading', () => {
    expect(macroActivityLabel(activity({ state: 'running', phase: 'downloading', chunk: 7, chunks: 18 }))).toBe(
      'Downloading Macro prices (7/18)',
    )
  })

  it('says retrying, even though the server keeps the last batch numbers', () => {
    expect(macroActivityLabel(activity({ state: 'running', phase: 'retrying' }))).toBe(
      'Downloading Macro prices (retrying)',
    )
    expect(macroActivityLabel(activity({ state: 'running', phase: 'retrying', chunk: 18, chunks: 18 }))).toBe(
      'Downloading Macro prices (retrying)',
    )
  })

  it('has no numbers before the first batch', () => {
    expect(macroActivityLabel(activity({ state: 'running', phase: 'downloading' }))).toBe('Downloading Macro prices')
  })

  it('shows the rebuild once the download is over', () => {
    expect(macroActivityLabel(activity({}, true))).toBe('Rebuilding Macro scorecard')
  })

  it('prefers the download over a rebuild running at the same time', () => {
    expect(macroActivityLabel(activity({ state: 'running', chunk: 2, chunks: 18 }, true))).toBe(
      'Downloading Macro prices (2/18)',
    )
  })
})

describe('priceJobText', () => {
  const NOW = new Date('2026-12-02T20:00:00Z')
  const NEXT = '2026-12-03T19:59:34Z'
  const text = (prices: Partial<MacroPriceJob>): string => priceJobText({ ...IDLE_JOB, ...prices }, NOW, 'UTC')

  it('describes a running download', () => {
    expect(text({ state: 'running', phase: 'downloading', chunk: 4, chunks: 18 })).toBe(
      'Downloading now: batch 4 of 18.',
    )
    expect(text({ state: 'running', phase: 'retrying', chunk: 18, chunks: 18 })).toBe(
      'Downloading now: retrying the tickers that came back empty.',
    )
    expect(text({ state: 'running', phase: 'downloading' })).toBe('Downloading now.')
  })

  it('shows the recorded message for an interrupted run, or a default', () => {
    expect(text({ state: 'interrupted', error: 'The server restarted.' })).toBe('The server restarted.')
    expect(text({ state: 'interrupted' })).toBe('The last download stopped before it finished. Start it again.')
  })

  it('shows why the last download failed', () => {
    expect(text({ state: 'failed', error: 'Yahoo said no' })).toBe('The last download failed: Yahoo said no')
    expect(text({ state: 'failed' })).toBe('The last download failed: no error message was recorded')
  })

  it('says when the manual download opens again, while the cooldown lasts', () => {
    expect(text({ next_manual_at: NEXT })).toBe(
      `Downloads automatically after each FactSet upload. Manual download available after ${formatDateTime(NEXT, 'UTC')}.`,
    )
  })

  it('is the plain text with no cooldown, or one that has ended', () => {
    expect(text({})).toBe('Downloads automatically after each FactSet upload.')
    expect(priceJobText({ ...IDLE_JOB, next_manual_at: NEXT }, new Date('2026-12-04T00:00:00Z'), 'UTC')).toBe(
      'Downloads automatically after each FactSet upload.',
    )
  })
})

describe('macroActivityLabel for Sectors & Themes', () => {
  it('says the sector page is updating when only that is running', () => {
    expect(macroActivityLabel({ ...activity({}), sector_running: true })).toBe('Updating Sectors & Themes')
  })

  it('lets a Markets job win when both run', () => {
    expect(macroActivityLabel({ ...activity({ state: 'running', phase: 'downloading', chunk: 2, chunks: 18 }), sector_running: true })).toBe(
      'Downloading Macro prices (2/18)',
    )
    expect(macroActivityLabel({ ...activity({}, true), sector_running: true })).toBe('Rebuilding Macro scorecard')
  })

  it('is null when sector_running is false or absent', () => {
    expect(macroActivityLabel({ ...activity({}), sector_running: false })).toBeNull()
    expect(macroActivityLabel(activity({}))).toBeNull()
  })
})
