"""A station's values for the overridable paths of a group file (ecohub#418).

    data = upgrade(name, parse(name, text))
    data, skipped = apply_overrides(name, data, {SPECIES_LIST: ["Ppip", "Nnoc"]})
    out, warnings = for_versions(name, data, station)

Overrides are applied to the group's data in the newest schema, before `for_versions`,
so the version rules and conversions apply to them as to any other key.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from pydantic import TypeAdapter, ValidationError

from tsconfig_schema.files import FILES, Overridable, Path


def _find(name: str, path: Path) -> Overridable:
    for entry in FILES[name].overridable if name in FILES else ():
        if entry.path == tuple(path):
            return entry
    raise KeyError(f"{name}: {'.'.join(path)} can't be overridden per station")


def check_override(name: str, path: Path, value: Any) -> Any:
    """`value` for `path` of `name`, as its type parses it.

    Raises KeyError for a path that isn't overridable, ValueError for a value of the wrong type.
    """
    entry = _find(name, path)
    try:
        return TypeAdapter(entry.type).validate_python(value, strict=True)
    except ValidationError as err:
        problems = "; ".join(e["msg"] for e in err.errors())
        raise ValueError(f"{name}: {'.'.join(path)}: {problems}") from None


def apply_overrides(
    name: str, data: dict[str, Any], overrides: Mapping[Path, Any]
) -> tuple[dict[str, Any], list[Path]]:
    """`data` with each override's value in place of the group's, and the paths that were skipped.

    A value replaces the group's as a whole; `None` removes the key. An override whose parent
    isn't a mapping in `data` is skipped: it doesn't add sections. Raises KeyError and ValueError
    as `check_override`.
    """
    data = copy.deepcopy(data)
    skipped: list[Path] = []
    for path, value in overrides.items():
        path = tuple(path)
        value = check_override(name, path, value)
        parent: Any = data
        for key in path[:-1]:
            parent = parent.get(key) if isinstance(parent, dict) else None
        if not isinstance(parent, dict):
            skipped.append(path)
        elif value is None:
            parent.pop(path[-1], None)
        else:
            parent[path[-1]] = copy.deepcopy(value)
    return data, skipped


__all__ = ["apply_overrides", "check_override"]
