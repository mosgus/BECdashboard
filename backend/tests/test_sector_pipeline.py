import json
import pickle
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import sector_job, sector_pipeline_compute, sector_pipeline_db, sector_state, sector_store, sector_blob
from app.db import get_engine, session
from app.heavy_jobs import holder
from app.main import app
from app.models import Base, JobRun, SectorArchive, SectorPull, SectorSnapshot, SectorStateRow
from app.routers import macro
from app.sector_pipeline_db import Refusal, export, import_, make_key
from app.sector_store import PARSE_VERSION, store_archive
from tests.test_sector_state import fold_all, make_archive, make_pull, parsed, three_pulls

UTC = timezone.utc
T = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
M = timedelta(minutes=1)
BACKEND = Path(__file__).resolve().parents[1]
SV = sector_state.STATE_VERSION


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    (tmp_path / "db").mkdir()                                                      # its own folder: tmp_path is the chain's folder
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/db/test_sector_pipeline.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


# ------------------------------------------------------------------ rows, written directly (the chain's inputs are bytes)
def put_archive(blob: bytes = b"ARCHIVE", at: datetime = T) -> int:
    store_archive(blob, "Gunnar", at)
    with session() as db:
        return db.scalar(select(func.max(SectorArchive.id)))


def put_pull(pulled: date, *, parsed_blob: bytes = b"PARSED", content: bytes = b"WORKBOOK", version: int = PARSE_VERSION,
             deleted: bool = False, at: datetime = T) -> int:
    with session() as db:
        row = SectorPull(pulled=pulled, starts=date(2026, 7, 21), filename=f"{pulled}.xlsx", content=content, parsed=parsed_blob,
                         parse_version=version, size_bytes=len(content), uploaded_by="Gunnar", uploaded_at=at, opens_window=False,
                         deleted_by="Gunnar" if deleted else None, deleted_at=at if deleted else None)
        db.add(row)
        db.flush()
        return row.id


def put_state(pull_ids: list[int], archive_id: int, *, version: int = SV, blob: bytes = b"STATE", at: datetime = T) -> None:
    with session() as db:
        db.add(SectorStateRow(blob=blob, state_version=version, pull_ids=json.dumps(pull_ids), archive_id=archive_id,
                              pulled_through=None, size_bytes=len(blob), built_at=at))


def put_snapshot(key: str, body: bytes = b'{"universes":[]}', at: datetime = T) -> None:
    with session() as db:
        db.add(SectorSnapshot(built_at=at, inputs_key=key, body=body))


def count(model) -> int:
    with session() as db:
        return db.scalar(select(func.count()).select_from(model))


def plan_of(directory: Path) -> dict:
    return json.loads((directory / "plan.json").read_text())


def files_in(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name != "db")                           # "db" holds the test database


# ------------------------------------------------------------------ 3. import isolation
def isolation(module: str, forbidden: list[str]) -> list[bool]:
    code = f"import {module}, sys; print([m in sys.modules for m in {forbidden!r}])"
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, env={"PATH": "/usr/bin", "DATABASE_URL": ""})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().replace("True", "true").replace("False", "false"))


def test_the_database_half_never_loads_pandas_numpy_or_the_model():
    assert isolation("app.sector_pipeline_db", ["pandas", "numpy"]) == [False, False]
    out = subprocess.run([sys.executable, "-c", "import app.sector_pipeline_db, sys; print([m for m in sys.modules if m.startswith('app.sector_')])"],
                         cwd=BACKEND, capture_output=True, text=True, env={"PATH": "/usr/bin", "DATABASE_URL": ""})
    assert out.stdout.strip() == "['app.sector_pipeline_db']"


def test_the_compute_half_never_loads_the_database_stack_even_with_the_model():
    assert isolation("app.sector_pipeline_compute", ["sqlalchemy", "app.db", "app.models"]) == [False, False, False]
    code = ("import app.sector_pipeline_compute as c, sys\n"
            "from app.sector_state import initial_state, fold, build_from_state\n"
            "print([m in sys.modules for m in ['sqlalchemy', 'app.db', 'app.models', 'openpyxl']])")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, env={"PATH": "/usr/bin", "DATABASE_URL": ""})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[False, False, False, False]"


