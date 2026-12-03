from datetime import datetime

import pandas as pd
import pytest

from app.sector_inputs import (
    ARCHIVE_DATE,
    TOTAL_RETURN_FIELD,
    ParsedPull,
    SectorInputError,
    load_hist,
    load_members,
    order_pulls,
    parse_archive,
    parse_pull,
)
from tests.sector_fixtures import archive, bdh_rows, hist_rows, members_rows, pull, trend_rows, workbook

d = datetime
T = pd.Timestamp


def same(got: pd.DataFrame, expected: pd.DataFrame):
    pd.testing.assert_frame_equal(got.reset_index(drop=True), expected, check_dtype=False)


def hist_frame(rows: list[tuple]) -> pd.DataFrame:
    """(date, eps, id, fpr) rows -> the long frame the readers produce."""
    return pd.DataFrame({"date": pd.to_datetime([r[0] for r in rows]), "eps": [float(r[1]) for r in rows],
                         "id": [r[2] for r in rows], "fpr": [r[3] for r in rows]})


def one_company(ident: str, *points: tuple) -> list[list]:
    """The body of a Hist tab with one DATES block and one ID: [(date, eps), ...]."""
    return [[None, ident], ["DATES", "EPS"], *[[date, eps] for date, eps in points]]


# ------------------------------------------------------------------ 1. Hist tab
def test_hist_tab_reads_blocks_and_skips_bad_cells():
    body = [
        [None, "AAA UN Equity", "BBB UN Equity", "Total", None, "CCC UW Equity"],
        ["DATES", "EPS", "EPS", "EPS", "DATES", "EPS"],
        [d(2026, 1, 2), 1.5, 2, 9.0, d(2026, 1, 9), 3.25],
        [d(2026, 1, 9), 1.75, "n/a", 9.0, d(2026, 1, 16), "n/a"],
        ["not a date", 5.0, 5.0, 5.0, d(2026, 1, 23), 3.5],
    ]
    parsed = parse_pull(pull(sheets={"Hist Y": hist_rows(body, 2026)}))
    same(parsed.hist, hist_frame([
        (d(2026, 1, 2), 1.5, "AAA UN Equity", 2026),
        (d(2026, 1, 9), 1.75, "AAA UN Equity", 2026),
        (d(2026, 1, 2), 2.0, "BBB UN Equity", 2026),
        (d(2026, 1, 9), 3.25, "CCC UW Equity", 2026),
        (d(2026, 1, 23), 3.5, "CCC UW Equity", 2026),
    ]))
    assert parsed.hist["fpr"].dtype == "int64" and parsed.hist["eps"].dtype == "float64"


# ------------------------------------------------------------------ 2. Hist sheets of a pull
def test_pull_hist_sheets_take_their_year_from_b1():
    parsed = parse_pull(pull(sheets={
        "Hist Y": hist_rows(one_company("AAA UN Equity", (d(2026, 1, 2), 1.0)), 2026),
        "Hist Junk": hist_rows(one_company("JUNK UN Equity", (d(2026, 1, 2), 9.0)), "x"),
        "Hist Y+1": hist_rows(one_company("AAA UN Equity", (d(2026, 1, 2), 2.0)), 2027),
        "Other": hist_rows(one_company("OTHER UN Equity", (d(2026, 1, 2), 8.0)), 2028),
    }))
    same(parsed.hist, hist_frame([
        (d(2026, 1, 2), 1.0, "AAA UN Equity", 2026),
        (d(2026, 1, 2), 2.0, "AAA UN Equity", 2027),
    ]))


# ------------------------------------------------------------------ 3. Members tab
def test_members_today_group_drop_and_alias():
    members = members_rows([
        ("SPX Index", "today", ["AAPL UW Equity", "9903115D UN Equity", "Total"]),
        ("S5INFT Index", d(2026, 9, 30), ["MSFT UW Equity"]),
        ("GSPUARTI Index", d(2026, 9, 30), ["PAIR UN Equity"]),
    ])
    parsed = parse_pull(pull(b3=d(2026, 11, 18), sheets={"Members today": members}))
    same(parsed.members, pd.DataFrame({
        "group": ["SPX Index", "SPX Index", "S5INFT Index"],
        "asof": pd.to_datetime(["2026-11-18", "2026-11-18", "2026-09-30"]),
        "id": ["AAPL UW Equity", "BLK UN Equity", "MSFT UW Equity"],
    }))


