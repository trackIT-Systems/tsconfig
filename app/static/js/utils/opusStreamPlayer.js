import { OggReader, isOpusTags, oggOpusFile, opusPacketSamples, parseOpusHead } from './oggOpus.js';
import { SampleHistory } from './streamSpectrum.js';

/**
 * The live stream as Ogg Opus (soundscapepipe's `/stream.opus`), decoded with decodeAudioData
 * and scheduled gaplessly on the AudioContext's clock. No Media Source, no WebCodecs and no
 * AudioWorklet: it works over plain HTTP (stations are reached by IP or `.local` name), and no
 * browser decides how much it buffers before playing, so the delay is what is scheduled ahead.
 *
 * Each block of packets (as they come: a page per 0.1 s) is decoded as a small Ogg file of its
 * own, after the PRIME_PACKETS before it: decoded on its own, Opus needs that long to come to
 * the same samples as the stream decoded in one go (measured: 10 packets, 200 ms, differ by
 * less than -50 dB; the primed output is dropped).
 *
 * One instance per player: it keeps its AudioContext (made in a click, so it may play) and
 * starts a fresh connection and schedule with every `start()`.
 */

export const OPUS_RATE = 48000; // Opus decodes to 48 kHz

/**
 * How old the newest audio of a block is when it arrives, in ms: soundscapepipe sends each ALSA
 * period (`input_length_s`, 0.1 s) once it is captured, and the encoder holds back a little.
 * An estimate: to be checked with a clap against the input levels.
 */
const STREAM_LAG_MS = 150;

/**
 * The delay: it starts with START_S scheduled ahead (soundscapepipe sends that much at once: the
 * burst). While playback is stable, at most MAX_LEAD_S may be ahead; more, and it jumps to
 * JUMP_LEAD_S before the newest audio. After running dry the delay that leaves is kept: a jump
 * only comes once nothing ran dry for STABLE_S, so a shaky connection plays later but without
 * skips. Only beyond HARD_MAX_LEAD_S (a tab in the background) does it jump at once.
 */
export const START_S = 0.3;
const MAX_LEAD_S = 1.0;
const JUMP_LEAD_S = 0.3;
const STABLE_S = 10;
const HARD_MAX_LEAD_S = 5;
const PRIME_PACKETS = 10;
const MAX_PACKETS = 60; // per decode, so one Ogg page holds them (at most 255 lacing values)
const SCHEDULE_MARGIN_S = 0.03; // the earliest a block is scheduled, from now
const ANCHOR_WINDOW_MS = 5000;

/** One packet of silence (CELT, 20 ms, mono) in a tiny Ogg Opus file: can the browser decode it? */
function probeFile() {
    const head = new Uint8Array(19);
    head.set([...'OpusHead'].map(c => c.charCodeAt(0)));
    head[8] = 1; // version
    head[9] = 1; // channels
    new DataView(head.buffer).setUint32(12, OPUS_RATE, true);
    return oggOpusFile(head, [new Uint8Array([0xf8, 0xff, 0xfe])], 960);
}

/** Whether this browser decodes Ogg Opus with decodeAudioData (and so can play the stream this way). */
export async function opusPlaybackSupported(channels = 2) {
    const Offline = globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext;
    if (!Offline || !globalThis.AudioContext || channels > 2) return false; // more channels: a mapping we do not write
    try {
        const buffer = await new Offline(1, OPUS_RATE, OPUS_RATE).decodeAudioData(probeFile().buffer);
        return buffer.length > 0;
    } catch {
        return false;
    }
}

export class OpusStreamPlayer {
    /**
     * @param {object} options
     * @param {string} options.url - the stream, `/stream.opus?...`
     * @param {number} [options.startS] - scheduled ahead before playing starts, and again after it ran dry
     * @param {number} [options.lagMs] - how old the newest audio of a block is when it arrives
     * @param {() => void} options.onPlaying - sound (again)
     * @param {() => void} options.onWaiting - it ran dry
     * @param {(bytes: number) => void} options.onData - bytes arrived
     * @param {(error: Error) => void} options.onFailed
     */
    constructor(options) {
        this.options = { startS: START_S, lagMs: STREAM_LAG_MS, ...options };
        this.context = null;
        this.gain = null;
        this.volume = 1;
        this.reset();
    }

