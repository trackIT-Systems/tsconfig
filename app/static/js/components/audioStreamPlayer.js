import { compose } from '../mixins/compose.js';
import { lifecycleMixin } from '../mixins/lifecycleMixin.js';
import { serverModeMixin } from '../mixins/serverModeMixin.js';
import { OPUS_RATE, OpusStreamPlayer, START_S, opusPlaybackSupported } from '../utils/opusStreamPlayer.js';
import { FFT_SIZE, bandLevels } from '../utils/streamSpectrum.js';

const MP3_URL = '/stream.mp3';
const OPUS_URL = '/stream.opus';

/** How often the delay, data rate and listening time are updated (ms), and how far the rate looks back. */
const STATS_MS = 250;
const RATE_WINDOW_MS = 4000;

/** The sample rates soundscapepipe can encode MP3 at: the highest that divides the input's. */
const MP3_RATES = [48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000];

const VOLUME_KEY = 'tsconfig.streamVolume';

/**
 * The spectrum's scale: fixed, 0 dBFS (a full-scale sine) at the top, SPECTRUM_FLOOR_DB at the
 * bottom. A bar is the loudest FFT bin of its band, so broadband noise shows well below its level.
 */
export const SPECTRUM_FLOOR_DB = -60;
const SPECTRUM_BAR_PX = 7; // the width of a bar and its gap: as many bars as fit
const SPECTRUM_FALL_S = 1.5; // bar heights per second a bar falls
const SPECTRUM_MAX_PX = 2048; // the most canvas pixels across
const SPECTRUM_MAX_BARS = 96;

/** The height of a bar (0..1) for a band's level (dBFS), on the fixed scale. */
export function barHeight(level) {
    return Math.min(1, Math.max(0, (level - SPECTRUM_FLOOR_DB) / -SPECTRUM_FLOOR_DB));
}

/**
 * Draw `heights` (0..1) as bars over the canvas' displayed width, at the screen's resolution;
 * empty: a flat grey line of as many bars as fit (idle). Returns how many bars fit.
 */
function drawBars(canvas, heights) {
    const ratio = globalThis.devicePixelRatio || 1;
    // Capped: a canvas without a CSS size is as wide as its pixels, and would double each frame
    const width = Math.min(Math.round(canvas.clientWidth * ratio), SPECTRUM_MAX_PX);
    const height = Math.min(Math.round(canvas.clientHeight * ratio), SPECTRUM_MAX_PX / 8);
    if (!width || !height) return 0;
    if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
    }
    const count = Math.min(SPECTRUM_MAX_BARS, Math.max(8, Math.floor(width / ratio / SPECTRUM_BAR_PX)));
    const context = canvas.getContext('2d');
    context.clearRect(0, 0, width, height);
    const style = getComputedStyle(canvas);
    // Playing: the canvas' colour (text-primary); idle: Bootstrap's muted grey
    context.fillStyle = heights.length > 0 ? style.color : style.getPropertyValue('--bs-secondary-color') || style.color;
    const barWidth = width / count;
    const gap = Math.max(1, Math.round(ratio * 1.5));
    for (let bar = 0; bar < count; bar++) {
        const barHeight = Math.max(ratio, (heights[bar] ?? 0) * height);
        context.fillRect(Math.round(bar * barWidth), height - barHeight, Math.round(barWidth) - gap, barHeight);
    }
    return count;
}

/** The lengths of the samples to download (s), and their formats, as the backend accepts them. */
const SAMPLE_SECONDS = [10, 30, 60];
const SAMPLE_FORMATS = ['wav', 'flac'];

const BYTES_PER_SAMPLE = { S16_LE: 2, S24_LE: 3, S32_LE: 4 };

/** The player that plays now: only one at a time (status page, settings, Live tab). */
let active = null;

/**
 * When the audio heard now was captured (ms since the epoch, this browser's clock), or null
 * when no player plays (or the MP3 fallback does: it does not know).
 */
export function heardTime() {
    return active ? active.heardMs() : null;
}

