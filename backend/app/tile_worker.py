"""text text text text text.

text:
- text text text text, DB text text text text text text(.complete JSON) text ICC text
  text text text text text. text text tile dir text + DB text text.
  (DB/text text text stale text text text text text)
- text text DB text text `bool_tiles_ready=False` text text text.
- text text text text text text text text text.
- text text text text text text (text/CPU text text).
- auto_ai text text `has_any_pending_tiles()` text text text text text text.

Claude.md text text (str_/int_/bool_/list_/dict_ text).
"""

import asyncio
import os
import time
from pathlib import Path
from typing import Optional

# text text text executor — cpu_layout text text text text.
# (text text text ThreadPoolExecutor text cores text text text text text)
from app.cpu_layout import INT_TILE, bg_executor as _bg_executor
from app.memory_budget import get_memory_budget
from app.priority import viewer_recent


SCAN_INTERVAL_SECONDS = 20
# janitor text text — text text text. 20s * 15 = 5text text text.
JANITOR_EVERY_N_SCANS = 15


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except Exception:
        return max(1, int(default))


def _env_float(name: str, default: float) -> float:
    try:
        return max(1.0, float(os.environ.get(name, default)))
    except Exception:
        return max(1.0, float(default))


VIEWER_RECENT_SECONDS = _env_float("MEDIAUTO_TILE_WORKER_VIEWER_RECENT_SEC", 60.0)
BUSY_PARALLELISM = _env_int("MEDIAUTO_TILE_WORKER_BUSY_PARALLELISM", 1)
IDLE_PARALLELISM = _env_int("MEDIAUTO_TILE_WORKER_IDLE_PARALLELISM", max(1, min(INT_TILE, 2)))
VALIDATE_PER_SCAN = _env_int("MEDIAUTO_TILE_WORKER_VALIDATE_PER_SCAN", 12)

_worker_task: Optional[asyncio.Task] = None
_int_scan_count = 0
_dict_running_log_ts: dict[str, float] = {}
_RUNNING_LOG_THROTTLE_SEC = 120.0
_retry_after: dict[str, float] = {}
_RETRY_DELAY_SECONDS = 60


def _log_generation_running(str_filename: str, str_full_path: str) -> None:
    str_key = str_full_path or str_filename
    float_now = time.monotonic()
    if _dict_running_log_ts.get(str_key, 0.0) + _RUNNING_LOG_THROTTLE_SEC > float_now:
        return
    _dict_running_log_ts[str_key] = float_now
    print(f"[tile_worker] generation already running, skip: {str_filename}")


async def _source_is_readable(filename: str, file_path: str) -> bool:
    def check() -> None:
        if not file_path or not Path(file_path).is_file():
            raise FileNotFoundError(file_path or "No slide path was registered")
        with Path(file_path).open("rb"):
            pass

    try:
        await asyncio.get_running_loop().run_in_executor(_bg_executor, check)
    except OSError as exc:
        _retry_after[file_path] = time.monotonic() + _RETRY_DELAY_SECONDS
        print(f"[tile_worker] source unavailable, will retry: {filename} ({exc})")
        return False
    return True


def _adaptive_parallelism(int_pending: int) -> int:
    if int_pending <= 0:
        return 0
    memory = get_memory_budget()
    if memory.critical:
        return 0
    if memory.compact or memory.pressured:
        return 1
    int_target = BUSY_PARALLELISM if viewer_recent(VIEWER_RECENT_SECONDS) else IDLE_PARALLELISM
    return max(1, min(int_pending, INT_TILE, int_target))


