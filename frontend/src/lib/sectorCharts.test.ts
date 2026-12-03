import { describe, expect, it } from 'vitest'
import { barLayout, isoDay, monthShortYear, monthTicks, monthYear, nearestIndex, panelY, pct0, pyFixed, yearTicks } from './sectorCharts'

describe('pct0', () => {
  it.each([
    [0.125, '+12%'],
    [0.135, '+14%'],
    [-0.125, '-12%'],
    [0, '+0%'],
    [-0.001, '-0%'],
    [0.3, '+30%'],
    [0.005, '+0%'],
    [0.015, '+2%'],
    [-0.015, '-2%'],
    [0.2649, '+26%'],
    [-0.0046, '-0%'],
    [0.5, '+50%'],
  ])('prints %f as %s, like Python', (v, text) => {
    expect(pct0(v)).toBe(text)
  })
})

describe('barLayout', () => {
  function expectLayout(values: number[], height: number, x0: number, items: [number, number, number][]): void {
    const got = barLayout(values)
    expect(got.height).toBe(height)
    expect(got.x0).toBeCloseTo(x0, 1)
    expect(got.items).toHaveLength(items.length)
    items.forEach(([x, width, labelX], i) => {
      expect(got.items[i].x).toBeCloseTo(x, 1)
      expect(got.items[i].width).toBeCloseTo(width, 1)
      expect(got.items[i].labelX).toBeCloseTo(labelX, 1)
    })
  }

  it('centres the zero line when a value is negative', () => {
    expectLayout([0.195, 0.116, -0.065], 79, 204, [
      [204, 76, 285],
      [204, 45.2, 254.2],
      [178.7, 25.3, 209],
    ])
  })

  it('puts the zero line at the label edge when nothing is negative, and keeps a zero bar 1 wide', () => {
    expectLayout([0.3, 0.1, 0], 79, 128, [
      [128, 152, 285],
      [128, 50.7, 183.7],
      [128, 1, 133],
    ])
  })

  it('draws all-negative bars to the left of the centre line', () => {
    expectLayout([-0.2, -0.4], 58, 204, [
      [166, 38, 209],
      [128, 76, 209],
    ])
  })
})

describe('month labels', () => {
  it('labels each new month, with the year on the first date and on January', () => {
    expect(monthTicks(['2025-12-05', '2025-12-12', '2026-01-02', '2026-01-09', '2026-02-06'])).toEqual([
      { index: 0, label: 'Dec 25' },
      { index: 2, label: 'Jan 26' },
      { index: 4, label: 'Feb' },
    ])
  })

  it('formats a month with its year', () => {
    expect(monthYear('2025-12-26')).toBe('Dec 2025')
    expect(monthShortYear('2026-01-30')).toBe('Jan 26')
  })
})

describe('pyFixed', () => {
  it.each([
    [17.25, 1, '17.2'],
    [1.125, 2, '1.12'],
    [2.675, 2, '2.67'],
    [0.125, 2, '0.12'],
    [17.35, 1, '17.4'],
    [1.0, 2, '1.00'],
    [22.45, 1, '22.4'],
    [0.995, 2, '0.99'],
    [21.75, 1, '21.8'],
    [1.25, 1, '1.2'],
    [-17.25, 1, '-17.2'],
    [-21.75, 1, '-21.8'],
  ])('prints %f to %i places as %s, like Python', (v, digits, text) => {
    expect(pyFixed(v, digits)).toBe(text)
  })
})

describe('yearTicks', () => {
  it('keeps only years divisible by 4 on a long axis', () => {
    expect(yearTicks('2010-01-01', '2026-12-02')).toEqual([2012, 2016, 2020, 2024])
  })

  it('keeps every year on a short axis', () => {
    expect(yearTicks('2022-01-07', '2026-12-02')).toEqual([2023, 2024, 2025, 2026])
  })
})

describe('panelY', () => {
  it.each([
    [0, -0.4, 0.4, 55],
    [0.4, -0.4, 0.4, 8],
    [-0.4, -0.4, 0.4, 102],
    [0.6, -0.4, 0.4, 8],
    [0.1, -0.4, 0.4, 43.25],
    [1.0, 0.9, 1.4, 83.2],
  ])('maps %f in [%f, %f] to %f', (v, lo, hi, y) => {
    expect(panelY(v, lo, hi)).toBeCloseTo(y, 6)
  })
})

describe('nearestIndex', () => {
  it.each([
    [24, 1],
    [26, 2],
    [25, 2],
    [0, 0],
    [99, 3],
  ])('finds the point nearest %f: index %i (a tie takes the later one)', (x, index) => {
    expect(nearestIndex([10, 20, 30, 40], x)).toBe(index)
  })

  it('handles a single point', () => {
    expect(nearestIndex([10], 99)).toBe(0)
  })
})

describe('isoDay', () => {
  it('counts whole days between ISO dates', () => {
    expect(isoDay('2026-01-02') - isoDay('2025-12-26')).toBe(7)
  })
})
