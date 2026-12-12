import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from manage import import_onei
from newsreader.identity import password_hash
from newsreader.main import create_app


def test_import_keeps_report_data_and_prevents_account_id_reuse(tmp_path):
    source = tmp_path / "onei"
    archive = source / "newsreader" / "reports.archive"
    archive.mkdir(parents=True)
    (archive / "capture").write_bytes(b"archived report")
    reports = archive.with_name("reports.sqlite")
    with closing(sqlite3.connect(reports)) as database, database:
        database.execute("CREATE TABLE migration_probe (title TEXT)")
        database.execute("INSERT INTO migration_probe VALUES ('retained report')")

    salt = b"fixture-only-salt"
    password = "test-import-password"
    with closing(sqlite3.connect(source / "shell.sqlite")) as database, database:
        database.executescript("""
            CREATE TABLE user (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, name TEXT,
                salt BLOB, hash BLOB, is_admin INTEGER, active INTEGER
            );
            CREATE TABLE app_access (user_id INTEGER, app_id TEXT);
        """)
        for user_id, name, admin, active in (
            (3, "editor", 1, 1), (7, "reader", 0, 1), (8, "outsider", 0, 1), (9, "retired", 0, 0), (12, "deleted", 0, 1),
        ):
            database.execute("INSERT INTO user VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (user_id, name, name, salt, password_hash(password, salt), admin, active))
        database.execute("INSERT INTO app_access VALUES (7, 'newsreader'), (9, 'newsreader')")
        database.execute("DELETE FROM user WHERE id=12")

    destination = tmp_path / "irannews"
    assert import_onei(source, destination) == 2
    with pytest.raises(FileExistsError):
        import_onei(source, destination)
    assert (destination / "newsreader" / "reports.archive" / "capture").read_bytes() == b"archived report"
    with closing(sqlite3.connect(destination / "newsreader" / "reports.sqlite")) as database:
        assert database.execute("SELECT title FROM migration_probe").fetchone() == ("retained report",)

    client = TestClient(create_app(destination, auto_start=False), headers={"x-onei-client": "1"})
    for name in ("outsider", "retired"):
        assert client.post("/api/auth/login", json={"username": name, "password": password}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "reader", "password": password}).json()["id"] == 7
    assert client.post("/api/auth/login", json={"username": "editor", "password": password}).json()["id"] == 3
    assert client.post("/api/auth/users", json={"username": "new-user", "password": password, "name": "New user"}).json()["id"] > 12
