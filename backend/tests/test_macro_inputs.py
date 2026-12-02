from datetime import date, datetime, timedelta
from io import BytesIO

import pandas as pd
import pytest
from openpyxl import load_workbook

from app.macro_equity import load_constituents
from app.macro_inputs import (
    HEADS,
    MARKETS,
    SLOTS,
    TEMPLATE_END,
    MacroInputError,
    MacroInputs,
    parse_inputs,
    parse_slot,
    template_workbook,
    yahoo_ticker,
)

SLOT_IDS = [slot.id for slot in SLOTS]


@pytest.fixture(scope="module")
def templates():
    return {slot.id: template_workbook(slot.id) for slot in SLOTS}


def _edit(content: bytes, change) -> bytes:
    wb = load_workbook(BytesIO(content))
    change(wb)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _rejection(slot_id: str, content: bytes) -> MacroInputError:
    with pytest.raises(MacroInputError) as info:
        parse_slot(slot_id, content)
    assert info.value.slot_id == slot_id
    return info.value


def test_there_are_three_slots_in_contract_order():
    assert SLOT_IDS == ["factset", "macro", "pmis"]
    assert [slot.filename for slot in SLOTS] == ["FactSet_CY_Pull.xlsx", "Bloomberg_Macro_Data_Values.xlsx", "PMIs_Values.xlsx"]
    assert [slot.market for slot in SLOTS] == [None, None, None]


def test_template_end_is_a_friday():
    assert TEMPLATE_END.weekday() == 4


@pytest.mark.parametrize("slot_id", SLOT_IDS)
def test_every_template_parses(templates, slot_id):
    parsed = parse_slot(slot_id, templates[slot_id])

    expected = {
        "factset": TEMPLATE_END + timedelta(days=3), "macro": date(2026, 10, 31), "pmis": date(2026, 10, 1),
    }[slot_id]
    assert parsed.slot_id == slot_id
    assert parsed.data_through == expected


def test_template_frames_have_the_shapes_the_scorecard_reads(templates):
    factset = parse_slot("factset", templates["factset"]).frames
    tabs = [tab for _label, tab in MARKETS.values()]
    assert set(factset) == {f"{kind}|{tab}" for tab in tabs for kind in ("CY1", "CY2", "holdings")}
    assert len(factset) == 33
    cy1 = factset["CY1|SPY-US"]
    assert cy1.columns.tolist() == ["Date", "EPS", "PE (x)", "Num of Cos Up", "Num of Cos Down", "Num of Cos Unch"]
    assert cy1["Date"].iloc[0] == pd.Timestamp("2026-11-02")  # newest first; the LATEST row is the newest
    assert cy1["Date"].iloc[1] == pd.Timestamp(TEMPLATE_END)
    assert cy1["Date"].iloc[-1] == pd.Timestamp("2016-01-01")
    assert (cy1["EPS"] > 0).all()
    assert cy1["PE (x)"].between(10, 30).all()
    holdings = factset["holdings|EWJ-US"]
    assert holdings.columns.tolist() == ["id", "ticker"]
    assert len(holdings) == 20
    assert holdings["ticker"].iloc[0] == "SAMPLE1-JP"

    macro = parse_slot("macro", templates["macro"]).frames
    assert list(macro) == ["Consumer Sentiment", "Housing Permits YoY", "GDP YoY", "Retail Sales YoY",
                           "Industrial Prod YoY", "CPI YoY"]
    assert macro["CPI YoY"].shape[1] == 22
    assert macro["CPI YoY"].iat[0, 0] == "US"
    assert pd.to_datetime(macro["GDP YoY"].iat[2, 0]) == pd.Timestamp("2006-03-31")
    assert pd.to_datetime(macro["GDP YoY"].iloc[-1, 0]) == pd.Timestamp("2026-09-30")

    pmis = parse_slot("pmis", templates["pmis"]).frames
    assert "China (S&P Global/HSBC)" in pmis["All PMIs"].columns
    assert "Canada" not in pmis["All Services PMIs"].columns
    values = pmis["All PMIs"].iloc[:, 1:].apply(pd.to_numeric, errors="coerce")  # the last row is a source note
    assert values.iloc[:-1].stack().between(40, 60).all()
    assert values.iloc[-1].isna().all()


