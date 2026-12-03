import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import macro


@pytest.fixture
def client():
    macro._sector_snapshot.cache_clear()
    yield TestClient(app)
    macro._sector_snapshot.cache_clear()


def test_sectors_serves_the_fixed_snapshot(client):
    response = client.get("/macro/sectors")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["etag"].startswith('"')
    assert response.headers["cache-control"] == "no-cache"
    body = response.json()
    assert [u["key"] for u in body["universes"]] == ["Sectors", "Baskets"]
    assert response.content == macro.SECTOR_SNAPSHOT_PATH.read_bytes()  # the stored bytes, not re-serialised
    assert body["generated_at"]


def test_sectors_returns_304_when_the_etag_matches(client):
    etag = client.get("/macro/sectors").headers["etag"]

    strong = client.get("/macro/sectors", headers={"If-None-Match": etag})
    weak = client.get("/macro/sectors", headers={"If-None-Match": "W/" + etag})

    assert strong.status_code == 304
    assert strong.content == b""
    assert strong.headers["etag"] == etag
    assert weak.status_code == 304


def test_sectors_returns_503_when_the_snapshot_is_missing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(macro, "SECTOR_SNAPSHOT_PATH", tmp_path / "missing.json")
    macro._sector_snapshot.cache_clear()

    response = client.get("/macro/sectors")

    assert response.status_code == 503
    assert response.json() == {"detail": "Sector snapshot not found"}
