import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import file_operations as files


@pytest.fixture
def project(tmp_path, monkeypatch):
    for setting, folder in (
        ("UPLOAD_DIR", "uploads"), ("ANNOTATIONS_DIR", "annotations"),
        ("CELL_ANNOTATION_DIR", "cell"), ("AI_RESULTS_DIR", "ai"), ("TILES_DIR", "tiles"),
    ):
        monkeypatch.setattr(files.settings, setting, str(tmp_path / folder))
    monkeypatch.setattr(files, "is_db_connected", lambda: True)
    monkeypatch.setattr(files, "_log_event", AsyncMock())
    monkeypatch.setattr(files.slide_manager, "close", lambda _: None)
    root = tmp_path / "uploads" / "project"
    root.mkdir(parents=True)
    return root


def put(root, name, content=b"slide"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def move_project(role="doctor"):
    app = FastAPI()
    app.include_router(files.router)
    app.dependency_overrides[files.get_current_user] = lambda: {"str_role": role}
    with TestClient(app) as client:
        return client.post("/project/move-slides-to-top", data={"name": "project"})


def test_move_nested_slides_and_artifacts_preserving_names(project, monkeypatch):
    relocate = AsyncMock()
    monkeypatch.setattr(files, "relocate_slide_documents", relocate)
    slide = put(project, "a/b/sample.svs")
    old_id = files.slide_cache_key(str(slide))
    new_id = files.slide_cache_key(str(project / slide.name))
    tissue_root = Path(files.settings.ANNOTATIONS_DIR)
    put(tissue_root, f"{old_id}/annotations.json", b"annotations")
    ai_root = Path(files.settings.AI_RESULTS_DIR)
    old_edit = put(ai_root, f"user_edits/user/Quanti HE/{old_id}_Stomach.json", b"edit")
    put(project, "a/mirax.mrxs")
    put(project, "a/mirax/data.dat", b"companion")
    put(project, "a/duplicate.svs", b"a")
    put(project, "a/b/Duplicate.svs", b"b")
    put(project, "a/existing.svs", b"nested")
    put(project, "existing.svs", b"top")
    put(project, "a/notes.txt", b"notes")
    put(project, "a/.hidden/private.svs")
    put(project, "multipart/slide.vms")
    put(project, "multipart/images/part.jpg")

    response = move_project()
    assert response.status_code == 200
    assert response.json()["moved"] == ["a/b/sample.svs", "a/mirax.mrxs"]
    assert {item["path"] for item in response.json()["skipped"]} == {
        "a/duplicate.svs", "a/b/Duplicate.svs", "a/existing.svs",
        "multipart/slide.vms", "multipart/images/part.jpg",
    }
    assert (project / "sample.svs").read_bytes() == b"slide"
    assert not slide.exists()
    assert (project / "mirax/data.dat").read_bytes() == b"companion"
    assert (project / "existing.svs").read_bytes() == b"top"
    assert (project / "a/existing.svs").read_bytes() == b"nested"
    assert (project / "a/.hidden/private.svs").is_file()
    assert (project / "a/notes.txt").is_file()
    assert (project / "multipart/images/part.jpg").is_file()
    assert (tissue_root / new_id / "annotations.json").read_bytes() == b"annotations"
    assert not old_edit.exists()
    new_edit = old_edit.with_name(f"{new_id}_Stomach.json")
    assert new_edit.read_bytes() == b"edit"
    assert relocate.await_args_list[0].args[:5] == ("project/a/b", "project", "sample.svs", old_id, new_id)
    assert relocate.await_args_list[0].args[5] == str(project / "sample.svs")
    assert relocate.await_args_list[0].args[-1][str(old_edit)] == str(new_edit)
    assert move_project().json()["moved"] == []


def test_move_rolls_back_slide_and_artifacts_when_database_update_fails(project, monkeypatch):
    monkeypatch.setattr(files, "relocate_slide_documents", AsyncMock(side_effect=RuntimeError("DB unavailable")))
    slide = put(project, "a/sample.svs")
    old_id = files.slide_cache_key(str(slide))
    artifact = put(Path(files.settings.CELL_ANNOTATION_DIR), f"{old_id}/info.json", b"cells")
    response = move_project()
    assert response.status_code == 200
    assert response.json()["moved"] == []
    assert response.json()["skipped"][0]["path"] == "a/sample.svs"
    assert slide.is_file() and artifact.is_file()
    assert not (project / slide.name).exists()


def test_cross_filesystem_move_preserves_tile_source_signature(project, monkeypatch):
    slide = put(project, "a/sample.svs")
    os.utime(slide, ns=(1_700_000_000_000_000_000,) * 2)
    source = {"source": files.tile_generator._associated_label_source_stat(str(slide))}
    destination = project / slide.name

    def cross_device(*args):
        raise OSError(files.EXDEV, "Cross-device link")

    monkeypatch.setattr(files.os, "link", cross_device)
    files._move_without_overwrite(slide, destination)

    assert not slide.exists()
    assert destination.read_bytes() == b"slide"
    assert files.tile_generator.source_marker_matches_file_stat(source, str(destination))


@pytest.mark.parametrize("role", ["viewer", "labeler"])
def test_move_project_slides_requires_management_role(project, role):
    slide = put(project, "a/sample.svs")
    assert move_project(role).status_code == 403
    assert slide.is_file()
