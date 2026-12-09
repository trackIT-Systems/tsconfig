// The Opus player: blocks scheduled one after the other on the context's clock, starting once
// enough is there, again after running dry; jumps; where what is heard is.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { OPUS_RATE, OpusStreamPlayer, opusPlaybackSupported } from '../../app/static/js/utils/opusStreamPlayer.js';

/** An AudioContext whose clock the test sets; sources record when and from where they play. */
function fakeContext() {
    const context = {
        currentTime: 0,
        outputLatency: 0,
        sources: [],
        createBufferSource() {
            const source = {
                connect() {},
                start(when, offset = 0) { Object.assign(source, { when, offset, started: true }); },
                stop() { source.stopped = true; },
            };
            context.sources.push(source);
            return source;
        },
    };
    return context;
}

/** A decoded block of `seconds` (the buffer the player schedules). */
function buffer(seconds, value = 0.1) {
    const data = new Float32Array(Math.round(seconds * OPUS_RATE)).fill(value);
    return { duration: seconds, sampleRate: OPUS_RATE, getChannelData: () => data };
}

function player() {
    const events = [];
    const p = new OpusStreamPlayer({ startS: 0.3, lagMs: 150, onPlaying: () => events.push('playing'), onWaiting: () => events.push('waiting') });
    p.context = fakeContext();
    p.gain = {};
    return { p, events };
}

test('collects until startS, then schedules the blocks back to back', () => {
    const { p, events } = player();
    p.schedule(buffer(0.2), 0);
    assert.equal(p.context.sources.length, 0, '0.2 s: not enough yet');
    assert.ok(Math.abs(p.lead - 0.2) < 1e-9);
    p.schedule(buffer(0.2), 0.2);
    assert.deepEqual(events, ['playing']);
    const [a, b] = p.context.sources;
    assert.ok(Math.abs(a.when - 0.03) < 1e-9, 'just after now');
    assert.ok(Math.abs(b.when - 0.23) < 1e-9, 'right after the first: no gap');
    p.schedule(buffer(0.1), 0.4);
    assert.ok(Math.abs(p.context.sources[2].when - 0.43) < 1e-9);
    p.context.currentTime = 0.13;
    assert.ok(Math.abs(p.lead - 0.4) < 1e-9, 'scheduled ahead of now');
});

test('where what is heard is, and when it was captured', () => {
    const { p } = player();
    p.schedule(buffer(0.4), 1.0); // the stream from 1.0 s on
    p.context.currentTime = 0.13;
    p.context.outputLatency = 0.02;
    assert.ok(Math.abs(p.position() - 1.08) < 1e-9, '0.1 s into the block, less the output latency');
    p.anchor(1_000_000, 1.4); // the block ending at 1.4 s came at 1 000 000 ms
    assert.ok(Math.abs(p.heardMs() - (1_000_000 - 150 - 1400 + 1080)) < 1e-6);
});

test('runs dry when a block comes too late, and starts again with startS', () => {
    const { p, events } = player();
    p.schedule(buffer(0.3), 0);
    p.context.currentTime = 0.5; // all played, nothing new
    p.schedule(buffer(0.1), 0.3);
    assert.deepEqual(events, ['playing', 'waiting']);
    assert.equal(p.position(), null, 'nothing heard while waiting');
    p.schedule(buffer(0.2), 0.4);
    assert.deepEqual(events, ['playing', 'waiting', 'playing']);
    const last = p.context.sources.at(-1);
    assert.ok(Math.abs(last.when - 0.63) < 1e-9);
});

test('skip keeps only the newest audio: older blocks stop, the rest plays from the cut', () => {
    const { p } = player();
    p.schedule(buffer(0.5), 0);
    p.schedule(buffer(0.5), 0.5);
    p.schedule(buffer(0.5), 1.0); // 1.5 s ahead
    const before = [...p.context.sources];
    p.skip(0.3);
    assert.ok(before.every(source => source.stopped), 'what was scheduled is stopped');
    const again = p.context.sources.slice(before.length);
    assert.equal(again.length, 1, 'only the last block reaches into the newest 0.3 s');
    assert.ok(Math.abs(again[0].offset - 0.2) < 1e-9, 'from 1.2 s on: 0.2 s into it');
    assert.ok(Math.abs(p.lead - 0.33) < 1e-9);
});

test('stop stops what is scheduled and forgets it', () => {
    const { p } = player();
    p.schedule(buffer(0.4), 0);
    p.stop();
    assert.ok(p.context.sources.every(source => source.stopped));
    assert.equal(p.lead, 0);
    assert.equal(p.position(), null);
});

test('opusPlaybackSupported: decodes a tiny Ogg Opus file; at most two channels', async t => {
    assert.equal(await opusPlaybackSupported(2), false, 'not in Node');
    const saved = { OfflineAudioContext: globalThis.OfflineAudioContext, AudioContext: globalThis.AudioContext };
    t.after(() => Object.assign(globalThis, saved));
    let probe = null;
    globalThis.AudioContext = class {};
    globalThis.OfflineAudioContext = class {
        decodeAudioData(data) {
            probe = new Uint8Array(data);
            return Promise.resolve({ length: 960 });
        }
    };
    assert.equal(await opusPlaybackSupported(2), true);
    assert.equal(String.fromCharCode(...probe.subarray(0, 4)), 'OggS');
    assert.equal(await opusPlaybackSupported(4), false);
    globalThis.OfflineAudioContext = class { decodeAudioData() { return Promise.reject(new Error('no Opus')); } };
    assert.equal(await opusPlaybackSupported(2), false);
});
