# Contract 0224 — audit

**Status:** accepted after Rework 1 (2026-12-02). First round: behaviour correct, tests weaker than specified.

## What was claimed

COMPLETE, with:
- `build_snapshot` coverage;
- the frontend rules, page fetch and banner;
- 2 backend tests and 13 frontend cases;
- every verification command passing.

## What the planner found

**Re-run, all pass:**
- `test_macro_snapshot.py`: 22 passed.
- Full backend suite: 1158 passed.
- `tsc` passes.
- `macroWarnings.test.ts`: 13 passed.
- Full frontend suite: 600 passed in 42 files.
- `build` and `oxlint` pass.
- The grep counts match: one `<MacroWarnings`, two `loadDataStatus()`, and the four expected files.

**Implementation: accepted as written.**
- `macroWarnings.ts` follows the §4 table rule for rule. Rule 4 sits in the `else` branch of 3a, which is equivalent to "skip rule 4 when 3a fires".
- `MacroWarnings.tsx` matches §6 exactly.
- The `MacroPage.tsx` wiring matches §6: one mount fetch, one in `reloadScorecard`, and the dependency list is updated.
- The backend change is the §1 code verbatim.
- No files outside the list were changed.

**Planner-run render (criterion 9): PASS.**
- The setup was an isolated stack: a stub API on :8765 serving the bundled snapshot plus `coverage`, with Canada at 70/81, and `/macro/data` with every date set to 2026-11-01. Vite ran on :5180 and Chrome on :9334. Gunnar's :8000 and :5173 were untouched.
- The "Check the data" box rendered directly under the header with exactly these five messages: FactSet 31 days, Bloomberg 31 days, PMI 31 days, prices 31 days, and "Canada 70/81".
- There was no exception, and the scorecard rendered below the box.

**The defects are all in the tests:**

1. **The backend test was not transcribed as specified. Its name now claims something it no longer checks.**
   - §2's `test_coverage_lists_every_market` became `test_snapshot_coverage_matches_price_breadth`.
   - It dropped the label check, the int check, `0 < n_used`, and, most importantly, the assertion that each `n_used/n_total` appears in the Price Breadth tooltip.
   - That cross-check is the only thing proving the new data is the *same figure* the breadth cell shows, which is the contract's whole premise ("the coworker's own figure"). A test named "matches price breadth" that never compares against Price Breadth is worse than a plainly named weak test.
   - The planner ran §2's exact test against the current code, and it passes. The code is right; only the protection is missing.
2. **Frontend case 6 uses `toContain`.**
   - §5 says each case asserts the whole array with `toEqual`, and case 6 says there is **no** "PMI file was uploaded" message.
   - `toContain` cannot check that absence. An implementation that emitted both the "not live" message *and* an age message would pass.
3. **Case 10 uses a one-entry coverage list instead of the case-8 list.** This is minor, and it still proves suppression, but it is not what was specified.
4. **The test file is collapsed.** Its lines run up to 571 characters (see the `coders-collapse-tsx` pattern). The contract's `awk` criterion did not cover the test file. That is the planner's gap, closed in Rework 1.

**Precedent, not blame.** None of this changes behaviour today, which is exactly why it matters. When a contract pins a test's text, the coder transcribes it; renaming or thinning a specified test is narrowing scope without saying so. If a pinned test looks wrong, the answer is `BLOCKED`.

## Rework 1 — audit: ACCEPTED (2026-12-02)

The planner re-ran everything, and it all passes:
- `test_macro_snapshot.py`: 22 passed.
- Full backend suite: 1158 passed.
- `tsc` passes.
- `macroWarnings.test.ts`: 13 passed.
- Full frontend suite: 600 passed.
- `build` and `oxlint` are clean, and the 300-character `awk` check is clean.

Each rework check holds:
- **R1:** the two §2 names are present, and no `test_snapshot_coverage` remains.
- **R2:** the tooltip cross-check is present, once.
- **R3:** no `toContain` remains.
- **R4:** nothing is over 200 characters.

On the content:
- The backend tests are now §2 verbatim, including the tooltip cross-check.
- Case 6 asserts the whole four-string array, which proves there is no age message for a slot with no live file.
- Case 10 uses the case-8 list.

**Logic unchanged by prettier.** The coder flagged this as unverified. The planner compared `macroWarnings.ts` line by line against
its pre-rework text: the conditions, branches and message strings are identical, and only line breaks moved. The Rework-1 render
pass therefore still stands. No logic file changed, so it was not re-run.

**On the coder's case-10 note.** It is right that dropping the `n_total > 0` guard would not be caught, but nothing could catch it:
`0 / 0` is `NaN`, and `NaN < 0.95` is false, so a zero-total market is never listed with or without the guard. The guard is harmless
and makes the intent explicit. It is not a test gap.

**What is good here, concretely.** The rework stayed exactly in bounds: tests plus a formatting-only pass, with no logic files touched.
The report also volunteered the one thing it could not verify, the prettier diff, instead of asserting it.
