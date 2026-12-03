# Contract 0225 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted. The readers reproduce the coworker's pandas-2.2.3 output **exactly** on his real archive and all three real pulls, and every deviation from the
contract was a correct reading of the real data.

## What the planner re-ran

- `test_sector_inputs.py`: 25 passed (11 required, 14 extra). The full suite has 1183 passed, up from the 1158 baseline.
- Criteria 3 and 4 (the greps): no output.
- **Criterion 5, exact, planner-run.** The new tool `contracts/tools/sector_port_check.py` has two halves: `ref` runs his readers under
  `/tmp/ms2_venv` (pandas 2.2.3), and `inputs` runs ours under the backend's pandas 3.
  - **IDENTICAL** `load_hist`: 649,949 rows, index included. **IDENTICAL** `load_members`: 30,444 rows, index included.
  - **IDENTICAL** pull order: his `update_files()`, against `order_pulls` by `Settings!B3`.
  - **IDENTICAL** in each of the 3 pulls: members, the BDH tab set, every BDH frame, `total_return` and `trend`. That includes the 2026-11-18
    pull with its 3-tab BDH set.
  - **IDENTICAL** in the archive: `fwd_pe`, `total_return`, `fx`, all 4 value frames, `reit_ids` (33), `currency` (938) and `trend` (19,698).
  - The tool ignores only pandas-version noise: object vs str, the datetime unit, column-label dtype, and his `fpr` stored as object.
- **Cost:** `parse_archive` takes 5.8 s, and the archive plus 3 pulls plus both merges take 8.6 s on the M-series Mac. Peak RSS was 404 MB in the
  check process, which also holds the reference pickle; the coder measured about 353 MB without it.

## The coder's deviations, judged

- **Text dates in `Settings!B3` and `B4`: correct, and the contract was wrong.** All three real pulls store them as text (`'2026-11-18'`).
  The contract said "a `B3` that is not a date raises", which taken literally rejects every real pull. The coder accepts a date cell, or text
  containing a digit that parses as a date (so pandas' `'today'`/`'now'` are excluded), and documented it. This is the right call.
- **A missing `Members today`, `Total Return` or `Trend today` raises `SectorInputError`.** This slightly widens scope, since tab checks were
  meant for the storage contract. It is justified: his code indexes those tabs directly, so the alternative was a raw `KeyError`. The BDH and
  Hist tabs are still skipped when absent. Accepted.
- **Trend tuples padded to `n_items`.** The contract's own wording caused this. It makes no difference on real files (trend is IDENTICAL).
- **Layout errors re-raised as `SectorInputError` (`IndexError`/`TypeError`/`ValueError`).** They are chained and name the tab and file,
  not swallowed. Accepted.
- **Index gaps kept after `drop_duplicates`, as in his code.** Verified identical.

## Notes carried forward

- **Memory:** parsing the archive alone peaks at about 350 MB. Parsing each upload **once, at upload time**, in a subprocess, and rebuilding
  from stored parsed frames is now the likely shape for phase 5, whatever Render's RAM turns out to be. The rebuild-time memory then
  depends on the model, not on openpyxl. Render RAM is still unanswered.
- **`ParsedPull`/`ParsedArchive` are `frozen=True` dataclasses holding DataFrames.** Their generated `__eq__` raises if two are compared,
  and hashing fails too. Later contracts must not compare or hash them, or must switch to `eq=False`.
- **Not exercised:** a corrupt but validly zipped workbook, which may raise something other than `BadZipFile`/`KeyError`. The upload
  contract should catch it at the boundary.

**What is good here, concretely.** The coder ran his readers against ours on the real files without being asked. It broke its own module
on purpose to prove the tests could fail; that found a weak case 10, which it strengthened. And it reported the contract's B3 mistake
instead of shaping the code to the wording.