async def _process_one_slide(dict_slide: dict, bool_allow_generate: bool = True) -> bool:
    """text text text — text(True) text True, skip text text False."""
    from app import tile_generator, slide_store

    str_full_path = dict_slide.get("str_full_path") or ""
    str_filename = dict_slide.get("str_filename") or ""
    str_rel_path = dict_slide.get("str_rel_path") or ""

    if tile_generator.is_generation_running(str_filename, str_full_path):
        _log_generation_running(str_filename, str_full_path)
        return False

    if not await _source_is_readable(str_filename, str_full_path):
        return False

    # 2) Fast marker check. Deep validation belongs to explicit generation/repair paths.
    loop = asyncio.get_running_loop()
    try:
        bool_valid = await loop.run_in_executor(
            _bg_executor, tile_generator.tiles_marker_matches_file, str_filename, str_full_path
        )
    except Exception as e:
        print(f"[tile_worker] tiles_marker_matches_file error {str_filename}: {e}")
        bool_valid = False

    if bool_valid:
        print(f"[tile_worker] marker valid, syncing DB: {str_filename}")
        await slide_store.mark_tiles_ready(str_rel_path, str_filename, True)
        return True

    if not bool_allow_generate:
        return False

    print(f"[tile_worker] generating tiles: {str_filename}")
    future = tile_generator.start_generation(str_filename, str_full_path, executor=_bg_executor)
    if future is not None:
        await asyncio.shield(asyncio.wrap_future(future))
    bool_valid_after = await loop.run_in_executor(
        _bg_executor, tile_generator.tiles_marker_matches_file, str_filename, str_full_path
    )
    await slide_store.mark_tiles_ready(str_rel_path, str_filename, bool_valid_after)
    if bool_valid_after:
        print(f"[tile_worker] done: {str_filename}")
        return True
    progress = tile_generator.get_progress(str_filename, str_full_path)
    if get_memory_budget().critical or (progress and progress["status"] == "pending"):
        return False
    _retry_after[str_full_path] = time.monotonic() + _RETRY_DELAY_SECONDS
    print(f"[tile_worker] generation did not produce valid tiles: {str_filename}")
    return False


async def _check_one_slide(dict_slide: dict) -> str:
    """Check source and cache availability without starting generation."""
    from app import tile_generator, slide_store

    str_full_path = dict_slide.get("str_full_path") or ""
    str_filename = dict_slide.get("str_filename") or ""
    str_rel_path = dict_slide.get("str_rel_path") or ""

    if _retry_after.get(str_full_path, 0) > time.monotonic():
        return "retry_wait"
    _retry_after.pop(str_full_path, None)

    if tile_generator.is_generation_running(str_filename, str_full_path):
        _log_generation_running(str_filename, str_full_path)
        return "running"

    if not await _source_is_readable(str_filename, str_full_path):
        from app.routers.file_operations import recover_slide_source

        recovered = await recover_slide_source(dict_slide)
        if recovered is None:
            return "retry_wait"
        print(f"[tile_worker] recovered slide source: {str_full_path} -> {recovered['str_full_path']}")
        _retry_after.pop(str_full_path, None)
        dict_slide.update(recovered)
        str_full_path = recovered["str_full_path"]
        str_rel_path = recovered["str_rel_path"]
        if tile_generator.is_generation_running(str_filename, str_full_path):
            return "running"

    loop = asyncio.get_running_loop()
    try:
        bool_valid = await loop.run_in_executor(
            _bg_executor, tile_generator.tiles_marker_matches_file, str_filename, str_full_path
        )
    except Exception as e:
        print(f"[tile_worker] tiles_marker_matches_file error {str_filename}: {e}")
        bool_valid = False

    if bool_valid:
        print(f"[tile_worker] marker valid, syncing DB: {str_filename}")
        await slide_store.mark_tiles_ready(str_rel_path, str_filename, True)
        return "ready"

    return "needs_generation"


