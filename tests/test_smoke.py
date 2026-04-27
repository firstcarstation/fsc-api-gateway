def test_import_app():
    from app.main import app  # noqa: F401


def test_gateway_health():
    from fastapi.testclient import TestClient
    from app.main import app

    c = TestClient(app)
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
