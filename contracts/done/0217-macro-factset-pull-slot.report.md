# Report — Contract 0217

**Outcome:** COMPLETE
**Agent:** sonnet

**First run:** `BLOCKED`, correctly, on `tests/test_macro_snapshot.py:49`. Criterion 2 dated the template's LATEST row 2 Nov, but
criterion 9 said build tests were "unchanged"; the contradiction was the planner's. After a one-line revision (`|  as of 30 Oct 2026` became
`|  as of 02 Nov 2026`), the second run made only that edit.
- Suite: 1107 passed.
- Greps: all as specified.

**Coder additions, accepted:**
- **A1 identifier check.** Without it, his Date-column rename silently fails and a `KeyError` follows.
- **Reads only the 11 tabs.** The frames are identical, and a damaged extra sheet can't fail the upload.
- **`_variant` helpers add a Notes sheet** instead of writing A3, which is a date row in the PMI template.
- **Test changes stay within criterion 12:**
  - CY and constituents parser tests rewritten for `factset`;
  - wrong-market, Germany/Eurozone and per-template tests deleted, with EZ and China suffix coverage moved into the `load_constituents` test;
  - store and API-data tests moved from `cons_spx` to `pmis`;
  - the build `inputs_key` string updated.

## Audit

**Accepted.** I re-ran the suite (1107 passed) and read the new parser. `_dates`, `_weekly`, `_estimates` and `_holdings` are line-for-line
ports of `factset_pull.py`, apart from reading from bytes.

**Planner-run, 2026-12-02** (`/tmp/be_0217/check.py`, run with `-B`, so nothing was written under `reference files/`):
- **Criterion 13:** `parse_slot("factset", FactSet_CY_Pull.xlsx)` gives all **33/33 frames `DataFrame.equals`-identical** to his
  `factset_pull.estimates()`/`holdings()`. `data_through` is 2026-11-27.
- **Live `Bloomberg_Macro_Data_Live.xlsx`:** refused with the formulas message. The dated values copy parses, with `data_through` 2026-11-30.
- **`PMIs.xlsx`:** `data_through` is **2026-10-01**, not 2027-12-01.
- **End to end:** `parse_inputs` on the three real files, then the port with `today = 2026-11-30`:
  - econ cards are **IDENTICAL** to his output;
  - the full snapshot shows the same 101 differences as the 0216 audit, **every one a Price Breadth dependent**, because there is no price cache. There are 0 differences elsewhere.

**Tooling:** `contracts/tools/macro_port_check.py` now points at the reissued project: 3 inputs, today = 2026-11-30, and an empty price frame
with a NOTE when `prices_cache.pkl` is absent. Its `econ` mode reports IDENTICAL. `full` reports 101, all of them price-breadth dependents.

**Known gap, accepted as minor:** `data_through` is the newest dated row, even when its EPS is blank. His real file is unaffected.
