import time
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app import macro_price_job as job
from app.db import get_engine, session
from app.jobrun import record_run
from app.macro_inputs import template_workbook
from app.main import app
from app.models import Base, JobRun
from app.routers import macro

UTC = timezone.utc
T = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
H = timedelta(hours=1)
BY = "Gunnar Balch"
NO_FACTSET = "No live FactSet pull uploaded: upload FactSet_CY_Pull.xlsx in the Macro Data dialog first."
OK = ["Downloading 250 constituent price histories...\n", "  chunk 1/3: 100 tickers\n", "  chunk 2/3: 100 tickers\n",
      "  chunk 3/3: 50 tickers\n", "  retry 1: 2 tickers came back empty\n", "  chunk 1/1: 2 tickers\n",
      "250 of 250 tickers have prices\n", "requested 250 tickers, wrote 250 rows\n"]


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test_macro_price_job.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


def _reset() -> None:
    job._running = job._pending = False
    job._pending_by = job._progress = job._requested_by = job._started_at = None
    job._trigger = "manual"


@pytest.fixture(autouse=True)
def fresh_state():
    """The module's in-process state is plain globals, so a test that leaves a run 'running' would leak it."""
    _reset()
    yield
    _reset()


@pytest.fixture
def inline(monkeypatch):
    """Overrides conftest's no_macro_price_job: the runner loop runs inline, in the caller's thread."""
    monkeypatch.setattr(job, "_spawn", lambda target: target())


class FakeProcess:
    def __init__(self, lines, code=0):
        self.stdout = iter(lines)
        self.returncode = code
        self.killed = False

    def wait(self):
        return self.returncode

    def kill(self):
        self.killed = True


class FakePopen:
    def __init__(self):
        self.calls: list[tuple[list, dict]] = []
        self.processes: list[FakeProcess] = []
        self.make = lambda: FakeProcess(OK)

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        process = self.make()
        self.processes.append(process)
        return process


@pytest.fixture
def popen(monkeypatch):
    fake = FakePopen()
    monkeypatch.setattr(job.subprocess, "Popen", fake)
    return fake


@pytest.fixture
def rebuilds(monkeypatch):
    calls: list = []
    monkeypatch.setattr(job, "request_rebuild", lambda key=None: calls.append(key))
    monkeypatch.setattr(job, "current_inputs_key", lambda: "SPY-KEY")
    return calls


def _runs() -> list[JobRun]:
    with session() as db:
        rows = db.scalars(select(JobRun).where(JobRun.job_name == job.JOB_NAME).order_by(JobRun.id)).all()
        db.expunge_all()
    return list(rows)


def _record(status: str, started_at: datetime, finished_at: datetime) -> None:
    """A finished macro_prices run, written straight to job_runs."""
    try:
        with record_run(job.JOB_NAME, started_at, now=finished_at):
            if status == "failure":
                raise RuntimeError("boom")
    except RuntimeError:
        pass


# --------------------------------------------------------------------------- runs


def test_a_successful_auto_run_is_recorded_and_asks_for_a_rebuild(db_mode, inline, popen, rebuilds):
    job.request_download("Ada", manual=False)

    runs = _runs()
    assert [(row.job_name, row.status) for row in runs] == [("macro_prices", "success")]
    assert runs[0].detail["result"] == "requested 250 tickers, wrote 250 rows"
    assert runs[0].detail["trigger"] == "upload"
    assert runs[0].detail["requested_by"] == "Ada"
    assert rebuilds == ["SPY-KEY"]
    status = job.price_job_status()
    assert status["state"] == "idle"
    assert status["finished_at"] is not None
    assert status["next_manual_at"] == status["finished_at"] + timedelta(hours=24)
    assert status["requested_by"] == "Ada"
    assert (status["phase"], status["chunk"], status["chunks"]) == (None, None, None)
    assert job._running is False


def test_the_subprocess_is_the_download_cli_started_from_the_backend_directory(db_mode, inline, popen, rebuilds):
    job.request_download("Ada", manual=True)

    argv, kwargs = popen.calls[0]
    assert argv[1:] == ["-u", "-m", "app.macro_price_download"]
    assert kwargs["cwd"] == job._BACKEND_DIR and (job._BACKEND_DIR / "app" / "macro_price_download.py").exists()
    assert kwargs["stderr"] == job.subprocess.STDOUT and kwargs["text"] is True
    assert _runs()[0].detail["trigger"] == "manual"


