/**
 * Opus packets from an Ogg stream (RFC 3533, RFC 7845), as soundscapepipe sends them
 * (`/stream.opus`): the OpusHead packet, the OpusTags packet, then the audio packets. And the
 * way back: a few packets as an Ogg Opus file of their own, for decodeAudioData.
 */

/** Reads Ogg pages from bytes in any pieces and hands out whole packets. */
export class OggReader {
    constructor() {
        this.buffer = new Uint8Array(0);
        this.packet = []; // the parts of a packet that continues on the next page
    }

    /** The packets completed by `bytes`. */
    push(bytes) {
        const all = new Uint8Array(this.buffer.length + bytes.length);
        all.set(this.buffer);
        all.set(bytes, this.buffer.length);
        const packets = [];
        let at = 0;
        for (;;) {
            const start = findPage(all, at);
            if (start < 0) {
                at = Math.max(at, all.length - 3); // a capture pattern may be cut at the end
                break;
            }
            if (start + 27 > all.length) {
                at = start;
                break;
            }
            const segments = all[start + 26];
            const header = 27 + segments;
            if (start + header > all.length) {
                at = start;
                break;
            }
            const lacing = all.subarray(start + 27, start + header);
            const size = lacing.reduce((sum, n) => sum + n, 0);
            if (start + header + size > all.length) {
                at = start;
                break;
            }
            let offset = start + header;
            for (const length of lacing) {
                this.packet.push(all.subarray(offset, offset + length));
                offset += length;
                if (length < 255) { // a packet ends with a segment shorter than 255 bytes
                    packets.push(concat(this.packet));
                    this.packet = [];
                }
            }
            this.packet = this.packet.map(part => part.slice()); // they outlive `all`
            at = offset;
        }
        this.buffer = all.slice(at);
        return packets;
    }
}

function findPage(bytes, from) {
    for (let i = from; i + 4 <= bytes.length; i++) {
        if (bytes[i] === 0x4f && bytes[i + 1] === 0x67 && bytes[i + 2] === 0x67 && bytes[i + 3] === 0x53) return i; // "OggS"
    }
    return -1;
}

function concat(parts) {
    const out = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
    let offset = 0;
    for (const part of parts) {
        out.set(part, offset);
        offset += part.length;
    }
    return out;
}

/** The OpusHead packet's fields, or null if `packet` is none. */
export function parseOpusHead(packet) {
    if (packet.length < 19 || String.fromCharCode(...packet.subarray(0, 8)) !== 'OpusHead') return null;
    const view = new DataView(packet.buffer, packet.byteOffset, packet.byteLength);
    return {
        channels: packet[9],
        preSkip: view.getUint16(10, true),
        inputRate: view.getUint32(12, true),
        mappingFamily: packet[18],
    };
}

export const isOpusTags = packet => packet.length >= 8 && String.fromCharCode(...packet.subarray(0, 8)) === 'OpusTags';

/** How many samples (at 48 kHz) an Opus packet holds, from its TOC byte (RFC 6716, 3.1). */
export function opusPacketSamples(packet) {
    if (packet.length === 0) return 0;
    const config = packet[0] >> 3;
    let frame; // samples per frame at 48 kHz
    if (config < 12) frame = [480, 960, 1920, 2880][config % 4]; // SILK: 10, 20, 40, 60 ms
    else if (config < 16) frame = [480, 960][config % 2]; // hybrid: 10, 20 ms
    else frame = [120, 240, 480, 960][config % 4]; // CELT: 2.5, 5, 10, 20 ms
    const code = packet[0] & 0x03;
    const frames = code === 0 ? 1 : code < 3 ? 2 : (packet[1] ?? 0) & 0x3f;
    return frame * frames;
}

// --- writing: a small Ogg Opus file of some packets, for decodeAudioData ---------------------

const CRC_TABLE = new Uint32Array(256).map((_, i) => {
    let r = i << 24;
    for (let k = 0; k < 8; k++) r = r & 0x80000000 ? (r << 1) ^ 0x04c11db7 : r << 1;
    return r >>> 0;
});

/** Ogg's CRC-32 (polynomial 0x04c11db7, no reflection, initial value 0). */
export function oggCrc(bytes) {
    let crc = 0;
    for (const byte of bytes) crc = ((crc << 8) ^ CRC_TABLE[((crc >>> 24) ^ byte) & 0xff]) >>> 0;
    return crc;
}

/** One Ogg page with `packets` (each ends on this page); `flags`: 2 first page, 4 last page. */
function oggPage(packets, granule, sequence, flags = 0) {
    const lacing = [];
    for (const packet of packets) {
        let n = packet.length;
        for (; n >= 255; n -= 255) lacing.push(255);
        lacing.push(n);
    }
    const size = packets.reduce((sum, packet) => sum + packet.length, 0);
    const page = new Uint8Array(27 + lacing.length + size);
    const view = new DataView(page.buffer);
    page.set([0x4f, 0x67, 0x67, 0x53, 0, flags]); // "OggS", version 0
    view.setUint32(6, granule % 2 ** 32, true);
    view.setUint32(10, Math.floor(granule / 2 ** 32), true);
    view.setUint32(14, 1, true); // stream serial number
    view.setUint32(18, sequence, true);
    page[26] = lacing.length;
    page.set(lacing, 27);
    let offset = 27 + lacing.length;
    for (const packet of packets) {
        page.set(packet, offset);
        offset += packet.length;
    }
    view.setUint32(22, oggCrc(page), true); // computed with the CRC field zero
    return page;
}

const OPUS_TAGS = new Uint8Array([...'OpusTags'].map(c => c.charCodeAt(0)).concat([0, 0, 0, 0, 0, 0, 0, 0]));

/**
 * A complete Ogg Opus file: the stream's OpusHead (with no pre-skip: the caller drops what it
 * does not want), empty tags, and `packets` (of `samples` samples in all) on one page.
 */
export function oggOpusFile(head, packets, samples) {
    const header = head.slice();
    new DataView(header.buffer).setUint16(10, 0, true); // pre-skip
    const pages = [oggPage([header], 0, 0, 2), oggPage([OPUS_TAGS], 0, 1), oggPage(packets, samples, 2, 4)];
    const file = new Uint8Array(pages.reduce((sum, page) => sum + page.length, 0));
    let offset = 0;
    for (const page of pages) {
        file.set(page, offset);
        offset += page.length;
    }
    return file;
}
