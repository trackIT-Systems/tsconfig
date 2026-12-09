"""A fixed-length sample cut from soundscapepipe's endless live stream (`/stream.<format>`).

soundscapepipe writes the stream's header before it knows the length, so the length in it is
a placeholder (it seeks back to patch it, but those bytes are already sent). A sample gets a
header with the real length, then exactly the audio asked for, bit-exact at the full rate:

- WAV: the `fmt ` chunk as sent, then `seconds * rate` frames. Its size is known up front.
- FLAC: the metadata as sent, with the total samples of STREAMINFO filled in, then whole FLAC
  frames up to `seconds` (rounded up to a block, a few ms). Each frame is cut where the next
  one's header starts, found by its frame number and CRC-8. Its size is not known up front.

Samples come in the format soundscapepipe records in (`soundfile_format`): these two.
"""

import struct
from collections.abc import AsyncIterator
from dataclasses import dataclass

FORMATS = ("wav", "flac")
MEDIA_TYPES = {"wav": "audio/wav", "flac": "audio/flac"}


class StreamFormatError(Exception):
    """The stream does not start with a header this module understands."""


class _Reader:
    """Exact reads from an iterator of byte chunks of any size."""

    def __init__(self, chunks: AsyncIterator[bytes]):
        self.chunks = chunks
        self.buffer = bytearray()

    async def read(self, n: int) -> bytes:
        while len(self.buffer) < n:
            if not await self.more():
                raise StreamFormatError(f"stream ended after {len(self.buffer)} of {n} bytes")
        data = bytes(self.buffer[:n])
        del self.buffer[:n]
        return data

    async def more(self) -> bool:
        """Read the next chunk into the buffer; False at the end of the stream."""
        try:
            self.buffer += await anext(self.chunks)
        except StopAsyncIteration:
            return False
        return True


class Sample:
    """A sample: `body()` yields the file; `size` is its length in bytes, or None if unknown."""

    media_type: str
    extension: str
    size: int | None = None

    def body(self) -> AsyncIterator[bytes]:
        raise NotImplementedError


# --- WAV ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class WavFormat:
    fmt_chunk: bytes  # the body of the `fmt ` chunk, as sent
    sample_rate: int
    channels: int
    block_align: int  # bytes per frame


async def read_wav_header(reader: _Reader) -> WavFormat:
    """Read the RIFF header up to the start of the `data` chunk's samples."""
    riff = await reader.read(12)
    if riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
        raise StreamFormatError("not a RIFF/WAVE stream")
    fmt_chunk = None
    while True:
        chunk_id, size = struct.unpack("<4sI", await reader.read(8))
        if chunk_id == b"data":
            break
        body = await reader.read(size + (size & 1))  # chunks are padded to even sizes
        if chunk_id == b"fmt ":
            fmt_chunk = body[:size]
    if fmt_chunk is None or len(fmt_chunk) < 16:
        raise StreamFormatError("no fmt chunk before the data")
    _, channels, sample_rate, _, block_align = struct.unpack("<HHIIH", fmt_chunk[:14])
    if not channels or not sample_rate or not block_align:
        raise StreamFormatError("fmt chunk without rate, channels or frame size")
    return WavFormat(fmt_chunk, sample_rate, channels, block_align)


def wav_header(fmt: WavFormat, data_size: int) -> bytes:
    """A RIFF header for `data_size` bytes of samples in the format `fmt`."""
    fmt_size = len(fmt.fmt_chunk)
    fmt_part = struct.pack("<4sI", b"fmt ", fmt_size) + fmt.fmt_chunk + (b"\0" if fmt_size & 1 else b"")
    riff_size = 4 + len(fmt_part) + 8 + data_size
    return struct.pack("<4sI4s", b"RIFF", riff_size, b"WAVE") + fmt_part + struct.pack("<4sI", b"data", data_size)


class WavSample(Sample):
    media_type = MEDIA_TYPES["wav"]
    extension = "wav"

    def __init__(self, reader: _Reader, fmt: WavFormat, seconds: int):
        self.reader = reader
        self.fmt = fmt
        self.data_size = seconds * fmt.sample_rate * fmt.block_align
        self.header = wav_header(fmt, self.data_size)
        self.size = len(self.header) + self.data_size

    async def body(self) -> AsyncIterator[bytes]:
        yield self.header
        left = self.data_size
        while left > 0:
            if not self.reader.buffer and not await self.reader.more():
                raise StreamFormatError(f"stream ended {left} bytes before the end of the sample")
            data = bytes(self.reader.buffer[:left])
            del self.reader.buffer[:left]
            left -= len(data)
            yield data


# --- FLAC -----------------------------------------------------------------------------------

