import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { createLiveAudioActivityGate } from '../static/js/live-audio-vad.js';

describe('Live microphone activity gate', () => {
    it('discards sustained silence before audio encoding', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate(new Float32Array(128), 1000), false);
        assert.equal(gate(new Float32Array(128), 2000), false);
    });

    it('passes speech and retains a bounded trailing-silence window', () => {
        const gate = createLiveAudioActivityGate({ threshold: 0.01, hangoverMs: 500 });
        const speech = new Float32Array(128).fill(0.05);
        const silence = new Float32Array(128);
        assert.equal(gate(speech, 1000), true);
        assert.equal(gate(silence, 1499), true);
        assert.equal(gate(silence, 1500), false);
    });

    it('does not open for quiet background noise below the RMS threshold', () => {
        const gate = createLiveAudioActivityGate({ threshold: 0.01 });
        assert.equal(gate(new Float32Array(128).fill(0.002), 1000), false);
    });

    it('treats non-finite samples as silence', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate([Number.NaN, Number.POSITIVE_INFINITY], 1000), false);
    });

    it('uses safe defaults for invalid gate configuration', () => {
        const gate = createLiveAudioActivityGate({ threshold: Number.NaN, hangoverMs: -1 });
        assert.equal(gate(new Float32Array(128).fill(0.002), 1000), false);
        assert.equal(gate(new Float32Array(128).fill(0.05), 1100), true);
        assert.equal(gate(new Float32Array(128), 1599), true);
        assert.equal(gate(new Float32Array(128), 1600), false);
    });

    it('rejects empty or invalid frames without changing state', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate([], 1000), false);
        assert.equal(gate(new Float32Array(128).fill(0.1), Number.NaN), false);
        assert.equal(gate(new Float32Array(128), 1001), false);
    });
});
