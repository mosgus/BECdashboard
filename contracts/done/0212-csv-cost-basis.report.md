# Report — Contract 0212

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported in chat on 2026-11-30, claiming:
- 554 tests pass (+12);
- tsc, build and oxlint are clean;
- the long-line count in `NewPortfolioDialog.tsx` stays 4, and the `<Tooltip` count stays 15 (the import control was lifted into a `const`, not duplicated);
- criterion 18 is left to the planner.

It also disclosed these deviations:
- a blank `# realized_gain:` value fails;
- `carried` is attached on every success path;
- the Edit preset import control has a wrapper `div`;
- `Object.hasOwn` is used for the ticker lookup.

## Audit

**Accepted. The frontend work is correct, but the feature does not work end to end yet because of my contract,
not the code.**

**What I re-ran (planner):** every static check matches the coder's report:
- tsc exits 0, 554/554 tests pass, the build is OK;
- oxlint is clean;
- the awk check prints 4 and nothing;
- the `<Tooltip` count is 15.

**Render checks:** run against an isolated stub API (`/universe` and `/presets`, :8782) plus Vite on :5182, with the
admin flag seeded in sessionStorage. The stub preset's CSV was `ticker,shares,cost_basis\nXLK,10,50\nMS,20,\nGLD,5,40\nCASH,1000,\n`.
- **Ops → preset card → Edit preset:**
  - the heading is "Edit preset" and the name is "BEC Portfolio";
  - **Import CSV is present**, and the preset `<select>` is absent;
  - the notice reads "Average costs for 2 holdings come with this file. They are kept if the portfolio is shares-based."
- **`/portfolios` → New portfolio → select BEC preset:** the same notice appears. **Create portfolio** stores
  `XLK:50, MS:none, GLD:40`, cash $1000. So the basis survives preset → composer → `buildDraftPortfolio` → storage.

**The deviations are accepted:**
- **A blank `# realized_gain:` fails.** This is the right call. `Number('')` is `0`, so a blank value would silently import a zero gain. That is the fabricated-number failure REBUILD.md forbids for the basis.
- **The ticker lookup uses `Object.hasOwn`.** This is correct, because a plain `in` check would match a ticker named like an object-prototype key.
- **Stale notice count after the user deletes rows.** This is cosmetic. The count describes the file, not the draft.

**Defect, mine: the backend rejects exactly the preset this feature exists for.** The contract's
Out of scope said the presets API treats CSV as "opaque text". That is wrong:
- `PresetIn.validate_csv` (`backend/app/schemas.py`) requires the **first line** to start with `ticker,`.
- A BEC preset with any realized gain serializes with `# realized_gain: …` as its first line, so **saving it returns 422**.
- Presets with a basis but no realized gain still save, because their first line is the header.

I did not check the backend before writing the scope; the coder couldn't have, since the backend was off its file list.

Follow-up: contract 0213, which makes the validator skip leading `#` lines. Until it is deployed, the human-verification step
"update the BEC preset" fails with a save error whenever the portfolio has a realized gain.
