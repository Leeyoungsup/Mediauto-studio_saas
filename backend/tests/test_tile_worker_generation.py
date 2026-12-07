import asyncio
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from app import auto_ai, database, philips_proxy, slide_store, tile_generator as tiles, tile_worker
from app.memory_budget import GIB, MemoryBudget
from app.routers import slides


@pytest.mark.parametrize("total_ram", [32, 64])
def test_philips_groups_missing_detail_tiles_by_row(tmp_path, monkeypatch, total_ram):
    monkeypatch.setattr(tiles, "TILE_SIZE_OUT", 4)
    monkeypatch.setattr(tiles, "STAGE_READ_SIZE", [4, 16, 32])
    monkeypatch.setattr(tiles, "get_memory_budget", lambda: MemoryBudget(total_ram * GIB, 16 * GIB))
    slide = philips_proxy.PhilipsSlideProxy.__new__(philips_proxy.PhilipsSlideProxy)
    slide.level_downsamples = [1, 4]
    reads = []

    def read_region(location, level, size):
        reads.append((location, level, size))
        left, top = location
        width, height = size
        image = Image.new("RGBA", size)
        image.putdata([(left + x, top + y, 90, 255) for y in range(height) for x in range(width)])
        return image

    slide.read_region = read_region
    saved = {}

    def store_tile(image, path):
        saved[path] = image.getpixel((0, 0)), image.getpixel((3, 3))
        tiles._mark_blank_tile(path)

    monkeypatch.setattr(tiles, "_store_tile_or_blank", store_tile)
    stage0, stage1 = tmp_path / "0", tmp_path / "1"
    # Skip an entire cached row and preserve a cached tile inside a missing row.
    for x in range(4, 8):
        tiles._mark_blank_tile(stage0 / f"{x}_8.jpeg")
    tiles._mark_blank_tile(stage0 / "5_9.jpeg")
    check_cancelled = Mock()
    assert tiles._generate_stage1_block(
        slide, lambda image: image, stage0, stage1, 1, 2, 8, 11,
        check_cancelled=check_cancelled,
    ) == (True, 12, 1)
    assert reads == [
        ((16, 32), 1, (4, 4)),
        ((16, 36), 0, (16, 4)),
        ((16, 40), 0, (16, 4)),
    ]
    assert check_cancelled.call_count == len(reads)
    assert stage0 / "5_9.jpeg" not in saved
    assert saved[stage0 / "6_9.jpeg"] == ((24, 36, 90), (27, 39, 90))
    assert saved[stage0 / "7_10.jpeg"] == ((28, 40, 90), (31, 43, 90))


def test_whole_slide_generation_is_reserved_while_waiting_for_executor(tmp_path, monkeypatch):
    monkeypatch.setattr(tiles, "_progress", {})
    monkeypatch.setattr(tiles.settings, "TILES_DIR", str(tmp_path / "tiles"))
    tile_executor = Mock()
    background_executor = Mock()
    pending = Future()
    tile_executor.submit.return_value = pending
    source = str(tmp_path / "slide.i2syntax")

    monkeypatch.setattr(tiles, "get_memory_budget", lambda: MemoryBudget(32 * GIB, GIB))
    assert tiles.start_generation("slide.i2syntax", source, executor=tile_executor) is None
    tile_executor.submit.assert_not_called()
    monkeypatch.setattr(tiles, "get_memory_budget", lambda: MemoryBudget(32 * GIB, 16 * GIB))
    assert tiles.start_generation("slide.i2syntax", source, executor=tile_executor) is pending
    assert tiles.is_generation_running("slide.i2syntax", source)
    monkeypatch.setattr(tiles, "get_memory_budget", lambda: MemoryBudget(32 * GIB, GIB))
    assert tiles.start_generation("slide.i2syntax", source, executor=background_executor) is pending
    tile_executor.submit.assert_called_once()
    background_executor.submit.assert_not_called()


