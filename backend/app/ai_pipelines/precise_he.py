"""Precise H&E segmentation, separate from Quanti HE detection and its four-class model."""
import base64
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import io
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import settings
from app.slide_identity import slide_cache_key

# The two supplied filenames are reversed. Resolve by verified weights, never by the label alone.
MODELS = {
    "Breast": (
        "Precise_Stomach_HE.pt",
        "dbe0ca65517fc0d738b39b3a0be4403edab0ad29baf5a81097ddf906d8e49545",
    ),
    "Stomach": (
        "Precise_Breast_HE.pt",
        "d449ba126ed78ad7a5829fc54483b53f8eb020db87a82a0ac3f5365b3a7f6d21",
    ),
}
PROJECTS = {"HnE(BR)": "Breast", "HnE(ST)": "Stomach"}
CLASSES = {
    "Breast": [
        ("Background", "#ffffff"),
        ("Stroma", "#00ff00"),
        ("Epithelium", "#0000ff"),
        ("Immune", "#ffff00"),
        ("Tumor", "#ff0000"),
        ("Invasive", "#ffa500"),
        ("In situ", "#800080"),
    ],
    "Stomach": [
        ("Background", "#ffffff"),
        ("Stroma", "#00ff00"),
        ("Muscle", "#ffff00"),
        ("Immune", "#0000ff"),
        ("Epithelium", "#ff00ff"),
        ("Gastritis", "#00ffff"),
        ("Intestinal metaplasia", "#800080"),
        ("Tumor", "#ff0000"),
        ("Diffuse", "#808000"),
        ("Intestinal", "#008080"),
    ],
}
MODEL = "Precise HE Heatmap"
VERSION = 2
DOWNSAMPLE = 32
OVERLAP = 0.4


def organ_for(path):
    try:
        relative = Path(path).resolve().relative_to(Path(settings.UPLOAD_DIR).resolve())
    except ValueError:
        return None
    return PROJECTS.get(relative.parts[0]) if len(relative.parts) > 1 else None


def cache_path(source, organ):
    return (
        Path(settings.AI_RESULTS_DIR)
        / MODEL
        / f"{slide_cache_key(str(source))}_{MODEL}_{organ}.json"
    )


def signature(source, organ):
    stat = Path(source).stat()
    return [VERSION, organ, MODELS[organ][1], stat.st_size, stat.st_mtime_ns]


def cached(source, organ):
    try:
        data = json.loads(cache_path(source, organ).read_bytes())
        if not isinstance(data, dict) or data.get("signature") != signature(source, organ):
            return None
        maps = data.get("heatmaps")
        channels = ["All tumor", *(label for label, _ in CLASSES[organ][1:])]
        if (data.get("downsample") == DOWNSAMPLE and isinstance(maps, dict)
                and all(isinstance(maps.get(key), str) and maps[key] for key in channels)):
            return data
    except (OSError, ValueError):
        pass
    return None


@lru_cache(maxsize=4096)
def _has_valid_result(source, organ, source_signature, cache_revision):
    # Keep only the verdict, never the multi-megabyte heatmaps, between scans.
    return cached(source, organ) is not None


def needs_inference(source, organ):
    if organ_for(source) != organ or not Path(source).is_file():
        return False
    try:
        stat = cache_path(source, organ).stat()
        revision = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        return not _has_valid_result(source, organ, tuple(signature(source, organ)), revision)
    except OSError:
        return True


def load_model(organ):
    import segmentation_models_pytorch as smp
    import torch

    filename, digest = MODELS[organ]
    path = Path(settings.MODEL_DIR) / filename
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
        if checksum.hexdigest() != digest:
            raise ValueError(f"Unverified Precise {organ} HE weights")
        stream.seek(0)
        weights = torch.load(stream, map_location="cpu", weights_only=True)
    count = len(CLASSES[organ])
    if weights["segmentation_head.0.weight"].shape[0] != count:
        raise ValueError("Incorrect Precise class count")
    model = smp.DeepLabV3Plus(
        encoder_name="efficientnet-b7",
        encoder_weights=None,
        in_channels=3,
        classes=count,
    )
    model.load_state_dict(weights, strict=True)
    return model.eval().to("cuda" if torch.cuda.is_available() else "cpu")


def field_size(mpp):
    # NIPA 0.226 and 0.263 um/px scanner presets, in level-zero pixels.
    return 2024 if mpp < 0.245 else 1791


