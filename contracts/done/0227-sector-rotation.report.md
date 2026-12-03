# Contract 0227 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted, first time. `sector_rotation.scores` and `backtest` reproduce the coworker's pandas-2.2.3 output on his real archive and 3 pulls.

## What the planner re-ran

- `test_sector_rotation.py`: 9 passed (8 cases; case 2 is split into plain and tie tests). The full suite has 1198 passed (1189 + 9).
- Criterion 3: the two code `stack()` lines (107, 233) both read `.stack().dropna()`; line 6 is the docstring. Criteria 4 and 5: no output.
- **Criterion 6, exact, planner-run.** The pandas-2 reference was regenerated, then `sector_port_check.py rotation` was run:
  - `scores`: 4,668 × 23, exact on every column except `value`. `value` has a max abs diff of 8.99e-15, with identical NaN positions.
    The bound is 1e-12, and the cause is pandas-3 reduction noise, as measured before the contract.
  - `backtest`: 27 × 8, exact.
  - Phase 2's `breadth` is still IDENTICAL.
- **The code, read against his file:** a faithful transcription. Every `_newest_first` and chain-link receives its frames in his order
  (pulls newest first, archive last). The `_fx` currency and archive-FX handling matches his `ADR_FX.exists()` branch.
  The unreachable guards are kept as instructed.

## Memory, for phase 5

- The full model, from already-parsed inputs (`load_hist`, `load_members`, `group_metrics`, `scores`, `backtest`), takes 3.3 s and peaks at
  **490 MB RSS**. That confirms the sector rebuild cannot share Render's 512 MB instance with the web process. The decision is pending with Gunnar.

## Gaps, accepted

- There are no unit tests for `trend_inputs`, `value_inputs`, `value`, `scores` or `backtest` beyond the real-file comparison, which the coder
  flagged. The real files cannot be committed, so CI does not guard these functions against future edits. A future memory-optimisation
  contract must therefore be planner-checked with `sector_port_check.py` (inputs, breadth, rotation), not just by the suite.

**What is good here, concretely.** The coder regenerated the reference and ran the planner's tool before reporting. It broke `dropna()` on
purpose to prove the case-7 tripwire fails. And it listed exactly where the CI coverage stops, rather than implying the suite covers the model.