# ------------------------------------------------------------------ 4. export plans
def test_export_refuses_without_an_archive(db_mode, tmp_path, capsys):
    with pytest.raises(Refusal, match="The sector archive has not been loaded yet"):
        export(tmp_path, SV, PARSE_VERSION)
    assert sector_pipeline_db.main(["export", str(tmp_path), str(SV), str(PARSE_VERSION)]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "The sector archive has not been loaded yet (developer CLI)."}
    assert files_in(tmp_path) == []


def test_export_with_no_state_plans_a_refold_of_every_live_pull(db_mode, tmp_path):
    archive_id = put_archive()
    ids = [put_pull(date(2026, 11, 30)), put_pull(date(2026, 11, 18)), put_pull(date(2026, 12, 2), deleted=True)]
    step = export(tmp_path, SV, PARSE_VERSION)

    live = [ids[1], ids[0]]                                                       # oldest pull date first, the deleted one skipped
    assert step["step"] == "export" and step["mode"] == "refold" and step["peak_mb"] > 0 and "seconds" in step
    assert plan_of(tmp_path) == {"mode": "refold", "key": make_key(archive_id, SV, live), "archive_id": archive_id, "state_version": SV,
                                 "pull_ids": live, "all_pull_ids": live, "xlsx": [], "pulled_through": "2026-11-30"}
    assert files_in(tmp_path) == sorted(["plan.json", "archive.pkl", f"pull_{live[0]}.pkl", f"pull_{live[1]}.pkl"])
    assert (tmp_path / "archive.pkl").read_bytes() == b"ARCHIVE" and (tmp_path / f"pull_{live[0]}.pkl").read_bytes() == b"PARSED"


def test_export_with_a_prefix_state_plans_a_fold_of_the_remainder(db_mode, tmp_path):
    archive_id = put_archive()
    first, second, third = put_pull(date(2026, 11, 18)), put_pull(date(2026, 11, 30)), put_pull(date(2026, 12, 2))
    put_state([first, second], archive_id)
    export(tmp_path, SV, PARSE_VERSION)

    plan = plan_of(tmp_path)
    assert plan["mode"] == "fold" and plan["pull_ids"] == [third] and plan["all_pull_ids"] == [first, second, third]
    assert files_in(tmp_path) == sorted(["plan.json", "state.pkl", f"pull_{third}.pkl"])
    assert (tmp_path / "state.pkl").read_bytes() == b"STATE"


def test_export_with_a_current_state_but_no_page_writes_the_state_and_no_pulls(db_mode, tmp_path):
    archive_id = put_archive()
    first = put_pull(date(2026, 11, 18))
    put_state([first], archive_id)
    export(tmp_path, SV, PARSE_VERSION)
    plan = plan_of(tmp_path)
    assert plan["mode"] == "fold" and plan["pull_ids"] == [] and files_in(tmp_path) == ["plan.json", "state.pkl"]


def test_export_refolds_when_a_pull_was_deleted_or_back_filled_or_the_archive_or_version_changed(db_mode, tmp_path):
    archive_id = put_archive()
    first, second = put_pull(date(2026, 11, 18)), put_pull(date(2026, 11, 30))
    put_state([first, second], archive_id)

    def mode(label: str) -> str:
        folder = tmp_path / label
        folder.mkdir()
        return export(folder, SV, PARSE_VERSION)["mode"]

    assert mode("baseline") == "fold"                                              # the state is current; only the page is missing
    with session() as db:
        db.execute(update(SectorPull).where(SectorPull.id == second).values(deleted_at=T, deleted_by="G"))
    assert mode("deleted") == "refold"                                             # live is [first]; the state held [first, second]
    with session() as db:
        db.execute(update(SectorPull).where(SectorPull.id == second).values(deleted_at=None, deleted_by=None))
    put_pull(date(2026, 11, 10))                                                  # back-filled before the others
    assert mode("backfilled") == "refold"
    put_archive(b"NEWER", T + M)
    assert mode("new archive") == "refold"                                         # the state was folded onto the old archive


