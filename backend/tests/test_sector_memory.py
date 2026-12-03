"""The memory-frugal internals of the Sectors & Themes rebuild (contract 0230), each held to the plain pandas version it replaced.

The existing sector tests pin the public behaviour; these pin the helpers underneath, which the model only reaches
through the real files: the merged Hist rows, the weekly frames built by position, and the lookups and integer-keyed
groupings that stand in for merges and groupbys.
"""

import numpy as np
import pandas as pd

from app.sector_breadth import (
    UNCH_TOL,
    _by_cell,
    _cell_index,
    _cells,
    _counts,
    _revision_table,
    merged_weekly_eps,
    revisions,
    weekly_eps,
)
from app.sector_inputs import (
    HOME,
    ParsedArchive,
    ParsedPull,
    _run_codes,
    _shared,
    load_hist,
    merge_hist,
    order_pulls,
    parse_archive,
)
from tests.sector_fixtures import archive as archive_files
from tests.sector_fixtures import hist_rows

T = pd.Timestamp


def hist(rows: list[tuple]) -> pd.DataFrame:
    """(date, eps, id, fpr) rows as a stored Hist frame."""
    return pd.DataFrame({"date": pd.to_datetime([r[0] for r in rows]), "eps": [float(r[1]) for r in rows],
                         "id": pd.Series([r[2] for r in rows], dtype="str"), "fpr": [r[3] for r in rows]})


def pull(pulled: str, frame: pd.DataFrame) -> ParsedPull:
    return ParsedPull(pulled=T(pulled), starts=None, hist=frame, members=pd.DataFrame(), bdh={},
                      total_return=pd.DataFrame(), trend=[])


def archive(frame: pd.DataFrame) -> ParsedArchive:
    return ParsedArchive(hist=frame, members=pd.DataFrame(), fwd_pe=pd.DataFrame(), total_return=pd.DataFrame(),
                         reit_ids=frozenset(), trend=[], currency={}, fx=pd.DataFrame(), value={})


def plain_load_hist(arch: ParsedArchive, pulls: list[ParsedPull]) -> pd.DataFrame:
    """load_hist as it was written first: concat, rename home listings, drop_duplicates."""
    h = pd.concat([p.hist for p in order_pulls(pulls)] + [arch.hist], ignore_index=True)
    h["id"] = h["id"].replace({v: k for k, v in HOME.items()})
    h["date"] = pd.to_datetime(h["date"])
    return h.drop_duplicates(["id", "fpr", "date"])


# ------------------------------------------------------------------ merged Hist rows
NEWER = hist([
    (T("2026-11-06"), 1.0, "AAA UN Equity", 2026),
    (T("2026-11-13"), 1.5, "AAA UN Equity", 2026),
    (T("2026-11-06"), 6.0, "TSM UN Equity", 2026),      # the US ID of 2330 TT, newer than the archive's row
    (T("2026-11-06"), 7.0, "BBB UN Equity", 2027),
    (T("2026-11-06"), 7.5, "BBB UN Equity", 2027),      # a repeat inside one part: the first stays
])
OLDER = hist([
    (T("2026-11-06"), 2.0, "AAA UN Equity", 2026),      # loses to NEWER
    (T("2026-11-13"), 2.5, "BBB UN Equity", 2026),
    (T("2026-11-06"), 8.0, "BBB UN Equity", 2027),      # loses to NEWER
])
ARCHIVE = hist([
    (T("2026-11-06"), 3.0, "AAA UN Equity", 2026),      # loses
    (T("2026-11-06"), 5.0, "2330 TT Equity", 2026),     # renamed to TSM UN Equity, then loses to NEWER
    (T("2026-11-13"), 9.0, "2330 TT Equity", 2026),     # renamed, kept
    (T("2025-01-03"), 4.0, "CCC UN Equity", 2025),
    (T("2025-01-03"), 4.5, "AAA UN Equity", 2025),
    (T("2025-01-10"), 4.6, "CCC UN Equity", 2025),
])


def test_load_hist_is_the_concat_rename_drop_duplicates_it_replaces():
    pulls = [pull("2026-11-18", OLDER), pull("2026-11-30", NEWER)]          # given oldest first
    got = load_hist(archive(ARCHIVE), pulls)
    expected = plain_load_hist(archive(ARCHIVE), pulls)
    pd.testing.assert_frame_equal(got, expected, check_exact=True)           # values, dtypes and the gappy index
    assert len(got) < len(NEWER) + len(OLDER) + len(ARCHIVE)                  # duplicates really were dropped
    assert got["fpr"].dtype == "int64" and list(got.columns) == ["date", "eps", "id", "fpr"]