@pytest.mark.parametrize("source_changed", [False, True])
@pytest.mark.parametrize("deferred", [False, True])
def test_worker_resumes_only_when_partial_tiles_belong_to_current_source(tmp_path, monkeypatch, source_changed, deferred):
    monkeypatch.setattr(tiles.settings, "TILES_DIR", str(tmp_path / "tiles"))
    monkeypatch.setattr(tiles, "STAGE_READ_SIZE", [4, 16, 32])
    monkeypatch.setattr(tiles, "TILE_SIZE_OUT", 4)
    memory = MemoryBudget(64 * GIB, 40 * GIB)
    monkeypatch.setattr(tiles, "get_memory_budget", lambda: memory)
    monkeypatch.setattr(tiles, "viewer_recent", lambda _: False)
    monkeypatch.setattr(tiles, "generate_standard_thumbnail_cache", Mock())
    monkeypatch.setattr(tiles, "generate_associated_label_cache", Mock())
    monkeypatch.setattr(tiles, "build_color_corrector", lambda _: (lambda image: image, {}))
    monkeypatch.setattr(slide_store, "mark_tiles_ready_threadsafe", Mock())
    source = tmp_path / "slide.i2syntax"
    source.write_bytes(b"source")
    cache = tiles.get_tiles_dir_for_path(str(source))

    class Slide:
        dimensions = (32, 16)
        properties = {}
        color_profile = None

        def __init__(self, fail):
            self.reads = []
            self.fail = fail
            self.close = Mock()

        def read_region(self, location, level, size):
            nonlocal memory
            self.reads.append(location)
            if self.fail:
                if deferred:
                    memory = MemoryBudget(64 * GIB, GIB)
                elif location == (16, 0):
                    raise OSError("temporary read failure")
            return Image.new("RGB", size, (120, 70, 40))

    first, second = Slide(fail=True), Slide(fail=False)
    monkeypatch.setattr(tiles, "_open_slide", Mock(side_effect=[first, second]))
    progress = tiles.TileGenProgress()
    tiles._generate_tiles(source.name, str(source), progress)
    assert progress.status == ("pending" if deferred else "error")
    assert (cache / "0" / "0_0.jpeg").is_file()
    assert (cache / tiles.PARTIAL_MARKER_NAME).is_file()
    assert not (cache / tiles.COMPLETE_MARKER_NAME).exists()
    first.close.assert_called_once()

    if source_changed:
        source.write_bytes(b"replacement source")
    memory = MemoryBudget(64 * GIB, 40 * GIB)
    progress = tiles.TileGenProgress()
    tiles._generate_tiles(source.name, str(source), progress)
    assert second.reads == ([(0, 0), (16, 0)] if source_changed else [(16, 0)])
    assert progress.status == "completed" and progress.progress == 100
    assert (cache / "2" / "0_0.jpeg").is_file()
    assert tiles.tiles_marker_matches_file(source.name, str(source))
    assert not (cache / tiles.PARTIAL_MARKER_NAME).exists()


def test_waiting_upload_does_not_mark_failed_generation_ready(tmp_path, monkeypatch):
    source = tmp_path / "slide.i2syntax"
    failed = Future()
    failed.set_result(None)
    mark_ready = AsyncMock()
    monkeypatch.setattr(tiles, "start_generation", Mock(return_value=failed))
    monkeypatch.setattr(tiles, "tiles_marker_matches_file", Mock(return_value=False))
    monkeypatch.setattr(slide_store, "mark_tiles_ready", mark_ready)
    asyncio.run(slides._run_tile_gen(source.name, str(source), True))
    mark_ready.assert_awaited_once_with("", source.name, False)


def test_background_worker_joins_shared_generation(tmp_path, monkeypatch):
    source = tmp_path / "slide.i2syntax"
    source.touch()
    completed = Future()
    completed.set_result(None)
    start = Mock(return_value=completed)
    mark_ready = AsyncMock()
    monkeypatch.setattr(tiles, "is_generation_running", lambda *_: False)
    monkeypatch.setattr(tiles, "tiles_marker_matches_file", Mock(side_effect=[False, True]))
    monkeypatch.setattr(tiles, "start_generation", start)
    monkeypatch.setattr(slide_store, "mark_tiles_ready", mark_ready)
    assert asyncio.run(tile_worker._process_one_slide({
        "str_full_path": str(source), "str_filename": source.name, "str_rel_path": "project",
    }))
    start.assert_called_once_with(source.name, str(source), executor=tile_worker._bg_executor)
    mark_ready.assert_awaited_once_with("project", source.name, True)