async def _startup_validate_all() -> None:
    """Fast startup pass: sync DB from .complete marker/file stat only.

    Deep OpenSlide/ICC validation is intentionally skipped here so server
    startup does not open every cached WSI.  Full validation still happens in
    tile_generator.tiles_are_valid() before reuse/generation paths that need it.
    """
    from app.database import is_db_connected, get_db
    from app import tile_generator, slide_store

    if not is_db_connected():
        return
    db = get_db()

    int_checked = 0
    int_reset = 0
    loop = asyncio.get_running_loop()
    cursor = db.slides.find(
        {"bool_tiles_ready": True},
        {
            "str_filename": 1,
            "str_full_path": 1,
            "str_rel_path": 1,
            "_id": 0,
        },
    )
    async for dict_slide in cursor:
        int_checked += 1
        str_filename = dict_slide.get("str_filename") or ""
        str_full_path = dict_slide.get("str_full_path") or ""
        str_rel_path = dict_slide.get("str_rel_path") or ""
        if not str_filename or not str_full_path:
            continue
        try:
            bool_valid = await loop.run_in_executor(
                _bg_executor,
                tile_generator.tiles_marker_matches_file,
                str_filename,
                str_full_path,
            )
        except Exception as e:
            print(f"[tile_worker] validate error {str_filename}: {e}")
            continue
        if bool_valid:
            continue
        await slide_store.mark_tiles_ready(str_rel_path, str_filename, False)
        int_reset += 1
        print(f"[tile_worker] stale marker → queued for regen: {str_filename}")

    if int_checked:
        print(f"[tile_worker] startup validation: checked={int_checked} reset={int_reset}")


async def _scan_once() -> None:
    from app.database import is_db_connected
    from app import slide_store

    if not is_db_connected():
        return

    list_pending = await slide_store.list_slides_missing_tiles()
    if not list_pending:
        return

    int_parallelism = _adaptive_parallelism(len(list_pending))
    print(
        f"[tile_worker] {len(list_pending)} slide(s) pending tile generation "
        f"(parallelism={int_parallelism})"
    )
    int_validate_limit = max(int_parallelism, VALIDATE_PER_SCAN)
    list_to_generate: list[dict] = []
    list_results = []

    checked = 0
    for dict_slide in list_pending:
        try:
            str_status = await _check_one_slide(dict_slide)
        except Exception as e:
            list_results.append(e)
            continue
        if str_status == "needs_generation" and len(list_to_generate) < int_parallelism:
            list_to_generate.append(dict_slide)
        if str_status in {"ready", "needs_generation"}:
            checked += 1
            if checked >= int_validate_limit:
                break

    if list_to_generate:
        list_results.extend(await asyncio.gather(
            *(_process_one_slide(dict_slide, True) for dict_slide in list_to_generate),
            return_exceptions=True,
        ))

    for result in list_results:
        if isinstance(result, Exception):
            import traceback
            print(f"[tile_worker] slide error: {result}\n{''.join(traceback.format_exception(result))}")


async def _worker_loop() -> None:
    print(f"[tile_worker] loop started (scan every {SCAN_INTERVAL_SECONDS}s)")
    try:
        await _startup_validate_all()
    except Exception as e:
        import traceback
        print(f"[tile_worker] startup validation error: {e}\n{traceback.format_exc()}")
    global _int_scan_count
    while True:
        try:
            await _scan_once()
            _int_scan_count += 1
            if _int_scan_count % JANITOR_EVERY_N_SCANS == 0:
                from app import tile_janitor
                await tile_janitor.run_janitor_once()
        except asyncio.CancelledError:
            print("[tile_worker] cancelled")
            raise
        except Exception as e:
            import traceback
            print(f"[tile_worker] loop error: {e}\n{traceback.format_exc()}")
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)


async def start_tile_worker() -> None:
    global _worker_task
    if _worker_task is not None:
        return
    _worker_task = asyncio.create_task(_worker_loop())


async def stop_tile_worker() -> None:
    global _worker_task
    if _worker_task is None:
        return
    _worker_task.cancel()
    try:
        await _worker_task
    except asyncio.CancelledError:
        pass
    _worker_task = None
    print("[tile_worker] stopped")


def is_tile_worker_running() -> bool:
    return _worker_task is not None and not _worker_task.done()
