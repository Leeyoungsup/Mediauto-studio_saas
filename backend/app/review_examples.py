"""Authenticated Home snapshots. Only the offline builder reads full slide results."""

import json
from pathlib import Path

from app.config import settings
from app.product_covers import COVERS
from app.slide_identity import slide_cache_key

# Each example belongs to exactly one collection and one saved result.
EXAMPLES = {
    "he-breast": ("HnE(BR)", "Quanti HE", "Breast"),
    "he-stomach": ("HnE(ST)", "Quanti HE", "Stomach"),
    "her2": ("IHC(HER2)", "Quanti IHC", "HER2"),
    "er-pr": ("IHC(ER,PR)", "Quanti IHC", "ER_PR"),
    "ki67": ("IHC(KI-67)", "Quanti IHC", "KI_67"),
    "pd-breast": ("pd-l1_br_mssfc5z7", "Quanti PD-L1", "Breast_Test_C"),
    "pd-kp": ("KP PD-L1(Breast)", "Quanti PD-L1", "Breast_Test_C"),
    "pd-stomach": ("IHC(PD-L1)", "Quanti PD-L1", "Stomach_Test_C"),
    "pd-leica": ("leica_pd-l1_st_mqkbqqym", "Quanti PD-L1", "Stomach"),
    "vs-her2": ("IHC(HER2)", "VS IHC", "mpp0p5"),
    "vs-er-pr": ("IHC(ER,PR)", "VS IHC", "mpp0p5"),
    "vs-ki67": ("IHC(KI-67)", "VS IHC", "mpp0p5"),
    "ai-assistance": ("IHC(PD-L1)", "Cell Annotation", "WSI_Labeling_assistance"),
}


def snapshot_root():
    return Path(settings.AI_RESULTS_DIR) / ".home-previews"


def find_source(project):
    root = (Path(settings.UPLOAD_DIR) / project).resolve()
    suffix = "__" + COVERS[project][0]
    return next(
        (
            p
            for p in root.rglob("*")
            if p.is_file()
            and p.resolve().is_relative_to(root)
            and slide_cache_key(str(p)).endswith(suffix)
        ),
        None,
    )


def result_path(key, model, variant):
    if model == "Cell Annotation":
        return Path(settings.CELL_ANNOTATION_DIR) / key / (variant + ".json")
    return Path(settings.AI_RESULTS_DIR) / model / f"{key}_{model}_{variant}.json"


def identity(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def comparison_image(pair_id: str, side: str) -> bytes | None:
    name, _, view = pair_id.rpartition("-")
    if (
        name not in EXAMPLES
        or view not in ("context", "detail")
        or side not in ("before", "after")
    ):
        return None
    project, model, variant = EXAMPLES[name]
    folder = snapshot_root() / name
    try:
        metadata = json.loads((folder / "index.json").read_bytes())
        source = find_source(project)
        if not source or identity(source) != metadata["source"]:
            return None
        key = slide_cache_key(str(source))
        result = result_path(key, model, variant)
        if (model, variant) != (metadata["model"], metadata["variant"]):
            return None
        if key != metadata["key"] or identity(result) != metadata["result"]:
            return None
        if model == "VS IHC":
            tiles = result.with_name(result.stem + "_tile") / "0"
            if not metadata["stain_tiles"] or any(
                Path(name).name != name or identity(tiles / name) != stamp
                for name, stamp in metadata["stain_tiles"].items()
            ):
                return None
        return (folder / f"{view}-{side}.webp").read_bytes()
    except (OSError, ValueError, KeyError, TypeError):
        return None
