from datetime import datetime, timezone
from itertools import chain, repeat

import numpy as np
import pandas as pd
import pytest

from app import macro_price_download as mpd
from app.db import get_engine
from app.macro_inputs import MARKETS, parse_slot, template_workbook, yahoo_ticker
from app.macro_prices import price_coverage
from app.macro_price_download import RETRY_BUDGET_S, download, main, run, universe
from app.macro_store import store_upload
from app.models import Base

UTC = timezone.utc
DATES = pd.to_datetime(["2026-11-27", "2026-11-30", "2026-12-01"])
NO_FACTSET = "No live FactSet pull uploaded: upload FactSet_CY_Pull.xlsx in the Macro Data dialog first."
NO_DATABASE = "DATABASE_URL is not set: the download writes to a database and refuses to run without one."


def fake_frame(tickers, missing=()):
    return pd.DataFrame({t: ([np.nan] * 3 if t in missing else [1.0, 2.0, 3.0]) for t in tickers}, index=DATES)


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test_macro_price_download.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


@pytest.fixture
def calls(monkeypatch):
    """Records every yf.download call as (tickers, kwargs). Tests set `calls.respond(tickers, call_number)`."""

    class Recorder(list):
        def respond(self, tickers, number):
            return fake_frame(tickers)

    recorder = Recorder()

    def fake_download(tickers, **kwargs):
        recorder.append((list(tickers), kwargs))
        return {"Close": recorder.respond(list(tickers), len(recorder))}

    monkeypatch.setattr(mpd.yf, "download", fake_download)
    return recorder


class Sleeps(list):
    def __call__(self, seconds):
        self.append(seconds)


def test_tickers_are_downloaded_in_chunks_of_100_with_the_scorecards_arguments(calls):
    tickers = [f"T{i:03d}" for i in range(250)]
    sleeps = Sleeps()

    prices = download(tickers, sleep=sleeps)

    assert [len(chunk) for chunk, _ in calls] == [100, 100, 50]
    assert all(kwargs == {"period": "18mo", "auto_adjust": True, "progress": False, "threads": True}
               for _, kwargs in calls)
    assert prices.shape[1] == 250
    assert sleeps == []


def test_tickers_that_come_back_empty_are_retried_after_a_pause(calls):
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=["T001"] if number == 1 else ())
    sleeps = Sleeps()

    prices = download(["T000", "T001", "T002"], sleep=sleeps)

    assert [chunk for chunk, _ in calls] == [["T000", "T001", "T002"], ["T001"]]
    assert sleeps == [5]
    assert prices["T001"].tolist() == [1.0, 2.0, 3.0]
    assert prices["T000"].tolist() == [1.0, 2.0, 3.0]


def test_a_ticker_empty_on_every_attempt_is_retried_three_times_with_growing_pauses(calls):
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=["T001"])
    sleeps = Sleeps()

    prices = download(["T000", "T001"], sleep=sleeps)

    assert [chunk for chunk, _ in calls] == [["T000", "T001"], ["T001"], ["T001"], ["T001"]]
    assert sleeps == [5, 10, 15]
    assert not prices["T001"].notna().any()


def test_korean_and_taiwanese_empties_are_retried_on_the_secondary_board_under_the_main_board_name(calls):
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=[t for t in tickers if t.endswith((".KS", ".TW"))])
    sleeps = Sleeps()

    prices = download(["000660.KS", "2330.TW", "AAPL"], sleep=sleeps)

    assert calls[-1][0] == ["000660.KQ", "2330.TWO"]
    assert prices["000660.KS"].tolist() == [1.0, 2.0, 3.0]
    assert prices["2330.TW"].tolist() == [1.0, 2.0, 3.0]
    assert "000660.KQ" not in prices and "2330.TWO" not in prices
    assert sorted(prices.columns) == ["000660.KS", "2330.TW", "AAPL"]


def test_a_secondary_board_name_that_is_also_empty_leaves_the_main_board_column_alone(calls):
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=tickers)

    prices = download(["000660.KS"], sleep=Sleeps())

    assert list(prices.columns) == ["000660.KS"]
    assert not prices["000660.KS"].notna().any()


def test_no_retry_is_made_once_the_budget_is_spent(calls):
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=["T001"])
    sleeps = Sleeps()
    clock = chain([0.0], repeat(RETRY_BUDGET_S + 1.0)).__next__

    prices = download(["T000", "T001"], sleep=sleeps, clock=clock)

    assert len(calls) == 1
    assert sleeps == []
    assert not prices["T001"].notna().any()


def test_a_series_for_a_one_ticker_chunk_is_named_after_the_ticker(calls):
    calls.respond = lambda tickers, number: pd.Series([1.0, 2.0, 3.0], index=DATES, name="Close")

    prices = download(["T000"], sleep=Sleeps())

    assert list(prices.columns) == ["T000"]
    assert prices["T000"].tolist() == [1.0, 2.0, 3.0]


def test_no_tickers_download_nothing(calls):
    prices = download([], sleep=Sleeps())

    assert calls == []
    assert prices.empty


def test_the_universe_is_the_sorted_unique_yahoo_symbols_of_every_holding():
    content = template_workbook("factset")
    frames = parse_slot("factset", content).frames
    holdings = {yahoo_ticker(code) for _label, tab in MARKETS.values() for code in frames[f"holdings|{tab}"]["ticker"]}
    holdings.discard(None)

    symbols = universe(content)

    assert symbols and symbols == sorted(set(symbols))
    assert set(symbols) == holdings


def test_run_downloads_the_live_factset_holdings_and_stores_them_in_one_write(db_mode, calls, monkeypatch):
    store_upload("factset", "FactSet_CY_Pull.xlsx", template_workbook("factset"), "Test Person",
                 datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    expected = universe(template_workbook("factset"))
    missing = set(expected[:3])
    calls.respond = lambda tickers, number: fake_frame(tickers, missing=missing)
    real_download = mpd.download
    monkeypatch.setattr(mpd, "download", lambda tickers: real_download(tickers, sleep=lambda seconds: None))
    stores = []
    real_store = mpd.store_series
    monkeypatch.setattr(mpd, "store_series", lambda *args, **kwargs: stores.append(1) or real_store(*args, **kwargs))
    now = datetime(2026, 12, 2, 15, 30, tzinfo=UTC)

    requested, written = run(now=now)

    assert len(stores) == 1
    assert requested == len(expected)
    assert written == len(expected) - len(missing)
    coverage = price_coverage()
    assert coverage.tickers == len(expected) - len(missing)
    assert coverage.newest_fetched_at == now


def test_run_without_a_live_factset_upload_exits_with_the_instruction(db_mode, calls):
    with pytest.raises(SystemExit) as exit_info:
        run()

    assert exit_info.value.code == NO_FACTSET
    assert calls == []


def test_main_refuses_to_run_without_a_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")

    with pytest.raises(SystemExit) as exit_info:
        main([])

    assert exit_info.value.code == NO_DATABASE


def test_main_takes_no_arguments(db_mode, calls):
    with pytest.raises(SystemExit) as exit_info:
        main(["x"])

    assert str(exit_info.value.code).startswith("usage:")
    assert calls == []


def test_main_runs_and_reports_the_counts(db_mode, calls, monkeypatch, capsys):
    monkeypatch.setattr(mpd, "run", lambda: (1800, 1790))

    assert main([]) == 0
    assert "requested 1800 tickers, wrote 1790 rows" in capsys.readouterr().out
