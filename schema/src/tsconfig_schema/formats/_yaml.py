"""YAML helpers shared by the YAML config files."""

from __future__ import annotations

from typing import Any

import yaml


def load_mapping(text: str) -> dict[str, Any]:
    """Parse YAML whose root is a mapping. Raises ValueError for anything else, like an empty file."""
    try:
        data = yaml.safe_load(text)
        if data is None:
            raise ValueError("YAML file is empty")
        if not isinstance(data, dict):
            raise TypeError("YAML file must contain a mapping/dictionary at root level")
        return data
    except Exception as e:
        # safe_load raises more than YAMLError (e.g. ValueError for an invalid timestamp)
        raise ValueError(f"Failed to parse YAML file: {e!s}") from e