def test_pe_is_rebuilt_from_the_forward_figures(templates):
    row = next(load_workbook(BytesIO(templates["factset"]), data_only=True)["SPY-US"].iter_rows(min_row=2, max_row=2))
    values = {cell.column_letter: cell.value for cell in row}
    fwd_eps, fwd_pe, eps_cy1 = values["B"], values["C"], values["D"]  # FWD_EPS, FWD_PE, EPS_CY1
    assert values["A"] == datetime(2016, 1, 1)

    frame = parse_slot("factset", templates["factset"]).frames["CY1|SPY-US"]

    oldest = frame.iloc[-1]  # newest first, so the first sheet row is the last frame row
    assert oldest["Date"] == pd.Timestamp("2016-01-01")
    assert oldest["EPS"] == eps_cy1
    assert oldest["PE (x)"] == fwd_eps * fwd_pe / eps_cy1


def test_templates_are_reproducible():
    first = parse_slot("factset", template_workbook("factset")).frames["CY1|EWT-US"]
    second = parse_slot("factset", template_workbook("factset")).frames["CY1|EWT-US"]
    other = parse_slot("factset", template_workbook("factset")).frames["CY2|EWT-US"]

    assert first.equals(second)
    assert not first.equals(other)


def test_parse_inputs_assembles_everything(templates):
    inputs = parse_inputs(templates)

    tabs = [tab for _label, tab in MARKETS.values()]
    assert isinstance(inputs, MacroInputs)
    assert list(inputs.cy1) == tabs and list(inputs.cy2) == tabs
    assert inputs.cy1["EWC-US"].columns[1] == "EPS"
    assert len(inputs.macro) == 6
    assert len(inputs.pmis) == 2
    assert list(inputs.constituents) == list(MARKETS)
    assert all(frame.columns.tolist() == ["id", "ticker"] for frame in inputs.constituents.values())


def test_parse_inputs_names_the_missing_slot(templates):
    files = {slot_id: content for slot_id, content in templates.items() if slot_id != "pmis"}

    with pytest.raises(MacroInputError) as info:
        parse_inputs(files)

    assert info.value.slot_id == "pmis"
    assert str(info.value) == "No file uploaded for S&P Global PMIs"


def test_parse_inputs_reports_the_first_bad_file(templates):
    files = templates | {"pmis": b"hello", "macro": templates["pmis"]}

    with pytest.raises(MacroInputError) as info:
        parse_inputs(files)

    assert info.value.slot_id == "macro"


def test_unknown_slot_is_a_key_error(templates):
    with pytest.raises(KeyError):
        parse_slot("cy3", templates["factset"])


def test_non_xlsx_bytes_are_rejected_without_leaking_internals(templates):
    for content in (b"hello", b"", b"PK\x03\x04 but not a real zip"):
        message = str(_rejection("factset", content))
        assert ".xlsx" in message
        assert "Error" not in message and "Traceback" not in message


def test_a_zip_that_is_not_a_workbook_is_rejected():
    import zipfile

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("notes.txt", "not a workbook")

    assert ".xlsx" in str(_rejection("pmis", buffer.getvalue()))


def test_factset_without_a_market_tab(templates):
    content = _edit(templates["factset"], lambda wb: wb.__delitem__("EWT-US"))

    message = str(_rejection("factset", content))

    assert message == "FactSet CY pull (estimates and ETF holdings): missing sheet 'EWT-US'."


def test_factset_with_a_renamed_header(templates):
    def rename(wb):
        wb["EWG-US"]["D1"] = "EPS_CY"

    message = str(_rejection("factset", _edit(templates["factset"], rename)))

    assert message == "FactSet CY pull (estimates and ETF holdings): sheet 'EWG-US' has no 'EPS_CY1' column in row 1."


