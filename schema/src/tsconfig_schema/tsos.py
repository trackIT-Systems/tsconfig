"""The service versions of each tsOS release, for stations that don't report their own.

tsOS images from the manifest on (/usr/lib/tsos/versions.json) report their
service versions; older ones only their tsOS release (/etc/os-release). This
table, generated from the image repositories (scripts/generate_tsos_table.py),
covers those. It is closed: no release without a manifest will be added.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from tsconfig_schema.versions import Version, parse_version

# The oldest tsOS release of each variant (VARIANT_ID in /etc/os-release) the table lists.
# Older stations run service versions below the schema's minimum.
MIN_TSOS: dict[str, Version] = {
    "audio": Version.parse("2026.5.2"),
    "vhf": Version.parse("2026.9.1"),
    "fsk": Version.parse("2027.0.10"),
}


@cache
def _table() -> dict[str, dict[Version, dict[str, Version]]]:
    raw = json.loads(resources.files("tsconfig_schema").joinpath("tsos_releases.json").read_text())
    return {
        variant: {
            Version.parse(release): {service: Version.parse(v) for service, v in services.items()}
            for release, services in rows.items()
        }
        for variant, rows in raw.items()
    }


def resolve(variant: str | None, release: str | None) -> dict[str, Version] | None:
    """The service versions of tsOS `release` of `variant`, or None if the table doesn't list it."""
    version = parse_version(release)
    if not variant or version is None:
        return None
    rows = _table().get(variant.lower())
    if rows is None or version not in rows:
        return None
    return dict(rows[version])


def below_minimum(variant: str | None, release: str | None) -> bool:
    """Whether `release` of `variant` is older than the oldest release the table lists."""
    version = parse_version(release)
    if not variant or version is None or variant.lower() not in MIN_TSOS:
        return False
    return version < MIN_TSOS[variant.lower()]


def releases(variant: str) -> list[Version]:
    """The releases of `variant` the table lists, oldest first."""
    return sorted(_table().get(variant, {}))
