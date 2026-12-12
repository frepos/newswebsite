import os
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NEWSREADER_OFFLINE"] = "1"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("NEWSREADER_ADMIN_USER", "admin")
    monkeypatch.setenv("NEWSREADER_ADMIN_PASSWORD", "test-admin-password")
    monkeypatch.delenv("NEWSREADER_SECURE_COOKIE", raising=False)
