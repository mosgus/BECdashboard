"""The 3 uploaded files the Macro scorecard is built from, their parsers, and format templates.

Pure: no database, no network, no filesystem. Bytes in, frames out.

`parse_slot` turns one uploaded workbook into the frames the scorecard reads, or raises
`MacroInputError` with a message a user can act on. It checks only what the scorecard actually
reads. The FactSet slot is one Excel add-in pull with a tab per ETF; its estimates and holdings are
read exactly as the scorecard project's `factset_pull.py` reads them. The Bloomberg macro slot must be
a values copy: a workbook that still holds formulas is the live terminal sheet and is refused.
`template_workbook` writes a workbook with the real export's structure (sheet names, header rows,
column order, date formats) and entirely synthetic values. It is the "Sample data" download: the
licensed FactSet / Bloomberg / S&P Global exports themselves are never served.

Port of the loaders in the scorecard project's `factset_pull.py`, `scorecard.py` and
`econ_scorecard.py`. The calculations that consume these frames are not ported here.
"""

import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from io import BytesIO

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook

MARKETS = {  # key -> (label, FactSet pull tab)
    "US": ("U.S.", "SPY-US"), "CA": ("Canada", "EWC-US"), "UK": ("U.K.", "EWU-US"), "EZ": ("Eurozone", "EZU-US"),
    "DE": ("Germany", "EWG-US"), "FR": ("France", "EWQ-US"), "JP": ("Japan", "EWJ-US"),
    "CN": ("China", "MCHI-US"), "BR": ("Brazil", "EWZ-US"), "KR": ("South Korea", "EWY-US"), "TW": ("Taiwan", "EWT-US"),
}

# FactSet country code (the part after the last "-" in a holdings ticker) -> Yahoo suffix.
YF_SUFFIX = {"FR": ".PA", "DE": ".DE", "IT": ".MI", "NL": ".AS", "ES": ".MC", "FI": ".HE",
             "BE": ".BR", "AT": ".VI", "IE": ".IR", "PT": ".LS", "GB": ".L", "JP": ".T",
             "CA": ".TO", "BR": ".SA", "KR": ".KS", "TW": ".TW"}

MACRO_SHEET = {"Consumer Sentiment": "Consumer Sentiment", "Housing": "Housing Permits YoY", "GDP": "GDP YoY",
               "Retail Sales": "Retail Sales YoY", "Industrial Production": "Industrial Prod YoY", "CPI": "CPI YoY"}
MACRO_COL = {"US": "US", "CA": "Canada", "UK": "UK", "EZ": "Eurozone", "DE": "Germany", "FR": "France",
             "JP": "Japan", "CN": "China", "BR": "Brazil", "KR": "South Korea", "TW": "Taiwan"}
PMI_COL = {"US": "United States", "CA": "Canada", "UK": "United Kingdom", "EZ": "Euro Area", "DE": "Germany",
           "FR": "France", "JP": "Japan", "CN": "China", "BR": "Brazil", "KR": "South Korea", "TW": "Taiwan"}

# The (country, row) pairs the economic scorecard never looks up: it shows them as n/a before reading
# the series. A workbook need not have them.
_MISSING_MACRO = {("CA", "Industrial Production"), ("TW", "Housing")}
_MISSING_SERVICES_PMI = {"CA", "KR", "TW"}

_ZIP_SIGNATURE = b"PK\x03\x04"

# The FactSet pull's weekly block and its LATEST block share these headers (the latter with LATEST_SUFFIX).
HEADS = ["FWD_EPS", "FWD_PE", "EPS_CY1", "EPS_CY2", "UP_CY1", "DOWN_CY1", "UNCH_CY1", "UP_CY2", "DOWN_CY2", "UNCH_CY2"]
LATEST_SUFFIX = "_LATEST"
TICKERS = "Tickers"

TEMPLATE_END = date(2026, 10, 30)  # a Friday; the last date in every dated template


@dataclass(frozen=True)
class Slot:
    id: str
    label: str  # shown to users in the upload dialog
    source: str  # "FactSet" | "Bloomberg" | "S&P Global"
    filename: str  # the conventional export name; also the template's download name
    market: str | None  # always None: kept so the stored-slot serialization does not change


