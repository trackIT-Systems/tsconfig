"""Converting config data between the schema versions.

A config group is kept in the newest schema: `upgrade` brings a file written for
an older version up to it, once, when it is read. `for_versions` writes it down
for one station: it drops what the station's versions don't support (with a
warning each) and converts what was renamed.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any, get_args, get_origin

from pydantic import BaseModel

from tsconfig_schema.files import FILES, KeyRule, Path
from tsconfig_schema.formats import lotekfsk, radiotracking, soundscapepipe, tslocation
from tsconfig_schema.versions import PYRADIOTRACKING, Version, Versions, is_tsos_2026

# Folders of the detector models on tsOS 2026 images; tsOS 2027 installs them under /opt/<package>/models,
# and soundscapepipe resolves a path below the models folder there by itself
MODELS_TSOS_2026 = {
    "birdedge": "/home/pi/pybirdedge/birdedge/models",
    "yolobat": "/home/pi/yolobat/models",
}

_RADIOTRACKING_0_5_0 = Version.parse("0.5.0")
MODEL_EXTENSIONS = (".onnx", ".xml")


def upgrade(name: str, data: dict[str, Any]) -> dict[str, Any]:
    """`data` of `name` in the newest schema."""
    data = copy.deepcopy(data)
    if name == radiotracking.FILE_NAME:
        _upgrade_radiotracking(data)
    elif name == soundscapepipe.FILE_NAME:
        for settings, key, value in _model_paths(data):
            settings[key] = model_path_below_models(value)
    return data


def for_versions(name: str, data: dict[str, Any], station: Versions) -> tuple[dict[str, Any], list[str]]:
    """`data` of `name` as a station with `station` versions reads it, and a warning per key left out.

    Services missing from `station` are not filtered. Callers that need every version
    known (e.g. before a deploy) check that first.
    """
    data = copy.deepcopy(data)
    warnings: list[str] = []
    spec = FILES[name]
    if name == radiotracking.FILE_NAME:
        _down_radiotracking(data, station)
    elif name == soundscapepipe.FILE_NAME:
        warnings += _down_soundscapepipe(data, station)

    for rule in spec.rules:
        if rule.service in station and not rule.supported_by(station[rule.service]):
            for path in _remove(data, rule.path):
                warnings.append(
                    f"{name}: {'.'.join(path)} left out, it needs {rule.describe()} (station: {station[rule.service]})"
                )

    if name == tslocation.FILE_NAME:
        warnings += [f"{name}: unknown key {p} left out" for p in strip_unknown(tslocation.LocationSettings, data)]
    elif name == lotekfsk.FILE_NAME:
        warnings += [f"{name}: unknown key {p} left out" for p in strip_unknown(lotekfsk.LotekfskConfig, data)]
    return data, warnings


def unsupported_keys(name: str, data: dict[str, Any], station: Versions) -> list[str]:
    """Errors for keys `station` doesn't support, for files whose service stops on them (strict files)."""
    spec = FILES[name]
    if not spec.strict:
        return []
    errors = []
    for rule in spec.rules:
        if rule.service in station and not rule.supported_by(station[rule.service]):
            errors += [
                f"{'.'.join(path)}: needs {rule.describe()} (station: {station[rule.service]})"
                for path in _matches(data, rule.path)
            ]
    return errors


# --- radiotracking -----------------------------------------------------------


def _upgrade_radiotracking(data: dict[str, Any]) -> None:
    data.pop("dashboard", None)
    data.get("optional arguments", {}).pop("schedule", None)
    data.get("publish", {}).pop("mqtt_verbose", None)
    sdr = data.get("rtl-sdr")
    if isinstance(sdr, dict) and "status_interval" in sdr:
        # status_interval reported the band levels; levels_interval_s does that since 0.5.2
        value = sdr.pop("status_interval")
        sdr.setdefault("levels_interval_s", value)


def _down_radiotracking(data: dict[str, Any], station: Versions) -> None:
    version = station.get(PYRADIOTRACKING)
    sdr = data.get("rtl-sdr")
    if version is not None and version < _RADIOTRACKING_0_5_0 and isinstance(sdr, dict) and "levels_interval_s" in sdr:
        sdr.setdefault("status_interval", sdr.pop("levels_interval_s"))


# --- soundscapepipe ----------------------------------------------------------


