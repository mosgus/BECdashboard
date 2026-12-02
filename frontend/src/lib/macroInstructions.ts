export interface SlotInstructions {
  where: string
  steps: string[]
  note: string
}

/** Where all three files live in the coworker's scorecard folder, shown once above the file list. */
export const INSTRUCTIONS_OVERVIEW =
  "All three files come from the scorecard folder's 1_terminal. The two Bloomberg files must be refreshed at a Bloomberg terminal; the FactSet pull works on any computer with the FactSet Excel add-in."

export const SLOT_INSTRUCTIONS: Record<string, SlotInstructions> = {
  factset: {
    where: 'Any computer with the FactSet Excel add-in. No Bloomberg terminal needed.',
    steps: [
      'Open 1_terminal/FactSet_CY_Pull.xlsx with the FactSet add-in loaded.',
      'Let it refresh. Wait until no cell shows #Calc and every tab, SPY-US through EWT-US, has filled.',
      'Save it in place, keeping the name. No values copy is needed; the values Excel saves alongside the formulas are what gets read.',
      'Upload that file here.',
    ],
    note: 'Saved before the refresh finished? The upload is refused, naming the tab that is still empty.',
  },
  macro: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/Bloomberg_Macro_Data_Live.xlsx and let the Bloomberg add-in refresh every tab. If a tab stays blank, use Bloomberg ribbon > Refresh Worksheet.',
      'Make a values copy: on each tab, select all, Copy, then Paste Special > Values.',
      "Save As Bloomberg_Macro_Data_Live_<yyyy-mm-dd>.xlsx, with today's date, in 1_terminal/saved pulls. The Credit tab can be deleted.",
      'Upload the dated values copy, not the live file.',
    ],
    note: 'The live file is refused because it still contains formulas. Each pull holds the full history, so only the newest one is needed.',
  },
  pmis: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/PMIs.xlsx and let Bloomberg refresh the newest months.',
      'Save it in place. No values copy is needed.',
      'Upload PMIs.xlsx.',
    ],
    note: 'History through Oct 2026 is pasted S&P Global data; later months come from Bloomberg formulas. A month that did not refresh stays blank and is left out.',
  },
}
