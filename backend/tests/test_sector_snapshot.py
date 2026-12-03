"""Sectors & Themes page snapshot (contract 0228). Expected values come from his sector_scorecard.py on pandas 2.2.3."""

import json

import numpy as np
import pandas as pd
import pytest

from app.sector_breadth import NAMES
from app.sector_rotation import BASKETS, SECTORS
from app.sector_snapshot import (
    _csv_round,
    _div_color,
    build_sector_snapshot,
    fmt,
    own_range,
    pillars_of,
    short,
    statuses,
    sym_range,
    ticks,
    tooltip,
)

T = pd.Timestamp
NAN = float("nan")


def approx(x):
    return pytest.approx(x, rel=1e-12, abs=1e-15)


# ------------------------------------------------------------------ 1. _csv_round
def test_csv_round_rounds_floats_to_four_places_like_his_csv():
    df = pd.DataFrame({"x": [0.12345, -0.706695144697498, 2.0, 0.00005, -0.00005, NAN],
                       "text": list("abcdef"), "n": [1, 2, 3, 4, 5, 6]})
    got = _csv_round(df)
    expected = [0.1235, -0.7067, 2.0, 0.0001, -0.0001]
    assert got["x"].tolist()[:5] == expected and np.isnan(got["x"].iloc[5])
    assert got["text"].tolist() == list("abcdef") and got["n"].tolist() == [1, 2, 3, 4, 5, 6]
    assert got["n"].dtype == df["n"].dtype
    assert df["x"].iloc[0] == 0.12345  # the input is left alone


# ------------------------------------------------------------------ 2. statuses and pillars_of
def test_statuses_ties_share_the_better_slot_and_all_nan_pillars_are_dropped():
    d = pd.DataFrame({"momentum": [0.3, 0.2, 0.2, 0.1, 0.0, -0.1, -0.2],
                      "revisions": [0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07],
                      "trend": [NAN] * 7,
                      "score": [5.0, 4.0, 4.0, 3.0, 2.0, 2.0, 1.0]}, index=list("ABCDEFG"))
    assert pillars_of(d) == ["momentum", "revisions"]
    st = statuses(d)
    pairs = lambda key: list(zip(st[f"{key}_pos"], st[f"{key}_cls"]))
    assert pairs("momentum") == [(1, "g"), (2, "g"), (2, "g"), (4, "y"), (5, "r"), (6, "r"), (7, "r")]
    assert pairs("revisions") == [(7, "r"), (6, "r"), (5, "r"), (4, "y"), (3, "g"), (2, "g"), (1, "g")]
    assert pairs("overall") == [(1, "g"), (2, "g"), (2, "g"), (4, "y"), (5, "r"), (5, "r"), (7, "r")]
    assert "trend_pos" not in st


# ------------------------------------------------------------------ 3. tooltip
SECTOR_ROW = pd.Series({
    "group": "S5ENRS Index", "score": 6.2, "overall_pos": 6, "momentum": 0.0834, "momentum_pos": 4,
    "revisions": -0.0104, "rev_median": 0.0021, "rev_n": 21.0, "revisions_pos": 3, "trend": -0.5689,
    "fwd_growth": 0.1, "prev_growth": 0.6689, "trend_date": T("2026-09-30"), "trend_pos": 10,
    "value": -1.1482, "value_ratio": 0.8734, "value_metric": "EBITDA", "value_pos": 9})
FOUR = ["momentum", "revisions", "trend", "value"]


@pytest.mark.parametrize("col, text", [
    ("overall", "Weighted average of the 4 pillar ranks: 6.20 (momentum 20%, revision breadth 40%, earnings trend 20%, "
                "relative value 20%) — rank 6 of 11. Top 3 = BI long bucket, bottom 3 = short bucket."),
    ("momentum", "Total return from 180 to 14 days ago: +8.3% — rank 4 of 11"),
    ("revisions", "25th percentile of companies' 3-month EPS revisions (next 12 months): -1.0%; median +0.2%; "
                  "21 companies — rank 3 of 11"),
    ("trend", "Forward 12M net income growth +10.0% minus previous 12M growth +66.9% = -56.9% "
              "(as of 30 Sep 2026) — rank 10 of 11"),
    ("value", "Relative value (fwd EBITDA / price): yield 0.87x the S&P 500's; z-score vs the last 5 years -1.15 "
              "(higher = cheaper than usual) — rank 9 of 11"),
])
def test_tooltip_sector_row(col, text):
    assert tooltip(col, SECTOR_ROW, 11, FOUR) == text


def test_tooltip_theme_row_has_three_pillars():
    row = pd.Series({"group": "GSTMTSFT Index", "score": 7.3333, "overall_pos": 1})
    assert tooltip("overall", row, 10, ["momentum", "revisions", "trend"]) == (
        "Weighted average of the 3 pillar ranks: 7.33 (momentum 33%, revision breadth 33%, earnings trend 33%) "
        "— rank 1 of 10. Top 3 = BI long bucket, bottom 3 = short bucket.")


