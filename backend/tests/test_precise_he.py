import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from app.ai_pipelines import precise_he as he
from app.routers import ai


@pytest.mark.parametrize(
    "root,organ,filename,count",
    [
        ("HnE(BR)", "Breast", "Precise_Stomach_HE.pt", 7),
        ("HnE(ST)", "Stomach", "Precise_Breast_HE.pt", 10),
    ],
)
def test_organ_routing_and_cache(monkeypatch, tmp_path, root, organ, filename, count):
    monkeypatch.setattr(he.settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(he.settings, "AI_RESULTS_DIR", str(tmp_path / "results"))
    source = tmp_path / root / "case" / "a.svs"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"test")
    monkeypatch.setattr(
        ai.slide_manager, "get", lambda _: SimpleNamespace(file_path=str(source))
    )
    assert ai._precise_source("id") == (str(source), organ)
    assert he.MODELS[organ][0] == filename
    assert len(he.CLASSES[organ]) == count
    path = he.cache_path(source, organ)
    path.parent.mkdir(parents=True)
    data = dict(signature=he.signature(source, organ), heatmaps={"All tumor": "test"})
    path.write_text(json.dumps(data))
    assert he.cached(source, organ) == data
    source.write_bytes(b"replaced")
    assert he.cached(source, organ) is None


def test_precise_rejects_other_projects(monkeypatch, tmp_path):
    monkeypatch.setattr(he.settings, "UPLOAD_DIR", str(tmp_path))
    assert he.organ_for(tmp_path.parent / "HnE(BR)" / "other.svs") is None
    monkeypatch.setattr(
        ai.slide_manager,
        "get",
        lambda _: SimpleNamespace(file_path=tmp_path / "IHC" / "HnE(ST)" / "a.svs"),
    )
    with pytest.raises(HTTPException) as error:
        ai._precise_source("id")
    assert error.value.status_code == 400
    assert he.field_size(0.2297) == 2024
    assert he.field_size(0.26258) == 1791


def test_precise_routes_permissions_and_task_reuse(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth import get_current_user, get_media_user

    app = FastAPI()
    app.include_router(ai.router)
    app.include_router(ai.media_router)
    user = {"str_role": "viewer"}
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_media_user] = lambda: user
    monkeypatch.setattr(he.settings, "UPLOAD_DIR", str(tmp_path))
    source = tmp_path / "HnE(BR)" / "sample.svs"
    monkeypatch.setattr(
        ai.slide_manager, "get", lambda _: SimpleNamespace(file_path=str(source))
    )
    monkeypatch.setattr(he, "cached", lambda *args: None)
    monkeypatch.setattr(ai, "_tasks", {})
    jobs = []
    monkeypatch.setattr(ai, "_submit_ai_job", lambda *args: jobs.append(args))

    async def log(*args):
        pass

    monkeypatch.setattr(ai, "_log_ai_analyze", log)
    with TestClient(app) as client:
        form = {"slide_id": "sample", "organ": "Stomach"}
        assert client.get("/precise-he/sample").json() == {
            "available": False,
            "organ": "Breast",
        }
        for role in ["viewer", "labeler"]:
            user["str_role"] = role
            assert client.post("/precise-he", data=form).status_code == 403
        user["str_role"] = "doctor"
        task = client.post("/precise-he", data=form).json()
        user["str_role"] = "admin"
        assert client.post("/precise-he", data=form).json() == task
        assert jobs == [(he.run, task["task_id"], str(source), "Breast")]
        monkeypatch.setattr(
            he,
            "cached",
            lambda *args: dict(
                heatmaps={"All tumor": "combined", "Stroma": "stroma"}, downsample=32
            ),
        )
        user["str_role"] = "viewer"
        result = client.get("/precise-he/sample")
        assert "no-store" in result.headers["cache-control"]
        assert result.json()["downsample"] == 32
        assert result.json()["heatmap_b64"] == "combined"
        assert (
            client.get("/precise-he/sample?channel=Stroma").json()["heatmap_b64"]
            == "stroma"
        )
        assert client.get("/precise-he/sample?channel=Unknown").status_code == 400


def test_heatmap_blends_probabilities_before_color_mapping():
    import base64
    import io
    import numpy as np
    from PIL import Image
    from app.ai_pipelines.blending import create_gaussian_weight_mask

    assert he.OVERLAP == 0.4
    weight = create_gaussian_weight_mask(10, sigma=0.3)
    weights = np.zeros((9, 15), np.float32)
    scores = np.zeros((2, 9, 15), np.float32)
    first = np.zeros((2, 10, 10), np.float32)
    first[0] = 1
    he.blend_patch(scores, weights, first, weight, 0, 0)
    he.blend_patch(scores, weights, 1 - first, weight, 6, 0)
    probs = scores[:, 4] / weights[4]
    np.testing.assert_allclose(probs.sum(axis=0), 1, atol=1e-6)
    assert 0 < probs[1, 6] < probs[1, 7] < 0.5 < probs[1, 8] < probs[1, 9] < 1
    image = Image.open(io.BytesIO(base64.b64decode(he.heatmap(probs)))).convert("RGBA")
    assert image.getpixel((1, 1))[3] == 0
    assert image.getpixel((13, 1))[3] == 255
    assert 0 < image.getpixel((7, 1))[3] < 128
