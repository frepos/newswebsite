"""Local accounts and revocable sessions, adapted from oneI's identity module."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from collections import defaultdict
from contextlib import contextmanager
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

COOKIE = "irannews_session"
SESSION_AGE = 86400
REMEMBER_AGE = 30 * SESSION_AGE
PUBLIC = "id, username, name, is_admin"


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def public_user(row):
    return {**dict(row), "is_admin": bool(row["is_admin"])}


class Identity:
    def __init__(self, path):
        self.path = path
        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS user(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    name TEXT NOT NULL,
                    salt BLOB NOT NULL,
                    hash BLOB NOT NULL,
                    is_admin INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS session(
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
                    expires REAL NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def bootstrap(self, username, password):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM user LIMIT 1").fetchone():
                return
            if not username or not password:
                raise RuntimeError("Set NEWSREADER_ADMIN_USER and NEWSREADER_ADMIN_PASSWORD for first startup.")
            self.insert_user(connection, username, password, username, True)

    @staticmethod
    def insert_user(connection, username, password, name, is_admin=False):
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,40}", username):
            raise ValueError("invalid_username")
        if not password or len(password) > 200:
            raise ValueError("invalid_password")
        name = name.strip()
        if not name or len(name) > 60:
            raise ValueError("invalid_name")
        salt = secrets.token_bytes(16)
        cursor = connection.execute(
            "INSERT INTO user(username, name, salt, hash, is_admin) VALUES (?, ?, ?, ?, ?)",
            (username, name, salt, password_hash(password, salt), int(is_admin)),
        )
        return {"id": cursor.lastrowid, "username": username, "name": name, "is_admin": is_admin}

    def verify(self, username, password):
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT {PUBLIC}, salt, hash FROM user WHERE username=?", (username.strip().lower(),)
            ).fetchone()
        candidate = password_hash(password, row["salt"] if row else bytes(16))
        if row and hmac.compare_digest(row["hash"], candidate):
            return {**{key: row[key] for key in ("id", "username", "name")}, "is_admin": bool(row["is_admin"])}
        return None

    def resolve(self, token):
        if not token:
            return None
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT {PUBLIC} FROM user JOIN session ON user.id=session.user_id "
                "WHERE token_hash=? AND expires>?", (token_hash(token), time.time()),
            ).fetchone()
        return public_user(row) if row else None


class Credentials(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


class Login(Credentials):
    remember: bool = False


class NewUser(Credentials):
    name: str = Field(max_length=60)


def build_auth(identity):
    router = APIRouter(prefix="/api/auth", tags=["identity"])
    failures = defaultdict(list)
    attempts_lock = Lock()

    def current_user(request: Request):
        user = identity.resolve(request.cookies.get(COOKIE))
        if user is None:
            raise HTTPException(401, "login_required")
        return user

    @router.post("/login")
    def login(body: Login, request: Request, response: Response):
        key = (request.client.host if request.client else "", body.username.strip().lower())
        with attempts_lock:
            now = time.time()
            recent = [when for when in failures[key] if now - when < 600]
            if len(recent) >= 8:
                raise HTTPException(429, "too_many_attempts")
            user = identity.verify(body.username, body.password)
            if user is None:
                if len(failures) > 10000:
                    failures.clear()
                failures[key] = [*recent, now]
                raise HTTPException(401, "invalid_credentials")
            failures.pop(key, None)
        token = secrets.token_urlsafe(32)
        age = REMEMBER_AGE if body.remember else SESSION_AGE
        with identity.connect() as connection:
            connection.execute("DELETE FROM session WHERE expires<=?", (now,))
            connection.execute("INSERT INTO session VALUES (?, ?, ?)", (token_hash(token), user["id"], now + age))
        response.set_cookie(
            COOKIE, token, max_age=age if body.remember else None, httponly=True,
            samesite="lax", secure=os.getenv("NEWSREADER_SECURE_COOKIE") == "1",
        )
        return user

    @router.post("/logout")
    def logout(request: Request, response: Response):
        with identity.connect() as connection:
            connection.execute("DELETE FROM session WHERE token_hash=?", (token_hash(request.cookies.get(COOKIE, "")),))
        response.delete_cookie(COOKIE, httponly=True, samesite="lax", secure=os.getenv("NEWSREADER_SECURE_COOKIE") == "1")
        return {"ok": True}

    @router.get("/me")
    def me(user=Depends(current_user)):
        return user

    @router.post("/users", status_code=201)
    def create_user(body: NewUser, user=Depends(current_user)):
        if not user["is_admin"]:
            raise HTTPException(403, "admin_required")
        try:
            with identity.connect() as connection:
                return identity.insert_user(connection, body.username, body.password, body.name)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "username_taken") from error

    return router, current_user
