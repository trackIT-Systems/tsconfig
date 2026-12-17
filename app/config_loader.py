"""Configuration loader for tsOS main configuration."""

import ipaddress
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from app.logging_config import get_logger

logger = get_logger(__name__)

# Files copied forward into a new versioned config-group directory (server
# mode) when any one of them is edited - a deliberate subset of
# app.configs.registry.CONFIG_TYPES's basenames, not all of them (e.g.
# cmdline.txt/wireguard.conf/geolocation are excluded). Single source of
# truth for app.routers.base.BaseConfigRouter and app.routers.authorized_keys
# - keeping one list means a type missing from it can't silently be dropped
# from a config group whenever some other type in the group is saved.
VERSIONED_CONFIG_FILES: list[str] = [
    "radiotracking.ini",
    "schedule.yml",
    "soundscapepipe.yml",
    "authorized_keys",
    "userconf.txt",
    "hotspot.nmconnection",
    "tslocation.yml",
    "lotekfsk.yml",
]

# One path segment of a server-mode config group key: a project id or a group id
# (ecohub ids are [0-9a-z]+; default groups use underscores, e.g. default_audio).
CONFIG_GROUP_SEGMENT_PATTERN = r"^[0-9A-Za-z_-]+$"
_CONFIG_GROUP_SEGMENT = re.compile(CONFIG_GROUP_SEGMENT_PATTERN)


# The tsconfig.yml shipped with the code. Devices read a copy made when the
# image was built, which a code update does not touch.
SHIPPED_MAIN_CONFIG = Path(__file__).resolve().parent.parent / "configs" / "tsconfig.yml"


def _default_main_config_path() -> Path:
    env_path = os.environ.get("TSCONFIG_CONFIG_FILE", "").strip()
    if env_path:
        return Path(env_path)
    return Path("configs/tsconfig.yml")


