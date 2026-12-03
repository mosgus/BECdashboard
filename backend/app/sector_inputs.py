"""The workbooks the Sectors & Themes model is built from, read from bytes.

Pure: no database, no network, no filesystem. Bytes in, frames out.

Two layers, kept apart on purpose:
  - per-file parsing (`parse_pull`, `parse_archive`): one workbook (or the archive set) to its frames;
  - merging (`order_pulls`, `load_hist`, `load_members`): parsed files to the frames the model reads.
The split lets a later contract parse each upload once at upload time and merge from the stored parse.

Port of the readers in the scorecard project's `breadth/bbg_groups.py` and `breadth/bi_rotation.py`
(`_hist_tab`, `_members_tab`, `_bdh_tab`, `_trend_blocks`, `load_hist`, `load_members` and the REIT / currency
comprehensions in `trend_inputs` / `_fx`). Same rows, same order, same skipping rules. Where his code finds files
by searching folders and dates two archive snapshots by file mtime, this reads uploads: a pull is dated by its own
`Settings!B3`, and the archive's two "today" snapshots take the constant `ARCHIVE_DATE`.

His code ran on pandas 2, which ignores empty frames when a concat picks column dtypes; pandas 3 does not. So every
concat here drops empty parts first, and an all-empty result is a frame with the right columns and dtypes.
The model logic that consumes these frames is not ported here.
"""

import datetime as dt
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from typing import NamedTuple

import numpy as np
import pandas as pd

ARCHIVE_FILES: dict[str, str] = {  # archive key -> his filename (for messages and the later upload contract)
    "main": "Sector_Basket_Bloomberg_values.xlsx",
    "topup": "Sector_Basket_Topup_values.xlsx",
    "bi": "Sector_Basket_BI_values.xlsx",
    "adr_fx": "Sector_Basket_ADR_FX_values.xlsx",
    "value": "Sector_Value_Pull_values.xlsx",
}
ARCHIVE_DATE = pd.Timestamp("2026-11-11")  # his main and BI archive files' mtime: dates their "today" snapshots
BDH_TABS = ("Fwd PE (BDH)", "Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)", "FX")
VALUE_TABS = ("Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)")
TOTAL_RETURN_FIELD = "TOT_RETURN_INDEX_GROSS_DVDS"
TREND_ITEMS_PULL, TREND_ITEMS_ARCHIVE = 14, 12

# US ADRs / share classes with no estimates under their own ID -> listing whose estimates stand in for them
HOME = {"TSM UN Equity": "2330 TT Equity", "ASML UW Equity": "ASML NA Equity", "SAP UN Equity": "SAP GY Equity",
        "NICE UW Equity": "NICE IT Equity", "STM UN Equity": "STMPA FP Equity", "NOK UN Equity": "NOKIA FH Equity",
        "INFY UN Equity": "INFO IN Equity", "WIT UN Equity": "WPRO IN Equity", "SQM UN Equity": "SQM/B CI Equity",
        "BRK/B UN Equity": "BRK/A UN Equity"}
# old IDs of companies that re-domiciled during the sample -> their current ID (same estimate history)
ALIASES = {"9903115D UN Equity": "BLK UN Equity", "9983490D UN Equity": "TEL UN Equity",
           "9990213D UN Equity": "J UN Equity", "9991429D UN Equity": "APTV UN Equity"}
YEARS = range(2021, 2028)
DROP = {"GSPUARTI Index"}  # long/short pair basket, no members

_US_ID = {v: k for k, v in HOME.items()}  # home listing -> US ID
_PULL = "the weekly pull"


class SectorInputError(ValueError):
    """A workbook the Sectors & Themes model cannot read. str(exc) is for the person who uploaded it."""


@dataclass(frozen=True)
class ParsedPull:
    pulled: pd.Timestamp  # Settings!B3
    starts: pd.Timestamp | None  # Settings!B4, None when it is not a date (used later by the gap check)
    hist: pd.DataFrame  # every sheet titled "Hist ..." whose B1 is numeric, year = int(B1), in workbook order
    members: pd.DataFrame  # "Members today", dated `pulled`
    bdh: dict[str, pd.DataFrame]  # each BDH_TABS name present in the file -> its _bdh_tab frame
    total_return: pd.DataFrame  # "Total Return" read with field=TOTAL_RETURN_FIELD
    trend: list[tuple[pd.Timestamp, str, tuple]]  # "Trend today", TREND_ITEMS_PULL items, dated `pulled`


