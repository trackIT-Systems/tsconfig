"""soundscapepipe.yml of soundscapepipe.

`SoundscapepipeConfigUpdate` holds the keys tsconfig's page edits; the file has
more (`confidence`, `pre_s`, `lat`/`lon`, `input_device`, the mqtt keys, ...),
which are kept as they are (keep_unmodeled_keys).
"""

from __future__ import annotations

from typing import Any

import yaml
from pydantic import BaseModel, Field

from tsconfig_schema.formats._yaml import load_mapping

FILE_NAME = "soundscapepipe.yml"

# Filled in on load when missing, as soundscapepipe's defaults for the page
LOAD_DEFAULTS: dict[str, Any] = {
    "frontend_gain": "high",
    "frontend_gain_pin_a": 23,
    "frontend_gain_pin_b": 13,
    "output_device_match": "none",
}

# Keys of a task entry (detectors.<name>.tasks[], detectors.schedule.tasks[]): soundscapepipe passes
# them to scheduleparse.ScheduleEntry and fails to start on any other key
TASK_KEYS = frozenset({"name", "start", "stop", "skip_days", "skip_offset"})
# A schedule task may also set its sample rate (soundscapepipe 2026.10.1)
SCHEDULE_TASK_KEYS = TASK_KEYS | {"sample_rate"}
# Detector settings whose value names a model file
MODEL_PATH_KEYS = ("model_path", "call_model_path")


class SpeciesGroup(BaseModel):
    """Species group configuration model."""

    ratio: float | None = Field(None, ge=0.0, le=1.0)
    maximize_confidence: bool | None = None
    length_s: float | None = Field(None, gt=0)
    species: list[str] = Field(default_factory=list)


class SoundscapepipeConfigUpdate(BaseModel):
    """Soundscapepipe configuration update model."""

    # Input device section
    stream_port: int = Field(..., ge=1, le=65535)
    input_device_match: str | None = None
    sample_rate: int | None = Field(None, gt=0)
    input_length_s: float | None = Field(None, gt=0)
    channels: int | None = Field(None, gt=0)

    # Detectors section
    detectors: dict[str, Any] = Field(default_factory=dict)

    # Output device section
    output_device_match: str | None = None
    speaker_enable_pin: int | None = Field(None, ge=0)
    highpass_freq: float | None = Field(None, ge=0)

    # Lure section
    lure: dict[str, Any] | None = None

    # Recording section
    ratio: float | None = Field(None, ge=0.0, le=1.0)
    length_s: float | None = Field(None, gt=0)
    soundfile_limit: float | None = Field(None, gt=0)
    soundfile_format: str | None = None
    maximize_confidence: bool | None = None

    # Groups section - now properly typed
    groups: dict[str, SpeciesGroup] | None = None

    # Optional arguments section
    disk_reserve_mb: int | None = Field(None, ge=512)

    # Analog frontend section
    frontend_gain: str | None = None  # min, low, mid, high
    frontend_gain_pin_a: int | None = Field(None, ge=0)
    frontend_gain_pin_b: int | None = Field(None, ge=0)


