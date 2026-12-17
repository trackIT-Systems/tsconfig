"""lotekfsk.yml of pylotekfsk's daemon lotekfskd.

pylotekfsk is strict: an unknown key, or a value of the wrong type, stops the
daemon (`daemon/config.py`, pylotekfsk 0.2.x). The models below accept exactly
what it does.
"""

from __future__ import annotations

from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from tsconfig_schema.formats._yaml import load_mapping

FILE_NAME = "lotekfsk.yml"

IDENTIFIER_KEYS = ("receiver_serial", "usb_serial", "port", "index")
LOG_LEVELS = ("debug", "info", "warning", "error")
MQTT_FORMATS = ("json", "csv", "cbor")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Receiver(_Strict):
    """One receiver; exactly one identifier is set."""

    receiver_serial: int | None = None
    usb_serial: str | int | None = None
    port: str | int | None = None
    index: int | None = Field(None, ge=0)
    led_on_time_ms: int | None = Field(None, ge=1, le=60)

    @model_validator(mode="after")
    def _one_identifier(self):
        given = [key for key in IDENTIFIER_KEYS if getattr(self, key) is not None]
        if len(given) != 1:
            raise ValueError(f"set exactly one of {', '.join(IDENTIFIER_KEYS)}")
        return self

    @property
    def identifier(self) -> tuple[str, Any]:
        key = next(key for key in IDENTIFIER_KEYS if getattr(self, key) is not None)
        return key, getattr(self, key)


class Matching(_Strict):
    window_s: float = Field(0.5, gt=0)
    timeout_s: float = Field(1.0, gt=0)
    require_valid_crc: bool = False

    @model_validator(mode="after")
    def _timeout(self):
        if self.timeout_s < self.window_s:
            raise ValueError("timeout_s must be at least window_s")
        return self


class Reconnect(_Strict):
    initial_delay_s: float = Field(1.0, gt=0)
    max_delay_s: float = Field(30.0, gt=0)

    @model_validator(mode="after")
    def _max(self):
        if self.max_delay_s < self.initial_delay_s:
            raise ValueError("max_delay_s must be at least initial_delay_s")
        return self


class Status(_Strict):
    interval_s: float = Field(60.0, gt=0)
    health_check_interval_s: float = Field(10.0, gt=0)


class _Records(_Strict):
    enabled: bool = True
    detections: bool = True
    matched: bool = True
    state: bool = True


class Csv(_Records):
    """CSV files go to `{path}/{station}/lotekfsk/`."""

    path: str | int | None = None


class Mqtt(_Records):
    host: str | int | None = None
    port: int = Field(1883, ge=1, le=65535)
    username: str | int | None = None
    password: str | int | None = None
    tls: bool = False
    qos: Literal[0, 1, 2] = 1
    keepalive: int = Field(60, gt=0)
    topic_prefix: str | int | None = None
    formats: list[Literal["json", "csv", "cbor"]] = Field(default_factory=lambda: list(MQTT_FORMATS), min_length=1)

    @field_validator("formats")
    @classmethod
    def _unique(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("formats must not repeat")
        return value

    @field_validator("topic_prefix")
    @classmethod
    def _prefix(cls, value):
        if value is not None:
            prefix = str(value).strip().strip("/")
            if not prefix or any(char in prefix for char in "#+"):
                raise ValueError("must not be empty or contain # or +")
        return value


class Publish(_Strict):
    csv: Csv | None = None
    mqtt: Mqtt | None = None


class LotekfskConfig(_Strict):
    station: str | int | None = None
    receivers: list[Receiver] = Field(..., min_length=1)
    matching: Matching | None = None
    reconnect: Reconnect | None = None
    status: Status | None = None
    publish: Publish | None = None
    log_level: str = "warning"

    @field_validator("log_level")
    @classmethod
    def _level(cls, value):
        if value.lower() not in LOG_LEVELS:
            raise ValueError(f"must be one of {', '.join(LOG_LEVELS)}")
        return value

    @model_validator(mode="after")
    def _unique_receivers(self):
        seen: dict[tuple[str, Any], int] = {}
        for slot, receiver in enumerate(self.receivers):
            key, value = receiver.identifier
            if (key, value) in seen:
                raise ValueError(f"receivers[{slot}]: {key}={value} duplicates receivers[{seen[(key, value)]}]")
            seen[(key, value)] = slot
        return self


def parse(text: str) -> dict[str, Any]:
    return load_mapping(text)


def dump(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, default_flow_style=False, sort_keys=False)


def validate(data: dict[str, Any]) -> list[str]:
    try:
        LotekfskConfig.model_validate(data)
    except ValidationError as e:
        return [f"{'.'.join(str(p) for p in error['loc']) or FILE_NAME}: {error['msg']}" for error in e.errors()]
    return []