@dataclass(frozen=True)
class ParsedArchive:
    hist: pd.DataFrame  # concat, in this order: bi "Hist 2025" (year 2025); main "Hist {y}" for y in YEARS;
    #   topup "Hist {y}" for y in YEARS; adr_fx "Hist {y}" for y in YEARS
    members: pd.DataFrame  # main "Members SPX+Sectors" then "Members Baskets", "today" = ARCHIVE_DATE
    fwd_pe: pd.DataFrame  # main "Fwd PE (BDH)"
    total_return: pd.DataFrame  # bi "Total Return", field=TOTAL_RETURN_FIELD
    reit_ids: frozenset[str]  # bi "IDs" rows from row 2: column C where str(column D) starts "6010"
    trend: list[tuple[pd.Timestamp, str, tuple]] | pd.DataFrame  # bi sheets titled "Trend 20...", workbook order,
    #   TREND_ITEMS_ARCHIVE items, "today" = ARCHIVE_DATE; a SectorState's archive holds it as sector_rotation.trend_table columns
    currency: dict[str, str]  # adr_fx "Currency" rows from row 3: column C (ends "Equity") -> column D
    fx: pd.DataFrame  # adr_fx "FX"
    value: dict[str, pd.DataFrame]  # value-file VALUE_TABS present -> _bdh_tab frame


# ---------------------------------------------------------------- frames
def _empty_hist() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "eps": pd.Series(dtype="float64"),
                         "id": pd.Series(dtype="str"), "fpr": pd.Series(dtype="int64")})


def _empty_members() -> pd.DataFrame:
    return pd.DataFrame({"group": pd.Series(dtype="str"), "asof": pd.Series(dtype="datetime64[ns]"),
                         "id": pd.Series(dtype="str")})


def _concat(parts: Iterable[pd.DataFrame], empty) -> pd.DataFrame:
    """pd.concat without the empty parts (pandas 3 lets them change dtypes); `empty()` when nothing is left."""
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else empty()


def _members_frame(rows: list) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["group", "asof", "id"]) if rows else _empty_members()


# ---------------------------------------------------------------- his readers
def _is_id(v):
    return isinstance(v, str) and v.endswith(" Equity")


def _hist_tab(ws, year: int) -> pd.DataFrame:
    """Long (id, date, fpr, eps) from one Hist tab: each block has a DATES column then one column per ID."""
    rows = list(ws.iter_rows(min_row=3, values_only=True))
    if len(rows) < 3:
        return _empty_hist()
    ids, head, data = rows[0], rows[1], rows[2:]
    out, date_col = [], None
    for c in range(len(ids)):
        if head[c] == "DATES":
            date_col = c
        elif _is_id(ids[c]) and date_col is not None:
            s = [(r[date_col], r[c]) for r in data if isinstance(r[date_col], dt.datetime)
                 and isinstance(r[c], (int, float))]
            if s:
                out.append(pd.DataFrame(s, columns=["date", "eps"]).assign(id=ids[c], fpr=year))
    h = _concat(out, _empty_hist)
    return h.astype({"eps": "float64"})


def _members_tab(ws, today: pd.Timestamp) -> list:
    """(group, asof, id) from a Members tab: row 2 = group, row 3 = date or 'today', IDs from row 5."""
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    out = []
    for c in range(0, len(rows[0]), 3):
        g, d = rows[0][c], rows[1][c]
        if not g or g in DROP:
            continue
        asof = today if d == "today" else pd.Timestamp(d)
        out += [(g, asof, ALIASES.get(r[c], r[c])) for r in rows[3:] if _is_id(r[c])]
    return out


def _bdh_tab(ws, field: str | None = None) -> pd.DataFrame:
    """Date x ticker from a BDH tab laid out as 3-column blocks: row 2 = ticker (and field), data from row 3."""
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    out = {}
    for c in range(0, len(rows[0]), 3):
        if rows[0][c] and (field is None or rows[0][c + 1] == field):
            out[rows[0][c]] = pd.Series({r[c]: r[c + 1] for r in rows[1:] if isinstance(r[c], dt.datetime)
                                         and isinstance(r[c + 1], (int, float))}, dtype=float)
    df = pd.DataFrame(out)
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def _trend_blocks(ws, today: pd.Timestamp, n_items: int) -> list:
    """(date, id, items) from a Trend tab: 30-column blocks, row 2 = calculation date or 'today', data row 6+.
    `items` always has n_items entries (None past the end of a short sheet)."""
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    out = []
    for c in range(0, len(rows[0]), 30):
        d = rows[0][c]
        if not d:
            continue
        date = today if d == "today" else pd.Timestamp(d)
        for r in rows[4:]:
            if isinstance(r[c], str) and r[c].endswith("Equity"):
                items = tuple(r[c + 1:c + 1 + n_items])
                out.append((date, r[c], items + (None,) * (n_items - len(items))))
    return out


