"""Config file schemas of tsOS stations, by service version.

Text in, text out: no file paths, no station environment. tsconfig uses it on
the station and in server mode, ecohub to write each station's config for the
versions that station runs (trackIT-Systems/tsconfig#31).

    data = parse("radiotracking.ini", text)
    data = upgrade("radiotracking.ini", data)               # newest schema
    data, skipped = apply_overrides(name, data, overrides)  # the station's own values
    errors = validate("radiotracking.ini", data)
    out, warnings = for_versions("radiotracking.ini", data, station)
    text = dump("radiotracking.ini", out)
"""

from __future__ import annotations

from typing import Any

from tsconfig_schema.convert import for_versions, unsupported_keys, upgrade
from tsconfig_schema.files import (
    FILES,
    SPECIES_LIST,
    FileSpec,
    KeyRule,
    Overridable,
    file_supported,
    files_for,
    fixed_by_tsos,
    overridable,
    spec,
)
from tsconfig_schema.overrides import apply_overrides, check_override
from tsconfig_schema.tsos import MIN_TSOS, resolve
from tsconfig_schema.tsos import below_minimum as tsos_below_minimum
from tsconfig_schema.versions import (
    MINIMUM,
    SERVICES,
    Version,
    Versions,
    below_minimum,
    is_tsos_2026,
    parse_version,
    versions,
)


def parse(name: str, text: str) -> dict[str, Any]:
    """The data of file `name` from its text. Raises ValueError, KeyError for an unknown file."""
    return spec(name).format.parse(text)


def dump(name: str, data: dict[str, Any]) -> str:
    """The text of file `name`."""
    return spec(name).format.dump(data)


def validate(name: str, data: dict[str, Any], station: Versions | None = None) -> list[str]:
    """Errors of `data`; with `station`, also keys the station's service would stop on."""
    errors = spec(name).format.validate(data)
    if station:
        errors += unsupported_keys(name, data, station)
    return errors


__all__ = [
    "FILES",
    "MINIMUM",
    "MIN_TSOS",
    "SERVICES",
    "SPECIES_LIST",
    "FileSpec",
    "KeyRule",
    "Overridable",
    "Version",
    "Versions",
    "apply_overrides",
    "below_minimum",
    "check_override",
    "dump",
    "file_supported",
    "files_for",
    "fixed_by_tsos",
    "for_versions",
    "is_tsos_2026",
    "overridable",
    "parse",
    "parse_version",
    "resolve",
    "spec",
    "tsos_below_minimum",
    "upgrade",
    "validate",
    "versions",
]