# ------------------------------------------------------------------ 4. BDH tabs
def test_bdh_tab_reads_every_block_sorts_and_skips_text():
    price = bdh_rows([
        ("SPX Index", "PX_LAST", [(d(2026, 11, 10), 100.0), (d(2026, 11, 3), 98), (d(2026, 11, 17), "n/a")]),
        ("S5ENRS Index", "PX_OPEN", [(d(2026, 11, 3), 50.5), ("bad date", 1.0), (d(2026, 11, 24), 51.0)]),
    ])
    parsed = parse_pull(pull(sheets={"Price (BDH)": price}))
    expected = pd.DataFrame({"SPX Index": [98.0, 100.0, float("nan")], "S5ENRS Index": [50.5, float("nan"), 51.0]},
                            index=pd.to_datetime(["2026-11-03", "2026-11-10", "2026-11-24"]))
    pd.testing.assert_frame_equal(parsed.bdh["Price (BDH)"], expected, check_dtype=False, check_freq=False)


def test_total_return_keeps_only_the_total_return_field():
    total_return = bdh_rows([
        ("SPX Index", TOTAL_RETURN_FIELD, [(d(2026, 11, 10), 1000.0), (d(2026, 11, 3), 990.0)]),
        ("S5ENRS Index", "PX_LAST", [(d(2026, 11, 3), 5.0)]),
    ])
    parsed = parse_pull(pull(sheets={"Total Return": total_return}))
    expected = pd.DataFrame({"SPX Index": [990.0, 1000.0]}, index=pd.to_datetime(["2026-11-03", "2026-11-10"]))
    pd.testing.assert_frame_equal(parsed.total_return, expected, check_dtype=False, check_freq=False)


# ------------------------------------------------------------------ 5. Trend tab
APPLE = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, "GAAP", 7.0, 8.0, 9.0, 10.0, 11.0, "USD", 60101010)
MICROSOFT = (11.0, 12.0, 13.0, 14.0, 15.0, 16.0, "Adjusted", None, None, None, None, 21.0, "USD", 45202030)


def test_trend_blocks_dates_ids_and_item_count():
    trend = trend_rows([
        (d(2026, 9, 30), [("AAPL UW Equity", APPLE), ("Total", APPLE), ("MSFT UW Equity", MICROSOFT)]),
        ("today", [("AAPL UW Equity", (31.0, 32.0, 33.0))]),
    ])
    parsed = parse_pull(pull(b3=d(2026, 11, 18), sheets={"Trend today": trend}))
    assert parsed.trend == [
        (T("2026-09-30"), "AAPL UW Equity", APPLE),
        (T("2026-09-30"), "MSFT UW Equity", MICROSOFT),
        (T("2026-11-18"), "AAPL UW Equity", (31.0, 32.0, 33.0) + (None,) * 11),  # short sheet: padded to 14
    ]
    assert {len(items) for _, _, items in parsed.trend} == {14}


# ------------------------------------------------------------------ 6. Pull without the optional tabs
def test_pull_without_optional_tabs_parses():
    parsed = parse_pull(pull(b3=d(2026, 11, 18), b4=d(2026, 7, 21)))
    assert parsed.pulled == T("2026-11-18") and parsed.starts == T("2026-07-21")
    assert parsed.bdh == {} and parsed.hist.empty and parsed.trend == []
    assert list(parsed.hist.columns) == ["date", "eps", "id", "fpr"]


def test_pull_reads_only_the_bdh_tabs_it_has():
    price, fx = bdh_rows([("SPX Index", "PX_LAST", [(d(2026, 11, 3), 1.0)])]), bdh_rows([("USDEUR Curncy", "PX_LAST", [])])
    parsed = parse_pull(pull(sheets={"Price (BDH)": price, "FX": fx, "ADR listings": price}))
    assert sorted(parsed.bdh) == ["FX", "Price (BDH)"]