def _shared(rows: list) -> list:
    """The same (date, id, items) rows with equal IDs, texts and numbers held once. The reader makes a new object for
    every cell, and ~240k trend cells repeat a few ten thousand values: sharing them roughly halves the rows' size
    in memory and in the stored pickle (the rebuild unpickles them). The key includes the type: 1 == 1.0."""
    seen: dict = {}
    one = lambda v: seen.setdefault((type(v), v), v)
    return [(date, one(i), tuple(one(v) for v in items)) for date, i, items in rows]


def _reit_ids(ws) -> frozenset:
    return frozenset(r[2] for r in ws.iter_rows(min_row=2, values_only=True)
                     if isinstance(r[2], str) and str(r[3]).startswith("6010"))


def _currency(ws) -> dict:
    return {r[2]: r[3] for r in ws.iter_rows(min_row=3, values_only=True)
            if isinstance(r[2], str) and r[2].endswith("Equity")}


# ---------------------------------------------------------------- workbook plumbing
@contextmanager
def _workbook_of(content: bytes, label: str):
    from openpyxl import load_workbook  # parsing only: the weekly rebuild reads stored frames and never loads it (~12 MB)

    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError) as e:
        raise SectorInputError(f"Could not open {label}: it is not a readable .xlsx workbook.") from e
    try:
        yield wb
    finally:
        wb.close()


def _tab(wb, name: str, label: str):
    if name not in wb.sheetnames:
        raise SectorInputError(f"Tab '{name}' is missing from {label}.")
    return wb[name]


def _read(reader, ws, label: str, *args):
    """reader(ws, *args), with a layout problem reported as a SectorInputError naming the tab."""
    try:
        return reader(ws, *args)
    except (IndexError, TypeError, ValueError) as e:
        raise SectorInputError(f"Could not read the '{ws.title}' tab of {label}: {e}") from e


def _as_date(v) -> pd.Timestamp | None:
    """A date cell, or text holding one (the real pulls store Settings!B3 as '2026-11-18'); None otherwise."""
    if isinstance(v, dt.date):
        return pd.Timestamp(v)
    if isinstance(v, str) and any(ch.isdigit() for ch in v):  # not pandas' 'today' / 'now'
        try:
            return None if pd.isna(t := pd.Timestamp(v.strip())) else t
        except ValueError:
            return None
    return None


def _hist_sheets(wb, label: str) -> pd.DataFrame:
    """The pull's Hist tabs: every sheet titled "Hist ..." whose B1 holds the fiscal year."""
    parts = []
    for ws in wb.worksheets:
        year = ws["B1"].value if ws.title.startswith("Hist ") else None
        if isinstance(year, (int, float)):
            parts.append(_read(_hist_tab, ws, label, int(year)))
    return _concat(parts, _empty_hist)


# ---------------------------------------------------------------- per-file parsing
def parse_pull(content: bytes) -> ParsedPull:
    """One weekly refresh workbook (a values copy of `Sector_Theme_Update`). Tabs a pull may lack (the BDH
    tabs, `Hist ...`) are skipped; a pull without a date, members, total return or trend tab is refused."""
    with _workbook_of(content, _PULL) as wb:
        settings = _tab(wb, "Settings", _PULL)
        pulled = _as_date(settings["B3"].value)
        if pulled is None:
            raise SectorInputError("Settings!B3 of the weekly pull (the pull date) is not a date.")
        return ParsedPull(
            pulled=pulled,
            starts=_as_date(settings["B4"].value),
            hist=_hist_sheets(wb, _PULL),
            members=_members_frame(_read(_members_tab, _tab(wb, "Members today", _PULL), _PULL, pulled)),
            bdh={name: _read(_bdh_tab, wb[name], _PULL) for name in BDH_TABS if name in wb.sheetnames},
            total_return=_read(_bdh_tab, _tab(wb, "Total Return", _PULL), _PULL, TOTAL_RETURN_FIELD),
            trend=_shared(_read(_trend_blocks, _tab(wb, "Trend today", _PULL), _PULL, pulled, TREND_ITEMS_PULL)),
        )


