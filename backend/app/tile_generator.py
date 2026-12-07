"""
text text ??3text stage text level 0 text text text.

text:
  tiles/{slide_id}/
    ?쒋?? 0/{tx}_{ty}.jpeg    ??stage 0 (downsample 1, text text)
    ?쒋?? 1/{tx}_{ty}.jpeg    ??stage 1 (downsample 4, level0??096px text 1024 text)
    ?쒋?? 2/{tx}_{ty}.jpeg    ??stage 2 (downsample 8, level0??192px text 1024 text)
    ?쒋?? thumbnail.jpeg
    ?붴?? .complete           ??text text text (JSON: text/ICC text/text text)

text text:
  stage 2 text text(8192x8192 at level 0) text text text text text
    - stage 2 tile 1text (text 8192??024 text)
    - stage 1 tile 4text (4text 4096 text ??text 1024 text)
    - stage 0 tile 64text (8x8 text, 1024 text)
  text 69text text text text read_region text text. I/O text.
"""

import hashlib
import json
import math
import shutil
import threading
import time
from concurrent.futures import Executor, Future
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from typing import Optional

import openslide
from PIL import Image

from app.config import settings
from app.memory_budget import get_memory_budget
from app.openslide_utils import open_slide_silently
from app.philips_proxy import PhilipsSlideProxy, is_philips_isyntax
from app.priority import viewer_recent
from app.slide_identity import slide_cache_key
from app.slide_manager import (
    STAGE_READ_SIZE,
    STAGE_COUNT,
    TILE_SIZE_OUT,
    build_color_corrector,
)

TILE_SIZE = TILE_SIZE_OUT


class _TileGenerationDeferred(RuntimeError):
    pass


def _yield_background_generation_to_viewer() -> None:
    """Pause whole-slide cache generation between atomic tile reads.

    An OpenSlide read already in progress cannot be interrupted safely.  The
    next block, however, should not start while interactive viewer requests are
    arriving, otherwise an obsolete whole-slide job keeps the source file and
    storage queue busy after the user has moved elsewhere.
    """

    while viewer_recent(0.4):
        if get_memory_budget().critical:
            raise _TileGenerationDeferred("Waiting for available RAM")
        time.sleep(0.04)
    if get_memory_budget().critical:
        raise _TileGenerationDeferred("Waiting for available RAM")


def _open_slide(file_path: str):
    if is_philips_isyntax(file_path):
        return PhilipsSlideProxy(file_path)
    return open_slide_silently(file_path)

# .complete marker schema version. Bump when the on-disk tile format changes
# in a way that requires regeneration.
# v2: 3text stage text (level 0 text) ??text level-index text text text
# v3: Hamamatsu NDP.view2 text gamma=1.8 + Target.White.Intensity LUT text ??
#     text raw-pass-through text text text text text text.
# v5: stage 1/0 generated from 4096 reads; stage 2 derived from stage-1 tiles.
COMPLETE_MARKER_VERSION = 5
COMPLETE_MARKER_NAME = ".complete"
PARTIAL_MARKER_NAME = ".generation-source.json"
ASSOCIATED_LABEL_CACHE_NAME = "associated_label_300.jpeg"
ASSOCIATED_LABEL_STATUS_NAME = ".associated-label.json"


def image_to_white_rgb(obj_img: Image.Image) -> Image.Image:
    """Return RGB with transparent pixels composited onto white.

    OpenSlide regions may include transparent outside-slide padding. Direct
    RGBA-to-RGB conversion maps those pixels to black, which appears as
    letterbox bars in the viewer.
    """
    if obj_img.mode in ("RGBA", "LA") or (obj_img.mode == "P" and "transparency" in obj_img.info):
        obj_rgba = obj_img if obj_img.mode == "RGBA" else obj_img.convert("RGBA")
        try:
            obj_white = Image.new("RGB", obj_rgba.size, (255, 255, 255))
            with closing(obj_rgba.getchannel("A")) as alpha:
                obj_white.paste(obj_rgba, mask=alpha)
            return obj_white
        finally:
            if obj_rgba is not obj_img:
                obj_rgba.close()
    return obj_img.convert("RGB")


def _philips_native_level(slide, location, scene_size, output_size) -> int | None:
    downsample = scene_size[0] // output_size[0]
    if (downsample <= 1
            or scene_size != tuple(value * downsample for value in output_size)
            or any(coord % downsample for coord in location)):
        return None
    return next((level for level, step in enumerate(slide.level_downsamples) if step == downsample), None)


def read_region_for_output(
    slide,
    location: tuple[int, int],
    scene_size: tuple[int, int],
    output_size: tuple[int, int],
) -> Image.Image:
    """Read a region efficiently for a requested output resolution.

    DICOM uses its native frame pyramid. Philips viewer tiles can also use
    an exact, aligned SDK level without decoding a much larger level-0 region.
    """

    int_scene_w = max(1, int(scene_size[0]))
    int_scene_h = max(1, int(scene_size[1]))
    int_output_w = max(1, int(output_size[0]))
    int_output_h = max(1, int(output_size[1]))
    if isinstance(slide, PhilipsSlideProxy):
        level = _philips_native_level(slide, location, (int_scene_w, int_scene_h), (int_output_w, int_output_h))
        if level is not None:
            return slide.read_region(location, level, (int_output_w, int_output_h))
        return slide.read_region(location, 0, (int_scene_w, int_scene_h))

    if not bool(getattr(slide, "is_dicom", False)):
        return slide.read_region(location, 0, (int_scene_w, int_scene_h))

    float_target_downsample = max(
        int_scene_w / int_output_w,
        int_scene_h / int_output_h,
        1.0,
    )
    int_level = int(slide.get_best_level_for_downsample(float_target_downsample))
    float_level_downsample = max(1.0, float(slide.level_downsamples[int_level]))
    int_read_w = max(1, int(math.ceil(int_scene_w / float_level_downsample)))
    int_read_h = max(1, int(math.ceil(int_scene_h / float_level_downsample)))
    return slide.read_region(location, int_level, (int_read_w, int_read_h))


def _correct_region(region: Image.Image, apply_color) -> Image.Image:
    with closing(region):
        rgb = image_to_white_rgb(region)
    if apply_color is None:
        return rgb
    corrected = None
    try:
        corrected = apply_color(rgb)
        return corrected
    finally:
        if corrected is not rgb:
            rgb.close()


def _use_small_tile_buffers() -> bool:
    memory = get_memory_budget()
    return memory.compact or memory.pressured