    reset() {
        this.abort = null;
        this.head = null; // the stream's OpusHead packet
        this.recent = []; // the last packets: decoded again before the next block
        this.decoding = Promise.resolve(); // decodes run one after the other, in order
        this.decoded = 0; // samples decoded (at 48 kHz) since the start of the stream
        this.scheduled = []; // [{source, buffer, at (context time of media position `media`), media, duration}]
        this.waiting = []; // blocks collected while not playing: [{buffer, media}]
        this.nextTime = null; // where the next block goes on the context's clock; null: not playing
        this.anchors = []; // [arrival, capture time of position 0 by that block]
        this.startMs = null;
        this.stableSince = Date.now(); // the last time it ran dry (or the start)
        this.history = new SampleHistory();
    }

    /** Start playing. Call from a click: the AudioContext must be made or resumed in it. */
    start() {
        if (!this.context) {
            try {
                this.context = new AudioContext({ sampleRate: OPUS_RATE, latencyHint: 'interactive' });
            } catch {
                this.context = new AudioContext(); // the decoded audio is resampled then
            }
            this.gain = this.context.createGain();
            this.gain.gain.value = this.volume;
            this.gain.connect(this.context.destination);
        }
        this.context.resume?.();
        this.stableSince = Date.now();
        const controller = new AbortController();
        this.abort = () => controller.abort();
        this.run(controller.signal).catch(error => {
            if (!controller.signal.aborted) this.options.onFailed(error);
        });
    }

