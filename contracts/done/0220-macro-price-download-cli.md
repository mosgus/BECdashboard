# Contract 0220 — Macro: download constituent prices from Yahoo (a command Gunnar runs), so Price Breadth works

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

Add a backend module and command, `python -m app.macro_price_download`, that:
1. takes the ETF holdings from the **live `factset` upload**;
2. downloads about 18 months of daily closes for their Yahoo symbols, porting the coworker's `download_prices` (chunks, retries, secondary-board retry);
3. stores them in `macro_price_series` in one write.

The Macro page then rebuilds with Price Breadth filled in. Gunnar runs the command from his machine. The in-app button and Render background
job are a later contract.

## Why

On 2026-12-02 production showed **Price Breadth "n/a" for all 11 markets**: `/macro/data` reports `prices.tickers == 0`. The Overall
Composite and the quadrant's market score are therefore computed without that 15% metric. The seed script (`hard_data/seed_macro_prices.py`,
contract 0203) needs the coworker's `prices_cache.pkl`, and he is unavailable. That file is only his own Yahoo download, so we download the
same data ourselves.

`REBUILD.md` already names "the resumable price downloader" as the next Macro step. This contract is its core, as a CLI. The in-app trigger
(a button, a cooldown that starts at completion, resume across Render restarts) is deferred, because a local run needs none of it.

## Files

Create:
- `backend/app/macro_price_download.py`: the universe, the download and the CLI.
- `backend/tests/test_macro_price_download.py`: tests with `yfinance` monkeypatched. **No test may touch the network.**

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only.** Read `reference files/new integration/Market Scorecards 2/code/scorecard/scorecard.py:62,113-148`
(`YF_ALT_SUFFIX`, `_download`, `download_prices`) as the reference implementation.

## Interface

```python
"""Downloads constituent closes from Yahoo for the Macro scorecard's Price Breadth (contract 0220).

    cd backend
    .venv/bin/python -m app.macro_price_download

Writes to the database named by DATABASE_URL, which on Gunnar's machine is production through backend/.env.
Port of the scorecard project's download_prices: 100-ticker chunks, period="18mo", auto_adjust=True,
up to 3 retries of empty tickers within a 12-minute budget, then one retry of Korean/Taiwanese empties
on the secondary board (.KQ / .TWO), stored under the main-board name.
"""

CHUNK = 100
PERIOD = "18mo"
RETRY_BUDGET_S = 12 * 60
YF_ALT_SUFFIX = {".KS": ".KQ", ".TW": ".TWO"}

def universe(factset_content: bytes) -> list[str]:
    """Sorted unique Yahoo symbols of every MARKETS holding in a FactSet pull. Parse it with
    macro_inputs.parse_slot("factset", ...) and map frames[f"holdings|{tab}"]["ticker"] through macro_inputs.yahoo_ticker,
    dropping None. This is the same set as his `sorted({t for k in MARKETS for t in load_constituents(k)})`."""

def download(tickers: list[str], *, sleep=time.sleep, clock=time.monotonic) -> pd.DataFrame:
    """His download_prices without the pickle cache: one Close column per ticker, union date index.
    `sleep` / `clock` are injectable so tests don't wait."""

def run(*, now: datetime | None = None) -> tuple[int, int]:
    """Read the live factset upload (macro_store.live_versions()["factset"].content), download, then
    store_series({t: prices[t] for t in prices.columns}, fetched_at=now or datetime.now(timezone.utc)) ONCE,
    after the whole download. Returns (tickers requested, rows written)."""

def main(argv: list[str] | None = None) -> int: ...
if __name__ == "__main__":
    sys.exit(main())
```

### `download` (port faithfully)

- **`_download(chunk_list)`:**
  - For `i` in `range(0, len, CHUNK)`, call
    `yf.download(chunk, period=PERIOD, progress=False, auto_adjust=True, threads=True)["Close"]`.
  - If the result is a Series, use `.to_frame(chunk[0])`.
  - Then `pd.concat(frames, axis=1, sort=True)`.
  - Call it as **`yf.download`** through `import yfinance as yf` at module level, so tests can monkeypatch `app.macro_price_download.yf.download`.
- **The retry loop** is exactly the reference's:
  - up to 3 attempts;
  - before each, `empty = [t for t in tickers if t not in prices or prices[t].isna().all()]`;
  - stop if `empty` is empty, or if `clock() - t0 > RETRY_BUDGET_S`;
  - `sleep(5 * (attempt + 1))`;
  - re-download `empty`, keep only columns with any value, and replace those columns in `prices` with an outer join.
- **The secondary-board retry:**
  - For empties ending in `.KS` or `.TW`, download the `.KQ`/`.TWO` names once.
  - **Rename** each result back to its main-board name, keep only columns with any value, and replace them in the same way.
- **Return** the frame. There is no pickle.
- **Print progress:** one line per chunk (`chunk 3/18: 100 tickers`), each retry, and a final `N of M tickers have prices`.

