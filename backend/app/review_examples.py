"""Authenticated Home snapshots. Only the offline builder reads full slide results."""

import json
from pathlib import Path

from app.config import settings
from app.product_covers import COVERS
from app.slide_identity import slide_cache_key

# Each example belongs to exactly one collection and one saved result.
EXAMPLES = {
    "precise-stomach": ("HnE(ST)", "Precise HE Heatmap", "Stomach"),
    "precise-breast": ("HnE(BR)", "Precise HE Heatmap", "Breast"),
    "he-breast": ("HnE(BR)", "Quanti HE", "Breast"),
    "he-stomach": ("HnE(ST)", "Quanti HE", "Stomach"),
    "her2": ("IHC(HER2)", "Quanti IHC", "HER2"),
    "er-pr": ("IHC(ER,PR)", "Quanti IHC", "ER_PR"),
    "ki67": ("IHC(KI-67)", "Quanti IHC", "KI_67"),
    "pd-breast": ("pd-l1_br_mssfc5z7", "Quanti PD-L1", "Breast_Test_B"),
    "pd-kp": ("KP PD-L1(Breast)", "Quanti PD-L1", "Breast_Test_B"),
    "pd-stomach": ("IHC(PD-L1)", "Quanti PD-L1", "Stomach_Test_C"),
    "vs-her2": ("IHC(HER2)", "VS IHC", "mpp0p5"),
    "vs-er-pr": ("IHC(ER,PR)", "VS IHC", "mpp0p5"),
    "vs-ki67": ("IHC(KI-67)", "VS IHC", "mpp0p5"),
}


# A collection can have different representative fields per product.
# Values are the registered slide suffix and the level-zero tile containing the center.
FIELDS = {
    "her2": ("668071caad19", 22, 37),
    "er-pr": ("3f9662e5cbad", 26, 23),
    "ki67": ("b3f3ccd5b307", 16, 39),
    "vs-her2": ("668071caad19", 14, 40),
    "vs-er-pr": ("277794dde9cf", 59, 58),
    "vs-ki67": ("b3f3ccd5b307", 43, 24),
    "he-breast": ("ad6cffb5461c", 18, 41),
    "pd-stomach": ("a8b26ba867a5", 39, 50),
    "he-stomach": ("7662f52606ed", 116, 13),
}


def snapshot_root():
    return Path(settings.AI_RESULTS_DIR) / ".home-previews"


def snapshot_folder(name, *, writing=False):
    # Keep the old field readable by running workers until they reload FIELDS.
    base = snapshot_root() / name
    if name in FIELDS:
        suffix, x, y = FIELDS[name]
        field = base / f"{suffix}-{x}-{y}"
        if writing or (field / "index.json").is_file():
            return field
    return base


def find_source(project, name=None):
    root = (Path(settings.UPLOAD_DIR) / project).resolve()
    suffix = "__" + FIELDS.get(name, COVERS[project])[0]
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
    folder = snapshot_folder(name)
    try:
        metadata = json.loads((folder / "index.json").read_bytes())
        source = find_source(project, name)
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
