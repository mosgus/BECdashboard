# Report — Contract 0211

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported in chat on 2026-11-30, claiming:
- 542 tests pass (+9);
- tsc, build, oxlint and awk are clean;
- `<Tooltip` count is 3 and `title=` count is 0;
- render checks 15–16 are left to the planner.

It also disclosed four deviations: the render-time re-seed (oxlint `set-state-in-effect`), an Escape ref
flag, an IIFE in the Sell dialog, and an extra `aria-label`. It flagged one gap: `cashFixed` vs `isSharesBased`.

## Audit

**Accepted.** I re-ran every static check from `frontend/` and got the same results:
- tsc exit 0, 542/542 tests, build OK;
- oxlint and awk print nothing;
- `<Tooltip` 3, `title=` 0.

**Render checks (planner-run, 2026-11-30)**

These ran against an isolated stack, so no production data was involved:
- a stub API on :8781 serving only `/universe`, with XLK close 60 / live 61, MS 25, GLD 40;
- `VITE_API_URL=http://127.0.0.1:8781 npx vite --port 5181`;
- a `/tmp/be_0211/smoke.mjs` copy seeding a shares-based portfolio: cash $1,000, realized 12.5, incomplete;
  XLK 10 sh @ basis 50, MS 20 sh with no basis, GLD 5 sh @ basis 50.

Every number matched the hand arithmetic:
- **Holdings:** no exception.
  - XLK `$50.00` / `+$100.00 (+20.00%)`; MS `—` / `—`; GLD `$50.00` / `-$50.00 (-20.00%)`.
  - Summary: `Unrealized: +$50.00 (+6.67%) on 2 of 3 holdings · Realized: +$12.50 (excludes sales of holdings with no avg cost)`.
  - The Price column shows the live 61.00, while Unrealized uses the close of 60. That is the intended split, and the tooltip says so.
- **`/portfolios`:** three Avg cost inputs (50 / blank with the `—` placeholder / 50). The cell was driven through CDP.
  Headless Chrome won't give the page real focus, so `el.blur()` is a no-op there and the test dispatched `focusout` instead.
  - Enter commits (`MS:30` saved).
  - `abc` shows the red border, and blur reverts it to 50 with nothing saved.
  - Clearing plus blur removes the key, not `undefined`.
  - `42.5` plus blur commits.
  - Escape plus blur restores the text and does not commit, so the ref flag works.
- **Sell dialog:**
  - XLK shows `Realizes +$100.00 against an average cost of $50.00 per share.`
  - MS shows the muted "No average cost is set for MS…" line.

**The deviations are all sound.**
- **Re-seed during render.** This is React's documented pattern for deriving state from a changed prop, and it is what kept oxlint clean.
- **Escape flag.** It fixes a real bug the contract's spec would have shipped. Escape blurs the input,
  and without the flag that blur would commit the text Escape was meant to discard.

**The `cashFixed` vs `isSharesBased` gap is my contract's wording, and no app path can reach it.**
`cashDollars` is only ever written when every position has shares:
- creation in shares mode;
- `withCashDollars`, which requires `isSharesBased`;
- `applyPlan`'s `'recomputed'` mode;
- `addPositionBuying`.

The weight-mode cash editor and `removePositionToCash` both drop it. Only hand-edited storage reaches the
mismatch, and even then nothing breaks: the edit simply does nothing. No follow-up.

Not a defect: typing `50.0` over `50` doesn't commit and leaves the text as typed. That is the spec applied literally, and it is harmless.
