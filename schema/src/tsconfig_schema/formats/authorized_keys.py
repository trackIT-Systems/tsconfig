"""authorized_keys of the operator account (OpenSSH format).

The data is {"keys": [key, ...]}, one entry per key line: `index`, `key_type`,
`key_data` (simple lines), `comment`, `full_line`, `is_complex` (a line with
options before the key type), and `source` (`server` for keys from a config
bundle).
"""

from __future__ import annotations

from typing import Any

FILE_NAME = "authorized_keys"

VALID_KEY_TYPES = (
    "ssh-rsa",
    "ssh-ed25519",
    "ssh-dss",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
    "sk-ecdsa-sha2-nistp256@openssh.com",
    "sk-ssh-ed25519@openssh.com",
)


def parse_key_line(line: str, index: int) -> dict[str, Any] | None:
    """One authorized_keys line as a key entry, or None for blank lines, comments and non-keys."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None

    # [options] <key-type> <base64-key> [comment]
    parts = line.split(None, 2)
    if len(parts) < 2:
        return None

    key_type = parts[0]
    key_data = parts[1]
    comment = parts[2] if len(parts) > 2 else ""

    if key_type not in VALID_KEY_TYPES:
        # Options before the key type: keep the full line
        for valid_type in VALID_KEY_TYPES:
            if valid_type in line:
                return {
                    "index": index,
                    "key_type": valid_type,
                    "full_line": line,
                    "comment": comment,
                    "is_complex": True,
                }
        return None

    return {
        "index": index,
        "key_type": key_type,
        "key_data": key_data,
        "comment": comment,
        "full_line": line,
        "is_complex": False,
    }


def parse_keys(text: str) -> list[dict[str, Any]]:
    """The key entries of an authorized_keys text."""
    keys = []
    for index, line in enumerate(text.strip().split("\n")):
        parsed = parse_key_line(line, index)
        if parsed:
            keys.append(parsed)
    return keys


def render(keys: list[dict[str, Any]]) -> str:
    """The file text of `keys`; empty when there are none."""
    lines = [key["full_line"] for key in keys]
    return "\n".join(lines) + "\n" if lines else ""


def parse(text: str) -> dict[str, Any]:
    """A config bundle's authorized_keys: every key is a server key."""
    return {"keys": [{**key, "source": "server"} for key in parse_keys(text)]}


def dump(data: dict[str, Any]) -> str:
    return render(data.get("keys", []))


def validate(config: dict[str, Any]) -> list[str]:
    """Errors of the `keys` list: each entry needs a `full_line` with a key type and key data."""
    if "keys" not in config:
        return ["Configuration must contain 'keys' field"]

    keys = config.get("keys", [])
    if not isinstance(keys, list):
        return ["'keys' must be a list"]

    errors = []
    for idx, key_info in enumerate(keys):
        if not isinstance(key_info, dict):
            errors.append(f"Key {idx}: must be a dictionary")
            continue
        if "full_line" not in key_info:
            errors.append(f"Key {idx}: missing 'full_line' field")
            continue

        full_line = key_info["full_line"].strip()
        if not full_line or full_line.startswith("#"):
            continue

        if not any(key_type in full_line for key_type in VALID_KEY_TYPES):
            errors.append(f"Key {idx}: invalid or missing key type. Must be one of: {', '.join(VALID_KEY_TYPES)}")

        if len(full_line.split()) < 2:
            errors.append(f"Key {idx}: invalid format. Expected at least key type and key data")

    return errors
