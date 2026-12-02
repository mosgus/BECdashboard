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
      "File > Save As Bloomberg_Macro_Data_Values_<yyyy-mm-dd>.xlsx, with today's date, in 1_terminal/saved pulls. The live file stays untouched for next week.",
    )
    expect(SLOT_INSTRUCTIONS.factset.steps[1]).toContain('#Calc')
  })
})
