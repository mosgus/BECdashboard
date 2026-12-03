"""Sector rotation port (contract 0227). Expected values come from his bi_rotation.py on pandas 2.2.3."""

import numpy as np
import pandas as pd
import pytest

from app.sector_inputs import ParsedArchive, ParsedPull
from app.sector_rotation import _fx, _growth, _newest_first, ls_weights, momentum, revisions, total_return, weights

T = pd.Timestamp


def approx(x):
    return pytest.approx(x, rel=1e-12, abs=1e-15)


def frame(columns: dict, dates: list) -> pd.DataFrame:
    return pd.DataFrame(columns, index=pd.DatetimeIndex(dates))


def parsed_pull(pulled: pd.Timestamp, **kw) -> ParsedPull:
    fields = dict(pulled=pulled, starts=None, hist=pd.DataFrame(), members=pd.DataFrame(), bdh={},
                  total_return=pd.DataFrame(), trend=[])
    return ParsedPull(**(fields | kw))


def parsed_archive(**kw) -> ParsedArchive:
    fields = dict(hist=pd.DataFrame(), members=pd.DataFrame(), fwd_pe=pd.DataFrame(), total_return=pd.DataFrame(),
                  reit_ids=frozenset(), trend=[], currency={}, fx=pd.DataFrame(), value={})
    return ParsedArchive(**(fields | kw))


# ------------------------------------------------------------------ 1. weights
def test_weights():
    assert weights("S5ENRS Index").tolist() == approx([0.2, 0.4, 0.2, 0.2])
    assert weights("S5UTIL Index").tolist() == approx([0.3, 0.1, 0.3, 0.3])
    assert weights("S5INFT Index", 3).tolist() == approx([0.3333333333333333] * 3)
    assert weights("GSTMTSFT Index", 3).tolist() == approx([0.3333333333333333] * 3)


# ------------------------------------------------------------------ 2. ls_weights
def test_ls_weights():
    got = ls_weights(pd.Series([5.0, 4, 3, 2, 1, 0], index=list("abcdef")))
    assert got.to_dict() == approx({"a": 0.5, "b": 0.3, "c": 0.2, "d": -0.2, "e": -0.3, "f": -0.5})


def test_ls_weights_ties_share_the_lower_slot():
    got = ls_weights(pd.Series([3.0, 3, 1, 0, -1, -2], index=list("abcdef")))
    assert got.to_dict() == approx({"a": 0.4166666666666667, "b": 0.4166666666666667, "c": 0.16666666666666669,
                                    "d": -0.2, "e": -0.3, "f": -0.5})


# ------------------------------------------------------------------ 3. _growth
def test_growth():
    got = _growth(np.array([12.0, 5.0, -1.0, 30.0]), np.array([10.0, -5.0, -2.0, 10.0]))
    assert got.tolist() == approx([0.19999999999999996, 1.0, 0.5, 1.0])


# ------------------------------------------------------------------ 4. momentum
def test_momentum():
    tr = pd.DataFrame({"X Index": np.linspace(100, 200, 365)}, index=pd.date_range("2026-01-01", "2026-12-31", freq="D"))
    got = momentum(tr, pd.DatetimeIndex([T("2026-08-14"), T("2026-12-25")]))["X Index"]
    assert got.tolist() == approx([0.4058679706601467, 0.30627306273062715])


# ------------------------------------------------------------------ 5. _newest_first
def test_newest_first_newer_wins_but_its_nan_is_filled():
    newer = frame({"X": [1.0, np.nan]}, [T("2026-01-02"), T("2026-01-05")])
    older = frame({"X": [9.0, 8.0, 7.0]}, [T("2026-01-01"), T("2026-01-02"), T("2026-01-05")])
    got = _newest_first([newer, older])
    assert got.index.tolist() == [T("2026-01-01"), T("2026-01-02"), T("2026-01-05")]
    assert got["X"].tolist() == [9.0, 1.0, 7.0]


# ------------------------------------------------------------------ 6. total_return chain-link
def test_total_return_rescales_the_pull_by_its_median_overlap_ratio():
    archive = parsed_archive(total_return=frame(
        {"X Index": [100.0, 101.0, 102.0, 103.0]}, [T("2026-01-05"), T("2026-01-06"), T("2026-01-07"), T("2026-01-08")]))
    pulled = parsed_pull(T("2026-01-12"), total_return=frame(
        {"X Index": [50.5, 51.0, 51.5, 52.0, 52.5]},
        [T("2026-01-06"), T("2026-01-07"), T("2026-01-08"), T("2026-01-09"), T("2026-01-12")]))
    got = total_return(archive, [pulled])
    assert got.index.tolist() == [T("2026-01-05"), T("2026-01-06"), T("2026-01-07"), T("2026-01-08"),
                                  T("2026-01-09"), T("2026-01-12")]
    assert got["X Index"].tolist() == approx([100.0, 101.0, 102.0, 103.0, 104.0, 105.0])


# ------------------------------------------------------------------ 7. revisions: the stack() NaN tripwire
def test_revisions_do_not_count_companies_without_an_estimate():
    f = pd.date_range("2026-01-02", periods=20, freq="W-FRI")
    eps = {
        2026: frame({"AAA UN Equity": [float(i) for i in range(1, 21)], "BBB UN Equity": [np.nan] * 20}, f),
        2027: frame({"AAA UN Equity": [float(i) for i in range(2, 41, 2)], "BBB UN Equity": [np.nan] * 20}, f),
    }
    pit = pd.DataFrame({"group": ["S5INFT Index", "S5INFT Index"], "date": [f[-1], f[-1]],
                        "id": ["AAA UN Equity", "BBB UN Equity"]})
    got = revisions(eps, pit)
    assert got.index.tolist() == [("S5INFT Index", T("2026-05-15"))]
    row = got.iloc[0]
    assert row["revisions"] == approx(1.8571428571428572)
    assert row["rev_median"] == approx(1.8571428571428572)
    assert row["rev_n"] == 1  # 2 without the dropna() on pandas 3


# ------------------------------------------------------------------ 8. re-plumbing order
def test_fx_newest_pull_wins_and_the_archive_fills_the_rest():
    archive = parsed_archive(fx=frame({"USDEUR Curncy": [0.9, 1.0]}, [T("2026-01-02"), T("2026-01-09")]),
                             currency={"SAP GY Equity": "EUR"})
    older = parsed_pull(T("2026-11-18"), bdh={"FX": frame({"USDEUR Curncy": [1.1]}, [T("2026-01-09")])})
    newer = parsed_pull(T("2026-11-30"), bdh={"FX": frame({"USDEUR Curncy": [1.2]}, [T("2026-01-09")])})
    ccy, fx = _fx({"ASML NA Equity": "EUR"}, archive, [older, newer])  # given oldest first
    assert fx["EUR"].tolist() == approx([0.9, 1.2])
    assert fx.index.tolist() == [T("2026-01-02"), T("2026-01-09")]
    assert ccy == {"SAP GY Equity": "EUR", "ASML NA Equity": "EUR"}