# ------------------------------------------------------------------ 4. fmt, short, _div_color
def test_fmt_short_and_div_color():
    assert fmt("value", -1.1482) == "-1.15"
    assert fmt("momentum", 0.0834) == "+8.3%"
    assert fmt("trend", NAN) == "n/a"
    assert [short(n) for n in ["Information Technology", "GS AI Semis", "Energy", "Consumer Staples"]] == [
        "Info Tech", "AI Semis", "Energy", "Cons Staples"]
    assert [_div_color(v) for v in [0.0, 0.25, 0.5, 0.9, -0.1, -0.5]] == [
        "#F1F3F5", "#80B7A1", "#0F7B4D", "#0F7B4D", "#E7C7CD", "#C0152F"]


# ------------------------------------------------------------------ 5. ranges and ticks
def test_sym_range_and_ticks():
    assert sym_range(pd.Series([-0.12, 0.05, 0.31, -0.02, 0.08, 0.15]), 0.0) == (-0.4, 0.4)
    assert ticks(-0.4, 0.4, 0.0) == [-0.4, 0.0, 0.4]
    assert sym_range(pd.Series([0.01, 0.02, -0.03]), 0.0) == (-0.1, 0.1)  # minimum half-range 0.05, rounded up


def test_own_range_and_ticks():
    assert own_range(pd.Series([1.05, 1.12, 1.31, 0.98, 1.02, 1.18, 1.25]), 1.0) == (0.9, 1.4)
    assert ticks(0.9, 1.4, 1.0) == [0.9, 1.0, 1.4]
    assert own_range(pd.Series([0.95, 1.2, 1.5, 1.85]), 1.0) == (0.9, 1.9)
    assert ticks(0.9, 1.9, 1.0) == [1.0, 1.9]  # the 0.9 tick would print 9.4 px from the reference line


# ------------------------------------------------------------------ 6. shape and JSON safety
SCORE_DATES = [T("2026-11-06"), T("2026-11-13"), T("2026-11-20"), T("2026-11-27")]
BREADTH_DATES = [T("2026-10-30")] + SCORE_DATES
SECTOR_SET, THEME_SET = SECTORS[:7], BASKETS[:6]


def synthetic_scores() -> pd.DataFrame:
    rows = []
    for universe, groups in (("Sectors", SECTOR_SET), ("Baskets", THEME_SET)):
        for w, date in enumerate(SCORE_DATES):
            for i, g in enumerate(groups):
                if g == SECTOR_SET[5] and w == 0:   # a sector with no row in the first week
                    continue
                rows.append({"date": date, "group": g, "name": NAMES[g], "universe": universe,
                             "momentum": ((i * 7 + w * 3) % 11) / 100 - 0.05, "revisions": ((i * 5 + w) % 9) / 100 - 0.03,
                             "rev_median": 0.01 * i, "rev_n": 20.0 + i,
                             "trend": ((i * 3 + w * 2) % 13) / 10 - 0.6, "fwd_growth": 0.1 * i, "prev_growth": 0.05 * w,
                             "trend_date": T("2026-09-30"),
                             "value": ((i * 4 + w) % 7) - 3.0 + 0.123456 if universe == "Sectors" else NAN,
                             "value_ratio": 0.8 + 0.05 * i if universe == "Sectors" else NAN,
                             "value_metric": "EBITDA" if universe == "Sectors" else None,
                             "members": 15 + i + (20 if universe == "Baskets" else 0)})
    df = pd.DataFrame(rows)
    ranks = df.groupby(["universe", "date"])[["momentum", "revisions", "trend", "value"]].rank(method="min")
    df["score"] = ranks.sum(axis=1, skipna=True) / 4
    df["overall_rank"] = df.groupby(["universe", "date"])["score"].rank(method="min", ascending=False)
    return df


def synthetic_breadth() -> pd.DataFrame:
    rows = []
    for j, g in enumerate(SECTOR_SET + THEME_SET + ["SPX Index"]):
        for k, date in enumerate(BREADTH_DATES):
            net = ((j * 3 + k * 5) % 17) / 20 - 0.4
            rows.append({"group": g, "date": date, "net": NAN if (j, k) == (2, 4) else net})
    return pd.DataFrame(rows)


def synthetic_pe() -> pd.DataFrame:
    dates = pd.date_range("2026-01-02", periods=30, freq="W-FRI")
    cols = {g: 15.0 + 0.1 * np.arange(30) + i for i, g in enumerate(["SPX Index"] + SECTOR_SET)}
    pe = pd.DataFrame(cols, index=dates)
    pe.iloc[3, 2] = NAN
    pe.iloc[5, 3] = -4.0   # a negative P/E is not a P/E
    return pe