def test_progress_follows_the_chunk_lines_and_freezes_once_retries_begin(db_mode, inline, popen, rebuilds):
    seen: dict[str, dict] = {}

    def lines():
        for line in OK:
            yield line
            # Resumes when the consumer asks for the next line, so the line above has been processed.
            seen[line.strip()] = job.price_job_status()

    popen.make = lambda: FakeProcess(lines())

    job.request_download("Ada", manual=False)

    def progress(line):
        status = seen[line]
        return status["state"], status["phase"], status["chunk"], status["chunks"], status["requested_by"]

    assert progress("Downloading 250 constituent price histories...") == ("running", "downloading", None, None, "Ada")
    assert progress("chunk 2/3: 100 tickers") == ("running", "downloading", 2, 3, "Ada")
    assert progress("retry 1: 2 tickers came back empty") == ("running", "retrying", 3, 3, "Ada")
    assert progress("chunk 1/1: 2 tickers") == ("running", "retrying", 3, 3, "Ada")
    assert seen["chunk 2/3: 100 tickers"]["started_at"] is not None


def test_a_failed_run_is_recorded_without_a_rebuild(db_mode, inline, popen, rebuilds):
    popen.make = lambda: FakeProcess(["Downloading 0 constituent price histories...\n", NO_FACTSET + "\n"], code=1)

    job.request_download("Ada", manual=False)

    runs = _runs()
    assert [row.status for row in runs] == ["failure"]
    assert runs[0].detail["returncode"] == 1
    status = job.price_job_status()
    assert status["state"] == "failed"
    assert status["error"] == NO_FACTSET
    assert status["next_manual_at"] is None
    assert rebuilds == []
    assert job._running is False


def test_a_run_that_priced_fewer_than_half_its_tickers_is_a_failure_without_a_rebuild(db_mode, inline, popen, rebuilds):
    popen.make = lambda: FakeProcess(["210 of 210 tickers requested\n", "requested 210 tickers, wrote 11 rows\n"])

    job.request_download("Ada", manual=False)

    runs = _runs()
    assert [row.status for row in runs] == ["failure"]
    assert "Only 11 of 210 tickers came back from Yahoo" in runs[0].detail["error"]["message"]
    assert runs[0].detail["result"] == "requested 210 tickers, wrote 11 rows"
    assert rebuilds == []
    status = job.price_job_status()
    assert status["state"] == "failed"
    assert status["next_manual_at"] is None
    assert status["error"] == ("Only 11 of 210 tickers came back from Yahoo, so this run counts as failed and can be "
                               "retried now. The prices that did arrive were saved.")


def test_a_run_that_priced_exactly_half_its_tickers_is_still_a_success(db_mode, inline, popen, rebuilds):
    popen.make = lambda: FakeProcess(["requested 210 tickers, wrote 105 rows\n"])

    job.request_download("Ada", manual=False)

    assert [row.status for row in _runs()] == ["success"]
    assert rebuilds == ["SPY-KEY"]
    assert job.price_job_status()["state"] == "idle"


def test_a_result_line_the_rule_cannot_read_is_left_a_success(db_mode, inline, popen, rebuilds):
    popen.make = lambda: FakeProcess(["done\n"])

    job.request_download("Ada", manual=False)

    assert [row.status for row in _runs()] == ["success"]


def test_a_long_failed_output_still_ends_with_its_last_line_in_the_error(db_mode, inline, popen, rebuilds):
    output = [f"  chunk {i}/30: 100 tickers\n" for i in range(1, 31)] + ["RuntimeError: Yahoo said no\n"]
    popen.make = lambda: FakeProcess(output, code=1)

    job.request_download("Ada", manual=False)

    message = _runs()[0].detail["error"]["message"]
    assert len(message) <= 500
    assert message.splitlines()[-1] == "RuntimeError: Yahoo said no"
    assert job.price_job_status()["error"] == "RuntimeError: Yahoo said no"


