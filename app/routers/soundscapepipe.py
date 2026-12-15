"""Soundscapepipe configuration endpoints."""

import asyncio
import datetime
import json
import os
import socket
import subprocess
from pathlib import Path
from typing import Any

import httpx
from fastapi.responses import StreamingResponse

from app.utils.stream_sample import FORMATS, StreamFormatError, open_sample
from app.utils.subprocess_async import run_subprocess_async


# Check if ALSA is available by checking for /proc/asound/cards
# This is only needed for tracker mode with hardware validation
def _check_alsa_available() -> bool:
    """Check if /proc/asound/cards exists."""
    return os.path.exists("/proc/asound/cards")


ALSA_AVAILABLE = _check_alsa_available()

import yaml
from fastapi import HTTPException, Query
from pydantic import BaseModel, Field

from app.config_loader import config_loader
from app.configs.soundscapepipe import SoundscapepipeConfig
from app.identity import OPERATOR_HOME
from app.logging_config import get_logger
from app.routers.base import BaseConfigRouter

logger = get_logger(__name__)


def is_system_default_device(device_name: str) -> bool:
    """Check if a device is a system default/virtual device that should be filtered out."""
    # Convert to lowercase for case-insensitive matching
    name_lower = device_name.lower()

    # List of system/virtual device names to exclude (using word boundaries for precision)
    exact_matches = [
        "default",
        "sysdefault",
        "dmix",
        "pulse",
        "pipewire",
        "jack",
        "iec958",
        "spdif",
        "surround40",
        "surround51",
        "surround71",
        "front",
        "rear",
        "center_lfe",
        "/dev/dsp",  # OSS devices
        "null",
        "dummy",
    ]

    # Check for exact matches (device name exactly matches or starts with system name)
    for sys_device in exact_matches:
        if name_lower == sys_device or name_lower.startswith((sys_device + " ", sys_device + ":")):
            return True

    # Special case for HDMI devices - check if it's a generic HDMI output
    # Allow specific HDMI devices with meaningful names, filter generic ones
    return (
        "hdmi" in name_lower
        and ("hw:" in name_lower or "alsa" in name_lower)
        and (name_lower.strip().endswith("hdmi") or "hdmi 0" in name_lower or "hdmi 1" in name_lower)
    )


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


# Create the router using the base class
soundscapepipe_router = BaseConfigRouter(SoundscapepipeConfig, "soundscapepipe", "soundscapepipe")
router = soundscapepipe_router.router