class ConfigLoader:
    """Load and manage the main tsconfig.yml configuration."""

    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or _default_main_config_path()
        self._config_cache: dict[str, Any] | None = None
        self._deploy_hosts_cache: frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address] | None = None

    def load_config(self) -> dict[str, Any]:
        """Load the main configuration file.

        In tracker mode this file (/etc/tsconfig/tsconfig.yml) is installed
        by the image build and is root-owned, so there's no
        seed-it-if-missing fallback here anymore - this process (running
        as pi) couldn't write it there even if it wanted to. A missing file just means an empty config, same as any other
        read error below.
        """
        if self._config_cache is None:
            try:
                if self.config_path.exists():
                    with open(self.config_path, "r") as f:
                        self._config_cache = yaml.safe_load(f) or {}
                else:
                    self._config_cache = {}
            except (OSError, yaml.YAMLError, UnicodeDecodeError):
                self._config_cache = {}
        return self._config_cache

    def get_config_dir(self) -> Path:
        """Get the configured directory for radiotracking.ini and schedule.yml files."""
        config = self.load_config()
        file_locations = config.get("file_locations", {})
        config_dir = file_locations.get("config_dir", "/boot/firmware")
        return Path(config_dir)

    def get_services_config(self) -> dict[str, Any]:
        """Get the services configuration section."""
        config = self.load_config()
        return config.get("services", [])

    def get_status_refresh_interval(self) -> int:
        """Get the configured system status refresh interval in seconds."""
        config = self.load_config()
        system_config = config.get("system", {})
        return system_config.get("status_refresh_interval", 30)

    def get_power_recent_s(self) -> int:
        """Get how recent a charge controller's data must be to show it on the status page, in seconds."""
        config = self.load_config()
        system_config = config.get("system", {})
        return system_config.get("power_recent_s", 300)

    def get_mapbox_token(self) -> str | None:
        """Get the Mapbox access token for the status page map, if configured.

        A tsconfig.yml without a `map` section (a device's copy from before
        the token moved there) uses the token shipped with the code, so the
        map keeps its satellite view after an update. An empty token turns
        Mapbox off.
        """
        config = self.load_config()
        if "map" not in config and self.config_path.resolve() != SHIPPED_MAIN_CONFIG:
            config = ConfigLoader(SHIPPED_MAIN_CONFIG).load_config()
        return (config.get("map") or {}).get("mapbox_token") or None

    def get_deploy_hosts(self) -> frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        """Addresses that may deploy a config bundle without login (tracker mode).

        From `deploy.hosts` in tsconfig.yml. Like the Mapbox token, a device
        config without a `deploy` section (a copy from before it existed) uses
        the shipped one, so a code update brings the default along. `hosts: []`
        turns it off. Entries that are not an IP address are skipped.
        """
        if self._deploy_hosts_cache is None:
            config = self.load_config()
            if "deploy" not in config and self.config_path.resolve() != SHIPPED_MAIN_CONFIG:
                config = ConfigLoader(SHIPPED_MAIN_CONFIG).load_config()
            hosts = (config.get("deploy") or {}).get("hosts") or []
            if not isinstance(hosts, list):
                hosts = [hosts]
            parsed = set()
            for host in hosts:
                try:
                    parsed.add(ipaddress.ip_address(str(host).strip()))
                except ValueError:
                    logger.warning("Ignoring deploy host %r in %s: not an IP address", host, self.config_path)
            self._deploy_hosts_cache = frozenset(parsed)
        return self._deploy_hosts_cache

    def is_feature_enabled(self, feature: str) -> bool:
        """Check if a feature flag is enabled in tsconfig.yml."""
        config = self.load_config()
        return config.get("features", {}).get(feature, False)

    def reload_config(self):
        """Force reload of the configuration."""
        self._config_cache = None
        self._deploy_hosts_cache = None

    def is_server_mode(self) -> bool:
        """Check if server mode is enabled via environment variable.

        By default, runs in tracker mode (for sensor stations).
        Set TSCONFIG_SERVER_MODE=true to enable server mode (for remote configuration).
        """
        return os.environ.get("TSCONFIG_SERVER_MODE", "").lower() in ("true", "1", "yes")

    def get_config_root(self) -> Path | None:
        """Get the config root directory for server mode.

        Returns None in tracker mode (default).
        """
        if not self.is_server_mode():
            return None

        config_root = os.environ.get("TSCONFIG_CONFIG_ROOT")
        if config_root:
            return Path(config_root)
        return None

    def resolve_config_group_root(self, config_group: str) -> Path | None:
        """Resolve a server-mode config group key ("{project}/{group}") to its group directory.

        Returns None in tracker mode (default), without a config root, or if the key is not
        exactly two plain path segments.
        """
        if not self.is_server_mode():
            return None

        config_root = self.get_config_root()
        if not config_root:
            return None

        parts = config_group.split("/")
        if len(parts) != 2 or not all(_CONFIG_GROUP_SEGMENT.fullmatch(part) for part in parts):
            return None

        return config_root / parts[0] / parts[1]

    def list_config_groups(self, project: str | None = None) -> list[str]:
        """List available config groups in server mode as "{project}/{group}" keys.

        Returns empty list in tracker mode (default).
        Config groups live in {config_root}/{project}/{group}/ and must have a 'latest'
        subdirectory with config files. If project is given, only that project's groups are listed.
        """
        if not self.is_server_mode():
            return []

        config_root = self.get_config_root()
        if not config_root or not config_root.exists():
            return []

        # Return only directories that contain a 'latest' subdirectory with config files
        config_groups = []
        for project_dir in config_root.iterdir():
            if not project_dir.is_dir() or (project is not None and project_dir.name != project):
                continue
            for item in project_dir.iterdir():
                key = f"{project_dir.name}/{item.name}"
                latest_dir = self.get_config_group_dir(key) if item.is_dir() else None
                if latest_dir:
                    # Check if latest directory contains any config files
                    has_config = (
                        (latest_dir / "radiotracking.ini").exists()
                        or (latest_dir / "schedule.yml").exists()
                        or (latest_dir / "soundscapepipe.yml").exists()
                        or (latest_dir / "lotekfsk.yml").exists()
                    )
                    if has_config:
                        config_groups.append(key)

        return sorted(config_groups)

    def get_config_group_dir(self, config_group: str) -> Path | None:
        """Get the config directory for a specific config group ("{project}/{group}").

        Returns the 'latest' subdirectory within the config group.
        Returns None in tracker mode (default).
        """
        group_root = self.resolve_config_group_root(config_group)
        if not group_root:
            return None

        group_dir = group_root / "latest"
        if group_dir.exists() and group_dir.is_dir():
            return group_dir

        return None

    def create_versioned_config_dir(self, config_group: str) -> Path:
        """Create a new timestamped config directory and update the 'latest' symlink.

        Args:
            config_group: The config group key ("{project}/{group}")

        Returns:
            Path to the newly created versioned directory

        Raises:
            ValueError: If not in server mode, config_root is not set or the config group key is invalid
            OSError: If directory creation or symlink update fails
        """
        if not self.is_server_mode():
            raise ValueError("Versioned config directories are only available in server mode")

        config_root = self.get_config_root()
        if not config_root:
            raise ValueError("TSCONFIG_CONFIG_ROOT environment variable is not set")

        group_root = self.resolve_config_group_root(config_group)
        if not group_root:
            raise ValueError(f"Invalid config group '{config_group}', expected '<project>/<group>'")

        # Create the group directory if it doesn't exist
        group_root.mkdir(parents=True, exist_ok=True)

        # Create timestamped directory (format: YYYYMMDD_HHMMSS)
        timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
        versioned_dir = group_root / timestamp
        versioned_dir.mkdir(parents=True, exist_ok=True)

        # Update the 'latest' symlink
        latest_symlink = group_root / "latest"

        # Remove existing symlink if it exists
        if latest_symlink.exists() or latest_symlink.is_symlink():
            latest_symlink.unlink()

        # Create new symlink pointing to the timestamped directory
        # Use relative path for the symlink target
        latest_symlink.symlink_to(timestamp, target_is_directory=True)

        return versioned_dir


# Global instance
config_loader = ConfigLoader()