def render_tile_rgb(
    slide, location: tuple[int, int], span: int, out_size: int, apply_color,
    *, bounded: bool | None = None, check_cancelled=None,
) -> Image.Image:
    """Render a square tile with bounded source reads when RAM is constrained."""
    if bounded is None:
        bounded = _use_small_tile_buffers()
    downsample = span // out_size
    if bounded and downsample > 1 and span == out_size * downsample:
        if isinstance(slide, PhilipsSlideProxy):
            bounded = _philips_native_level(slide, location, (span, span), (out_size, out_size)) is None
        elif getattr(slide, "is_dicom", False):
            level = slide.get_best_level_for_downsample(downsample)
            bounded = span / max(1, slide.level_downsamples[level]) > 2048
    else:
        bounded = False
    if not bounded:
        if check_cancelled:
            check_cancelled()
        rgb = _correct_region(read_region_for_output(slide, location, (span, span), (out_size, out_size)), apply_color)
        if rgb.size == (out_size, out_size):
            return rgb
        with closing(rgb):
            return rgb.resize((out_size, out_size), Image.LANCZOS)

    return _resize_region_in_blocks(
        slide, location, 0, (span, span), (out_size, out_size),
        (span, 1024), apply_color, check_cancelled,
    )


def _resize_region_in_blocks(
    slide, location, level, source_size, output_size, block_size, apply_color, check_cancelled=None,
) -> Image.Image:
    canvas = Image.new("RGB", output_size)
    scale_x, scale_y = (size / out for size, out in zip(source_size, output_size))
    step_x = max(1, int(block_size[0] / scale_x))
    step_y = max(1, int(block_size[1] / scale_y))
    # Lanczos uses neighboring pixels. Include its support radius across block boundaries.
    halo_x, halo_y = (3 * max(1, scale) for scale in (scale_x, scale_y))
    downsample = slide.level_downsamples[level] if level else 1
    x, y = location
    try:
        for row in range(0, output_size[1], step_y):
            rows = min(step_y, output_size[1] - row)
            top, bottom = row * scale_y, min(source_size[1], (row + rows) * scale_y)
            read_top = max(0, math.floor(top - halo_y))
            read_bottom = min(source_size[1], math.ceil(bottom + halo_y))
            for col in range(0, output_size[0], step_x):
                if check_cancelled:
                    check_cancelled()
                cols = min(step_x, output_size[0] - col)
                left, right = col * scale_x, min(source_size[0], (col + cols) * scale_x)
                read_left = max(0, math.floor(left - halo_x))
                read_right = min(source_size[0], math.ceil(right + halo_x))
                region = slide.read_region(
                    (x + round(read_left * downsample), y + round(read_top * downsample)),
                    level,
                    (read_right - read_left, read_bottom - read_top),
                )
                with closing(_correct_region(region, apply_color)) as rgb:
                    box = (left - read_left, top - read_top, right - read_left, bottom - read_top)
                    with closing(rgb.resize((cols, rows), Image.LANCZOS, box)) as block:
                        canvas.paste(block, (col, row))
        return canvas
    except BaseException:
        canvas.close()
        raise


def render_pyramid_thumbnail(slide, int_size: int, apply_color=None, *, check_cancelled=None) -> Image.Image:
    """Render a thumbnail from OpenSlide pyramid coordinates, not get_thumbnail().

    Some Leica/Aperio SVS files expose associated thumbnails whose spatial
    origin does not match read_region() level-0 coordinates.  The viewer, AI
    patch extraction, and VS overlays all use read_region coordinates, so
    thumbnails used for navigation or tissue selection must be derived from the
    same pyramid.
    """
    int_size = max(1, int(int_size))
    int_w0, int_h0 = [int(v) for v in slide.dimensions]
    if int_w0 <= 0 or int_h0 <= 0:
        return Image.new("RGB", (int_size, int_size), (255, 255, 255))

    float_scale = min(int_size / int_w0, int_size / int_h0)
    int_out_w = max(1, int(round(int_w0 * float_scale)))
    int_out_h = max(1, int(round(int_h0 * float_scale)))
    float_target_ds = max(int_w0 / int_out_w, int_h0 / int_out_h)

    try:
        int_level = int(slide.get_best_level_for_downsample(float_target_ds))
    except Exception:
        int_level = max(0, len(getattr(slide, "level_dimensions", [(int_w0, int_h0)])) - 1)
    int_level = max(0, min(int_level, len(slide.level_dimensions) - 1))
    int_lw, int_lh = [int(v) for v in slide.level_dimensions[int_level]]

    if int_lw * int_lh > 4096 ** 2 and _use_small_tile_buffers():
        return _resize_region_in_blocks(
            slide, (0, 0), int_level, (int_lw, int_lh), (int_out_w, int_out_h),
            (2048, 2048), apply_color, check_cancelled,
        )
    obj_rgb = _correct_region(slide.read_region((0, 0), int_level, (int_lw, int_lh)), apply_color)
    if obj_rgb.size == (int_out_w, int_out_h):
        return obj_rgb
    with closing(obj_rgb):
        return obj_rgb.resize((int_out_w, int_out_h), Image.LANCZOS)


def generate_standard_thumbnail_cache(
    slide,
    tiles_dir: Path,
    apply_color=None,
    sizes: tuple[int, ...] = (300, 420, 2048),
    *,
    check_cancelled=None,
) -> None:
    """Render common UI thumbnail sizes from one pyramid read.

    DICOM slide initialization and frame retrieval are much more expensive than
    resizing a cached Pillow image. Generate the largest common preview once,
    then derive the sidebar/list variants without reopening the source archive.
    """

    tuple_sizes = tuple(sorted({max(64, int(value)) for value in sizes}))
    list_missing = [
        int_size for int_size in tuple_sizes
        if not (tiles_dir / f"thumbnail_{int_size}.jpeg").is_file()
    ]
    path_legacy = tiles_dir / "thumbnail.jpeg"
    if not list_missing and path_legacy.is_file():
        return

    int_master_size = max(tuple_sizes)
    obj_master = render_pyramid_thumbnail(
        slide, int_master_size, apply_color=apply_color, check_cancelled=check_cancelled,
    )
    try:
        tiles_dir.mkdir(parents=True, exist_ok=True)
        for int_size in tuple_sizes:
            path_output = tiles_dir / f"thumbnail_{int_size}.jpeg"
            if path_output.is_file() and not (int_size == 300 and not path_legacy.is_file()):
                continue
            if int_size == int_master_size:
                obj_output = obj_master.copy()
            else:
                obj_output = obj_master.copy()
                obj_output.thumbnail((int_size, int_size), Image.LANCZOS)
            try:
                if not path_output.is_file():
                    _save_jpeg(obj_output, path_output, 85)
                if int_size == 300 and not path_legacy.is_file():
                    _save_jpeg(obj_output, path_legacy, 85)
            finally:
                obj_output.close()
    finally:
        obj_master.close()