/** The rate soundscapepipe streams MP3 at for an input of `sampleRate` Hz, or null. */
export function mp3Rate(sampleRate) {
    const rate = Number(sampleRate);
    return rate ? MP3_RATES.find(candidate => rate % candidate === 0) ?? null : null;
}

/** "12 MB": the size of a WAV sample of `seconds` at the configured rate, channels and format; '' if unknown. */
export function sampleSizeText(seconds, config) {
    const rate = Number(config?.sample_rate);
    const channels = Number(config?.channels ?? 1);
    const bytes = BYTES_PER_SAMPLE[String(config?.audio_format ?? 'S16_LE').toUpperCase()];
    if (!rate || !channels || !bytes) return '';
    const megabytes = (seconds * rate * channels * bytes) / 1e6;
    return megabytes < 10 ? `${megabytes.toFixed(1)} MB` : `${Math.round(megabytes)} MB`;
}

/** "30 s", "5 min". */
export function sampleLengthText(seconds) {
    return seconds < 60 ? `${seconds} s` : `${seconds / 60} min`;
}

/** "1:05": minutes and seconds. */
function formatDuration(seconds) {
    const whole = Math.floor(seconds);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

function savedVolume() {
    try {
        const volume = Number(globalThis.localStorage?.getItem(VOLUME_KEY));
        return volume > 0 && volume <= 1 ? volume : 1;
    } catch {
        return 1;
    }
}

/**
 * The live audio player of soundscapepipe, on the status page, in the soundscapepipe settings
 * and on the Live tab (`partials/audio_stream_player.html`): a play/pause button, the state,
 * the delay and data rate, the spectrum, a volume control and the "Sample" menu.
 *
 * It plays the Opus stream (`OpusStreamPlayer`: decoded and scheduled by us, about 0.5 s behind,
 * over plain HTTP too). A browser that cannot decode Ogg Opus, or a soundscapepipe without
 * `/stream.opus`, gets the MP3 stream in the (hidden) `<audio>` element instead: as the browser
 * buffers it, without the spectrum or the delay. Pause closes the connection, so a forgotten tab
 * does not keep it (and its bandwidth) open. Every 5 s it checks whether the stream is up.
 *
 * @param {() => boolean} serviceInactive - Whether the soundscapepipe unit is
 *     known to be inactive; there is no stream then, so it is not asked for one.
 *     The template passes a closure over its own scope.
 */
export function audioStreamPlayer(serviceInactive = () => false) {
    // Kept out of the component's data: Alpine would wrap them in proxies
    let opusSupported = false; // this browser decodes Ogg Opus, and soundscapepipe sends it
    let opusPlayer = null; // OpusStreamPlayer: kept, with its AudioContext, from the first start on
    let usingOpus = false; // the current playback is Opus (else the MP3 fallback)
    let timing = null; // {pressed, firstByte}: performance.now() of each step, for the console
    let received = []; // [time, bytes] of the last RATE_WINDOW_MS
    let statsTimer = null;
    let startedAt = null;
    let frame = null; // the spectrum's animation frame

    return compose(lifecycleMixin(), serverModeMixin(), {
        streamAvailable: false,
        checkingStream: true,
        state: 'idle', // idle | connecting | playing | buffering | failed
        delayMs: null, // how long after capture the audio is heard (estimated)
        kbps: null, // the stream's data rate
        listenedS: 0,
        volume: savedVolume(),
        config: null, // soundscapepipe.yml: the stream's format and the samples' sizes
        opus: false, // plays Opus (else MP3)
        lengths: SAMPLE_SECONDS,
        spectrumShown: false, // with Opus: bars of the spectrum

        init() {
            if (this.serverMode) return; // no stream on the server
            this.checkStreamAvailability(true, true);
            // Periodic checks do not show the "checking" state, to avoid flicker
            this.every(5000, () => this.checkStreamAvailability(false, false));
            this.loadConfig();
            // The element's x-ref is only known once Alpine went through the children
            const setup = () => {
                const audio = this.$refs?.audioPlayer;
                if (!audio || this.destroyed) return;
                // The MP3 fallback's events; paused from outside (media keys) or ended: stop
                this.listen(audio, 'playing', () => !usingOpus && this.handlePlaying());
                this.listen(audio, 'waiting', () => !usingOpus && this.handleWaiting());
                this.listen(audio, 'pause', () => !usingOpus && this.isOn && this.stop());
                this.listen(audio, 'ended', () => !usingOpus && this.isOn && this.stop());
                this.listen(audio, 'error', () => !usingOpus && this.isOn && this.fail(audio.error?.message ?? 'media error'));
                const canvas = this.$refs.spectrum;
                if (canvas && globalThis.ResizeObserver) {
                    // The flat line while idle, once the canvas has a size and whenever it changes
                    const observer = new ResizeObserver(() => this.drawIdle());
                    observer.observe(canvas);
                    this.onDestroy(() => observer.disconnect());
                }
            };
            if (this.$nextTick) this.$nextTick(setup);
            else setup();
            this.onDestroy(() => {
                this.stop();
                opusPlayer?.close();
            });
        },

        async loadConfig() {
            try {
                const response = await fetch('/api/soundscapepipe');
                if (response.ok) this.config = await response.json();
            } catch {
                this.config = null; // the player works without it
            }
            await this.checkOpus();
        },

        /** Opus, if the browser decodes it and soundscapepipe sends it (older ones do not). */
        async checkOpus() {
            if (!(await opusPlaybackSupported(Number(this.config?.channels) || 2))) return;
            try {
                opusSupported = (await fetch(OPUS_URL, { method: 'HEAD', cache: 'no-cache' })).ok;
            } catch {
                opusSupported = false;
            }
            this.opus = opusSupported;
            this.spectrumShown = opusSupported && Boolean(globalThis.requestAnimationFrame);
        },

        /**
         * @param {boolean} force - Ask even if the service is known to be inactive
         * @param {boolean} showChecking - Show the "checking" state meanwhile
         */
        async checkStreamAvailability(force = false, showChecking = true) {
            if (!force && serviceInactive()) {
                this.streamAvailable = false;
                this.checkingStream = false;
                return;
            }
            if (showChecking) this.checkingStream = true;
            try {
                this.streamAvailable = (await fetch(MP3_URL, { method: 'HEAD', cache: 'no-cache' })).ok;
            } catch {
                this.streamAvailable = false;
            }
            this.checkingStream = false;
        },

        get serviceInactive() {
            return serviceInactive();
        },

        get canPlay() {
            return this.streamAvailable && !serviceInactive();
        },

        /** Connecting or playing. */
        get isOn() {
            return this.state === 'connecting' || this.state === 'playing' || this.state === 'buffering';
        },

        toggle() {
            if (this.isOn) this.stop();
            else this.start();
        },

        /** Connect and play; called from the button's click, so the browser lets it play. */
        start() {
            const audio = this.$refs?.audioPlayer;
            if (!audio) return;
            if (active && active !== this) active.stop();
            active = this;
            this.state = 'connecting';
            timing = { pressed: performance.now(), firstByte: null };
            received = [];
            startedAt = Date.now();
            this.listenedS = 0;
            usingOpus = opusSupported;
            if (usingOpus) {
                opusPlayer ??= new OpusStreamPlayer({
                    onPlaying: () => this.handlePlaying(),
                    onWaiting: () => this.handleWaiting(),
                    onData: bytes => {
                        if (timing && timing.firstByte === null) timing.firstByte = performance.now();
                        received.push([Date.now(), bytes]);
                    },
                    onFailed: error => this.isOn && this.fail(error?.message ?? String(error)),
                });
                // START_S of older audio at once (the burst): playing starts with that much ahead
                opusPlayer.options.url = `${OPUS_URL}?burst=${START_S}&t=${Date.now()}`;
                opusPlayer.setVolume(this.volume);
                opusPlayer.start();
                this.startSpectrum();
            } else {
                audio.volume = this.volume;
                audio.src = `${MP3_URL}?t=${Date.now()}`;
                audio.play()?.catch?.(error => {
                    if (error?.name !== 'AbortError' && this.isOn) this.fail(error?.message ?? String(error));
                });
            }
            statsTimer = setInterval(() => this.updateStats(), STATS_MS);
        },

        /** Stop playing and close the connection. */
        stop() {
            if (active === this) active = null;
            const wasOn = this.isOn;
            this.state = 'idle'; // before pause(): its event must not stop again
            if (usingOpus) opusPlayer?.stop();
            usingOpus = false;
            clearInterval(statsTimer);
            statsTimer = null;
            if (frame !== null) globalThis.cancelAnimationFrame?.(frame);
            frame = null;
            this.drawIdle();
            this.delayMs = null;
            this.kbps = null;
            const audio = this.$refs?.audioPlayer;
            if (audio && wasOn && audio.getAttribute?.('src') !== null) {
                audio.pause();
                audio.removeAttribute('src');
                audio.load?.();
            }
        },

        fail(message) {
            console.warn('Live stream stopped:', message);
            this.stop();
            this.state = 'failed';
            this.checkStreamAvailability(true, false);
        },

        /** Sound (again), with the timing of the first sound for the console. */
        handlePlaying() {
            if (!this.isOn) return;
            this.state = 'playing';
            const ahead = usingOpus ? `, ${opusPlayer.lead.toFixed(2)} s ahead` : '';
            if (timing) {
                const firstByte = timing.firstByte === null ? '–' : `${Math.round(timing.firstByte - timing.pressed)} ms`;
                console.debug(`Live stream (${usingOpus ? 'Opus' : 'MP3'}): first byte after ${firstByte}, playing after ${Math.round(performance.now() - timing.pressed)} ms${ahead}`);
                timing = null;
            } else {
                console.debug(`Live stream: playing again${ahead}`);
            }
        },

        handleWaiting() {
            if (!this.isOn) return;
            console.debug('Live stream: waiting for audio');
            this.state = 'buffering';
        },

        /** The spectrum while nothing plays: a flat line. */
        drawIdle() {
            const canvas = this.$refs?.spectrum;
            if (canvas && this.spectrumShown && frame === null) drawBars(canvas, []);
        },

        /** Draw the spectrum of what is heard (Opus only), on the fixed scale (`barHeight()`). */
        startSpectrum() {
            const canvas = this.$refs?.spectrum;
            if (!canvas || !this.spectrumShown) return;
            let heights = [];
            let count = 0;
            let last = performance.now();
            const draw = now => {
                frame = globalThis.requestAnimationFrame(draw);
                const elapsed = (now - last) / 1000;
                last = now;
                const samples = !this.isOn || count === 0 ? null : opusPlayer?.samplesNow(FFT_SIZE);
                const levels = samples ? bandLevels(samples, OPUS_RATE, count) : [];
                if (heights.length !== count) heights = new Array(count).fill(0);
                // Rise at once, fall slowly, like a level meter
                heights = heights.map((h, bar) => Math.max(levels[bar] === undefined ? 0 : barHeight(levels[bar]), h - SPECTRUM_FALL_S * elapsed));
                count = drawBars(canvas, heights);
            };
            frame = globalThis.requestAnimationFrame(draw);
        },

        updateStats() {
            if (usingOpus) opusPlayer?.keepLive();
            const now = Date.now();
            const heard = this.heardMs();
            this.delayMs = heard === null ? null : Math.max(0, now - heard);
            received = received.filter(([time]) => time > now - RATE_WINDOW_MS);
            const span = Math.min(RATE_WINDOW_MS, now - startedAt);
            const bytes = received.reduce((sum, [, n]) => sum + n, 0);
            this.kbps = usingOpus && span > 1000 ? (bytes * 8) / span : null;
            this.listenedS = startedAt === null ? 0 : (now - startedAt) / 1000;
        },

        /** When the audio heard now was captured (ms, this browser's clock), or null. */
        heardMs() {
            return usingOpus ? opusPlayer?.heardMs() ?? null : null;
        },

        setVolume(value) {
            this.volume = Number(value);
            const audio = this.$refs?.audioPlayer;
            if (audio) audio.volume = this.volume;
            opusPlayer?.setVolume(this.volume);
            try {
                globalThis.localStorage?.setItem(VOLUME_KEY, String(this.volume));
            } catch {
                // only a convenience
            }
        },

        get volumeIcon() {
            if (this.volume === 0) return 'fa-volume-xmark';
            return this.volume < 0.5 ? 'fa-volume-low' : 'fa-volume-high';
        },

        toggleMute() {
            this.setVolume(this.volume === 0 ? 1 : 0);
        },

        // --- what the template shows ------------------------------------------------

        get badgeText() {
            switch (this.state) {
                case 'connecting': return 'Connecting';
                case 'playing': return 'Live';
                case 'buffering': return 'Buffering';
                case 'failed': return 'Failed';
                default:
                    if (serviceInactive()) return 'Inactive';
                    if (this.checkingStream) return 'Checking';
                    return this.streamAvailable ? 'Ready' : 'Unavailable';
            }
        },

        get badgeClass() {
            switch (this.state) {
                case 'playing': return 'text-bg-success';
                case 'connecting':
                case 'buffering': return 'text-bg-warning';
                case 'failed': return 'text-bg-danger';
                default:
                    if (serviceInactive()) return 'text-bg-secondary';
                    if (this.checkingStream) return 'text-bg-warning';
                    return this.streamAvailable ? 'text-bg-secondary' : 'text-bg-danger';
            }
        },

        /** "Delay ≈ 0.5 s · 96 kbit/s · 1:05" while it plays. */
        get infoText() {
            if (!this.isOn) return '';
            return [
                this.delayMs === null ? null : `Delay ≈ ${(this.delayMs / 1000).toFixed(1)} s`,
                this.kbps === null ? null : `${Math.round(this.kbps)} kbit/s`,
                formatDuration(this.listenedS),
            ].filter(Boolean).join(' · ');
        },

        /** What the stream is: "Opus, 48 kHz (input 384 kHz: the audible band only)". */
        get formatText() {
            const input = Number(this.config?.sample_rate);
            const codec = this.opus ? 'Opus' : 'MP3';
            const rate = this.opus ? (input && input % OPUS_RATE === 0 ? OPUS_RATE : null) : mp3Rate(input);
            if (!rate) return codec;
            const text = `${codec}, ${rate / 1000} kHz`;
            return input > rate ? `${text} (input ${input / 1000} kHz: the audible band only)` : text;
        },

        /** Only when there is something wrong. */
        get hintText() {
            if (serviceInactive()) return 'The stream needs the soundscapepipe service to be running.';
            if (!this.streamAvailable && !this.checkingStream) return 'The stream is not available. Check that soundscapepipe is configured and running.';
            return '';
        },

        sampleHref(seconds) {
            return `/api/soundscapepipe/sample?seconds=${seconds}`;
        },

        /** The format soundscapepipe records in (`soundfile_format`): the samples' too. */
        get sampleFormat() {
            return String(this.config?.soundfile_format ?? 'flac').toLowerCase();
        },

        get sampleSupported() {
            return SAMPLE_FORMATS.includes(this.sampleFormat);
        },

        get sampleTitle() {
            return this.sampleSupported
                ? `A ${this.sampleFormat.toUpperCase()} file of the live audio from the moment you click, at the full sample rate`
                : `No samples in ${this.sampleFormat.toUpperCase()}, the format soundscapepipe records in: only WAV or FLAC`;
        },

        /** "10 s (15 MB)"; FLAC compresses by what it hears, so its size is at most that. */
        sampleLabel(seconds) {
            const size = sampleSizeText(seconds, this.config);
            if (!size) return sampleLengthText(seconds);
            return `${sampleLengthText(seconds)} (${this.sampleFormat === 'wav' ? '' : 'up to '}${size})`;
        },
    });
}
