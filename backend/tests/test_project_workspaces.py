"""Contracts for Studio pages and project settings, without live slide or DB access."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.frontend import PAGE_ROUTES, mount_frontend
from app.routers import projects


def test_page_routes_and_legacy_bookmarks():
    app = FastAPI()
    mount_frontend(app)
    with TestClient(app, follow_redirects=False) as client:
        for page in PAGE_ROUTES:
            response = client.get(f"/{page}")
            assert response.status_code == 200
            assert "no-cache" in response.headers["cache-control"]
        for path in ("/data-linkage", "/data-linkage.html"):
            response = client.get(path + "?case=old")
            assert response.status_code == 308
            assert response.headers["location"] == "/project"
        assert client.get("/app.html?path=a%2Fb").headers["location"] == "/ai?path=a%2Fb"
        assert "immutable" in client.get("/js/project-gate.js?v=1").headers["cache-control"]
        assert client.get("/js/data-linkage.js").status_code == 404
        assert 'id="project-dialog"' not in client.get("/home").text
        assert 'id="recent-grid"' not in client.get("/home").text
        assert 'id="recent-grid"' not in client.get("/project").text


@pytest.mark.parametrize("role", ["admin", "doctor", "viewer", "labeler"])
def test_project_form_roles_settings_and_audit(tmp_path, monkeypatch, role):
    app = FastAPI()
    app.include_router(projects.router, prefix="/api/slides")
    app.dependency_overrides[get_current_user] = lambda: {"_id": "test", "str_role": role}
    monkeypatch.setattr(projects.settings, "UPLOAD_DIR", str(tmp_path))
    save, log = AsyncMock(), AsyncMock()
    sync = Mock(return_value=[{"id": "4", "name": "Other"}])
    monkeypatch.setattr(projects, "upsert_project_info", save)
    monkeypatch.setattr(projects, "_log_event", log)
    monkeypatch.setattr(projects, "sync_project_cell_annotation_classes", sync)
    monkeypatch.setattr(projects, "is_db_connected", lambda: True)
    doc = {"str_title": "Before", "bool_annotation_ai_enabled": False}
    db = SimpleNamespace(project_infos=SimpleNamespace(find_one=AsyncMock(return_value=doc)))
    monkeypatch.setattr(projects, "get_db", lambda: db)
    form = {
        "name": "trial", "title": "Review", "project_ai_enabled": "true",
        "project_ai_tasks_json": '[{"model":"Quanti PD-L1","variant":"Breast_Test_B"}]',
    }
    with TestClient(app) as client:
        for action in ("create", "update"):
            response = client.post(f"/api/slides/project/{action}", data=form)
            if role in ("viewer", "labeler"):
                assert response.status_code == 403
                save.assert_not_called()
                log.assert_not_called()
                assert not (tmp_path / "trial").exists()
                continue
            assert response.status_code == 200, response.text
            assert save.await_args.kwargs["str_title"] == "Review"
            after = log.await_args.kwargs["dict_after"]
            assert after["project_ai_enabled"] is True
            assert after["project_ai_tasks"][0]["variant"] == "Breast_Test_B"
            assert after["status"] == "active"
            if action == "update":
                assert log.await_args.kwargs["dict_before"]["title"] == "Before"
                assert after["cell_annotation_classes"] == []
            sync.assert_called_once_with("trial", False, "")
