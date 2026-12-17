"""Radio tracking configuration endpoints."""

from typing import Any

from fastapi import Query
from pydantic import BaseModel
from tsconfig_schema.formats.radiotracking import (
    AnalysisEntry,
    MatchingEntry,
    OptionalArgumentsEntry,
    PublishEntry,
    RTLSDREntry,
    keep_unmodeled_keys,
)

from app.configs.radiotracking import RadioTrackingConfig
from app.routers.base import BaseConfigRouter


class RadioTrackingConfigUpdate(BaseModel):
    """Radio tracking configuration update model."""

    optional_arguments: OptionalArgumentsEntry
    rtl_sdr: RTLSDREntry
    analysis: AnalysisEntry
    matching: MatchingEntry
    publish: PublishEntry

    def to_config(self) -> dict[str, Any]:
        """The sections as radiotracking.ini names them."""
        return {
            "optional arguments": self.optional_arguments.model_dump(),
            "rtl-sdr": self.rtl_sdr.model_dump(),
            "analysis": self.analysis.model_dump(),
            "matching": self.matching.model_dump(),
            "publish": self.publish.model_dump(),
        }


radiotracking_router = BaseConfigRouter(RadioTrackingConfig, "radiotracking", "radiotracking")
router = radiotracking_router.router


def _current_config(config_group: str | None) -> dict[str, Any]:
    """The config as it is in the file, or empty if there is none (or it can't be read)."""
    try:
        current = radiotracking_router.get_config_instance(config_group).load()
    except (FileNotFoundError, ValueError, TypeError, OSError):
        return {}
    return current if isinstance(current, dict) else {}


@router.get("")
async def get_radiotracking(
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    return await radiotracking_router.get_config(config_group)


@router.put("")
async def update_radiotracking(
    config: RadioTrackingConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    # Keys the page doesn't edit (e.g. fullscale_dbm, shadow_bins) stay as they are in the file
    config_dict = keep_unmodeled_keys(config.to_config(), _current_config(config_group))
    return await radiotracking_router.update_config_helper(config_dict, config_group)


@router.post("/validate")
async def validate_radiotracking(
    config: RadioTrackingConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    return radiotracking_router.validate_config_helper(config.to_config(), config_group)