SLOTS: tuple[Slot, ...] = (
    Slot("factset", "FactSet CY pull (estimates and ETF holdings)", "FactSet", "FactSet_CY_Pull.xlsx", None),
    Slot("macro", "Bloomberg macro series", "Bloomberg", "Bloomberg_Macro_Data_Values.xlsx", None),
    Slot("pmis", "S&P Global PMIs", "S&P Global", "PMIs_Values.xlsx", None),
)
_SLOT_BY_ID = {slot.id: slot for slot in SLOTS}


class MacroInputError(ValueError):
    """An uploaded workbook the scorecard cannot use. str(exc) is for the person who uploaded it."""

    def __init__(self, slot_id: str, message: str):
        super().__init__(message)
        self.slot_id = slot_id


_FORMULA_MESSAGE = {
    "macro": "this workbook still contains formulas, so it looks like the live Bloomberg_Macro_Data_Live.xlsx. "
             "Refresh it at a Bloomberg terminal, then upload a values copy saved as "
             "Bloomberg_Macro_Data_Values_<yyyy-mm-dd>.xlsx (see How to get it).",
    "pmis": "this workbook still contains formulas, so it looks like the live PMIs.xlsx. "
            "Refresh it at a Bloomberg terminal, then upload a values copy saved as "
            "PMIs_Values_<yyyy-mm-dd>.xlsx (see How to get it).",
}


@dataclass(frozen=True)
class ParsedSlot:
    slot_id: str
    data_through: date | None  # newest date in the file
    frames: dict[str, pd.DataFrame]


@dataclass(frozen=True)
class MacroInputs:
    cy1: dict[str, pd.DataFrame]  # FactSet pull tab name -> estimates frame (newest first), the 11 MARKETS tabs
    cy2: dict[str, pd.DataFrame]
    macro: dict[str, pd.DataFrame]  # the six MACRO_SHEET sheet names -> frame
    pmis: dict[str, pd.DataFrame]  # "All PMIs", "All Services PMIs" -> frame
    constituents: dict[str, pd.DataFrame]  # MARKETS key -> holdings frame: FactSet `id` and `ticker` columns


def yahoo_ticker(code: str) -> str | None:
    """'8306-JP' -> '8306.T', 'BRK.B-US' -> 'BRK-B', 'NDA.FI-FI' -> 'NDA-FI.HE', '700-HK' -> '0700.HK',
    '600519-CN' -> '600519.SS', '000858-CN' -> '000858.SZ'. None for cash/other rows."""
    if not isinstance(code, str) or "-" not in code or code == "-" or code.startswith("FOUSA"):
        return None
    sym, country = code.rsplit("-", 1)
    if country == "US":
        return sym.replace(".", "-")
    if country == "HK":
        return sym.zfill(4) + ".HK"
    if country == "CN":  # A-shares: 6xxxxx / 9xxxxx Shanghai, 0xxxxx / 3xxxxx Shenzhen
        return sym + (".SS" if sym[0] in "69" else ".SZ")
    if country not in YF_SUFFIX:
        return None
    return sym.replace(".", "-") + YF_SUFFIX[country]


# --------------------------------------------------------------------------- parsing


def _not_xlsx(slot: Slot) -> MacroInputError:
    return MacroInputError(slot.id, f"{slot.label}: the file must be an .xlsx workbook, and this one could not be opened.")


def _load_book(slot: Slot, content: bytes) -> pd.ExcelFile:
    if not content.startswith(_ZIP_SIGNATURE):
        raise _not_xlsx(slot)
    try:
        return pd.ExcelFile(BytesIO(content), engine="openpyxl")
    except Exception:  # BadZipFile, InvalidFileException, XML errors: all mean "not a usable workbook"
        raise _not_xlsx(slot) from None


def _read(slot: Slot, book: pd.ExcelFile, **kwargs):
    try:
        return pd.read_excel(book, **kwargs)
    except Exception:  # a sheet whose XML is damaged is as unusable as a file that is not a workbook
        raise _not_xlsx(slot) from None


