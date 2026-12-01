'use strict';

const DEFAULT_RMS_THRESHOLD = 0.008;
const DEFAULT_HANGOVER_MS = 900;

/**
 * Return a stateful microphone activity gate. Active speech frames and a short
 * trailing-silence window pass through; sustained silence is discarded before
 * resampling and Base64 encoding.
 */
export function createLiveAudioActivityGate({
    threshold = DEFAULT_RMS_THRESHOLD,
    hangoverMs = DEFAULT_HANGOVER_MS
} = {}) {
    const safeThreshold = Number.isFinite(threshold) && threshold >= 0
        ? threshold
        : DEFAULT_RMS_THRESHOLD;
    const safeHangoverMs = Number.isFinite(hangoverMs) && hangoverMs >= 0
        ? hangoverMs
        : DEFAULT_HANGOVER_MS;
    let activeUntil = 0;

    return function shouldTransmitAudioFrame(samples, nowMs) {
        if (!samples || !samples.length || !Number.isFinite(nowMs)) return 'silence';

        let sumSquares = 0;
        for (let i = 0; i < samples.length; i++) {
            const rawSample = Number(samples[i]);
            const sample = Number.isFinite(rawSample) ? rawSample : 0;
            sumSquares += sample * sample;
        }
        const rms = Math.sqrt(sumSquares / samples.length);
        if (rms >= safeThreshold) {
            activeUntil = nowMs + safeHangoverMs;
            return 'speech';
        }
        return nowMs < activeUntil ? 'hangover' : 'silence';
    };
}