### `run`

- **No live factset upload:** raise `SystemExit("No live FactSet pull uploaded: upload FactSet_CY_Pull.xlsx in the Macro Data dialog first.")`.
- **Download:** `download(universe(content))`.
- **Store:** `store_series` once. Do **not** write per chunk: each write bumps `prices_version`, and a visitor mid-run would trigger a rebuild on partial prices.
- **After storing,** print `price_coverage()`, then `The Macro page rebuilds itself on its next visit.`

### `main`

- **Refuse to run without a database.** Check `Settings().database_url` first, exactly as `seed_macro_prices.py` does. Exit with
  `"DATABASE_URL is not set: the download writes to a database and refuses to run without one."`
- **Take no arguments.** With any argument, exit with a usage line.
- **Otherwise:** call `run()`, print `requested N tickers, wrote M rows`, and return 0.

## Out of scope

- An API route, a button, a background job, resume, cooldown, or any frontend change. That is the next contract.
- Changes to `macro_prices.py`, `macro_store.py`, `macro_build.py`, the seed script, or `requirements.txt`. `yfinance==1.7.0` is already pinned.
- Pruning stored tickers that are no longer held. Price Breadth only reads current holdings.
- Pickle anything.

## Acceptance criteria

All in `test_macro_price_download.py`. The download is monkeypatched with a fake `yf.download(tickers, **kwargs)` that records each
call and returns a `{"Close": DataFrame}`-like mapping. Use literal fixtures:

```python
DATES = pd.to_datetime(["2026-11-27", "2026-11-30", "2026-12-01"])
def fake_frame(tickers, missing=()):
    return pd.DataFrame({t: ([np.nan] * 3 if t in missing else [1.0, 2.0, 3.0]) for t in tickers}, index=DATES)
```

1. **Chunking and arguments.** 250 tickers `[f"T{i:03d}" for i in range(250)]` give 3 calls of sizes `[100, 100, 50]`.
   Every call has `period="18mo"`, `auto_adjust=True`, `progress=False` and `threads=True`. The result has 250 columns.
2. **Retry of empties.**
   - `T001` comes back all-NaN on the first pass and valued on the retry.
   - Exactly 2 calls are made, and the second is `["T001"]`.
   - The injected `sleep` was called once, with `5`.
   - `T001` has values.
3. **Secondary board.** `"000660.KS"` is empty on every main-board call, and `"000660.KQ"` has values.
   - The final frame has a column `"000660.KS"` with the `.KQ` values.
   - It has no `"000660.KQ"` column.
4. **Budget.** With an injected `clock` already past `RETRY_BUDGET_S` at the first check, no retry call is made.
5. **Single-row Series.** When the fake returns a Series for a 1-ticker chunk, the column is named after that ticker.
6. **`universe(template_workbook("factset"))`:**
   - returns a sorted, non-empty list with no duplicates;
   - every entry equals `yahoo_ticker` of some template holding.
7. **`run(now=…)`** against a SQLite `db_mode`, using the existing fixture pattern in `tests/test_macro_prices.py`, with a live `factset` upload stored through
   `macro_store.store_upload` of the template and the download monkeypatched:
   - `store_series` happens once;
   - `price_coverage().tickers` equals the number of tickers with values;
   - `newest_fetched_at == now`.
8. **`run()` with no factset upload** raises `SystemExit` with the exact message above.
9. **`main([])` with `DATABASE_URL` empty** exits with the exact message above. Use monkeypatch to clear it, the way the seed-script tests do, if any.
   `main(["x"])` exits with a usage message.
10. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1108. **No existing test changes.** No file outside the two listed changes.

**Planner-run (do not attempt):**

11. The planner runs `download(universe(<the real FactSet pull>))` against Yahoo, with no database write, and reports how many of about 1,800 tickers
    came back. He then compares Price Breadth from those prices with the coworker's 2 Dec page. Exact equality is **not** expected: Yahoo
    data and the date of the run differ.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `backend/`. `DATABASE_URL=""` is mandatory:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_macro_price_download.py -q
DATABASE_URL="" .venv/bin/pytest -q
DATABASE_URL="" .venv/bin/python -m app.macro_price_download; echo "exit $?"
```

The last command must print the DATABASE_URL refusal and exit non-zero. **Do not run it with a database:** with `backend/.env` that is
production.

## Human verification — does Gunnar need to run anything?

**Yes, once this is accepted and committed.** Deploying is not needed, because this runs on your machine.
1. From `backend/`, run `.venv/bin/python -m app.macro_price_download`. It reads your live FactSet upload from production and downloads
   about 1,800 price histories from Yahoo, which takes roughly 5–10 minutes. It prints one line per chunk and then the coverage.
2. Reload `/macro` and wait about 2 minutes for the rebuild. The Price Breadth column shows colours and "Above 200d MA …%" tooltips instead of n/a.

## Open questions

None. If one arises, report `BLOCKED`.
