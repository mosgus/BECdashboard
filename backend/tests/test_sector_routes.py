import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import sector_job, sector_store
from app.db import get_engine, session
from app.heavy_jobs import HeavyBusy, heavy_slot
from app.macro_store import MAX_UPLOAD_BYTES
from app.main import app
from app.models import Base, JobRun, SectorSnapshot
from app.routers import macro
from app.sector_inputs import ARCHIVE_DATE
from tests.sector_fixtures import pull as workbook_pull
from tests.test_sector_store import good_pull

UTC = timezone.utc
d = datetime
BY = "Gunnar"
FORMULA_MESSAGE = ("This weekly pull still contains formulas. At the Bloomberg terminal, refresh it, then save a values copy "
                   "(File > Save As, then Paste Values on each tab) and upload that.")


@pytest.fixture
def db_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test_sector_routes.db")
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield engine


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def updates(monkeypatch):
    """The calls made to request_update (the conftest guard already stops a real thread)."""
    calls: list = []
    monkeypatch.setattr(sector_job, "request_update", lambda key=None: calls.append(key))
    return calls


def upload(client, content: bytes, by: str = BY, filename: str = "Sector_Theme_Update_2026-11-18_values.xlsx", headers=None):
    return client.post("/macro/sectors/pulls", params={"uploaded_by": by, "filename": filename}, content=content, headers=headers)


def stored_pull(pulled: datetime, minutes_ago: int = 10) -> None:
    """A pull stored straight through the store (a child parse), as if uploaded `minutes_ago` minutes ago."""
    sector_store.store_pull("earlier.xlsx", good_pull(pulled), BY, datetime.now(UTC) - timedelta(minutes=minutes_ago))


def pull_count(client) -> int:
    return len(client.get("/macro/sectors/data").json()["pulls"])


# ------------------------------------------------------------------ 1. status
def test_status_without_a_database_is_503(client):
    response = client.get("/macro/sectors/data")
    assert response.status_code == 503 and response.json()["detail"] == "No database configured"


def test_status_with_an_archive_and_one_pull(db_mode, client):
    sector_store.store_archive(b"ARCHIVE", BY, datetime.now(UTC))
    stored_pull(d(2026, 11, 18))

    response = client.get("/macro/sectors/data")

    assert response.status_code == 200
    body = response.json()
    assert body["archive"]["loaded_by"] == BY and body["archive"]["size_bytes"] == 7
    [pull] = body["pulls"]
    assert (pull["pulled"], pull["starts"], pull["uploaded_by"], pull["deleted_at"]) == ("2026-11-18", "2026-07-21", BY, None)
    assert body["gate"]["allowed"] is True and body["gate"]["opens_window"] is False and body["gate"]["window_closes_at"] is not None
    assert body["serving"] == "snapshot_file" and body["snapshot_built_at"] is None
    assert body["update_running"] is False and body["last_update"] is None


def test_status_reports_the_stored_page_the_last_run_and_a_running_update(db_mode, client, monkeypatch):
    built = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    with session() as db:
        db.add(SectorSnapshot(built_at=built, inputs_key="k", body=b"{}"))
        db.add(JobRun(job_name="sector_update", started_at=built, finished_at=built, status="success", duration_ms=1,
                      detail={"result": "folded 1"}))
        db.add(JobRun(job_name="macro_rebuild", started_at=built + timedelta(hours=1), finished_at=None, status="failure",
                      duration_ms=1, detail={}))                                       # another job's run is not ours
    monkeypatch.setattr(sector_job, "_running", True)

    body = client.get("/macro/sectors/data").json()

    assert body["serving"] == "uploads" and body["snapshot_built_at"].startswith("2026-12-03T09:00")
    assert body["last_update"]["status"] == "success" and body["last_update"]["result"] == "folded 1"
    assert body["update_running"] is True and body["archive"] is None and body["pulls"] == []