def _associated_label_image(slide) -> Optional[Image.Image]:
    """Return a detached RGB copy of the scanner label image, when present.

    Associated-image keys differ in case between OpenSlide and DICOM WSI
    adapters. Only the explicit ``label`` key is accepted: macro/overview and
    Hamamatsu active-region images are not specimen labels.
    """

    try:
        associated = slide.associated_images
        str_key = next(
            (str(key) for key in associated.keys() if str(key).strip().casefold() == "label"),
            "",
        )
        if not str_key:
            return None
        obj_source = associated[str_key]
        try:
            return image_to_white_rgb(obj_source)
        finally:
            try:
                obj_source.close()
            except Exception:
                pass
    except Exception:
        return None


def _associated_label_source_stat(file_path: str) -> dict:
    path_source = Path(file_path)
    obj_stat = path_source.stat()
    return {
        "filename": path_source.name,
        "size": int(obj_stat.st_size),
        "mtime_ns": int(obj_stat.st_mtime_ns),
    }


def associated_label_cache_status(file_path: str) -> Optional[bool]:
    """Return cached label availability, or ``None`` when it is unknown/stale."""

    path_status = get_tiles_dir_for_path(file_path) / ASSOCIATED_LABEL_STATUS_NAME
    if not path_status.is_file():
        return None
    try:
        dict_status = json.loads(path_status.read_text(encoding="utf-8"))
        if dict_status.get("source") != _associated_label_source_stat(file_path):
            return None
        return bool(dict_status.get("has_label"))
    except Exception:
        return None


def generate_associated_label_cache(
    slide,
    tiles_dir: Path,
    file_path: str,
    int_size: int = 300,
) -> Optional[Path]:
    """Extract and cache the WSI specimen label without using macro images."""

    int_size = max(64, min(1024, int(int_size or 300)))
    path_output = tiles_dir / f"associated_label_{int_size}.jpeg"
    obj_label = _associated_label_image(slide)
    try:
        tiles_dir.mkdir(parents=True, exist_ok=True)
        if obj_label is None:
            path_output.unlink(missing_ok=True)
            bool_has_label = False
        else:
            obj_label.thumbnail((int_size, int_size), Image.LANCZOS)
            _save_jpeg(obj_label, path_output, 90)
            bool_has_label = True

        dict_status = {
            "source": _associated_label_source_stat(file_path),
            "has_label": bool_has_label,
        }
        (tiles_dir / ASSOCIATED_LABEL_STATUS_NAME).write_text(
            json.dumps(dict_status, ensure_ascii=False),
            encoding="utf-8",
        )
        return path_output if bool_has_label else None
    finally:
        if obj_label is not None:
            obj_label.close()


def _image_has_visible_content(obj_img: Image.Image, int_threshold: int = 245) -> bool:
    """Return False for pure/near-white tiles that do not need disk storage."""
    try:
        obj_gray = obj_img.convert("L")
        extrema = obj_gray.getextrema()
        try:
            obj_gray.close()
        except Exception:
            pass
        return bool(extrema and extrema[0] < int_threshold)
    except Exception:
        return True


def _slide_icc_hash(slide) -> Optional[str]:
    """text ICC text text md5 text. text text text text text None."""
    try:
        obj_profile = getattr(slide, "color_profile", None)
        if obj_profile is None:
            return None
        if hasattr(obj_profile, "tobytes"):
            return hashlib.md5(obj_profile.tobytes()).hexdigest()
        # Fallback: description text (text text text text text text text)
        from PIL import ImageCms
        str_desc = ImageCms.getProfileDescription(obj_profile) or ""
        return hashlib.md5(("desc:" + str_desc).encode("utf-8")).hexdigest()
    except Exception as e:
        print(f"[tile_generator] ICC hash check failed: {e}")
        return None


def slide_source_signature(slide, file_path: str) -> dict:
    """Return a stable-enough signature for the slide backing a tile cache.

    The tile cache directory is keyed by filename stem, so a replaced file with
    the same name can otherwise reuse stale tiles from a previous slide.  Keep
    this signature cheap: OpenSlide quickhash when available plus filesystem and
    dimension metadata.
    """
    try:
        stat = Path(file_path).stat()
        int_size = int(stat.st_size)
        int_mtime_ns = int(stat.st_mtime_ns)
    except Exception:
        int_size = 0
        int_mtime_ns = 0
    try:
        dims = [int(v) for v in getattr(slide, "dimensions", (0, 0))]
    except Exception:
        dims = [0, 0]
    try:
        levels = [[int(w), int(h)] for w, h in getattr(slide, "level_dimensions", [])]
    except Exception:
        levels = []
    try:
        quickhash = str(slide.properties.get("openslide.quickhash-1") or "")
    except Exception:
        quickhash = ""
    try:
        vendor = str(slide.properties.get("openslide.vendor") or "")
    except Exception:
        vendor = ""
    return {
        "filename": Path(file_path).name,
        "size": int_size,
        "mtime_ns": int_mtime_ns,
        "quickhash": quickhash,
        "dimensions": dims,
        "level_dimensions": levels,
        "vendor": vendor,
    }


def source_signature_matches(payload: dict, slide, file_path: str) -> bool:
    cached = payload.get("source")
    if not isinstance(cached, dict):
        return False
    current = slide_source_signature(slide, file_path)
    for key in ("filename", "size", "mtime_ns", "quickhash", "dimensions", "level_dimensions", "vendor"):
        if cached.get(key) != current.get(key):
            return False
    return True


def source_marker_matches_file_stat(payload: dict, file_path: str) -> bool:
    """Fast source check that does not open the WSI.

    Startup tile validation uses this to avoid deep OpenSlide/ICC checks across
    every cached slide.  Deep validation remains in tiles_are_valid().
    """
    cached = payload.get("source")
    if not isinstance(cached, dict):
        return False
    try:
        path = Path(file_path)
        stat = path.stat()
    except Exception:
        return False
    return (
        cached.get("filename") == path.name
        and cached.get("size") == int(stat.st_size)
        and cached.get("mtime_ns") == int(stat.st_mtime_ns)
    )


def _read_tile_marker(path: Path) -> Optional[dict]:
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return marker if isinstance(marker, dict) else None


def read_complete_marker(filename: str, file_path: str = "") -> Optional[dict]:
    if not file_path:
        return None
    return _read_tile_marker(get_tiles_dir_for_path(file_path) / COMPLETE_MARKER_NAME)


