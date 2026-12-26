from fastapi.testclient import TestClient

from demoapi import app


def test_contract(monkeypatch):
    monkeypatch.setenv("APP_ENV", "stg")
    monkeypatch.setenv("APP_REVISION", "test")
    with TestClient(app) as client:
        for path in ["/healthz", "/readyz"]:
            assert client.get(path).text == "ok"
        assert client.get("/").json()["environment"] == "stg"
        assert client.get("/version").text == "test"
        assert client.get("/missing").status_code == 404
