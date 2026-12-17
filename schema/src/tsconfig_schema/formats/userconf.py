"""userconf.txt: the operator's password as one `pi:<crypt hash>` line.

Applied by usr/lib/userconf-pi/userconf-service on the next boot. Only `pi:` is
accepted, deliberately not userconf's rename path (a different username), which
rewrites /etc/subuid and /etc/subgid without checks. The hash must look like an
`openssl passwd -6` SHA-512 crypt hash.
"""

from __future__ import annotations

import re
from typing import Any

FILE_NAME = "userconf.txt"
OPERATOR_USER = "pi"

USERCONF_LINE_PATTERN = re.compile(rf"^{re.escape(OPERATOR_USER)}:\$6\$[A-Za-z0-9./]{{1,16}}\$[A-Za-z0-9./]+$")


def validate(config: dict[str, Any]) -> list[str]:
    """Validate the userconf.txt content.

    Args:
        config: Dictionary with 'content' key

    Returns:
        List of validation error messages (empty if valid)
    """
    errors = []

    if "content" not in config:
        errors.append("Configuration must contain 'content' field")
        return errors

    content = config.get("content", "")

    if not content or not content.strip():
        errors.append("Configuration file is empty")
        return errors

    # Exactly one line (an optional single trailing newline is fine),
    # matching `pi:$6$<salt>$<hash>` - see USERCONF_LINE_PATTERN above.
    lines = content.splitlines()
    if len(lines) != 1:
        errors.append("userconf.txt must contain exactly one line")
        return errors

    if not USERCONF_LINE_PATTERN.match(lines[0]):
        errors.append(
            f"userconf.txt must be a single '{OPERATOR_USER}:$6$...' line (an openssl passwd -6 hash for {OPERATOR_USER}) - "
            "other usernames and hash formats are not accepted"
        )

    return errors


def parse(text: str) -> dict[str, Any]:
    return {"content": text}


def dump(data: dict[str, Any]) -> str:
    return data.get("content", "")