def _quoted(names) -> str:
    return ", ".join(f"'{name}'" for name in names)


def _require_sheets(slot: Slot, book: pd.ExcelFile, names: list[str]) -> None:
    missing = [name for name in names if name not in book.sheet_names]
    if missing:
        plural = "sheets" if len(missing) > 1 else "sheet"
        raise MacroInputError(slot.id, f"{slot.label}: missing {plural} {_quoted(missing)}.")


def _newest(dates: pd.Series) -> date | None:
    newest = pd.to_datetime(dates, errors="coerce").max()
    return None if pd.isna(newest) else newest.date()


def _later(a: date | None, b: date | None) -> date | None:
    return b if a is None else a if b is None else max(a, b)


def _dates(s: pd.Series) -> pd.Series:
    """Date column as written by FDS ... .dates: real dates if the cells are date-formatted, else Excel serials."""
    def one(v):
        if isinstance(v, (pd.Timestamp, datetime)):
            return pd.Timestamp(v)
        if isinstance(v, (int, float)) and 20000 < v < 100000:          # Excel serial (days since 1899-12-30)
            return pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(v))
        return pd.NaT
    return pd.to_datetime(s.map(one), errors="coerce").dt.normalize()


def _weekly(tab: str, raw: pd.DataFrame) -> pd.DataFrame:
    """Weekly block (+ today's point if newer), oldest first; Date + HEADS, numbers coerced ('-', #N/A -> NaN)."""
    raw = raw.rename(columns={tab: "Date"})
    d = raw[["Date"] + HEADS].copy()
    d["Date"] = _dates(d["Date"])
    d = d.dropna(subset=["Date"]).copy()
    d[HEADS] = d[HEADS].apply(pd.to_numeric, errors="coerce")
    if "LATEST_DATE" in raw:
        last = raw[["LATEST_DATE"] + [h + LATEST_SUFFIX for h in HEADS]].iloc[[0]].copy()
        last.columns = ["Date"] + HEADS
        last["Date"] = _dates(last["Date"])
        last[HEADS] = last[HEADS].apply(pd.to_numeric, errors="coerce")
        if last["Date"].notna().all() and last["EPS_CY1"].notna().all() and last["Date"].iloc[0] > d["Date"].max():
            d = pd.concat([d, last], ignore_index=True)
    return d


def _estimates(d: pd.DataFrame, cy: str) -> pd.DataFrame:
    """One calendar year's estimate history for an ETF, newest first:
    Date, EPS, PE (x), Num of Cos Up / Down / Unch."""
    y = cy[-1]
    e = d[f"EPS_CY{y}"]
    return pd.DataFrame({
        "Date": d["Date"], "EPS": e, "PE (x)": d["FWD_EPS"] * d["FWD_PE"] / e,
        "Num of Cos Up": d[f"UP_CY{y}"], "Num of Cos Down": d[f"DOWN_CY{y}"], "Num of Cos Unch": d[f"UNCH_CY{y}"],
    }).iloc[::-1].reset_index(drop=True)


def _holdings(slot: Slot, content: bytes, tabs: list[str]) -> dict[str, pd.DataFrame]:
    """Current members of each ETF: FactSet id + ticker-region code ('SAB-ES'). Cash, futures and ids FactSet
    can't map keep their row with a non-ticker value (e.g. '#N/A'); the scorecard skips those."""
    # openpyxl, not pandas: pandas turns Excel error cells into blanks, but here '#N/A' (not a stock) and an
    # empty cell (Tickers formula missing on that row) mean different things
    out = {}
    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise _not_xlsx(slot) from None
    try:
        for tab in tabs:
            try:
                rows = wb[tab].iter_rows(values_only=True)
                head = [str(v).strip().lower() if v is not None else "" for v in next(rows, ())]
                if TICKERS.lower() not in head:
                    raise MacroInputError(slot.id, f"{slot.label}: sheet '{tab}' has no 'Tickers' column (ETF holdings).")
                t = head.index(TICKERS.lower())
                recs = [(r[t - 1], r[t]) for r in rows if len(r) > t]
            except MacroInputError:
                raise
            except Exception:  # a sheet whose XML is damaged is as unusable as a file that is not a workbook
                raise _not_xlsx(slot) from None
            h = pd.DataFrame(recs, columns=["id", "ticker"])
            h = h[h["id"].notna() & (h["id"].astype(str).str.strip() != "")]
            h = h[~h["id"].astype(str).str.startswith("#")]                   # array padding
            out[tab] = h.astype({"id": str}).reset_index(drop=True)
    finally:
        wb.close()
    return out