def test_pull_date_may_be_text_as_in_the_real_files():
    parsed = parse_pull(pull(b3="2026-11-18", b4="not a date"))
    assert parsed.pulled == T("2026-11-18") and parsed.starts is None


@pytest.mark.parametrize("b3", ["Today", "", None, 42])
def test_pull_without_a_date_is_refused(b3):
    with pytest.raises(SectorInputError, match="Settings!B3"):
        parse_pull(pull(b3=b3))


def test_pull_without_settings_or_a_required_tab_is_refused():
    with pytest.raises(SectorInputError, match="'Settings' is missing"):
        parse_pull(pull(settings=False))
    broken = workbook({"Settings": [[], [], ["Today", d(2026, 11, 18)]], "Members today": members_rows([("SPX Index", "today", [])])})
    with pytest.raises(SectorInputError, match="'Total Return' is missing"):
        parse_pull(broken)


def test_unreadable_files_and_layouts_name_the_problem():
    with pytest.raises(SectorInputError, match="not a readable .xlsx"):
        parse_pull(b"this is not a workbook")
    garbled = members_rows([("SPX Index", "garbage", ["AAPL UW Equity"])])
    with pytest.raises(SectorInputError, match="'Members today'"):
        parse_pull(pull(sheets={"Members today": garbled}))


# ------------------------------------------------------------------ 7. Precedence in load_hist
POINT = d(2026, 11, 6)


def hist_pull(b3: datetime, ident: str, eps: float) -> ParsedPull:
    return parse_pull(pull(b3=b3, sheets={"Hist Y": hist_rows(one_company(ident, (POINT, eps)), 2026)}))


def test_load_hist_newest_file_wins():
    archived = parse_archive(archive({"main": {"Hist 2026": hist_rows(one_company("AAA UN Equity", (POINT, 3.0)))}}))
    older, newer = hist_pull(d(2026, 11, 18), "AAA UN Equity", 2.0), hist_pull(d(2026, 11, 30), "AAA UN Equity", 1.0)
    same(load_hist(archived, [older, newer]), hist_frame([(POINT, 1.0, "AAA UN Equity", 2026)]))
    same(load_hist(archived, [older]), hist_frame([(POINT, 2.0, "AAA UN Equity", 2026)]))
    same(load_hist(archived, []), hist_frame([(POINT, 3.0, "AAA UN Equity", 2026)]))


def test_load_hist_renames_home_listings_before_deduplicating():
    nothing = parse_archive(archive())
    older, newer = hist_pull(d(2026, 11, 18), "2330 TT Equity", 5.0), hist_pull(d(2026, 11, 30), "TSM UN Equity", 6.0)
    same(load_hist(nothing, [older, newer]), hist_frame([(POINT, 6.0, "TSM UN Equity", 2026)]))
    older, newer = hist_pull(d(2026, 11, 18), "TSM UN Equity", 8.0), hist_pull(d(2026, 11, 30), "2330 TT Equity", 7.0)
    same(load_hist(nothing, [older, newer]), hist_frame([(POINT, 7.0, "TSM UN Equity", 2026)]))


# ------------------------------------------------------------------ 8. order_pulls
def test_order_pulls_newest_first():
    pulls = [parse_pull(pull(b3=b3)) for b3 in (d(2026, 11, 30), d(2026, 11, 18), d(2026, 12, 2))]
    assert [p.pulled for p in order_pulls(pulls)] == [T("2026-12-02"), T("2026-11-30"), T("2026-11-18")]


def test_order_pulls_refuses_two_pulls_for_one_day():
    pulls = [parse_pull(pull(b3=d(2026, 11, 18))), parse_pull(pull(b3="2026-11-18"))]
    with pytest.raises(SectorInputError) as info:
        order_pulls(pulls)
    assert str(info.value) == "Two pulls for 18 Nov 2026. Delete one."


