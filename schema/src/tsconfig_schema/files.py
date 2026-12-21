"""The config files the schema knows: which service reads each, and which keys each version supports.

A file can need a tsconfig version on the station (`since_tsconfig`): tsconfig
is what accepts the file from a config bundle, and older ones skip files they
don't know. A key can need a version of the service that reads the file
(`KeyRule`). Keys marked `fixed_by_tsos` are set by the systemd unit's command
line in every supported image; a value in the file has no effect. Paths marked
`overridable` can be set per station: the station's value replaces the group's
as a whole (ecohub#418).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from tsconfig_schema.formats import (
    authorized_keys,
    hotspot,
    lotekfsk,
    radiotracking,
    schedule,
    soundscapepipe,
    tslocation,
    userconf,
)
from tsconfig_schema.versions import (
    PYLOTEKFSK,
    PYRADIOTRACKING,
    SOUNDSCAPEPIPE,
    TSCONFIG,
    TSSCHEDULE,
    YOLOBAT,
    Version,
    Versions,
)

Path = tuple[str, ...]


@dataclass(frozen=True)
class KeyRule:
    """`path` is supported from `since` and before `until` of `service`; `*` matches any key."""

    path: Path
    service: str
    since: Version | None = None
    until: Version | None = None

    def supported_by(self, version: Version) -> bool:
        return (self.since is None or version >= self.since) and (self.until is None or version < self.until)

    def describe(self) -> str:
        if self.since is not None and self.until is not None:
            return f"{self.service} {self.since} to before {self.until}"
        if self.since is not None:
            return f"{self.service} {self.since} or newer"
        return f"{self.service} older than {self.until}"


@dataclass(frozen=True)
class Overridable:
    """A key path a station can set for itself; its value must be of `type` (checked with pydantic).

    An override replaces the value as a whole, lists included. It applies only where the parent of
    `path` is a mapping in the group's file: it doesn't add the sections above it (no detector is
    turned on by a station's value).
    """

    path: Path
    type: Any
    description: str = ""


@dataclass(frozen=True)
class FileSpec:
    name: str
    format: ModuleType
    service: str | None = None
    since_tsconfig: Version | None = None
    strict: bool = False
    rules: tuple[KeyRule, ...] = ()
    fixed_by_tsos: frozenset[Path] = field(default_factory=frozenset)
    overridable: tuple[Overridable, ...] = ()


def _v(text: str) -> Version:
    return Version.parse(text)


# The station's species list for yolobat's reassign: canonical taxonomy codes, as ecohub stores them
# (soundscapepipe#31). soundscapepipe reads it since 2027.0.2, through yolobat 2027.0.3.
SPECIES_LIST: Path = ("detectors", "yolobat", "species_list")


FILES: dict[str, FileSpec] = {
    spec.name: spec
    for spec in (
        FileSpec(
            radiotracking.FILE_NAME,
            radiotracking,
            service=PYRADIOTRACKING,
            rules=(
                KeyRule(("rtl-sdr", "fullscale_dbm"), PYRADIOTRACKING, since=_v("0.5.0")),
                KeyRule(("rtl-sdr", "spectrum_interval_s"), PYRADIOTRACKING, since=_v("0.5.0")),
                KeyRule(("rtl-sdr", "levels_interval_s"), PYRADIOTRACKING, since=_v("0.5.2")),
                KeyRule(("analysis", "shadow_bins"), PYRADIOTRACKING, since=_v("0.5.0")),
                KeyRule(("publish", "mqtt_client_id"), PYRADIOTRACKING, since=_v("0.5.0")),
                KeyRule(("rtl-sdr", "status_interval"), PYRADIOTRACKING, until=_v("0.5.0")),
                KeyRule(("optional arguments", "schedule"), PYRADIOTRACKING, until=_v("0.5.0")),
                KeyRule(("publish", "mqtt_verbose"), PYRADIOTRACKING, until=_v("0.5.0")),
                KeyRule(("dashboard",), PYRADIOTRACKING, until=_v("0.5.0")),
            ),
            fixed_by_tsos=frozenset(
                {
                    ("optional arguments", "station"),
                    ("publish", "mqtt"),
                    ("publish", "mqtt_host"),
                    ("publish", "mqtt_port"),
                    ("publish", "csv"),
                    ("publish", "export_config"),
                    ("publish", "path"),
                }
            ),
        ),
        FileSpec(
            soundscapepipe.FILE_NAME,
            soundscapepipe,
            service=SOUNDSCAPEPIPE,
            rules=(
                KeyRule(SPECIES_LIST, SOUNDSCAPEPIPE, since=_v("2027.0.2")),
                KeyRule(SPECIES_LIST, YOLOBAT, since=_v("2027.0.3")),
            ),
            fixed_by_tsos=frozenset({("station",), ("csvout",), ("mqtt",), ("stdout",)}),
            overridable=(
                Overridable(SPECIES_LIST, list[str] | None, "The station's species list (canonical taxonomy codes)"),
            ),
        ),
        FileSpec(schedule.FILE_NAME, schedule, service=TSSCHEDULE),
        FileSpec(
            tslocation.FILE_NAME,
            tslocation,
            service=TSCONFIG,
            since_tsconfig=_v("2026.11.1.post1"),
            strict=True,
        ),
        FileSpec(lotekfsk.FILE_NAME, lotekfsk, service=PYLOTEKFSK, since_tsconfig=_v("2027.0.1"), strict=True),
        FileSpec(authorized_keys.FILE_NAME, authorized_keys),
        FileSpec(userconf.FILE_NAME, userconf, since_tsconfig=_v("2026.10.5")),
        FileSpec(hotspot.FILE_NAME, hotspot, since_tsconfig=_v("2026.10.5")),
    )
}


def spec(name: str) -> FileSpec:
    """The file's spec. Raises KeyError for a file the schema doesn't know."""
    return FILES[name]


def files_for(station: Versions) -> list[str]:
    """The files a station accepts; without a known tsconfig version, all of them."""
    return [name for name in FILES if file_supported(name, station)]


def file_supported(name: str, station: Versions) -> bool:
    since = FILES[name].since_tsconfig
    return since is None or TSCONFIG not in station or station[TSCONFIG] >= since


def fixed_by_tsos(name: str) -> frozenset[Path]:
    """Key paths the tsOS systemd unit sets on the command line; the editor doesn't offer them."""
    return FILES[name].fixed_by_tsos


def overridable(name: str) -> tuple[Overridable, ...]:
    """The key paths of file `name` a station can override; none for a file the schema doesn't know."""
    return FILES[name].overridable if name in FILES else ()
