import pickle
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import func, select

from app import sector_state
from app.db import get_engine, session
from app.models import Base, SectorPull, SectorStateRow
from app.sector_inputs import TOTAL_RETURN_FIELD, ParsedArchive, ParsedPull, load_hist, parse_archive, parse_pull
from app.sector_rotation import total_return
from app.sector_state import SectorState, build_from_state, fold, initial_state, load_state, main, update
from app.sector_store import delete_newest, load_archive, prune_parsed, store_archive, store_pull
from app.sector_rotation import TREND_VALUES, trend_inputs, trend_table
from tests.sector_fixtures import archive as archive_files
from tests.sector_fixtures import bdh_rows, hist_rows, pull, trend_rows

UTC = timezone.utc
T = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
d = datetime
M = timedelta(minutes=1)


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test_sector_state.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


# ------------------------------------------------------------------ fixtures: literal workbooks
def hist_body(series: list[tuple[str, list[tuple]]]) -> list[list]:
    """A Hist tab body: one DATES + EPS block per (id, [(date, eps), ...])."""
    depth = max(len(points) for _, points in series)
    ids, heads = [], []
    for ident, _ in series:
        ids += [None, ident]
        heads += ["DATES", "EPS"]
    rows = [[cell for _, points in series for cell in (points[k] if k < len(points) else (None, None))] for k in range(depth)]
    return [ids, heads, *rows]


def trend_item(currency: str | None, gics: int | str, scale: float = 1.0) -> list:
    """One company's 14 trend items: 12 numbers (the last four are FFO inputs), a currency and a GICS code."""
    return [scale * k for k in range(1, 13)] + [currency, gics]


def make_pull(pulled: datetime, *, hist=None, tr=None, trend=None, fx=None, pe=None, members=None, starts=d(2026, 7, 21)) -> bytes:
    sheets = {
        "Price (BDH)": bdh_rows([("SPX Index", "PX_LAST", [(pulled, 100.0)])]),
        "Total Return": bdh_rows([("SPX Index", TOTAL_RETURN_FIELD, tr or [(pulled, 100.0)])]),
        "Hist Y": hist_rows(hist_body(hist or [("AAA UN Equity", [(d(2026, 11, 6), 1.0)])]), 2026),
    }
    if trend:
        sheets["Trend today"] = trend_rows([("today", trend)])
    if fx:
        sheets["FX"] = bdh_rows([("USDEUR Curncy", "PX_LAST", fx)])
    if pe:
        sheets["Fwd PE (BDH)"] = bdh_rows([("SPX Index", "BEST_PE_RATIO", pe)])
    if members:
        sheets["Members today"] = members
    return pull(b3=pulled, b4=starts, sheets=sheets)


def make_archive(**overrides) -> ParsedArchive:
    files = {
        "main": {"Hist 2026": hist_rows(hist_body([("AAA UN Equity", [(d(2026, 11, 6), 0.5)]),
                                                   ("2330 TT Equity", [(d(2026, 11, 6), 3.0)]),
                                                   ("CCC UN Equity", [(d(2026, 1, 2), 4.0), (d(2026, 1, 9), 4.5)])]))},
        "bi": {"Total Return": bdh_rows([("SPX Index", TOTAL_RETURN_FIELD,
                                          [(d(2026, 1, 5), 100.0), (d(2026, 1, 6), 101.0), (d(2026, 1, 7), 102.0), (d(2026, 1, 8), 103.0)])]),
               "IDs": [["Name", "Sector", "ID", "Industry"], ["Prologis", "RE", "PLD UN Equity", 60101010]],
               "Trend 2025Q4": trend_rows([(d(2025, 12, 31), [("PLD UN Equity", list(range(1, 13)))])])},
        "adr_fx": {"Currency": [["Name", "Sector", "ID", "Currency"], [], ["Zeta", "x", "ZZZ UN Equity", "USD"]],
                   "FX": bdh_rows([("USDEUR Curncy", "PX_LAST", [(d(2026, 1, 2), 0.9), (d(2026, 1, 9), 1.0)])])},
    }
    for key, tabs in overrides.items():
        files[key] = {**files.get(key, {}), **tabs}
    return parse_archive(archive_files(files))


def parsed(content: bytes) -> ParsedPull:
    return parse_pull(content)


