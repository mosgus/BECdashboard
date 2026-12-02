# Report — Contract 0221

**Outcome:** COMPLETE
**Agent:** sonnet

Coder reported 29 new tests, and the suite at 1151 (1122 + 29). No existing assertion changed. The conftest fixture was added verbatim.

Deviations, all accepted:
- The failure message keeps the **last** 500 characters, because `record_run` truncates the first 500 and would otherwise hide the real error.
- The timeout uses a `threading.Timer` kill plus a per-line deadline, because a silent process never yields a line.
- The router's `_request_price_download` wrapper cleans the name and logs, never failing an upload.
- `_pending_by`, `_trigger` and `_started_at` were added to the in-process state.

## Audit

**Accepted.** I re-ran the suite (1151 passed) and read `macro_price_job.py` and the routes. Both match the contract.

**Criterion 15 (planner-run, 2026-12-02).** I copied the backend to `/tmp` without `.env`, so production was unreachable, and ran against a throwaway SQLite
database seeded with the template factset upload. I then called `request_download(…, manual=False)` with the **real** subprocess and network:
- **Progress:** `downloading 1/3` → `2/3` → `3/3` → `retrying` → idle, in 157 s.
- **After success:**
  - `request_rebuild` was called with the inputs key;
  - `next_manual_at` was `finished_at + 24 h`;
  - a manual request was refused with the cooldown message.

**Defect found by that run (the contract's gap, not the coder's):** the job recorded **success** with
`result = "requested 210 tickers, wrote 11 rows"`, because the template's tickers are synthetic.
- In production, this is what a Yahoo throttle of Render's shared IP would look like.
- Recorded as a success, it would **lock the manual button for 24 h** while almost no prices arrived.
- **Fix in contract 0222:** a run that wrote prices for fewer than half the requested tickers is a failure, so it is retryable at once and starts no cooldown.

**The coder's flagged gap, also fixed in 0222.** The conftest stub replaces `_spawn`, but `request_download` has already set `_running = True`, and
that leaks across tests. 0222 makes the fixture also `monkeypatch.setattr` `_running`/`_pending` to `False`, so teardown restores them.

**Cooldown semantics** (the coder's note, accepted as intended): the lock follows the newest *success*. A later failure doesn't extend it or clear it.