# Override get method to support config_group
@router.get("")
async def get_soundscapepipe(
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    return await soundscapepipe_router.get_config(config_group)


# Override methods to use our specific model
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


def _current_config(config_group: str | None) -> dict[str, Any]:
    """The config as it is in the file, or empty if there is none (or it can't be read)."""
    try:
        current = soundscapepipe_router.get_config_instance(config_group).load()
    except (FileNotFoundError, ValueError, TypeError, OSError):
        return {}
    return current if isinstance(current, dict) else {}


@router.put("")
async def update_soundscapepipe(
    config: SoundscapepipeConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    config_dict = config.model_dump(exclude_none=True)
    if config_dict.get("output_device_match") == "none":
        config_dict.pop("output_device_match", None)
    config_dict = keep_unmodeled_keys(config_dict, _current_config(config_group))
    return await soundscapepipe_router.update_config_helper(config_dict, config_group)


@router.post("/validate")
async def validate_soundscapepipe(
    config: SoundscapepipeConfigUpdate,
    config_group: str | None = Query(None, description="Config group name for server mode"),
):
    config_dict = config.model_dump(exclude_none=True)
    if config_dict.get("output_device_match") == "none":
        config_dict.pop("output_device_match", None)
    return soundscapepipe_router.validate_config_helper(config_dict, config_group)


SAMPLE_SECONDS = (10, 30, 60)
DEFAULT_STREAM_PORT = 5001
DEFAULT_SOUNDFILE_FORMAT = "flac"  # soundscapepipe's default


def _stream_settings() -> tuple[int, str]:
    """The stream's port and the format soundscapepipe records in, from soundscapepipe.yml."""
    try:
        config = soundscapepipe_router.config_instance.load() or {}
    except (FileNotFoundError, ValueError, TypeError):
        config = {}
    try:
        port = int(config.get("stream_port") or DEFAULT_STREAM_PORT)
    except (ValueError, TypeError):
        port = DEFAULT_STREAM_PORT
    return port, str(config.get("soundfile_format") or DEFAULT_SOUNDFILE_FORMAT).lower()


def _stream_client() -> httpx.AsyncClient:
    """The client for soundscapepipe's stream; a function, so tests can give it a fake transport."""
    return httpx.AsyncClient(timeout=httpx.Timeout(10.0))


@router.get("/sample")
async def download_sample(seconds: int = Query(..., description=f"Length in seconds, one of {SAMPLE_SECONDS}")):
    """A file of the next `seconds` of live audio, at the full sample rate, in the format
    soundscapepipe records in (`soundfile_format`: WAV or FLAC; other formats are refused, 409).

    It is cut from soundscapepipe's live stream (`/stream.<format>`) from the moment of the
    request, so the download takes as long as the sample. Disabled in server mode: there is no
    stream.
    """
    if config_loader.is_server_mode():
        raise HTTPException(status_code=404, detail="No live audio in server mode")
    if seconds not in SAMPLE_SECONDS:
        raise HTTPException(status_code=422, detail=f"seconds must be one of {SAMPLE_SECONDS}")
    port, fmt = _stream_settings()
    if fmt not in FORMATS:
        raise HTTPException(status_code=409, detail=f"No samples in {fmt}: only {', '.join(FORMATS)}")

    client = _stream_client()
    response = None
    try:
        request = client.build_request("GET", f"http://127.0.0.1:{port}/stream.{fmt}")
        response = await client.send(request, stream=True)
        if response.status_code != 200:
            raise HTTPException(status_code=503, detail=f"Live stream not available ({response.status_code})")
        sample = await open_sample(response.aiter_bytes(), fmt, seconds)
    except BaseException as e:
        if response is not None:
            await response.aclose()
        await client.aclose()
        if isinstance(e, httpx.HTTPError | StreamFormatError):
            logger.warning("Cannot read the live stream for a sample: %s", e)
            raise HTTPException(status_code=503, detail=f"Live stream not available: {e}") from e
        raise

    start = datetime.datetime.now(datetime.UTC)
    filename = f"{socket.gethostname()}_{start:%Y-%m-%dT%H%M%SZ}.{sample.extension}"

    async def body():
        try:
            async for data in sample.body():
                yield data
        except (httpx.HTTPError, StreamFormatError) as e:
            # The headers are sent: the browser sees a short download and reports it as failed
            logger.warning("Live stream broke off during a %s s sample: %s", seconds, e)
        finally:
            await response.aclose()
            await client.aclose()

    headers = {"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"}
    if sample.size is not None:
        headers["Content-Length"] = str(sample.size)  # the browser shows the progress
    return StreamingResponse(body(), media_type=sample.media_type, headers=headers)


# Keep the special endpoints that are unique to soundscapepipe
def _load_audio_devices_config() -> dict[str, Any]:
    """Load audio devices configuration from YAML file."""
    config_file = Path(__file__).parent.parent / "configs" / "audio_devices.yml"
    try:
        with open(config_file, "r") as f:
            return yaml.safe_load(f) or {"input": [], "output": []}
    except FileNotFoundError:
        return {"input": [], "output": []}
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise HTTPException(status_code=500, detail=f"Failed to load audio devices config: {e!s}")


def _load_model_files_config() -> dict[str, Any]:
    """Load model files configuration from YAML file."""
    config_file = Path(__file__).parent.parent / "configs" / "model_files.yml"
    try:
        with open(config_file, "r") as f:
            return yaml.safe_load(f) or {"birdedge": [], "yolobat": [], "audioprotopnet": []}
    except FileNotFoundError:
        return {"birdedge": [], "yolobat": [], "audioprotopnet": []}
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise HTTPException(status_code=500, detail=f"Failed to load model files config: {e!s}")


def _parse_alsa_cards() -> list[dict[str, Any]]:
    """Parse /proc/asound/cards to get card information.

    Returns list of cards with card_id, short_name, and full_name.
    Example:
    [
        {'card_id': 0, 'short_name': 'Headphones', 'full_name': 'bcm2835 Headphones'},
        {'card_id': 1, 'short_name': 'Microphone', 'full_name': '384kHz AudioMoth USB Microphone'},
        {'card_id': 2, 'short_name': 'Frontend', 'full_name': 'trackIT Analog Frontend'}
    ]
    """
    import re

    cards = []
    try:
        with open("/proc/asound/cards", "r") as f:
            content = f.read()
            # Parse format like:
            # 2 [Frontend       ]: USB-Audio - trackIT Analog Frontend
            #                     trackIT Analog Frontend at usb-...
            # Pattern to match card number, short name, and full name
            pattern = r"^\s*(\d+)\s+\[([^\]]+)\s*\]\s*:\s*[^-]+-\s*(.+?)$"
            for line in content.split("\n"):
                match = re.match(pattern, line.strip())
                if match:
                    card_info = {
                        "card_id": int(match.group(1)),
                        "short_name": match.group(2).strip(),
                        "full_name": match.group(3).strip(),
                    }
                    cards.append(card_info)
    except (OSError, UnicodeDecodeError) as e:
        logger.warning("Could not read /proc/asound/cards: %s", e)

    return cards


def _match_device_name(config_name: str, device_info: dict[str, Any]) -> bool:
    """Check if a configured device name matches a device.

    Config names are like 'trackIT Analog Frontend' or '384kHz AudioMoth USB Microphone'
    Device info contains 'name', 'card_short_name', and 'card_full_name'

    Matching priority:
    1. Exact match or substring match with full card name
    2. Card short name appears as a word in config name
    """
    import re

    config_lower = config_name.lower()

    # Get device information
    card_full_name = device_info.get("card_full_name", "").lower()
    card_short_name = device_info.get("card_short_name", "").lower()

    # Priority 1: Check if config matches the full card name
    if card_full_name and (config_lower == card_full_name or config_lower in card_full_name):
        return True

    # Priority 2: Check if the card short name appears as a word in the config name
    return bool(card_short_name and re.search(r"\b" + re.escape(card_short_name) + r"\b", config_lower))


def _query_alsa_devices() -> dict[str, Any]:
    """Query ALSA devices by parsing /proc/asound/cards and generating device names.

    Returns a dictionary with 'input', 'output', and 'cards' keys.
    """
    input_devices = []
    output_devices = []

    try:
        # Parse /proc/asound/cards
        cards = _parse_alsa_cards()

        # Generate common ALSA device names for each card
        # These are the typical PCM device names that ALSA creates
        for card in cards:
            short_name = card["short_name"]
            card_id = card["card_id"]

            # Common input device names (for capture)
            input_device_names = [
                f"hw:CARD={short_name},DEV=0",
                f"plughw:CARD={short_name},DEV=0",
                f"default:CARD={short_name}",
                f"sysdefault:CARD={short_name}",
            ]

            # Common output device names (for playback)
            output_device_names = [
                f"hw:CARD={short_name},DEV=0",
                f"plughw:CARD={short_name},DEV=0",
                f"default:CARD={short_name}",
                f"sysdefault:CARD={short_name}",
            ]

            # Add input devices
            for idx, device_name in enumerate(input_device_names):
                device_info = {
                    "index": len(input_devices),
                    "name": device_name,
                    "card_id": card_id,
                    "card_short_name": short_name,
                    "card_full_name": card["full_name"],
                    "max_input_channels": 2,
                    "default_sample_rate": 48000,
                }
                input_devices.append(device_info)

            # Add output devices
            for idx, device_name in enumerate(output_device_names):
                device_info = {
                    "index": len(output_devices),
                    "name": device_name,
                    "card_id": card_id,
                    "card_short_name": short_name,
                    "card_full_name": card["full_name"],
                    "max_output_channels": 2,
                    "default_sample_rate": 48000,
                }
                output_devices.append(device_info)

    except Exception:
        logger.exception("Error querying ALSA devices")

    return {
        "input": input_devices,
        "output": output_devices,
        "cards": cards if "cards" in locals() else [],
    }


@router.get("/audio-devices")
async def get_audio_devices(refresh: bool = True) -> dict[str, Any]:
    """Get available audio input and output devices.

    Args:
        refresh: Whether to force refresh the device list (default: True)

    In tracker mode (default): Returns devices from config file that are present on the system.
    In server mode: Returns all devices from config file without validation.
    """
    # Load configuration file
    devices_config = _load_audio_devices_config()

    # In server mode or when ALSA tools are not available, return config as-is without hardware validation
    if config_loader.is_server_mode() or not ALSA_AVAILABLE:
        input_devices = []
        output_devices = []
        default_input = None
        default_output = None

        # Process input devices
        for idx, device in enumerate(devices_config.get("input", [])):
            device_with_index = device.copy()
            device_with_index["index"] = idx
            if device.get("is_default", False):
                default_input = idx
            input_devices.append(device_with_index)

        # Process output devices
        for idx, device in enumerate(devices_config.get("output", [])):
            device_with_index = device.copy()
            device_with_index["index"] = idx
            if device.get("is_default", False):
                default_output = idx
            output_devices.append(device_with_index)

        return {
            "input": input_devices,
            "output": output_devices,
            "default_input": default_input,
            "default_output": default_output,
            "refresh_attempted": False,
            "total_devices": len(input_devices) + len(output_devices),
            "filtered_devices": 0,
            "input_device_count": len(input_devices),
            "output_device_count": len(output_devices),
            "server_mode": config_loader.is_server_mode(),
            "alsa_available": ALSA_AVAILABLE,
        }

    # Tracker mode: Validate config against actual hardware
    try:
        # Refresh ALSA device list if requested
        if refresh:
            try:
                await run_subprocess_async(["alsactl", "scan"], capture_output=True, timeout=2, check=False)
            except (TimeoutError, subprocess.TimeoutExpired, FileNotFoundError, OSError):
                pass

        # Query all available devices from hardware
        alsa_devices = _query_alsa_devices()
        hw_input_devices = alsa_devices["input"]
        hw_output_devices = alsa_devices["output"]

        # Filter configured devices to only include those present on hardware
        input_devices = []
        output_devices = []
        default_input = None
        default_output = None
        config_filtered = 0

        # Process input devices from config
        for config_device in devices_config.get("input", []):
            config_name = config_device.get("name", "")

            # Find matching hardware device
            matched_hw_device = None
            for hw_dev in hw_input_devices:
                if _match_device_name(config_name, hw_dev):
                    matched_hw_device = hw_dev
                    break

            if matched_hw_device is not None:
                # Device exists on hardware, add it with actual hardware index
                device_info = {
                    "index": matched_hw_device["index"],
                    "name": config_name,  # Use config name for consistency
                    "max_input_channels": config_device.get("max_input_channels"),
                    "default_sample_rate": config_device.get("default_sample_rate"),
                    "is_default": config_device.get("is_default", False),
                }
                if device_info["is_default"]:
                    default_input = matched_hw_device["index"]
                input_devices.append(device_info)
            else:
                config_filtered += 1

        # Process output devices from config
        for config_device in devices_config.get("output", []):
            config_name = config_device.get("name", "")

            # Find matching hardware device
            matched_hw_device = None
            for hw_dev in hw_output_devices:
                if _match_device_name(config_name, hw_dev):
                    matched_hw_device = hw_dev
                    break

            if matched_hw_device is not None:
                # Device exists on hardware, add it with actual hardware index
                device_info = {
                    "index": matched_hw_device["index"],
                    "name": config_name,  # Use config name for consistency
                    "max_output_channels": config_device.get("max_output_channels"),
                    "default_sample_rate": config_device.get("default_sample_rate"),
                    "is_default": config_device.get("is_default", False),
                }
                if device_info["is_default"]:
                    default_output = matched_hw_device["index"]
                output_devices.append(device_info)
            else:
                config_filtered += 1

        return {
            "input": input_devices,
            "output": output_devices,
            "default_input": default_input,
            "default_output": default_output,
            "refresh_attempted": refresh,
            "total_devices": len(input_devices) + len(output_devices),
            "filtered_devices": config_filtered,
            "input_device_count": len(input_devices),
            "output_device_count": len(output_devices),
            "server_mode": False,
            "config_validated": True,
        }
    except Exception as e:
        logger.debug("Failed to query audio devices", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to query audio devices: {e!s}")


@router.get("/model-files")
async def get_model_files() -> dict[str, list[str]]:
    """Get available model files for BirdEdge and YoloBat."""

    # In server mode, return pre-populated list from config file
    if config_loader.is_server_mode():
        return _load_model_files_config()

    # Tracker mode: scan filesystem for model files
    model_files = {"birdedge": [], "yolobat": [], "audioprotopnet": []}

    # Look for BirdEdge models (only in subfolders, not root models directory)
    birdedge_paths = [str(OPERATOR_HOME / "pybirdedge/birdedge/models"), "/opt/pybirdedge/models"]

    for base_path in birdedge_paths:
        if os.path.exists(base_path):
            # Only search in subdirectories of the models folder
            for item in os.listdir(base_path):
                item_path = os.path.join(base_path, item)
                if os.path.isdir(item_path):
                    # Walk through this subdirectory to find .onnx files
                    for root, dirs, files in os.walk(item_path):
                        for file in files:
                            if file.endswith(".onnx"):
                                model_files["birdedge"].append(os.path.join(root, file))

    # Look for YoloBat models
    yolobat_paths = [str(OPERATOR_HOME / "yolobat/models"), "/opt/yolobat/models"]

    for base_path in yolobat_paths:
        if os.path.exists(base_path):
            for root, dirs, files in os.walk(base_path):
                for file in files:
                    if file.endswith((".xml", ".onnx")):
                        model_files["yolobat"].append(os.path.join(root, file))

    # Look for AudioProtoPNet models
    audioprotopnet_paths = [str(OPERATOR_HOME / "audioprotopnet/models"), "/opt/audioprotopnet/models"]

    for base_path in audioprotopnet_paths:
        if os.path.exists(base_path):
            for root, dirs, files in os.walk(base_path):
                for file in files:
                    if file.endswith(".onnx"):
                        model_files["audioprotopnet"].append(os.path.join(root, file))

    return model_files


@router.get("/lure-files")
async def get_lure_files() -> dict[str, Any]:
    """Get available lure files and directories."""
    lure_base_paths = [
        "/data/lure",
        str(OPERATOR_HOME / "lure"),
    ]

    directories = []
    files = []

    for base_path in lure_base_paths:
        if os.path.exists(base_path):
            base_path_obj = Path(base_path)

            # Get all directories (including the base path itself)
            directories.append(str(base_path_obj))
            for item in base_path_obj.rglob("*"):
                if item.is_dir():
                    directories.append(str(item))

            # Get all audio files
            audio_extensions = [".wav", ".mp3", ".flac", ".ogg", ".m4a", ".WAV", ".MP3", ".FLAC", ".OGG", ".M4A"]
            for ext in audio_extensions:
                for item in base_path_obj.rglob(f"*{ext}"):
                    if item.is_file():
                        files.append(str(item))

    return {"directories": sorted(directories), "files": sorted(files)}


@router.get("/species")
async def get_species() -> dict[str, Any]:
    """Get available species information from detection models."""
    return await asyncio.to_thread(_load_species_data)


def _load_species_data() -> dict[str, Any]:
    """Load the species lists of all detection models (blocking file reads)."""
    species_data = {"birdedge": [], "yolobat": [], "audioprotopnet": []}

    # Load BirdEdge species with multi-language support
    base_paths = [str(OPERATOR_HOME / "pybirdedge/birdedge/etc") + "/", "/opt/pybirdedge/etc/"]

    for base_path in base_paths:
        if os.path.exists(base_path):
            try:
                # Load scientific names from sci2i.json
                sci2i_path = os.path.join(base_path, "sci2i.json")
                eng2sci_path = os.path.join(base_path, "eng2sci.json")
                ger2sci_path = os.path.join(base_path, "ger2sci.json")

                scientific_names = set()
                eng_to_sci = {}
                ger_to_sci = {}
                sci_to_eng = {}
                sci_to_ger = {}

                # Load scientific names
                if os.path.exists(sci2i_path):
                    with open(sci2i_path, "r", encoding="utf-8") as f:
                        sci2i_data = json.load(f)
                        if isinstance(sci2i_data, dict):
                            scientific_names.update(sci2i_data.keys())

                # Load English to Scientific mapping
                if os.path.exists(eng2sci_path):
                    with open(eng2sci_path, "r", encoding="utf-8") as f:
                        eng2sci_data = json.load(f)
                        if isinstance(eng2sci_data, dict):
                            eng_to_sci.update(eng2sci_data)
                            # Create reverse mapping (sci to eng)
                            for eng, sci in eng2sci_data.items():
                                if sci in scientific_names:  # Only include if species exists in model
                                    sci_to_eng[sci] = eng

                # Load German to Scientific mapping
                if os.path.exists(ger2sci_path):
                    with open(ger2sci_path, "r", encoding="utf-8") as f:
                        ger2sci_data = json.load(f)
                        if isinstance(ger2sci_data, dict):
                            ger_to_sci.update(ger2sci_data)
                            # Create reverse mapping (sci to ger)
                            for ger, sci in ger2sci_data.items():
                                if sci in scientific_names:  # Only include if species exists in model
                                    sci_to_ger[sci] = ger

                # Create comprehensive species list with all name variants
                species_list = []
                for sci_name in sorted(scientific_names):
                    eng_name = sci_to_eng.get(sci_name, "")
                    ger_name = sci_to_ger.get(sci_name, "")

                    species_entry = {
                        "scientific": sci_name,
                        "english": eng_name,
                        "german": ger_name,
                        "display": f"{sci_name}"
                        + (f" ({eng_name})" if eng_name else "")
                        + (f" / {ger_name}" if ger_name else ""),
                        "searchable": " ".join(filter(None, [sci_name, eng_name, ger_name])).lower(),
                    }
                    species_list.append(species_entry)

                species_data["birdedge"] = species_list
                break  # Use the first path that works

            except (OSError, json.JSONDecodeError):
                # Continue to next path if this one fails
                continue

    # Fallback: Load BirdEdge species from JSON file if paths don't exist
    if not species_data["birdedge"]:
        try:
            birdedge_species_path = os.path.join(os.path.dirname(__file__), "..", "data", "birdedge_species.json")
            if os.path.exists(birdedge_species_path):
                with open(birdedge_species_path, "r", encoding="utf-8") as f:
                    birdedge_species_mapping = json.load(f)

                # Create species list with display information
                birdedge_species_list = []
                for data in birdedge_species_mapping.values():
                    scientific = data.get("scientific", "")
                    english = data.get("english", "")
                    german = data.get("german", "")

                    species_entry = {
                        "scientific": scientific,
                        "english": english,
                        "german": german,
                        "display": f"{scientific}"
                        + (f" ({english})" if english else "")
                        + (f" / {german}" if german else ""),
                        "searchable": " ".join(filter(None, [scientific, english, german])).lower(),
                    }
                    birdedge_species_list.append(species_entry)

                species_data["birdedge"] = sorted(birdedge_species_list, key=lambda x: x["scientific"])
        except (OSError, json.JSONDecodeError):
            # If loading fails, keep birdedge empty
            species_data["birdedge"] = []

    # Load YoloBat species from JSON file (now with abbreviations as keys)
    try:
        yolobat_species_path = os.path.join(os.path.dirname(__file__), "..", "data", "yolobat_species.json")
        if os.path.exists(yolobat_species_path):
            with open(yolobat_species_path, "r", encoding="utf-8") as f:
                yolobat_species_mapping = json.load(f)

            # Create species list with display information
            yolobat_species_list = []
            for abbreviation, data in yolobat_species_mapping.items():
                scientific = data.get("scientific", abbreviation)
                english = data.get("english", "")
                german = data.get("german", "")

                species_entry = {
                    "scientific": scientific,
                    "english": english,
                    "german": german,
                    "modelLabel": abbreviation,  # Store the abbreviation for model use
                    "display": f"{scientific}"
                    + (f" ({english})" if english else "")
                    + (f" / {german}" if german else ""),
                    "searchable": " ".join(filter(None, [scientific, english, german, abbreviation])).lower(),
                }
                yolobat_species_list.append(species_entry)

            species_data["yolobat"] = sorted(yolobat_species_list, key=lambda x: x["scientific"])
    except (OSError, json.JSONDecodeError):
        # If loading fails, keep yolobat empty
        species_data["yolobat"] = []

    # Load AudioProtoPNet species from JSON file (same format as birdedge)
    try:
        audioprotopnet_species_path = os.path.join(
            os.path.dirname(__file__), "..", "data", "audioprotopnet_species.json"
        )
        if os.path.exists(audioprotopnet_species_path):
            with open(audioprotopnet_species_path, "r", encoding="utf-8") as f:
                audioprotopnet_species_mapping = json.load(f)

            audioprotopnet_species_list = []
            for data in audioprotopnet_species_mapping.values():
                scientific = data.get("scientific", "")
                english = data.get("english", "")
                german = data.get("german", "")

                species_entry = {
                    "scientific": scientific,
                    "english": english,
                    "german": german,
                    "display": f"{scientific}"
                    + (f" ({english})" if english else "")
                    + (f" / {german}" if german else ""),
                    "searchable": " ".join(filter(None, [scientific, english, german])).lower(),
                }
                audioprotopnet_species_list.append(species_entry)

            species_data["audioprotopnet"] = sorted(audioprotopnet_species_list, key=lambda x: x["scientific"])
    except (OSError, json.JSONDecodeError):
        species_data["audioprotopnet"] = []

    return species_data


def _read_yaml_file(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _read_json_file(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@router.get("/yolobat-labels")
async def get_yolobat_labels(model_path: str) -> dict[str, Any]:
    """Get available labels for a specific YoloBat model from its metadata.yaml file."""
    try:
        if not model_path:
            raise HTTPException(status_code=400, detail="Model path is required")

        # Ensure the model path exists
        if not os.path.exists(model_path):
            raise HTTPException(status_code=404, detail=f"Model file not found: {model_path}")

        # Get the directory containing the model file
        model_dir = os.path.dirname(model_path)
        metadata_path = os.path.join(model_dir, "metadata.yaml")

        # Check if metadata.yaml exists
        if not os.path.exists(metadata_path):
            raise HTTPException(status_code=404, detail=f"Metadata file not found: {metadata_path}")

        # Load and parse the metadata.yaml file
        try:
            metadata = await asyncio.to_thread(_read_yaml_file, metadata_path)
        except yaml.YAMLError as e:
            raise HTTPException(status_code=500, detail=f"Failed to parse metadata.yaml: {e!s}")
        except (OSError, ValueError) as e:
            raise HTTPException(status_code=500, detail=f"Failed to read metadata.yaml: {e!s}")

        # Extract labels from metadata
        labels = []
        if isinstance(metadata, dict):
            # Look for labels in common locations in the metadata structure
            if "labels" in metadata:
                labels = metadata["labels"]
            elif "classes" in metadata:
                labels = metadata["classes"]
            elif "names" in metadata:
                labels = metadata["names"]
            elif "species" in metadata:
                labels = metadata["species"]
            else:
                # If no common label field found, return the entire metadata for inspection
                return {
                    "labels": [],
                    "raw_metadata": metadata,
                    "message": "No standard label field found in metadata. Check raw_metadata for available fields.",
                }

        # Ensure labels is a list
        if not isinstance(labels, list):
            if isinstance(labels, dict):
                # If labels is a dict, try to extract values or keys
                if all(isinstance(v, str) for v in labels.values()):
                    labels = list(labels.values())
                elif all(isinstance(k, (str, int)) for k in labels):
                    labels = list(labels.keys())
                else:
                    labels = []
            else:
                labels = []

        # Convert to list of strings and filter out empty values
        clean_labels = []
        for label in labels:
            if isinstance(label, str) and label.strip():
                clean_labels.append(label.strip())
            elif isinstance(label, (int, float)):
                clean_labels.append(str(label))

        # Load YoloBat species mapping to enhance labels with common names
        enhanced_labels = []
        yolobat_species_mapping = {}

        try:
            # Load species mapping (abbreviation -> species data)
            yolobat_species_path = os.path.join(os.path.dirname(__file__), "..", "data", "yolobat_species.json")
            if os.path.exists(yolobat_species_path):
                yolobat_species_mapping = await asyncio.to_thread(_read_json_file, yolobat_species_path)
        except (OSError, json.JSONDecodeError):
            # If loading fails, continue with empty mapping
            pass

        # Enhance labels with species information
        for label in clean_labels:
            # Look up the label directly in the mapping (labels are now keys)
            if label in yolobat_species_mapping:
                species_data = yolobat_species_mapping[label]
                scientific_name = species_data.get("scientific", label)
                enhanced_label = {
                    "scientific": scientific_name,
                    "english": species_data.get("english", ""),
                    "german": species_data.get("german", ""),
                    "display": f"{scientific_name}"
                    + (f" ({species_data.get('english', '')})" if species_data.get("english") else "")
                    + (f" / {species_data.get('german', '')}" if species_data.get("german") else ""),
                    "searchable": " ".join(
                        filter(
                            None,
                            [scientific_name, species_data.get("english", ""), species_data.get("german", ""), label],
                        )
                    ).lower(),
                }
            else:
                # No mapping found, use original label (could be unknown species or non-species like feeding-buzz)
                enhanced_label = {
                    "scientific": label,
                    "english": "",
                    "german": "",
                    "display": label,
                    "searchable": label.lower(),
                }
            enhanced_labels.append(enhanced_label)

        return {
            "labels": clean_labels,
            "enhanced_labels": enhanced_labels,
            "model_path": model_path,
            "metadata_path": metadata_path,
            "total_labels": len(clean_labels),
            "enhanced_count": len([label for label in enhanced_labels if label["english"] or label["german"]]),
        }

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.debug("Failed to load YoloBat labels", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to load YoloBat labels: {e!s}")
