"""Slide file management endpoints."""

import asyncio
from collections import Counter
from errno import EXDEV
from functools import lru_cache
import json
import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app import slide_store, tile_generator
from app.ai_pipelines.task_state import _tasks, _tasks_lock
from app.auth import get_current_user, require_not_viewer, require_role
from app.config import settings
from app.database import get_db, is_db_connected
from app.dicom_slide import cleanup_dicom_archive_cache
from app.models import UserRole
from app.path_utils import safe_filename, safe_subpath
from app.repositories.application_store import relocate_slide_documents
from app.slide_identity import slide_cache_key
from app.slide_manager import slide_manager


router = APIRouter(dependencies=[Depends(require_not_viewer)])
_project_slide_move_lock = asyncio.Lock()


def _flatten_candidates(project: Path) -> dict[Path, str]:
    slides = {}
    multipart_folders = set()
    for root, directories, filenames in os.walk(project):
        directory = Path(root)
        # A MIRAX companion folder belongs to its slide and moves with it.
        mirax_folders = {Path(name).stem for name in filenames if Path(name).suffix.lower() == ".mrxs"}
        directories[:] = [name for name in directories
                          if not name.startswith((".", "_chunks_"))
                          and name not in mirax_folders
                          and not (directory / name).is_symlink()]
        if any(Path(name).suffix.lower() in {".vms", ".vmu"} for name in filenames):
            multipart_folders.add(directory)
        if directory == project:
            continue
        has_external_dependencies = directory in multipart_folders or any(
            parent in multipart_folders for parent in directory.parents
        )
        for name in filenames:
            source = directory / name
            if not name.startswith(".") and source.suffix.lower() in settings.SUPPORTED_EXTENSIONS:
                if not source.is_symlink() and source.is_file():
                    slides[source] = (
                        "This folder contains a VMS/VMU slide with external image files"
                        if has_external_dependencies else ""
                    )
    return slides


def _move_without_overwrite(source: Path, destination: Path) -> None:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination.name)
    if source.is_dir():
        source.rename(destination)
        return
    # Publish without replacing an existing destination, even on a concurrent upload.
    try:
        os.link(source, destination)
    except OSError as exc:
        if exc.errno != EXDEV:
            raise
        with source.open("rb") as original, destination.open("xb") as copied:
            try:
                shutil.copyfileobj(original, copied, length=1024 * 1024)
                copied.flush()
                shutil.copystat(source, destination)
            except BaseException:
                copied.close()
                destination.unlink()
                raise
    try:
        source.unlink()
    except BaseException:
        destination.unlink()
        raise


def _relocation_paths(
    source: Path, destination: Path, old_id: str, new_id: str, *, source_already_moved: bool,
) -> list[tuple[Path, Path]]:
    paths = [] if source_already_moved else [(source, destination)]
    if source.suffix.lower() == ".mrxs" and not source_already_moved:
        companion = source.with_suffix("")
        if not companion.is_dir() or companion.is_symlink():
            raise ValueError("MIRAX companion folder is unavailable")
        paths.append((companion, destination.with_suffix("")))
    for storage in (settings.ANNOTATIONS_DIR, settings.CELL_ANNOTATION_DIR, settings.TILES_DIR):
        root = Path(storage)
        if (root / old_id).exists():
            paths.append((root / old_id, root / new_id))
    ai_root = Path(settings.AI_RESULTS_DIR)
    cache_dirs = [ai_root, *(ai_root / name for name in (
        "Quanti HE", "Quanti PD-L1", "Quanti IHC", "VS IHC",
        "HE-Fit", "PD-Score", "Precise-IHC", "VS-IHC",
    ))]
    ai_paths = [path for folder in cache_dirs for path in folder.glob(f"{old_id}_*")]
    ai_paths.extend((ai_root / "user_edits").glob(f"*/*/{old_id}_*"))
    paths.extend((path, path.with_name(new_id + path.name[len(old_id):])) for path in ai_paths)
    return paths


