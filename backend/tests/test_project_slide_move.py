import asyncio
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import file_operations as files
from app import slide_store, tile_worker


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


@pytest.mark.parametrize("scenario", ["verified", "wrong_file", "registered_destination", "absolute_path_only"])
def test_worker_recovers_missing_slide_path(project, monkeypatch, scenario):
    source = project / "old" / "sample.svs"
    destination = put(project, "sample.svs")
    old_id = files.slide_cache_key(str(source))
    new_id = files.slide_cache_key(str(destination))
    only_absolute = scenario == "absolute_path_only"
    document = {
        "_id": "saved-record",
        "str_rel_path": "project" if only_absolute else "project/old",
        "str_full_path": str(source),
        "str_filename": source.name,
        "str_slide_id": new_id if only_absolute else old_id,
        "str_sha256": hashlib.sha256(b"different" if scenario == "wrong_file" else b"slide").hexdigest(),
    }
    artifact = put(Path(files.settings.CELL_ANNOTATION_DIR), f"{old_id}/annotation.json")
    slides = SimpleNamespace(
        find_one=AsyncMock(return_value={"_id": "other"} if scenario == "registered_destination" else None),
        update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
    )
    relocate = AsyncMock()
    ready = AsyncMock()
    marker = Mock(return_value=True)
    monkeypatch.setattr(files, "get_db", lambda: SimpleNamespace(slides=slides))
    monkeypatch.setattr(files, "relocate_slide_documents", relocate)
    monkeypatch.setattr(slide_store, "mark_tiles_ready", ready)
    monkeypatch.setattr(tile_worker, "_retry_after", {})
    monkeypatch.setattr(files.tile_generator, "tiles_marker_matches_file", marker)

    result = asyncio.run(tile_worker._check_one_slide(document))
    assert destination.read_bytes() == b"slide" and not source.exists()
    if scenario in {"verified", "absolute_path_only"}:
        assert result == "ready"
        assert document["str_rel_path"] == "project"
        assert document["str_full_path"] == str(destination)
        ready.assert_awaited_once_with("project", destination.name, True)
        marker.assert_called_once_with(destination.name, str(destination))
    else:
        assert result == "retry_wait"
        assert document["str_full_path"] == str(source)
        ready.assert_not_awaited()
        marker.assert_not_called()
    if scenario == "verified":
        assert not artifact.exists()
        assert (artifact.parent.parent / new_id / artifact.name).is_file()
        assert relocate.await_args.args[:6] == ("project/old", "project", source.name, old_id, new_id, str(destination))
        assert relocate.await_args.kwargs["expected_document_id"] == document["_id"]
    else:
        relocate.assert_not_awaited()
        assert artifact.exists()
    assert slides.update_one.await_count == int(only_absolute)


@pytest.mark.parametrize("role", ["viewer", "labeler"])
def test_move_project_slides_requires_management_role(project, role):
    slide = put(project, "a/sample.svs")
    assert move_project(role).status_code == 403
    assert slide.is_file()