def three_pulls() -> list[ParsedPull]:
    return [
        parsed(make_pull(d(2026, 11, 18), hist=[("TSM UN Equity", [(d(2026, 11, 6), 6.0)]), ("AAA UN Equity", [(d(2026, 11, 6), 1.0)])],
                         trend=[("AAA UN Equity", trend_item("EUR", 45202030))])),
        parsed(make_pull(d(2026, 11, 30), hist=[("AAA UN Equity", [(d(2026, 11, 6), 2.0), (d(2026, 11, 13), 2.5)])],
                         trend=[("AAA UN Equity", trend_item("GBP", 45202030)), ("REIT UN Equity", trend_item("JPY", 60101010))],
                         fx=[(d(2026, 1, 9), 1.2), (d(2026, 1, 16), 1.3)])),
        parsed(make_pull(d(2026, 12, 2), hist=[("BBB UN Equity", [(d(2026, 11, 20), 9.0)])],
                         pe=[(d(2026, 11, 27), 21.5)], fx=[(d(2026, 1, 16), 1.4)])),
    ]


def fold_all(arch: ParsedArchive, pulls: list[ParsedPull]) -> SectorState:
    state = initial_state(arch)
    for k, p in enumerate(pulls, start=1):
        state = fold(state, p, k)
    return state


# ------------------------------------------------------------------ 1. hist
def test_folding_pulls_one_at_a_time_gives_the_merged_hist_values_and_order():
    arch, pulls = make_archive(), three_pulls()
    state = fold_all(arch, pulls)
    got = state.archive.hist.reset_index(drop=True).astype({"id": str})
    expected = load_hist(arch, pulls).reset_index(drop=True).astype({"id": str})
    pd.testing.assert_frame_equal(got, expected, check_dtype=False)
    assert "TSM UN Equity" in set(got["id"]) and "2330 TT Equity" not in set(got["id"])     # the home listing was renamed
    assert float(got[(got["id"] == "AAA UN Equity") & (got["date"] == pd.Timestamp("2026-11-06"))]["eps"].iloc[0]) == 2.0  # newest wins
    assert state.pull_ids == (1, 2, 3) and state.last_pulled == pd.Timestamp("2026-12-02")


def test_the_initial_state_is_the_archive_through_the_merge_with_no_pulls():
    arch = make_archive()
    state = initial_state(arch)
    pd.testing.assert_frame_equal(state.archive.hist.reset_index(drop=True).astype({"id": str}),
                                  load_hist(arch, []).reset_index(drop=True).astype({"id": str}), check_dtype=False)
    assert state.pull_ids == () and state.last_pulled is None and state.base_currency == arch.currency
    assert state.archive.members is not arch.members                                          # the caller's frame is left alone


# ------------------------------------------------------------------ 2. currency, REITs, trend
def test_the_oldest_pulls_currency_wins_and_reits_are_collected():
    arch, pulls = make_archive(), three_pulls()
    state = fold_all(arch, pulls)
    assert state.archive.currency == {"ZZZ UN Equity": "USD", "AAA UN Equity": "EUR", "REIT UN Equity": "JPY"}
    assert state.pull_currency == {"AAA UN Equity": "EUR", "REIT UN Equity": "JPY"}
    assert state.base_currency == {"ZZZ UN Equity": "USD"}                                    # the archive's own map is untouched
    assert state.archive.reit_ids == frozenset({"PLD UN Equity", "REIT UN Equity"})
    trend = state.archive.trend                                                               # columns since 0240, one row per item row
    assert list(trend.columns) == ["date", "id", "gaap", *TREND_VALUES]
    assert list(trend["id"].astype(str)) == ["PLD UN Equity", "AAA UN Equity", "AAA UN Equity", "REIT UN Equity"]
    assert trend["date"].iloc[1] == pd.Timestamp("2026-11-18") and trend["date"].iloc[3] == pd.Timestamp("2026-11-30")
    assert arch.currency == {"ZZZ UN Equity": "USD"} and len(arch.trend) == 1                   # the inputs were not modified


