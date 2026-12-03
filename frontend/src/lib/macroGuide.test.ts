import { describe, expect, it } from 'vitest'
import { MACRO_GUIDE } from './macroGuide'

describe('Macro guide', () => {
  it('has the thirteen sections in order', () => {
    expect(MACRO_GUIDE.map((section) => section.heading)).toEqual([
      'What the scorecard answers',
      'The eleven markets',
      'The economy: eight indicators',
      'From reading to colour',
      'The stock market: four signals',
      'What forward earnings means',
      'Revisions Momentum versus Earnings Breadth',
      'Putting it together',
      'The macro-versus-market chart',
      'Where the data comes from',
      'Using it',
      'Limits',
      'Glossary',
    ])
  })

  it('has complete punctuated text and no arrows', () => {
    expect(MACRO_GUIDE).toHaveLength(13)
    for (const section of MACRO_GUIDE) {
      for (const paragraph of section.paragraphs) {
        expect(paragraph.trim()).not.toBe('')
        expect(paragraph.endsWith('.') || paragraph.endsWith('?')).toBe(true)
        expect(paragraph).not.toContain('→')
      }
      for (const entry of section.entries) {
        expect(entry.term.trim()).not.toBe('')
        expect(entry.text.trim()).not.toBe('')
        expect(entry.text.endsWith('.') || entry.text.endsWith('?')).toBe(true)
        expect(entry.text).not.toContain('→')
      }
    }
  })

  it('preserves the specified guide details', () => {
    expect(MACRO_GUIDE[3].paragraphs.join(' ')).toContain('since 2006')
    expect(MACRO_GUIDE[3].paragraphs.join(' ')).toContain('over 4 months old')
    expect(MACRO_GUIDE[4].entries.some((entry) => entry.text.includes('Green at 60% or more, red at 50% or less'))).toBe(true)
    expect(MACRO_GUIDE[7].paragraphs.join(' ')).toContain('+0.4 or more is green')
    expect(MACRO_GUIDE[5].entries).toHaveLength(5)
  })
})
