from pathlib import Path

import pytest
from tsconfig_schema import FILES, dump, parse, validate
from tsconfig_schema.formats import authorized_keys, hotspot, radiotracking, userconf

DATA = Path(__file__).parent / "data"

HASH = "pi:$6$abcdefgh$" + "A" * 86
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample user@host"
HOTSPOT = "[connection]\nid=hotspot\n\n[wifi]\nmode=ap\nssid=x\n\n[wifi-security]\nkey-mgmt=wpa-psk\npsk=secret123\n"


@pytest.mark.parametrize(
    "name", ["radiotracking.ini", "schedule.yml", "soundscapepipe.yml", "lotekfsk.yml", "tslocation.yml"]
)
def test_examples_round_trip_and_validate(name):
    data = parse(name, (DATA / name).read_text())
    assert validate(name, data) == []
    assert parse(name, dump(name, data)) == data


@pytest.mark.parametrize(
    ("name", "text"),
    [("authorized_keys", KEY + "\n"), ("userconf.txt", HASH), ("hotspot.nmconnection", HOTSPOT)],
)
def test_text_files_round_trip_and_validate(name, text):
    data = parse(name, text)
    assert validate(name, data) == []
    assert dump(name, data) == text


def test_every_file_has_a_format():
    for name, spec in FILES.items():
        assert spec.format.FILE_NAME == name


def test_ini_empty_list_round_trips():
    assert radiotracking.convert_value("[]") == []
    assert radiotracking.parse(radiotracking.dump({"rtl-sdr": {"fullscale_dbm": []}})) == {
        "rtl-sdr": {"fullscale_dbm": []}
    }


def test_ini_device_list_stays_strings():
    assert radiotracking.convert_value("['0', '1']") == ["0", "1"]


def test_radiotracking_keeps_keys_the_page_does_not_edit():
    current = {"rtl-sdr": {"gain": 1.0, "fullscale_dbm": [-10.0]}, "extra": {"a": 1}}
    update = {"rtl-sdr": {"gain": 2.0}}
    assert radiotracking.keep_unmodeled_keys(update, current) == {
        "rtl-sdr": {"fullscale_dbm": [-10.0], "gain": 2.0},
        "extra": {"a": 1},
    }


def test_soundscapepipe_species_form():
    data = {"stream_port": 5001, "groups": {"bats": {"species": ["Mbec", "Mbec", ""]}}}
    assert validate("soundscapepipe.yml", data) == ["Group 'bats' species must be names (non-empty strings)"]
    data["groups"]["bats"]["species"] = ["Mbec", "Ppip", "Mbec"]
    assert validate("soundscapepipe.yml", data) == ["Group 'bats' lists species more than once: Mbec"]


def test_lotekfsk_is_strict():
    data = parse("lotekfsk.yml", (DATA / "lotekfsk.yml").read_text())
    data["receivers"][0]["gain"] = 3
    data["matching"]["window_s"] = "0.5"
    errors = validate("lotekfsk.yml", data)
    assert any("receivers.0.gain" in e for e in errors)
    assert any("matching.window_s" in e for e in errors)


def test_lotekfsk_receivers():
    assert validate("lotekfsk.yml", {"receivers": []})
    assert validate("lotekfsk.yml", {"receivers": [{"receiver_serial": 1, "index": 0}]})
    assert validate("lotekfsk.yml", {"receivers": [{"index": 0}, {"index": 0}]})
    assert validate("lotekfsk.yml", {"receivers": [{"index": 0}], "log_level": "INFO"}) == []


def test_tslocation_rejects_unknown_keys():
    assert validate("tslocation.yml", {"mode": "stationary", "foo": 1}) == ["foo: Extra inputs are not permitted"]
    assert parse("tslocation.yml", "") == {}


def test_authorized_keys_bundle_keys_are_server_keys():
    keys = parse("authorized_keys", f"# comment\n{KEY}\nnot a key\n")["keys"]
    assert [(k["key_type"], k["source"]) for k in keys] == [("ssh-ed25519", "server")]
    assert authorized_keys.render([]) == ""


def test_userconf_only_pi():
    assert validate("userconf.txt", {"content": HASH.replace("pi:", "root:")})
    assert userconf.OPERATOR_USER == "pi"


def test_hotspot_mask_and_merge():
    assert "secret123" not in hotspot.mask_psk(HOTSPOT)
    merged = hotspot.merge_with_existing("[wifi]\nmode=ap\nssid=other\n", HOTSPOT)
    assert "ssid=x" in merged and "ssid=other" not in merged and merged.startswith("[connection]")