def _parse_factset(slot: Slot, book: pd.ExcelFile, content: bytes) -> ParsedSlot:
    tabs = [tab for _label, tab in MARKETS.values()]
    _require_sheets(slot, book, tabs)
    raw = _read(slot, book, sheet_name=tabs)
    for tab in tabs:  # row-1 checks first, across every tab, so a bad header is named before a half-empty pull
        missing = [head for head in HEADS if head not in raw[tab].columns]
        if missing:
            raise MacroInputError(slot.id, f"{slot.label}: sheet '{tab}' has no {_quoted(missing)} column in row 1.")
        if raw[tab].columns[0] != tab:
            raise MacroInputError(
                slot.id, f"{slot.label}: sheet '{tab}' must hold its FactSet identifier '{tab}' in cell A1.")
    holdings = _holdings(slot, content, tabs)
    frames: dict[str, pd.DataFrame] = {}
    data_through = None
    for tab in tabs:
        weekly = _weekly(tab, raw[tab])
        if not weekly["EPS_CY1"].notna().any():
            raise MacroInputError(
                slot.id, f"{slot.label}: sheet '{tab}' has no dated row with a numeric EPS_CY1. If the file was saved "
                         "before the FactSet refresh finished, refresh it, wait until no cell shows #Calc, and save again.")
        if not any(yahoo_ticker(t) for t in holdings[tab]["ticker"]):
            raise MacroInputError(
                slot.id, f"{slot.label}: sheet '{tab}' has no holding with a ticker that maps to a Yahoo symbol.")
        data_through = _later(data_through, weekly["Date"].max().date())
        frames[f"CY1|{tab}"] = _estimates(weekly, "CY1")
        frames[f"CY2|{tab}"] = _estimates(weekly, "CY2")
        frames[f"holdings|{tab}"] = holdings[tab]
    return ParsedSlot(slot.id, data_through, frames)


def _reject_formulas(slot: Slot, content: bytes) -> None:
    """The live Bloomberg sheet holds BDH formulas. Without cached values the anchor cell of each series reads
    as empty, so every series would silently lose its first row. Only a values copy is accepted."""
    found = False
    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=False)
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    if any(isinstance(v, str) and v.startswith("=") for v in row):
                        found = True
                        break
                if found:
                    break
        finally:
            wb.close()
    except Exception:  # a sheet whose XML is damaged is as unusable as a file that is not a workbook
        raise _not_xlsx(slot) from None
    if found:
        raise MacroInputError(slot.id, f"{slot.label}: {_FORMULA_MESSAGE[slot.id]}")


def _parse_macro(slot: Slot, book: pd.ExcelFile, content: bytes) -> ParsedSlot:
    _reject_formulas(slot, content)
    sheets = list(MACRO_SHEET.values())
    _require_sheets(slot, book, sheets)
    frames = _read(slot, book, sheet_name=sheets, header=None)
    data_through = None
    for row, sheet in MACRO_SHEET.items():
        df = frames[sheet]
        pairs = range(0, df.shape[1] - 1, 2)
        headers = {str(df.iat[0, c]).strip() for c in pairs} if len(df) else set()
        missing = [MACRO_COL[key] for key in MACRO_COL if (key, row) not in _MISSING_MACRO
                   and MACRO_COL[key] not in headers]
        if missing:
            raise MacroInputError(
                slot.id, f"{slot.label}: sheet '{sheet}' has no column pair headed {_quoted(missing)} in row 1.")
        for c in pairs:
            data_through = _later(data_through, _newest(df.iloc[2:, c]))
    return ParsedSlot(slot.id, data_through, dict(frames))


