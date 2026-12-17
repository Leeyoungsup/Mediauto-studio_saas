"""Breast CPS uses three distinct V5 sources and the shared Quanti pipeline."""
from types import SimpleNamespace

import numpy as np
import pytest

from app.ai_pipelines import marker_pipeline as pipeline
from app.ai_pipelines.scoring import PD_SCORE_CONFIG
from app.project_utils import normalize_annotation_ai_config


@pytest.mark.parametrize("test,source", [("A", "AI"), ("B", "AI2"), ("C", "Manual")])
def test_breast_cps_variant(test, source, tmp_path, monkeypatch):
    variant = f"Breast_Test_{test}"
    annotation = normalize_annotation_ai_config(True, f"quanti_pd_l1_breast_test_{test.lower()}")
    assert annotation["variant"] == variant
    monkeypatch.setattr(pipeline.settings, "AI_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.slide_manager, "get", lambda _: SimpleNamespace(file_path="sample.ndpi"))
    request = {}
    monkeypatch.setattr(pipeline, "run_marker_detection_pipeline", request.update)
    pipeline.run_pd_score("task", "slide", None, variant)
    config = request["dict_config"]
    assert config["model_file"] == f"PDL1_BR_CPS_Test_{test}_V5.pt"
    assert config["model_arch"] == "breast_pdl1_v5"
    assert config["checkpoint_source"] == source
    assert request["cache_path"].name.endswith(f"_{variant}.json")
    assert request["float_score_conf_threshold"] == 0.1
    for key in ("class_names", "class_colors", "class_schema", "exclude_classes"):
        assert config[key] == PD_SCORE_CONFIG["Stomach"][key]
    score = request["score_fn"](np.repeat(np.arange(5), [80, 700, 20, 10, 900]))
    assert score["score_type"] == "CPS"
    assert score["score"] == 30


@pytest.mark.parametrize("key,bad_value", [("version", "V4"), ("source", "Manual")])
def test_breast_rejects_wrong_checkpoint(key, bad_value, monkeypatch, tmp_path):
    import torch

    config = PD_SCORE_CONFIG["Breast_Test_B"]
    checkpoint = dict(version="V5", source="AI2", image_size=512, task="PDL1_Breast_CPS")
    checkpoint[key] = bad_value
    torch.save(checkpoint, tmp_path / config["model_file"])
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(pipeline.settings, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.settings, "AI_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.slide_manager, "get", lambda _: SimpleNamespace(file_path="sample.ndpi"))
    monkeypatch.setattr(pipeline, "_capture_marker_source", lambda _: {})
    updates = []
    monkeypatch.setattr(pipeline, "update_task", lambda _, **kw: updates.append(kw))
    pipeline.run_pd_score("task", "slide", None, "Breast_Test_B")
    assert updates[-1]["status"] == "error"
    assert f"expected {key}=" in updates[-1]["error"]
