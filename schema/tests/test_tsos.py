from tsconfig_schema import MINIMUM, below_minimum, resolve, tsos_below_minimum
from tsconfig_schema.tsos import MIN_TSOS, releases


def test_final_2026_audio():
    resolved = resolve("audio", "2026.12.5")
    assert {k: str(v) for k, v in resolved.items()} == {
        "pybirdedge": "2026.5.1",
        "soundscapepipe": "2026.10.3",
        "tsconfig": "2026.7.5",
        "tsschedule": "v0.3.1",
        "yolobat": "2026.10.1",
    }
    assert below_minimum(resolved) == []


def test_variant_from_os_release_is_case_insensitive():
    assert resolve("VHF", "2026.9.1")["pyradiotracking"] == MINIMUM["pyradiotracking"]


def test_old_audio_is_listed_but_below_the_service_minimum():
    resolved = resolve("audio", "2026.9.1")
    assert below_minimum(resolved) == ["soundscapepipe 2026.6.1 < 2026.10.3"]


def test_unknown_releases():
    assert resolve("audio", "2027.0.99") is None
    assert resolve("audio", "2027.0.19-2-gabc1234") is None
    assert resolve(None, "2026.12.5") is None
    assert resolve("base", "2026.12.5") is None


def test_older_than_the_table():
    assert tsos_below_minimum("vhf", "2026.5.1")
    assert not tsos_below_minimum("vhf", "2026.9.1")
    assert not tsos_below_minimum("audio", "garbage")


def test_every_variant_starts_at_its_minimum():
    for variant, minimum in MIN_TSOS.items():
        assert releases(variant)[0] == minimum


def test_every_row_has_tsconfig_and_tsschedule():
    for variant in MIN_TSOS:
        for release in releases(variant):
            assert {"tsconfig", "tsschedule"} <= set(resolve(variant, str(release)))
