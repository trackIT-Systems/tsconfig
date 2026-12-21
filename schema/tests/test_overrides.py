import pytest
from tsconfig_schema import SPECIES_LIST, apply_overrides, check_override, for_versions, overridable, versions

GROUP = {
    "stream_port": 5001,
    "detectors": {"yolobat": {"model_path": "yolobat11_2026.3.1/model.xml", "species_list": ["Ppip"]}},
}
AUDIO_NEW = versions({"soundscapepipe": "2027.0.2", "yolobat": "2027.0.3", "tsconfig": "2027.0.2"})
AUDIO_OLD = versions({"soundscapepipe": "2026.10.3", "yolobat": "2027.0.3", "tsconfig": "2027.0.1"})
YOLOBAT_OLD = versions({"soundscapepipe": "2027.0.2", "yolobat": "2027.0.2", "tsconfig": "2027.0.2"})


def test_species_list_is_overridable():
    assert [o.path for o in overridable("soundscapepipe.yml")] == [SPECIES_LIST]
    assert overridable("radiotracking.ini") == ()
    assert overridable("unknown.txt") == ()


def test_override_replaces_the_list_as_a_whole():
    out, skipped = apply_overrides("soundscapepipe.yml", GROUP, {SPECIES_LIST: ["Nnoc", "Ppyg"]})
    assert out["detectors"]["yolobat"]["species_list"] == ["Nnoc", "Ppyg"]
    assert skipped == []
    assert GROUP["detectors"]["yolobat"]["species_list"] == ["Ppip"]  # the input is left alone


def test_none_removes_the_key():
    out, _ = apply_overrides("soundscapepipe.yml", GROUP, {SPECIES_LIST: None})
    assert "species_list" not in out["detectors"]["yolobat"]
    assert out["detectors"]["yolobat"]["model_path"] == "yolobat11_2026.3.1/model.xml"


def test_codes_are_written_as_given():
    # the device hashes the codes as written; the override must not sort or resolve them
    out, _ = apply_overrides("soundscapepipe.yml", GROUP, {SPECIES_LIST: ["Ppyg", "Nnoc"]})
    assert out["detectors"]["yolobat"]["species_list"] == ["Ppyg", "Nnoc"]


def test_no_yolobat_detector_skips_the_override():
    group = {"stream_port": 5001, "detectors": {"birdedge": {}}}
    out, skipped = apply_overrides("soundscapepipe.yml", group, {SPECIES_LIST: ["Ppip"]})
    assert out == group
    assert skipped == [SPECIES_LIST]


def test_unknown_path_and_wrong_type_are_refused():
    with pytest.raises(KeyError):
        apply_overrides("soundscapepipe.yml", GROUP, {("stream_port",): 1})
    with pytest.raises(KeyError):
        check_override("radiotracking.ini", SPECIES_LIST, [])
    with pytest.raises(ValueError):
        check_override("soundscapepipe.yml", SPECIES_LIST, "Ppip")
    with pytest.raises(ValueError):
        check_override("soundscapepipe.yml", SPECIES_LIST, ["Ppip", 3])


@pytest.mark.parametrize(
    ("station", "kept"),
    [
        (AUDIO_NEW, True),
        (AUDIO_OLD, False),
        (versions({"soundscapepipe": "2027.0.1", "yolobat": "2027.0.3", "tsconfig": "2027.0.2"}), False),
        (YOLOBAT_OLD, False),
        (versions({}), True),
    ],
)
def test_species_list_needs_soundscapepipe_and_yolobat(station, kept):
    data, _ = apply_overrides("soundscapepipe.yml", GROUP, {SPECIES_LIST: ["Nnoc"]})
    out, warnings = for_versions("soundscapepipe.yml", data, station)
    assert ("species_list" in out["detectors"]["yolobat"]) is kept
    assert bool(warnings) is not kept