def _parse_pmis(slot: Slot, book: pd.ExcelFile, content: bytes) -> ParsedSlot:
    _reject_formulas(slot, content)
    sheets = ["All PMIs", "All Services PMIs"]
    _require_sheets(slot, book, sheets)
    frames = _read(slot, book, sheet_name=sheets)
    data_through = None
    for sheet in sheets:
        df = frames[sheet]
        if "Date" not in df.columns:
            raise MacroInputError(slot.id, f"{slot.label}: sheet '{sheet}' has no 'Date' column.")
        names = [str(column) for column in df.columns]
        skipped = _MISSING_SERVICES_PMI if sheet == "All Services PMIs" else set()
        missing = []
        validated = []  # the country columns the scorecard reads from this sheet
        for key, name in PMI_COL.items():
            if key in skipped:
                continue
            found = [n for n in names if n.startswith("China")] if key == "CN" else [name] * (name in names)
            if not found:
                missing.append(name)
            validated.extend(found)
        if missing:
            raise MacroInputError(slot.id, f"{slot.label}: sheet '{sheet}' has no column {_quoted(missing)}.")
        # The export pre-fills dates years ahead of the last published month, so a date counts only on a row
        # where a validated country has a value.
        values = df[list(dict.fromkeys(validated))].apply(pd.to_numeric, errors="coerce")
        data_through = _later(data_through, _newest(df.loc[values.notna().any(axis=1), "Date"]))
    return ParsedSlot(slot.id, data_through, dict(frames))


_PARSERS = {"factset": _parse_factset, "macro": _parse_macro, "pmis": _parse_pmis}


def parse_slot(slot_id: str, content: bytes) -> ParsedSlot:
    slot = _SLOT_BY_ID[slot_id]  # unknown slot_id -> KeyError
    book = _load_book(slot, content)
    return _PARSERS[slot_id](slot, book, content)


def parse_inputs(files: Mapping[str, bytes]) -> MacroInputs:
    parsed = {}
    for slot in SLOTS:
        if slot.id not in files:
            raise MacroInputError(slot.id, f"No file uploaded for {slot.label}")
        parsed[slot.id] = parse_slot(slot.id, files[slot.id])
    frames = parsed["factset"].frames
    return MacroInputs(
        cy1={tab: frames[f"CY1|{tab}"] for _label, tab in MARKETS.values()},
        cy2={tab: frames[f"CY2|{tab}"] for _label, tab in MARKETS.values()},
        macro=parsed["macro"].frames,
        pmis=parsed["pmis"].frames,
        constituents={key: frames[f"holdings|{tab}"] for key, (_label, tab) in MARKETS.items()},
    )


# --------------------------------------------------------------------------- templates
# Structure is copied from the real exports: sheet names and order, header rows, column order and
# date formats. Every value is generated.

# The real Bloomberg workbook: one tab per indicator, then two the scorecard ignores. Each indicator tab
# holds one (date, value) column pair per country, in this order, country name in row 1, ticker in row 2.
_MACRO_COUNTRY_ORDER = ["US", "Canada", "Eurozone", "Germany", "France", "UK", "China", "Brazil", "South Korea",
                        "Japan", "Taiwan"]
_MACRO_SHEET_ORDER = [*MACRO_SHEET.values(), "Credit", "Series Descriptions"]
_DESCRIPTION_COLUMNS = ["Category (Tab)", "Country", "Ticker", "Name", "Short Description", "Frequency", "Source",
                        "Long Description (spills right)"]
# Series the scorecard divides by or compounds: these must stay positive levels, not +/- rates.
_LEVEL_HOUSING = {"Eurozone", "Germany", "UK", "Brazil", "South Korea"}
_ANNUALIZED_GDP = {"US", "Canada", "Japan"}

_MANUFACTURING_PMI_COLUMNS = [
    "Date", "Global", "United States", "Canada", "United Kingdom", "Euro Area", "Germany", "France", "Italy",
    "Spain", "Greece", "Ireland", "China (S&P Global/HSBC)", "Japan", "Brazil", "India", "Russia", "Mexico",
    "South Korea", "Indonesia", "Taiwan", "Turkey", "Czech Republic", "Poland"]