def test_export_refolds_when_only_the_archive_changed(db_mode, tmp_path):
    old_archive = put_archive()
    put_state([put_pull(date(2026, 11, 18))], old_archive)                         # the pulls are the same prefix; the archive is not
    assert export(tmp_path, SV, PARSE_VERSION)["mode"] == "fold"
    put_archive(b"A NEWER ARCHIVE", T + M)
    again = tmp_path / "again"
    again.mkdir()
    assert export(again, SV, PARSE_VERSION)["mode"] == "refold"
    assert (again / "archive.pkl").read_bytes() == b"A NEWER ARCHIVE"


def test_export_refolds_for_another_state_version(db_mode, tmp_path):
    archive_id = put_archive()
    put_state([put_pull(date(2026, 11, 18))], archive_id, version=SV)
    assert export(tmp_path, SV + 1, PARSE_VERSION)["mode"] == "refold"


def test_export_with_the_current_key_is_unchanged_and_writes_only_the_plan(db_mode, tmp_path):
    archive_id = put_archive()
    first = put_pull(date(2026, 11, 18))
    put_snapshot(make_key(archive_id, SV, [first]))
    step = export(tmp_path, SV, PARSE_VERSION)
    assert step["mode"] == "unchanged" and files_in(tmp_path) == ["plan.json"]
    assert plan_of(tmp_path) == {"mode": "unchanged", "key": make_key(archive_id, SV, [first])}


def test_a_pruned_pull_is_written_as_its_workbook_for_the_parse_step(db_mode, tmp_path):
    archive_id = put_archive()
    kept = put_pull(date(2026, 11, 30))
    pruned = put_pull(date(2026, 9, 1), parsed_blob=b"", version=0, content=b"THE WORKBOOK")
    stale = put_pull(date(2026, 10, 1), version=PARSE_VERSION + 1, content=b"STALE")
    export(tmp_path, SV, PARSE_VERSION)

    plan = plan_of(tmp_path)
    assert plan["pull_ids"] == [pruned, stale, kept] and plan["xlsx"] == [pruned, stale]
    assert (tmp_path / f"pull_{pruned}.xlsx").read_bytes() == b"THE WORKBOOK" and (tmp_path / f"pull_{stale}.xlsx").read_bytes() == b"STALE"
    assert (tmp_path / f"pull_{kept}.pkl").exists() and not (tmp_path / f"pull_{pruned}.pkl").exists()


def test_current_key_is_light_sql_and_none_without_an_archive(db_mode):
    assert sector_job.current_key() is None
    archive_id = put_archive()
    assert sector_job.current_key() == f"{archive_id}:{SV}:"
    first, second = put_pull(date(2026, 11, 30)), put_pull(date(2026, 11, 18))
    assert sector_job.current_key() == f"{archive_id}:{SV}:{second},{first}"


# ------------------------------------------------------------------ 5. import
def make_dir(tmp_path: Path, plan: dict, *, state: bytes | None = b"NEW STATE", body: bytes = b'{"generated_at":"x","universes":[]}') -> Path:
    folder = tmp_path / f"chain{len(list(tmp_path.glob('chain*')))}"
    folder.mkdir()
    (folder / "plan.json").write_text(json.dumps(plan))
    (folder / "snapshot.json").write_bytes(body)
    if state is not None:
        (folder / "state.pkl").write_bytes(state)
    return folder


def refold_plan(archive_id: int, ids: list[int], key: str = "k") -> dict:
    return {"mode": "refold", "key": key, "archive_id": archive_id, "state_version": SV, "pull_ids": ids, "all_pull_ids": ids,
            "xlsx": [], "pulled_through": "2026-11-30"}


