"""Tests for GET /api/soundscapepipe/sample: a fixed-length WAV or FLAC file cut from
soundscapepipe's endless `/stream.<format>`, in the format it records in, with a header that
carries the real length."""

import io
import struct
import wave
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import soundscapepipe
from app.utils.stream_sample import _crc8, find_frame, frame_number_at

RATE = 1000
CHANNELS = 2
BLOCK_ALIGN = CHANNELS * 2  # 16 bit


def stream_header() -> bytes:
    """Like libsndfile's streaming header: placeholder sizes, and a chunk before `fmt `."""
    fmt = struct.pack("<HHIIHH", 1, CHANNELS, RATE, RATE * BLOCK_ALIGN, BLOCK_ALIGN, 16)
    return (
        struct.pack("<4sI4s", b"RIFF", 0xFFFFFFFF, b"WAVE")
        + struct.pack("<4sI", b"junk", 3)
        + b"abc\0"  # odd chunk, padded
        + struct.pack("<4sI", b"fmt ", len(fmt))
        + fmt
        + struct.pack("<4sI", b"data", 0xFFFFFFFF)
    )


def frames(n: int) -> bytes:
    return b"".join(struct.pack("<hh", i % 30000, -(i % 30000)) for i in range(n))


def upstream(body: bytes, status: int = 200, piece: int = 777, path: str = "/stream.wav"):
    """A fake soundscapepipe that sends `body` in odd-sized pieces."""

    async def pieces():
        for i in range(0, len(body), piece):
            yield body[i : i + piece]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == path
        return httpx.Response(status, content=pieces())

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def client(monkeypatch):
    """The router, on a station whose soundscapepipe records WAV (`fmt` changes it)."""
    app = FastAPI()
    app.include_router(soundscapepipe.router)
    settings = {"fmt": "wav"}
    monkeypatch.setattr(soundscapepipe, "_stream_settings", lambda: (5001, settings["fmt"]))
    with patch("app.routers.soundscapepipe.config_loader.is_server_mode", return_value=False):
        test_client = TestClient(app)
        test_client.settings = settings
        yield test_client


def test_sample_has_exact_length_and_valid_header(client, monkeypatch):
    audio = frames(RATE * 12)
    monkeypatch.setattr(soundscapepipe, "_stream_client", upstream(stream_header() + audio))

    response = client.get("/api/soundscapepipe/sample", params={"seconds": 10})

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["content-disposition"].startswith('attachment; filename="')
    assert response.headers["content-disposition"].endswith('Z.wav"')
    riff_size = struct.unpack("<I", response.content[4:8])[0]
    assert riff_size == len(response.content) - 8
    with wave.open(io.BytesIO(response.content)) as wav:
        assert wav.getframerate() == RATE
        assert wav.getnchannels() == CHANNELS
        assert wav.getnframes() == RATE * 10
        assert wav.readframes(RATE * 10) == audio[: RATE * 10 * BLOCK_ALIGN]


@pytest.mark.parametrize("seconds", [0, 5, 300])
def test_other_lengths_are_refused(client, seconds):
    assert client.get("/api/soundscapepipe/sample", params={"seconds": seconds}).status_code == 422


def test_unavailable_stream_is_503(client, monkeypatch):
    monkeypatch.setattr(soundscapepipe, "_stream_client", upstream(b"", status=502))
    assert client.get("/api/soundscapepipe/sample", params={"seconds": 10}).status_code == 503