_SERVICES_PMI_COLUMNS = [
    "Date", "Global", "United States", "United Kingdom", "Euro Area", "Germany", "France", "Italy", "Spain",
    "Ireland", "China", "Japan", "Brazil", "India", "Russia"]

_TEMPLATE_ROWS = 20
_TEMPLATE_CODES = {"US": ["US"], "CA": ["CA"], "UK": ["GB"], "EZ": ["FR", "DE", "IT", "NL"], "DE": ["DE"],
                   "FR": ["FR"], "JP": ["JP"], "CN": ["CN", "HK"], "BR": ["BR"], "KR": ["KR"], "TW": ["TW"]}


def _rng(slot_id: str) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(slot_id.encode()))  # not hash(): that varies per process


def _walk(rng: np.random.Generator, n: int, mean: float, sd: float, persistence: float = 0.9) -> np.ndarray:
    """A mean-reverting random series, so the values drift without running away."""
    out = np.empty(n)
    x = mean
    for i in range(n):
        x = mean + persistence * (x - mean) + sd * rng.standard_normal()
        out[i] = x
    return out


def _bytes(workbook: Workbook) -> bytes:
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _factset_template(rng: np.random.Generator) -> bytes:
    weeks = pd.date_range("2016-01-01", TEMPLATE_END, freq="W-FRI")  # oldest first, like the pull
    n = len(weeks)
    dates = [d.to_pydatetime() for d in weeks]
    latest_date = datetime.combine(TEMPLATE_END + timedelta(days=3), time())
    wb = Workbook()
    wb.remove(wb.active)
    for key, (_label, tab) in MARKETS.items():
        eps1 = rng.uniform(3, 30) * np.exp(np.cumsum(rng.normal(0.0008, 0.01, n)))
        eps2 = eps1 * 1.08
        fwd_eps = (eps1 + eps2) / 2
        fwd_pe = np.clip(_walk(rng, n, 20, 1.2), 10, 28)
        counts = {name: rng.integers(lo, hi, n) for name, (lo, hi) in
                  {"UP_CY1": (1, 41), "DOWN_CY1": (1, 41), "UNCH_CY1": (0, 15),
                   "UP_CY2": (1, 41), "DOWN_CY2": (1, 41), "UNCH_CY2": (0, 15)}.items()}
        columns = {"FWD_EPS": fwd_eps, "FWD_PE": fwd_pe, "EPS_CY1": eps1, "EPS_CY2": eps2, **counts}
        ws = wb.create_sheet(tab)
        ws.append([tab, *HEADS, "Cos", TICKERS, "LATEST_DATE", *[h + LATEST_SUFFIX for h in HEADS]])
        for i in range(n):
            ws.append([dates[i], *(float(columns[h][i]) if h not in counts else int(columns[h][i]) for h in HEADS)])
        first, cons, tick = 2, len(HEADS) + 2, len(HEADS) + 3
        codes = _TEMPLATE_CODES[key]
        for i in range(1, _TEMPLATE_ROWS + 1):
            code = codes[(i - 1) % len(codes)]
            if key == "CN":  # A-share digits starting 6 or 0, or Hong Kong digits
                symbol = f"{6 if (i // 2) % 2 else 0}{i:05d}" if code == "CN" else str(9000 + i)
            else:
                symbol = f"SAMPLE{i}"
            ws.cell(row=first + i - 1, column=cons, value=f"SAMPLE-ID-{i}")
            ws.cell(row=first + i - 1, column=tick, value=f"{symbol}-{code}")
        # the LATEST block: today's point, one row, a few days after the last weekly row
        ws.cell(row=2, column=tick + 1, value=latest_date)
        for j, h in enumerate(HEADS, tick + 2):
            ws.cell(row=2, column=j, value=int(columns[h][-1]) if h in counts else float(columns[h][-1]) * 1.002)
    return _bytes(wb)


