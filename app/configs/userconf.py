"""userconf.txt configuration management (pi's password, applied by
usr/lib/userconf-pi/userconf-service - see docs/security.md)."""

from pathlib import Path
from typing import Any

from tsconfig_schema.formats import userconf as schema

from app.configs import BaseConfig

_USERCONF_LINE_PATTERN = schema.USERCONF_LINE_PATTERN


class UserconfConfig(BaseConfig):
    """pi's password, expressed as a userconf.txt line (`pi:<crypt-hash>`).

    In tracker mode this is written to /boot/firmware/userconf.txt, where
    userconfig.service picks it up (and deletes it) on next boot - the write
    itself never touches the pi account directly. In server mode it's just
    another file in a config group's versioned directory, to be deployed to
    a real device later.
    """

    def __init__(self, config_dir: Path | None = None):
        if config_dir is None:
            # Tracker mode: always /boot/firmware, root-owned - there is no
            # unprivileged variant of this file, unlike authorized_keys.
            super().__init__(Path("/boot/firmware"))
            self._is_tracker_mode = True
        else:
            super().__init__(config_dir)
            self._is_tracker_mode = False

    @property
    def config_file(self) -> Path:
        """Return the configuration file path."""
        if self._is_tracker_mode:
            return Path("/boot/firmware/userconf.txt")
        return self.config_dir / "userconf.txt"

    def load(self) -> dict[str, Any]:
        """Load the userconf.txt content from disk.

        Returns:
            Dictionary with 'content' key containing the file content. Empty
            in the common tracker-mode case where userconfig.service has
            already consumed and deleted the file.
        """
        if self.config_file.exists():
            try:
                with open(self.config_file, "r") as f:
                    return {"content": f.read()}
            except OSError:
                pass

        return {"content": ""}

    def save(self, config: dict[str, Any]) -> None:
        """Save the userconf.txt content to disk.

        Args:
            config: Dictionary with 'content' key containing the file content
        """
        content = config.get("content", "")

        with open(self.config_file, "w") as f:
            f.write(content)

    def validate(self, config: dict[str, Any]) -> list[str]:
        """Validate the userconf.txt content (tsconfig_schema)."""
        return schema.validate(config)
