from fastapi.testclient import TestClient

from newsreader.identity import COOKIE
from newsreader.main import create_app


def test_session_scope_csrf_and_logout(tmp_path):
    app = create_app(tmp_path, auto_start=False)
    client = TestClient(app)
    login = {"username": "admin", "password": "test-admin-password"}
    assert client.get("/api/newsreader/reports").status_code == 401
    assert client.post("/api/auth/login", json=login).status_code == 403
    headers = {"x-onei-client": "1"}
    assert client.post("/api/auth/login", headers={**headers, "origin": "https://other.test"}, json=login).status_code == 403
    response = client.post("/api/auth/login", headers=headers, json=login)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    token = client.cookies[COOKIE]
    assert client.get("/api/newsreader/reports").status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    client.cookies.set(COOKIE, token)
    assert client.get("/api/newsreader/reports").status_code == 401
