"""The version and commit of every service of the image, from /usr/lib/tsos/versions.json.

The tsOS image writes the manifest when it is built, one entry per service
below /usr/local/src. Servers write each station's configs for these versions
(tsconfig#31). Images without a manifest don't have the collector.
"""

from app.system import versions
from app.system.versions import manifest_services, read_manifest
from app.telemetry.collectors.base import Collector, Reading, Unavailable


class ServicesCollector(Collector):
    name = "services"
    columns = ("service", "version", "commit")

    def check(self) -> None:
        if read_manifest() is None:
            raise Unavailable(f"{versions.MANIFEST} does not exist")

    def read(self) -> list[Reading]:
        manifest = read_manifest() or {}
        return [
            {"service": name, "version": info["version"] or None, "commit": info["commit"] or None}
            for name, info in sorted(manifest_services(manifest).items())
        ]