def test_factset_names_every_missing_header(templates):
    def rename(wb):
        wb["EWG-US"]["B1"] = None
        wb["EWG-US"]["K1"] = "x"

    message = str(_rejection("factset", _edit(templates["factset"], rename)))

    assert message == ("FactSet CY pull (estimates and ETF holdings): sheet 'EWG-US' has no "
                       "'FWD_EPS', 'UNCH_CY2' column in row 1.")


def test_factset_without_a_tickers_header(templates):
    def blank(wb):
        wb["SPY-US"]["M1"] = None

    message = str(_rejection("factset", _edit(templates["factset"], blank)))

    assert message == "FactSet CY pull (estimates and ETF holdings): sheet 'SPY-US' has no 'Tickers' column (ETF holdings)."


def test_factset_tickers_header_is_matched_case_insensitively_and_trimmed(templates):
    def shout(wb):
        wb["SPY-US"]["M1"] = "  TICKERS "

    holdings = parse_slot("factset", _edit(templates["factset"], shout)).frames["holdings|SPY-US"]

    assert len(holdings) == 20 and holdings["ticker"].iloc[0] == "SAMPLE1-US"


def test_factset_tab_without_its_identifier_in_a1(templates):
    def rename(wb):
        wb["SPY-US"]["A1"] = "SPY"

    message = str(_rejection("factset", _edit(templates["factset"], rename)))

    assert message == ("FactSet CY pull (estimates and ETF holdings): sheet 'SPY-US' must hold its FactSet "
                       "identifier 'SPY-US' in cell A1.")


def test_factset_tab_without_a_numeric_eps_names_the_refresh(templates):
    def blank(wb):
        ws = wb["EWC-US"]
        for row in ws.iter_rows(min_row=2, min_col=4, max_col=4):  # EPS_CY1
            row[0].value = None
        ws["Q2"] = None  # EPS_CY1_LATEST: a #Calc'd pull has no usable latest row either

    message = str(_rejection("factset", _edit(templates["factset"], blank)))

    assert message == ("FactSet CY pull (estimates and ETF holdings): sheet 'EWC-US' has no dated row with a numeric "
                       "EPS_CY1. If the file was saved before the FactSet refresh finished, refresh it, wait until no "
                       "cell shows #Calc, and save again.")


def test_factset_tab_without_a_yahoo_mappable_holding(templates):
    def cash_only(wb):
        for row in wb["EWJ-US"].iter_rows(min_row=2, min_col=13, max_col=13):
            row[0].value = "-"

    message = str(_rejection("factset", _edit(templates["factset"], cash_only)))

    assert message == ("FactSet CY pull (estimates and ETF holdings): sheet 'EWJ-US' has no holding with a ticker "
                       "that maps to a Yahoo symbol.")


def test_factset_ignores_extra_tabs(templates):
    content = _edit(templates["factset"], lambda wb: wb.create_sheet("Notes"))

    assert len(parse_slot("factset", content).frames) == 33


def test_factset_latest_row_is_only_appended_when_newer(templates):
    def stale(wb):
        wb["SPY-US"]["N2"] = datetime(2026, 10, 1)  # older than the last weekly row

    frames = parse_slot("factset", _edit(templates["factset"], stale)).frames

    assert frames["CY1|SPY-US"]["Date"].iloc[0] == pd.Timestamp(TEMPLATE_END)
    assert frames["CY1|EWC-US"]["Date"].iloc[0] == pd.Timestamp("2026-11-02")


def test_factset_accepts_excel_serial_dates(templates):
    def serials(wb):
        ws = wb["SPY-US"]
        for row in ws.iter_rows(min_row=2, min_col=1, max_col=1):
            row[0].value = (row[0].value - datetime(1899, 12, 30)).days
            row[0].number_format = "General"

    frames = parse_slot("factset", _edit(templates["factset"], serials)).frames

    assert frames["CY1|SPY-US"].equals(parse_slot("factset", templates["factset"]).frames["CY1|SPY-US"])