# ------------------------------------------------------------------ 3. total return
def test_the_total_return_chain_link_equals_the_models():
    arch = make_archive()
    p1 = parsed(make_pull(d(2026, 11, 18), tr=[(d(2026, 1, 6), 50.5), (d(2026, 1, 7), 51.0), (d(2026, 1, 8), 51.5),
                                               (d(2026, 1, 9), 52.0), (d(2026, 1, 12), 52.5)]))
    p2 = parsed(make_pull(d(2026, 11, 30), tr=[(d(2026, 1, 9), 10.4), (d(2026, 1, 12), 10.5), (d(2026, 1, 13), 10.6)]))
    state = fold_all(arch, [p1, p2])
    pd.testing.assert_frame_equal(state.archive.total_return, total_return(arch, [p1, p2]))
    assert state.archive.total_return["SPX Index"].tolist() == pytest.approx([100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0], rel=1e-9)


def test_forward_pe_fx_and_value_tabs_take_the_newer_pull_where_both_have_a_date():
    arch = make_archive()
    pulls = three_pulls()
    state = fold_all(arch, pulls)
    fx = state.archive.fx["USDEUR Curncy"]
    assert fx.loc[pd.Timestamp("2026-01-02")] == 0.9 and fx.loc[pd.Timestamp("2026-01-09")] == 1.2     # the pull overrides the archive
    assert fx.loc[pd.Timestamp("2026-01-16")] == 1.4                                                    # and the newest pull wins
    assert state.archive.fwd_pe["SPX Index"].loc[pd.Timestamp("2026-11-27")] == 21.5
    assert state.archive.value["Price (BDH)"]["SPX Index"].loc[pd.Timestamp("2026-12-02")] == 100.0


# ------------------------------------------------------------------ 4. order guard
@pytest.mark.parametrize("pulled", [d(2026, 11, 18), d(2026, 11, 30)])
def test_a_pull_that_is_not_newer_than_the_state_is_refused(pulled):
    pulls = three_pulls()
    state = fold(initial_state(make_archive()), pulls[1], 2)                                          # last_pulled = 11-30
    with pytest.raises(ValueError, match="cannot be folded"):
        fold(state, parsed(make_pull(pulled)), 9)


# ------------------------------------------------------------------ 8. compact dtypes
def test_the_stored_text_columns_are_categoricals_after_every_step():
    state = initial_state(make_archive())
    assert isinstance(state.archive.hist["id"].dtype, pd.CategoricalDtype)
    assert isinstance(state.archive.members["group"].dtype, pd.CategoricalDtype)
    for k, p in enumerate(three_pulls(), start=1):
        state = fold(state, p, k)
        assert isinstance(state.archive.hist["id"].dtype, pd.CategoricalDtype)
        assert isinstance(state.archive.members["group"].dtype, pd.CategoricalDtype)
        assert isinstance(state.archive.members["id"].dtype, pd.CategoricalDtype)
    assert state.archive.hist["fpr"].dtype == "int64"                                                 # untouched