def keep_unmodeled_keys(update: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """The update, plus every key of the current config that the page does not edit.

    The page sends its whole state, so a key it models but leaves out was removed on purpose
    (e.g. no output device) and stays removed. Keys it doesn't model (confidence, pre_s, lat/lon,
    input_device, the mqtt keys, ...) are kept as they are in the file, also per group of the same
    name; before, a save wrote the file from the page's keys alone and dropped them (#24).
    """
    merged = {k: v for k, v in current.items() if k not in SoundscapepipeConfigUpdate.model_fields}
    merged.update(update)
    current_groups = current.get("groups") if isinstance(current.get("groups"), dict) else {}
    if isinstance(update.get("groups"), dict):
        merged["groups"] = {}
        for name, group in update["groups"].items():
            old = current_groups.get(name) if isinstance(current_groups.get(name), dict) else {}
            kept = {k: v for k, v in old.items() if k not in SpeciesGroup.model_fields}
            merged["groups"][name] = {**kept, **group}
    return merged


def validate(config: dict[str, Any]) -> list[str]:
    """Validate the soundscapepipe configuration."""
    errors = []

    # Validate stream port
    stream_port = config.get("stream_port")
    if stream_port is not None:
        try:
            port = int(stream_port)
            if not (1 <= port <= 65535):
                errors.append("Stream port must be between 1 and 65535")
        except (ValueError, TypeError):
            errors.append("Stream port must be a valid integer")

    # Validate sample rate
    sample_rate = config.get("sample_rate")
    if sample_rate is not None:
        try:
            rate = int(sample_rate)
            if rate <= 0:
                errors.append("Sample rate must be positive")
        except (ValueError, TypeError):
            errors.append("Sample rate must be a valid integer")

    # Validate input length
    input_length_s = config.get("input_length_s")
    if input_length_s is not None:
        try:
            length = float(input_length_s)
            if not (0.1 <= length <= 1.0):
                errors.append("Input length must be between 0.1 and 1.0 seconds")
        except (ValueError, TypeError):
            errors.append("Input length must be a valid number")

    # Validate channels
    channels = config.get("channels")
    if channels is not None:
        try:
            channel_count = int(channels)
            if channel_count not in [1, 2]:
                errors.append("Channels must be 1 or 2")
        except (ValueError, TypeError):
            errors.append("Channels must be a valid integer")

    # Validate detectors
    detectors = config.get("detectors", {})
    if not isinstance(detectors, dict):
        errors.append("Detectors must be a dictionary")
    else:
        for detector_name, detector_config in detectors.items():
            if not isinstance(detector_config, dict):
                errors.append(f"Detector '{detector_name}' configuration must be a dictionary")
                continue

            # Validate detector thresholds
            for threshold_key in ["detection_threshold", "class_threshold", "vocalization_threshold"]:
                threshold = detector_config.get(threshold_key)
                if threshold is not None:
                    try:
                        threshold_val = float(threshold)
                        if not (0.0 <= threshold_val <= 1.0):
                            errors.append(f"Detector '{detector_name}' {threshold_key} must be between 0.0 and 1.0")
                    except (ValueError, TypeError):
                        errors.append(f"Detector '{detector_name}' {threshold_key} must be a valid number")

            # Validate channel_strategy for detectors that support it (birdedge, yolobat, audioprotopnet)
            if detector_name in ["birdedge", "yolobat", "audioprotopnet"]:
                channel_strategy = detector_config.get("channel_strategy")
                if channel_strategy is not None:
                    if isinstance(channel_strategy, str):
                        # Define valid strategies for each detector
                        if detector_name in ("yolobat", "audioprotopnet"):
                            valid_strategies = ["mix", "all"]
                        else:  # birdedge
                            valid_strategies = ["mix", "all", "or", "and"]

                        if channel_strategy not in valid_strategies:
                            # Try to validate as string representation of a channel number
                            try:
                                channel_num = int(channel_strategy)
                                if channel_num < 0:
                                    errors.append(
                                        f"Detector '{detector_name}' channel_strategy must be non-negative if specified as a channel number"
                                    )
                            except (ValueError, TypeError):
                                if detector_name in ("yolobat", "audioprotopnet"):
                                    errors.append(
                                        f"Detector '{detector_name}' channel_strategy must be 'mix', 'all', or a valid channel number"
                                    )
                                else:  # birdedge
                                    errors.append(
                                        f"Detector '{detector_name}' channel_strategy must be 'mix', 'all', 'or', 'and', or a valid channel number"
                                    )
                    else:
                        # Try to validate as integer channel number
                        try:
                            channel_num = int(channel_strategy)
                            if channel_num < 0:
                                errors.append(
                                    f"Detector '{detector_name}' channel_strategy must be non-negative if specified as a channel number"
                                )
                        except (ValueError, TypeError):
                            if detector_name in ("yolobat", "audioprotopnet"):
                                errors.append(
                                    f"Detector '{detector_name}' channel_strategy must be 'mix', 'all', or a valid channel number"
                                )
                            else:  # birdedge
                                errors.append(
                                    f"Detector '{detector_name}' channel_strategy must be 'mix', 'all', 'or', 'and', or a valid channel number"
                                )

            # Validate detector tasks (applicable to all detectors except schedule)
            if detector_name != "schedule":
                tasks = detector_config.get("tasks", [])
                if tasks is not None:
                    if not isinstance(tasks, list):
                        errors.append(f"Detector '{detector_name}' tasks must be a list")
                    else:
                        for i, task in enumerate(tasks):
                            if not isinstance(task, dict):
                                errors.append(f"Detector '{detector_name}' task {i} must be a dictionary")
                                continue

                            required_fields = ["name", "start", "stop"]
                            for field in required_fields:
                                if not task.get(field):
                                    errors.append(f"Detector '{detector_name}' task {i} must have a '{field}' field")

            # Validate schedule tasks
            if detector_name == "schedule":
                tasks = detector_config.get("tasks", [])
                if not isinstance(tasks, list):
                    errors.append("Schedule tasks must be a list")
                else:
                    for i, task in enumerate(tasks):
                        if not isinstance(task, dict):
                            errors.append(f"Schedule task {i} must be a dictionary")
                            continue

                        required_fields = ["name", "start", "stop"]
                        for field in required_fields:
                            if not task.get(field):
                                errors.append(f"Schedule task {i} must have a '{field}' field")

    # Validate speaker enable pin
    speaker_pin = config.get("speaker_enable_pin")
    if speaker_pin is not None:
        try:
            pin = int(speaker_pin)
            if pin < 0:
                errors.append("Speaker enable pin must be non-negative")
        except (ValueError, TypeError):
            errors.append("Speaker enable pin must be a valid integer")

    # Validate highpass frequency
    highpass_freq = config.get("highpass_freq")
    if highpass_freq is not None:
        try:
            freq = float(highpass_freq)
            if freq < 0:
                errors.append("Highpass frequency must be non-negative")
        except (ValueError, TypeError):
            errors.append("Highpass frequency must be a valid number")

    # Validate lure tasks
    lure = config.get("lure", {})
    if lure:
        tasks = lure.get("tasks", [])
        if not isinstance(tasks, list):
            errors.append("Lure tasks must be a list")
        else:
            for i, task in enumerate(tasks):
                if not isinstance(task, dict):
                    errors.append(f"Lure task {i} must be a dictionary")
                    continue

                required_fields = ["species", "paths", "start", "stop"]
                for field in required_fields:
                    if not task.get(field):
                        errors.append(f"Lure task {i} must have a '{field}' field")

                # Validate paths is a list
                paths = task.get("paths", [])
                if not isinstance(paths, list):
                    errors.append(f"Lure task {i} paths must be a list")

                # Validate record is a boolean
                record = task.get("record", False)
                if record is not None and not isinstance(record, bool):
                    errors.append(f"Lure task {i} record must be a boolean (true/false)")

    # Validate recording settings
    ratio = config.get("ratio")
    if ratio is not None:
        try:
            ratio_val = float(ratio)
            if not (0.0 <= ratio_val <= 1.0):
                errors.append("Recording ratio must be between 0.0 and 1.0")
        except (ValueError, TypeError):
            errors.append("Recording ratio must be a valid number")

    length_s = config.get("length_s")
    if length_s is not None:
        try:
            length_val = int(length_s)
            if length_val <= 0:
                errors.append("Recording length must be positive")
        except (ValueError, TypeError):
            errors.append("Recording length must be a valid integer")

    # Validate groups
    groups = config.get("groups", {})
    if not isinstance(groups, dict):
        errors.append("Groups must be a dictionary")
    else:
        for group_name, group_config in groups.items():
            if not isinstance(group_config, dict):
                errors.append(f"Group '{group_name}' configuration must be a dictionary")
                continue

            # Validate species list
            species = group_config.get("species", [])
            if not isinstance(species, list):
                errors.append(f"Group '{group_name}' species must be a list")
            elif not all(isinstance(s, str) and s.strip() for s in species):
                errors.append(f"Group '{group_name}' species must be names (non-empty strings)")
            elif len(set(species)) != len(species):
                duplicates = sorted({s for s in species if species.count(s) > 1})
                errors.append(f"Group '{group_name}' lists species more than once: {', '.join(duplicates)}")

            # Validate ratio if present
            group_ratio = group_config.get("ratio")
            if group_ratio is not None:
                try:
                    ratio_val = float(group_ratio)
                    if not (0.0 <= ratio_val <= 1.0):
                        errors.append(f"Group '{group_name}' ratio must be between 0.0 and 1.0")
                except (ValueError, TypeError):
                    errors.append(f"Group '{group_name}' ratio must be a valid number")

    # Validate disk reserve
    disk_reserve_mb = config.get("disk_reserve_mb")
    if disk_reserve_mb is not None:
        try:
            reserve_val = int(disk_reserve_mb)
            if reserve_val < 512:
                errors.append("Disk reserve must be at least 512 MB")
        except (ValueError, TypeError):
            errors.append("Disk reserve must be a valid integer")

    # Validate frontend gain
    VALID_GAINS = {"min", "low", "mid", "high"}
    frontend_gain = config.get("frontend_gain")
    if frontend_gain is not None and frontend_gain not in VALID_GAINS:
        errors.append(f"frontend_gain must be one of: {', '.join(sorted(VALID_GAINS))}")

    # Validate gain GPIO pins
    for pin_key in ("frontend_gain_pin_a", "frontend_gain_pin_b"):
        pin = config.get(pin_key)
        if pin is not None:
            try:
                if int(pin) < 0:
                    errors.append(f"{pin_key} must be non-negative")
            except (ValueError, TypeError):
                errors.append(f"{pin_key} must be a valid integer")

    return errors


def parse(text: str) -> dict[str, Any]:
    """Parse the YAML text; the root must be a mapping. Raises ValueError."""
    return load_mapping(text)


def dump(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, default_flow_style=False)


def with_load_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """`data` with LOAD_DEFAULTS for missing keys."""
    return {**LOAD_DEFAULTS, **data}