def parse_archive(files: Mapping[str, bytes]) -> ParsedArchive:
    """The five one-time archive workbooks, by ARCHIVE_FILES key."""
    unknown = set(files) - set(ARCHIVE_FILES)
    if unknown:
        raise ValueError(f"Unknown archive file key(s): {sorted(unknown)}")
    for key, name in ARCHIVE_FILES.items():
        if key not in files:
            raise SectorInputError(f"The archive is missing {name}.")

    def read(wb, key, name, reader, *args):
        label = ARCHIVE_FILES[key]
        return _read(reader, _tab(wb, name, label), label, *args)

    hist, members, trend = [], [], []
    with _workbook_of(files["bi"], ARCHIVE_FILES["bi"]) as wb:
        hist.append(read(wb, "bi", "Hist 2025", _hist_tab, 2025))
        total_return = read(wb, "bi", "Total Return", _bdh_tab, TOTAL_RETURN_FIELD)
        reit_ids = read(wb, "bi", "IDs", _reit_ids)
        for ws in wb.worksheets:
            if ws.title.startswith("Trend 20"):
                trend += _read(_trend_blocks, ws, ARCHIVE_FILES["bi"], ARCHIVE_DATE, TREND_ITEMS_ARCHIVE)
    with _workbook_of(files["main"], ARCHIVE_FILES["main"]) as wb:
        hist += [read(wb, "main", f"Hist {y}", _hist_tab, y) for y in YEARS]
        for name in ("Members SPX+Sectors", "Members Baskets"):
            members += read(wb, "main", name, _members_tab, ARCHIVE_DATE)
        fwd_pe = read(wb, "main", "Fwd PE (BDH)", _bdh_tab)
    with _workbook_of(files["topup"], ARCHIVE_FILES["topup"]) as wb:
        hist += [read(wb, "topup", f"Hist {y}", _hist_tab, y) for y in YEARS]
    with _workbook_of(files["adr_fx"], ARCHIVE_FILES["adr_fx"]) as wb:
        hist += [read(wb, "adr_fx", f"Hist {y}", _hist_tab, y) for y in YEARS]
        currency = read(wb, "adr_fx", "Currency", _currency)
        fx = read(wb, "adr_fx", "FX", _bdh_tab)
    with _workbook_of(files["value"], ARCHIVE_FILES["value"]) as wb:
        value = {name: read(wb, "value", name, _bdh_tab) for name in VALUE_TABS if name in wb.sheetnames}
    stored = _concat(hist, _empty_hist)
    stored["fpr"] = stored["fpr"].astype(np.int16)  # fiscal years: a quarter of the stored size (load_hist returns int64)
    return ParsedArchive(hist=stored, members=_members_frame(members), fwd_pe=fwd_pe,
                         total_return=total_return, reit_ids=reit_ids, trend=_shared(trend), currency=currency,
                         fx=fx, value=value)


# ---------------------------------------------------------------- merging
def order_pulls(pulls: Iterable[ParsedPull]) -> list[ParsedPull]:
    """Newest `pulled` first (his update_files() order: his filenames carry the pull date)."""
    ordered = sorted(pulls, key=lambda p: p.pulled, reverse=True)
    for a, b in zip(ordered, ordered[1:]):
        if a.pulled == b.pulled:
            raise SectorInputError(f"Two pulls for {a.pulled:%d %b %Y}. Delete one.")
    return ordered


