"""radiotracking.ini of pyradiotracking.

The data is {section: {key: value}}. Values are python literals in the file:
strings quoted, lists in brackets (device numbers as strings), `True`/`False`
and `None`. Comments are not kept.
"""

from __future__ import annotations

from configparser import ConfigParser
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

FILE_NAME = "radiotracking.ini"

REQUIRED_SECTIONS = ("optional arguments", "rtl-sdr", "analysis", "matching", "publish")


class RTLSDREntry(BaseModel):
    """RTL-SDR device configuration."""

    device: list[str] = Field(default_factory=lambda: ["0"])
    calibration: list[float] = Field(default_factory=lambda: [0.0])
    center_freq: int = Field(..., ge=0)
    sample_rate: int = Field(..., ge=0)
    sdr_callback_length: int | None = None
    gain: float = Field(..., ge=0)
    lna_gain: int = Field(..., ge=0, le=15)
    mixer_gain: int = Field(..., ge=0, le=15)
    vga_gain: int = Field(..., ge=0, le=15)
    sdr_max_restart: int = Field(..., ge=0)
    sdr_timeout_s: int = Field(..., gt=0)

    @field_validator("sample_rate")
    @classmethod
    def validate_sample_rate(cls, v):
        if not ((230_000 <= v <= 300_000) or (900_000 <= v <= 3_200_000)):
            raise ValueError("Sample rate must be either between 230-300 kHz or between 900 kHz-3.2 MHz")
        return v


class AnalysisEntry(BaseModel):
    """Signal analysis configuration."""

    fft_nperseg: int = Field(..., gt=0)
    fft_window: str
    signal_threshold_dbw: float
    snr_threshold_db: float
    signal_min_duration_ms: float = Field(..., gt=0)
    signal_max_duration_ms: float = Field(..., gt=0)


class MatchingEntry(BaseModel):
    """Signal matching configuration."""

    matching_timeout_s: float = Field(..., gt=0)
    matching_time_diff_s: float = Field(..., gt=0)
    matching_bandwidth_hz: int = Field(..., gt=0)
    matching_duration_diff_ms: float = Field(..., gt=0)


class PublishEntry(BaseModel):
    """Data publishing configuration."""

    sig_stdout: bool = False
    match_stdout: bool = False
    path: str
    csv: bool = True
    export_config: bool = True
    mqtt: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = Field(..., ge=1, le=65535)


class OptionalArgumentsEntry(BaseModel):
    """Optional arguments configuration. `schedule` was removed from pyradiotracking 0.5.0 (tsconfig#31)."""

    verbose: int = Field(..., ge=0)
    calibrate: bool = False
    config: str
    station: str | None = None


# section -> model of the keys tsconfig's page edits; other keys are kept as they are
SECTION_MODELS: dict[str, type[BaseModel]] = {
    "optional arguments": OptionalArgumentsEntry,
    "rtl-sdr": RTLSDREntry,
    "analysis": AnalysisEntry,
    "matching": MatchingEntry,
    "publish": PublishEntry,
}

_SECTION_ERRORS = {
    "optional arguments": "Invalid optional arguments",
    "rtl-sdr": "Invalid RTL-SDR configuration",
    "analysis": "Invalid analysis configuration",
    "matching": "Invalid matching configuration",
    "publish": "Invalid publish configuration",
}


def convert_value(value: str) -> str | int | float | bool | list[str] | list[float] | None:
    """Convert a value from the INI file to its python type."""
    if value.lower() == "none":
        return None

    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        items = inner.split(",")
        # Device lists stay strings
        if all(item.strip().isdigit() for item in items):
            return [item.strip() for item in items]
        try:
            return [float(item.strip()) for item in items]
        except ValueError:
            return [item.strip().strip("'").strip('"') for item in items]

    if value.lower() in ("true", "false"):
        return value.lower() == "true"

    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        if (value.startswith("'") and value.endswith("'")) or (value.startswith('"') and value.endswith('"')):
            return value[1:-1]
        return value


def to_ini_value(value: Any) -> str:
    """Convert a python value to its INI representation."""
    if isinstance(value, list):
        items = [f"'{item}'" if isinstance(item, str) else str(item) for item in value]
        return f"[{', '.join(items)}]"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, str):
        # Paths and None stay unquoted
        if value in ["None", "none"] or value.startswith("/"):
            return value
        return f"'{value}'"
    return str(value)


def parse(text: str) -> dict[str, Any]:
    """Parse the INI text. Raises ValueError if it can't be read or has no sections."""
    parser = ConfigParser()
    try:
        parser.read_string(text)
    except Exception as e:
        raise ValueError(f"Failed to parse INI file: {e!s}") from e
    if not parser.sections():
        raise ValueError("INI file is empty or has no sections")
    return {
        section: {key: convert_value(value) for key, value in parser[section].items()} for section in parser.sections()
    }


def dump(data: dict[str, Any]) -> str:
    """The INI text of `data`."""
    parser = ConfigParser()
    for section, values in data.items():
        parser[section] = {key: to_ini_value(value) for key, value in values.items()}
    lines: list[str] = []

    class _Writer:
        def write(self, s: str) -> None:
            lines.append(s)

    parser.write(_Writer())
    return "".join(lines)


def validate(data: dict[str, Any]) -> list[str]:
    """Errors of the required sections and the keys tsconfig edits; other keys are not checked."""
    errors = [f"Missing required section: {section}" for section in REQUIRED_SECTIONS if section not in data]
    for section, model in SECTION_MODELS.items():
        if section not in data:
            continue
        try:
            model(**data[section])
        except (ValidationError, ValueError, TypeError) as e:
            errors.append(f"{_SECTION_ERRORS[section]}: {e!s}")
    return errors


def keep_unmodeled_keys(update: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """The update, plus every section and key of the current file that the page does not edit.

    The page sends the keys of SECTION_MODELS. Keys it doesn't model (e.g. `fullscale_dbm`,
    `shadow_bins`) and sections it doesn't know are kept as they are in the file.
    """
    merged: dict[str, Any] = {}
    for section, values in current.items():
        if not isinstance(values, dict):
            continue
        if section not in update:
            merged[section] = dict(values)
            continue
        model = SECTION_MODELS.get(section)
        modeled = model.model_fields if model else {}
        merged[section] = {k: v for k, v in values.items() if k not in modeled}
    for section, values in update.items():
        merged[section] = {**merged.get(section, {}), **values}
    return merged