# ------------------------------------------------------------------ 9. load_members
def test_load_members_archive_then_pulls_newest_first_deduplicated():
    archived = parse_archive(archive({"main": {
        "Members SPX+Sectors": members_rows([("SPX Index", "today", ["AAPL UW Equity", "MSFT UW Equity"]),
                                             ("S5INFT Index", d(2026, 9, 30), ["MSFT UW Equity"])]),
        "Members Baskets": members_rows([("GSTMTSFT Index", "today", ["NOW UN Equity"])]),
    }}))
    first = parse_pull(pull(b3=d(2026, 11, 18), sheets={"Members today": members_rows([
        ("SPX Index", "today", ["AAPL UW Equity", "AAPL UW Equity"]),
        ("S5INFT Index", d(2026, 9, 30), ["MSFT UW Equity"]),
    ])}))
    second = parse_pull(pull(b3=d(2026, 11, 30), sheets={"Members today": members_rows([
        ("SPX Index", "today", ["AAPL UW Equity", "NVDA UW Equity"]),
    ])}))
    assert ARCHIVE_DATE == T("2026-11-11")
    same(load_members(archived, [first, second]), pd.DataFrame({
        "group": ["SPX Index", "SPX Index", "S5INFT Index", "GSTMTSFT Index", "SPX Index", "SPX Index", "SPX Index"],
        "asof": pd.to_datetime(["2026-11-11", "2026-11-11", "2026-09-30", "2026-11-11",
                                "2026-11-30", "2026-11-30", "2026-11-18"]),
        "id": ["AAPL UW Equity", "MSFT UW Equity", "MSFT UW Equity", "NOW UN Equity",
               "AAPL UW Equity", "NVDA UW Equity", "AAPL UW Equity"],
    }))


# ------------------------------------------------------------------ 10. Empty parts
def test_empty_hist_parts_leave_dtypes_unchanged():
    archived = parse_archive(archive({"main": {"Hist 2026": hist_rows(one_company("AAA UN Equity", (POINT, 4)))}}))
    no_rows = hist_rows(one_company("AAA UN Equity"), 2026)  # headers, no data rows
    only_text = hist_rows(one_company("AAA UN Equity", ("n/a", 1.0)), 2027)  # rows, but none readable
    parsed = parse_pull(pull(sheets={"Hist Y": no_rows, "Hist Y+1": only_text}))
    assert parsed.hist.empty

    out = load_hist(archived, [parsed])
    same(out, hist_frame([(POINT, 4.0, "AAA UN Equity", 2026)]))
    assert out["fpr"].dtype == "int64" and out["eps"].dtype == "float64"
    assert out["date"].dtype == pd.DataFrame({"date": [POINT]})["date"].dtype  # not widened by the empty parts


def test_everything_empty_gives_empty_frames_with_the_right_columns():
    nothing = parse_archive(archive())
    out = load_hist(nothing, [parse_pull(pull())])
    assert out.empty and list(out.columns) == ["date", "eps", "id", "fpr"]
    assert out["fpr"].dtype == "int64" and out["eps"].dtype == "float64" and out["date"].dtype.kind == "M"
    members = load_members(nothing, [])
    assert members.empty and list(members.columns) == ["group", "asof", "id"]
    assert members["asof"].dtype.kind == "M"


