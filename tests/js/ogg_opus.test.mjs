// Opus packets from Ogg pages, the Opus header, packet lengths.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { OggReader, isOpusTags, oggCrc, oggOpusFile, opusPacketSamples, parseOpusHead } from '../../app/static/js/utils/oggOpus.js';

/** An Ogg page holding segments of `lacing` sizes from `body`. */
function page(lacing, body) {
    const header = new Uint8Array(27 + lacing.length);
    header.set([0x4f, 0x67, 0x67, 0x53]); // "OggS"
    header[26] = lacing.length;
    header.set(lacing, 27);
    const out = new Uint8Array(header.length + body.length);
    out.set(header);
    out.set(body, header.length);
    return out;
}

const bytes = (n, fill) => new Uint8Array(n).fill(fill);

function opusHead(channels = 2) {
    const head = new Uint8Array(19);
    head.set([...'OpusHead'].map(c => c.charCodeAt(0)));
    head[8] = 1;
    head[9] = channels;
    new DataView(head.buffer).setUint16(10, 312, true);
    new DataView(head.buffer).setUint32(12, 48000, true);
    return head;
}

test('OggReader: packets per page, one spanning two pages, and pages cut anywhere', () => {
    const head = opusHead();
    const a = bytes(100, 1);
    const long = bytes(300, 2); // 255 + 45: two segments, the second on the next page
    const b = bytes(10, 3);
    const stream = new Uint8Array([
        ...page([19], head),
        ...page([100, 255], new Uint8Array([...a, ...long.subarray(0, 255)])),
        ...page([45, 10], new Uint8Array([...long.subarray(255), ...b])),
    ]);
    for (const cut of [1, 7, 30, 200]) {
        const reader = new OggReader();
        const packets = [];
        for (let i = 0; i < stream.length; i += cut) packets.push(...reader.push(stream.subarray(i, i + cut)));
        assert.deepEqual(packets.map(p => p.length), [19, 100, 300, 10], `cut every ${cut} bytes`);
        assert.deepEqual([...packets[2]], [...long]);
    }
});

test('parseOpusHead reads the header, and only that', () => {
    assert.deepEqual(parseOpusHead(opusHead(1)), { channels: 1, preSkip: 312, inputRate: 48000, mappingFamily: 0 });
    assert.equal(parseOpusHead(bytes(19, 0)), null);
    const tags = new Uint8Array([...'OpusTags'].map(c => c.charCodeAt(0)));
    assert.equal(isOpusTags(tags), true);
    assert.equal(isOpusTags(opusHead()), false);
});

test('opusPacketSamples: from the TOC byte, at 48 kHz', () => {
    assert.equal(opusPacketSamples(new Uint8Array([0xfc])), 960, 'CELT 20 ms, one frame (as soundscapepipe sends)');
    assert.equal(opusPacketSamples(new Uint8Array([(31 << 3) | 1])), 1920, 'two frames of 20 ms');
    assert.equal(opusPacketSamples(new Uint8Array([(16 << 3) | 3, 4])), 480, 'four frames of 2.5 ms');
    assert.equal(opusPacketSamples(new Uint8Array([3 << 3])), 2880, 'SILK 60 ms');
    assert.equal(opusPacketSamples(new Uint8Array([])), 0);
});

test('oggOpusFile: pages the reader reads back, with valid CRCs and no pre-skip', () => {
    const packets = [bytes(300, 7), bytes(40, 8)];
    const file = oggOpusFile(opusHead(), packets, 1920);
    const read = new OggReader().push(file);
    assert.equal(parseOpusHead(read[0]).preSkip, 0, 'the caller drops what it does not want');
    assert.equal(isOpusTags(read[1]), true);
    assert.deepEqual(read.slice(2).map(p => p.length), [300, 40]);
    // Every page's CRC: computed over the page with the CRC field zero
    for (let at = 0; at < file.length;) {
        const segments = file[at + 26];
        const size = 27 + segments + file.subarray(at + 27, at + 27 + segments).reduce((s, n) => s + n, 0);
        const page = file.slice(at, at + size);
        const crc = new DataView(page.buffer).getUint32(22, true);
        page.set([0, 0, 0, 0], 22);
        assert.equal(oggCrc(page), crc);
        at += size;
    }
    let last = 0;
    for (let i = 0; i + 4 <= file.length; i++) if (String.fromCharCode(...file.subarray(i, i + 4)) === 'OggS') last = i;
    assert.equal(new DataView(file.buffer).getUint32(last + 6, true), 1920, 'granule: the samples of the packets');
    assert.equal(file[last + 5], 4, 'the last page');
});

test('oggCrc: the Ogg CRC-32 of a known input', () => {
    // CRC-32/MPEG-2 without its final inversion and initial value: Ogg's variant
    assert.equal(oggCrc(new TextEncoder().encode('123456789')), 0x89a1897f);
});