def test_snapshot_shape_and_json_safety():
    snap = build_sector_snapshot(synthetic_scores(), synthetic_breadth(), synthetic_pe())
    text = json.dumps(snap, allow_nan=False)
    assert json.loads(text) == snap

    sectors, themes = snap["universes"]
    assert [u["key"] for u in snap["universes"]] == ["Sectors", "Baskets"]
    assert [u["label"] for u in snap["universes"]] == ["Sectors", "Themes"]
    assert sectors["title"] == "Sector Rotation Scorecard" and themes["title"] == "GS Theme Rotation Scorecard"
    assert sectors["subtitle"] == "S&P 500 sectors  |  as of 27 Nov 2026" and sectors["asof"] == "2026-11-27"
    assert themes["subtitle"] == "Goldman Sachs themes  |  as of 27 Nov 2026"
    assert (sectors["n"], themes["n"]) == (7, 6)

    for u in snap["universes"]:
        assert set(u) == {"key", "label", "title", "subtitle", "asof", "n", "columns", "rows", "bars", "rank_history",
                          "breadth_heatmap", "breadth_lines", "pe_rel"}
        keys = [c["key"] for c in u["columns"]]
        assert keys[0] == "overall" and [b["key"] for b in u["bars"]] == keys[1:]
        assert len(u["rows"]) == u["n"]
        assert [r["cells"][0]["pos"] for r in u["rows"]] == sorted(r["cells"][0]["pos"] for r in u["rows"])
        for r in u["rows"]:
            assert set(r) == {"group", "name", "members", "cells"}
            assert [c["key"] for c in r["cells"]] == keys
            assert all(set(c) == {"key", "cls", "pos", "tip"} for c in r["cells"])
        assert set(u["rank_history"]) == {"dates", "rows"} and set(u["breadth_heatmap"]) == {"months", "rows"}
    assert [c["key"] for c in sectors["columns"]] == ["overall", "momentum", "revisions", "trend", "value"]
    assert [c["key"] for c in themes["columns"]] == ["overall", "momentum", "revisions", "trend"]  # all-NaN value dropped

    assert all(r["members"] is None for r in sectors["rows"])
    assert all(isinstance(r["members"], int) for r in themes["rows"])
    assert [b["label"] for b in sectors["bars"]][-1] == "Relative Value (z-score)"
    assert sectors["bars"][0]["label"] == "Momentum"
    item = sectors["bars"][0]["items"][0]
    assert set(item) == {"group", "name", "short", "value", "text", "cls", "pos"}

    history = sectors["rank_history"]
    assert history["dates"] == ["2026-11-06", "2026-11-13", "2026-11-20", "2026-11-27"]
    missing = next(r for r in history["rows"] if r["group"] == SECTOR_SET[5])
    assert missing["ranks"][0] is None and missing["status"][0] is None and missing["latest"] is not None
    assert all(set(r) == {"group", "name", "short", "ranks", "status", "latest"} for r in history["rows"])

    heat = sectors["breadth_heatmap"]
    assert heat["months"] == ["2026-10-30", "2026-11-27"]
    assert [r["benchmark"] for r in heat["rows"]].count(True) == 1
    assert next(r for r in heat["rows"] if r["benchmark"])["group"] == "SPX Index"
    assert all(len(r["values"]) == len(r["colors"]) == 2 for r in heat["rows"])
    assert any(v is None for r in heat["rows"] for v in r["values"])  # the NaN we planted

    for line in sectors["breadth_lines"]:
        assert set(line) == {"group", "title", "t", "v", "lo", "hi", "ticks"}
        assert len(line["t"]) == len(line["v"]) and line["lo"] < 0 < line["hi"] and 0.0 in line["ticks"]
    for panel in sectors["pe_rel"]:
        assert set(panel) == {"group", "title", "t", "v", "pe", "spx_pe", "lo", "hi", "ticks", "mean"}
        assert len(panel["t"]) == len(panel["v"]) == len(panel["pe"]) == len(panel["spx_pe"])
        assert panel["v"] == approx([a / b for a, b in zip(panel["pe"], panel["spx_pe"])])
    assert [p["group"] for p in sectors["pe_rel"]] == [r["group"] for r in sectors["rows"]]
    assert themes["pe_rel"] == []  # no theme is a column of the forward P/E frame


def test_snapshot_rounds_scores_like_his_csv():
    scores = synthetic_scores()
    probe = scores[(scores["universe"] == "Sectors") & (scores["date"] == SCORE_DATES[-1])].index[0]
    scores.loc[probe, "momentum"] = 0.123449999  # rounds to 0.1234
    snap = build_sector_snapshot(scores, synthetic_breadth(), synthetic_pe())
    group = scores.loc[probe, "group"]
    item = next(i for i in snap["universes"][0]["bars"][0]["items"] if i["group"] == group)
    assert item["value"] == 0.1234 and item["text"] == "+12.3%"
