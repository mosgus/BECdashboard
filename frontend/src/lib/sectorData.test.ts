import { describe, expect, it } from 'vitest'
import type { MacroBuild, SectorDataStatus, SectorPullOut } from '../api/client'
import { freshnessWarning, historyLine, newestLivePull, pulledText, statusLines } from './sectorData'

const UTC = 'UTC'

function pull(overrides: Partial<SectorPullOut> = {}): SectorPullOut {
  return {
    id: 1,
    pulled: '2026-12-02',
    starts: '2026-08-04',
    filename: 'Sector_Theme_Update_2026-12-02_values.xlsx',
    size_bytes: 692320,
    uploaded_by: 'Gunnar Balch',
    uploaded_at: '2026-12-03T10:00:00Z',
    deleted_by: null,
    deleted_at: null,
    ...overrides,
  }
}

function status(overrides: Partial<SectorDataStatus> = {}): SectorDataStatus {
  return {
    archive: { loaded_by: 'Gunnar', loaded_at: '2026-12-03T09:00:00Z', size_bytes: 1 },
    pulls: [pull()],
    gate: { allowed: true, opens_window: true, window_closes_at: null, locked_until: null },
    last_update: null,
    update_running: false,
    serving: 'snapshot_file',
    snapshot_built_at: null,
    ...overrides,
  }
}

function update(overrides: Partial<MacroBuild>): MacroBuild {
  return { status: 'success', started_at: '2026-12-03T10:00:00Z', finished_at: '2026-12-03T10:05:00Z', result: 'refolded 3', error: null, ...overrides }
}

describe('historyLine', () => {
  it('says who uploaded a live pull and when', () => {
    expect(historyLine(pull(), UTC)).toBe('02 Dec 2026 · Gunnar Balch uploaded this on 03/12/26')
  })

  it('adds who deleted a deleted pull and when', () => {
    const deleted = pull({ deleted_by: 'Ana', deleted_at: '2026-12-04T09:00:00Z' })
    expect(historyLine(deleted, UTC)).toBe('02 Dec 2026 · Gunnar Balch uploaded this on 03/12/26 · deleted by Ana on 04/12/26')
  })
})

describe('newestLivePull', () => {
  it('skips a deleted first entry', () => {
    const deleted = pull({ id: 2, pulled: '2026-12-09', deleted_by: 'Ana', deleted_at: '2026-12-10T09:00:00Z' })
    expect(newestLivePull([deleted, pull()])?.id).toBe(1)
  })

  it('is null when every pull is deleted or there are none', () => {
    expect(newestLivePull([])).toBeNull()
    expect(newestLivePull([pull({ deleted_by: 'Ana', deleted_at: '2026-12-10T09:00:00Z' })])).toBeNull()
  })

  it('formats the pull date', () => {
    expect(pulledText('2026-12-02')).toBe('02 Dec 2026')
  })
})

describe('statusLines', () => {
  it('says only that it is updating while an update runs', () => {
    const running = status({ update_running: true, last_update: update({}), serving: 'uploads', snapshot_built_at: '2026-12-03T10:05:00Z' })
    expect(statusLines(running, UTC)).toEqual(['Updating the page now. This takes a few minutes.'])
  })

  it('names a failed update and the time it started', () => {
    const failed = status({ last_update: update({ status: 'failure', error: 'The fold step failed: boom', result: null, finished_at: null }) })
    expect(statusLines(failed, UTC)).toEqual([
      'The last update failed (03/12/26 10:00): The fold step failed: boom. The page still shows the previous data.',
    ])
  })

  it('says so when a failure recorded no message', () => {
    const failed = status({ last_update: update({ status: 'failure', error: null }) })
    expect(statusLines(failed, UTC)[0]).toContain('no error message was recorded')
  })

  it('shows the build time and the last update when serving the uploads', () => {
    const built = status({ serving: 'uploads', snapshot_built_at: '2026-12-03T10:05:00Z', last_update: update({}) })
    expect(statusLines(built, UTC)).toEqual([
      'Page built from the uploaded pulls on 03/12/26 10:05.',
      'Last update: refolded 3 (03/12/26 10:05).',
    ])
  })

  it('shows the fixed snapshot line alone before the first update', () => {
    expect(statusLines(status(), UTC)).toEqual(['The page shows the fixed 2 Dec 2026 snapshot until the first update finishes.'])
  })
})

describe('freshnessWarning', () => {
  const pulls = [pull({ pulled: '2026-12-02' })]

  it('is null at exactly 14 days', () => {
    expect(freshnessWarning(pulls, new Date('2026-12-16T12:00:00Z'), UTC)).toBeNull()
  })

  it('warns from 15 days', () => {
    expect(freshnessWarning(pulls, new Date('2026-12-17T12:00:00Z'), UTC)).toBe(
      'The newest weekly pull is 15 days old (02 Dec 2026). Upload a fresh one from Data.',
    )
  })

  it('measures from the newest live pull, not a deleted newer one', () => {
    const withDeleted = [pull({ id: 2, pulled: '2026-12-16', deleted_by: 'Ana', deleted_at: '2026-12-17T00:00:00Z' }), pull()]
    expect(freshnessWarning(withDeleted, new Date('2026-12-17T12:00:00Z'), UTC)).toContain('15 days old (02 Dec 2026)')
  })

  it('is null with no live pull', () => {
    expect(freshnessWarning([], new Date('2026-12-17T12:00:00Z'), UTC)).toBeNull()
  })
})
