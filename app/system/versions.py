"""The service versions of this station, for writing configs it can read (tsconfig#31).

tsOS images write /usr/lib/tsos/versions.json with every service's version and
commit. Older images only have /etc/os-release; their versions come from the
schema package's table of tsOS releases. In server mode there is no station:
configs are kept in the newest schema and nothing is filtered.
"""

from __future__ import annotations

import json
import platform
from functools import cache
from pathlib import Path
from typing import Any

import tsconfig_schema

from app.logging_config import get_logger

logger = get_logger(__name__)

MANIFEST = Path("/usr/lib/tsos/versions.json")


def read_manifest(path: Path | None = None) -> dict[str, Any] | None:
    """The image's manifest (MANIFEST unless `path`), or None if there is none (or it can't be read)."""
    path = path or MANIFEST
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        logger.warning("Cannot read %s: %s", path, e)
        return None
    return data if isinstance(data, dict) else None


def manifest_services(manifest: dict[str, Any]) -> dict[str, dict[str, str]]:
    """{service: {"version": ..., "commit": ...}} of a manifest."""
    services = manifest.get("services")
    if not isinstance(services, dict):
        return {}
    return {
        name: {"version": str(info.get("version") or ""), "commit": str(info.get("commit") or "")}
        for name, info in services.items()
        if isinstance(info, dict)
    }


def _os_release() -> dict[str, str]:
    try:
        return platform.freedesktop_os_release()
    except OSError:
        return {}


def station_report() -> dict[str, Any]:
    """What this station runs, for a deploy to write configs it can read (ecohub#417).

    `tsos` is the release from /etc/os-release (variant, version), as the telemetry
    collector `release` sends it; `services` is {service: {"version", "commit"}} from the
    image's manifest, as the collector `services` sends it, empty without a manifest.
    """
    release = _os_release()
    manifest = read_manifest()
    return {
        "tsos": {"variant": release.get("VARIANT_ID"), "version": release.get("VERSION_ID")},
        "services": manifest_services(manifest) if manifest is not None else {},
    }


@cache
def station_versions() -> dict[str, tsconfig_schema.Version]:
    """{service: version} of this station; empty in server mode or when unknown."""
    from app.config_loader import config_loader

    if config_loader.is_server_mode():
        return {}
    manifest = read_manifest()
    if manifest is not None:
        return tsconfig_schema.versions({name: info["version"] for name, info in manifest_services(manifest).items()})
    release = _os_release()
    return tsconfig_schema.resolve(release.get("VARIANT_ID"), release.get("VERSION_ID")) or {}