def test_a_run_that_began_and_never_finished_is_interrupted(db_mode):
    job._set_state(job.STATE_KEY, T)

    status = job.price_job_status()

    assert status["state"] == "interrupted"
    assert status["error"] == "The last download stopped before it finished (the server restarted). Start it again."
    assert status["started_at"] == T
    assert status["finished_at"] is None


def test_a_recorded_run_is_not_interrupted_but_a_later_marker_is(db_mode):
    _record("success", T, T + timedelta(minutes=8))
    job._set_state(job.STATE_KEY, T)
    assert job.price_job_status()["state"] == "idle"

    job._set_state(job.STATE_KEY, T + 2 * H)
    status = job.price_job_status()
    assert status["state"] == "interrupted" and status["started_at"] == T + 2 * H
    assert status["finished_at"] == T + timedelta(minutes=8)


def test_no_runs_ever_is_idle_with_nothing_filled_in(db_mode):
    assert job.price_job_status() == {
        "state": "idle", "phase": None, "chunk": None, "chunks": None, "started_at": None, "finished_at": None,
        "error": None, "requested_by": None, "next_manual_at": None}


# --------------------------------------------------------------------------- requests


def test_the_manual_download_is_refused_for_24_hours_after_a_success(db_mode, inline, popen, rebuilds):
    job.request_download("Ada", manual=False)
    finished = job.price_job_status()["finished_at"]

    with pytest.raises(job.PriceJobCooldown) as refused:
        job.request_download("Ada", manual=True, now=finished + H)
    assert refused.value.unlocks_at == finished + timedelta(hours=24)
    assert str(refused.value) == (
        f"Prices were downloaded recently. The next manual download is allowed at {finished + timedelta(hours=24):%Y-%m-%dT%H:%M:%S.%f}+00:00.")
    assert len(popen.calls) == 1

    job.request_download("Ada", manual=True, now=finished + timedelta(hours=24, seconds=1))
    assert len(popen.calls) == 2
    assert [row.detail["trigger"] for row in _runs()] == ["upload", "manual"]


def test_a_failed_run_does_not_lock_the_manual_download(db_mode, inline, popen, rebuilds):
    popen.make = lambda: FakeProcess(["boom\n"], code=1)
    job.request_download("Ada", manual=False)
    assert job.price_job_status()["state"] == "failed"

    popen.make = lambda: FakeProcess(OK)
    job.request_download("Ada", manual=True)

    assert len(popen.calls) == 2
    assert job.price_job_status()["state"] == "idle"


def test_an_automatic_request_ignores_the_cooldown(db_mode, inline, popen, rebuilds):
    job.request_download("Ada", manual=False)
    assert len(popen.calls) == 1

    job.request_download("Ada", manual=False)

    assert len(popen.calls) == 2


def test_requests_during_a_run_cause_exactly_one_more_run(db_mode, inline, popen, rebuilds):
    def first_run():
        yield OK[0]
        job.request_download("Bo", manual=False)  # arrive while it runs
        job.request_download("Cy", manual=False)
        assert job.price_job_status()["state"] == "running"
        yield from OK[1:]

    makers = iter([lambda: FakeProcess(first_run()), lambda: FakeProcess(OK)])
    popen.make = lambda: next(makers)()

    job.request_download("Ada", manual=False)

    assert len(popen.calls) == 2  # the first run and ONE follow-up, not three
    runs = _runs()
    assert [row.status for row in runs] == ["success", "success"]
    assert [row.detail["requested_by"] for row in runs] == ["Ada", "Cy"]  # the follow-up carries the latest requester
    assert [row.detail["trigger"] for row in runs] == ["upload", "upload"]
    assert rebuilds == ["SPY-KEY", "SPY-KEY"]
    assert job._running is False and job._pending is False


def test_the_manual_download_is_refused_while_one_runs(db_mode):
    job._running = True

    with pytest.raises(job.PriceJobRunning):
        job.request_download("Ada", manual=True)


def test_an_automatic_request_while_running_only_remembers_one_follow_up(db_mode, no_macro_price_job):
    job._running = True

    job.request_download("Ada", manual=False)
    job.request_download("Bo", manual=False)

    assert no_macro_price_job == []  # nothing started: the running loop will pick it up
    assert job._pending is True and job._pending_by == "Bo"