def test_the_state_s_trend_columns_give_the_same_trend_inputs_as_the_rows():
    arch, pulls = make_archive(), three_pulls()
    by_rows = trend_inputs(arch, pulls).sort_values(["date", "id"]).reset_index(drop=True)
    by_state = trend_inputs(fold_all(arch, pulls).archive, []).sort_values(["date", "id"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(by_state, by_rows)


def test_trend_table_reads_items_as_his_num_does():
    items = (1, 2.5, True, "x", None, 4, "gaap ", 7, 8, 9, 10, 11)
    ifrs = items[:6] + ("IFRS",) + items[7:]
    t = trend_table([(pd.Timestamp("2026-12-02"), "A UN Equity", items), (pd.Timestamp("2026-12-02"), "B UN Equity", ifrs)])
    assert t["v0"].tolist() == [1.0, 1.0] and t["v1"].tolist() == [2.5, 2.5] and t["v2"].tolist() == [1.0, 1.0]
    assert t[["v3", "v4", "v6"]].isna().all().all() and t["gaap"].tolist() == [True, False]


# ------------------------------------------------------------------ the DB: fixtures
def digest(archive: ParsedArchive, pulls: list) -> dict:
    """A stand-in for the model: the whole archive the model would be given, as plain values (order and all). The model
    itself runs only on the real files (the planner's judges); this pins that the state handed to it is the same."""
    assert pulls == []

    def rows(df: pd.DataFrame, keep_index: bool) -> list:
        return (df.reset_index() if keep_index else df.reset_index(drop=True)).astype(str).values.tolist()

    return {
        "hist": rows(archive.hist, False), "members": rows(archive.members, False), "total_return": rows(archive.total_return, True),
        "fx": rows(archive.fx, True), "fwd_pe": rows(archive.fwd_pe, True),
        "value": {k: rows(v, True) for k, v in sorted(archive.value.items())},
        "trend": rows(archive.trend, False),
        "reit_ids": sorted(archive.reit_ids), "currency": sorted(archive.currency.items()),
    }


@pytest.fixture
def stub_model(monkeypatch):
    monkeypatch.setattr(sector_state, "build_from_parsed", digest)


def put_archive(now: datetime = T) -> None:
    store_archive(pickle.dumps(make_archive()), "Gunnar", now)


def put_pull(name: str, pulled: datetime, **kwargs) -> int:
    store_pull(name, make_pull(pulled, **kwargs), "Gunnar", T, enforce_gate=False)
    with session() as db:
        return db.scalar(select(SectorPull.id).where(SectorPull.filename == name))


def state_rows() -> int:
    with session() as db:
        return db.scalar(select(func.count()).select_from(SectorStateRow))


def pulls_in(ids: list[int]) -> dict:
    with session() as db:
        return {i: (len(parsed_blob), len(content), version) for i, parsed_blob, content, version in
                db.execute(select(SectorPull.id, SectorPull.parsed, SectorPull.content, SectorPull.parse_version).where(SectorPull.id.in_(ids)))}


# ------------------------------------------------------------------ 5. update decides correctly
def test_update_folds_refolds_or_leaves_the_state_alone(db_mode):
    put_archive()
    put_pull("a.xlsx", d(2026, 11, 18))
    put_pull("b.xlsx", d(2026, 11, 30))

    assert update(T) == "refolded 2"                                                                    # no state yet
    assert load_state().pull_ids == (1, 2) and state_rows() == 1

    put_pull("c.xlsx", d(2026, 12, 2))
    assert update(T + M) == "folded 1"                                                                  # the normal weekly case
    assert update(T + 2 * M) == "unchanged" and state_rows() == 2

    delete_newest("Gunnar", T + 3 * M)
    assert update(T + 4 * M) == "refolded 2"                                                            # a pull was deleted
    put_pull("old.xlsx", d(2026, 11, 12))
    assert update(T + 5 * M) == "refolded 3"                                                            # an older pull was back-filled
    assert update(T + 6 * M) == "unchanged"
    assert state_rows() == 2                                                                            # only the newest two are kept
    state = load_state()
    assert len(state.pull_ids) == 3 and state.last_pulled == pd.Timestamp("2026-11-30")


def test_update_stores_what_the_state_says_about_itself(db_mode):
    put_archive()
    put_pull("a.xlsx", d(2026, 11, 18))
    update(T)
    with session() as db:
        row = db.execute(select(SectorStateRow.state_version, SectorStateRow.pull_ids, SectorStateRow.pulled_through,
                                SectorStateRow.size_bytes, SectorStateRow.blob, SectorStateRow.built_at)).one()
    assert row.state_version == sector_state.STATE_VERSION and row.pull_ids == "[1]"
    assert row.pulled_through == date(2026, 11, 18) and row.size_bytes == len(row.blob) and row.built_at.replace(tzinfo=UTC) == T


def test_a_state_from_another_version_is_rebuilt_from_the_archive(db_mode, monkeypatch):
    put_archive()
    put_pull("a.xlsx", d(2026, 11, 18))
    update(T)
    monkeypatch.setattr(sector_state, "STATE_VERSION", sector_state.STATE_VERSION + 1)
    assert load_state() is None
    assert update(T + M) == "refolded 1"


def test_update_without_an_archive_says_so(db_mode):
    with pytest.raises(RuntimeError, match="No sector archive is stored"):
        update(T)


# ------------------------------------------------------------------ 6. incremental equals scratch
def test_three_incremental_updates_equal_one_refold_from_scratch(db_mode, stub_model):
    put_archive()
    put_pull("a.xlsx", d(2026, 11, 18), trend=[("AAA UN Equity", trend_item("EUR", 45202030))],
             tr=[(d(2026, 1, 6), 50.5), (d(2026, 1, 7), 51.0), (d(2026, 1, 8), 51.5)])
    assert update(T) == "refolded 1"
    put_pull("b.xlsx", d(2026, 11, 30), trend=[("AAA UN Equity", trend_item("GBP", 60101010))], fx=[(d(2026, 1, 9), 1.2)],
             tr=[(d(2026, 1, 8), 25.8), (d(2026, 1, 9), 26.0)])
    assert update(T + M) == "folded 1"
    put_pull("c.xlsx", d(2026, 12, 2), pe=[(d(2026, 11, 27), 21.5)], hist=[("BBB UN Equity", [(d(2026, 11, 20), 9.0)])])
    assert update(T + 2 * M) == "folded 1"
    incremental = build_from_state(load_state())

    with session() as db:
        db.execute(SectorStateRow.__table__.delete())
    assert update(T + 3 * M) == "refolded 3"
    scratch = build_from_state(load_state())
    assert incremental == scratch
    assert len(scratch["hist"]) > 0 and scratch["currency"][0][0] in {"AAA UN Equity", "ZZZ UN Equity"}


# ------------------------------------------------------------------ 7. prune
def test_old_folded_pulls_lose_their_parsed_copy_and_keep_their_workbook(db_mode, stub_model):
    put_archive()
    old = put_pull("old.xlsx", d(2026, 9, 1))
    mid = put_pull("mid.xlsx", d(2026, 11, 18))
    new = put_pull("new.xlsx", d(2026, 11, 30))
    before = pulls_in([old, mid, new])

    assert update(T) == "refolded 3"
    after = pulls_in([old, mid, new])
    assert after[old][0] == 0 and after[old][2] == 0                                                    # parsed copy gone, version 0
    assert after[old][1] == before[old][1] > 0                                                          # the workbook is untouched
    assert after[mid] == before[mid] and after[new] == before[new]                                      # within 8 weeks: kept
    built = build_from_state(load_state())

    with session() as db:
        db.execute(SectorStateRow.__table__.delete())
    assert update(T + M) == "refolded 3"                                                                # re-parsed from `content`
    assert build_from_state(load_state()) == built


def test_a_pull_the_state_has_not_folded_is_never_pruned(db_mode):
    put_archive()
    first = put_pull("a.xlsx", d(2026, 11, 18))
    newest = put_pull("b.xlsx", d(2026, 11, 30))
    update(T)
    backfilled = put_pull("early.xlsx", d(2026, 9, 1))                                                  # old enough, but not folded
    assert prune_parsed(T, folded_ids={first, newest}) == 0
    assert pulls_in([backfilled])[backfilled][0] > 0
    assert prune_parsed(T, folded_ids={first, newest, backfilled}) == 1
    assert prune_parsed(T, folded_ids={first, newest, backfilled}) == 0                                 # already pruned
    assert pulls_in([backfilled])[backfilled][:3:2] == (0, 0)
    assert prune_parsed(T, keep_weeks=0) == 1                                                           # without a set: everything older than the newest
    assert pulls_in([first, newest])[newest][0] > 0


def test_pruning_ignores_deleted_pulls_and_an_empty_table(db_mode):
    assert prune_parsed(T) == 0
    put_archive()
    put_pull("old.xlsx", d(2026, 9, 1))
    gone = put_pull("gone.xlsx", d(2026, 11, 30))
    delete_newest("Gunnar", T)
    assert prune_parsed(T) == 0                                                                         # the old pull is the newest live one now
    assert pulls_in([gone])[gone][0] > 0


# ------------------------------------------------------------------ the command
def test_the_command_prints_the_summary_and_refuses_bad_use(db_mode, capsys):
    put_archive()
    put_pull("a.xlsx", d(2026, 11, 18))
    assert main(["update"]) == 0
    assert capsys.readouterr().out.strip() == "refolded 1"
    assert main(["update"]) == 0 and capsys.readouterr().out.strip() == "unchanged"
    assert main([]) == 2 and "usage" in capsys.readouterr().err


def test_the_command_refuses_without_a_database(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "")
    assert main(["update"]) == 1
    assert "no database" in capsys.readouterr().err


def test_the_stored_archive_is_what_the_state_starts_from(db_mode):
    put_archive()
    assert load_archive().currency == {"ZZZ UN Equity": "USD"}
