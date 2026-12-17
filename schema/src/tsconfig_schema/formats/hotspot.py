"""hotspot.nmconnection: the NetworkManager keyfile of the station's WiFi access point.

The data is {"content": text}. The `[connection]` section and the `[wifi]` ssid
always come from the station's own file (merge_with_existing). The psk never
leaves the station (mask_psk).
"""

from __future__ import annotations

import re
from typing import Any

FILE_NAME = "hotspot.nmconnection"
CONNECTION_NAME = "hotspot"

MAX_CONTENT_BYTES = 8192

_SECTION_RE = re.compile(r"^\[([A-Za-z0-9_.:-]+)\]\s*$")
_KEY_RE = re.compile(r"^([A-Za-z0-9_.:-]+)\s*=(.*)$")

Section = tuple[str, list[str]]  # (name, raw lines including the "[name]" header)


def _parse_sections(content: str) -> tuple[list[Section], list[str]]:
    """Split keyfile text into sections, preserving lines verbatim.

    Returns (sections, errors). Only a strict, simple subset is accepted:
    comments and blank lines, `[section]` headers, `key=value` lines.
    """
    errors: list[str] = []
    sections: list[Section] = []
    for number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";")):
            if sections:
                sections[-1][1].append(line)
            continue
        header = _SECTION_RE.match(stripped)
        if header:
            sections.append((header.group(1), [stripped]))
            continue
        if _KEY_RE.match(stripped) and sections:
            sections[-1][1].append(line)
            continue
        if not sections:
            errors.append(f"line {number}: expected a [section] header before any settings")
        else:
            errors.append(f"line {number}: not a 'key=value' line or comment")
    return sections, errors


def _key_of(line: str) -> str | None:
    match = _KEY_RE.match(line.strip())
    return match.group(1) if match else None


def _get(section_lines: list[str], key: str) -> str | None:
    for line in section_lines[1:]:
        match = _KEY_RE.match(line.strip())
        if match and match.group(1) == key:
            return match.group(2).strip()
    return None


def _render(sections: list[Section]) -> str:
    out: list[str] = []
    for _, lines in sections:
        # Exactly one blank line between sections, none trailing inside one.
        body = list(lines)
        while body and not body[-1].strip():
            body.pop()
        out.extend(body)
        out.append("")
    return "\n".join(out)


def merge_with_existing(supplied: str, existing: str) -> str:
    """Return `supplied` with the `[connection]` section and the `[wifi]` ssid
    replaced by the ones from `existing`. Raises ValueError if either input is
    not a usable keyfile."""
    new_sections, errors = _parse_sections(supplied)
    if errors:
        raise ValueError("; ".join(errors))
    old_sections, errors = _parse_sections(existing)
    if errors:
        raise ValueError("existing hotspot profile is unreadable: " + "; ".join(errors))

    old_connection = next((s for s in old_sections if s[0] == "connection"), None)
    old_wifi = next((s for s in old_sections if s[0] == "wifi"), None)
    if old_connection is None or old_wifi is None:
        raise ValueError("existing hotspot profile has no [connection]/[wifi] section")
    old_ssid = _get(old_wifi[1], "ssid")
    if not old_ssid:
        raise ValueError("existing hotspot profile has no ssid")

    merged: list[Section] = [("connection", list(old_connection[1]))]
    wifi_seen = False
    for name, lines in new_sections:
        if name == "connection":
            continue  # operator-supplied [connection] is ignored
        if name == "wifi":
            wifi_seen = True
            # The bundle's ssid is dropped; the on-disk (hostname-derived) one goes first.
            lines = [lines[0], f"ssid={old_ssid}"] + [l for l in lines[1:] if _key_of(l) != "ssid"]
        merged.append((name, lines))
    if not wifi_seen:
        merged.append(("wifi", ["[wifi]", f"ssid={old_ssid}"]))
    return _render(merged)


def normalise(text: str) -> str:
    """Canonical rendering of a keyfile, to compare profiles by content rather
    than by incidental whitespace."""
    sections, _ = _parse_sections(text)
    return _render(sections)


def mask_psk(content: str) -> str:
    """`content` with the value of every `psk=` line replaced by `<hidden>`."""
    return re.sub(r"(?m)^(psk\s*=).*$", r"\1<hidden>", content)


def validate(config: dict[str, Any]) -> list[str]:
    content = config.get("content")
    if not isinstance(content, str):
        return ["Configuration must contain a 'content' string"]
    if not content.strip():
        return ["Configuration file is empty"]
    if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        return [f"hotspot.nmconnection must be at most {MAX_CONTENT_BYTES} bytes"]
    if any(ord(c) < 32 and c not in "\n\r\t" for c in content):
        return ["hotspot.nmconnection contains control characters"]

    sections, errors = _parse_sections(content)
    if errors:
        return errors

    errors = []
    wifi = next((s for s in sections if s[0] == "wifi"), None)
    if wifi is None:
        errors.append("Missing [wifi] section")
    elif _get(wifi[1], "mode") != "ap":
        errors.append("[wifi] mode must be 'ap' - this profile is the device's access point")
    security = next((s for s in sections if s[0] == "wifi-security"), None)
    if security is not None:
        key_mgmt = _get(security[1], "key-mgmt")
        psk = _get(security[1], "psk")
        if key_mgmt in ("wpa-psk", "sae") and not (psk and 8 <= len(psk) <= 63):
            errors.append("[wifi-security] psk must be 8-63 characters")
    return errors


def parse(text: str) -> dict[str, Any]:
    return {"content": text}


def dump(data: dict[str, Any]) -> str:
    return data.get("content", "")