async def _move_slide_to_project(
    source: Path, project: Path, project_name: str, *, moved_document_id: str | None = None,
) -> None:
    destination = project / source.name
    old_id = slide_cache_key(str(source))
    new_id = slide_cache_key(str(destination))
    with _tasks_lock:
        ai_running = any(task.get("slide_filename") == source.name and task.get("status") in {"queued", "running"}
                         for task in _tasks.values())
    from app.routers.cell_annotation import _export_tasks
    paths_in_use = (
        tile_generator.is_generation_running(path.name, str(path)) or slide_id in _export_tasks
        for path, slide_id in ((source, old_id), (destination, new_id))
    )
    if ai_running or any(paths_in_use):
        raise ValueError("Slide processing is in progress")
    paths = _relocation_paths(source, destination, old_id, new_id, source_already_moved=moved_document_id is not None)
    if any(old_path.is_symlink() for old_path, _ in paths):
        raise ValueError("Slide data uses a symbolic link")
    if any(target.exists() or target.is_symlink() for _, target in paths):
        raise FileExistsError("Destination file, companion folder or slide data already exists")
    await asyncio.to_thread(slide_manager.close, old_id)
    moved = []
    try:
        for old_path, new_path in paths:
            await asyncio.to_thread(_move_without_overwrite, old_path, new_path)
            moved.append((old_path, new_path))
        upload_root = Path(settings.UPLOAD_DIR).resolve()
        await relocate_slide_documents(
            source.parent.relative_to(upload_root).as_posix(), project_name, source.name,
            old_id, new_id, str(destination),
            {str(old_path.resolve()): str(new_path) for old_path, new_path in moved},
            expected_document_id=moved_document_id,
        )
    except BaseException:
        for old_path, new_path in reversed(moved):
            await asyncio.to_thread(_move_without_overwrite, new_path, old_path)
        raise


async def _finish_slide_move(
    source: Path, project: Path, project_name: str, *, moved_document_id: str | None = None,
) -> None:
    task = asyncio.create_task(
        _move_slide_to_project(source, project, project_name, moved_document_id=moved_document_id)
    )
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