def test_factset_holdings_drop_blank_and_padding_ids(templates):
    def pad(wb):
        ws = wb["SPY-US"]
        ws["L22"], ws["M22"] = "#N/A", "x-US"
        ws["L23"], ws["M23"] = None, "y-US"
        ws["L24"], ws["M24"] = "NOTICKER", None  # an id whose ticker formula is missing keeps its row

    holdings = parse_slot("factset", _edit(templates["factset"], pad)).frames["holdings|SPY-US"]

    assert len(holdings) == 21
    assert holdings["id"].iloc[-1] == "NOTICKER" and pd.isna(holdings["ticker"].iloc[-1])


def test_macro_without_a_sheet(templates):
    content = _edit(templates["macro"], lambda wb: wb.remove(wb["CPI YoY"]))

    assert "CPI YoY" in str(_rejection("macro", content))


def test_macro_without_a_country_pair(templates):
    def drop_japan(wb):
        ws = wb["GDP YoY"]
        column = next(c.column for c in ws[1] if c.value == "Japan")
        ws.delete_cols(column, 2)

    message = str(_rejection("macro", _edit(templates["macro"], drop_japan)))

    assert "Japan" in message and "GDP YoY" in message


def test_macro_does_not_need_the_pairs_the_scorecard_never_reads(templates):
    def drop(wb):
        for sheet, country in (("Industrial Prod YoY", "Canada"), ("Housing Permits YoY", "Taiwan")):
            ws = wb[sheet]
            column = next(c.column for c in ws[1] if c.value == country)
            ws.delete_cols(column, 2)

    assert parse_slot("macro", _edit(templates["macro"], drop)).data_through == date(2026, 10, 31)


def test_macro_still_needs_canada_in_other_sheets(templates):
    def drop(wb):
        ws = wb["CPI YoY"]
        ws.delete_cols(next(c.column for c in ws[1] if c.value == "Canada"), 2)

    assert "Canada" in str(_rejection("macro", _edit(templates["macro"], drop)))


def test_pmis_without_the_services_sheet(templates):
    content = _edit(templates["pmis"], lambda wb: wb.remove(wb["All Services PMIs"]))

    assert "All Services PMIs" in str(_rejection("pmis", content))


def test_pmis_without_a_country_column(templates):
    def drop_france(wb):
        ws = wb["All PMIs"]
        ws.delete_cols(next(c.column for c in ws[1] if c.value == "France"))

    message = str(_rejection("pmis", _edit(templates["pmis"], drop_france)))

    assert "France" in message and "All PMIs" in message


def test_pmis_without_a_date_column(templates):
    def rename(wb):
        wb["All PMIs"]["A1"] = "Month"

    message = str(_rejection("pmis", _edit(templates["pmis"], rename)))

    assert "Date" in message and "All PMIs" in message


def test_services_pmis_need_no_canada_korea_or_taiwan(templates):
    sheet = parse_slot("pmis", templates["pmis"]).frames["All Services PMIs"]

    assert not {"Canada", "South Korea", "Taiwan"} & set(sheet.columns)


def test_pmis_china_matches_any_column_starting_with_china(templates):
    def rename(wb):
        ws = wb["All Services PMIs"]
        next(c for c in ws[1] if c.value == "China").value = "China (Caixin)"

    assert parse_slot("pmis", _edit(templates["pmis"], rename)).data_through == date(2026, 10, 1)


@pytest.mark.parametrize("code, expected", [
    ("8306-JP", "8306.T"),
    ("BRK.B-US", "BRK-B"),
    ("NDA.FI-FI", "NDA-FI.HE"),
    ("700-HK", "0700.HK"),
    ("600519-CN", "600519.SS"),
    ("000858-CN", "000858.SZ"),
    ("-", None),
    ("FOUSA00DRS-US", None),
    ("ABC-XX", None),
    ("NOCODE", None),
    (None, None),
])
def test_yahoo_ticker(code, expected):
    assert yahoo_ticker(code) == expected


