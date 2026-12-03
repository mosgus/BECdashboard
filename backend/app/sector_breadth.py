"""Weekly earnings revision breadth for sectors and themes.

Memory: the model's long frames (460k revision rows, 330k membership rows, 660k merged rows) were most of the
rebuild's peak, and they were mostly text. Here every `id` and `group` that is looked up, joined or grouped is an integer
code into a SORTED list of the strings, so each sort and groupby orders exactly as it would on the strings, and the codes
become text again before anything leaves a public function. The revisions are held as dense (cy, date, id) tables, so his
'merge on (date, id)' is an index lookup, and his groupby on (group, date, cy) runs on one integer key per cell
(see `_by_cell`). Every public function keeps its name, arguments and result; the `_of` and `merged_` variants take the
weekly frames the two models share, so the rebuild computes them once.
"""
import numpy as np
import pandas as pd

from app.sector_inputs import _MergedHist, _run_codes

UNCH_TOL = 0.001
SHORT, LONG = 4, 13            # weeks
NAMES: dict[str, str] = {"SPX Index": "S&P 500", "S5INFT Index": "Information Technology", "S5FINL Index": "Financials",
         "S5HLTH Index": "Health Care", "S5COND Index": "Consumer Discretionary",
         "S5TELS Index": "Communication Services", "S5INDU Index": "Industrials",
         "S5CONS Index": "Consumer Staples", "S5ENRS Index": "Energy", "S5UTIL Index": "Utilities",
         "S5MATR Index": "Materials", "S5RLST Index": "Real Estate",
         "GSTMTSFT Index": "GS Software", "GSTMTDAT Index": "GS AI Data Centers",
         "GSXUROBO Index": "GS Robotics/Automation", "GSENEPOW Index": "GS Power Up America",
         "GSXUDFNS Index": "GS Defense", "GSXULOCN Index": "GS Low Income Consumer",
         "GSCBSMHX Index": "GS AI Semis", "GSXURNEW Index": "GS Renewables", "GSTMTAIR Index": "GS AI At Risk",
         "GSTMTAIS Index": "GS AI Software"}


