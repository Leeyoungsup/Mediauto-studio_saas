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
from app.postgres.database import connect_postgres, disconnect_postgres
from app.product_covers import COVERS
from app.review_examples import (
    EXAMPLES,
    find_source,
    identity,
    result_path,
    snapshot_root,
)
from app.runtime_settings import get_pdl1_cps_colors, load_pdl1_cps_colors


def tiles(folder, x, y, w=1024, h=1024, identities=None):
    output = []
    for j in range(math.floor((y - 800) / h), math.ceil((y + 800) / h)):
        for i in range(math.floor((x - 1280) / w), math.ceil((x + 1280) / w)):
            tile = folder / f"{i}_{j}.jpeg"
            if identities is not None:
                identities[tile.name] = identity(tile)
            data = tile.read_bytes()
            output.append([i * w, j * h, w, h, base64.b64encode(data).decode()])
    return output


def detections(payload, model, threshold):
    if model == "Cell Annotation":
        for left, top, w, h, x, y, cid, conf in payload["labels"]:
            if conf >= threshold:
                yield dict(
                    x=x,
                    y=y,
                    class_id=cid,
                    confidence=conf,
                    bbox=dict(x=left, y=top, width=w, height=h),
                )
        return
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
    source = find_source(project)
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
        if model == "Cell Annotation":
            if payload["slide_cache_key"] != root.name:
                raise ValueError("Wrong labeling source")
        elif not tile_generator.source_signature_matches(payload, slide, str(source)):
            raise ValueError("Stale result")
        width, height = slide.dimensions
        mpp = float(slide.properties.get("openslide.mpp-x", 0.25))
    tx, ty = map(int, Path(COVERS[project][1]).stem.split("_"))
    x, y = 1024 * tx + 512, 1024 * ty + 512
    cells, stain = [], []
    colors = payload.get("class_colors")
    if model == "VS IHC":
        if payload["roi_origin"] != [0, 0]:
            raise ValueError("Expected full-slide virtual stain")
        level = payload["levels"][0]
        index["stain_tiles"] = {}
        size = payload["tile_size"]
        stain = tiles(
            result.with_name(result.stem + "_tile") / "0",
            x,
            y,
            size * payload["canvas_l0_w"] / level["width"],
            size * payload["canvas_l0_h"] / level["height"],
            index["stain_tiles"],
        )
    else:
        if model == "Cell Annotation":
            colors = {c["id"]: c["color"] for c in payload["classes"]}
        elif model == "Quanti PD-L1":
            colors = get_pdl1_cps_colors()
        elif model == "Quanti HE":
            colors = None
        threshold = (
            0.0
            if model == "Cell Annotation"
            else float(payload.get("score_conf_threshold", 0.1))
        )
        # Prefer the catalog cover. For sparse covers choose a populated interior field.
        counts = Counter()
        for cell in detections(payload, model, threshold):
            counts[int(cell["x"] // 1024), int(cell["y"] // 640)] += 1
        if counts[tx, int(y // 640)] < 40:
            for (i, j), _ in counts.most_common():
                cx, cy = i * 1024 + 512, j * 640 + 320
                if cx >= 1280 and cy >= 800 and cx + 1280 < width and cy + 800 < height:
                    x, y = cx, cy
                    break
        cells = [
            c
            for c in detections(payload, model, threshold)
            if abs(c["x"] - x) < 1280 and abs(c["y"] - y) < 800
        ]
        index.update(threshold=threshold, count=len(cells))
    index.update(center=[x, y])
    folder = snapshot_root() / name
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        job = dict(
            tiles=tiles(root / "0", x, y),
            stain=stain,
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