def segment(slide, model, progress):
    import torch
    import cv2
    import numpy as np

    w, h = slide.dimensions
    mpp = float(slide.properties["openslide.mpp-x"])
    span = field_size(mpp)
    from .blending import create_gaussian_weight_mask

    size = round(span / DOWNSAMPLE)
    step = round(span * (1 - OVERLAP) / DOWNSAMPLE)
    weight = np.maximum(create_gaussian_weight_mask(size, sigma=0.3), 1e-6)

    thumb = np.asarray(slide.get_thumbnail((max(1, w // 128), max(1, h // 128))))
    tissue = cv2.threshold(255 - thumb[:, :, 1], 30, 255, cv2.THRESH_OTSU)[1]
    tissue = cv2.morphologyEx(tissue, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    tissue = cv2.morphologyEx(tissue, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    mask = np.zeros((math.ceil(h / DOWNSAMPLE), math.ceil(w / DOWNSAMPLE)), np.float32)
    sy, sx = tissue.shape[0] / mask.shape[0], tissue.shape[1] / mask.shape[1]
    positions = [
        (x, y)
        for y in range(0, mask.shape[0], step)
        for x in range(0, mask.shape[1], step)
        if tissue[
            int(y * sy) : math.ceil((y + size) * sy),
            int(x * sx) : math.ceil((x + size) * sx),
        ].any()
    ]
    if not positions:
        raise ValueError("No tissue found")

    def read(pos):
        x, y = pos
        region = slide.read_region((x * DOWNSAMPLE, y * DOWNSAMPLE), 0, (span, span))
        rgba = cv2.resize(
            np.asarray(region), (1024, 1024), interpolation=cv2.INTER_NEAREST
        )
        rgba[rgba[:, :, 3] == 0, :3] = 255
        return rgba[:, :, :3]

    device = next(model.parameters()).device
    batch = 8 if device.type == "cuda" else 1
    if device.type == "cuda":
        model.to(memory_format=torch.channels_last)
    amp = device.type == "cuda" and torch.cuda.is_bf16_supported()
    scores = None
    with ThreadPoolExecutor(
        max_workers=batch
    ) as pool, torch.inference_mode(), torch.autocast(
        device_type=device.type, dtype=torch.bfloat16, enabled=amp
    ):

        def queue(start):
            return [pool.submit(read, p) for p in positions[start : start + batch]]

        pending = queue(0)
        for i in range(0, len(positions), batch):
            progress(i, len(positions))
            points = positions[i : i + batch]
            rgb = np.stack([f.result() for f in pending])
            pending = queue(i + batch)
            data = (
                torch.from_numpy(rgb).to(device).permute(0, 3, 1, 2).float().div_(255)
            )
            logits = model(data).float()
            probs = (
                torch.nn.functional.adaptive_avg_pool2d(logits.softmax(1), size)
                .cpu()
                .numpy()
            )
            if scores is None:
                scores = np.zeros((probs.shape[1], *mask.shape), np.float32)
            for (x, y), patch in zip(points, probs):
                blend_patch(scores, mask, patch, weight, x, y)
    np.divide(scores, mask, out=scores, where=mask > 0)
    return scores, span


def blend_patch(scores, weights, probs, weight, x, y):
    part = weights[y : y + weight.shape[0], x : x + weight.shape[1]]
    h, w = part.shape
    part += weight[:h, :w]
    scores[:, y : y + h, x : x + w] += probs[:, :h, :w] * weight[:h, :w]


def heatmap(probability):
    import cv2
    import numpy as np
    from PIL import Image

    # Match Quanti HE's JET palette and probability-dependent transparency.
    values = np.rint(np.clip(probability, 0, 1) * 255).astype(np.uint8)
    image = Image.fromarray(values)
    palette = cv2.applyColorMap(np.arange(256, dtype=np.uint8), cv2.COLORMAP_JET)
    image.putpalette(palette[:, :, ::-1].tobytes())
    buf = io.BytesIO()
    image.save(buf, format="PNG", transparency=bytes(range(256)), compress_level=2)
    return base64.b64encode(buf.getvalue()).decode()


def generate(source, organ, model, progress):
    import openslide

    if organ_for(source) != organ:
        raise ValueError("Slide does not match the Precise model")
    start = signature(source, organ)
    with openslide.OpenSlide(str(source)) as slide:
        if hasattr(openslide, "OpenSlideCache"):
            try:
                slide.set_cache(openslide.OpenSlideCache(512 * 1024**2))
            except openslide.OpenSlideVersionError:
                pass
        width, height = slide.dimensions
        scores, span = segment(slide, model, progress)
    classes = [label for label, _ in CLASSES[organ]]
    tumor = classes.index("Tumor")
    maps = {"All tumor": heatmap(scores[tumor:].sum(axis=0))}
    for idx, label in enumerate(classes[1:], 1):
        maps[label] = heatmap(scores[idx])
    data = dict(
        signature=start,
        organ=organ,
        width=width,
        height=height,
        span=span,
        classes=CLASSES[organ],
        heatmaps=maps,
        overlap=OVERLAP,
        downsample=DOWNSAMPLE,
    )
    path = cache_path(source, organ)
    path.parent.mkdir(parents=True, exist_ok=True)
    progress(1, 1)
    if start != signature(source, organ):
        raise ValueError("Slide changed during segmentation")
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(json.dumps(data).encode())
    os.replace(temp.name, path)
    return data


def run(task_id, source, organ):
    import logging
    from .task_state import TaskCancelled, check_cancel, update_task

    def report(done, total):
        check_cancel(task_id)
        update_task(task_id, status="running", progress=int(99 * done / total))

    try:
        report(0, 1)
        if not cached(source, organ):
            generate(source, organ, load_model(organ), report)
        # The panel reads the persistent mask through the read-only endpoint.
        update_task(task_id, status="completed", progress=100, result={"organ": organ})
    except TaskCancelled:
        update_task(task_id, status="cancelled", progress=0)
    except Exception:
        logging.exception("Precise %s HE failed", organ)
        update_task(task_id, status="error", error="Precise segmentation failed")
