import pickle
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app import sector_archive_load, sector_ingest, sector_inputs, sector_blob
from app.db import get_engine, session
from app.macro_store import MAX_UPLOAD_BYTES, InvalidSignature, UploadLocked, UploadTooLarge
from app.models import Base, SectorPull
from app.sector_inputs import ARCHIVE_DATE, ARCHIVE_FILES, ParsedPull, SectorInputError, parse_archive
from app.sector_store import (
    PARSE_VERSION,
    DuplicatePull,
    HistoryGap,
    NothingToDelete,
    delete_newest,
    iter_live_pulls,
    live_pull_ids,
    load_archive,
    pulls_status,
    store_archive,
    store_pull,
)
from tests.sector_fixtures import archive, bdh_rows, hist_rows, pull

UTC = timezone.utc
T = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
H = timedelta(hours=1)
d = datetime


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test_sector_store.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


def good_pull(pulled: datetime, starts: datetime | None = d(2026, 7, 21), bump: float = 0.0) -> bytes:
    """A pull that passes validation: Price (BDH), Hist Y and Total Return all hold numbers."""
    return pull(b3=pulled, b4=starts, sheets={
        "Price (BDH)": bdh_rows([("SPX Index", "PX_LAST", [(d(2026, 11, 13), 100.0 + bump)])]),
        "Total Return": bdh_rows([("SPX Index", sector_inputs.TOTAL_RETURN_FIELD, [(d(2026, 11, 13), 1000.0 + bump)])]),
        "Hist Y": hist_rows([[None, "AAA UN Equity"], ["DATES", "EPS"], [d(2026, 11, 6), 1.0 + bump]], 2026),
    })


def store(name: str, content: bytes, now: datetime = T, **kwargs):
    return store_pull(name, content, "Gunnar", now, **kwargs)


def rows() -> list:
    with session() as db:
        return list(db.execute(select(SectorPull.pulled, SectorPull.deleted_at, SectorPull.opens_window).order_by(SectorPull.id)))


def never_parse(monkeypatch):
    calls = []

    def fail(content, timeout_s=180):
        calls.append(1)
        raise AssertionError("a child was started")

    monkeypatch.setattr(sector_ingest, "parse_in_child", fail)
    return calls


# ------------------------------------------------------------------ 1. happy path
def test_a_pull_is_stored_and_listed(db_mode):
    status = store("Sector_Theme_Update_2026-11-18_values.xlsx", good_pull(d(2026, 11, 18)))

    [info] = status.pulls
    assert (info.pulled, info.starts, info.uploaded_by) == (date(2026, 11, 18), date(2026, 7, 21), "Gunnar")
    assert info.filename == "Sector_Theme_Update_2026-11-18_values.xlsx" and info.deleted_at is None
    assert info.uploaded_at == T
    assert status.gate.allowed and not status.gate.opens_window and status.gate.window_closes_at == T + H
    assert status.archive is None
    assert pulls_status(T).pulls == status.pulls
    assert rows() == [(date(2026, 11, 18), None, True)]


# ------------------------------------------------------------------ 2. gate
def test_the_gate_follows_the_markets_rule_and_is_checked_before_parsing(db_mode, monkeypatch):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    assert store("b.xlsx", good_pull(d(2026, 11, 30)), T + H - timedelta(seconds=1)).gate.allowed  # inside the window

    real_parse = sector_ingest.parse_in_child
    calls = never_parse(monkeypatch)
    with pytest.raises(UploadLocked) as locked:
        store("c.xlsx", good_pull(d(2026, 12, 2)), T + H + timedelta(seconds=1))
    assert locked.value.unlocks_at == T + 12 * H
    assert calls == []                                                           # refused before any child started
    monkeypatch.setattr(sector_ingest, "parse_in_child", real_parse)

    status = store("c.xlsx", good_pull(d(2026, 12, 2)), T + 12 * H)
    assert [r[2] for r in rows()] == [True, False, True]                         # the third upload opened a new window
    assert status.gate.allowed and not status.gate.opens_window