# ------------------------------------------------------------------ 2. upload
def test_an_upload_is_stored_listed_and_triggers_one_update(db_mode, client, updates):
    response = upload(client, good_pull(d(2026, 11, 18)))

    assert response.status_code == 201
    body = response.json()
    assert [(p["pulled"], p["filename"], p["uploaded_by"]) for p in body["pulls"]] == [
        ("2026-11-18", "Sector_Theme_Update_2026-11-18_values.xlsx", BY)]
    assert body["gate"]["allowed"] and not body["gate"]["opens_window"]                 # this upload opened the window
    assert updates == [None]                                                             # one request, without a key check
    assert pull_count(client) == 1


# ------------------------------------------------------------------ 3. upload errors
def test_a_blank_signature_is_400(db_mode, client, updates):
    response = upload(client, good_pull(d(2026, 11, 18)), by="   ")
    assert response.status_code == 400 and response.json()["detail"] == "The name must be 1 to 60 characters."
    assert updates == [] and pull_count(client) == 0


def test_an_overstated_content_length_is_413_before_the_body_is_read(db_mode, client, updates):
    response = upload(client, b"x", headers={"Content-Length": str(MAX_UPLOAD_BYTES + 1)})
    assert response.status_code == 413 and response.json()["detail"] == "The file is larger than 20 MB."
    assert updates == []


def test_a_workbook_with_formulas_is_422_with_the_formula_message(db_mode, client, updates):
    response = upload(client, workbook_pull(sheets={"Price (BDH)": [["=SUM(1,2)"]]}))
    assert response.status_code == 422 and response.json()["detail"] == FORMULA_MESSAGE
    assert updates == [] and pull_count(client) == 0


def test_a_second_pull_for_the_same_date_is_409(db_mode, client, updates):
    assert upload(client, good_pull(d(2026, 11, 18))).status_code == 201
    updates.clear()
    response = upload(client, good_pull(d(2026, 11, 18), bump=1.0))
    assert response.status_code == 409
    assert response.json()["detail"] == "A pull for 18 Nov 2026 is already stored. Delete it first if this one replaces it."
    assert updates == [] and pull_count(client) == 1


def test_a_gap_in_the_history_is_422_with_the_gap_message(db_mode, client, updates):
    response = upload(client, good_pull(d(2027, 1, 15), starts=d(2026, 12, 1)))
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Gap in the sector history: this pull starts 01 Dec 2026, but the history before it ends 11 Nov 2026. "
        "In the Bloomberg refresh workbook set Settings!B2 (look-back days) to 79 or more, refresh at the terminal, "
        "and save the values copy again.")
    assert (date(2027, 1, 15) - ARCHIVE_DATE.date()).days + 14 == 79 and updates == []


def test_a_locked_gate_is_429_with_when_it_opens(db_mode, client, updates):
    opened = datetime.now(UTC) - timedelta(hours=2)                                     # past the 1 h window, inside the 24 h lock
    sector_store.store_pull("a.xlsx", good_pull(d(2026, 11, 18)), BY, opened)

    response = upload(client, good_pull(d(2026, 11, 30)))

    assert response.status_code == 429
    detail = response.json()["detail"]
    assert detail["unlocks_at"] == (opened + timedelta(hours=24)).isoformat() and "locked until" in detail["message"]
    assert updates == [] and pull_count(client) == 1


def test_an_unreadable_file_is_422(db_mode, client, updates):
    response = upload(client, b"this is not a workbook")
    assert response.status_code == 422 and "not a readable .xlsx" in response.json()["detail"]
    assert updates == []


# ------------------------------------------------------------------ 4. busy
BUSY = {"message": "The server is busy updating data. Try again in a few minutes."}


def test_a_busy_slot_refuses_an_upload_after_the_wait_and_stores_nothing(db_mode, client, updates, monkeypatch):
    monkeypatch.setattr(sector_store, "INGEST_WAIT_S", 0.1)
    held, release = threading.Event(), threading.Event()

    def other_job():
        with heavy_slot("macro_rebuild"):
            held.set()
            release.wait(10)

    thread = threading.Thread(target=other_job)
    thread.start()
    held.wait(5)
    try:
        response = upload(client, good_pull(d(2026, 11, 18)))
    finally:
        release.set()
        thread.join(5)

    assert response.status_code == 503 and response.json()["detail"] == BUSY
    assert updates == [] and pull_count(client) == 0


