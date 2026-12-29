import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import product_covers
from app.routers import projects
from app.slide_identity import slide_cache_key


def test_product_cover_requires_login_and_verified_source(tmp_path, monkeypatch):
    monkeypatch.setattr(projects.settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(projects.settings, "TILES_DIR", str(tmp_path / "tiles"))
    source = tmp_path / "project" / "folder" / "sample.svs"
    source.parent.mkdir(parents=True)
    source.touch()
    key = slide_cache_key(str(source))
    tile = tmp_path / "tiles" / key / "0" / "1_2.jpeg"
    tile.parent.mkdir(parents=True)
    tile.write_bytes(b"original")
    monkeypatch.setitem(product_covers.COVERS, "project", (
        key[-12:], tile.name, hashlib.sha256(tile.read_bytes()).hexdigest()
    ))
    monkeypatch.setattr("app.auth.is_auth_store_connected", lambda: True)
    app = FastAPI()
    app.include_router(projects.router)
    client = TestClient(app)
    url = "/product-cover?project=project"
    assert client.get(url).status_code == 401
    app.dependency_overrides[projects.get_current_user] = lambda: {"str_role": "viewer"}
    assert client.get("/product-cover?project=unknown").status_code == 404
    assert client.get(url).status_code == 404
    monkeypatch.setattr(product_covers.tile_generator, "tiles_marker_matches_file", lambda *_: True)
    response = client.get(url)
    assert response.content == b"original"
    assert response.headers["content-type"] == "image/jpeg"
    assert "no-store" in response.headers["cache-control"]
    tile.write_bytes(b"changed")
    assert client.get(url).status_code == 404
    tile.write_bytes(b"original")
    source.unlink()
    assert client.get(url).status_code == 404
