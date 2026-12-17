"""Soundscapepipe configuration management.

The schema is in tsconfig_schema. A file is read in the newest schema
(`upgrade`: model paths below their models folder) and written for the
versions this station runs; on a station the model paths are then resolved to
the installed models (app.configs.model_paths).
"""

from pathlib import Path
from typing import Any

import tsconfig_schema
import yaml
from tsconfig_schema.formats import soundscapepipe as schema

from app.configs import BaseConfig
from app.configs.model_paths import resolve_config_models
from app.system.versions import station_versions

FILE_NAME = schema.FILE_NAME


class SoundscapepipeConfig(BaseConfig):
    """Soundscapepipe configuration management."""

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
        """Load the soundscapepipe configuration, in the newest schema, with the page's defaults.

        Raises:
            FileNotFoundError: If the configuration file does not exist or is empty.
        """
        try:
            with open(self.config_file) as f:
                data = yaml.safe_load(f)
        except FileNotFoundError:
            data = None
        if not isinstance(data, dict):
            raise FileNotFoundError(
                f"Soundscapepipe configuration not found at {self.config_file}. Please create a configuration first."
            )
        return schema.with_load_defaults(tsconfig_schema.upgrade(FILE_NAME, data))

    def save(self, config: dict[str, Any]) -> dict[str, Any] | None:
        """Save the configuration, as this station's soundscapepipe reads it.

        On a station, model paths are rewritten to the installed models; the
        rewrites are returned as `model_paths_resolved` {old: new}.
        """
        data, _warnings = tsconfig_schema.for_versions(FILE_NAME, config, station_versions())
        resolved = resolve_config_models(data)
        self.config_file.write_text(schema.dump(data))
        return {"model_paths_resolved": resolved} if resolved else None

    def validate(self, config: dict[str, Any]) -> list[str]:
        return tsconfig_schema.validate(FILE_NAME, config, station_versions())
