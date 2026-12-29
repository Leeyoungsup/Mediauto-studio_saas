"""Pre-render Home comparison pairs from registered WSI pyramids and saved results."""

import asyncio
import base64
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import openslide

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import tile_generator
from app.ai_pipelines import precise_he
from app.routers.tiles import _convert_cached_ndp_tile
from app.slide_manager import STAGE_READ_SIZE
from app.postgres.database import connect_postgres, disconnect_postgres
from app.product_covers import COVERS
from app.review_examples import (
    EXAMPLES,
    FIELDS,
    find_source,
    identity,
    result_path,
    snapshot_folder,
)
from app.runtime_settings import get_pdl1_cps_colors, load_pdl1_cps_colors


# Field sizes in level-zero pixels. Both views use the same tissue center.
OVERVIEW = (10240, 6400)
DETAIL = (1280, 800)


def tiles(folder, x, y, field, w, h, identities=None, ndp=False):
    half_w, half_h = field[0] // 2, field[1] // 2
    output = []
    for j in range(math.floor((y - half_h) / h), math.ceil((y + half_h) / h)):
        for i in range(math.floor((x - half_w) / w), math.ceil((x + half_w) / w)):
            tile = folder / f"{i}_{j}.jpeg"
            if ndp:
                corrected = folder.parent / "ndpmatch" / folder.name / tile.name
                if not corrected.is_file():
                    _convert_cached_ndp_tile(tile, corrected)
                tile = corrected
            if identities is not None:
                identities[tile.name] = identity(tile)
            output.append(
                [i * w, j * h, w, h, base64.b64encode(tile.read_bytes()).decode()]
            )
    return output


def slide_views(root, x, y, ndp):
    views = {}
    for view, field, stage in (("context", OVERVIEW, 1), ("detail", DETAIL, 0)):
        span = STAGE_READ_SIZE[stage]
        views[view] = dict(
            width=field[0],
            tiles=tiles(root / str(stage), x, y, field, span, span, ndp=ndp),
        )
    return views


def detections(payload, model, threshold):
    for c in payload["cells"]:
        if isinstance(c, list):
            x, y, cid, conf = c[:4]
            if (len(c) > 8 and c[8]) or (len(c) == 6 and c[4]):
                continue
        else:
            if c.get("hidden"):
                continue
            x, y, cid, conf = c["x"], c["y"], c["class_id"], c["confidence"]
        if conf >= threshold:
            yield dict(x=x, y=y, class_id=cid, confidence=conf)


def build(name):
    project, model, variant = EXAMPLES[name]
    source = find_source(project, name)
    if not source or not tile_generator.tiles_marker_matches_file(
        source.name, str(source)
    ):
        raise ValueError("Missing current slide pyramid")
    root = tile_generator.get_tiles_dir_for_path(str(source))
    result = result_path(root.name, model, variant)
    index = dict(
        key=root.name,
        source=identity(source),
        result=identity(result),
        model=model,
        variant=variant,
    )
    payload = json.loads(result.read_bytes())
    with openslide.OpenSlide(str(source)) as slide:
        if model == precise_he.MODEL:
            if payload.get("signature") != precise_he.signature(source, variant):
                raise ValueError("Stale Precise result")
        elif not tile_generator.source_signature_matches(payload, slide, str(source)):
            raise ValueError("Stale result")
        # Match the viewer default. Aperio tiles already have their ICC transform.
        ndp = (
            slide.properties.get("openslide.vendor") == "hamamatsu"
            or source.suffix.lower() == ".ndpi"
        )
        width, height = slide.dimensions
        mpp = float(slide.properties.get("openslide.mpp-x", 0.25))
    if name in FIELDS:
        _, tx, ty = FIELDS[name]
    else:
        tx, ty = map(int, Path(COVERS[project][1]).stem.split("_"))
    x, y = 1024 * tx + 512, 1024 * ty + 512
    half_w, half_h = OVERVIEW[0] // 2, OVERVIEW[1] // 2
    cells, stain = [], []
    colors = payload.get("class_colors")
    if model == precise_he.MODEL:
        index["count"] = len(payload["classes"])
    elif model == "VS IHC":
        if payload["roi_origin"] != [0, 0]:
            raise ValueError("Expected full-slide virtual stain")
        level = payload["levels"][0]
        index["stain_tiles"] = {}
        size = payload["tile_size"]
        stain = tiles(
            result.with_name(result.stem + "_tile") / "0",
            x,
            y,
            OVERVIEW,
            size * payload["canvas_l0_w"] / level["width"],
            size * payload["canvas_l0_h"] / level["height"],
            index["stain_tiles"],
        )
    else:
        if model == "Quanti PD-L1":
            colors = get_pdl1_cps_colors()
        threshold = float(payload.get("score_conf_threshold", 0.1))
        # Prefer the catalog cover. For sparse covers choose a populated interior field.
        counts = Counter()
        if name not in FIELDS:
            for cell in detections(payload, model, threshold):
                counts[int(cell["x"] // 1024), int(cell["y"] // 640)] += 1
        if name not in FIELDS and counts[tx, int(y // 640)] < 40:
            for (i, j), _ in counts.most_common():
                cx, cy = i * 1024 + 512, j * 640 + 320
                if (
                    cx >= half_w
                    and cy >= half_h
                    and cx + half_w <= width
                    and cy + half_h <= height
                ):
                    x, y = cx, cy
                    break
        cells = [
            c
            for c in detections(payload, model, threshold)
            if abs(c["x"] - x) < half_w and abs(c["y"] - y) < half_h
        ]
        index.update(threshold=threshold, count=len(cells))
    index.update(center=[x, y], overview=OVERVIEW, detail=DETAIL, ndp_match=ndp)
    folder = snapshot_folder(name, writing=True)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        job = dict(
            views=slide_views(root, x, y, ndp),
            stain=stain,
            heatmaps={
                name: image
                for name, image in payload.get("heatmaps", {}).items()
                if name != "All tumor"
            },
            labels=payload.get("class_names", {}),
            downsample=payload.get("downsample"),
            output=temp,
            colors=colors,
            x=x,
            y=y,
            mpp=mpp,
            cells=cells,
        )
        subprocess.run(
            ["node", str(Path(__file__).with_name("render_review.cjs"))],
            input=json.dumps(job),
            text=True,
            check=True,
            timeout=40,
        )
        if index["source"] != identity(source) or index["result"] != identity(result):
            raise ValueError("Source changed during rendering")
        for view in ["context", "detail"]:
            before, after = [
                (Path(temp) / f"{view}-{side}.webp").read_bytes()
                for side in ("before", "after")
            ]
            if before == after or not all(
                data[8:12] == b"WEBP" for data in (before, after)
            ):
                raise ValueError("Missing comparison")
        (folder / "index.json").unlink(missing_ok=True)
        for file in Path(temp).glob("*.webp"):
            file.replace(folder / file.name)
        marker = Path(temp) / "index.json"
        marker.write_text(json.dumps(index))
        marker.replace(folder / marker.name)
    print(name, index["center"], index.get("count", "VS"), flush=True)


async def palette():
    await connect_postgres()
    try:
        await load_pdl1_cps_colors()
    finally:
        await disconnect_postgres()


if __name__ == "__main__":
    names = sys.argv[1:] or EXAMPLES
    if any(EXAMPLES[name][1] == "Quanti PD-L1" for name in names):
        asyncio.run(palette())
    for name in names:
        build(name)