    async run(signal) {
        const response = await fetch(this.options.url, { cache: 'no-store', signal });
        if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);
        const reader = response.body.getReader();
        const ogg = new OggReader();
        for (;;) {
            const { done, value } = await reader.read();
            if (done || signal.aborted) break;
            this.options.onData(value.byteLength);
            const arrival = Date.now();
            const block = [];
            for (const packet of ogg.push(value)) {
                if (!this.head) {
                    if (parseOpusHead(packet)) this.head = packet;
                } else if (!isOpusTags(packet) && opusPacketSamples(packet) > 0) {
                    block.push(packet);
                }
            }
            for (let i = 0; i < block.length; i += MAX_PACKETS) this.decode(block.slice(i, i + MAX_PACKETS), arrival, signal);
        }
        if (!signal.aborted) throw new Error('the stream ended');
    }

    /** Decode `packets` after the ones before them, in order with the other blocks. */
    decode(packets, arrival, signal) {
        const prime = this.recent;
        this.recent = [...prime, ...packets].slice(-PRIME_PACKETS);
        const primeSamples = prime.reduce((sum, packet) => sum + opusPacketSamples(packet), 0);
        const samples = packets.reduce((sum, packet) => sum + opusPacketSamples(packet), 0);
        const media = this.decoded;
        this.decoded += samples;
        const file = oggOpusFile(this.head, [...prime, ...packets], primeSamples + samples);
        this.decoding = this.decoding
            .then(() => this.context.decodeAudioData(file.buffer))
            .then(decoded => {
                if (signal.aborted) return;
                const rate = decoded.sampleRate;
                const skip = Math.round((primeSamples / OPUS_RATE) * rate);
                const length = Math.min(Math.round((samples / OPUS_RATE) * rate), decoded.length - skip);
                if (length <= 0) return;
                const buffer = this.context.createBuffer(decoded.numberOfChannels, length, rate);
                for (let c = 0; c < decoded.numberOfChannels; c++) {
                    buffer.copyToChannel(decoded.getChannelData(c).subarray(skip, skip + length), c);
                }
                this.history.add(media / OPUS_RATE, rate, buffer.getChannelData(0).slice());
                this.anchor(arrival, (media + samples) / OPUS_RATE);
                this.schedule(buffer, media / OPUS_RATE);
            })
            .catch(error => {
                if (!signal.aborted) console.debug('Live stream: a block did not decode:', error);
            });
    }

    /** Play `buffer` (stream position `media`, s) right after what is scheduled, or collect it to start. */
    schedule(buffer, media) {
        const now = this.context.currentTime;
        if (this.nextTime !== null && this.nextTime < now + 0.005) {
            // Ran dry: what is scheduled has been played; start again once there is enough
            this.nextTime = null;
            this.scheduled = [];
            this.stableSince = Date.now();
            this.options.onWaiting();
        }
        if (this.nextTime === null) {
            this.waiting.push({ buffer, media });
            const ahead = this.waiting.reduce((sum, block) => sum + block.buffer.duration, 0);
            if (ahead < this.options.startS) return;
            this.nextTime = now + SCHEDULE_MARGIN_S;
            for (const block of this.waiting) this.play(block.buffer, block.media, 0);
            this.waiting = [];
            this.options.onPlaying();
            return;
        }
        this.play(buffer, media, 0);
    }

    /** Schedule `buffer` from `offset` (s) at nextTime. */
    play(buffer, media, offset) {
        const source = this.context.createBufferSource();
        source.buffer = buffer;
        source.connect(this.gain);
        source.start(this.nextTime, offset);
        const duration = buffer.duration - offset;
        const entry = { source, buffer, at: this.nextTime - offset, media, duration: buffer.duration };
        this.scheduled.push(entry);
        source.onended = () => {
            this.scheduled = this.scheduled.filter(item => item !== entry);
        };
        this.nextTime += duration;
    }

    /** A block ending the stream at `end` (s) arrived at `arrival`: see audioStreamPlayer's anchor(). */
    anchor(arrival, end) {
        this.anchors.push([arrival, arrival - this.options.lagMs - end * 1000]);
        this.anchors = this.anchors.filter(([time]) => time > arrival - ANCHOR_WINDOW_MS);
        this.startMs = Math.min(...this.anchors.map(([, start]) => start));
    }

    /** Seconds scheduled ahead of what is heard (or collected, while waiting to start). */
    get lead() {
        if (!this.context) return 0;
        if (this.nextTime === null) return this.waiting.reduce((sum, block) => sum + block.buffer.duration, 0);
        return Math.max(0, this.nextTime - this.context.currentTime);
    }

    /** Where in the stream (s) what is heard now is, or null while nothing plays. */
    position() {
        if (!this.context || this.nextTime === null) return null;
        const latency = this.context.outputLatency || this.context.baseLatency || 0;
        const time = this.context.currentTime - latency;
        const entry = this.scheduled.find(item => item.at <= time && time < item.at + item.buffer.duration) ?? this.scheduled[0];
        return entry ? Math.max(0, entry.media + (time - entry.at)) : null;
    }

    /** When the audio heard now was captured (ms, this browser's clock), or null. */
    heardMs() {
        const position = this.position();
        return position === null || this.startMs === null ? null : this.startMs + position * 1000;
    }

    /** Keep only the newest `lead` seconds ahead: drop older audio, play on from there. */
    skip(lead) {
        if (this.nextTime === null || this.scheduled.length === 0) return;
        const blocks = this.scheduled;
        const end = Math.max(...blocks.map(item => item.media + item.buffer.duration));
        const cut = end - lead;
        for (const item of blocks) {
            item.source.onended = null;
            try {
                item.source.stop();
            } catch {
                // never started
            }
        }
        this.scheduled = [];
        this.nextTime = this.context.currentTime + SCHEDULE_MARGIN_S;
        for (const item of blocks) {
            if (item.media + item.buffer.duration <= cut) continue;
            this.play(item.buffer, item.media, Math.max(0, cut - item.media));
        }
    }

    /** Stay close to the newest audio (see START_S); called a few times a second. */
    keepLive() {
        const lead = this.lead;
        const stable = Date.now() - this.stableSince >= STABLE_S * 1000;
        if (lead > HARD_MAX_LEAD_S || (stable && lead > MAX_LEAD_S)) {
            console.debug(`Live stream: ${lead.toFixed(2)} s ahead, jumping to ${JUMP_LEAD_S} s`);
            this.skip(JUMP_LEAD_S);
            this.stableSince = Date.now();
        }
    }

    /** `count` samples (first channel) of what is heard now, or null. */
    samplesNow(count) {
        const position = this.position();
        if (position === null) return null;
        this.history.trim(position);
        return this.history.samplesAt(position, count);
    }

    setVolume(volume) {
        this.volume = volume;
        if (this.gain) this.gain.gain.value = volume;
    }

    /** Stop playing and close the connection; the AudioContext stays for the next start. */
    stop() {
        this.abort?.();
        for (const item of this.scheduled) {
            item.source.onended = null;
            try {
                item.source.stop();
            } catch {
                // never started
            }
        }
        this.reset();
    }

    close() {
        this.stop();
        this.context?.close?.();
        this.context = null;
    }
}
