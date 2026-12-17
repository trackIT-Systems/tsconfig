"""Settings of the location daemon (/boot/firmware/tslocation.yml).

Set by the server, like envsense.yml: the mode and the intervals that decide
when the GNSS receiver runs. A missing file or key takes the default. The
schema is tsconfig_schema's, which ecohub uses as well.
"""

from pathlib import Path
from typing import Any

import yaml
from tsconfig_schema.formats.tslocation import (  # noqa: F401 - the schema, for the daemon and the routers
    DURATIONS,
    Duration,
    LocationSettings,
)

DEFAULT_CONFIG = Path("/boot/firmware/tslocation.yml")


def load_settings(path: Path) -> LocationSettings:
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
    return LocationSettings.model_validate(data or {})
