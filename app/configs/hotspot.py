"""hotspot.nmconnection configuration (the device's WiFi access point profile).

The bundle (config zip) may carry a NetworkManager keyfile for the `hotspot`
connection, which is how a server sets the hotspot password (and optionally
other hotspot properties such as band/channel or the IPv4 shared settings).

Two parts of the file are never taken from the bundle - the on-disk version
wins:

- the whole `[connection]` section (connection id, UUID, interface name,
  autoconnect policy, ...), so a bundle cannot turn the hotspot profile into
  something else, and
- `ssid` in `[wifi]`, which etc/hostname.sh derives from the device's hostname
  at every boot.

The file lives in a root-owned (0600) directory, so `pi` can neither read nor
stat it; everything that touches it runs as root through the privileged
`write-config` op. This is also why `load()` returns nothing for `pi`: the
password never leaves the device through tsconfig's API.

Applying a changed profile reloads it into NetworkManager and re-activates
the hotspot if it is up (which drops connected clients). If NetworkManager
rejects the new file, the previous one is restored, because the hotspot is the
device's recovery path.
"""

import os
import subprocess
from pathlib import Path
from typing import Any

from tsconfig_schema.formats.hotspot import (  # noqa: F401 - the keyfile helpers, part of the API
    MAX_CONTENT_BYTES,
    Section,
    _get,
    _key_of,
    _parse_sections,
    _render,
    mask_psk,
    merge_with_existing,
    normalise,
    validate,
)

from app.configs import BaseConfig

NM_CONNECTION_DIR = Path("/etc/NetworkManager/system-connections")
CONNECTION_NAME = "hotspot"
FILE_NAME = "hotspot.nmconnection"

# nmcli exit status when the NetworkManager daemon is not running (e.g. while
# the image is being built in a chroot): nothing to reload, not an error.
_NMCLI_NOT_RUNNING = 8
_NMCLI_TIMEOUT = 20.0


class HotspotConfig(BaseConfig):
    """The hotspot's NetworkManager keyfile, as text (`content`)."""

    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir or NM_CONNECTION_DIR)

    @property
    def config_file(self) -> Path:
        return self.config_dir / FILE_NAME

    def load(self) -> dict[str, Any]:
        """Never exposes the profile: it holds the access point password and
        sits in a root-only directory. Returns an empty config when unreadable."""
        try:
            content = self.config_file.read_text()
        except OSError:
            return {"content": ""}
        return {"content": mask_psk(content)}

    def validate(self, config: dict[str, Any]) -> list[str]:
        return validate(config)

    def save(self, config: dict[str, Any]) -> dict[str, Any]:
        """Merge with the on-disk profile and apply it (runs as root).

        Returns {"changed": bool, "applied": bool}. `applied` is False when
        NetworkManager was not running (nothing to reload).
        """
        path = self.config_file
        try:
            existing = path.read_text()
        except OSError as e:
            raise RuntimeError(f"cannot read the existing hotspot profile ({path}): {e}") from e

        try:
            merged = merge_with_existing(config["content"], existing)
        except ValueError as e:
            raise RuntimeError(f"invalid hotspot profile: {e}") from e

        if merged == normalise(existing):
            return {"changed": False, "applied": False}

        self._write_atomically(path, merged)
        try:
            applied = self._reload_into_networkmanager(path)
        except Exception:
            self._write_atomically(path, existing)
            self._reload_into_networkmanager(path, ignore_errors=True)
            raise
        return {"changed": True, "applied": applied}

    @staticmethod
    def _write_atomically(path: Path, content: str) -> None:
        # NetworkManager ignores dot-files, so the half-written temp file is
        # never picked up as a profile.
        tmp = path.with_name(f".{path.name}.new")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()

    @staticmethod
    def _nmcli(args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(["nmcli"] + args, capture_output=True, text=True, timeout=_NMCLI_TIMEOUT, check=False)

    def _reload_into_networkmanager(self, path: Path, ignore_errors: bool = False) -> bool:
        """Load the profile into NetworkManager and re-activate the hotspot if
        it is up. Returns False if NetworkManager is not running."""
        try:
            loaded = self._nmcli(["connection", "load", str(path)])
        except FileNotFoundError:
            return False  # no nmcli at all (e.g. chroot during image build)
        except subprocess.TimeoutExpired as e:
            if ignore_errors:
                return False
            raise RuntimeError("nmcli timed out loading the hotspot profile") from e
        if loaded.returncode == _NMCLI_NOT_RUNNING:
            return False
        if loaded.returncode != 0:
            if ignore_errors:
                return False
            raise RuntimeError(
                f"NetworkManager rejected the hotspot profile: {loaded.stderr.strip() or loaded.stdout.strip()}"
            )

        try:
            active = self._nmcli(["-t", "-f", "NAME", "connection", "show", "--active"])
            if CONNECTION_NAME in active.stdout.splitlines():
                # --wait 0: do not block on (re)activation; this restarts the AP.
                self._nmcli(["--wait", "0", "connection", "up", CONNECTION_NAME])
        except (OSError, subprocess.TimeoutExpired):
            pass  # profile is loaded; the hotspot will pick it up on next activation
        return True