# ------------------------------------------------------------------ 3. duplicate
def test_a_second_pull_for_the_same_date_is_refused_until_the_first_is_deleted(db_mode):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    with pytest.raises(DuplicatePull) as refused:
        store("again.xlsx", good_pull(d(2026, 11, 18), bump=1.0), T + timedelta(minutes=5))
    assert str(refused.value) == "A pull for 18 Nov 2026 is already stored. Delete it first if this one replaces it."
    assert len(rows()) == 1

    delete_newest("Gunnar", T + timedelta(minutes=6))
    status = store("again.xlsx", good_pull(d(2026, 11, 18), bump=1.0), T + timedelta(minutes=7))
    assert [(i.filename, i.deleted_at is None) for i in status.pulls] == [("again.xlsx", True), ("a.xlsx", False)]


# ------------------------------------------------------------------ 4. gap
def test_a_pull_that_starts_after_the_history_ends_is_refused(db_mode):
    with pytest.raises(HistoryGap) as refused:
        store("late.xlsx", good_pull(d(2027, 1, 15), starts=d(2026, 12, 1)))
    assert str(refused.value) == (
        "Gap in the sector history: this pull starts 01 Dec 2026, but the history before it ends 11 Nov 2026. "
        "In the Bloomberg refresh workbook set Settings!B2 (look-back days) to 79 or more, refresh at the terminal, "
        "and save the values copy again.")
    assert (date(2027, 1, 15) - ARCHIVE_DATE.date()).days + 14 == 79
    assert rows() == []

    assert store("ok.xlsx", good_pull(d(2026, 11, 18), starts=d(2026, 11, 11))).pulls  # on the archive date: no gap


def test_the_gap_is_measured_from_the_newest_earlier_pull(db_mode):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    with pytest.raises(HistoryGap, match="history before it ends 18 Nov 2026.*to 28 or more"):
        store("b.xlsx", good_pull(d(2026, 12, 2), starts=d(2026, 11, 25)), T + timedelta(minutes=1))   # (12-02 - 11-18) + 14
    assert store("c.xlsx", good_pull(d(2026, 11, 30), starts=d(2026, 11, 18)), T + timedelta(minutes=2)).pulls


# ------------------------------------------------------------------ 5. delete_newest
def test_delete_newest_removes_the_latest_pull_date_and_is_never_gated(db_mode):
    store("later-date.xlsx", good_pull(d(2026, 11, 30)))
    store("later-upload.xlsx", good_pull(d(2026, 11, 18)), T + timedelta(minutes=5))

    locked_at = T + 2 * H                                                         # the upload gate is closed now
    status = delete_newest("Gunnar", locked_at)
    deleted = [i for i in status.pulls if i.deleted_at is not None]
    assert [i.filename for i in deleted] == ["later-date.xlsx"] and deleted[0].deleted_by == "Gunnar"
    assert deleted[0].deleted_at == locked_at and not status.gate.allowed
    assert [i.pulled for i in status.pulls if i.deleted_at is None] == [date(2026, 11, 18)]

    delete_newest("Gunnar", locked_at)
    with pytest.raises(NothingToDelete):
        delete_newest("Gunnar", locked_at)


def test_deleting_does_not_reopen_the_gate(db_mode):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    status = delete_newest("Gunnar", T + 2 * H)
    assert not status.gate.allowed and status.gate.locked_until == T + 12 * H     # `T` is read from the deleted opener too


# ------------------------------------------------------------------ 6. child validation
def test_a_workbook_with_formulas_is_refused(db_mode):
    content = pull(sheets={"Price (BDH)": [["=SUM(1,2)"]]})
    with pytest.raises(SectorInputError) as refused:
        store("live.xlsx", content)
    assert str(refused.value) == (
        "This weekly pull still contains formulas. At the Bloomberg terminal, refresh it, then save a values copy "
        "(File > Save As, then Paste Values on each tab) and upload that.")
    assert rows() == []


def test_a_refresh_that_had_not_finished_is_refused(db_mode):
    content = pull(sheets={
        "Price (BDH)": bdh_rows([("SPX Index", "PX_LAST", [])]),
        "Total Return": bdh_rows([("SPX Index", sector_inputs.TOTAL_RETURN_FIELD, [(d(2026, 11, 13), 1000.0)])]),
        "Hist Y": hist_rows([[None, "AAA UN Equity"], ["DATES", "EPS"], [d(2026, 11, 6), 1.0]], 2026),
    })
    with pytest.raises(SectorInputError) as refused:
        store("early.xlsx", content)
    assert str(refused.value) == (
        "The weekly pull's 'Price (BDH)' tab has no numbers: the Bloomberg refresh had not finished when it was saved. "
        "Refresh it at the terminal, wait until it finishes, and save the values copy again.")
    assert rows() == []