def test_load_hist_with_ids_that_never_repeat_next_to_each_other():
    scrambled = hist([(T("2026-11-06"), float(i), f"{'ABAC'[i % 4]}{i % 3} UN Equity", 2026) for i in range(30)])
    pd.testing.assert_frame_equal(load_hist(archive(scrambled), []), plain_load_hist(archive(scrambled), []),
                                  check_exact=True)


def test_load_hist_takes_a_narrow_stored_year_and_returns_int64():
    stored = ARCHIVE.astype({"fpr": "int16"})
    got = load_hist(archive(stored), [pull("2026-11-30", NEWER)])
    pd.testing.assert_frame_equal(got, plain_load_hist(archive(ARCHIVE), [pull("2026-11-30", NEWER)]), check_exact=True)
    assert got["fpr"].dtype == "int64"


def test_nothing_to_merge():
    assert merge_hist(archive(hist([])), []) is None
    assert load_hist(archive(hist([])), []).empty


def test_run_codes_number_distinct_ids_by_first_appearance():
    codes, distinct = _run_codes(pd.Series(["B", "B", "A", "B", "B", "C"], dtype="str"))
    assert codes.tolist() == [0, 0, 1, 0, 0, 2] and distinct == ["B", "A", "C"]


# ------------------------------------------------------------------ weekly frames by position
def pivot_weekly_eps(h: pd.DataFrame) -> dict:
    """weekly_eps as it was written first (a pivot_table per fiscal year)."""
    last = pd.Timestamp(h["date"].max())
    grid = pd.date_range(h["date"].min(), last, freq="W-FRI").union([last])
    out = {}
    for y, g in h.groupby("fpr"):
        w = g.pivot_table(index="date", columns="id", values="eps", aggfunc="last").sort_index()
        out[y] = w.reindex(w.index.union(grid)).ffill(limit=1).reindex(grid)
    return out


WEEKLY = hist([
    (T("2026-01-01"), 1.0, "AAA UN Equity", 2026),      # a Thursday: it lands on the Friday after
    (T("2026-01-08"), 2.0, "AAA UN Equity", 2026),
    (T("2026-01-08"), 2.5, "AAA UN Equity", 2026),      # the same date again: the last value wins
    (T("2026-01-23"), 3.0, "AAA UN Equity", 2026),      # two weeks missing: only one is filled forward
    (T("2026-01-02"), 10.0, "ZZZ UN Equity", 2026),
    (T("2026-01-09"), 11.0, "ZZZ UN Equity", 2026),
    (T("2026-01-16"), 12.0, "ZZZ UN Equity", 2026),
    (T("2026-01-02"), 20.0, "ZZZ UN Equity", 2027),
    (T("2026-01-30"), 21.0, "MMM UN Equity", 2027),
])


def test_weekly_eps_by_position_equals_a_pivot_table():
    got, expected = weekly_eps(WEEKLY), pivot_weekly_eps(WEEKLY)
    assert list(got) == list(expected) == [2026, 2027]
    assert all(type(a) is type(b) for a, b in zip(got, expected))
    for year in expected:
        pd.testing.assert_frame_equal(got[year], expected[year], check_exact=True, check_freq=True)
        assert got[year].columns.name == "id" and got[year].columns.dtype == expected[year].columns.dtype


def test_weekly_eps_from_the_merged_rows_equals_the_merged_frame():
    pulls = [pull("2026-11-18", OLDER), pull("2026-11-30", NEWER)]
    merged, frame = merge_hist(archive(ARCHIVE), pulls), load_hist(archive(ARCHIVE), pulls)
    got, expected = merged_weekly_eps(merged), weekly_eps(frame)
    assert list(got) == list(expected) == [2025, 2026, 2027]
    for year in expected:
        pd.testing.assert_frame_equal(got[year], expected[year], check_exact=True, check_freq=True)


def test_revisions_are_the_stacked_rows_in_year_date_id_order():
    eps = weekly_eps(WEEKLY)
    got = revisions(eps, 1)
    rows = []
    for y, w in eps.items():                                            # his version: stack, drop NaN, keep CY1 / CY2
        chg = (w - w.shift(1)) / w.shift(1).abs().clip(lower=0.01)
        s = chg.stack().dropna().rename("chg").reset_index().rename(columns={"level_0": "date"})
        s["cy"] = s["date"].map(lambda d: d.year if (d.month, d.day) >= (3, 15) else d.year - 1).rsub(y).add(1)
        rows.append(s[s["cy"].isin([1, 2])])
    expected = pd.concat(rows, ignore_index=True)
    pd.testing.assert_frame_equal(got, expected, check_exact=True)
    assert len(got) > 0