def test_a_failed_run_does_not_stop_the_runner_from_taking_the_follow_up(db_mode, inline, popen, rebuilds):
    def failing():
        yield "starting\n"
        job.request_download("Bo", manual=False)
        yield "Traceback...\n"

    makers = iter([lambda: FakeProcess(failing(), code=1), lambda: FakeProcess(OK)])
    popen.make = lambda: next(makers)()

    job.request_download("Ada", manual=False)

    assert [row.status for row in _runs()] == ["failure", "success"]
    assert rebuilds == ["SPY-KEY"]  # only the successful run asks for one


def test_no_rebuild_is_requested_while_a_slot_has_no_live_upload(db_mode, inline, popen, monkeypatch):
    calls: list = []
    monkeypatch.setattr(job, "request_rebuild", lambda key=None: calls.append(key))
    monkeypatch.setattr(job, "current_inputs_key", lambda: None)

    job.request_download("Ada", manual=False)

    assert [row.status for row in _runs()] == ["success"]
    assert calls == []


@pytest.mark.parametrize("silent", [False, True], ids=["keeps-talking", "goes-silent"])
def test_a_download_past_the_deadline_is_killed_and_recorded_as_a_failure(db_mode, inline, popen, rebuilds,
                                                                          monkeypatch, silent):
    monkeypatch.setattr(job, "WORKER_TIMEOUT_S", 0.05)
    process = FakeProcess([])

    def lines():
        if not silent:
            while not process.killed:
                yield "  chunk 1/3: 100 tickers\n"
                time.sleep(0.01)
        while not process.killed:  # no output at all: only the timer can end this
            time.sleep(0.005)

    process.stdout = lines()
    popen.make = lambda: process

    job.request_download("Ada", manual=False)

    assert process.killed
    runs = _runs()
    assert [row.status for row in runs] == ["failure"]
    assert "did not finish within" in runs[0].detail["error"]["message"]
    assert job.price_job_status()["state"] == "failed"
    assert rebuilds == []
    assert job._running is False


# --------------------------------------------------------------------------- API


@pytest.fixture
def client():
    return TestClient(app)


def _idle_activity():
    return {"prices": {"state": "idle", "phase": None, "chunk": None, "chunks": None, "started_at": None,
                       "finished_at": None, "error": None, "requested_by": None, "next_manual_at": None},
            "rebuild_running": False, "sector_running": False}


def test_activity_without_a_database_is_idle_not_an_error(client):
    response = client.get("/macro/activity")

    assert response.status_code == 200
    assert response.json() == _idle_activity()


def test_activity_with_a_database_has_the_same_shape(db_mode, client):
    response = client.get("/macro/activity")

    assert response.status_code == 200
    assert response.json() == _idle_activity()


def test_activity_reports_a_running_download_and_a_running_rebuild(db_mode, client, monkeypatch):
    job._running = True
    job._progress = ("downloading", 4, 18)
    job._requested_by = "Ada"
    job._started_at = T
    monkeypatch.setattr(job.macro_build, "rebuild_running", lambda: True)

    body = client.get("/macro/activity").json()

    assert body["rebuild_running"] is True
    assert body["prices"] | {"started_at": None} == _idle_activity()["prices"] | {
        "state": "running", "phase": "downloading", "chunk": 4, "chunks": 18, "requested_by": "Ada",
        "started_at": None}
    assert body["prices"]["started_at"] == "2026-12-02T12:00:00Z"


def test_the_download_button_starts_a_job_and_a_second_press_is_refused(db_mode, client, no_macro_price_job):
    response = client.post("/macro/prices/download", params={"requested_by": "Ada"})

    assert response.status_code == 202
    assert response.json()["prices"]["state"] == "running"
    assert response.json()["prices"]["requested_by"] == "Ada"
    assert len(no_macro_price_job) == 1

    again = client.post("/macro/prices/download", params={"requested_by": "Ada"})

    assert again.status_code == 409
    assert again.json()["detail"] == {"message": "A price download is already running."}
    assert len(no_macro_price_job) == 1


