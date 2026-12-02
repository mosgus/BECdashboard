"""Downloads constituent closes from Yahoo for the Macro scorecard's Price Breadth (contract 0220).

    cd backend
    .venv/bin/python -m app.macro_price_download

Writes to the database named by DATABASE_URL, which on Gunnar's machine is production through backend/.env.
Port of the scorecard project's download_prices: 100-ticker chunks, period="18mo", auto_adjust=True,
up to 3 retries of empty tickers within a 12-minute budget, then one retry of Korean/Taiwanese empties
on the secondary board (.KQ / .TWO), stored under the main-board name.

Tier 3: app.macro_inputs, app.macro_prices, app.macro_store, app.config.
"""

import sys
import time
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

from app.config import Settings
from app.macro_inputs import MARKETS, parse_slot, yahoo_ticker
from app.macro_prices import price_coverage, store_series
from app.macro_store import live_versions

CHUNK = 100
PERIOD = "18mo"
RETRY_BUDGET_S = 12 * 60  # stop retrying empty tickers after this long; the coverage line shows what is missing
YF_ALT_SUFFIX = {".KS": ".KQ", ".TW": ".TWO"}  # FactSet codes don't say which board a Korean / Taiwanese stock lists on


def universe(factset_content: bytes) -> list[str]:
    """Sorted unique Yahoo symbols of every MARKETS holding in a FactSet pull. Parse it with
    macro_inputs.parse_slot("factset", ...) and map frames[f"holdings|{tab}"]["ticker"] through macro_inputs.yahoo_ticker,
    dropping None. This is the same set as his `sorted({t for k in MARKETS for t in load_constituents(k)})`."""
    frames = parse_slot("factset", factset_content).frames
    symbols = {yahoo_ticker(code) for _label, tab in MARKETS.values() for code in frames[f"holdings|{tab}"]["ticker"]}
    return sorted(symbols - {None})


def _download(tickers: list[str]) -> pd.DataFrame:
    if not tickers:
        return pd.DataFrame()
    frames = []
    chunks = [tickers[i:i + CHUNK] for i in range(0, len(tickers), CHUNK)]
    for number, chunk in enumerate(chunks, start=1):
        print(f"  chunk {number}/{len(chunks)}: {len(chunk)} tickers")
        px = yf.download(chunk, period=PERIOD, progress=False, auto_adjust=True, threads=True)["Close"]
        frames.append(px if isinstance(px, pd.DataFrame) else px.to_frame(chunk[0]))
    return pd.concat(frames, axis=1, sort=True)


def _replace(prices: pd.DataFrame, fresh: pd.DataFrame) -> pd.DataFrame:
    """`prices` with the columns of `fresh` that have any value swapped in, on the outer join of the dates."""
    fresh = fresh.loc[:, fresh.notna().any()]
    return prices.drop(columns=[c for c in fresh if c in prices]).join(fresh, how="outer")


def download(tickers: list[str], *, sleep=time.sleep, clock=time.monotonic) -> pd.DataFrame:
    """His download_prices without the pickle cache: one Close column per ticker, union date index.
    `sleep` / `clock` are injectable so tests don't wait."""
    print(f"Downloading {len(tickers)} constituent price histories...")
    t0 = clock()
    prices = _download(tickers)
    for attempt in range(3):  # Yahoo sometimes drops whole batches (rate limiting): retry the empties
        empty = [t for t in tickers if t not in prices or prices[t].isna().all()]
        if not empty:
            break
        if clock() - t0 > RETRY_BUDGET_S:
            print(f"  retries stopped after {RETRY_BUDGET_S // 60} min (Yahoo is slow): {len(empty)} still empty")
            break
        print(f"  retry {attempt + 1}: {len(empty)} tickers came back empty")
        sleep(5 * (attempt + 1))
        prices = _replace(prices, _download(empty))
    empty = [t for t in tickers if t not in prices or prices[t].isna().all()]
    alt = {t[:-len(s)] + a: t for t in empty for s, a in YF_ALT_SUFFIX.items() if t.endswith(s)}
    if alt:  # retry on the secondary board, stored under the primary-board name
        print(f"  secondary board: {len(alt)} Korean / Taiwanese tickers")
        prices = _replace(prices, _download(sorted(alt)).rename(columns=alt))
    have = sum(1 for t in tickers if t in prices and prices[t].notna().any())
    print(f"{have} of {len(tickers)} tickers have prices")
    return prices


def run(*, now: datetime | None = None) -> tuple[int, int]:
    """Read the live factset upload (macro_store.live_versions()["factset"].content), download, then
    store_series({t: prices[t] for t in prices.columns}, fetched_at=now or datetime.now(timezone.utc)) ONCE,
    after the whole download. Returns (tickers requested, rows written)."""
    live = live_versions().get("factset")
    if live is None:
        raise SystemExit("No live FactSet pull uploaded: upload FactSet_CY_Pull.xlsx in the Macro Data dialog first.")
    tickers = universe(live.content)
    prices = download(tickers)
    # One write after the whole download: each write bumps prices_version, and a visitor mid-run would
    # trigger a Macro rebuild on partial prices.
    written = store_series({t: prices[t] for t in prices.columns}, fetched_at=now or datetime.now(timezone.utc))
    print(price_coverage())
    print("The Macro page rebuilds itself on its next visit.")
    return len(tickers), written


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # The database check comes first, so a missing database fails the same way whatever the arguments are.
    if not Settings().database_url:
        sys.exit("DATABASE_URL is not set: the download writes to a database and refuses to run without one.")
    if argv:
        sys.exit("usage: python -m app.macro_price_download (takes no arguments)")
    requested, written = run()
    print(f"requested {requested} tickers, wrote {written} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
