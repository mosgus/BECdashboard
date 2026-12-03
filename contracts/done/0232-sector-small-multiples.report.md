# Contract 0232 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted, first time. Phase 7 is complete: the Sectors & Themes view now carries every section of the coworker's page.

## What the planner re-ran

- `tsc` OK, `npm run test` 646 (619 + 27), `build` OK. `oxlint` and `awk 'length > 300'` are clean. There is no `new Date(` and no `className="tip"`.
- **The code:** pixel arrays are memoised per panel, the hover index is per-panel state, the tip is measured and clamped in a layout effect after it shows,
  and `nearestIndex` is his binary search with ties going to the later point. `pyFixed` detects an exact binary half from the exact decimal expansion
  and rounds it to even. The coder checked it against Python on 21,387 values.
- **Planner render** (isolated stack: the stub on :8765 with the real JSON, Vite on :5180, Chrome on :9334):
  - **Sectors:** 12 breadth panels (years 2023–2026, no dashed line) and 11 P/E panels (2012/2016/2020/2024, 11 dashed mean lines).
  - **Themes:** 11 breadth panels and 10 P/E panels.
    - **The planner's criterion 5 was imprecise:** the Themes P/E years are 2020 and 2024 only. Their data starts 2019-10-11, a span of
      2,604 days, which is over his 2,500-day cutoff, so only years divisible by 4 are labelled. That is correct, and the coder flagged it.
  - **Simulated pointer hover** on the first P/E panel:
    - the middle shows "01 Feb 2019: 0.98× (15.7x vs S&P 16.1x)", with the crosshair and dot drawn;
    - the right edge shows "27 Nov 2026: 1.10× (19.2x vs S&P 17.4x)", which matches the JSON's last v/pe/spx (1.1025, 19.2127, 17.4264);
    - the tip stays inside the panel at both edges;
    - `pointerout` hides the tip and the crosshair.
  - A breadth panel hover shows "23 May 2025: -4%".
  - **Dark theme:** the line stroke resolves to white. No exception.

## Notes

- **Touch:** `onPointerMove` on touch screens may lose to scrolling, as the coder flagged. That matches his page, which is pointer-only. It is acceptable.
