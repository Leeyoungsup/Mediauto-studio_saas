import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import review_examples as snapshots
from app.routers import projects
from app.slide_identity import slide_cache_key


def test_comparison_requires_login_and_current_slide_and_result(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshots.settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(snapshots.settings, "AI_RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setattr("app.auth.is_auth_store_connected", lambda: True)
    source = tmp_path / "IHC(HER2)" / "slide.svs"
    source.parent.mkdir()
    source.write_bytes(b"original")
    key = slide_cache_key(str(source))
    monkeypatch.delitem(snapshots.FIELDS, "her2")
    monkeypatch.setitem(snapshots.COVERS, "IHC(HER2)", (key[-12:], "0_0.jpeg", ""))
    result = snapshots.result_path(key, "Quanti IHC", "HER2")
    result.parent.mkdir(parents=True)
    result.write_bytes(b"saved")
    app = FastAPI()
    app.include_router(projects.router, prefix="/slides")
    client = TestClient(app)
    url = "/slides/review-snapshot/her2-context/before"
    assert client.get(url).status_code == 401
    app.dependency_overrides[projects.get_current_user] = lambda: {"str_role": "viewer"}
    assert client.get(url).status_code == 404
    folder = snapshots.snapshot_root() / "her2"
    folder.mkdir(parents=True)
    metadata = dict(
        key=key,
        source=snapshots.identity(source),
        result=snapshots.identity(result),
        model="Quanti IHC",
        variant="HER2",
    )
    (folder / "index.json").write_text(json.dumps(metadata))
    (folder / "context-before.webp").write_bytes(b"before")
    (folder / "context-after.webp").write_bytes(b"after")
    response = client.get(url)
    assert response.content == b"before"
    assert response.headers["content-type"] == "image/webp"
    assert "no-store" in response.headers["cache-control"]
    assert client.get(url.replace("before", "after")).content == b"after"
    assert client.get(url.replace("before", "index.json")).status_code == 404
    assert client.get(url.replace("her2", "unknown")).status_code == 404
    assert client.get(url.replace("context", "detail")).status_code == 404
    assert (
        client.get(url.replace("review-snapshot", "review-example")).status_code == 404
    )
    result.write_bytes(b"updated")
    assert client.get(url).status_code == 404
    metadata["result"] = snapshots.identity(result)
    (folder / "index.json").write_text(json.dumps(metadata))
    assert client.get(url).status_code == 200
    source.unlink()
    assert client.get(url).status_code == 404


def test_field_change_keeps_previous_preview_until_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshots.settings, "AI_RESULTS_DIR", str(tmp_path))
    name = "he-breast"
    previous = snapshots.snapshot_root() / name
    assert snapshots.snapshot_folder(name) == previous
    selected = snapshots.snapshot_folder(name, writing=True)
    assert selected.parent == previous
    selected.mkdir(parents=True)
    (selected / "index.json").write_text("{}")
    assert snapshots.snapshot_folder(name) == selected
    monkeypatch.setitem(snapshots.FIELDS, name, ("other", 10, 20))
    assert snapshots.snapshot_folder(name) == previous