def _macro_series(rng: np.random.Generator, sheet: str, country: str, n: int) -> np.ndarray:
    if sheet == "Consumer Sentiment":
        values = _walk(rng, n, rng.uniform(60, 100), 3.0)
    elif sheet == "Housing Permits YoY":
        values = _walk(rng, n, rng.uniform(100, 160), 4.0) if country in _LEVEL_HOUSING else _walk(rng, n, 2, 3.0)
    elif sheet == "GDP YoY":
        values = _walk(rng, n, 0.6, 0.6, 0.6) * (4 if country in _ANNUALIZED_GDP else 1)
    elif sheet == "Retail Sales YoY":
        values = _walk(rng, n, 3, 1.5)
    elif sheet == "Industrial Prod YoY":
        values = _walk(rng, n, 1.5, 2.0)
    elif sheet == "CPI YoY":
        values = _walk(rng, n, 2.5, 0.4)
    else:  # Credit
        values = _walk(rng, n, 1, 0.5)
    values = np.round(values, 2)
    if values[-1] == 0:  # a trailing exact 0 is read as an unpublished placeholder
        values[-1] = 0.1
    return values


def _macro_template(rng: np.random.Generator) -> bytes:
    monthly = pd.date_range("2006-01-31", "2026-10-31", freq="ME")
    quarterly = pd.date_range("2006-01-31", "2026-09-30", freq="QE")
    wb = Workbook()
    wb.remove(wb.active)
    ticker_no = 0
    for sheet in _MACRO_SHEET_ORDER[:-1]:
        ws = wb.create_sheet(sheet)
        dates = quarterly if sheet == "GDP YoY" else monthly
        n = len(dates)
        py_dates = [d.to_pydatetime() for d in dates]
        for j, country in enumerate(_MACRO_COUNTRY_ORDER):
            ticker_no += 1
            ws.cell(row=1, column=2 * j + 1, value=country)
            ws.cell(row=2, column=2 * j + 1, value=f"SAMPLE{ticker_no} Index")
            values = _macro_series(rng, sheet, country, n)
            for i in range(n):
                date_cell = ws.cell(row=i + 3, column=2 * j + 1, value=py_dates[i])
                date_cell.number_format = "mm-dd-yy"
                ws.cell(row=i + 3, column=2 * j + 2, value=float(values[i]))
    ws = wb.create_sheet("Series Descriptions")
    ws.append(_DESCRIPTION_COLUMNS)
    number = 0
    for sheet in _MACRO_SHEET_ORDER[:-1]:
        for country in _MACRO_COUNTRY_ORDER:
            number += 1
            ws.append([sheet, country, f"SAMPLE{number} Index", f"Sample series {number}",
                       f"Sample series {number}", "Quarterly" if sheet == "GDP YoY" else "Monthly",
                       "Synthetic", "Made-up values in the layout of the real export."])
    return _bytes(wb)


def _pmi_template(rng: np.random.Generator) -> bytes:
    months = pd.date_range("2006-01-01", "2026-10-01", freq="MS")
    n = len(months)
    wb = Workbook()
    wb.remove(wb.active)
    for sheet, columns in (("All PMIs", _MANUFACTURING_PMI_COLUMNS), ("All Services PMIs", _SERVICES_PMI_COLUMNS)):
        ws = wb.create_sheet(sheet)
        ws.append(columns)
        series = [np.round(np.clip(_walk(rng, n, 50, 1.5), 40, 60), 1) for _ in columns[1:]]
        for i, month in enumerate(months):
            ws.append([month.to_pydatetime(), *(float(s[i]) for s in series)])
            ws.cell(row=i + 2, column=1).number_format = "mmm-yy"
            for c in range(2, len(columns) + 1):
                ws.cell(row=i + 2, column=c).number_format = "0.0"
        ws.cell(row=n + 2, column=1,
                value="Source: synthetic format template (PMI levels; made-up values, not S&P Global data).")
    return _bytes(wb)


def template_workbook(slot_id: str) -> bytes:
    """An .xlsx in the real export's layout with made-up values, which parse_slot accepts."""
    _SLOT_BY_ID[slot_id]  # unknown slot_id -> KeyError
    rng = _rng(slot_id)
    return {"factset": _factset_template, "macro": _macro_template, "pmis": _pmi_template}[slot_id](rng)
