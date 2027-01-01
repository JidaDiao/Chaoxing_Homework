import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from web_panel import database, dependencies
from web_panel.main import app


@pytest.fixture
def panel(tmp_path, monkeypatch):
    """Empty per-test database with real authentication and configuration."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'panel.sqlite'}", connect_args={"check_same_thread": False}
    )
    factory = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr(dependencies, "SessionLocal", factory)
    monkeypatch.setenv("DATA_ROOT_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("IMAGE_CACHE_MAX_MB", raising=False)
    monkeypatch.delenv("IMAGE_CACHE_MAX_FILES", raising=False)
    database.Base.metadata.create_all(engine)
    try:
        with TestClient(app) as http:
            login = http.post("/token", data={"username": "tester", "password": "offline-test"})
            assert login.status_code == 200
            yield http
    finally:
        engine.dispose()
