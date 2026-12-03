# Contract 0229 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted, first time.

## What the planner re-ran

- **Backend:** `test_macro_sectors_route.py` 3 passed, and the full suite 1214 passed (1211 + 3).
- **Frontend:** `tsc` OK, `npm run test` 602 (600 + 2), `build` OK. The chunk-size warning predates this change; the 0224 report already
  noted it. `oxlint` is clean on all six files, and `awk 'length > 300'` prints nothing.
- **Criteria 4–6:** one `<MacroWarnings`, one `<SectorsThemes`, no `new Date` in the lib. The JSON check prints `['Sectors', 'Baskets'] 2026-12-02 11 10`.
- **Criterion 7:** the committed `sector_snapshot.json` minus `generated_at` **equals** `build_from_parsed` on the real files, whose output
  `sector_port_check.py page` already proved identical to the coworker's page.
- **Criterion 8, the planner render.** It ran on an isolated stack: a stub on :8765 serving the two real hard_data files, Vite on :5180 and Chrome on :9334.
  Gunnar's :8000/:5173 were untouched.
  - The default view has Markets pressed and the Markets page text unchanged (Developed Market Equity Scorecard and its grid).
  - **Sectors & Themes:** the snapshot line, then "Sector Rotation Scorecard", "S&P 500 SECTORS | AS OF 02 DEC 2026", 11 rows in his
    order (Health Care … Communication Services), 55 colour cells, and a full tooltip on the first cell.
  - **Themes:** "GS Theme Rotation Scorecard", 10 rows with "14 cos" style labels, 40 cells, and the switch pressed correctly.
  - Back to **Markets** restores the scorecards. There was no exception or console error.

## Notes

- **The view restructure only moved the Markets JSX into a branch.** The diff shows the same elements in the same order. The scorecard
  still loads on mount, and the header, dialog, guide and `noindex` are unchanged.
- **The Sectors | Themes selection resets when you leave and return** (the component unmounts), while the Markets selections persist.
  The coder flagged it, and it is acceptable for now. If Gunnar wants it remembered, lift the state into MacroPage. That is a trivial follow-up.
- **The contract said "three small rules" and listed four.** That was the planner's miscount; all four are in.
- The generator matches pulls case-insensitively, as required.
