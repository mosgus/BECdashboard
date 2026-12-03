import numpy as np
import pandas as pd
import pytest

from app.sector_breadth import cy1_weight, cy1_year, group_metrics, membership_on, revisions, weekly_eps

FRIDAYS = pd.date_range("2026-01-02", "2026-06-26", freq="W-FRI")


def series(start, step):
    return [round(start * (1 + step) ** i, 6) for i in range(len(FRIDAYS))]


SPEC = {
    "AAA UN Equity": {2026: (10.0, 0.01), 2027: (12.0, 0.005)},
    "BBB UN Equity": {2026: (5.0, 0.0), 2027: (6.0, -0.004)},
    "CCC UN Equity": {2026: (8.0, -0.01), 2027: (9.0, 0.0)},
    "DDD UN Equity": {2026: (4.0, 0.0002), 2027: (4.5, 0.02)},
}


def fixture_hist():
    rows = []
    for i, by in SPEC.items():
        for fpr, (s, k) in by.items():
            rows += [(d, e, i, fpr) for d, e in zip(FRIDAYS, series(s, k))]
    return pd.DataFrame(rows, columns=["date", "eps", "id", "fpr"])


def fixture_members():
    rows = [("S5INFT Index", pd.Timestamp("2026-01-02"), i) for i in ("AAA UN Equity", "BBB UN Equity", "CCC UN Equity")]
    rows += [("S5ENRS Index", pd.Timestamp("2026-01-02"), i) for i in ("BBB UN Equity", "CCC UN Equity", "DDD UN Equity")]
    rows += [("S5ENRS Index", pd.Timestamp("2026-05-01"), i) for i in ("BBB UN Equity", "DDD UN Equity")]
    return pd.DataFrame(rows, columns=["group", "asof", "id"])


def test_cy1_year():
    dates = pd.to_datetime(["2026-03-14", "2026-03-15", "2026-12-31", "2026-01-01"])
    assert [cy1_year(d) for d in dates] == [2025, 2026, 2026, 2025]


def test_cy1_weight():
    dates = pd.to_datetime(["2026-03-15", "2026-11-27", "2026-02-01", "2026-03-14"])
    assert cy1_weight(dates).tolist() == pytest.approx([0.7972602739726027, 0.09315068493150686, 0.0, 0.0])


def test_weekly_eps_grid_and_limit():
    h = pd.DataFrame([
        (pd.Timestamp("2026-01-07"), 1.0, "XXX UN Equity", 2026),
        (pd.Timestamp("2026-01-14"), 2.0, "XXX UN Equity", 2026),
        (pd.Timestamp("2026-02-04"), 3.0, "XXX UN Equity", 2026),
        (pd.Timestamp("2026-01-09"), 7.0, "YYY UN Equity", 2026),
    ], columns=["date", "eps", "id", "fpr"])
    w = weekly_eps(h)[2026]
    assert w.index.tolist() == list(pd.to_datetime(["2026-01-09", "2026-01-16", "2026-01-23", "2026-01-30", "2026-02-04"]))
    assert w["XXX UN Equity"].tolist()[:2] == [1.0, 2.0]
    assert w["XXX UN Equity"].iloc[2:4].isna().all()
    assert w["XXX UN Equity"].iloc[4] == 3.0
    assert w["YYY UN Equity"].iloc[0] == 7.0
    assert w["YYY UN Equity"].iloc[1:].isna().all()


def test_revisions():
    r = revisions(weekly_eps(fixture_hist()), 4)
    assert len(r) == 148
    assert list(r.columns) == ["date", "id", "chg", "cy"]
    assert r.chg.notna().all()
    rows = r[r.date == pd.Timestamp("2026-06-26")].set_index(["id", "cy"]).chg
    expected = {
        ("AAA UN Equity", 1): 0.04060404811164371,
        ("AAA UN Equity", 2): 0.020150482088572827,
        ("BBB UN Equity", 1): 0.0,
        ("BBB UN Equity", 2): -0.015904176799939426,
        ("CCC UN Equity", 1): -0.03940397877496801,
        ("CCC UN Equity", 2): 0.0,
        ("DDD UN Equity", 1): 0.0008001326417770384,
        ("DDD UN Equity", 2): 0.08243209184547937,
    }
    for key, value in expected.items():
        assert rows[key] == pytest.approx(value, rel=1e-12, abs=1e-15)


