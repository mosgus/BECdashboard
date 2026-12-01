# Report — Contract 0209

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported in chat (2026-11-30); summary of claims: all 23 criteria met, six lib files edited,
533/533 tests, no existing assertion changed. Flagged three gaps itself: exact `>`/`<` share comparison
in `applyPlan`, no direct test of `'none'` mode, and key order after normalisation.

## Audit

**Accepted.** The code does what the contract says, the tests assert the contract's literal fixtures,
and the one real defect it surfaced is in the contract, not the implementation.

Re-run by the planner, from `frontend/`:
- `npx tsc -p tsconfig.app.json --noEmit` exits 0
- `npm run test`: 38 files, 533 tests passed
- `npm run build`: built (only the existing chunk-size warning)
- the `: undefined` grep prints nothing

What is good, concretely:
- **No double count on a full sale.** The sale is recorded in exactly one place, `removePositionSelling`.
  `sellPositionWeight`'s full branch only delegates to it, and criterion 6 pins this.
- **No blanket spreads.** `addPositionDiluting` and `removePositionToCash` keep their literals plus
  `...realizedFields`, so the 0131 fallback still drops `cashDollars`.
- **Correct ordering.** `recordSale` is applied *after* `withCashDollars`, so the re-mark cannot discard it.
- **Robust normaliser.** It strips per field, and leaves non-object positions for validation to reject,
  as specified.
- **Test changes are additions only.** Every changed line in the three test files is an addition.

**Defect: Apply counts float noise as a trade. The contract caused it, the coder flagged it.**
The contract said to compare new and old shares with exact `>`/`<`. A planner simulation shows the problem.
I re-sized five holdings to their *own* current weights through `applyPlan`'s formula
(`fraction × sizedValue / close`), and 4 of the 5 came back changed, by 4e-16 to 1.4e-14 shares.
That is not a corner case:
- Optimize holds **pinned** holdings at their current weight, so this happens on most Applys that have a pin.
- A noise "sale" of a holding with an **unknown** basis sets `realizedGainIncomplete` permanently.
  The flag is sticky, so float noise would permanently mark the realized total as incomplete.
- With a known basis the effect is about 1e-13 dollars: invisible, but still wrong in principle.

Follow-up: contract 0210, a relative tolerance in `applyPlan`'s accounting.

Not a defect:
- `'none'` mode is untested directly, but it is the same non-recomputed branch criterion 17 covers.
- The key order after normalisation changes, but nothing reads key order.