def test_import_stores_the_state_and_the_page(db_mode, tmp_path):
    archive_id = put_archive()
    ids = [put_pull(date(2026, 11, 18)), put_pull(date(2026, 11, 30))]
    step = import_(make_dir(tmp_path, refold_plan(archive_id, ids, "the-key")))

    assert step["step"] == "import" and step["state_stored"] is True and step["peak_mb"] > 0
    with session() as db:
        state = db.execute(select(SectorStateRow.blob, SectorStateRow.pull_ids, SectorStateRow.archive_id, SectorStateRow.state_version,
                                  SectorStateRow.pulled_through, SectorStateRow.size_bytes)).one()
        page = db.execute(select(SectorSnapshot.inputs_key, SectorSnapshot.body)).one()
    assert bytes(state.blob) == b"NEW STATE" and json.loads(state.pull_ids) == ids and state.archive_id == archive_id
    assert state.state_version == SV and state.pulled_through == date(2026, 11, 30) and state.size_bytes == 9
    assert page.inputs_key == "the-key" and bytes(page.body) == b'{"generated_at":"x","universes":[]}'


def test_import_keeps_two_states_and_three_pages(db_mode, tmp_path):
    archive_id = put_archive()
    ids = [put_pull(date(2026, 11, 30))]
    for n in range(4):
        import_(make_dir(tmp_path, refold_plan(archive_id, ids, f"k{n}"), state=f"state {n}".encode()))
    with session() as db:
        blobs = [bytes(b) for b in db.scalars(select(SectorStateRow.blob).order_by(SectorStateRow.id))]
        keys = list(db.scalars(select(SectorSnapshot.inputs_key).order_by(SectorSnapshot.id)))
    assert blobs == [b"state 2", b"state 3"] and keys == ["k1", "k2", "k3"]


def test_a_fold_with_nothing_to_fold_stores_only_the_page(db_mode, tmp_path):
    archive_id = put_archive()
    ids = [put_pull(date(2026, 11, 30))]
    plan = {**refold_plan(archive_id, ids), "mode": "fold", "pull_ids": []}
    step = import_(make_dir(tmp_path, plan))
    assert step["state_stored"] is False and count(SectorStateRow) == 0 and count(SectorSnapshot) == 1
    plan["pull_ids"] = [ids[0]]
    assert import_(make_dir(tmp_path, plan))["state_stored"] is True and count(SectorStateRow) == 1


def test_import_prunes_old_folded_pulls_and_never_an_unfolded_one(db_mode, tmp_path):
    archive_id = put_archive()
    old, recent = put_pull(date(2026, 9, 1)), put_pull(date(2026, 11, 30))
    unfolded = put_pull(date(2026, 8, 1))
    step = import_(make_dir(tmp_path, refold_plan(archive_id, [old, recent])))                 # the plan folded `old` and `recent` only
    assert step["pruned"] == 1
    with session() as db:
        sizes = {i: (len(bytes(p)), len(bytes(c))) for i, p, c in db.execute(select(SectorPull.id, SectorPull.parsed, SectorPull.content))}
    assert sizes[old][0] == 0 and sizes[old][1] > 0                                            # the workbook stays
    assert sizes[recent][0] > 0 and sizes[unfolded][0] > 0


def test_import_refuses_an_unchanged_plan(db_mode, tmp_path, capsys):
    folder = tmp_path / "u"
    folder.mkdir()
    (folder / "plan.json").write_text(json.dumps({"mode": "unchanged", "key": "k"}))
    with pytest.raises(Refusal):
        import_(folder)
    assert sector_pipeline_db.main(["import", str(folder)]) == 2
    assert "error" in json.loads(capsys.readouterr().out)


