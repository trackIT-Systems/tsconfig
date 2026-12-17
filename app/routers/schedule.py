"""Schedule configuration endpoints."""

from typing import Any

from fastapi import Query
from tsconfig_schema.formats.schedule import ScheduleConfigUpdate, keep_unmodeled_keys

from app.configs.schedule import ScheduleConfig
from app.routers.base import BaseConfigRouter

schedule_router = BaseConfigRouter(ScheduleConfig, "schedule", "schedule")
router = schedule_router.router


def _current_config(config_group: str | None) -> dict[str, Any]:
    """The config as it is in the file, or empty if there is none (or it can't be read)."""
    try:
        current = schedule_router.get_config_instance(config_group).load()
    except (FileNotFoundError, ValueError, TypeError, OSError):
        return {}
    return current if isinstance(current, dict) else {}


@router.put("")
async def update_schedule(
    config: ScheduleConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    # Keys the page doesn't edit stay as they are in the file
    config_dict = keep_unmodeled_keys(config.model_dump(), _current_config(config_group))
    return await schedule_router.update_config_helper(config_dict, config_group)


@router.post("/validate")
async def validate_schedule(
    config: ScheduleConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    return schedule_router.validate_config_helper(config.model_dump(), config_group)
