"""Breast and Stomach CPS use organ-specific V5 sources and the shared Quanti pipeline."""
from types import SimpleNamespace

import numpy as np
import pytest

from app.ai_pipelines import marker_pipeline as pipeline
from app.ai_pipelines.scoring import PD_SCORE_CONFIG
from app.project_utils import normalize_annotation_ai_config


@pytest.mark.parametrize("organ,code,sources", [
    ("Stomach", "ST", ["AI", "AI_manual", "Manual"]),
    ("Breast", "BR", ["AI", "AI2", "Manual"]),
])
@pytest.mark.parametrize("test", "ABC")
def test_cps_variant(organ, code, sources, test, tmp_path, monkeypatch):
    source = sources["ABC".index(test)]
    variant = f"{organ}_Test_{test}"
    annotation = normalize_annotation_ai_config(True, f"quanti_pd_l1_{variant.lower()}")
    assert annotation["variant"] == variant
    monkeypatch.setattr(pipeline.settings, "AI_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.slide_manager, "get", lambda _: SimpleNamespace(file_path="sample.ndpi"))
    request = {}
    monkeypatch.setattr(pipeline, "run_marker_detection_pipeline", request.update)
    pipeline.run_pd_score("task", "slide", None, variant)
    config = request["dict_config"]
    assert config["model_file"] == f"PDL1_{code}_CPS_Test_{test}_V5.pt"
    assert config["model_arch"] == "breast_pdl1_v5"
    assert config["checkpoint_source"] == source
    assert config["checkpoint_task"] == f"PDL1_{organ}_CPS"
    assert request["cache_path"].name.endswith(f"_{variant}.json")
    assert request["float_score_conf_threshold"] == 0.1
    for key in ("class_names", "class_colors", "class_schema", "exclude_classes"):
        assert config[key] == PD_SCORE_CONFIG["Stomach"][key]
    score = request["score_fn"](np.repeat(np.arange(5), [80, 700, 20, 10, 900]))
    assert score["score_type"] == "CPS"
    assert score["score"] == 30


@pytest.mark.parametrize("organ,key,bad_value", [
    ("Breast", "version", "V4"), ("Breast", "source", "Manual"),
    ("Stomach", "source", "AI2"), ("Stomach", "task", "PDL1_Breast_CPS"),
    ("Breast", "task", "PDL1_Stomach_CPS"),
])
def test_rejects_wrong_checkpoint(organ, key, bad_value, monkeypatch, tmp_path):
    import torch

    variant = f"{organ}_Test_B"
    config = PD_SCORE_CONFIG[variant]
    checkpoint = dict(version="V5", source=config["checkpoint_source"], image_size=512, task=config["checkpoint_task"])
    checkpoint[key] = bad_value
    torch.save(checkpoint, tmp_path / config["model_file"])
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(pipeline.settings, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.settings, "AI_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline.slide_manager, "get", lambda _: SimpleNamespace(file_path="sample.ndpi"))
    monkeypatch.setattr(pipeline, "_capture_marker_source", lambda _: {})
    updates = []
    monkeypatch.setattr(pipeline, "update_task", lambda _, **kw: updates.append(kw))
    pipeline.run_pd_score("task", "slide", None, variant)
    assert updates[-1]["status"] == "error"
    assert f"expected {key}=" in updates[-1]["error"]


@pytest.mark.parametrize("organ", ["Stomach", "Breast"])
@pytest.mark.parametrize("test", "ABC")
def test_v5_ndpi_uses_annotation_color(organ, test):
    config = PD_SCORE_CONFIG[f"{organ}_Test_{test}"]
    metadata = pipeline._marker_processing_metadata(config, "slide.NDPI")
    assert metadata["patch_reader_version"] == pipeline.NDPI_ANNOTATION_READER
    assert metadata["input_mpp"] == 0.5
    assert pipeline._marker_processing_metadata(config, "slide.svs") == pipeline.processing_metadata()


@pytest.mark.parametrize("variant", ["Lung", "Stomach"])
def test_non_v5_ndpi_keeps_display_color(variant):
    config = PD_SCORE_CONFIG[variant]
    assert pipeline._marker_processing_metadata(config, "slide.ndpi") == pipeline.processing_metadata()


def test_cps_ndpi_rounds_export_width_before_splitting():
    mpp = 0.22971079604960098
    assert pipeline.quanti_patch_size(mpp, annotation_half=True) == 1115
    assert pipeline.quanti_patch_size(mpp) == 1114
