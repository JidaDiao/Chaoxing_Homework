import json

import pytest
from sqlalchemy import text

from web_panel import crud, database
from web_panel.config_provider import config_provider


@pytest.mark.parametrize("key", ["api_key", "password"])
def test_config_workflow(client, key):
    def put(value):
        response = client.put("/configs/", json=[{"key": key, "value": value}])
        assert response.status_code == 200
        return response.json()[0]

    def raw():
        with database.engine.connect() as connection:
            return connection.scalar(text("SELECT value FROM configs WHERE key=:key"), {"key": key})

    with database.engine.begin() as conn:
        conn.execute(
            text("UPDATE configs SET value=:v WHERE key=:key"), {"key": key, "v": json.dumps("legacy")}
        )
    assert config_provider.get(key) == "legacy"
    item = put("new_secret_key")
    assert item["value"] == "********" and item["configured"] and item["is_secret"]
    encrypted = raw()
    assert "new_secret_key" not in encrypted
    assert config_provider.get(key) == "new_secret_key"
    assert put("********") == item and raw() == encrypted
    configs = client.get("/configs/").json()
    assert item in configs[item["group"]]
    assert any(c["key"] == "write_grading_comments" and c["value"] is True for c in configs["Grading"])
    assert put("")["value"] == ""
    assert not put("********")["configured"]
    assert config_provider.get(key) == ""


def test_session_encryption(client):
    with database.SessionLocal() as db:
        user = crud.get_user(db, "tester")
        cookies = [{"name": "session", "value": "private-cookie"}]
        row = crud.upsert_chaoxing_session(db, user.id, "password", cookies, "active")
        assert "private-cookie" not in row.cookies_json
        assert crud.session_cookies(row) == cookies
        row.cookies_json = json.dumps(cookies)
        db.commit()
        assert crud.session_cookies(row) == cookies
        crud.upsert_chaoxing_session(db, user.id, "password", cookies, "active")
        assert "private-cookie" not in row.cookies_json
        assert db.scalar(text("PRAGMA busy_timeout")) >= 5000


def test_invalid_config_batch_does_not_partially_save(client):
    before = config_provider.get("write_grading_comments")
    response = client.put(
        "/configs/",
        json=[
            {"key": "write_grading_comments", "value": not before},
            {"key": "api_key", "value": {"key": "bad"}},
        ],
    )
    assert response.status_code == 422
    assert config_provider.get("write_grading_comments") == before
