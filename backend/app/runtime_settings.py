"""Runtime operation settings shared by background workers and admin APIs."""

from __future__ import annotations

from asyncio import Lock
from datetime import datetime, timezone
from typing import Any

from app.ai_pipelines.scoring import PD_SCORE_CONFIG
from app.database import get_db, is_db_connected


WORKER_SETTINGS_ID = "worker_control"
DEFAULT_WORKER_SETTINGS = {
    "bool_ai_worker_enabled": True,
    "bool_tile_worker_enabled": True,
}

_dict_worker_settings = DEFAULT_WORKER_SETTINGS.copy()

PDL1_CPS_COLORS_SETTINGS_ID = "pdl1_cps_colors"
DEFAULT_PDL1_CPS_COLORS = PD_SCORE_CONFIG["Stomach"]["class_colors"].copy()
_pdl1_cps_colors = DEFAULT_PDL1_CPS_COLORS.copy()
_pdl1_cps_colors_lock = Lock()


def get_pdl1_cps_colors() -> dict[int, str]:
    return _pdl1_cps_colors.copy()


async def load_pdl1_cps_colors() -> None:
    global _pdl1_cps_colors
    doc = await get_db().app_settings.find_one({"_id": PDL1_CPS_COLORS_SETTINGS_ID}) if is_db_connected() else None
    stored_colors = (doc or {}).get("colors", {})
    _pdl1_cps_colors = {
        class_id: stored_colors.get(str(class_id), default)
        for class_id, default in DEFAULT_PDL1_CPS_COLORS.items()
    }


async def save_pdl1_cps_colors(colors: dict[int, str], updated_by: str) -> tuple[dict[int, str], dict[int, str]]:
    global _pdl1_cps_colors
    async with _pdl1_cps_colors_lock:
        before = get_pdl1_cps_colors()
        now = datetime.now(timezone.utc)
        await get_db().app_settings.update_one(
            {"_id": PDL1_CPS_COLORS_SETTINGS_ID},
            {
                "$set": {
                    "colors": {str(class_id): color for class_id, color in colors.items()},
                    "str_updated_by": updated_by,
                    "dt_updated_at": now,
                },
                "$setOnInsert": {"dt_created_at": now},
            },
            upsert=True,
        )
        _pdl1_cps_colors = colors.copy()
        return before, get_pdl1_cps_colors()


def get_worker_settings() -> dict[str, bool]:
    return _dict_worker_settings.copy()


async def load_worker_settings() -> dict[str, bool]:
    global _dict_worker_settings
    if not is_db_connected():
        _dict_worker_settings = DEFAULT_WORKER_SETTINGS.copy()
        return get_worker_settings()

    db = get_db()
    dict_doc = await db.app_settings.find_one({"_id": WORKER_SETTINGS_ID}) or {}
    _dict_worker_settings = {
        "bool_ai_worker_enabled": bool(
            dict_doc.get("bool_ai_worker_enabled", DEFAULT_WORKER_SETTINGS["bool_ai_worker_enabled"])
        ),
        "bool_tile_worker_enabled": bool(
            dict_doc.get("bool_tile_worker_enabled", DEFAULT_WORKER_SETTINGS["bool_tile_worker_enabled"])
        ),
    }
    return get_worker_settings()


async def save_worker_settings(
    *,
    bool_ai_worker_enabled: bool,
    bool_tile_worker_enabled: bool,
    str_updated_by: str = "",
) -> dict[str, bool]:
    global _dict_worker_settings
    _dict_worker_settings = {
        "bool_ai_worker_enabled": bool(bool_ai_worker_enabled),
        "bool_tile_worker_enabled": bool(bool_tile_worker_enabled),
    }
    if is_db_connected():
        db = get_db()
        await db.app_settings.update_one(
            {"_id": WORKER_SETTINGS_ID},
            {
                "$set": {
                    **_dict_worker_settings,
                    "str_updated_by": str_updated_by,
                    "dt_updated_at": datetime.now(timezone.utc),
                },
                "$setOnInsert": {
                    "dt_created_at": datetime.now(timezone.utc),
                },
            },
            upsert=True,
        )
    return get_worker_settings()


def serialize_worker_state(dict_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        **get_worker_settings(),
        **(dict_extra or {}),
    }