@pytest.mark.parametrize("tab", ["Hist Y", "Total Return"])
def test_every_required_tab_is_checked_for_numbers(db_mode, tab):
    sheets = {
        "Price (BDH)": bdh_rows([("SPX Index", "PX_LAST", [(d(2026, 11, 13), 100.0)])]),
        "Total Return": bdh_rows([("SPX Index", sector_inputs.TOTAL_RETURN_FIELD, [(d(2026, 11, 13), 1000.0)])]),
        "Hist Y": hist_rows([[None, "AAA UN Equity"], ["DATES", "EPS"], [d(2026, 11, 6), 1.0]], 2026),
    }
    sheets[tab] = (bdh_rows([("SPX Index", sector_inputs.TOTAL_RETURN_FIELD, [])]) if tab == "Total Return"
                   else hist_rows([[None, "AAA UN Equity"], ["DATES", "EPS"]], 2026))
    with pytest.raises(SectorInputError, match=f"'{tab}' tab has no numbers"):
        store("early.xlsx", pull(sheets=sheets))
    assert rows() == []


def test_a_pull_without_a_date_is_refused_with_the_parsers_message(db_mode):
    with pytest.raises(SectorInputError, match=r"Settings!B3 of the weekly pull \(the pull date\) is not a date"):
        store("nodate.xlsx", pull(b3=None))
    with pytest.raises(SectorInputError, match="not a readable .xlsx"):
        store("junk.xlsx", b"not a workbook")
    assert rows() == []