def test_missing_installation_source_stays_pending_and_recovers(tmp_path, monkeypatch):
    source = tmp_path / "external" / "slide.i2syntax"
    slide = {"str_full_path": str(source), "str_filename": source.name, "str_rel_path": "project"}
    mark_ready = AsyncMock()
    retry = {}
    monkeypatch.setattr(tile_worker, "_retry_after", retry)
    monkeypatch.setattr(tiles, "tiles_marker_matches_file", Mock(return_value=False))
    monkeypatch.setattr(slide_store, "mark_tiles_ready", mark_ready)
    assert asyncio.run(tile_worker._check_one_slide(slide)) == "retry_wait"
    assert asyncio.run(tile_worker._process_one_slide(slide)) is False
    mark_ready.assert_not_awaited()

    source.parent.mkdir()
    source.touch()
    retry[str(source)] = 0
    assert asyncio.run(tile_worker._check_one_slide(slide)) == "needs_generation"


def test_unavailable_slides_do_not_block_later_worker_jobs(monkeypatch):
    pending = [{"str_filename": "missing"}, {"str_filename": "usable"}]
    generate = AsyncMock(return_value=True)
    monkeypatch.setattr(database, "is_db_connected", lambda: True)
    monkeypatch.setattr(slide_store, "list_slides_missing_tiles", AsyncMock(return_value=pending))
    monkeypatch.setattr(tile_worker, "_check_one_slide", AsyncMock(side_effect=["retry_wait", "needs_generation"]))
    monkeypatch.setattr(tile_worker, "_process_one_slide", generate)
    monkeypatch.setattr(tile_worker, "VALIDATE_PER_SCAN", 1)
    monkeypatch.setattr(tile_worker, "_adaptive_parallelism", lambda _: 1)
    asyncio.run(tile_worker._scan_once())
    generate.assert_awaited_once_with(pending[1], True)


def test_discarded_cache_is_excluded_from_automatic_tile_queue(monkeypatch):
    update = AsyncMock(return_value=SimpleNamespace(matched_count=1))
    find_one = AsyncMock(return_value=None)
    collection = SimpleNamespace(update_one=update, find_one=find_one)
    monkeypatch.setattr(slide_store, "is_db_connected", lambda: True)
    monkeypatch.setattr(slide_store, "get_db", lambda: SimpleNamespace(slides=collection))

    async def exercise():
        await slide_store.mark_tiles_ready("p", "s.ndpi", False, evicted=True)
        assert update.await_args.args[1]["$set"]["bool_tiles_evicted"] is True
        await slide_store.mark_tiles_ready("p", "s.ndpi", True)
        assert update.await_args.args[1]["$set"]["bool_tiles_evicted"] is False
        assert not await slide_store.has_any_pending_tiles()
        assert not await auto_ai._should_defer_slide_for_pending_tiles({
            "bool_tiles_ready": False, "bool_tiles_evicted": True,
        })

    asyncio.run(exercise())
    find_one.assert_awaited_once_with({
        "bool_tiles_ready": {"$ne": True}, "bool_tiles_evicted": {"$ne": True},
    })


def test_installed_runtime_reports_unavailable_philips_sdk(monkeypatch):
    monkeypatch.setattr(philips_proxy, "PHILIPS_PYTHON", "")
    monkeypatch.delenv("CONDA_EXE", raising=False)
    monkeypatch.setattr(philips_proxy.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="Philips iSyntax requires the licensed SDK"):
        philips_proxy._base_command()


def test_installation_storage_check_detects_unwritable_tiles(tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(main.settings, "UPLOAD_DIR", str(tmp_path / "slides"))
    monkeypatch.setattr(main.settings, "TILES_DIR", str(tmp_path / "tiles"))
    main._validate_tile_storage()
    assert not list((tmp_path / "tiles").iterdir())

    monkeypatch.setattr(main.tempfile, "NamedTemporaryFile", Mock(side_effect=PermissionError("read-only")))
    with pytest.raises(RuntimeError, match="Tile directory is not writable"):
        main._validate_tile_storage()
