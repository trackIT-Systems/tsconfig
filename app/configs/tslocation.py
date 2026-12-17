"""Location daemon (tslocationd) configuration management."""

from pathlib import Path
from typing import Any

import tsconfig_schema
from tsconfig_schema.formats import tslocation as schema

from app.configs import BaseConfig
from app.system.versions import station_versions

FILE_NAME = schema.FILE_NAME


class TslocationConfig(BaseConfig):
    """tslocation.yml: the mode and intervals of the location daemon, set by the server.

    Validated with the daemon's own settings model, so tsconfig accepts exactly
    what tslocationd does. Loaded and saved as written: a missing key keeps
    meaning the daemon's default, and durations keep their spelling (`7d`).
    """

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
        """The file's settings; empty (all defaults) if it does not exist."""
        try:
            return schema.parse(self.config_file.read_text())
        except FileNotFoundError:
            return {}

    def save(self, config: dict[str, Any]) -> None:
        self.config_file.write_text(schema.dump(config))

    def validate(self, config: dict[str, Any]) -> list[str]:
        return tsconfig_schema.validate(FILE_NAME, config, station_versions())
