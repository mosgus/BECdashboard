# Report — Contract 0222

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported 1156 backend tests (1151 + 5) and 584 frontend tests (573 + 11); tsc, build, oxlint and awk were clean, and there were 12 tooltips.

Deviations, all accepted:
- **`priceJobText` checks `retrying` before the chunk numbers.** This corrects the contract: the server freezes `chunk`/`chunks` during retries, so the
  contract's order could never show the retrying text.
- **Coverage uses `newest_fetched_at !== null`** rather than a non-null assertion.
- **The button re-checks the cooldown client-side** and is busy-guarded.
- **A `MacroUploadError` triggers a refresh.**
- **The criterion-3 test pair is vacuous** inside `test_macro_price_job.py`, because of that file's `fresh_state` fixture. The coder proved the conftest fix
  separately with a throwaway two-file test: it fails without the two lines and passes with them.

## Audit

**Accepted.** I re-ran everything: backend 1156, frontend 584, tsc and build.

**Criterion 13 (planner-run, 2026-12-02).** A stub API stepped `/macro/activity` through running 1/18 → running 2/18 → rebuild → idle, served
from Vite on :5188.
- **Header on `/ops`, a non-Macro page,** sampled every 4 s: "Downloading Macro prices (1/18)" → "(2/18)" → "Rebuilding Macro scorecard" → gone.
  The first sampling read `innerText` and saw nothing. The 756 px headless width is below `md`, so the label span is hidden, as designed.
  `textContent` showed the label.
- **`/macro` auto-reload:** scorecard fetches went from 1 at load to 2 after the update ended.
- **Data dialog:** "CONSTITUENT PRICES · YAHOO FINANCE | 1,796 stocks · downloaded 02/12/26 14:29 | Downloading now: batch 1 of 18. | Download
  prices". The button was disabled while running, and when `next_manual_at` was in the future.

**Cosmetic, the coder's own note:** the dialog's older build-status text still says "1796 constituent prices, last fetched …", which duplicates
the new coverage line. It was out of scope and is left for Gunnar to decide.
