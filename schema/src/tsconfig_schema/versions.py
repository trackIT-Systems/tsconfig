"""Service versions: what a station runs, and the oldest the schema supports.

A service is named like its repository and its folder in the tsOS image
(`/usr/local/src/<service>`). Versions are the services' release tags:
calendar versions (`2026.10.3`), semantic versions (`0.5.2`, `v0.6.3`) and
post releases of a tag (`2026.11.1.post2`). Tags on commits that tsOS images
pinned before every pin had a release were added afterwards (tsconfig#31).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import total_ordering

TSCONFIG = "tsconfig"
TSSCHEDULE = "tsschedule"
SOUNDSCAPEPIPE = "soundscapepipe"
YOLOBAT = "yolobat"
PYBIRDEDGE = "pybirdedge"
PYRADIOTRACKING = "pyradiotracking"
PYLOTEKFSK = "pylotekfsk"

SERVICES = (TSCONFIG, TSSCHEDULE, SOUNDSCAPEPIPE, YOLOBAT, PYBIRDEDGE, PYRADIOTRACKING, PYLOTEKFSK)

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:\.post(\d+))?$")


@total_ordering
@dataclass(frozen=True)
class Version:
    """A release version; `v0.6.3` equals `0.6.3`, `1.2` equals `1.2.0`."""

    release: tuple[int, ...]
    post: int = 0
    text: str = ""

    @classmethod
    def parse(cls, value: str | Version) -> Version:
        if isinstance(value, Version):
            return value
        match = _VERSION_RE.match(str(value).strip())
        if not match:
            raise ValueError(f"{value!r} is not a release version")
        release = tuple(int(part) for part in match.group(1).split("."))
        while len(release) > 1 and release[-1] == 0:
            release = release[:-1]
        return cls(release, int(match.group(2) or 0), str(value).strip())

    @property
    def _key(self) -> tuple[tuple[int, ...], int]:
        return self.release, self.post

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return self._key == other._key

    def __hash__(self) -> int:
        return hash(self._key)

    def __lt__(self, other: Version) -> bool:
        return self._key < other._key

    def __str__(self) -> str:
        return self.text or ".".join(map(str, self.release)) + (f".post{self.post}" if self.post else "")

    def __repr__(self) -> str:
        return f"Version({str(self)!r})"


def parse_version(value: str | Version | None) -> Version | None:
    """The version, or None if `value` is empty or not a release version (e.g. `2027.0.19-3-gabc123`)."""
    if value is None or value == "":
        return None
    try:
        return Version.parse(value)
    except ValueError:
        return None


Versions = Mapping[str, Version]


def versions(mapping: Mapping[str, str | Version | None]) -> dict[str, Version]:
    """Parse {service: version}; services without a release version are left out."""
    parsed = {service: parse_version(value) for service, value in mapping.items()}
    return {service: version for service, version in parsed.items() if version is not None}


# The oldest version of each service the schema writes configs for: what the
# final tsOS 2026 releases ship (tsconfig#31). Older stations are refused and
# have to update tsOS first.
MINIMUM: dict[str, Version] = {
    TSCONFIG: Version.parse("2026.7.2"),  # tsOS-vhf 2026.9.1 (base 2026.9.1)
    TSSCHEDULE: Version.parse("v0.3.1"),  # tsOS-base 2026.7.1
    SOUNDSCAPEPIPE: Version.parse("2026.10.3"),  # the rewrite, tsOS-audio 2026.12.1
    PYRADIOTRACKING: Version.parse("0.4.2"),  # tsOS-vhf 2026.9.1
    PYLOTEKFSK: Version.parse("0.2.0"),  # tsOS-fsk 2027.0.10
}


def below_minimum(station: Versions) -> list[str]:
    """The services of `station` older than the schema supports, as `service version < minimum`."""
    return [
        f"{service} {station[service]} < {minimum}"
        for service, minimum in MINIMUM.items()
        if service in station and station[service] < minimum
    ]


# tsconfig releases of the tsOS 2026 images (branch release/2026) are 2026.7.x;
# tsOS 2027 starts with 2026.8.1. Values that depend on the image, such as the
# folder of the detector models, follow this boundary.
TSOS_2027_TSCONFIG = Version.parse("2026.8.1")


def is_tsos_2026(station: Versions) -> bool:
    """Whether the station runs a tsOS 2026 image, judged by its tsconfig; False if unknown."""
    return TSCONFIG in station and station[TSCONFIG] < TSOS_2027_TSCONFIG
