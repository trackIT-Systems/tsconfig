/**
 * The spectrum of the live stream at the moment heard: the decoded audio kept by its time in
 * the stream (`SampleHistory`), and the levels of bands of it (`bandLevels()`).
 */

/** Decoded audio kept behind what is heard (s). */
const KEEP_S = 3;
/** Blocks further apart than this are a gap (s). */
const GAP_S = 0.03;

export const FFT_SIZE = 1024;

/** In-place radix-2 FFT of `re`/`im` (length a power of two). */
function fft(re, im) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) {
        let bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            [re[i], re[j]] = [re[j], re[i]];
            [im[i], im[j]] = [im[j], im[i]];
        }
    }
    for (let size = 2; size <= n; size <<= 1) {
        const step = (-2 * Math.PI) / size;
        for (let start = 0; start < n; start += size) {
            for (let k = 0; k < size / 2; k++) {
                const cos = Math.cos(step * k);
                const sin = Math.sin(step * k);
                const a = start + k;
                const b = a + size / 2;
                const tre = re[b] * cos - im[b] * sin;
                const tim = re[b] * sin + im[b] * cos;
                re[b] = re[a] - tre;
                im[b] = im[a] - tim;
                re[a] += tre;
                im[a] += tim;
            }
        }
    }
}

/**
 * The level of `count` bands of `samples` at `rate` (dB, the loudest bin of each band), spaced
 * evenly on a log scale from `low` Hz to `high` Hz (at most half the rate), as the ear hears them.
 */
export function bandLevels(samples, rate, count, low = 100, high = 16000) {
    const n = samples.length;
    const re = new Float64Array(n);
    const im = new Float64Array(n);
    for (let i = 0; i < n; i++) re[i] = samples[i] * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (n - 1))); // Hann
    fft(re, im);
    const top = Math.min(high, rate / 2);
    const levels = new Array(count);
    for (let band = 0; band < count; band++) {
        const from = Math.max(1, Math.floor((low * (top / low) ** (band / count) * n) / rate));
        const to = Math.max(from + 1, Math.floor((low * (top / low) ** ((band + 1) / count) * n) / rate));
        let peak = 0;
        for (let bin = from; bin < to && bin < n / 2; bin++) peak = Math.max(peak, re[bin] * re[bin] + im[bin] * im[bin]);
        levels[band] = 10 * Math.log10(peak / ((n / 4) ** 2) + 1e-12); // 0 dB: a full-scale sine
    }
    return levels;
}

/** Decoded audio (one channel) by its time in the stream, for the spectrum of what is heard. */
export class SampleHistory {
    constructor() {
        this.blocks = []; // [{start, rate, data}], in order
    }

    /** `data` at `rate`, starting at `start` (s) in the stream. */
    add(start, rate, data) {
        this.blocks.push({ start, rate, data });
    }

    /** `count` samples from `time` (s), or null if they are not there (yet, or any more). */
    samplesAt(time, count) {
        const out = new Float32Array(count);
        let filled = 0;
        let at = time; // where the samples still missing start (s)
        for (const block of this.blocks) {
            if (block.start + block.data.length / block.rate <= at) continue;
            let from = Math.round((at - block.start) * block.rate);
            if (from < 0) {
                if (-from > block.rate * GAP_S) return null; // a block is missing
                from = 0;
            }
            const part = block.data.subarray(from, from + count - filled);
            out.set(part, filled);
            filled += part.length;
            at = block.start + (from + part.length) / block.rate;
            if (filled >= count) return out;
        }
        return null;
    }

    /** Forget what was heard more than KEEP_S ago. */
    trim(time) {
        this.blocks = this.blocks.filter(block => block.start + block.data.length / block.rate > time - KEEP_S);
    }
}
