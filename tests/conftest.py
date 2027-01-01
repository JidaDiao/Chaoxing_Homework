"""Install isolated paths before any application import or database connection."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_sandbox = tempfile.TemporaryDirectory(prefix="chaoxing-tests-")
sandbox = Path(_sandbox.name)
os.environ.update(
    FASTAPI_TESTING="1",
    DATABASE_URL=f"sqlite:///{sandbox / 'test.sqlite'}",
    WEB_PANEL_DATA_DIR=str(sandbox / "keys"),
    DATA_ROOT_DIR=str(sandbox / "data"),
    LOG_DIR=str(sandbox / "logs"),
    DISABLE_AUTH="false",
    ADMIN_USER="tester",
    ADMIN_PASSWORD="offline-test",
    API_KEY="",
    PASSWORD="",
    PHONENUMBER="",
    COURSE_URLS="",
)
for key in ("SECRET_KEY", "ENCRYPTION_KEY"):
    os.environ.pop(key, None)


@pytest.fixture(autouse=True)
def isolated_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from web_panel.main import app

    with TestClient(app) as test_client:
        response = test_client.post("/token", data={"username": "tester", "password": "offline-test"})
        assert response.status_code == 200
        yield test_client
