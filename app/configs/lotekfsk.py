"""lotekfsk.yml of the FSK receiver daemon lotekfskd (tsOS-fsk).

pylotekfsk stops on any key it doesn't know; the schema (tsconfig_schema)
accepts exactly what it does. tsconfig has no page for it: it comes with a
config bundle or a config group.
"""

from pathlib import Path
from typing import Any

import tsconfig_schema
from tsconfig_schema.formats import lotekfsk as schema

from app.configs import BaseConfig
from app.system.versions import station_versions

FILE_NAME = schema.FILE_NAME


class LotekfskConfig(BaseConfig):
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
        """Raises FileNotFoundError if there is no (readable) file."""
        try:
            return schema.parse(self.config_file.read_text())
        except (FileNotFoundError, ValueError):
            raise FileNotFoundError(f"lotekfsk configuration not found at {self.config_file}")

    def save(self, config: dict[str, Any]) -> None:
        data, _warnings = tsconfig_schema.for_versions(FILE_NAME, config, station_versions())
        self.config_file.write_text(schema.dump(data))

    def validate(self, config: dict[str, Any]) -> list[str]:
        return tsconfig_schema.validate(FILE_NAME, config, station_versions())
