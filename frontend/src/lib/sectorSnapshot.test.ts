import { describe, expect, it } from 'vitest'
import { formatAsof, membersLabel } from './sectorSnapshot'

describe('formatAsof', () => {
  it('prints an ISO date as dd Mon yyyy', () => {
    expect(formatAsof('2026-12-02')).toBe('02 Dec 2026')
    expect(formatAsof('2027-01-09')).toBe('09 Jan 2027')
  })
})

describe('membersLabel', () => {
  it('prints the company count as "N cos"', () => {
    expect(membersLabel(81)).toBe('81 cos')
    expect(membersLabel(1)).toBe('1 cos')
  })
})