# ------------------------------------------------------------------ 7. no parsing in the parent
def test_the_parent_never_parses_a_pull(db_mode, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the web process parsed a workbook")

    monkeypatch.setattr(sector_inputs, "parse_pull", fail)
    monkeypatch.setattr(sector_inputs, "parse_archive", fail)
    assert store("a.xlsx", good_pull(d(2026, 11, 18))).pulls                     # the child has its own interpreter


# ------------------------------------------------------------------ 8. readers
def test_the_readers_yield_live_pulls_oldest_first_one_at_a_time(db_mode):
    for name, pulled, minutes in (("b", d(2026, 11, 30), 1), ("c", d(2026, 12, 2), 2), ("a", d(2026, 11, 18), 3)):
        store(f"{name}.xlsx", good_pull(pulled), T + timedelta(minutes=minutes))
    delete_newest("Gunnar", T + timedelta(minutes=4))                              # removes 12-02

    ids = live_pull_ids()
    reader = iter_live_pulls()
    assert iter(reader) is reader                                                   # a generator, never a list
    first = next(reader)
    assert isinstance(first, ParsedPull) and first.pulled == sector_inputs.pd.Timestamp("2026-11-18")
    assert [p.pulled.date() for p in [first, *reader]] == [date(2026, 11, 18), date(2026, 11, 30)]
    assert len(ids) == 2
    with session() as db:
        by_pulled = {pulled: pull_id for pulled, pull_id in db.execute(select(SectorPull.pulled, SectorPull.id).where(SectorPull.deleted_at.is_(None)))}
    assert ids == [by_pulled[date(2026, 11, 18)], by_pulled[date(2026, 11, 30)]]


def test_a_row_from_another_parse_version_is_parsed_again_from_its_workbook(db_mode):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    with session() as db:
        db.execute(update(SectorPull).values(parse_version=PARSE_VERSION - 1, parsed=b"not a pickle"))
    [again] = list(iter_live_pulls())
    assert again.pulled == sector_inputs.pd.Timestamp("2026-11-18") and again.starts == sector_inputs.pd.Timestamp("2026-07-21")
    assert not again.hist.empty and not again.total_return.empty


def test_the_stored_parse_is_what_the_child_wrote(db_mode):
    store("a.xlsx", good_pull(d(2026, 11, 18)))
    with session() as db:
        blob = db.scalar(select(SectorPull.parsed))
    stored = sector_blob.loads(blob)
    assert stored.pulled == sector_inputs.pd.Timestamp("2026-11-18") and list(stored.bdh) == ["Price (BDH)"]


# ------------------------------------------------------------------ 9. archive
def test_the_archive_round_trips_and_the_newest_row_wins(db_mode):
    assert load_archive() is None
    first = parse_archive(archive())
    info = store_archive(pickle.dumps(first), "Gunnar", T)
    assert info.size_bytes > 0 and info.loaded_by == "Gunnar" and info.loaded_at == T
    loaded = load_archive()
    assert loaded.reit_ids == first.reit_ids and loaded.fwd_pe.equals(first.fwd_pe) and loaded.hist.equals(first.hist)
    assert pulls_status(T).archive.loaded_by == "Gunnar"

    second = parse_archive(archive({"adr_fx": {"Currency": [["Name", "Sector", "ID", "Currency"], [], ["x", "y", "TSM UN Equity", "TWD"]]}}))
    store_archive(pickle.dumps(second), "Someone", T + H)
    assert load_archive().currency == {"TSM UN Equity": "TWD"}
    assert pulls_status(T + H).archive.loaded_by == "Someone"


def test_an_archive_from_an_older_parser_must_be_loaded_again(db_mode):
    from app.models import SectorArchive

    store_archive(pickle.dumps(parse_archive(archive())), "Gunnar", T)
    with session() as db:
        db.execute(update(SectorArchive).values(parse_version=PARSE_VERSION - 1))
    with pytest.raises(RuntimeError, match="load it again"):
        load_archive()


# ------------------------------------------------------------------ 10. signature and size
def test_a_blank_signature_and_an_oversize_file_are_refused_without_a_child(db_mode, monkeypatch):
    calls = never_parse(monkeypatch)
    with pytest.raises(InvalidSignature):
        store_pull("a.xlsx", good_pull(d(2026, 11, 18)), "   ", T)
    with pytest.raises(UploadTooLarge):
        store("big.xlsx", b"x" * (MAX_UPLOAD_BYTES + 1))
    with pytest.raises(InvalidSignature):
        delete_newest("", T)
    assert calls == [] and rows() == []


# ------------------------------------------------------------------ the CLI (not one of the 10 required cases)
def write_archive(folder, **overrides):
    for key, content in archive(overrides).items():
        (folder / ARCHIVE_FILES[key]).write_bytes(content)


def test_the_archive_loader_stores_the_archive_and_the_pulls_oldest_first(db_mode, tmp_path, capsys):
    folder, pulls = tmp_path / "archive", tmp_path / "pulls"
    folder.mkdir(), pulls.mkdir()
    write_archive(folder)
    (pulls / "Sector_Theme_Update_2026-12-02_Values.xlsx").write_bytes(good_pull(d(2026, 12, 2)))   # capital V, as the real one
    (pulls / "Sector_Theme_Update_2026-11-18_values.xlsx").write_bytes(good_pull(d(2026, 11, 18)))
    (pulls / "Sector_Theme_Update_2026-11-30_values.xlsx").write_bytes(good_pull(d(2026, 11, 18)))   # a duplicate date
    (pulls / "notes.xlsx").write_bytes(b"ignored")

    assert sector_archive_load.main([str(folder), "--by", "Gunnar", "--pulls", str(pulls)]) == 0
    out = capsys.readouterr().out
    assert out.index("stored 2026-11-18") < out.index("stored 2026-12-02")
    assert "refused Sector_Theme_Update_2026-11-30_values.xlsx: A pull for 18 Nov 2026 is already stored" in out
    assert "pulls stored 2, refused 1" in out
    assert [p.pulled.date() for p in iter_live_pulls()] == [date(2026, 11, 18), date(2026, 12, 2)]
    assert load_archive() is not None
    assert [r[2] for r in rows()] == [False, False]                                 # the backfill opens no window


def test_the_archive_loader_refuses_without_a_database(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "")
    write_archive(tmp_path)
    assert sector_archive_load.main([str(tmp_path), "--by", "Gunnar"]) == 1
    assert "no database" in capsys.readouterr().err


def test_the_archive_loader_names_a_missing_file(db_mode, tmp_path, capsys):
    write_archive(tmp_path)
    (tmp_path / ARCHIVE_FILES["value"]).unlink()
    assert sector_archive_load.main([str(tmp_path), "--by", "Gunnar"]) == 1
    assert ARCHIVE_FILES["value"] in capsys.readouterr().err
    assert load_archive() is None
