"""Test bootstrap.

Configuration is injected BEFORE importing the app so the whole test session
uses an isolated SQLite database and the in-process MCP transport.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="family-ai-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["ENVIRONMENT"] = "test"
os.environ["MCP_TRANSPORT"] = "local"
os.environ["MOCK_WEBHOOK_SECRET"] = "test-webhook-secret"
os.environ["EXECUTOR_TOKEN"] = "test-executor-token"
os.environ["DEMO_MODE"] = "true"
# Isolate automated tests from local Gemini credentials.
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_MODEL"] = ""
os.environ["LLM_BASE_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_all  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    init_db()
    db = SessionLocal()
    try:
        seed_all(db)
    finally:
        db.close()


@pytest.fixture()
def client() -> TestClient:
    """Owner client on a freshly reset demo dataset (function isolation)."""
    with TestClient(app) as c:
        c.headers.update({"X-User-Id": "usr_nino"})
        response = c.post("/api/demo/reset")
        assert response.status_code == 200, response.text
        yield c


@pytest.fixture()
def as_user(client: TestClient):
    def _switch(user_id: str) -> TestClient:
        client.headers["X-User-Id"] = user_id
        return client

    return _switch
