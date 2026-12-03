# Contract 0230 — audit

**Status:** accepted (2026-12-02), with a binding finding for phase 5.

## Verdict

Accepted: the contract is met. The rebuild from parsed inputs peaks at **226–230 MB** (budget 240 MB, baseline 506 MB) and runs in 1.9 s instead of 3.5 s,
with the snapshot sha **`dae3b4e201a769cb` unchanged**, so it is byte-identical.

## What the planner re-ran

- **Tool integrity:** `sector_port_check.py` and `sector_mem_check.py` match the planner's recorded hashes. **The existing sector tests are unchanged against `HEAD`.**
- `sector_mem_check.py`, twice: 226 MB and 230 MB, sha unchanged, WITHIN BUDGET.
- The pandas-2 reference was regenerated. `sector_port_check.py` `inputs`/`breadth`/`rotation`/`page` are all IDENTICAL.
- The full suite has 1227 passed (1214 + 13 new memory tests). The dependency grep is clean.

## Judgement on the method

- **Exactness is proven, not argued:** the same sha, four exact modes, the unmodified tests, and the coder's own per-function HEAD-vs-new equality checks.
  The coder also found that NumPy does not promise last-wins for repeated multi-dimensional index assignment, made the rule explicit,
  and added a test that fails if it flips.
- **The cost, recorded honestly:** the readability rule ("must still read as his model") is only **partly** met. His function boundaries survive as thin
  public wrappers, and the docstrings explain the encoding. But the internals of `weekly_eps`, both `revisions`, `membership_on` and the group-by
  are now dense NumPy tables and `bincount` keys, not his pandas lines. **When the coworker reissues his model, his change can no longer be
  pasted across line by line; it must be re-ported against these internals,** with `sector_port_check.py` as the safety net. Gunnar should know this
  is the price of fitting 512 MB. The planner accepts it, because no other in-instance option exists under his constraints.
- **Margin:** about 10–14 MB on macOS. Linux, Render's platform, likely returns freed memory more readily, which helps rather than hurts.

## Binding finding for phase 5: the per-pull memory growth

- Every stored weekly pull's parsed `hist` is about **52k rows / 4.5 MB**, and today's `build_from_parsed` loads **all** pulls at once. With 10–14 MB of
  margin, the budget would be exceeded after **2–3 more weekly pulls**, and a year of pulls would add over 200 MB.
- **Fix, verified by the planner on the real files:** fold pulls into the merged history **one at a time**, oldest first. Each fold puts the new pull's
  rows (with the home-listing rename applied) ahead of the previous merged frame, then runs `drop_duplicates(["id", "fpr", "date"])`. The result equals
  `load_hist(archive, all_pulls)` in values **and row order**: 649,949 rows, identical.
- Growth per pull is then a few thousand rows. The 11-18 pull added about 29k to the archive's history; the 12-02 pull added about 6.5k.
- So phase 5 must:
  - keep each raw parsed pull (for audit and signed delete);
  - stream them into the rebuild one at a time, never holding all of them;
  - hold only the merged history plus the small per-pull pieces (members, trend, BDH series, total return, FX).
- `sector_mem_check.py` must then be extended to simulate about 52 pulls.