def _write_tile_marker(path: Path, data: dict) -> None:
    temporary = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_complete_marker(
    tiles_dir: Path,
    str_icc_hash: Optional[str],
    bool_icc_applied: bool,
    slide=None,
    file_path: str = "",
) -> None:
    """text JSON text. _generate_tiles text text text."""
    dict_marker = {
        "version": COMPLETE_MARKER_VERSION,
        "icc_hash": str_icc_hash,
        "icc_applied": bool(bool_icc_applied),
        "source": slide_source_signature(slide, file_path) if slide is not None and file_path else {},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_tile_marker(tiles_dir / COMPLETE_MARKER_NAME, dict_marker)


def _save_jpeg(obj_img: Image.Image, path: Path, quality: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{threading.get_ident()}.{time.time_ns()}.tmp")
    try:
        obj_img.save(str(tmp_path), "JPEG", quality=quality)
        tmp_path.replace(path)
        blank_tile_marker_path(path).unlink(missing_ok=True)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def blank_tile_marker_path(path_tile: Path) -> Path:
    """Return the zero-byte marker used for an intentionally blank tile."""
    return path_tile.with_suffix(".blank")


def blank_tile_marker_exists(path_tile: Path) -> bool:
    return blank_tile_marker_path(path_tile).is_file()


def _mark_blank_tile(path_tile: Path) -> None:
    """Remember a decoded blank region without storing a white JPEG."""
    path_marker = blank_tile_marker_path(path_tile)
    path_marker.parent.mkdir(parents=True, exist_ok=True)
    if not path_tile.exists():
        path_marker.touch(exist_ok=True)


def _tile_result_exists(path_tile: Path) -> bool:
    return path_tile.is_file() or blank_tile_marker_exists(path_tile)


def _store_tile_or_blank(image: Image.Image, path: Path, *, store_blank: bool = False) -> None:
    if store_blank or _image_has_visible_content(image):
        _save_jpeg(image, path, settings.TILE_QUALITY)
    else:
        _mark_blank_tile(path)


def tiles_are_valid(filename: str, file_path: str) -> bool:
    """text text text text text text text.

    - text text / text touch text / text text ??False (text text)
    - text icc_hash text text text ICC text text ??False
    - text icc_applied=False text text text ICC text text ??False
    - text text text ??True (text text text; text text)

    text: text text text text text text text. text text _generate_tiles text
    text text, text text text text text text.
    """
    tiles_dir = get_tiles_dir_for_path(file_path)
    if not tiles_dir.exists():
        return False
    dict_marker = read_complete_marker(filename, file_path)
    if dict_marker is None:
        return False
    if dict_marker.get("version") != COMPLETE_MARKER_VERSION:
        return False
    try:
        slide = _open_slide(file_path)
    except Exception as e:
        print(f"[tile_generator] tiles_are_valid: slide open failed ({filename}): {e}")
        return True  # Avoid invalidating existing tiles when the slide cannot be opened.
    try:
        str_current_hash = _slide_icc_hash(slide)
        bool_source_matches = source_signature_matches(dict_marker, slide, file_path)
    finally:
        try:
            slide.close()
        except Exception:
            pass

    str_marker_hash = dict_marker.get("icc_hash")
    if str_marker_hash != str_current_hash:
        return False
    if not bool_source_matches:
        return False
    # text text text text text ICC text text text: text text text
    # text text text. text text text text text valid text text.
    # text(PIL/openslide)text text text text text text tile dir text text text.
    return True


def tiles_marker_matches_file(filename: str, file_path: str) -> bool:
    """Return True when .complete matches cheap file identity fields only."""
    tiles_dir = get_tiles_dir_for_path(file_path)
    if not tiles_dir.exists():
        return False
    dict_marker = read_complete_marker(filename, file_path)
    if dict_marker is None:
        return False
    if dict_marker.get("version") != COMPLETE_MARKER_VERSION:
        return False
    return source_marker_matches_file_stat(dict_marker, file_path)


def tile_cache_matches_file(filename: str, file_path: str) -> bool:
    """Check the source of a complete cache or an interrupted generation."""
    root = get_tiles_dir_for_path(file_path)
    if (root / COMPLETE_MARKER_NAME).exists():
        return tiles_marker_matches_file(filename, file_path)
    partial_path = root / PARTIAL_MARKER_NAME
    if not partial_path.exists():
        return True
    marker = _read_tile_marker(partial_path) or {}
    return marker.get("version") == COMPLETE_MARKER_VERSION and source_marker_matches_file_stat(marker, file_path)


def invalidate_tiles(filename: str, file_path: str = "") -> None:
    """text text text text ??text text text."""
    if not file_path:
        return
    tiles_dir = get_tiles_dir_for_path(file_path)
    if tiles_dir.exists():
        shutil.rmtree(tiles_dir, ignore_errors=True)


# ?? text text ??

class TileGenProgress:
    __slots__ = ("total_tiles", "generated_tiles", "current_level", "status", "error", "future")

    def __init__(self):
        self.total_tiles = 0
        self.generated_tiles = 0
        self.current_level = -1
        self.status = "pending"  # pending | generating | completed | error
        self.error = None
        self.future: Future | None = None

    @property
    def active(self) -> bool:
        return self.future is not None and not self.future.done()

    @property
    def progress(self):
        if self.status == "completed":
            return 100
        if self.total_tiles == 0:
            return 0
        return min(100, int(self.generated_tiles / self.total_tiles * 100))

    def to_dict(self):
        return {
            "status": self.status,
            "progress": self.progress,
            "total_tiles": self.total_tiles,
            "generated_tiles": self.generated_tiles,
            "current_level": self.current_level,
            "error": self.error,
        }


_progress: dict[str, TileGenProgress] = {}
_progress_lock = threading.Lock()
_priority_lock = threading.Lock()
_priority_block_locks: dict[tuple[str, int, int], threading.Lock] = {}
_priority_stage1: dict[str, set[tuple[int, int]]] = {}
_completed_cache_repairs: set[tuple[str, int, int, int]] = set()


def get_tiles_dir(filename: str) -> Path:
    """Legacy tile dir keyed by filename stem."""
    stem = Path(filename).stem
    return Path(settings.TILES_DIR) / stem


def get_tiles_dir_for_path(file_path: str) -> Path:
    """Current tile dir keyed by full slide identity."""
    return Path(settings.TILES_DIR) / slide_cache_key(file_path)


def tiles_ready(filename: str, file_path: str = "") -> bool:
    """text text text text"""
    if not file_path:
        return False
    tiles_dir = get_tiles_dir_for_path(file_path)
    return (tiles_dir / ".complete").exists()


def get_progress(filename: str, file_path: str = "") -> Optional[dict]:
    """text text text (text None)"""
    if not file_path:
        return None
    progress_key = slide_cache_key(file_path)
    with _progress_lock:
        p = _progress.get(progress_key)
        if p:
            return p.to_dict()
    # text text text
    if tiles_ready(filename, file_path):
        return {"status": "completed", "progress": 100,
                "total_tiles": 0, "generated_tiles": 0,
                "current_level": -1, "error": None}
    return None


def is_generation_running(filename: str, file_path: str = "") -> bool:
    if not file_path:
        return False
    progress_key = slide_cache_key(file_path)
    with _progress_lock:
        progress = _progress.get(progress_key)
        return progress is not None and progress.active


def any_generation_running() -> bool:
    with _progress_lock:
        return any(progress.active for progress in _progress.values())


def start_generation(filename: str, file_path: str, *, executor: Executor | None = None) -> Future | None:
    """Reserve one whole-slide job per source, regardless of which caller queued it."""
    progress_key = slide_cache_key(file_path)
    with _progress_lock:
        progress = _progress.get(progress_key)
        if progress is not None and progress.active:
            return progress.future
        if tiles_marker_matches_file(filename, file_path):
            return None
        if get_memory_budget().critical:
            return None
        if executor is None:
            from app.cpu_layout import tile_executor
            executor = tile_executor
        progress = TileGenProgress()
        progress.future = executor.submit(_generate_tiles, filename, file_path, progress)
        _progress[progress_key] = progress
        return progress.future


def _stage2_coord_for_tile(level: int, tile_x: int, tile_y: int) -> tuple[int, int]:
    if level <= 0:
        return tile_x // 8, tile_y // 8
    if level == 1:
        return tile_x // 2, tile_y // 2
    return tile_x, tile_y


def _stage1_coord_for_tile(level: int, tile_x: int, tile_y: int) -> tuple[int, int]:
    if level <= 0:
        return tile_x // 4, tile_y // 4
    if level == 1:
        return tile_x, tile_y
    return tile_x * 2, tile_y * 2


def _target_tile_path_for_file(file_path: str, level: int, tile_x: int, tile_y: int) -> Path:
    return get_tiles_dir_for_path(file_path) / str(level) / f"{tile_x}_{tile_y}.jpeg"


def _completed_cache_repair_key(
    file_path: str,
    level: int,
    tile_x: int,
    tile_y: int,
) -> tuple[str, int, int, int]:
    return (slide_cache_key(file_path), level, tile_x, tile_y)


def is_completed_cache_tile_repair_pending(
    file_path: str,
    level: int,
    tile_x: int,
    tile_y: int,
) -> bool:
    key = _completed_cache_repair_key(file_path, level, tile_x, tile_y)
    with _priority_lock:
        return key in _completed_cache_repairs


def queue_completed_cache_tile_repair(
    filename: str,
    file_path: str,
    level: int,
    tile_x: int,
    tile_y: int,
) -> bool:
    """Queue one missing tile without restarting a completed pyramid."""
    if get_memory_budget().critical:
        return False
    path_target = _target_tile_path_for_file(file_path, level, tile_x, tile_y)
    if _tile_result_exists(path_target) or not tiles_marker_matches_file(filename, file_path):
        return False

    key = _completed_cache_repair_key(file_path, level, tile_x, tile_y)
    with _priority_lock:
        if key in _completed_cache_repairs:
            return True
        _completed_cache_repairs.add(key)

    def _repair() -> None:
        try:
            if get_memory_budget().critical:
                return
            generate_priority_single_tile(
                filename,
                file_path,
                level,
                tile_x,
                tile_y,
                store_blank=True,
            )
        except Exception as exc:
            print(
                f"[tile_repair] failed: {filename} "
                f"S{level} {tile_x},{tile_y}: {exc}"
            )
        finally:
            with _priority_lock:
                _completed_cache_repairs.discard(key)

    try:
        from app.cpu_layout import viewer_executor

        viewer_executor.submit(_repair)
    except Exception:
        with _priority_lock:
            _completed_cache_repairs.discard(key)
        raise
    return True


def _get_priority_block_lock(progress_key: str, tx2: int, ty2: int) -> threading.Lock:
    key = (progress_key, tx2, ty2)
    with _priority_lock:
        lock = _priority_block_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _priority_block_locks[key] = lock
        return lock


def request_priority_tile(filename: str, file_path: str, level: int, tile_x: int, tile_y: int) -> None:
    """Prioritize the stage-1 block(s) that contain a viewer-requested tile."""
    if get_memory_budget().critical or tiles_marker_matches_file(filename, file_path):
        return
    progress_key = slide_cache_key(file_path)
    with _priority_lock:
        set_priority = _priority_stage1.setdefault(progress_key, set())
        if level == 2:
            for sub_ty in range(2):
                for sub_tx in range(2):
                    set_priority.add((tile_x * 2 + sub_tx, tile_y * 2 + sub_ty))
        else:
            set_priority.add(_stage1_coord_for_tile(level, tile_x, tile_y))
    start_generation(filename, file_path)


def _next_stage1_coord(
    progress_key: str,
    list_all_coords: list[tuple[int, int]],
    set_done: set[tuple[int, int]],
) -> tuple[int, int] | None:
    with _priority_lock:
        set_priority = _priority_stage1.setdefault(progress_key, set())
        for coord in list(set_priority):
            if coord in set_done:
                set_priority.discard(coord)
                continue
            if coord in list_all_coords:
                set_priority.discard(coord)
                return coord
            set_priority.discard(coord)
    for coord in list_all_coords:
        if coord not in set_done:
            return coord
    return None


def _rects_intersect(rect_a: tuple[int, int, int, int], rect_b: tuple[int, int, int, int]) -> bool:
    ax0, ax1, ay0, ay1 = rect_a
    bx0, bx1, by0, by1 = rect_b
    return ax0 <= bx1 and bx0 <= ax1 and ay0 <= by1 and by0 <= ay1


def _stage2_coords_with_data(slide, int_nx2: int, int_ny2: int, int_read_size2: int) -> list[tuple[int, int]]:
    rects = [
        tuple(int(v) for v in rect)
        for rect in getattr(slide, "data_envelope_rectangles", [])
        if len(rect) == 4
    ]
    if not rects:
        return [(tx2, ty2) for ty2 in range(int_ny2) for tx2 in range(int_nx2)]
    coords = []
    for ty2 in range(int_ny2):
        for tx2 in range(int_nx2):
            x0 = tx2 * int_read_size2
            y0 = ty2 * int_read_size2
            block = (x0, x0 + int_read_size2 - 1, y0, y0 + int_read_size2 - 1)
            if any(_rects_intersect(block, rect) for rect in rects):
                coords.append((tx2, ty2))
    return coords


def _stage1_coords_with_data(slide, int_nx1: int, int_ny1: int, int_read_size1: int) -> list[tuple[int, int]]:
    rects = [
        tuple(int(v) for v in rect)
        for rect in getattr(slide, "data_envelope_rectangles", [])
        if len(rect) == 4
    ]
    if not rects:
        return [(tx1, ty1) for ty1 in range(int_ny1) for tx1 in range(int_nx1)]
    coords = []
    for ty1 in range(int_ny1):
        for tx1 in range(int_nx1):
            x0 = tx1 * int_read_size1
            y0 = ty1 * int_read_size1
            block = (x0, x0 + int_read_size1 - 1, y0, y0 + int_read_size1 - 1)
            if any(_rects_intersect(block, rect) for rect in rects):
                coords.append((tx1, ty1))
    return coords


def _tile_intersects_data_envelope(slide, level: int, tile_x: int, tile_y: int) -> bool:
    rects = [
        tuple(int(v) for v in rect)
        for rect in getattr(slide, "data_envelope_rectangles", [])
        if len(rect) == 4
    ]
    if not rects:
        return True
    int_read_size = STAGE_READ_SIZE[level]
    x0 = tile_x * int_read_size
    y0 = tile_y * int_read_size
    tile_rect = (x0, x0 + int_read_size - 1, y0, y0 + int_read_size - 1)
    return any(_rects_intersect(tile_rect, rect) for rect in rects)


def _stage0_children(tx1: int, ty1: int, nx0: int, ny0: int) -> list[tuple[int, int]]:
    return [(x, y) for y in range(ty1 * 4, min(ny0, ty1 * 4 + 4))
            for x in range(tx1 * 4, min(nx0, tx1 * 4 + 4))]


def _write_philips_detail_rows(slide, apply_color, stage0_dir, missing_children, tile_size, check_cancelled):
    # The SDK runs in a separate process. Read up to four tiles per request
    # while limiting the decoded region to a single row of detail tiles.
    for y, row in groupby(missing_children, key=itemgetter(1)):
        columns = [x for x, _ in row if not _tile_result_exists(stage0_dir / f"{x}_{y}.jpeg")]
        if not columns:
            continue
        if check_cancelled:
            check_cancelled()
        first_x = columns[0]
        width = (columns[-1] - first_x + 1) * tile_size
        region = slide.read_region((first_x * tile_size, y * tile_size), 0, (width, tile_size))
        with closing(_correct_region(region, apply_color)) as rgb:
            for x in columns:
                path = stage0_dir / f"{x}_{y}.jpeg"
                if not _tile_result_exists(path):
                    left = (x - first_x) * tile_size
                    with closing(rgb.crop((left, 0, left + tile_size, tile_size))) as tile:
                        _store_tile_or_blank(tile, path)


def _generate_stage1_block(
    slide,
    _to_srgb,
    stage0_dir: Path,
    stage1_dir: Path,
    tx1: int,
    ty1: int,
    int_nx0: int,
    int_ny0: int,
    *,
    check_cancelled=None,
) -> tuple[bool, int, int]:
    int_read_size1 = STAGE_READ_SIZE[1]
    int_tile_out = TILE_SIZE_OUT
    path_tile1 = stage1_dir / f"{tx1}_{ty1}.jpeg"
    children = _stage0_children(tx1, ty1, int_nx0, int_ny0)
    missing_children = [(x, y) for x, y in children if not _tile_result_exists(stage0_dir / f"{x}_{y}.jpeg")]
    if not missing_children and _tile_result_exists(path_tile1):
        return True, len(children), 0

    use_philips_rows = isinstance(slide, PhilipsSlideProxy)
    if use_philips_rows or _use_small_tile_buffers():
        if not _tile_result_exists(path_tile1):
            location = (tx1 * int_read_size1, ty1 * int_read_size1)
            tile = render_tile_rgb(
                slide, location, int_read_size1, int_tile_out, _to_srgb,
                bounded=True, check_cancelled=check_cancelled,
            )
            with closing(tile):
                _store_tile_or_blank(tile, path_tile1)
        if use_philips_rows:
            _write_philips_detail_rows(
                slide, _to_srgb, stage0_dir, missing_children, int_tile_out, check_cancelled,
            )
            return _tile_result_exists(path_tile1), len(children), 1
        for x, y in missing_children:
            path = stage0_dir / f"{x}_{y}.jpeg"
            if not _tile_result_exists(path):
                location = (x * int_tile_out, y * int_tile_out)
                tile = render_tile_rgb(
                    slide, location, int_tile_out, int_tile_out, _to_srgb,
                    bounded=True, check_cancelled=check_cancelled,
                )
                with closing(tile):
                    _store_tile_or_blank(tile, path)
        return _tile_result_exists(path_tile1), len(children), 1

    obj_region = slide.read_region(
        (tx1 * int_read_size1, ty1 * int_read_size1),
        0,
        (int_read_size1, int_read_size1),
    )
    with closing(_correct_region(obj_region, _to_srgb)) as obj_rgb:
        if not _tile_result_exists(path_tile1):
            obj_tile1 = obj_rgb.resize((int_tile_out, int_tile_out), Image.LANCZOS)
            try:
                _store_tile_or_blank(obj_tile1, path_tile1)
            finally:
                obj_tile1.close()

        for tx0, ty0 in missing_children:
            path_tile0 = stage0_dir / f"{tx0}_{ty0}.jpeg"
            if _tile_result_exists(path_tile0):
                continue
            int_bx = (tx0 % 4) * int_tile_out
            int_by = (ty0 % 4) * int_tile_out
            obj_tile0 = obj_rgb.crop((int_bx, int_by, int_bx + int_tile_out, int_by + int_tile_out))
            try:
                _store_tile_or_blank(obj_tile0, path_tile0)
            finally:
                obj_tile0.close()
        return _tile_result_exists(path_tile1), len(children), 1


def _compose_stage2_from_stage1(
    stage1_dir: Path,
    stage2_dir: Path,
    tx2: int,
    ty2: int,
    int_nx1: int,
    int_ny1: int,
    *,
    require_all_children: bool,
) -> bool:
    path_tile2 = stage2_dir / f"{tx2}_{ty2}.jpeg"
    if _tile_result_exists(path_tile2):
        return True

    int_tile_out = TILE_SIZE_OUT
    list_children: list[tuple[int, int, Path]] = []
    bool_all_children_ready = True
    int_expected_children = 0
    for sub_ty in range(2):
        for sub_tx in range(2):
            tx1 = tx2 * 2 + sub_tx
            ty1 = ty2 * 2 + sub_ty
            if tx1 >= int_nx1 or ty1 >= int_ny1:
                continue
            int_expected_children += 1
            path_child = stage1_dir / f"{tx1}_{ty1}.jpeg"
            bool_child_ready = _tile_result_exists(path_child)
            bool_all_children_ready = bool_all_children_ready and bool_child_ready
            if require_all_children and not bool_child_ready:
                return False
            if path_child.exists():
                list_children.append((sub_tx, sub_ty, path_child))

    if not list_children:
        if int_expected_children > 0 and bool_all_children_ready:
            _mark_blank_tile(path_tile2)
            return True
        return False

    obj_canvas = Image.new("RGB", (int_tile_out * 2, int_tile_out * 2), (255, 255, 255))
    try:
        for sub_tx, sub_ty, path_child in list_children:
            with Image.open(str(path_child)) as obj_child:
                obj_rgb = obj_child.convert("RGB")
                try:
                    obj_canvas.paste(obj_rgb, (sub_tx * int_tile_out, sub_ty * int_tile_out))
                finally:
                    obj_rgb.close()
        obj_tile2 = obj_canvas.resize((int_tile_out, int_tile_out), Image.LANCZOS)
        try:
            if _image_has_visible_content(obj_tile2):
                _save_jpeg(obj_tile2, path_tile2, settings.TILE_QUALITY)
            else:
                _mark_blank_tile(path_tile2)
        finally:
            obj_tile2.close()
        return _tile_result_exists(path_tile2)
    finally:
        obj_canvas.close()


def generate_priority_single_tile(
    filename: str,
    file_path: str,
    level: int,
    tile_x: int,
    tile_y: int,
    slide=None,
    apply_color=None,
    store_blank: bool = False,
    cancel_event: threading.Event | None = None,
) -> bool:
    """Generate only the viewer-requested tile instead of a whole stage-2 block."""
    def _cancelled() -> bool:
        return bool(cancel_event is not None and cancel_event.is_set())

    if _cancelled():
        return False
    path_target = _target_tile_path_for_file(file_path, level, tile_x, tile_y)
    if _tile_result_exists(path_target):
        if tile_cache_matches_file(filename, file_path):
            return True
        invalidate_tiles(filename, file_path)
    if level < 0 or level >= STAGE_COUNT:
        return False

    tx2, ty2 = _stage2_coord_for_tile(level, tile_x, tile_y)
    progress_key = slide_cache_key(file_path)
    lock = _get_priority_block_lock(progress_key, tx2, ty2)
    with lock:
        if _cancelled():
            return False
        if _tile_result_exists(path_target):
            if tile_cache_matches_file(filename, file_path):
                return True
            invalidate_tiles(filename, file_path)

        bool_close_slide = slide is None
        if slide is None:
            if _cancelled():
                return False
            slide = _open_slide(file_path)
        try:
            if _cancelled():
                return False
            if apply_color is None:
                _to_srgb, _ = build_color_corrector(slide)
            else:
                _to_srgb = apply_color
            int_w0, int_h0 = slide.dimensions
            int_read_size = STAGE_READ_SIZE[level]
            int_nx = max(1, math.ceil(int_w0 / int_read_size))
            int_ny = max(1, math.ceil(int_h0 / int_read_size))
            if tile_x < 0 or tile_y < 0 or tile_x >= int_nx or tile_y >= int_ny:
                return False
            if not _tile_intersects_data_envelope(slide, level, tile_x, tile_y):
                return False

            def check_cancelled() -> None:
                if _cancelled():
                    raise InterruptedError("Tile request cancelled")

            try:
                with closing(render_tile_rgb(
                    slide, (tile_x * int_read_size, tile_y * int_read_size),
                    int_read_size, TILE_SIZE_OUT, _to_srgb, check_cancelled=check_cancelled,
                )) as tile:
                    if _cancelled():
                        return False
                    _store_tile_or_blank(tile, path_target, store_blank=store_blank)
                return _tile_result_exists(path_target)
            except InterruptedError:
                if _cancelled():
                    return False
                raise
        finally:
            if bool_close_slide:
                try:
                    slide.close()
                except Exception:
                    pass


def generate_priority_tile_block(
    filename: str,
    file_path: str,
    level: int,
    tile_x: int,
    tile_y: int,
    slide=None,
    apply_color=None,
) -> bool:
    """Generate the stage-1 block(s) needed for a requested tile immediately."""
    path_target = _target_tile_path_for_file(file_path, level, tile_x, tile_y)
    if _tile_result_exists(path_target):
        if tile_cache_matches_file(filename, file_path):
            return True
        invalidate_tiles(filename, file_path)

    tx2, ty2 = _stage2_coord_for_tile(level, tile_x, tile_y)
    progress_key = slide_cache_key(file_path)
    lock = _get_priority_block_lock(progress_key, tx2, ty2)
    with lock:
        if _tile_result_exists(path_target):
            if tile_cache_matches_file(filename, file_path):
                return True
            invalidate_tiles(filename, file_path)

        bool_close_slide = slide is None
        if slide is None:
            slide = _open_slide(file_path)
        try:
            if apply_color is None:
                _to_srgb, _ = build_color_corrector(slide)
            else:
                _to_srgb = apply_color

            int_w0, int_h0 = slide.dimensions
            list_stage_nx = []
            list_stage_ny = []
            for int_stage in range(STAGE_COUNT):
                int_scene_tile = STAGE_READ_SIZE[int_stage]
                list_stage_nx.append(max(1, math.ceil(int_w0 / int_scene_tile)))
                list_stage_ny.append(max(1, math.ceil(int_h0 / int_scene_tile)))

            tiles_dir = get_tiles_dir_for_path(file_path)
            for int_stage in range(STAGE_COUNT):
                (tiles_dir / str(int_stage)).mkdir(parents=True, exist_ok=True)
            stage0_dir = tiles_dir / "0"
            stage1_dir = tiles_dir / "1"
            stage2_dir = tiles_dir / "2"

            int_read_size1 = STAGE_READ_SIZE[1]
            int_nx1 = list_stage_nx[1]
            int_ny1 = list_stage_ny[1]
            int_nx0 = list_stage_nx[0]
            int_ny0 = list_stage_ny[0]
            list_stage1_coords = _stage1_coords_with_data(slide, int_nx1, int_ny1, int_read_size1)
            set_stage1_coords = set(list_stage1_coords)

            if level == 2:
                coords_needed = [
                    (tile_x * 2 + sub_tx, tile_y * 2 + sub_ty)
                    for sub_ty in range(2)
                    for sub_tx in range(2)
                    if tile_x * 2 + sub_tx < int_nx1 and tile_y * 2 + sub_ty < int_ny1
                ]
            else:
                coords_needed = [_stage1_coord_for_tile(level, tile_x, tile_y)]

            bool_generated_any = False
            for tx1, ty1 in coords_needed:
                if tx1 < 0 or ty1 < 0 or tx1 >= int_nx1 or ty1 >= int_ny1:
                    continue
                if (tx1, ty1) not in set_stage1_coords:
                    continue
                _generate_stage1_block(slide, _to_srgb, stage0_dir, stage1_dir, tx1, ty1, int_nx0, int_ny0)
                bool_generated_any = True

            if level == 2:
                _compose_stage2_from_stage1(
                    stage1_dir,
                    stage2_dir,
                    tile_x,
                    tile_y,
                    int_nx1,
                    int_ny1,
                    require_all_children=False,
                )
            else:
                parent_tx2, parent_ty2 = _stage2_coord_for_tile(level, tile_x, tile_y)
                _compose_stage2_from_stage1(
                    stage1_dir,
                    stage2_dir,
                    parent_tx2,
                    parent_ty2,
                    int_nx1,
                    int_ny1,
                    require_all_children=True,
                )

            return _tile_result_exists(path_target) or bool_generated_any
        finally:
            if bool_close_slide:
                try:
                    slide.close()
                except Exception:
                    pass


def _generate_tiles(filename: str, file_path: str, progress: TileGenProgress) -> None:
    progress_key = slide_cache_key(file_path)
    tiles_dir = get_tiles_dir_for_path(file_path)
    partial_path = tiles_dir / PARTIAL_MARKER_NAME
    slide = None

    try:
        _yield_background_generation_to_viewer()
        if (tiles_dir / COMPLETE_MARKER_NAME).exists():
            if tiles_marker_matches_file(filename, file_path):
                progress.status = "completed"
                return
            shutil.rmtree(tiles_dir)
        if not tile_cache_matches_file(filename, file_path):
            shutil.rmtree(tiles_dir)
        tiles_dir.mkdir(parents=True, exist_ok=True)
        source_marker = {"version": COMPLETE_MARKER_VERSION, "source": _associated_label_source_stat(file_path)}
        _write_tile_marker(partial_path, source_marker)
        progress.status = "generating"

        slide = _open_slide(file_path)
        icc_hash = _slide_icc_hash(slide)
        to_srgb, color_meta = build_color_corrector(slide)
        icc_applied = bool(color_meta.get("icc_applied"))
        if icc_hash is not None and not icc_applied:
            print(f"[tile_generator] WARN {filename}: ICC profile detected but no color transform was applied")

        # Yield between reads so an interactive viewer can take priority.
        time.sleep(0.2)
        _yield_background_generation_to_viewer()
        generate_standard_thumbnail_cache(
            slide, tiles_dir, apply_color=to_srgb,
            check_cancelled=_yield_background_generation_to_viewer,
        )
        _yield_background_generation_to_viewer()
        generate_associated_label_cache(slide, tiles_dir, file_path)

        width, height = slide.dimensions
        dimensions = [(max(1, math.ceil(width / span)), max(1, math.ceil(height / span)))
                      for span in STAGE_READ_SIZE]
        (nx0, ny0), (nx1, ny1), (nx2, ny2) = dimensions
        stage0_dir, stage1_dir, stage2_dir = [tiles_dir / str(level) for level in range(STAGE_COUNT)]
        stage1_coords = _stage1_coords_with_data(slide, nx1, ny1, STAGE_READ_SIZE[1])
        stage2_coords = _stage2_coords_with_data(slide, nx2, ny2, STAGE_READ_SIZE[2])
        progress.total_tiles = len(stage1_coords) + len(stage2_coords) + sum(
            len(_stage0_children(x, y, nx0, ny0)) for x, y in stage1_coords
        )
        done_stage1: set[tuple[int, int]] = set()
        progress.current_level = 1
        while len(done_stage1) < len(stage1_coords):
            _yield_background_generation_to_viewer()
            coordinates = _next_stage1_coord(progress_key, stage1_coords, done_stage1)
            if coordinates is None:
                raise RuntimeError("Tile work list ended before all blocks were generated")
            x, y = coordinates
            stage1_saved, stage0_count, _ = _generate_stage1_block(
                slide, to_srgb, stage0_dir, stage1_dir, x, y, nx0, ny0,
                check_cancelled=_yield_background_generation_to_viewer,
            )
            if not stage1_saved:
                raise RuntimeError(f"Tile block {x},{y} was not saved")
            done_stage1.add(coordinates)
            progress.generated_tiles += 1 + stage0_count

        progress.current_level = 2
        for x, y in stage2_coords:
            _yield_background_generation_to_viewer()
            saved = _compose_stage2_from_stage1(stage1_dir, stage2_dir, x, y, nx1, ny1, require_all_children=False)
            if not saved and not generate_priority_single_tile(filename, file_path, 2, x, y, slide, to_srgb):
                raise RuntimeError(f"Overview tile {x},{y} was not saved")
            progress.generated_tiles += 1

        if not source_marker_matches_file_stat(source_marker, file_path):
            raise RuntimeError("Slide source changed during tile generation")
        _write_complete_marker(tiles_dir, icc_hash, icc_applied, slide=slide, file_path=file_path)
        partial_path.unlink(missing_ok=True)
        progress.status = "completed"

        try:
            from app import slide_store
            slide_store.mark_tiles_ready_threadsafe(file_path)
        except Exception as exc:
            print(f"[tile_generator] mark_tiles_ready failed ({filename}): {exc}")
    except _TileGenerationDeferred as exc:
        progress.status = "pending"
        progress.error = str(exc)
    except Exception as exc:
        progress.status = "error"
        progress.error = str(exc)
        print(f"[tile_generator] generation failed ({filename}): {exc}")
    finally:
        if slide is not None:
            try:
                slide.close()
            except Exception as exc:
                print(f"[tile_generator] slide close failed ({filename}): {exc}")

        def expire_progress():
            with _progress_lock:
                if _progress.get(progress_key) is progress:
                    _progress.pop(progress_key, None)

        timer = threading.Timer(60, expire_progress)
        timer.daemon = True
        timer.start()