# ---------------------------------------------------------------- integer codes
def _sorted_codes(ids: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """(code per row, the distinct strings in sorted order): code i is the i-th smallest string."""
    codes, distinct = _run_codes(ids)
    order = sorted(range(len(distinct)), key=distinct.__getitem__)
    rank = np.empty(len(distinct), dtype=np.int32)
    rank[order] = np.arange(len(distinct), dtype=np.int32)
    return rank[codes], np.array([distinct[i] for i in order], dtype=object)


def _id_universe(eps: dict) -> pd.Index:
    """Every ID with an estimate, sorted: an ID's code is its position here."""
    return pd.Index(sorted(set().union(*(w.columns for w in eps.values()))))


def _coded_members(mem: pd.DataFrame, ids: pd.Index, groups: pd.Index) -> pd.DataFrame:
    """The membership snapshots with `group` and `id` as codes (-1: an ID with no estimate, which joins to nothing)."""
    return pd.DataFrame({"group": groups.get_indexer(mem["group"]).astype(np.int16), "asof": mem["asof"].to_numpy(),
                         "id": ids.get_indexer(mem["id"]).astype(np.int32)})


def _membership_codes(mem: pd.DataFrame, dates: pd.DatetimeIndex, date_pos: np.ndarray) -> pd.DataFrame:
    """membership_on on coded members: (group, date_pos, id), `date_pos` being each date's place in the weekly grid."""
    snaps = np.sort(mem["asof"].unique())
    pos = np.searchsorted(snaps, dates.values, side="right") - 1
    use = pd.DataFrame({"date_pos": date_pos.astype(np.int32), "asof": snaps[np.clip(pos, 0, None)]})
    return use.merge(mem, on="asof")[["group", "date_pos", "id"]]


def _by_cell(pit: pd.DataFrame, table: np.ndarray, n_dates: int, stat) -> tuple:
    """`stat(key, chg)` for each (group, date_pos, cy) cell, with the cells in sorted order.

    His pit.merge(revisions, on=(date, id)) then groupby([group, date, cy]), one CY panel at a time (a cy is a group
    key, so the panels are independent): each membership row looks up its (date, id) revision in the panel's dense
    table, and the rows that have one are keyed by one integer per (group, date_pos). `stat` takes those keys and the
    revisions and returns (cells, *columns): `_cells`-style, one value per distinct key, in key order. An ID of -1 has
    no estimate, so it matches nothing."""
    known = pit["id"].to_numpy() >= 0
    columns = []
    for k in range(table.shape[0]):
        found = table[k][pit["date_pos"].to_numpy(), np.where(known, pit["id"].to_numpy(), 0)]
        found[~known] = np.nan
        row = np.flatnonzero(~np.isnan(found))
        key = pit["group"].to_numpy()[row].astype(np.int64) * n_dates + pit["date_pos"].to_numpy()[row]
        cells, *values = stat(key, found[row])
        columns.append([cells * table.shape[0] + k] + values)     # the cell's key, with the cy appended
    order = np.argsort(np.concatenate([c[0] for c in columns]))
    return tuple(np.concatenate([c[i] for c in columns])[order] for i in range(len(columns[0])))


def _counts(key: np.ndarray, chg: np.ndarray):
    """(cells, n, up, down): the revisions, and those up and down by more than the tolerance, per cell."""
    cells, n = _cells(key)
    up = np.bincount(key[chg > UNCH_TOL], minlength=len(n))
    down = np.bincount(key[chg < -UNCH_TOL], minlength=len(n))
    return cells, n[cells], up[cells], down[cells]


def _cells(key: np.ndarray, values: np.ndarray | None = None):
    """Counts (and the 25th percentile and median of `values`) per distinct integer key, for the distinct keys in
    sorted order: the groupby on a composite key, without hashing a row at a time. The grouper is a categorical of the
    key's rank, so pandas groups on the codes directly; the quantile and median are pandas' own."""
    counts = np.bincount(key)
    cells = np.flatnonzero(counts)
    if values is None:
        return cells, counts
    rank = pd.Categorical.from_codes(np.searchsorted(cells, key), categories=np.arange(len(cells)))
    g = pd.Series(values).groupby(rank, observed=True)
    return cells, counts[cells], g.quantile(0.25).to_numpy(), g.median().to_numpy()


def _cell_index(cells: np.ndarray, n_dates: int, n_cy: int = 2) -> pd.MultiIndex:
    """(group, date_pos, cy) of each cell key made by `_by_cell`, as the codes' own dtypes."""
    cy, rest = cells % n_cy + 1, cells // n_cy
    return pd.MultiIndex.from_arrays([(rest // n_dates).astype(np.int16), (rest % n_dates).astype(np.int32),
                                      cy.astype(np.int8)], names=["group", "date_pos", "cy"])


# ---------------------------------------------------------------- weekly estimates
def _weekly(first: pd.Timestamp, last: pd.Timestamp, years: list, rows, ids: np.ndarray) -> dict:
    """The weekly frames from `rows(year) -> (date, eps, id code)`, the codes pointing into the sorted `ids`."""
    grid = pd.date_range(first, last, freq="W-FRI").union([last])
    out = {}
    for y in years:
        date, eps, code = rows(y)
        known = ~np.isnan(eps)
        dates, at_date = np.unique(date[known], return_inverse=True)
        present, at_id = np.unique(code[known], return_inverse=True)
        # one value per (date, ID): the last when a pair repeats, as a pivot_table's "last" does. Chosen here rather
        # than left to the order of a repeated-index assignment, which NumPy does not promise.
        cell = at_date * len(present) + at_id
        last = len(cell) - 1 - np.unique(cell[::-1], return_index=True)[1]
        table = np.full((len(dates), len(present)), np.nan)
        table[at_date[last], at_id[last]] = eps[known][last]
        w = pd.DataFrame(table, index=pd.DatetimeIndex(dates), columns=pd.Index(ids[present], name="id"))
        out[y] = w.reindex(w.index.union(grid)).ffill(limit=1).reindex(grid)
    return out


def weekly_eps(h: pd.DataFrame) -> dict:
    """fpr -> wide frame (Friday weeks x id). Tabs start on different weekdays, so each series is put on
    one Friday grid (last value up to that Friday), ending on the latest data date.

    Each year's frame is filled by position instead of a pivot_table (the same table: one value per date and ID, the
    last one when a pair repeats), which skips the long intermediate groupby."""
    code, ids = _sorted_codes(h["id"])
    date, eps, fpr = h["date"].to_numpy(), h["eps"].to_numpy(), h["fpr"].to_numpy()

    def rows(y):
        at = np.flatnonzero(fpr == y)
        return date[at], eps[at], code[at]

    return _weekly(pd.Timestamp(h["date"].min()), pd.Timestamp(h["date"].max()), np.unique(fpr).tolist(), rows, ids)


def merged_weekly_eps(merged: _MergedHist) -> dict:
    """weekly_eps(load_hist(...)) straight from the merged rows, so the merged frame itself (~25 MB) is never built."""
    order = sorted(range(len(merged.ids)), key=merged.ids.__getitem__)
    rank = np.empty(len(order), dtype=np.int32)
    rank[order] = np.arange(len(order), dtype=np.int32)

    def rows(y):
        date, eps, code = merged.year(y)
        return date, eps, rank[code]

    first, last = merged.bounds()
    return _weekly(first, last, merged.years(), rows, merged.ids[order])


def cy1_year(d: pd.Timestamp) -> int:
    return d.year if (d.month, d.day) >= (3, 15) else d.year - 1


def cy1_weight(dates) -> pd.Series:
    d = pd.to_datetime(pd.Series(dates))
    end = pd.to_datetime(d.map(lambda x: f"{cy1_year(x)}-12-31"))
    return ((end - d).dt.days / 365).clip(0, 1).set_axis(pd.Series(dates).index)


def _revision_table(eps: dict, weeks: int, ids: pd.Index, n_dates: int) -> np.ndarray:
    """% change in the CY1 / CY2 estimate over `weeks`, same fiscal year, as a dense (cy, date, id) table: NaN where
    there is no revision. His long (date, id, chg, cy) rows are this table's non-NaN cells (pandas 3 keeps the NaN in
    stack, pandas 2 dropped it), for the dates where the year is CY1 or CY2. A date, an ID and a cy name at most one
    revision (and so one year), so the table holds every row, and 'merge on (date, id)' becomes an index lookup.
    The calendar-year offset is worked out once per date, not once per row."""
    table = np.full((2, n_dates, len(ids)), np.nan)
    for y, w in eps.items():
        chg = (w - w.shift(weeks)) / w.shift(weeks).abs().clip(lower=0.01)
        cy = y - np.array([cy1_year(d) for d in chg.index]) + 1     # fpr - CY1 year + 1 -> 1 or 2
        cols = ids.get_indexer(chg.columns)
        for k in (1, 2):
            rows = np.flatnonzero(cy == k)
            table[k - 1][np.ix_(rows, cols)] = chg.to_numpy()[rows]
    return table


def revisions(eps: dict, weeks: int) -> pd.DataFrame:
    """Long (date, id, chg, cy): % change in the CY1 / CY2 estimate over `weeks`, same fiscal year."""
    ids, grid = _id_universe(eps), next(iter(eps.values())).index
    table = _revision_table(eps, weeks, ids, len(grid))
    k, date, col = np.nonzero(~np.isnan(table))
    fpr = np.array([cy1_year(d) for d in grid])[date] + k          # the year this revision belongs to
    order = np.lexsort((col, date, fpr))                            # his order: year, then date, then ID
    k, date, col = k[order], date[order], col[order]
    return pd.DataFrame({"date": grid.take(date), "id": ids.take(col), "chg": table[k, date, col],
                         "cy": (k + 1).astype("int64")})


def membership_on(mem: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """(group, date, id) using the latest snapshot on or before each date (the first one for earlier dates)."""
    ids, groups = pd.Index(sorted(mem["id"].unique())), pd.Index(sorted(mem["group"].unique()))
    pit = _membership_codes(_coded_members(mem, ids, groups), dates, np.arange(len(dates)))
    return pd.DataFrame({"group": groups.take(pit["group"]), "date": dates.take(pit["date_pos"]),
                         "id": ids.take(pit["id"])})


def group_metrics(hist: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    return group_metrics_of(weekly_eps(hist), members)


def group_metrics_of(eps: dict, members: pd.DataFrame) -> pd.DataFrame:
    """group_metrics from the weekly frames, which the rotation model shares (so they are built once)."""
    grid = next(iter(eps.values())).index
    n_dates = len(grid)
    ids, groups = _id_universe(eps), pd.Index(sorted(members["group"].unique()))
    short, long_ = _revision_table(eps, SHORT, ids, n_dates), _revision_table(eps, LONG, ids, n_dates)
    date_pos = np.flatnonzero((~np.isnan(short)).any(axis=(0, 2)))     # the dates that have a revision
    dates = grid.take(date_pos)
    pit = _membership_codes(_coded_members(members, ids, groups), dates, date_pos)

    cells, n, up, down = _by_cell(pit, short, n_dates, _counts)
    del short
    b = pd.DataFrame({"n": n, "up": up, "down": down}, index=_cell_index(cells, n_dates))
    b["net"] = (b["up"] - b["down"]) / b["n"]

    cells, _, p25, median = _by_cell(pit, long_, n_dates, _cells)
    del pit, long_
    b = b.join(pd.DataFrame({"p25": p25, "median": median}, index=_cell_index(cells, n_dates)), how="outer")
    w = b.unstack("cy")
    w.columns = [f"{k}_CY{c}" for k, c in w.columns]
    w = w.reset_index()
    w["group"] = groups.take(w["group"].to_numpy())           # back from codes to text
    w.insert(1, "date", grid.take(w.pop("date_pos").to_numpy()))
    w1 = cy1_weight(w["date"])
    for k in ("net", "p25", "median"):
        a, b2 = w[f"{k}_CY1"], w[f"{k}_CY2"]
        w[k] = (w1 * a + (1 - w1) * b2).fillna(a.where(b2.isna())).fillna(b2.where(a.isna()))
    w.insert(1, "name", w["group"].map(NAMES))
    return w
