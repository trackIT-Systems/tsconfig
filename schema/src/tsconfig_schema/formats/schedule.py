"""schedule.yml of tsschedule: when the station is on, the button delay and the brownout recovery."""

from __future__ import annotations

from typing import Any

import yaml
from pydantic import BaseModel

from tsconfig_schema.formats._yaml import load_mapping

FILE_NAME = "schedule.yml"


def validate_hh_mm(value: str, field_name: str) -> list[str]:
    """Validate an HH:MM duration string."""
    errors = []
    if not isinstance(value, str) or not value:
        errors.append(f"{field_name} is required")
    elif value.count(":") != 1:
        errors.append(f"{field_name} must be in HH:MM format")
    else:
        try:
            hours, minutes = map(int, value.split(":"))
            if not (0 <= hours <= 23 and 0 <= minutes <= 59):
                errors.append(f"{field_name} hours must be 0-23 and minutes 0-59")
        except ValueError:
            errors.append(f"Invalid {field_name} format")
    return errors


class ScheduleEntry(BaseModel):
    """A single schedule entry."""

    name: str
    start: str
    stop: str


class ScheduleConfigUpdate(BaseModel):
    """The keys tsconfig's page edits; other keys of the file are kept (keep_unmodeled_keys)."""

    force_on: bool
    button_delay: str
    recovery_interval: str = "00:00"
    recovery_guard: str = "00:00"
    schedule: list[ScheduleEntry]


def keep_unmodeled_keys(update: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """The update, plus the top-level keys of the current file the page does not edit."""
    return {**{k: v for k, v in current.items() if k not in ScheduleConfigUpdate.model_fields}, **update}


def parse(text: str) -> dict[str, Any]:
    return load_mapping(text)


def dump(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, default_flow_style=False)


def validate(config: dict[str, Any]) -> list[str]:
    """Validate the schedule configuration."""
    errors = []

    errors.extend(validate_hh_mm(config.get("button_delay", ""), "Button delay"))

    recovery_interval = config.get("recovery_interval", "00:00")
    if recovery_interval and recovery_interval != "00:00":
        errors.extend(validate_hh_mm(recovery_interval, "Recovery interval"))

    recovery_guard = config.get("recovery_guard", "00:00")
    if recovery_guard:
        errors.extend(validate_hh_mm(recovery_guard, "Guard interval"))

    # Validate schedule entries
    schedule = config.get("schedule", [])
    if not isinstance(schedule, list):
        errors.append("Schedule must be a list")
    else:
        for i, entry in enumerate(schedule):
            if not isinstance(entry, dict):
                errors.append(f"Schedule entry {i} must be a dictionary")
                continue

            if not entry.get("name"):
                errors.append(f"Schedule entry {i} must have a name")

            if not entry.get("start"):
                errors.append(f"Schedule entry {i} must have a start time")

            if not entry.get("stop"):
                errors.append(f"Schedule entry {i} must have a stop time")

            if entry.get("name") == "maintenance":
                start = entry.get("start", "")
                stop = entry.get("stop", "")

                start_errors = validate_hh_mm(start, "Maintenance start time")
                if start_errors:
                    errors.extend([f"Schedule entry {i} ('maintenance'): {err}" for err in start_errors])

                stop_errors = validate_hh_mm(stop, "Maintenance stop time")
                if stop_errors:
                    errors.extend([f"Schedule entry {i} ('maintenance'): {err}" for err in stop_errors])

    return errors