def test_heavy_busy_from_the_store_is_503(db_mode, client, updates, monkeypatch):
    @contextmanager
    def busy(name, timeout_s=None):
        raise HeavyBusy("sector_update holds the heavy-job slot")
        yield

    monkeypatch.setattr(sector_store, "heavy_slot", busy)
    response = upload(client, good_pull(d(2026, 11, 18)))
    assert response.status_code == 503 and response.json()["detail"] == BUSY and pull_count(client) == 0


# ------------------------------------------------------------------ 5. delete
def test_delete_newest_marks_the_pull_and_triggers_an_update(db_mode, client, updates):
    stored_pull(d(2026, 11, 18))

    response = client.post("/macro/sectors/pulls/delete-newest", params={"deleted_by": BY})

    assert response.status_code == 200
    [pull] = response.json()["pulls"]
    assert pull["deleted_by"] == BY and pull["deleted_at"] is not None
    assert updates == [None]

    again = client.post("/macro/sectors/pulls/delete-newest", params={"deleted_by": BY})
    assert again.status_code == 409 and again.json()["detail"] == "There is no weekly pull to delete."
    assert updates == [None]                                                             # the refusal asked for nothing


def test_delete_is_never_gated_even_while_uploads_are_locked(db_mode, client, updates):
    sector_store.store_pull("a.xlsx", good_pull(d(2026, 11, 18)), BY, datetime.now(UTC) - timedelta(hours=3))
    assert client.get("/macro/sectors/data").json()["gate"]["allowed"] is False
    assert client.post("/macro/sectors/pulls/delete-newest", params={"deleted_by": BY}).status_code == 200


def test_delete_with_a_blank_signature_is_400(db_mode, client, updates):
    stored_pull(d(2026, 11, 18))
    response = client.post("/macro/sectors/pulls/delete-newest", params={"deleted_by": " "})
    assert response.status_code == 400 and updates == []
    assert client.get("/macro/sectors/data").json()["pulls"][0]["deleted_at"] is None


def test_the_data_routes_need_a_database(client, updates):
    assert upload(client, b"x").status_code == 503
    assert client.post("/macro/sectors/pulls/delete-newest", params={"deleted_by": BY}).status_code == 503
    assert updates == []


# ------------------------------------------------------------------ 6. template
def test_the_template_is_his_workbook_as_an_attachment(client):
    response = client.get("/macro/sectors/template")                                    # no database needed
    assert response.status_code == 200
    assert response.headers["content-type"] == macro.XLSX_MEDIA_TYPE
    assert response.headers["content-disposition"] == 'attachment; filename="Sector_Theme_Update.xlsx"'
    assert response.content == macro.SECTOR_TEMPLATE_PATH.read_bytes() and len(response.content) > 10_000


def test_the_template_is_served_with_a_database_too(db_mode, client):
    assert client.get("/macro/sectors/template").content == macro.SECTOR_TEMPLATE_PATH.read_bytes()


def test_a_missing_template_file_is_503(client, tmp_path, monkeypatch):
    monkeypatch.setattr(macro, "SECTOR_TEMPLATE_PATH", tmp_path / "missing.xlsx")
    assert client.get("/macro/sectors/template").status_code == 503


# ------------------------------------------------------------------ 7. the slot is taken for the parse
def test_a_successful_upload_takes_the_slot_for_its_parse_once(db_mode, client, updates, monkeypatch):
    names: list = []

    @contextmanager
    def record(name, timeout_s=None):
        names.append((name, timeout_s))
        yield

    monkeypatch.setattr(sector_store, "heavy_slot", record)
    assert upload(client, good_pull(d(2026, 11, 18))).status_code == 201
    assert names == [("sector_ingest", 60)]


def test_a_refused_upload_asks_for_the_slot_only_after_the_gate(db_mode, client, updates, monkeypatch):
    sector_store.store_pull("a.xlsx", good_pull(d(2026, 11, 18)), BY, datetime.now(UTC) - timedelta(hours=2))
    names: list = []

    @contextmanager
    def record(name, timeout_s=None):
        names.append(name)
        yield

    monkeypatch.setattr(sector_store, "heavy_slot", record)
    assert upload(client, good_pull(d(2026, 11, 30))).status_code == 429
    assert names == []                                                                   # a locked upload never waits for the slot