# ------------------------------------------------------------------ integer-keyed cells
def test_cells_equal_a_groupby_on_the_key():
    rng = np.random.default_rng(7)
    key = rng.choice([3, 4, 9, 10, 40, 41, 77], size=400).astype(np.int64)
    values = np.round(rng.normal(size=400), 3)
    cells, n, p25, median = _cells(key, values)
    g = pd.Series(values).groupby(key)
    assert cells.tolist() == [3, 4, 9, 10, 40, 41, 77]
    assert n.tolist() == g.size().tolist()
    assert p25.tolist() == g.quantile(0.25).tolist() and median.tolist() == g.median().tolist()   # pandas' own numbers


def test_by_cell_equals_the_merge_and_groupby_it_replaces():
    rng = np.random.default_rng(11)
    n_dates, n_ids, n_groups = 6, 9, 4
    table = np.where(rng.random((2, n_dates, n_ids)) < 0.3, np.nan, np.round(rng.normal(scale=0.05, size=(2, n_dates, n_ids)), 4))
    pit = pd.DataFrame({"group": rng.integers(0, n_groups, 120).astype(np.int16),
                        "date_pos": rng.integers(0, n_dates, 120).astype(np.int32),
                        "id": rng.integers(-1, n_ids, 120).astype(np.int32)})            # -1: an ID with no estimate
    long = pd.DataFrame([(d, i, table[k, d, i], k + 1) for k, d, i in zip(*np.nonzero(~np.isnan(table)))],
                        columns=["date_pos", "id", "chg", "cy"])
    s = pit.merge(long, on=["date_pos", "id"])
    s = s.assign(up=s["chg"] > UNCH_TOL, down=s["chg"] < -UNCH_TOL)
    by = s.groupby(["group", "date_pos", "cy"])
    counts = by.agg(n=("chg", "size"), up=("up", "sum"), down=("down", "sum"))
    quantiles = pd.DataFrame({"p25": by["chg"].quantile(0.25), "median": by["chg"].median()})

    cells, n, up, down = _by_cell(pit, table, n_dates, _counts)
    got = pd.DataFrame({"n": n, "up": up, "down": down}, index=_cell_index(cells, n_dates))
    pd.testing.assert_frame_equal(got, counts, check_exact=True, check_index_type=False)
    cells, _, p25, median = _by_cell(pit, table, n_dates, _cells)
    got = pd.DataFrame({"p25": p25, "median": median}, index=_cell_index(cells, n_dates))
    pd.testing.assert_frame_equal(got, quantiles, check_exact=True, check_index_type=False)


def test_revision_table_holds_one_revision_per_cy_date_and_id():
    eps = weekly_eps(WEEKLY)
    ids = pd.Index(sorted({c for w in eps.values() for c in w.columns}))
    grid = next(iter(eps.values())).index
    table = _revision_table(eps, 1, ids, len(grid))
    assert table.shape == (2, len(grid), len(ids))
    long = revisions(eps, 1)
    k, d, i = np.nonzero(~np.isnan(table))
    assert len(k) == len(long)                                        # the table's cells are exactly his rows
    assert sorted(zip((k + 1).tolist(), grid.take(d), ids.take(i))) == sorted(zip(long["cy"], long["date"], long["id"]))


# ------------------------------------------------------------------ what is stored
def test_shared_trend_cells_keep_their_values_and_types():
    big, other = 10_001, 10_001.0
    rows = [(T("2026-01-02"), "AAPL UW Equity", ("GAAP", big, other, None, 1, True, "GAAP")),
            (T("2026-01-02"), "".join(["AAPL", " UW Equity"]), ("GAAP", 10_000 + 1, 10_000.0 + 1, None, 1.0, 1, "".join(["GA", "AP"])))]
    got = _shared(rows)
    assert got == rows and [type(v) for v in got[0][2]] == [type(v) for v in rows[0][2]]
    assert type(got[1][2][4]) is float and type(got[0][2][4]) is int           # 1 == 1.0 stays two values
    assert got[0][1] is got[1][1] and got[0][2][0] is got[1][2][0] is got[1][2][6]   # equal text held once
    assert got[0][2][1] is got[1][2][1] and got[0][2][2] is got[1][2][2]
    assert got[0][2][1] is not got[0][2][2]                                       # int and float do not merge


def test_the_stored_archive_hist_keeps_fiscal_years_narrow():
    stored = parse_archive(archive_files({"main": {"Hist 2026": hist_rows(
        [[None, "AAA UN Equity"], ["DATES", "EPS"], [T("2026-01-02").to_pydatetime(), 1.0]])}}))
    assert stored.hist["fpr"].dtype == "int16" and stored.hist["fpr"].tolist() == [2026]
    assert load_hist(stored, [])["fpr"].dtype == "int64"
