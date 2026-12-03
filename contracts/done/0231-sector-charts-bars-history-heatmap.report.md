# Contract 0231 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted, first time.

## What the planner re-ran

- `tsc` OK. `npm run test` 619 (602 + 17; the 12 `pct0` cases are separate). `build` OK. `oxlint` is clean on all 5 files, and `awk 'length > 300'` prints nothing.
  There are 4 `<title>` elements.
- **The code, read against the contract's geometry from his `bars_svg`, `rank_history_svg` and `breadth_heatmap_svg`:** it matches. That covers the label x of 120,
  the bar height of 13, the 150/13/22/22 and 150/54/24/24 grids, the `+30` and `+4` widths, and the `#latest` label. `pct0` detects a tie as
  `y - floor === 0.5` and rounds to even. The coder also checked it against Python on 5,811 values.
- **Planner render** (isolated stack: the stub on :8765 serving the real hard_data JSON, Vite on :5180, Chrome on :9334):
  - **Sectors:** the 3 headings, 4 bar charts, 11 rank rows and 12 heatmap rows.
  - **Themes:** 3 bar charts, 10 rank rows and 11 heatmap rows.
  - The sampled `<title>`s equal the JSON:
    - "Information Technology, Dec 2025: +10%" (0.1041);
    - "Health Care: +19.4% (rank 1 of 11)";
    - "Health Care, week of 05 Dec 2025: rank 3 of 11";
    - the Themes equivalents ("GS AI Software, Dec 2025: +0%" from 0.0027, and so on).
  - `stroke="var(--ink)"` resolves in the browser: navy in light theme, white in dark.
  - **Dark theme:** white labels and headings on the `rgb(22, 27, 34)` card, and the heatmap and rank cell text stays `#1F2933` on light cells.
  - No exception.

## Notes

- **A `-0` input prints `+0%`,** following the contract's "+ for v >= 0", whereas Python prints `-0%`. The data cannot hold negative zero
  (missing values are `null`), so this is accepted. Recorded so a future reader does not mistake it for a port error.
