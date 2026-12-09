// The spectrum of the live stream: the FFT's bands, and decoded audio kept by its time.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { SampleHistory, bandLevels } from '../../app/static/js/utils/streamSpectrum.js';

test('bandLevels puts a tone into its band, about 0 dB at full scale', () => {
    const rate = 48000;
    const tone = new Float32Array(1024).map((_, i) => Math.sin((2 * Math.PI * 1000 * i) / rate));
    const levels = bandLevels(tone, rate, 24);
    const loudest = levels.indexOf(Math.max(...levels));
    // 24 log bands from 100 Hz to 16 kHz: 1 kHz is in band 10 or 11
    assert.ok(loudest === 10 || loudest === 11, `band ${loudest}`);
    assert.ok(Math.abs(levels[loudest]) < 3, `${levels[loudest]} dB`);
    assert.ok(levels[0] < -40 && levels[23] < -40, 'far bands are quiet');
});

test('SampleHistory finds samples by time, across blocks, and forgets the old', () => {
    const history = new SampleHistory();
    const block = value => new Float32Array(960).fill(value); // 20 ms at 48 kHz
    history.add(0, 48000, block(1));
    history.add(0.02, 48000, block(2));
    history.add(0.04, 48000, block(3));
    assert.equal(history.samplesAt(0, 960)[0], 1);
    const across = history.samplesAt(0.03, 960);
    assert.equal(across[0], 2);
    assert.equal(across.at(-1), 3, 'samples across two blocks');
    assert.equal(history.samplesAt(0.05, 960), null, 'not there yet');
    history.add(0.1, 48000, block(4)); // 40 ms missing before it
    assert.equal(history.samplesAt(0.06, 960), null, 'a gap (40 ms: more than blocks decoded one by one leave)');
    history.trim(10);
    assert.equal(history.samplesAt(0, 960), null, 'forgotten');
});