def test_the_live_macro_workbook_is_refused_for_its_formulas(templates):
    def live(wb):
        wb["Series Descriptions"]["A2"] = '=BDH("X","PX_LAST")'  # a sheet the scorecard never reads is scanned too

    message = str(_rejection("macro", _edit(templates["macro"], live)))

    assert message == (
        "Bloomberg macro series: this workbook still contains formulas, so it looks like the live Bloomberg_Macro_Data_Live.xlsx. "
        "Refresh it at a Bloomberg terminal, then upload a values copy saved as "
        "Bloomberg_Macro_Data_Values_<yyyy-mm-dd>.xlsx (see How to get it).")


def test_the_live_pmis_workbook_is_refused_for_its_formulas(templates):
    assert parse_slot("pmis", templates["pmis"]).slot_id == "pmis"

    def live(wb):
        ws = wb["All PMIs"]
        ws["B2"] = '=BDH("X","PX_LAST")'

    message = str(_rejection("pmis", _edit(templates["pmis"], live)))

    assert message == (
        "S&P Global PMIs: this workbook still contains formulas, so it looks like the live PMIs.xlsx. "
        "Refresh it at a Bloomberg terminal, then upload a values copy saved as "
        "PMIs_Values_<yyyy-mm-dd>.xlsx (see How to get it).")


def test_a_text_cell_that_merely_contains_an_equals_sign_is_not_a_formula(templates):
    def text(wb):
        wb["Series Descriptions"]["A2"] = "CPI = prices"

    assert parse_slot("macro", _edit(templates["macro"], text)).data_through == date(2026, 10, 31)


def test_pmis_data_through_ignores_prefilled_future_dates(templates):
    def prefill(wb):
        for ws in wb.worksheets:
            for month in pd.date_range("2026-11-01", "2027-12-01", freq="MS"):
                ws.append([month.to_pydatetime()])  # a date and blank country cells, like the real export

    assert parse_slot("pmis", _edit(templates["pmis"], prefill)).data_through == date(2026, 10, 1)


def test_pmis_data_through_counts_only_the_columns_the_scorecard_reads(templates):
    def global_only(wb):
        ws = wb["All PMIs"]
        header = [c.value for c in ws[1]]
        ws.append([datetime(2027, 1, 1), *([51.0] + [None] * (len(header) - 2))])  # only the "Global" column

    assert parse_slot("pmis", _edit(templates["pmis"], global_only)).data_through == date(2026, 10, 1)


def test_pmis_data_through_follows_a_new_value(templates):
    def newer(wb):
        ws = wb["All Services PMIs"]
        header = [c.value for c in ws[1]]
        row = [datetime(2026, 11, 1)] + [None] * (len(header) - 1)
        row[header.index("Japan")] = 49.5
        ws.append(row)

    assert parse_slot("pmis", _edit(templates["pmis"], newer)).data_through == date(2026, 11, 1)


def test_load_constituents_returns_sorted_yahoo_symbols(templates):
    inputs = parse_inputs(templates)

    for key in MARKETS:
        symbols = load_constituents(inputs, key)
        assert symbols and symbols == sorted(symbols)
        assert all(yahoo_ticker(code) in symbols for code in inputs.constituents[key]["ticker"])

    assert {s[-3:] for s in load_constituents(inputs, "CN")} == {".SS", ".SZ", ".HK"}
    assert {s.rsplit(".", 1)[-1] for s in load_constituents(inputs, "EZ")} == {"PA", "DE", "MI", "AS"}


def test_the_pmis_workbook_in_the_factset_slot(templates):
    message = str(_rejection("factset", templates["pmis"]))

    assert "missing sheets 'SPY-US'" in message


def test_heads_are_the_ten_codes_the_pull_carries():
    assert HEADS == ["FWD_EPS", "FWD_PE", "EPS_CY1", "EPS_CY2", "UP_CY1", "DOWN_CY1", "UNCH_CY1",
                     "UP_CY2", "DOWN_CY2", "UNCH_CY2"]