def _file_version(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@lru_cache(maxsize=128)
def _matches_moved_slide(path: Path, version: tuple[int, ...], expected_hash: str) -> bool:
    from app.routers.slides import _hash_file

    return _hash_file(path) == expected_hash and _file_version(path) == version


async def recover_slide_source(document: dict) -> dict | None:
    """Recover a stale path using the registered relative path or the slide's SHA-256."""
    document_id = document.get("_id")
    filename = document.get("str_filename")
    folder = document.get("str_rel_path")
    stored_path = document.get("str_full_path")
    if not document_id or not filename or not folder or not stored_path:
        return None
    try:
        await asyncio.to_thread(Path(stored_path).stat)
        return None
    except FileNotFoundError:
        pass
    except OSError:
        return None

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    try:
        safe_filename(filename)
        registered_dir = safe_subpath(folder)
    except HTTPException:
        return None
    if registered_dir != upload_root / folder or registered_dir == upload_root:
        return None
    source = registered_dir / filename
    old_id = slide_cache_key(str(source))
    if source.is_symlink() or document.get("str_slide_id") != old_id:
        return None
    slides = get_db().slides
    if source.is_file():
        updated = await slides.update_one(
            {"_id": document_id, "str_slide_id": old_id, "str_full_path": stored_path},
            {"$set": {"str_full_path": str(source)}},
        )
        return dict(document, str_full_path=str(source)) if updated.matched_count else None

    parts = registered_dir.relative_to(upload_root).parts
    checksum = str(document.get("str_sha256") or "").lower()
    if len(parts) < 2 or source.suffix.lower() in {".mrxs", ".vms", ".vmu"} or len(checksum) != 64:
        return None
    project = upload_root / parts[0]
    destination = project / filename
    if destination.is_symlink() or not destination.is_file():
        return None
    if await slides.find_one({"str_rel_path": parts[0], "str_filename": filename}, {"_id": 1}):
        return None
    try:
        version = _file_version(destination)
        if not await asyncio.to_thread(_matches_moved_slide, destination, version, checksum):
            return None
        async with _project_slide_move_lock:
            if source.exists() or _file_version(destination) != version:
                return None
            await _finish_slide_move(source, project, parts[0], moved_document_id=document_id)
    except (OSError, ValueError) as exc:
        print(f"[file_operations] could not recover slide path ({filename}): {exc}")
        return None
    return dict(document, str_rel_path=parts[0], str_full_path=str(destination),
                str_slide_id=slide_cache_key(str(destination)))


def _cleanup_ai_caches_for_prefixes(list_prefixes: list[str]) -> list:
    list_removed = []
    ai_dir = Path(settings.AI_RESULTS_DIR)
    if not ai_dir.exists():
        return list_removed
    list_sub_dirs = [ai_dir] + [
        ai_dir / name for name in (
            "Quanti HE", "Quanti PD-L1", "Quanti IHC", "VS IHC",
            "HE-Fit", "PD-Score", "Precise-IHC", "VS-IHC",
        )
    ]
    for folder in list_sub_dirs:
        if not folder.exists() or not folder.is_dir():
            continue
        for str_prefix in list_prefixes:
            for path in folder.glob(f"{str_prefix}_*"):
                try:
                    if path.is_dir():
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        path.unlink()
                    list_removed.append(str(path))
                except Exception as exc:
                    print(f"[file_operations] AI cache cleanup failed ({path}): {exc}")
    path_user_edits = ai_dir / "user_edits"
    if path_user_edits.exists():
        for str_prefix in list_prefixes:
            for path in path_user_edits.rglob(f"{str_prefix}_*"):
                try:
                    if path.is_dir():
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        path.unlink()
                    list_removed.append(str(path))
                except Exception as exc:
                    print(f"[file_operations] user edit cleanup failed ({path}): {exc}")
    return list_removed


def _cleanup_slide_sidecar_dirs(list_keys: list[str]) -> None:
    """Remove per-slide annotation/export sidecars for cache keys or legacy stems."""
    for str_key in list_keys:
        if not str_key:
            continue
        for path_root in (
            Path(settings.ANNOTATIONS_DIR) / str_key,
            Path(__file__).resolve().parents[2] / "cell_annotation" / str_key,
        ):
            try:
                if path_root.exists():
                    shutil.rmtree(path_root, ignore_errors=True)
            except Exception as exc:
                print(f"[file_operations] sidecar cleanup failed ({path_root}): {exc}")


async def _delete_slide_file(str_path: str, str_filename: str) -> dict:
    str_filename = safe_filename(str_filename)
    target = safe_subpath(str_path) / str_filename
    if not target.exists():
        raise HTTPException(404, f"File not found: {str_filename}")

    str_slide_id = slide_cache_key(str(target))
    if slide_manager.get(str_slide_id) is not None:
        try:
            await asyncio.to_thread(slide_manager.close, str_slide_id)
        except Exception as exc:
            print(f"[file_operations] close before delete failed ({str_filename}): {exc}")

    try:
        target.unlink()
    except Exception as exc:
        raise HTTPException(500, f"File delete failed: {exc}")

    if target.suffix.lower() == ".zip":
        cleanup_dicom_archive_cache(target)

    try:
        tiles_dir = tile_generator.get_tiles_dir_for_path(str(target))
        if tiles_dir.exists():
            shutil.rmtree(tiles_dir, ignore_errors=True)
        legacy_tiles_dir = tile_generator.get_tiles_dir(str_filename)
        if legacy_tiles_dir.exists():
            shutil.rmtree(legacy_tiles_dir, ignore_errors=True)
    except Exception as exc:
        print(f"[file_operations] tiles dir cleanup failed ({str_filename}): {exc}")

    list_removed_ai = _cleanup_ai_caches_for_prefixes([
        slide_cache_key(str(target)),
        Path(str_filename).stem,
    ])
    _cleanup_slide_sidecar_dirs([
        slide_cache_key(str(target)),
        Path(str_filename).stem,
        str_filename,
    ])
    try:
        await slide_store.delete_slide(str_path, str_filename)
    except Exception as exc:
        print(f"[file_operations] DB delete failed ({str_filename}): {exc}")

    return {"filename": str_filename, "ai_files_removed": len(list_removed_ai)}


async def _log_event(*args, **kwargs):
    from app.routers.slides import _log_management_event

    await _log_management_event(*args, **kwargs)


@router.post("/project/move-slides-to-top", dependencies=[Depends(require_role(UserRole.ADMIN, UserRole.DOCTOR))])
async def move_project_slides_to_top(
    request: Request,
    name: str = Form(...),
    dict_user: dict = Depends(get_current_user),
):
    name = safe_filename(name)
    project = safe_subpath(name)
    if not project.is_dir() or project != Path(settings.UPLOAD_DIR).resolve() / name:
        raise HTTPException(404, "Project not found")
    if not is_db_connected():
        raise HTTPException(503, "Slide records are unavailable")

    moved = []
    skipped = []
    async with _project_slide_move_lock:
        candidates = await asyncio.to_thread(_flatten_candidates, project)
        root_names = {path.name.casefold() for path in project.iterdir()}
        name_counts = Counter(path.name.casefold() for path, reason in candidates.items() if not reason)
        for source, reason in sorted(candidates.items()):
            rel_path = source.relative_to(project).as_posix()
            if reason:
                skipped.append({"path": rel_path, "reason": reason})
                continue
            folded_name = source.name.casefold()
            if folded_name in root_names or name_counts[folded_name] > 1:
                skipped.append({"path": rel_path, "reason": "Another file or folder has the same name"})
                continue
            try:
                await _finish_slide_move(source, project, name)
            except (FileExistsError, ValueError) as exc:
                skipped.append({"path": rel_path, "reason": str(exc)})
            except Exception as exc:
                print(f"[file_operations] move to project failed ({rel_path}): {exc}")
                skipped.append({"path": rel_path, "reason": "Move failed. See the server log."})
            else:
                moved.append(rel_path)

    await _log_event(
        request,
        dict_user,
        str_action="project.move_slides_to_top",
        str_resource_type="project",
        str_resource_id=name,
        str_detail=f"Moved {len(moved)} slide(s) to the project top level; skipped {len(skipped)}",
        dict_extra={"str_project": name, "list_moved": moved, "list_skipped": skipped},
    )
    return {"moved": moved, "skipped": skipped}


@router.post("/file/delete")
async def delete_slide_files(
    request: Request,
    filenames_json: str = Form(...),
    path: str = Form(""),
    dict_user: dict = Depends(get_current_user),
):
    try:
        list_filenames = json.loads(filenames_json)
        if not isinstance(list_filenames, list):
            raise ValueError("filenames_json must be a JSON list")
    except Exception as exc:
        raise HTTPException(400, f"Invalid filenames_json: {exc}")

    list_results = []
    list_errors = []
    for str_fn in list_filenames:
        if not isinstance(str_fn, str) or not str_fn:
            continue
        try:
            dict_res = await _delete_slide_file(path, str_fn)
            list_results.append(dict_res)
        except HTTPException as exc:
            list_errors.append({"filename": str_fn, "error": exc.detail})
        except Exception as exc:
            list_errors.append({"filename": str_fn, "error": str(exc)})

    await _log_event(
        request,
        dict_user,
        str_action="file.delete",
        str_resource_type="file",
        str_resource_id=path.replace("\\", "/").strip("/"),
        str_detail=f"Deleted {len(list_results)} file(s) from {path or 'root'}",
        dict_extra={
            "str_rel_path": path.replace("\\", "/").strip("/"),
            "list_filenames": [result.get("filename") for result in list_results],
            "list_errors": list_errors,
        },
        dict_before={"filenames": [result.get("filename") for result in list_results], "path": path},
    )
    return {"status": "ok", "deleted": list_results, "errors": list_errors}


@router.post("/file/status")
async def set_file_status(
    request: Request,
    filenames_json: str = Form(...),
    path: str = Form(""),
    status: str = Form(""),
    scope: str = Form(""),
    dict_user: dict = Depends(get_current_user),
):
    str_scope = (scope or "").strip().lower()
    if str_scope not in {"", "ai", "annotation", "tissue_annotation", "cell_annotation"}:
        raise HTTPException(400, f"Invalid status scope: {scope}")
    if status not in slide_store.SET_SLIDE_STATUSES:
        raise HTTPException(400, f"Invalid status: {status}")
    try:
        list_filenames = json.loads(filenames_json)
        if not isinstance(list_filenames, list):
            raise ValueError("filenames_json must be a JSON list")
    except Exception as exc:
        raise HTTPException(400, f"Invalid filenames_json: {exc}")

    int_updated = 0
    for str_fn in list_filenames:
        if not isinstance(str_fn, str) or not str_fn:
            continue
        try:
            await slide_store.set_slide_status(path, str_fn, status, str_scope)
            int_updated += 1
        except Exception as exc:
            print(f"[file_operations] set_slide_status failed ({str_fn}): {exc}")
    await _log_event(
        request,
        dict_user,
        str_action="slide.status_update",
        str_resource_type="slide",
        str_resource_id=path.replace("\\", "/").strip("/"),
        str_detail=f"Set {str_scope or 'legacy'} status {status or 'none'} on {int_updated} slide(s)",
        dict_extra={
            "str_rel_path": path.replace("\\", "/").strip("/"),
            "list_filenames": [name for name in list_filenames if isinstance(name, str) and name],
            "str_status": status,
            "str_scope": str_scope,
            "int_updated": int_updated,
        },
        dict_after={"status": status, "scope": str_scope},
    )
    return {"status": "ok", "updated": int_updated}


@router.post("/file/move")
async def move_file(
    request: Request,
    filename: str = Form(...),
    src_path: str = Form(""),
    dst_path: str = Form(""),
    dict_user: dict = Depends(get_current_user),
):
    filename = safe_filename(filename)
    src = safe_subpath(src_path) / filename
    dst_dir = safe_subpath(dst_path)
    if not src.exists():
        raise HTTPException(404, "Source file not found")
    if not dst_dir.exists() or not dst_dir.is_dir():
        raise HTTPException(404, "Destination folder not found")
    dst = dst_dir / filename
    if dst.exists():
        raise HTTPException(400, "Destination file already exists")
    str_old_cache_key = slide_cache_key(str(src))
    if slide_manager.get(str_old_cache_key) is not None:
        try:
            await asyncio.to_thread(slide_manager.close, str_old_cache_key)
        except Exception as exc:
            print(f"[file_operations] close before move failed ({filename}): {exc}")
    shutil.move(str(src), str(dst))
    if src.suffix.lower() == ".zip":
        cleanup_dicom_archive_cache(src)
    await slide_store.move_slide(src_path, filename, dst_path, str(dst))
    try:
        old_tiles_dir = tile_generator.get_tiles_dir_for_path(str(src))
        if old_tiles_dir.exists():
            shutil.rmtree(old_tiles_dir, ignore_errors=True)
    except Exception as exc:
        print(f"[file_operations] old tile cache cleanup failed ({filename}): {exc}")
    _cleanup_ai_caches_for_prefixes([str_old_cache_key])
    _cleanup_slide_sidecar_dirs([str_old_cache_key, Path(filename).stem, filename])
    await _log_event(
        request,
        dict_user,
        str_action="file.move",
        str_resource_type="file",
        str_resource_id=filename,
        str_detail=f"Moved file {filename} from {src_path or 'root'} to {dst_path or 'root'}",
        dict_extra={"str_filename": filename, "str_src_path": src_path, "str_dst_path": dst_path},
        dict_before={"path": src_path, "filename": filename},
        dict_after={"path": dst_path, "filename": filename},
    )
    return {"status": "moved"}
