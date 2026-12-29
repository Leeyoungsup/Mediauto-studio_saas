from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.repositories import application_store
from app.routers import feedback


def test_feedback_inbox(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    feedback.ApplicationDocument.__table__.create(engine)

    @asynccontextmanager
    async def session():
        with Session(engine) as db, db.begin():
            async def execute(query):
                return db.execute(query)
            yield SimpleNamespace(add=db.add, execute=execute)

    monkeypatch.setattr(application_store, "get_postgres_session", session)
    monkeypatch.setattr(feedback, "get_postgres_session", session)
    monkeypatch.setattr(feedback, "get_db", application_store.get_application_db)
    monkeypatch.setattr("app.auth.is_auth_store_connected", lambda: True)
    app = FastAPI()
    app.include_router(feedback.router)
    user = {"_id": "u1", "str_role": "viewer", "str_name": "Reviewer", "str_login_id": "review"}
    data = {"product": "Platform", "topic": "Usability", "message": "  first  "}
    with TestClient(app) as client:
        assert client.post("/feedback", json=data).status_code == 401
        app.dependency_overrides[feedback.get_current_user] = lambda: user
        for invalid in ({"message": " "}, {"message": "a" * 1001}, {"topic": "unknown"}, {"login": "fake"}):
            assert client.post("/feedback", json={**data, **invalid}).status_code == 422
        assert client.post("/feedback", json=data).status_code == 201
        assert client.post("/feedback", json={**data, "message": "second"}).status_code == 201
        assert client.get("/admin/feedback").status_code == 403
        user["str_role"] = "admin"
        latest = client.get("/admin/feedback?limit=1")
        assert latest.headers["cache-control"] == "no-store"
        assert latest.json()["has_more"]
        assert latest.json()["items"][0]["message"] == "second"
        older = client.get("/admin/feedback?limit=1&skip=1").json()
        assert not older["has_more"]
        assert older["items"][0]["message"] == "first"
        assert older["items"][0]["login"] == "review"
    engine.dispose()
