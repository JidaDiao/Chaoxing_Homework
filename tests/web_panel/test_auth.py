from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from web_panel import dependencies, security_utils
from web_panel.main import app


def test_login_and_token():
    with TestClient(app) as client:
        for path in (
            "/configs/",
            "/auth/me",
            "/tasks/fake/logs",
            "/data/courses",
            "/courses",
            "/dashboard",
            "/tasks/fake",
        ):
            assert client.get(path).status_code == 401
        assert client.post("/token", data={"username": "tester", "password": "bad"}).status_code == 401
        response = client.post("/token", data={"username": "tester", "password": "offline-test"})
        assert response.json()["token_type"] == "bearer"
        cookie = response.headers["set-cookie"].lower()
        assert all(flag in cookie for flag in ("httponly", "samesite=lax", "path=/"))
        assert client.get("/auth/me").json() == {"username": "tester", "auth_disabled": False}
        assert client.get("/configs/").status_code == 200
        assert client.post("/auth/logout").json() == {"ok": True}
        assert client.get("/auth/me").status_code == 401
        token = response.json()["access_token"]
        assert client.get("/configs/", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        for bad in (
            "invalid",
            security_utils.create_access_token({"sub": "tester"}, timedelta(seconds=-8)),
            security_utils.create_access_token({"sub": "unknown"}),
            jwt.encode({"sub": "tester"}, dependencies.SECRET_KEY, algorithm="HS256"),
        ):
            assert client.get("/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


@pytest.mark.parametrize("host", ["localhost", "::1", "127.0.0.1", "192.0.2.3"])
def test_bypass_only_direct_loopback(monkeypatch, host):
    monkeypatch.setenv("DISABLE_AUTH", "true")
    with TestClient(app, client=(host, 1234)) as client:
        me = client.get("/auth/me")
        if host == "192.0.2.3":
            assert me.status_code == 401
        else:
            assert me.json()["auth_disabled"] is True
        for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP"):
            assert client.get("/configs/", headers={header: "127.0.0.1"}).status_code == 401
