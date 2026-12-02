export interface SlotInstructions {
  where: string
  steps: string[]
  note: string
}

/** Where all three files live in the coworker's scorecard folder, shown once above the file list. */
export const INSTRUCTIONS_OVERVIEW =
  "All three files come from the scorecard folder's 1_terminal. Refresh them once a week: the two Bloomberg files at a Bloomberg terminal, the FactSet pull at a FactSet terminal. Never open and save the live files on a computer without Bloomberg or FactSet: the formulas break and the numbers are lost until the next refresh."

export const SLOT_INSTRUCTIONS: Record<string, SlotInstructions> = {
  factset: {
    where: 'A FactSet terminal, or any computer with the FactSet Excel add-in.',
    steps: [
      'Open 1_terminal/FactSet_CY_Pull.xlsx and refresh it with the FactSet add-in.',
      'Wait until every tab, SPY-US through EWT-US, has loaded and no cell shows #Calc.',
      'Save it in place, keeping the name. No values copy is needed.',
      'Upload that file here.',
    ],
    note: 'Saved before the refresh finished? The upload is refused, naming the tab that is still empty.',
  },
  macro: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/Bloomberg_Macro_Data_Live.xlsx, refresh it (Bloomberg ribbon > Refresh Workbook) and wait until every cell has loaded.',
      "File > Save As Bloomberg_Macro_Data_Values_<yyyy-mm-dd>.xlsx, with today's date, in 1_terminal/saved pulls. The live file stays untouched for next week.",
      'In the new copy, on each tab: click the corner square above row 1, press Ctrl+C, then Home > Paste > Paste Values. Then Save.',
      'Upload that values copy, not the live file.',
    ],
    note: 'The live file is refused because it still contains formulas. Each pull holds the full history, so only the newest one is needed.',
  },
  pmis: {
    where: 'A Bloomberg terminal.',
    steps: [
      'Open 1_terminal/PMIs.xlsx, refresh it (Bloomberg ribbon > Refresh Workbook) and wait until every cell has loaded.',
      "File > Save As PMIs_Values_<yyyy-mm-dd>.xlsx, with today's date, in 1_terminal/saved pulls. The live file stays untouched for next week.",
      'In the new copy, on each tab: click the corner square above row 1, press Ctrl+C, then Home > Paste > Paste Values. Then Save.',
      'Upload that values copy, not PMIs.xlsx itself.',
    ],
    note: 'PMIs.xlsx is refused because it still contains formulas. A month that did not refresh stays blank and is left out.',
  },
}
