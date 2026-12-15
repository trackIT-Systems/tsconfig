"""Saving the soundscapepipe settings keeps the keys the page doesn't edit (#24), and the
validation reports each error once (#25)."""

import asyncio

from app.configs.soundscapepipe import SoundscapepipeConfig
from app.routers import soundscapepipe

CURRENT = {
    "stream_port": 5001,
    "output_device_match": "Headphones",
    "confidence": 0.5,
    "pre_s": 2,
    "lat": 50.8,
    "lon": 8.8,
    "mqtt_host": "localhost",
    "groups": {
        "common bats": {"ratio": 1.0, "confidence": 0.7, "species": ["Ppip"]},
        "removed": {"ratio": 0.5, "confidence": 0.9, "species": ["Nnoc"]},
    },
}


def test_keys_the_page_does_not_edit_are_kept():
    update = {"stream_port": 5002, "groups": {"common bats": {"ratio": 0.5, "species": ["Ppip", "Pnat"]}}}

    merged = soundscapepipe.keep_unmodeled_keys(update, CURRENT)

    assert merged["stream_port"] == 5002
    assert (merged["confidence"], merged["pre_s"], merged["lat"], merged["lon"]) == (0.5, 2, 50.8, 8.8)
    assert merged["mqtt_host"] == "localhost"
    # per group: the page's keys win, its unmodeled confidence stays; a group the page dropped is gone
    assert merged["groups"] == {"common bats": {"ratio": 0.5, "confidence": 0.7, "species": ["Ppip", "Pnat"]}}


def test_a_modeled_key_the_page_leaves_out_is_removed():
    merged = soundscapepipe.keep_unmodeled_keys({"stream_port": 5001}, CURRENT)

    # groups are modeled too: the page always sends them ({} without any), so absent means none
    assert "output_device_match" not in merged
    assert "groups" not in merged


def test_without_a_current_config_the_update_is_saved_as_it_is():
    update = {"stream_port": 5001, "groups": {"g": {"species": ["Ppip"]}}}
    assert soundscapepipe.keep_unmodeled_keys(update, {}) == update


def test_put_saves_the_merged_config(monkeypatch):
    saved = {}

    async def update_config_helper(config_dict, config_group=None):
        saved.update(config_dict)
        return {"ok": True}

    monkeypatch.setattr(soundscapepipe, "_current_config", lambda config_group: CURRENT)
    monkeypatch.setattr(soundscapepipe.soundscapepipe_router, "update_config_helper", update_config_helper)
    update = soundscapepipe.SoundscapepipeConfigUpdate(stream_port=5001, output_device_match="none", length_s=2.5)

    asyncio.run(soundscapepipe.update_soundscapepipe(update, None))

    assert saved["confidence"] == 0.5
    assert saved["length_s"] == 2.5
    assert "output_device_match" not in saved


def test_floats_where_soundscapepipe_reads_floats():
    update = soundscapepipe.SoundscapepipeConfigUpdate(
        stream_port=5001, length_s=2.5, soundfile_limit=0.5, groups={"g": {"length_s": 1.5, "species": []}}
    )
    assert (update.length_s, update.soundfile_limit, update.groups["g"].length_s) == (2.5, 0.5, 1.5)


def test_each_error_is_reported_once(tmp_path):
    errors = SoundscapepipeConfig(tmp_path).validate({"input_length_s": 5, "channels": 3})
    assert errors.count("Input length must be between 0.1 and 1.0 seconds") == 1
    assert errors.count("Channels must be 1 or 2") == 1