class _MergedHist(NamedTuple):
    """The merged Hist rows as indexes into the stored parts, not a copy of them: `keep` marks the rows of the
    concatenated parts (pulls newest first, then the archive) that survive de-duplication, `code` names each row's
    ID (after the home-listing rename) in `ids`."""
    parts: list[pd.DataFrame]
    ids: np.ndarray
    code: np.ndarray
    starts: np.ndarray
    ends: np.ndarray
    keep: np.ndarray

    def years(self) -> list:
        """The fiscal years present, ascending."""
        return np.unique(np.concatenate([np.unique(p["fpr"].to_numpy()) for p in self.parts])).tolist()

    def bounds(self) -> tuple[pd.Timestamp, pd.Timestamp]:
        """The first and last date among the kept rows."""
        dates = [p["date"].to_numpy()[self.keep[lo:hi]] for p, lo, hi in zip(self.parts, self.starts, self.ends)]
        dates = np.concatenate(dates)
        return pd.Timestamp(dates.min()), pd.Timestamp(dates.max())

    def year(self, year) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(date, eps, id code) of the kept rows of one fiscal year, in concatenated order."""
        rows = [(p["date"].to_numpy()[m], p["eps"].to_numpy()[m], self.code[lo:hi][m])
                for p, lo, hi in zip(self.parts, self.starts, self.ends)
                for m in [(p["fpr"].to_numpy() == year) & self.keep[lo:hi]]]
        return tuple(np.concatenate(column) for column in zip(*rows))


def merge_hist(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> _MergedHist | None:
    """load_hist's concat -> rename -> drop_duplicates, as indexes (None when there are no rows). The duplicate test
    runs on integer codes of the IDs, one fiscal year at a time and by sorting, so nothing the size of the frame is
    copied, hashed or kept: ~100 MB of full-width text copies."""
    parts = [p for p in [p.hist for p in order_pulls(pulls)] + [archive.hist] if len(p)]
    if not parts:
        return None
    ids, code = _renamed_id_codes(parts)
    ends = np.cumsum([len(p) for p in parts])
    starts = ends - [len(p) for p in parts]
    return _MergedHist(parts, ids, code, starts, ends, _first_of_each(parts, code, starts))


def load_hist(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """(date, eps, id, fpr), newest first so it wins on overlaps: the pulls, then the archive (whose own order puts
    the Hist 2025 re-pull ahead of the main pull). ADR home listings are renamed to their US IDs before the
    de-duplication on (id, fpr, date), which keeps the first row. The kept rows keep their positions in the
    concatenated order as their index, as drop_duplicates does."""
    merged = merge_hist(archive, pulls)
    if merged is None:
        return _empty_hist()
    parts, keep = merged.parts, merged.keep

    def kept(column: str) -> np.ndarray:
        return np.concatenate([p[column].to_numpy()[keep[lo:hi]] for p, lo, hi in zip(parts, merged.starts, merged.ends)])

    return pd.DataFrame({
        "date": kept("date"), "eps": kept("eps"), "fpr": kept("fpr").astype(np.int64),
        "id": pd.array(merged.ids[merged.code[keep]], dtype=parts[0]["id"].dtype),
    }, index=pd.Index(np.flatnonzero(keep)), copy=False)[["date", "eps", "id", "fpr"]]


def _run_codes(ids: pd.Series) -> tuple[np.ndarray, list]:
    """(one int32 code per row, the distinct IDs in order of first appearance). Codes each run of equal neighbours
    once: the stored frames hold one block per ID, so ~800k rows are ~9k runs and nothing is hashed per row."""
    a = ids.to_numpy(dtype=object)
    starts = np.flatnonzero(np.concatenate(([True], a[1:] != a[:-1])))
    names = a[starts]
    distinct = list(dict.fromkeys(names))
    lookup = {n: i for i, n in enumerate(distinct)}
    run_code = np.fromiter((lookup[n] for n in names), dtype=np.int32, count=len(names))
    return np.repeat(run_code, np.diff(np.append(starts, len(a)))), distinct


def _renamed_id_codes(parts: list[pd.DataFrame]) -> tuple[np.ndarray, np.ndarray]:
    """(distinct IDs after the home-listing rename, one int32 code per row of the concatenated parts)."""
    per_part = []
    for p in parts:
        codes, distinct = _run_codes(p["id"])
        per_part.append((codes, [_US_ID.get(u, u) for u in distinct]))
    ids = pd.Index(list(dict.fromkeys(n for _, names in per_part for n in names)))
    out = np.concatenate([ids.get_indexer(names)[codes] for codes, names in per_part])
    return ids.to_numpy(dtype=object), out.astype(np.int32)


def _first_of_each(parts: list[pd.DataFrame], id_code: np.ndarray, starts: np.ndarray) -> np.ndarray:
    """For the concatenated parts, True where the row is the first with its (id, fpr, date). The rows of one fiscal
    year are tested together (fpr is part of the key, so the years are independent) by a sort rather than a hash:
    lexsort is stable, so the first of each run of equal keys is the earliest row."""
    keep = np.ones(starts[-1] + len(parts[-1]), dtype=bool)
    fprs = [p["fpr"].to_numpy() for p in parts]
    for year in np.unique(np.concatenate([np.unique(f) for f in fprs])):
        at = [np.flatnonzero(f == year) for f in fprs]
        rows = np.concatenate([lo + a for lo, a in zip(starts, at)])
        date = np.concatenate([p["date"].to_numpy()[a] for p, a in zip(parts, at)])
        order = np.lexsort((id_code[rows], date))
        d, c = date[order], id_code[rows][order]
        keep[rows[order[1:][(d[1:] == d[:-1]) & (c[1:] == c[:-1])]]] = False
    return keep


def load_members(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """(group, asof, id): the archive's snapshots, then one per pull (newest first), de-duplicated."""
    return _concat([archive.members] + [p.members for p in order_pulls(pulls)], _empty_members).drop_duplicates()
