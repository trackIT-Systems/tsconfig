from tsconfig_schema import files_for, for_versions, upgrade, validate, versions
from tsconfig_schema.convert import model_path_below_models

RT_2026 = versions({"pyradiotracking": "0.4.2", "tsconfig": "2026.7.5"})
RT_0_5_1 = versions({"pyradiotracking": "0.5.1", "tsconfig": "2026.11.1.post2"})
RT_0_5_2 = versions({"pyradiotracking": "0.5.2", "tsconfig": "2027.0.1"})


def test_radiotracking_upgrade():
    old = {
        "optional arguments": {"verbose": 0, "schedule": []},
        "rtl-sdr": {"gain": 1.0, "status_interval": 60},
        "publish": {"mqtt_verbose": 0, "path": "/data"},
        "dashboard": {"dashboard": False},
    }
    assert upgrade("radiotracking.ini", old) == {
        "optional arguments": {"verbose": 0},
        "rtl-sdr": {"gain": 1.0, "levels_interval_s": 60},
        "publish": {"path": "/data"},
    }
    assert "dashboard" in old  # the input is left alone


def test_radiotracking_for_versions():
    group = {
        "rtl-sdr": {"gain": 1.0, "levels_interval_s": 300, "fullscale_dbm": [-10.0]},
        "analysis": {"shadow_bins": 4},
    }

    out, warnings = for_versions("radiotracking.ini", group, RT_2026)
    assert out == {"rtl-sdr": {"gain": 1.0, "status_interval": 300}, "analysis": {}}
    assert len(warnings) == 2 and all("0.5.0 or newer" in w for w in warnings)

    out, warnings = for_versions("radiotracking.ini", group, RT_0_5_1)
    assert out["rtl-sdr"] == {"gain": 1.0, "fullscale_dbm": [-10.0]}
    assert warnings == [
        "radiotracking.ini: rtl-sdr.levels_interval_s left out, it needs pyradiotracking 0.5.2 or newer (station: 0.5.1)"
    ]

    out, warnings = for_versions("radiotracking.ini", group, RT_0_5_2)
    assert out == group and warnings == []


def test_unknown_service_version_filters_nothing():
    group = {"rtl-sdr": {"levels_interval_s": 300}}
    assert for_versions("radiotracking.ini", group, {}) == (group, [])


def test_model_paths_upgrade_and_down_for_2026():
    old = {
        "detectors": {
            "yolobat": {"model_path": "/home/pi/yolobat/models/yolobat11_2026.3.1/model.xml"},
            "birdedge": {
                "model_path": "/opt/pybirdedge/models/ger/MarBird_EFL0_GER.onnx",
                "call_model_path": "/home/pi/pybirdedge/birdedge/models/EFF_B0.onnx",
            },
        }
    }
    group = upgrade("soundscapepipe.yml", old)
    assert group["detectors"]["yolobat"]["model_path"] == "yolobat11_2026.3.1/model.xml"
    assert group["detectors"]["birdedge"] == {
        "model_path": "ger/MarBird_EFL0_GER.onnx",
        "call_model_path": "EFF_B0.onnx",
    }

    out, warnings = for_versions(
        "soundscapepipe.yml", group, versions({"tsconfig": "2026.7.5", "soundscapepipe": "2026.10.3"})
    )
    assert out["detectors"]["yolobat"]["model_path"] == "/home/pi/yolobat/models/yolobat11_2026.3.1/model.xml"
    assert out["detectors"]["birdedge"]["call_model_path"] == "/home/pi/pybirdedge/birdedge/models/EFF_B0.onnx"
    assert warnings == []

    out, _ = for_versions("soundscapepipe.yml", group, versions({"tsconfig": "2026.12.3"}))
    assert out == group


def test_model_folder_without_file_warns_on_2026():
    group = {"detectors": {"yolobat": {"model_path": "yolobat11_2026.3.1"}}}
    _, warnings = for_versions("soundscapepipe.yml", group, versions({"tsconfig": "2026.7.5"}))
    assert len(warnings) == 1 and "names no model file" in warnings[0]


def test_model_path_below_models_leaves_others():
    assert model_path_below_models("/data/model.onnx") == "/data/model.onnx"
    assert model_path_below_models("yolobat11_2026.3.1") == "yolobat11_2026.3.1"


def test_task_entries_keep_only_known_keys():
    group = {
        "detectors": {
            "schedule": {"tasks": [{"name": "a", "start": "00:00", "stop": "01:00", "sample_rate": 48000, "x": 1}]},
            "yolobat": {"tasks": [{"name": "b", "start": "s", "stop": "e", "sample_rate": 1}]},
        }
    }
    out, warnings = for_versions("soundscapepipe.yml", group, {})
    assert out["detectors"]["schedule"]["tasks"][0] == {
        "name": "a",
        "start": "00:00",
        "stop": "01:00",
        "sample_rate": 48000,
    }
    assert out["detectors"]["yolobat"]["tasks"][0] == {"name": "b", "start": "s", "stop": "e"}
    assert len(warnings) == 2


def test_strict_files_drop_unknown_keys():
    out, warnings = for_versions("lotekfsk.yml", {"receivers": [{"index": 0, "foo": 1}], "bar": 2}, {})
    assert out == {"receivers": [{"index": 0}]}
    assert sorted(warnings) == [
        "lotekfsk.yml: unknown key bar left out",
        "lotekfsk.yml: unknown key receivers[0].foo left out",
    ]
    out, warnings = for_versions("tslocation.yml", {"mode": "off", "x": 1}, {})
    assert out == {"mode": "off"} and warnings == ["tslocation.yml: unknown key x left out"]


def test_files_for_tsconfig_versions():
    assert set(files_for(versions({"tsconfig": "2026.7.5"}))) == {
        "radiotracking.ini",
        "soundscapepipe.yml",
        "schedule.yml",
        "authorized_keys",
    }
    assert "tslocation.yml" not in files_for(versions({"tsconfig": "2026.10.5"}))
    assert "userconf.txt" in files_for(versions({"tsconfig": "2026.10.5"}))
    assert "lotekfsk.yml" not in files_for(versions({"tsconfig": "2026.12.3"}))
    assert len(files_for(versions({"tsconfig": "2027.0.1"}))) == 8
    assert len(files_for({})) == 8


def test_validate_with_station():
    assert validate("tslocation.yml", {"mode": "off"}, versions({"tsconfig": "2027.0.1"})) == []
