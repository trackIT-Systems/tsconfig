"""Schedule configuration management (tsschedule). The schema is in tsconfig_schema."""

from pathlib import Path
from typing import Any

import tsconfig_schema
import yaml
from tsconfig_schema.formats import schedule as schema
from tsconfig_schema.formats.schedule import ScheduleEntry  # noqa: F401 - part of the API

from app.configs import BaseConfig
from app.system.versions import station_versions

FILE_NAME = schema.FILE_NAME


class ScheduleConfig(BaseConfig):
    """Schedule configuration management."""

    def __init__(self, config_dir: Path | None = None):
        if config_dir is None:
            try:
                from app.config_loader import config_loader

                config_dir = config_loader.get_config_dir()
            except ImportError:
                config_dir = Path("/boot/firmware")
        super().__init__(config_dir)

    @property
    def config_file(self) -> Path:
        return self.config_dir / FILE_NAME

    def load(self) -> dict[str, Any]:
        """Load the schedule configuration.

        Raises:
            FileNotFoundError: If the configuration file does not exist or is empty.
        """
        try:
            with open(self.config_file) as f:
                data = yaml.safe_load(f)
        except FileNotFoundError:
            data = None
        if data is None:
            raise FileNotFoundError(
                f"Schedule configuration not found at {self.config_file}. Please create a configuration first."
            )
        return data

    def save(self, config: dict[str, Any]) -> None:
        data, _warnings = tsconfig_schema.for_versions(FILE_NAME, config, station_versions())
        self.config_file.write_text(schema.dump(data))

    def validate(self, config: dict[str, Any]) -> list[str]:
        return tsconfig_schema.validate(FILE_NAME, config, station_versions())
