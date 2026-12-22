import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def client(url, tmp_path):
    return TestClient(create_app(Settings(database_url=url, static_dir=tmp_path / "none")))


def test_health_does_not_need_database(tmp_path):
    assert client("", tmp_path).get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("url", ["", "postgresql://u:secretpw@127.0.0.1:1/none"])
def test_ready_fails_closed_without_leaking_url(url, tmp_path):
    res = client(url, tmp_path).get("/ready")
    assert res.status_code == 503
    assert "secretpw" not in res.text


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_ready_with_database(tmp_path):
    res = client(os.environ["TEST_DATABASE_URL"], tmp_path).get("/ready")
    assert res.status_code == 200
