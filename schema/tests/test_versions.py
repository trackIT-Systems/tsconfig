import pytest
from tsconfig_schema import MINIMUM, Version, below_minimum, is_tsos_2026, parse_version, versions


@pytest.mark.parametrize(
    ("smaller", "larger"),
    [
        ("2026.10.2", "2026.10.3"),
        ("2026.11.1", "2026.11.1.post1"),
        ("2026.11.1.post4", "2026.11.2"),
        ("v0.3.1", "0.6.2"),
        ("0.4.2", "0.5.0"),
        ("2026.7.5", "2026.8.1"),
    ],
)
def test_order(smaller, larger):
    assert Version.parse(smaller) < Version.parse(larger)


def test_v_prefix_and_trailing_zeros_are_equal():
    assert Version.parse("v0.3.1") == Version.parse("0.3.1")
    assert Version.parse("1.2") == Version.parse("1.2.0")
    assert str(Version.parse("v0.3.1")) == "v0.3.1"


@pytest.mark.parametrize("text", ["", None, "2027.0.19-3-gabc1234", "abc1234", "2026.6.dev1"])
def test_not_a_release(text):
    assert parse_version(text) is None


def test_versions_leaves_out_what_is_not_a_release():
    assert versions({"tsconfig": "2026.12.3", "soundscapepipe": "9f3c2a1"}) == {"tsconfig": Version.parse("2026.12.3")}


def test_below_minimum():
    assert below_minimum(versions({"soundscapepipe": "2026.10.2", "tsconfig": "2026.7.5"})) == [
        "soundscapepipe 2026.10.2 < 2026.10.3"
    ]
    assert below_minimum({service: version for service, version in MINIMUM.items()}) == []


def test_tsos_generation_from_tsconfig():
    assert is_tsos_2026(versions({"tsconfig": "2026.7.5"}))
    assert not is_tsos_2026(versions({"tsconfig": "2026.11.1.post1"}))
    assert not is_tsos_2026({})
