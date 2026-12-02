import { describe, expect, it } from 'vitest'
import { SLOT_INSTRUCTIONS } from './macroInstructions'

describe('macro slot instructions', () => {
  it('defines instructions for the three slots', () => {
    expect(Object.keys(SLOT_INSTRUCTIONS).sort()).toEqual(['factset', 'macro', 'pmis'])
  })

  it('provides a location, at least three steps, and a note for every slot', () => {
    for (const instructions of Object.values(SLOT_INSTRUCTIONS)) {
      expect(instructions.where.trim()).not.toBe('')
      expect(instructions.note.trim()).not.toBe('')
      expect(instructions.steps.length).toBeGreaterThanOrEqual(3)
    }
  })

  it('preserves the values-copy and FactSet refresh details', () => {
    expect(SLOT_INSTRUCTIONS.macro.steps[1]).toBe(
      'Make a values copy: on each tab, select all, Copy, then Paste Special > Values.',
    )
    expect(SLOT_INSTRUCTIONS.factset.steps[1]).toContain('#Calc')
  })
})