# ------------------------------------------------------------------ 11. parse_archive
def test_parse_archive_reads_every_file():
    ids = [["Name", "Sector", "ID", "Industry group"],
           ["Prologis", "Real Estate", "PLD UN Equity", 60101010],
           ["Apple", "Tech", "AAPL UW Equity", 45202030]]
    currency = [["Name", "Sector", "ID", "Currency"], [], ["TSMC ADR", "Tech", "TSM UN Equity", "TWD"],
                ["junk", "x", "Not an id", "XXX"]]
    q4 = [("AAPL UW Equity", (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, "GAAP", 7.0, 8.0, 9.0, 10.0, 11.0))]
    files = archive({
        "bi": {"Hist 2025": hist_rows(one_company("BI UN Equity", (d(2025, 12, 5), 1.0))),
               "Total Return": bdh_rows([("SPX Index", TOTAL_RETURN_FIELD, [(d(2026, 1, 2), 100.0)]),
                                         ("S5ENRS Index", "PX_LAST", [(d(2026, 1, 2), 5.0)])]),
               "IDs": ids,
               "Trend 2025Q4": trend_rows([(d(2025, 12, 31), q4)]),
               "Trend 2026Q3": trend_rows([("today", q4)]),
               "Trend notes": trend_rows([(d(2026, 1, 1), q4)])},
        "main": {"Hist 2021": hist_rows(one_company("MAIN UN Equity", (d(2021, 1, 8), 2.0))),
                 "Hist 2022": hist_rows(one_company("MAIN UN Equity", (d(2022, 1, 7), 2.5))),
                 "Members SPX+Sectors": members_rows([("SPX Index", "today", ["AAPL UW Equity"])]),
                 "Members Baskets": members_rows([("GSTMTSFT Index", "today", ["NOW UN Equity"])]),
                 "Fwd PE (BDH)": bdh_rows([("SPX Index", "BEST_PE_RATIO", [(d(2026, 1, 2), 20.5)])])},
        "topup": {"Hist 2021": hist_rows(one_company("TOP UN Equity", (d(2021, 1, 8), 3.0)))},
        "adr_fx": {"Hist 2027": hist_rows(one_company("TSM UN Equity", (d(2027, 1, 8), 4.0))),
                   "Currency": currency,
                   "FX": bdh_rows([("USDTWD Curncy", "PX_LAST", [(d(2026, 1, 2), 30.5)])])},
        "value": {"Sales (BDH)": None,
                  "Price (BDH)": bdh_rows([("SPX Index", "PX_LAST", [(d(2026, 1, 2), 4500.0)])])},
    })
    parsed = parse_archive(files)

    same(parsed.hist, hist_frame([  # bi, then main, then topup, then adr_fx
        (d(2025, 12, 5), 1.0, "BI UN Equity", 2025),
        (d(2021, 1, 8), 2.0, "MAIN UN Equity", 2021),
        (d(2022, 1, 7), 2.5, "MAIN UN Equity", 2022),
        (d(2021, 1, 8), 3.0, "TOP UN Equity", 2021),
        (d(2027, 1, 8), 4.0, "TSM UN Equity", 2027),
    ]))
    same(parsed.members, pd.DataFrame({"group": ["SPX Index", "GSTMTSFT Index"],
                                       "asof": [ARCHIVE_DATE, ARCHIVE_DATE],
                                       "id": ["AAPL UW Equity", "NOW UN Equity"]}))
    pd.testing.assert_frame_equal(parsed.fwd_pe, pd.DataFrame({"SPX Index": [20.5]}, index=pd.to_datetime(["2026-01-02"])),
                                  check_dtype=False, check_freq=False)
    assert list(parsed.total_return.columns) == ["SPX Index"]
    assert parsed.reit_ids == frozenset({"PLD UN Equity"})
    assert parsed.trend == [(T("2025-12-31"), "AAPL UW Equity", q4[0][1]),
                            (ARCHIVE_DATE, "AAPL UW Equity", q4[0][1])]
    assert parsed.currency == {"TSM UN Equity": "TWD"}
    assert list(parsed.fx.columns) == ["USDTWD Curncy"]
    assert sorted(parsed.value) == ["EBITDA (BDH)", "PB (BDH)", "Price (BDH)"]
    assert parsed.value["Price (BDH)"]["SPX Index"].tolist() == [4500.0]


def test_parse_archive_names_a_missing_file():
    files = archive()
    del files["value"]
    with pytest.raises(SectorInputError) as info:
        parse_archive(files)
    assert "Sector_Value_Pull_values.xlsx" in str(info.value)


def test_parse_archive_refuses_an_unknown_key_and_a_missing_tab():
    with pytest.raises(ValueError, match="Unknown archive file key") as info:
        parse_archive({**archive(), "extra": b""})
    assert not isinstance(info.value, SectorInputError)
    files = archive({"main": {"Hist 2023": None}})
    with pytest.raises(SectorInputError, match="'Hist 2023' is missing from Sector_Basket_Bloomberg_values.xlsx"):
        parse_archive(files)
