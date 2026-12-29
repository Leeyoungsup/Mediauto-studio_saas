import hashlib
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import review_examples
from app.routers import projects


def test_only_verified_comparison_images_are_served(tmp_path, monkeypatch):
    source = tmp_path / "example.html"
    monkeypatch.setattr(review_examples, "SOURCE", source)
    monkeypatch.setattr("app.auth.is_auth_store_connected", lambda: True)
    app = FastAPI()
    app.include_router(projects.router)
    client = TestClient(app)
    url = "/review-example/her2-context/before"
    review_examples._images.cache_clear()
    try:
        assert client.get(url).status_code == 401
        app.dependency_overrides[projects.get_current_user] = lambda: {"str_role": "viewer"}
        assert client.get(url).status_code == 404
        pair = {
            "id": "her2-context",
            "web": {"before": "data:image/webp;base64,YQ==", "after": "data:image/webp;base64,Yg=="},
            "source_slide_hash": "private",
        }
        source.write_text("const embeddedManifest = " + json.dumps({"pairs": [pair]}) + ";\n")
        assert client.get(url).status_code == 404
        review_examples._images.cache_clear()
        monkeypatch.setattr(review_examples, "SOURCE_SHA256", hashlib.sha256(source.read_bytes()).hexdigest())
        result = client.get(url)
        assert result.content == b"a"
        assert result.headers["content-type"] == "image/webp"
        assert "no-store" in result.headers["cache-control"]
        assert client.get("/review-example/her2-context/after").content == b"b"
        assert client.get("/review-example/her2-context/source_slide_hash").status_code == 404
        assert client.get("/review-example/unknown/before").status_code == 404
    finally:
        review_examples._images.cache_clear()