def test_the_commands_print_their_result_as_the_last_stdout_line(db_mode, tmp_path, capsys):
    put_archive()
    put_pull(date(2026, 11, 30))
    assert sector_pipeline_db.main(["export", str(tmp_path), str(SV), str(PARSE_VERSION)]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(last)["step"] == "export" and json.loads(last)["mode"] == "refold"
    assert sector_pipeline_db.main(["export"]) == 1 and sector_pipeline_compute.main(["fold", str(tmp_path)]) == 1


# ------------------------------------------------------------------ the compute steps, on small fixtures
def test_the_compute_steps_turn_files_into_files(tmp_path, monkeypatch):
    arch, pulls = make_archive(), three_pulls()
    (tmp_path / "archive.pkl").write_bytes(pickle.dumps(arch))
    sector_pipeline_compute.initial(tmp_path)
    for pull_id, p in enumerate(pulls[:2], start=11):
        (tmp_path / f"pull_{pull_id}.pkl").write_bytes(pickle.dumps(p))
        sector_pipeline_compute.fold(tmp_path, pull_id)
    (tmp_path / "pull_13.xlsx").write_bytes(make_pull(datetime(2026, 12, 2), hist=[("BBB UN Equity", [(datetime(2026, 11, 20), 9.0)])]))
    sector_pipeline_compute.parse(tmp_path, 13)
    sector_pipeline_compute.fold(tmp_path, 13)

    state = sector_blob.loads((tmp_path / "state.pkl").read_bytes())
    assert state.pull_ids == (11, 12, 13) and state.last_pulled == pulls[2].pulled
    assert not list(tmp_path.glob("*.tmp"))                                       # written atomically: no temp file left
    expected = fold_all(arch, [pulls[0], pulls[1], parsed((tmp_path / "pull_13.xlsx").read_bytes())])
    assert state.archive.hist.reset_index(drop=True).astype({"id": str}).equals(
        expected.archive.hist.reset_index(drop=True).astype({"id": str}))

    monkeypatch.setattr(sector_state, "build_from_state", lambda s: {"universes": [{"key": "x", "label": "é"}]})
    sector_pipeline_compute.rebuild(tmp_path)
    text = (tmp_path / "snapshot.json").read_text(encoding="utf-8")
    body = json.loads(text)
    assert list(body) == ["generated_at", "universes"] and body["universes"][0]["label"] == "é" and " " not in text.replace("é", "")


def test_the_compute_command_prints_one_result_line(tmp_path, capsys):
    (tmp_path / "archive.pkl").write_bytes(pickle.dumps(make_archive()))
    assert sector_pipeline_compute.main(["initial", str(tmp_path)]) == 0
    info = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert info["step"] == "initial" and info["peak_mb"] > 0


# ------------------------------------------------------------------ 6. run_once
class FakeChain:
    """Stands in for the child processes: records each step, writes the plan an export would, and returns a final JSON line."""

    def __init__(self, plan: dict | None = None, fail: str | None = None, fail_code: int = 1):
        self.plan, self.fail, self.fail_code = plan or {}, fail, fail_code
        self.calls: list[str] = []
        self.holders: list[str | None] = []
        self.directory: Path | None = None

    def __call__(self, args, timeout_s):
        module, step, directory, *rest = args
        self.directory = Path(directory)
        self.holders.append(holder())
        self.calls.append(" ".join([step, *(rest if step in ("parse", "fold") else [])]))
        if step == "export":
            (self.directory / "plan.json").write_text(json.dumps({"mode": "refold", "pull_ids": [], "xlsx": [], **self.plan}))
        if step == self.fail:
            return self.fail_code, "", "Traceback...\nValueError: the fold blew up"
        return 0, "noise\n" + json.dumps({"step": step, "peak_mb": 100, "seconds": 0.1}), ""


def runs() -> list:
    with session() as db:
        return list(db.execute(select(JobRun.status, JobRun.detail).where(JobRun.job_name == "sector_update")))


def test_a_refold_runs_export_initial_one_fold_per_pull_rebuild_and_import(db_mode, monkeypatch):
    fake = FakeChain({"mode": "refold", "pull_ids": [1, 2, 3], "xlsx": [2]})
    monkeypatch.setattr(sector_job, "_run_child", fake)

    out = sector_job.run_once(T)

    assert fake.calls == ["export", "initial", "fold 1", "parse 2", "fold 2", "fold 3", "rebuild", "import"]
    assert out["result"] == "refolded 3" and [s["step"] for s in out["steps"]] == [c.split()[0] for c in fake.calls]
    assert set(fake.holders) == {"sector_update"} and holder() is None             # the slot is held for the whole chain
    [(status, detail)] = runs()
    assert status == "success" and detail["result"] == "refolded 3" and len(detail["steps"]) == 8
    assert not fake.directory.exists()                                             # the temp folder is gone


def test_a_fold_runs_export_fold_rebuild_import(db_mode, monkeypatch):
    fake = FakeChain({"mode": "fold", "pull_ids": [4]})
    monkeypatch.setattr(sector_job, "_run_child", fake)
    assert sector_job.run_once(T)["result"] == "folded 1"
    assert fake.calls == ["export", "fold 4", "rebuild", "import"]


def test_a_current_state_with_no_page_only_rebuilds(db_mode, monkeypatch):
    fake = FakeChain({"mode": "fold", "pull_ids": []})
    monkeypatch.setattr(sector_job, "_run_child", fake)
    assert sector_job.run_once(T)["result"] == "rebuilt" and fake.calls == ["export", "rebuild", "import"]


def test_an_unchanged_key_stops_after_the_export(db_mode, monkeypatch):
    fake = FakeChain({"mode": "unchanged"})
    monkeypatch.setattr(sector_job, "_run_child", fake)
    out = sector_job.run_once(T)
    assert out["result"] == "unchanged" and fake.calls == ["export"] and len(out["steps"]) == 1
    assert runs()[0][0] == "success" and not fake.directory.exists()


def test_a_failing_fold_fails_the_run_and_stores_nothing(db_mode, monkeypatch):
    fake = FakeChain({"mode": "refold", "pull_ids": [1, 2]}, fail="fold")
    monkeypatch.setattr(sector_job, "_run_child", fake)

    with pytest.raises(RuntimeError, match=r"(?s)The fold step failed: .*the fold blew up"):
        sector_job.run_once(T)

    assert fake.calls == ["export", "initial", "fold 1"]                           # nothing after the failure
    [(status, detail)] = runs()
    assert status == "failure" and detail["error"]["type"] == "RuntimeError" and "fold" in detail["error"]["message"]
    assert [s["step"] for s in detail["steps"]] == ["export", "initial"]           # how far it got
    assert count(SectorSnapshot) == 0 and count(SectorStateRow) == 0
    assert not fake.directory.exists() and holder() is None


def test_a_refused_export_says_why(db_mode, monkeypatch):
    def refuse(args, timeout_s):
        return 2, json.dumps({"error": "The sector archive has not been loaded yet (developer CLI)."}), ""

    monkeypatch.setattr(sector_job, "_run_child", refuse)
    with pytest.raises(RuntimeError, match="The export step failed: The sector archive has not been loaded yet"):
        sector_job.run_once(T)


def test_a_step_that_times_out_or_prints_nothing_fails_the_run(db_mode, monkeypatch):
    def hang(args, timeout_s):
        raise subprocess.TimeoutExpired(args, timeout_s)

    monkeypatch.setattr(sector_job, "_run_child", hang)
    with pytest.raises(RuntimeError, match="The export step did not finish within 900 s"):
        sector_job.run_once(T)
    monkeypatch.setattr(sector_job, "_run_child", lambda args, timeout_s: (0, "no json here", ""))
    with pytest.raises(RuntimeError, match="printed no result line"):
        sector_job.run_once(T)
    assert holder() is None


# ------------------------------------------------------------------ the trigger
def test_requests_coalesce_and_a_failed_key_is_not_retried_for_an_hour(monkeypatch, no_sector_job):
    sector_job.request_update()
    sector_job.request_update()
    assert len(no_sector_job) == 1 and sector_job.running() and sector_job._pending

    monkeypatch.setattr(sector_job, "_running", False)
    sector_job._failed.clear()
    sector_job._note_attempt("k", failed=True)
    sector_job.request_update("k")
    assert len(no_sector_job) == 1                                                  # the failed key was refused
    sector_job.request_update("other")
    assert len(no_sector_job) == 2
    monkeypatch.setattr(sector_job, "_running", False)
    sector_job.request_update()                                                      # a request without a key always runs
    assert len(no_sector_job) == 3
    sector_job._failed.clear()


def test_the_runner_loop_runs_once_and_notes_a_failure(db_mode, monkeypatch):
    sector_job._failed.clear()
    monkeypatch.setattr(sector_job, "_running", True)
    monkeypatch.setattr(sector_job, "current_key", lambda: "k1")
    calls = []

    def boom(now=None):
        calls.append(1)
        raise RuntimeError("no")

    monkeypatch.setattr(sector_job, "run_once", boom)
    sector_job._run_loop()
    assert calls == [1] and not sector_job.running() and "k1" in sector_job._failed
    sector_job._failed.clear()


# ------------------------------------------------------------------ 7. serving
@pytest.fixture
def client():
    macro._sector_snapshot.cache_clear()
    macro._stored_sector.cache_clear()
    macro._missing_sector_table_warning_logged = False
    yield TestClient(app)
    macro._sector_snapshot.cache_clear()
    macro._stored_sector.cache_clear()


@pytest.fixture
def requested(monkeypatch):
    keys: list = []
    monkeypatch.setattr(sector_job, "request_update", lambda key=None: keys.append(key))
    return keys


BUNDLED = macro.SECTOR_SNAPSHOT_PATH


def test_the_bundled_page_is_served_without_a_database_or_a_stored_page(client, requested):
    assert client.get("/macro/sectors").content == BUNDLED.read_bytes() and requested == []


def test_the_bundled_page_is_served_until_a_stored_one_exists_and_an_update_is_requested(db_mode, client, requested):
    assert client.get("/macro/sectors").content == BUNDLED.read_bytes() and requested == []        # no archive: nothing to build
    archive_id = put_archive()
    assert client.get("/macro/sectors").content == BUNDLED.read_bytes()
    assert requested == [f"{archive_id}:{SV}:"]                                                      # stale (no page): heal


def test_the_newest_stored_page_is_served_and_a_current_key_asks_for_nothing(db_mode, client, requested):
    archive_id = put_archive()
    put_snapshot(f"{archive_id}:{SV}:", b'{"old":true}', T)
    put_snapshot(f"{archive_id}:{SV}:", b'{"universes":["newest"]}', T + M)
    response = client.get("/macro/sectors")
    assert response.status_code == 200 and response.content == b'{"universes":["newest"]}'
    assert response.headers["content-type"] == "application/json" and response.headers["cache-control"] == "no-cache"
    assert requested == []
    assert client.get("/macro/sectors", headers={"If-None-Match": "W/" + response.headers["etag"]}).status_code == 304


def test_a_differing_key_serves_the_stored_page_and_asks_for_one_update(db_mode, client, requested):
    archive_id = put_archive()
    put_snapshot(f"{archive_id}:{SV}:", b'{"stored":1}')
    put_pull(date(2026, 11, 18))                                                                       # a new pull: the key changed
    assert client.get("/macro/sectors").content == b'{"stored":1}'                                    # still the old page, never a wait
    assert len(requested) == 1 and requested[0].startswith(f"{archive_id}:{SV}:")


def test_missing_sector_tables_fall_back_to_the_bundled_page(tmp_path, monkeypatch, client, requested, caplog):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/empty.db")                              # enabled, but no tables
    assert client.get("/macro/sectors").content == BUNDLED.read_bytes()
    assert client.get("/macro/sectors").content == BUNDLED.read_bytes()
    assert requested == [] and sum("sector tables are missing" in r.message for r in caplog.records) == 1


def test_activity_reports_whether_a_sector_update_is_running(db_mode, client, monkeypatch):
    assert client.get("/macro/activity").json()["sector_running"] is False
    monkeypatch.setattr(sector_job, "_running", True)
    assert client.get("/macro/activity").json()["sector_running"] is True


def test_activity_without_a_database_says_no_sector_update_runs(client):
    assert client.get("/macro/activity").json()["sector_running"] is False