def test_membership_on():
    dates = pd.DatetimeIndex(["2025-12-26", "2026-04-24", "2026-05-01", "2026-06-26"])
    got = membership_on(fixture_members(), dates)
    actual = {(r.group, r.date.strftime("%Y-%m-%d"), r.id) for r in got.itertuples()}
    expected = set()
    for date in ("2025-12-26", "2026-04-24"):
        expected.update(("S5ENRS Index", date, i) for i in ("BBB UN Equity", "CCC UN Equity", "DDD UN Equity"))
        expected.update(("S5INFT Index", date, i) for i in ("AAA UN Equity", "BBB UN Equity", "CCC UN Equity"))
    for date in ("2026-05-01", "2026-06-26"):
        expected.update(("S5ENRS Index", date, i) for i in ("BBB UN Equity", "DDD UN Equity"))
    assert actual == expected


def test_group_metrics():
    m = group_metrics(fixture_hist(), fixture_members())
    columns = ["group", "name", "date", "n_CY1", "n_CY2", "up_CY1", "up_CY2", "down_CY1", "down_CY2", "net_CY1", "net_CY2", "p25_CY1", "p25_CY2", "median_CY1", "median_CY2", "net", "p25", "median"]
    assert m.shape == (35, 18)
    assert list(m.columns) == columns
    assert m.date.min() == pd.Timestamp("2026-01-30")
    assert m.date.max() == pd.Timestamp("2026-06-26")
    assert not ((m.group == "S5INFT Index") & (m.date == "2026-06-26")).any()

    energy_roll = m[(m.group == "S5ENRS Index") & (m.date == "2026-03-13")].iloc[0]
    assert energy_roll["name"] == "Energy"
    assert energy_roll[["n_CY1", "up_CY1", "down_CY1", "net_CY1", "p25_CY1", "median_CY1", "p25", "median", "p25_CY2", "median_CY2"]].isna().all()
    assert energy_roll.n_CY2 == 3
    assert energy_roll.up_CY2 == 0
    assert energy_roll.down_CY2 == 1
    assert energy_roll.net_CY2 == pytest.approx(-0.3333333333333333)
    assert energy_roll.net == pytest.approx(-0.3333333333333333)

    tech_roll = m[(m.group == "S5INFT Index") & (m.date == "2026-03-13")].iloc[0]
    assert tech_roll.n_CY2 == 3
    assert tech_roll.up_CY2 == 1
    assert tech_roll.down_CY2 == 1
    assert tech_roll.net_CY2 == pytest.approx(0.0)
    assert tech_roll.net == pytest.approx(0.0)

    energy_last = m[(m.group == "S5ENRS Index") & (m.date == "2026-06-26")].iloc[0]
    assert energy_last.n_CY1 == 2
    assert energy_last.n_CY2 == 2
    assert energy_last.up_CY1 == 0
    assert energy_last.up_CY2 == 1
    assert energy_last.down_CY1 == 0
    assert energy_last.down_CY2 == 1
    assert energy_last.net_CY1 == pytest.approx(0.0)
    assert energy_last.net_CY2 == pytest.approx(0.0)
    assert energy_last.net == pytest.approx(0.0)
    assert energy_last.p25_CY1 == pytest.approx(0.0006507489130492007, rel=1e-12, abs=1e-15)
    assert energy_last.p25_CY2 == pytest.approx(0.03532411760894088, rel=1e-12, abs=1e-15)
    assert energy_last.median_CY1 == pytest.approx(0.0013014978260984015, rel=1e-12, abs=1e-15)
    assert energy_last.median_CY2 == pytest.approx(0.12141829571888797, rel=1e-12, abs=1e-15)
    assert energy_last.p25 == pytest.approx(0.017464957842289824, rel=1e-12, abs=1e-15)
    assert energy_last["median"] == pytest.approx(0.05954991762616348, rel=1e-12, abs=1e-15)
