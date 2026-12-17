"""Radio tracking configuration management.

The schema (models, parsing, writing, validation) is in tsconfig_schema; this
class reads and writes the file. A file is read in the newest schema
(`upgrade`: e.g. the removed `[dashboard]` section is left out) and written for
the versions this station runs.
"""

from pathlib import Path
from typing import Any

import tsconfig_schema
from tsconfig_schema.formats import radiotracking as schema
from tsconfig_schema.formats.radiotracking import (  # noqa: F401 - the models, for the router and tests
    AnalysisEntry,
    MatchingEntry,
    OptionalArgumentsEntry,
    PublishEntry,
    RTLSDREntry,
)

from app.configs import BaseConfig
from app.system.versions import station_versions

FILE_NAME = schema.FILE_NAME


class RadioTrackingConfig(BaseConfig):
    """Radio tracking configuration management."""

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
        """Load the radio tracking configuration, in the newest schema.

        Raises:
            FileNotFoundError: If the configuration file does not exist or is empty.
        """
        try:
            text = self.config_file.read_text()
            data = schema.parse(text)
        except (FileNotFoundError, ValueError):
            raise FileNotFoundError(
                f"Radio tracking configuration not found at {self.config_file}. Please create a configuration first."
            )
        return tsconfig_schema.upgrade(FILE_NAME, data)

    def save(self, config: dict[str, Any]) -> None:
        """Save the configuration, as this station's pyradiotracking reads it."""
        data, _warnings = tsconfig_schema.for_versions(FILE_NAME, config, station_versions())
        self.config_file.write_text(schema.dump(data))

    def validate(self, config: dict[str, Any]) -> list[str]:
        return tsconfig_schema.validate(FILE_NAME, config, station_versions())