def test_the_download_button_needs_a_name(db_mode, client, no_macro_price_job):
    response = client.post("/macro/prices/download", params={"requested_by": " "})

    assert response.status_code == 400
    assert no_macro_price_job == []


def test_the_download_button_needs_a_database(client, no_macro_price_job):
    assert client.post("/macro/prices/download", params={"requested_by": "Ada"}).status_code == 503
    assert no_macro_price_job == []


def test_the_download_button_is_locked_for_24_hours_after_a_success(db_mode, client, no_macro_price_job, monkeypatch):
    _record("success", T, T + timedelta(minutes=8))
    monkeypatch.setattr(macro, "_now", lambda: T + 2 * H)

    response = client.post("/macro/prices/download", params={"requested_by": "Ada"})

    assert response.status_code == 429
    detail = response.json()["detail"]
    assert detail["unlocks_at"] == (T + timedelta(minutes=8, hours=24)).isoformat()
    assert detail["message"].startswith("Prices were downloaded recently.")
    assert no_macro_price_job == []

    monkeypatch.setattr(macro, "_now", lambda: T + timedelta(minutes=8, hours=24, seconds=1))
    assert client.post("/macro/prices/download", params={"requested_by": "Ada"}).status_code == 202


def test_data_status_includes_the_price_job(db_mode, client):
    body = client.get("/macro/data").json()

    assert body["price_job"] == _idle_activity()["prices"]


@pytest.fixture(scope="module")
def factset():
    return template_workbook("factset")


def _variant(content: bytes, n: int) -> bytes:
    """A valid workbook whose bytes differ per n."""
    book = load_workbook(BytesIO(content))
    book.create_sheet("Notes")["A1"] = f"variant {n}"
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def test_a_factset_upload_and_a_factset_revert_ask_for_a_download_and_other_slots_do_not(
        db_mode, client, factset, monkeypatch):
    requests: list = []
    monkeypatch.setattr(job, "request_download", lambda name, *, manual, now=None: requests.append((name, manual)))
    monkeypatch.setattr(macro, "request_rebuild", lambda key=None: None)

    def upload(slot, body):
        return client.post(f"/macro/slots/{slot}", params={"uploaded_by": f"  {BY} ", "filename": "x.xlsx"}, content=body)

    assert upload("pmis", template_workbook("pmis")).status_code == 201
    assert requests == []

    assert upload("factset", factset).status_code == 201
    assert requests == [(BY, False)]

    assert upload("factset", _variant(factset, 2)).status_code == 201
    assert client.post("/macro/slots/factset/revert", params={"reverted_by": "Ada"}).status_code == 200
    assert requests == [(BY, False), (BY, False), ("Ada", False)]

    assert client.post("/macro/slots/pmis/revert", params={"reverted_by": "Ada"}).status_code == 409
    assert len(requests) == 3


def test_a_failure_to_start_the_download_does_not_fail_the_upload(db_mode, client, factset, monkeypatch):
    def refuse(name, *, manual, now=None):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(job, "request_download", refuse)
    monkeypatch.setattr(macro, "request_rebuild", lambda key=None: None)

    response = client.post("/macro/slots/factset", params={"uploaded_by": BY, "filename": "x.xlsx"}, content=factset)

    assert response.status_code == 201
    assert client.get("/macro/data").json()["slots_filled"] == 1


def test_a_factset_upload_starts_the_job_through_the_conftest_stub(db_mode, client, factset, monkeypatch,
                                                                    no_macro_price_job):
    monkeypatch.setattr(macro, "request_rebuild", lambda key=None: None)

    client.post("/macro/slots/factset", params={"uploaded_by": BY, "filename": "x.xlsx"}, content=factset)

    assert no_macro_price_job == [job._run_loop]
    assert job.price_job_status()["state"] == "running"


# Ordered pair: the first leaves a run "started" through the conftest stub, the second checks the stub's
# fixture put _running back. (This file's own fresh_state fixture also resets it, so the pair only
# demonstrates the conftest behaviour for files that don't.)


def test_a_request_under_the_conftest_stub_leaves_the_job_running_inside_that_test(db_mode):
    job.request_download("x", manual=False)

    assert job._running is True


def test_the_conftest_stub_does_not_leak_running_into_the_next_test(db_mode):
    assert job._running is False
