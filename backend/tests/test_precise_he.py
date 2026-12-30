import asyncio
import json
from unittest.mock import AsyncMock
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from app.ai_pipelines import precise_he as he
from app.routers import ai


def result_for(source, organ):
    maps = {label: "test" for label, _ in he.CLASSES[organ][1:]}
    maps["All tumor"] = "test"
    return dict(signature=he.signature(source, organ), heatmaps=maps, downsample=he.DOWNSAMPLE)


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
    data = result_for(source, organ)
    path.write_text(json.dumps(data))
    assert he.cached(source, organ) == data
    assert not he.needs_inference(source, organ)
    path.write_text("broken")
    assert he.needs_inference(source, organ)
    path.write_text(json.dumps({**data, "heatmaps": {"All tumor": "test"}}))
    assert he.needs_inference(source, organ)
    path.write_text(json.dumps(data))
    assert not he.needs_inference(source, organ)
    source.write_bytes(b"replaced")
    assert he.needs_inference(source, organ)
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


def test_auto_precise_explicit_inherited_and_disabled(tmp_path, monkeypatch):
    from app import auto_ai, database, slide_store
    from app.ai_pipelines import task_state
    from app.slide_identity import slide_cache_key

    monkeypatch.setattr(he.settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(he.settings, "AI_RESULTS_DIR", str(tmp_path / "results"))
    folders = ["HnE(BR)", "HnE(ST)/new", "HnE(ST)/disabled", "HnE(ST)/pending"]
    docs = {}
    for folder in folders:
        source = tmp_path / folder / "test.svs"
        source.parent.mkdir(parents=True)
        source.touch()
        docs[folder] = dict(str_full_path=str(source), str_rel_path=folder,
                            bool_tiles_ready=not folder.endswith("pending"))

    class Collection:
        def __init__(self, rows):
            self.rows = rows

        async def find_one(self, query):
            return next((r for r in self.rows if r["str_project_path"] == query["str_project_path"]), None)

        async def find(self, *args):
            for row in self.rows:
                yield row

    tasks = [{"model": "Quanti HE", "variant": "Breast"}]
    db = SimpleNamespace(
        folder_ai_configs=Collection([
            dict(str_rel_path=folders[0], bool_enabled=True, list_tasks=tasks),
            dict(str_rel_path=folders[2], bool_enabled=False),
        ]),
        project_infos=Collection([dict(str_project_path="HnE(ST)", bool_project_ai_enabled=True)]),
        slides=Collection(list(docs.values())[1:]),
    )
    monkeypatch.setattr(database, "is_db_connected", lambda: True)
    monkeypatch.setattr(database, "get_db", lambda: db)
    monkeypatch.setattr(slide_store, "repair_folder_ai_config_paths", AsyncMock(return_value=0))
    monkeypatch.setattr(slide_store, "list_slides_in_folder",
                        AsyncMock(side_effect=lambda folder: {"test.svs": docs[folder]}))
    monkeypatch.setattr(slide_store, "list_slides_missing_variant", AsyncMock(return_value=[]))
    monkeypatch.setattr(auto_ai, "SCAN_STALE_CACHES", False)
    monkeypatch.setattr(auto_ai, "get_memory_budget", lambda: SimpleNamespace(pressured=False))
    monkeypatch.setattr(auto_ai, "is_system_idle", lambda: True)
    monkeypatch.setattr(auto_ai, "_should_yield_for_active_tile_generation", AsyncMock(return_value=False))
    monkeypatch.setattr(auto_ai, "_should_defer_slide_for_pending_tiles",
                        AsyncMock(side_effect=lambda doc: not doc["bool_tiles_ready"]))
    monkeypatch.setattr(auto_ai, "_is_activity_idle_nolock", lambda: True)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(ai, "_tasks", {})
    monkeypatch.setattr(task_state, "_tasks", ai._tasks)
    monkeypatch.setattr(he, "load_model", lambda organ: organ)
    generated = []

    def generate(source, organ, model, progress):
        assert any(t["precise_slide"] == slide_cache_key(source) for t in ai._tasks.values())
        path = he.cache_path(source, organ)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result_for(source, organ)))
        generated.append(organ)

    monkeypatch.setattr(he, "generate", generate)
    asyncio.run(auto_ai._scan_and_infer_once())
    assert generated == ["Breast", "Stomach"]
    assert len(tasks) == 1
    asyncio.run(auto_ai._scan_and_infer_once())
    assert generated == ["Breast", "Stomach"]
    he.cache_path(docs[folders[1]]["str_full_path"], "Stomach").unlink()
    asyncio.run(auto_ai._scan_and_infer_once())
    assert generated == ["Breast", "Stomach", "Stomach"]


def test_precise_project_and_folder_choices(monkeypatch):
    from app import project_utils as projects

    task = {"model": he.MODEL, "variant": "Breast"}
    project = dict(str_project_path="HnE(BR)", bool_project_ai_enabled=True)
    folder = dict(str_rel_path="HnE(BR)/nested", list_tasks=[])
    db = SimpleNamespace(project_infos=SimpleNamespace(find_one=AsyncMock(return_value=project),
                                                       update_one=AsyncMock()))
    monkeypatch.setattr(projects, "is_db_connected", lambda: True)
    monkeypatch.setattr(projects, "get_db", lambda: db)

    def save(tasks):
        asyncio.run(projects.upsert_project_info(str_project_path="HnE(BR)",
                    bool_project_ai_enabled=True, list_project_ai_tasks=tasks))
        project.update(db.project_infos.update_one.call_args.args[1]["$set"])

    assert projects.project_public_info(project)["project_ai_tasks"] == [task]
    assert asyncio.run(projects.effective_folder_tasks(db, folder)) == [task]
    save([])
    assert projects.project_public_info(project)["project_ai_tasks"] == []
    assert asyncio.run(projects.effective_folder_tasks(db, folder)) == []
    save([task, {**task, "variant": "Stomach"}])
    assert projects.project_public_info(project)["project_ai_tasks"] == [task]
    assert asyncio.run(projects.effective_folder_tasks(db, folder)) == [task]
    folder["bool_precise_he_configured"] = True
    assert asyncio.run(projects.effective_folder_tasks(db, folder)) == []
    assert projects.effective_project_tasks({**project, "str_project_path": "IHC"}) == []
