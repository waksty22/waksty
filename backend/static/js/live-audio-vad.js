'use strict';

const DEFAULT_RMS_THRESHOLD = 0.008;
const DEFAULT_HANGOVER_MS = 500;

/**
 * Return a stateful microphone activity gate. Active speech frames and a short
 * trailing-silence window pass through; sustained silence is discarded before
 * resampling and Base64 encoding.
 */
export function createLiveAudioActivityGate({
    threshold = DEFAULT_RMS_THRESHOLD,
    hangoverMs = DEFAULT_HANGOVER_MS
} = {}) {
    let activeUntil = 0;

    return function shouldTransmitAudioFrame(samples, nowMs) {
        if (!samples || !samples.length || !Number.isFinite(nowMs)) return false;

        let sumSquares = 0;
        for (let i = 0; i < samples.length; i++) {
            const sample = Number(samples[i]) || 0;
            sumSquares += sample * sample;
        }
        const rms = Math.sqrt(sumSquares / samples.length);
        if (rms >= threshold) activeUntil = nowMs + hangoverMs;
        return nowMs < activeUntil;
    };
}