_MAX_FRAME_HEADER = 16  # sync, codes, up to 7 bytes of frame number, blocksize, rate, CRC-8


def _crc8(data: bytes) -> int:
    """FLAC's CRC-8 of a frame header (polynomial x^8 + x^2 + x + 1)."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def frame_number_at(data: bytes | bytearray, i: int) -> int | None:
    """The frame number of a fixed-blocksize FLAC frame header at `i` with a valid CRC-8, else None.

    None too if the header is not complete in `data` yet.
    """
    if i + 6 > len(data) or data[i] != 0xFF or data[i + 1] != 0xF8:
        return None
    blocksize_code, rate_code = data[i + 2] >> 4, data[i + 2] & 0x0F
    if blocksize_code == 0 or rate_code == 0x0F or data[i + 3] & 0x01:
        return None
    # The frame number, coded like UTF-8 (up to 36 bits: 7 bytes)
    first = data[i + 4]
    length = next((n for n in range(8) if not first & (0x80 >> n)), 8)
    if length == 1 or length > 7:
        return None
    length = max(length, 1)
    number = first & (0x7F >> length) if length > 1 else first
    pos = i + 5
    for _ in range(length - 1):
        if pos >= len(data) or data[pos] & 0xC0 != 0x80:
            return None
        number = (number << 6) | (data[pos] & 0x3F)
        pos += 1
    pos += {6: 1, 7: 2}.get(blocksize_code, 0) + {12: 1, 13: 2, 14: 2}.get(rate_code, 0)
    if pos >= len(data) or _crc8(data[i:pos]) != data[pos]:
        return None
    return number


def find_frame(data: bytes | bytearray, number: int, start: int = 0) -> int:
    """Where the header of frame `number` starts in `data` from `start`, or -1."""
    i = data.find(b"\xff\xf8", start)
    while i >= 0:
        if frame_number_at(data, i) == number:
            return i
        i = data.find(b"\xff\xf8", i + 1)
    return -1


class FlacSample(Sample):
    media_type = MEDIA_TYPES["flac"]
    extension = "flac"

    def __init__(self, reader: _Reader, metadata: bytes, frames: int):
        self.reader = reader
        self.metadata = metadata
        self.frames = frames  # frames 0 .. frames-1 are sent

    async def body(self) -> AsyncIterator[bytes]:
        yield self.metadata
        buffer = self.reader.buffer
        while True:
            end = find_frame(buffer, self.frames)
            if end >= 0:
                if end:
                    yield bytes(buffer[:end])
                return
            # Send what cannot hold the start of that header any more
            keep = min(len(buffer), _MAX_FRAME_HEADER)
            if len(buffer) > keep:
                yield bytes(buffer[:-keep])
                del buffer[:-keep]
            if not await self.reader.more():
                raise StreamFormatError("stream ended before the end of the sample")


async def read_flac_sample(reader: _Reader, seconds: int) -> FlacSample:
    """Read the FLAC metadata; fill in the total samples of `seconds`, rounded up to whole blocks."""
    if await reader.read(4) != b"fLaC":
        raise StreamFormatError("not a FLAC stream")
    blocks = []
    frames = None
    while True:
        header = await reader.read(4)
        last, kind, size = header[0] >> 7, header[0] & 0x7F, int.from_bytes(header[1:4], "big")
        body = bytearray(await reader.read(size))
        if kind == 0:  # STREAMINFO
            if size < 34:
                raise StreamFormatError("STREAMINFO too short")
            min_block, max_block = struct.unpack(">HH", body[0:4])
            if min_block != max_block:
                raise StreamFormatError("FLAC stream without a fixed block size")
            packed = int.from_bytes(body[10:18], "big")
            rate = packed >> 44
            if not rate:
                raise StreamFormatError("STREAMINFO without a sample rate")
            frames = -(-seconds * rate // max_block)  # rounded up
            packed = (packed & ~((1 << 36) - 1)) | (frames * max_block)
            body[10:18] = packed.to_bytes(8, "big")
        blocks.append(header + bytes(body))
        if last:
            break
    if frames is None:
        raise StreamFormatError("no STREAMINFO")
    return FlacSample(reader, b"fLaC" + b"".join(blocks), frames)


async def open_sample(chunks: AsyncIterator[bytes], fmt: str, seconds: int) -> Sample:
    """Read the stream's header from `chunks`; the sample starts with the first audio after it."""
    reader = _Reader(chunks)
    if fmt == "wav":
        return WavSample(reader, await read_wav_header(reader), seconds)
    if fmt == "flac":
        return await read_flac_sample(reader, seconds)
    raise ValueError(f"no samples in {fmt}")