def model_path_below_models(path: Any) -> Any:
    """An absolute model path as the path below its `models` folder, e.g.
    `/home/pi/yolobat/models/yolobat11_2026.3.1/model.xml` -> `yolobat11_2026.3.1/model.xml`."""
    if not isinstance(path, str) or not path.startswith("/"):
        return path
    parts = PurePosixPath(path).parts
    if "models" not in parts:
        return path
    last = len(parts) - 1 - parts[::-1].index("models")
    below = parts[last + 1 :]
    return str(PurePosixPath(*below)) if below else path


def _model_paths(data: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str, Any]]:
    detectors = data.get("detectors")
    if not isinstance(detectors, dict):
        return
    for settings in detectors.values():
        if not isinstance(settings, dict):
            continue
        for key in soundscapepipe.MODEL_PATH_KEYS:
            if key in settings:
                yield settings, key, settings[key]


def _down_soundscapepipe(data: dict[str, Any], station: Versions) -> list[str]:
    warnings: list[str] = []
    if is_tsos_2026(station):
        detectors = data.get("detectors") or {}
        for detector, settings in detectors.items():
            folder = MODELS_TSOS_2026.get(detector)
            if folder is None or not isinstance(settings, dict):
                continue
            for key in soundscapepipe.MODEL_PATH_KEYS:
                value = settings.get(key)
                if isinstance(value, str) and value and not value.startswith("/"):
                    if PurePosixPath(value).suffix not in MODEL_EXTENSIONS:
                        warnings.append(
                            f"soundscapepipe.yml: detectors.{detector}.{key} '{value}' names no model file; "
                            "tsOS 2026 needs the file, e.g. yolobat11_2026.3.1/model.xml"
                        )
                    settings[key] = f"{folder}/{value}"

    # soundscapepipe stops on any other key of a task entry
    detectors = data.get("detectors")
    if isinstance(detectors, dict):
        for detector, settings in detectors.items():
            tasks = settings.get("tasks") if isinstance(settings, dict) else None
            allowed = soundscapepipe.SCHEDULE_TASK_KEYS if detector == "schedule" else soundscapepipe.TASK_KEYS
            for i, task in enumerate(tasks if isinstance(tasks, list) else []):
                if isinstance(task, dict):
                    for key in sorted(set(task) - allowed):
                        del task[key]
                        warnings.append(f"soundscapepipe.yml: detectors.{detector}.tasks[{i}].{key} left out")
    return warnings


# --- paths and strict models -------------------------------------------------


def _matches(data: Any, path: Path, prefix: Path = ()) -> Iterator[Path]:
    if not path or not isinstance(data, dict):
        return
    head, rest = path[0], path[1:]
    keys = list(data) if head == "*" else [head] if head in data else []
    for key in keys:
        if rest:
            yield from _matches(data[key], rest, (*prefix, key))
        else:
            yield (*prefix, key)


def _remove(data: dict[str, Any], path: Path) -> list[Path]:
    removed = list(_matches(data, path))
    for found in removed:
        parent: Any = data
        for key in found[:-1]:
            parent = parent[key]
        del parent[found[-1]]
    return removed


def _model_of(annotation: Any) -> tuple[type[BaseModel] | None, bool]:
    """The model an annotation holds, and whether it is a list of it."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation, False
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is list and args:
        model, _ = _model_of(args[0])
        return model, model is not None
    for arg in args:
        model, is_list = _model_of(arg)
        if model is not None:
            return model, is_list
    return None, False


def strip_unknown(model: type[BaseModel], data: Any, prefix: str = "") -> list[str]:
    """Remove the keys `model` doesn't define from `data`, recursively; returns their paths."""
    if not isinstance(data, dict):
        return []
    removed = []
    for key in list(data):
        where = f"{prefix}{key}"
        if key not in model.model_fields:
            del data[key]
            removed.append(where)
            continue
        sub, is_list = _model_of(model.model_fields[key].annotation)
        if sub is None:
            continue
        if is_list and isinstance(data[key], list):
            for i, item in enumerate(data[key]):
                removed += strip_unknown(sub, item, f"{where}[{i}].")
        else:
            removed += strip_unknown(sub, data[key], f"{where}.")
    return removed


__all__ = ["KeyRule", "for_versions", "model_path_below_models", "strip_unknown", "unsupported_keys", "upgrade"]
