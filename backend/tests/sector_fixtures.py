"""Small synthetic Sectors & Themes workbooks, as bytes, in the real tab layouts.

The real Bloomberg files are licensed and never committed. Everything here is literal values written into
openpyxl workbooks, so a test can state the frame it expects literally. Rows are 1-based lists of cells
(None = empty); `grid` places cells by (row, column) when a tab's layout is easier to read that way.
"""

from datetime import datetime
from io import BytesIO

from openpyxl import Workbook

from app.sector_inputs import ARCHIVE_FILES, TOTAL_RETURN_FIELD, VALUE_TABS, YEARS


def workbook(sheets: dict[str, list[list]]) -> bytes:
    """One sheet per name, rows written cell by cell (None cells are left empty, as in a real export)."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for i, row in enumerate(rows, start=1):
            for j, value in enumerate(row, start=1):
                if value is not None:
                    ws.cell(row=i, column=j, value=value)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def grid(cells: dict[tuple[int, int], object]) -> list[list]:
    """{(row, col): value} (row 1-based, col 0-based) -> rows."""
    rows = [[] for _ in range(max(r for r, _ in cells))]
    for (r, c), value in cells.items():
        row = rows[r - 1]
        row.extend([None] * (c + 1 - len(row)))
        row[c] = value
    return rows


def hist_rows(body: list[list], year=None) -> list[list]:
    """A Hist tab: B1 = the fiscal year (pulls), row 2 blank, then row 3 = IDs, row 4 = headers, data from row 5."""
    return [[None, year], [], *body]


def members_rows(blocks: list[tuple]) -> list[list]:
    """A Members tab, one 3-column block per (group, date or 'today', [ids]): row 2 = group, row 3 = date,
    row 4 = headers, IDs from row 5 (column 2 of each block holds a name, which is never read)."""
    cells = {(1, 0): "Members"}
    for i, (group, date, ids) in enumerate(blocks):
        c = 3 * i
        cells |= {(2, c): group, (3, c): date, (4, c): "ID", (4, c + 1): "Name"}
        for k, member in enumerate(ids):
            cells |= {(5 + k, c): member, (5 + k, c + 1): f"name of {member}"}
    return grid(cells)


def bdh_rows(blocks: list[tuple]) -> list[list]:
    """A BDH tab, one 3-column block per (ticker, field, [(date, value), ...]): row 2 = ticker and field,
    data from row 3."""
    cells = {(1, 0): "BDH"}
    for i, (ticker, field, points) in enumerate(blocks):
        c = 3 * i
        cells |= {(2, c): ticker, (2, c + 1): field}
        for k, (date, value) in enumerate(points):
            cells |= {(3 + k, c): date, (3 + k, c + 1): value}
    return grid(cells)


def trend_rows(blocks: list[tuple]) -> list[list]:
    """A Trend tab, one 30-column block per (date or 'today', [(id, [items...]), ...]): row 2 = date,
    rows 3-5 = headers, companies from row 6 with their items in the columns right of the ID."""
    cells = {(1, 0): "Trend"}
    for i, (date, companies) in enumerate(blocks):
        c = 30 * i
        cells |= {(2, c): date, (3, c): "header", (4, c): "header", (5, c): "header"}
        for k, (company, items) in enumerate(companies):
            cells[(6 + k, c)] = company
            cells |= {(6 + k, c + 1 + j): item for j, item in enumerate(items)}
    return grid(cells)


def pull(b3=datetime(2026, 11, 18), b4=datetime(2026, 7, 21), sheets: dict[str, list[list]] | None = None,
         settings: bool = True) -> bytes:
    """A weekly refresh workbook. It always has the three tabs a pull cannot do without (Members today, Total
    Return, Trend today), empty unless `sheets` replaces them; `sheets` adds any other tab (Hist Y, BDH tabs...)."""
    body = {
        "Members today": members_rows([("SPX Index", "today", [])]),
        "Total Return": bdh_rows([("SPX Index", TOTAL_RETURN_FIELD, [])]),
        "Trend today": trend_rows([("today", [])]),
    } | (sheets or {})
    settings_tab = {"Settings": [["Settings"], [], ["Today", b3], ["Starts", b4]]} if settings else {}
    return workbook(settings_tab | body)


def archive(files: dict[str, dict[str, list[list]]] | None = None) -> dict[str, bytes]:
    """The five archive workbooks with every tab the parser reads, empty. `files` maps an archive key to
    {tab: rows} that replace or add tabs; a tab mapped to None is left out."""
    empty_hist = {f"Hist {y}": hist_rows([]) for y in YEARS}
    defaults = {
        "main": empty_hist | {
            "Members SPX+Sectors": members_rows([("SPX Index", "today", [])]),
            "Members Baskets": members_rows([("GSTMTSFT Index", "today", [])]),
            "Fwd PE (BDH)": bdh_rows([("SPX Index", "BEST_PE_RATIO", [])]),
        },
        "topup": empty_hist,
        "bi": {
            "Hist 2025": hist_rows([]),
            "Total Return": bdh_rows([("SPX Index", TOTAL_RETURN_FIELD, [])]),
            "IDs": [["Name", "Sector", "ID", "Industry group"]],
        },
        "adr_fx": empty_hist | {
            "Currency": [["Name", "Sector", "ID", "Currency"], []],
            "FX": bdh_rows([("USDEUR Curncy", "PX_LAST", [])]),
        },
        "value": {name: bdh_rows([("SPX Index", "PX_LAST", [])]) for name in VALUE_TABS},
    }
    out = {}
    for key in ARCHIVE_FILES:
        tabs = defaults[key] | (files or {}).get(key, {})
        out[key] = workbook({name: rows for name, rows in tabs.items() if rows is not None})
    return out