def test_unreachable_stream_is_503(client, monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(
        soundscapepipe, "_stream_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    )
    assert client.get("/api/soundscapepipe/sample", params={"seconds": 10}).status_code == 503


def test_not_a_wav_stream_is_503(client, monkeypatch):
    monkeypatch.setattr(soundscapepipe, "_stream_client", upstream(b"ID3" + b"\0" * 100))
    assert client.get("/api/soundscapepipe/sample", params={"seconds": 10}).status_code == 503


def test_disabled_in_server_mode(monkeypatch):
    app = FastAPI()
    app.include_router(soundscapepipe.router)
    with patch("app.routers.soundscapepipe.config_loader.is_server_mode", return_value=True):
        assert TestClient(app).get("/api/soundscapepipe/sample", params={"seconds": 10}).status_code == 404


def test_other_formats_are_refused(client):
    client.settings["fmt"] = "ogg"
    response = client.get("/api/soundscapepipe/sample", params={"seconds": 10})
    assert response.status_code == 409
    assert "ogg" in response.json()["detail"]


def test_format_and_port_come_from_the_config(monkeypatch):
    monkeypatch.setattr(
        soundscapepipe.soundscapepipe_router.config_instance,
        "load",
        lambda: {"stream_port": 5002, "soundfile_format": "WAV"},
    )
    assert soundscapepipe._stream_settings() == (5002, "wav")
    monkeypatch.setattr(soundscapepipe.soundscapepipe_router.config_instance, "load", dict)
    assert soundscapepipe._stream_settings() == (5001, "flac"), "soundscapepipe's defaults"


# --- FLAC: a stream like libsndfile's, with blocks of BLOCK samples ---------------------------

BLOCK = 16
FLAC_RATE = 1000


def utf8_number(n: int) -> bytes:
    """A frame number as FLAC codes it (like UTF-8)."""
    if n < 0x80:
        return bytes([n])
    for length in range(2, 8):
        if n < 1 << (5 * length + 1):
            break
    out = [0x80 | (n >> (6 * i) & 0x3F) for i in range(length - 1)][::-1]
    first = ((0xFF << (8 - length)) & 0xFF) | (n >> (6 * (length - 1)))
    return bytes([first, *out])


def flac_frame(number: int) -> bytes:
    """A frame: a valid header (blocksize from an 8-bit field, rate from STREAMINFO), then some audio."""
    header = bytes([0xFF, 0xF8, 0x60, 0x10]) + utf8_number(number) + bytes([BLOCK - 1])
    payload = bytes((number + i) % 200 for i in range(20))  # no 0xFF: no false sync
    return header + bytes([_crc8(header)]) + payload


def flac_stream(frames: int) -> bytes:
    """`fLaC`, STREAMINFO without a total, a comment block, then the frames."""
    packed = (FLAC_RATE << 44) | (1 << 41) | (15 << 36)  # stereo, 16 bit, total 0
    streaminfo = struct.pack(">HH", BLOCK, BLOCK) + bytes(6) + packed.to_bytes(8, "big") + bytes(16)
    comment = b"\x00" * 8
    return (
        b"fLaC"
        + bytes([0x00])
        + len(streaminfo).to_bytes(3, "big")
        + streaminfo
        + bytes([0x84])
        + len(comment).to_bytes(3, "big")
        + comment
        + b"".join(flac_frame(n) for n in range(frames))
    )


def test_flac_frame_headers():
    frame = flac_frame(300)  # a two-byte frame number
    assert frame_number_at(frame, 0) == 300
    broken = bytearray(frame)
    broken[7] ^= 0x01  # the CRC-8
    assert frame_number_at(broken, 0) is None
    assert frame_number_at(frame[:5], 0) is None, "not complete yet"
    stream = flac_stream(5)
    assert find_frame(stream, 3) == stream.index(flac_frame(3))
    assert find_frame(stream, 9) == -1


def test_flac_sample_has_whole_frames_and_the_total_in_streaminfo(client, monkeypatch):
    client.settings["fmt"] = "flac"
    frames = -(-10 * FLAC_RATE // BLOCK)  # 625: 10 s rounded up to whole blocks
    stream = flac_stream(frames + 40)
    monkeypatch.setattr(soundscapepipe, "_stream_client", upstream(stream, piece=101, path="/stream.flac"))

    response = client.get("/api/soundscapepipe/sample", params={"seconds": 10})

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/flac"
    assert "content-length" not in response.headers, "not known up front"
    assert response.headers["content-disposition"].endswith('Z.flac"')
    data = response.content
    # STREAMINFO starts at byte 8; its total samples are in the low 36 bits of bytes 18..26
    total = int.from_bytes(data[18:26], "big") & ((1 << 36) - 1)
    assert total == frames * BLOCK
    end = stream.index(flac_frame(frames))
    assert data[:18] == stream[:18] and data[26:] == stream[26:end], "all else as sent, up to the cut"
    assert data.endswith(flac_frame(frames - 1)), "ends with the last whole frame"


def test_flac_stream_that_ends_early_gives_a_short_download(client, monkeypatch):
    client.settings["fmt"] = "flac"
    monkeypatch.setattr(soundscapepipe, "_stream_client", upstream(flac_stream(100), path="/stream.flac"))
    response = client.get("/api/soundscapepipe/sample", params={"seconds": 10})
    assert response.status_code == 200
    assert len(response.content) < len(flac_stream(100)), "cut off: the browser reports it as failed"
