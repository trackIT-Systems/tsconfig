"""Settings of the telemetry daemon (/etc/tsconfig/tstelemetry.yml).

Build-time data installed with the image, root-owned and not on the boot
partition: operators do not configure telemetry. The file holds data only:
which collectors run, how often, and where results go. There is no way to
supply code, unlike mqttutil.conf before it. Every collector has its own
settings class, so its default interval also applies when the file sets only
`enabled`.
"""

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_CONFIG = Path("/etc/tsconfig/tstelemetry.yml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CollectorSettings(_Strict):
    enabled: bool = True
    interval: int = Field(60, ge=10, le=86400, description="Seconds between two readings")


class HourlyCollectorSettings(CollectorSettings):
    interval: int = Field(3600, ge=10, le=86400, description="Seconds between two readings")


class DiskSettings(CollectorSettings):
    mounts: list[str] = Field(default_factory=lambda: ["/", "/data"], description="Mount points to report")


class NetworkSettings(CollectorSettings):
    interval: int = Field(600, ge=10, le=86400, description="Seconds between two readings")
    interfaces: list[str] = Field(
        default_factory=lambda: ["wireguard", "eth0", "wlan0", "wwan0"],
        description="Interfaces to report, also when they are missing",
    )


class JournalStatsSettings(CollectorSettings):
    interval: int = Field(600, ge=10, le=86400, description="Seconds between two readings")


class CollectorsSettings(_Strict):
    system: CollectorSettings = Field(default_factory=CollectorSettings)
    timesync: CollectorSettings = Field(default_factory=CollectorSettings)
    thermal: CollectorSettings = Field(default_factory=CollectorSettings)
    disk: DiskSettings = Field(default_factory=DiskSettings)
    pmic: CollectorSettings = Field(default_factory=CollectorSettings)
    throttled: CollectorSettings = Field(default_factory=CollectorSettings)
    # Reset reason of the last boot: only changes at boot
    rsts: HourlyCollectorSettings = Field(default_factory=HourlyCollectorSettings)
    clocks: CollectorSettings = Field(default_factory=CollectorSettings)
    voltages: CollectorSettings = Field(default_factory=CollectorSettings)
    wittypi: CollectorSettings = Field(default_factory=CollectorSettings)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    modem: HourlyCollectorSettings = Field(default_factory=HourlyCollectorSettings)
    configs: HourlyCollectorSettings = Field(default_factory=HourlyCollectorSettings)
    release: HourlyCollectorSettings = Field(default_factory=HourlyCollectorSettings)
    # Service versions from the image's manifest: only change with a tsOS update
    services: HourlyCollectorSettings = Field(default_factory=HourlyCollectorSettings)
    journalstats: JournalStatsSettings = Field(default_factory=JournalStatsSettings)


# Syslog priorities 0..6 by name; debug (7) is never published
Level = Literal["emerg", "alert", "crit", "err", "warning", "notice", "info"]
LEVELS: tuple[Level, ...] = ("emerg", "alert", "crit", "err", "warning", "notice", "info")


class JournalLimits(_Strict):
    """How many journal entries of one level are published; see docs/logging.md, "Limits"."""

    repeat_window: int = Field(600, ge=0, le=86400, description="Seconds in which a repeated message is sent once")
    repeat_window_max: int = Field(
        86400,
        ge=0,
        le=604800,
        description="Longest window: a message that keeps repeating doubles its window up to this",
    )
    burst: int = Field(10, ge=0, le=10000, description="Entries per unit sent at once before `rate` applies")
    rate: float = Field(60, gt=0, le=86400, description="Seconds per entry and unit after the burst")
    budget: int = Field(100, ge=0, le=100000, description="Entries per hour for the whole station")
    max_length: int = Field(256, ge=16, le=65536, description="Characters per message")


class JournalLimitOverrides(_Strict):
    """The limits of one level that differ from the default ones."""

    repeat_window: int | None = Field(None, ge=0, le=86400)
    repeat_window_max: int | None = Field(None, ge=0, le=604800)
    burst: int | None = Field(None, ge=0, le=10000)
    rate: float | None = Field(None, gt=0, le=86400)
    budget: int | None = Field(None, ge=0, le=100000)
    max_length: int | None = Field(None, ge=16, le=65536)


class JournalIgnore(_Strict):
    """Journal entries that are not published (known noise); they stay in the local journal and
    are counted as `ignored` in journalstats. Every field given must match."""

    unit: str | None = Field(None, description="Unit as in the topic, e.g. 'kernel' or 'tsschedule'")
    identifier: str | None = Field(None, description="SYSLOG_IDENTIFIER")
    message: str | None = Field(None, description="Regular expression searched in the message")

    @model_validator(mode="after")
    def _check(self) -> "JournalIgnore":
        if self.unit is None and self.identifier is None and self.message is None:
            raise ValueError("an ignore rule needs unit, identifier or message")
        if self.message is not None:
            try:
                re.compile(self.message)
            except re.error as e:
                raise ValueError(f"invalid message pattern {self.message!r}: {e}") from e
        return self

    def matches(self, unit: str, identifier: str, message: str) -> bool:
        return (
            (self.unit is None or self.unit == unit)
            and (self.identifier is None or self.identifier == identifier)
            and (self.message is None or re.search(self.message, message) is not None)
        )


class JournalSettings(_Strict):
    """Journal entries published per unit and level (docs/logging.md, "Forwarding over MQTT")."""

    enabled: bool = True
    # The lowest level published; the bridge selects what leaves the station
    level: Level = "info"
    limits: JournalLimits = Field(default_factory=JournalLimits)
    levels: dict[Level, JournalLimitOverrides] = Field(default_factory=dict)
    ignore: list[JournalIgnore] = Field(default_factory=list)

    def limits_for(self, level: Level) -> JournalLimits:
        override = self.levels.get(level)
        if override is None:
            return self.limits
        return self.limits.model_copy(update=override.model_dump(exclude_none=True))


class BrokerSettings(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(1883, ge=1, le=65535)


class FileSettings(_Strict):
    """Daily CSV files, one per collector."""

    enabled: bool = True
    path: str = "/data"


class TelemetrySettings(_Strict):
    broker: BrokerSettings = Field(default_factory=BrokerSettings)
    # Payload formats published over MQTT, each on its own topic; empty means no MQTT
    formats: list[Literal["csv", "json", "cbor"]] = Field(default_factory=lambda: ["csv", "json", "cbor"])
    files: FileSettings = Field(default_factory=FileSettings)
    collectors: CollectorsSettings = Field(default_factory=CollectorsSettings)
    journal: JournalSettings = Field(default_factory=JournalSettings)


def load_settings(path: Path) -> TelemetrySettings:
    """Read the settings file; a missing or empty file means the defaults.

    Raises:
        ValueError: The file is not valid YAML or does not match the schema.
    """
    try:
        data: Any = yaml.safe_load(path.read_text())
    except FileNotFoundError:
        data = None
    except yaml.YAMLError as e:
        raise ValueError(f"{path} is not valid YAML: {e}") from e
    return TelemetrySettings.model_validate(data or {})
