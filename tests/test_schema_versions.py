"""tsconfig on the schema package: station versions, the services collector, bundles and saves (tsconfig#31)."""

import json

import pytest

from app.configs import registry
from app.configs.radiotracking import RadioTrackingConfig
from app.configs.soundscapepipe import SoundscapepipeConfig
from app.routers import configs, radiotracking
from app.system import versions
from app.telemetry.collectors.base import Unavailable
from app.telemetry.collectors.services import ServicesCollector
from app.telemetry.settings import CollectorsSettings

MANIFEST = {
    "base": {"version": "2027.0.20", "commit": "abc"},
    "variant": {"id": "vhf", "version": "2027.0.20", "commit": "def"},
    "services": {
        "tsconfig": {"version": "2027.0.1", "commit": "1111111"},
        "pyradiotracking": {"version": "0.5.1", "commit": "74fa71c"},
        "tsschedule": {"version": "v0.7.1", "commit": "c06a049"},
    },
}


@pytest.fixture
def station(monkeypatch, tmp_path):
    """A station whose image has a manifest; returns its path."""
    path = tmp_path / "versions.json"
    path.write_text(json.dumps(MANIFEST))
    monkeypatch.setattr(versions, "MANIFEST", path)
    monkeypatch.delenv("TSCONFIG_SERVER_MODE", raising=False)
    versions.station_versions.cache_clear()
    yield path
    versions.station_versions.cache_clear()


def test_station_versions_from_the_manifest(station):
    assert {k: str(v) for k, v in versions.station_versions().items()} == {
        "tsconfig": "2027.0.1",
        "pyradiotracking": "0.5.1",
        "tsschedule": "v0.7.1",
    }


def test_station_versions_from_os_release_without_manifest(station, monkeypatch):
    station.unlink()
    monkeypatch.setattr(versions, "_os_release", lambda: {"VARIANT_ID": "vhf", "VERSION_ID": "2026.12.5"})
    assert str(versions.station_versions()["pyradiotracking"]) == "0.4.2"


def test_no_station_versions_in_server_mode(station, monkeypatch):
    monkeypatch.setenv("TSCONFIG_SERVER_MODE", "true")
    assert versions.station_versions() == {}


def test_services_collector(station):
    collector = ServicesCollector(CollectorsSettings().services)
    collector.check()
    readings = collector.read()
    assert readings[0] == {"service": "pyradiotracking", "version": "0.5.1", "commit": "74fa71c"}
    assert [r["service"] for r in readings] == ["pyradiotracking", "tsconfig", "tsschedule"]


def test_services_collector_unavailable_without_manifest(station):
    station.unlink()
    with pytest.raises(Unavailable):
        ServicesCollector(CollectorsSettings().services).check()


def test_radiotracking_is_saved_for_the_station(station, tmp_path):
    config = RadioTrackingConfig(tmp_path)
    config.save({"rtl-sdr": {"gain": 1.0, "levels_interval_s": 300, "fullscale_dbm": [-10.0]}})
    saved = config.load()
    # 0.5.1 has fullscale_dbm, but not levels_interval_s (0.5.2)
    assert saved == {"rtl-sdr": {"gain": 1.0, "fullscale_dbm": [-10.0]}}


def test_radiotracking_is_read_in_the_newest_schema(tmp_path):
    (tmp_path / "radiotracking.ini").write_text(
        "[optional arguments]\nschedule = []\n\n[rtl-sdr]\nstatus_interval = 60\n\n[dashboard]\ndashboard = False\n"
    )
    assert RadioTrackingConfig(tmp_path).load() == {"optional arguments": {}, "rtl-sdr": {"levels_interval_s": 60}}


def test_radiotracking_page_keeps_the_keys_it_does_not_edit():
    current = {"rtl-sdr": {"gain": 1.0, "fullscale_dbm": [-10.0]}, "analysis": {"shadow_bins": 4}}
    merged = radiotracking.keep_unmodeled_keys({"rtl-sdr": {"gain": 2.0}, "analysis": {}}, current)
    assert merged == {"rtl-sdr": {"fullscale_dbm": [-10.0], "gain": 2.0}, "analysis": {"shadow_bins": 4}}


def test_soundscapepipe_model_paths_are_read_below_the_models_folder(tmp_path):
    (tmp_path / "soundscapepipe.yml").write_text(
        "stream_port: 5001\ndetectors:\n  yolobat:\n    model_path: /home/pi/yolobat/models/yolobat11_2026.3.1/model.xml\n"
    )
    assert SoundscapepipeConfig(tmp_path).load()["detectors"]["yolobat"]["model_path"] == "yolobat11_2026.3.1/model.xml"


def test_a_bundle_may_carry_userconf_and_lotekfsk():
    assert configs.parse_config_file("userconf.txt", "pi:$6$abc$def\n") == {"content": "pi:$6$abc$def\n"}
    assert configs.parse_config_file("lotekfsk.yml", "receivers:\n  - index: 0\n") == {"receivers": [{"index": 0}]}
    assert registry.RECOGNIZED_CONFIG_FILES["lotekfsk.yml"] == "lotekfsk"


def test_lotekfsk_is_a_versioned_config_file():
    from app.config_loader import VERSIONED_CONFIG_FILES

    assert "lotekfsk.yml" in VERSIONED_CONFIG_FILES
    instance = registry.get_privileged_config_instance("lotekfsk")
    assert instance.validate({"receivers": [{"index": 0}], "foo": 1}) == ["foo: Extra inputs are not permitted"]


def test_the_station_report_names_the_release_and_every_service(station, monkeypatch):
    monkeypatch.setattr(versions, "_os_release", lambda: {"VARIANT_ID": "vhf", "VERSION_ID": "2027.0.20"})
    report = versions.station_report()
    assert report["tsos"] == {"variant": "vhf", "version": "2027.0.20"}
    assert report["services"]["pyradiotracking"] == {"version": "0.5.1", "commit": "74fa71c"}


def test_the_station_report_without_manifest_has_only_the_release(station, monkeypatch):
    station.unlink()
    monkeypatch.setattr(versions, "_os_release", lambda: {"VARIANT_ID": "audio", "VERSION_ID": "2026.12.5"})
    assert versions.station_report() == {"tsos": {"variant": "audio", "version": "2026.12.5"}, "services": {}}


@pytest.mark.asyncio
async def test_the_config_listing_says_what_the_station_runs(station, monkeypatch):
    monkeypatch.setattr(versions, "_os_release", lambda: {"VARIANT_ID": "vhf", "VERSION_ID": "2027.0.20"})
    monkeypatch.setattr(configs, "supported_config_files", _no_files)
    body = json.loads((await configs.list_configs()).body)
    assert body["station"]["tsos"]["version"] == "2027.0.20"
    assert set(body["station"]["services"]) == {"pyradiotracking", "tsconfig", "tsschedule"}


async def _no_files():
    return {}
