import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { createLiveAudioActivityGate } from '../static/js/live-audio-vad.js';

describe('Live microphone activity gate', () => {
    it('discards sustained silence before audio encoding', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate(new Float32Array(128), 1000), 'silence');
        assert.equal(gate(new Float32Array(128), 2000), 'silence');
    });

    it('passes speech and retains a bounded trailing-silence window', () => {
        const gate = createLiveAudioActivityGate({ threshold: 0.01, hangoverMs: 500 });
        const speech = new Float32Array(128).fill(0.05);
        const silence = new Float32Array(128);
        assert.equal(gate(speech, 1000), 'speech');
        assert.equal(gate(silence, 1499), 'hangover');
        assert.equal(gate(silence, 1500), 'silence');
    });

    it('does not open for quiet background noise below the RMS threshold', () => {
        const gate = createLiveAudioActivityGate({ threshold: 0.01 });
        assert.equal(gate(new Float32Array(128).fill(0.002), 1000), 'silence');
    });

    it('treats non-finite samples as silence', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate([Number.NaN, Number.POSITIVE_INFINITY], 1000), 'silence');
    });

    it('uses safe defaults for invalid gate configuration', () => {
        const gate = createLiveAudioActivityGate({ threshold: Number.NaN, hangoverMs: -1 });
        assert.equal(gate(new Float32Array(128).fill(0.002), 1000), 'silence');
        assert.equal(gate(new Float32Array(128).fill(0.05), 1100), 'speech');
        assert.equal(gate(new Float32Array(128), 1999), 'hangover');
        assert.equal(gate(new Float32Array(128), 2000), 'silence');
    });

    it('rejects empty or invalid frames without changing state', () => {
        const gate = createLiveAudioActivityGate();
        assert.equal(gate([], 1000), 'silence');
        assert.equal(gate(new Float32Array(128).fill(0.1), Number.NaN), 'silence');
        assert.equal(gate(new Float32Array(128), 1001), 'silence');
    });
});


import { initLiveAudioStream } from '../static/js/audio.js';

describe('Live audio bridge integration', () => {
    it('does not send silence frames but sends speech and its silence tail', async () => {
        const previous = new Map();
        let base64Encodes = 0;
        class FakeRecognition {
            constructor() {
                this.processLocally = false;
                this.startCalls = 0;
                this.stopCalls = 0;
                FakeRecognition.instance = this;
            }
            start() { this.startCalls += 1; }
            stop() { this.stopCalls += 1; }
        }
        const install = (name, value) => {
            previous.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
            Object.defineProperty(globalThis, name, {
                configurable: true,
                writable: true,
                value
            });
        };
        let clock = 1000;

        class FakeNode {
            connect() {}
            disconnect() {}
        }
        class FakeProcessor extends FakeNode {
            onaudioprocess = null;
        }
        class FakeAudioContext {
            static processor;
            state = 'running';
            sampleRate = 48000;
            destination = new FakeNode();
            createMediaStreamSource() { return new FakeNode(); }
            createScriptProcessor() {
                FakeAudioContext.processor = new FakeProcessor();
                return FakeAudioContext.processor;
            }
            createGain() {
                const node = new FakeNode();
                node.gain = { value: 1 };
                return node;
            }
        }

        let trackStopCalls = 0;
        const stream = { getTracks: () => [{ stop() { trackStopCalls += 1; } }] };
        const socket = {
            readyState: 1,
            sent: [],
            sendAttempts: 0,
            failOnSendAttempt: 0,
            failAllSends: false,
            send(payload) {
                this.sendAttempts += 1;
                if (this.failAllSends || this.sendAttempts === this.failOnSendAttempt) {
                    this.failOnSendAttempt = 0;
                    throw new Error('simulated transient send failure');
                }
                this.sent.push(payload);
            }
        };

        install('navigator', { mediaDevices: { getUserMedia: async () => stream } });
        install('window', { AudioContext: FakeAudioContext, SpeechRecognition: FakeRecognition });
        install('WebSocket', { OPEN: 1 });
        install('performance', { now: () => clock });
        const nativeBtoa = globalThis.btoa.bind(globalThis);
        install('btoa', value => {
            base64Encodes += 1;
            return nativeBtoa(value);
        });

        try {
            const controller = await initLiveAudioStream(socket);
            const processor = FakeAudioContext.processor;
            const silence = new Float32Array(2048);
            const speech = new Float32Array(2048).fill(0.05);
            const process = samples => processor.onaudioprocess({
                inputBuffer: { getChannelData: () => samples }
            });

            process(silence);
            assert.equal(socket.sent.length, 0);
            assert.equal(base64Encodes, 0, 'silence must be filtered before Base64 encoding');
            assert.equal(FakeRecognition.instance.startCalls, 0, 'silence must not start local recognition');

            clock = 1100;
            process(speech);
            assert.equal(FakeRecognition.instance.startCalls, 1, 'voiced audio should start local recognition');
            assert.equal(socket.sent.length, 0, 'preflight audio remains buffered while local recognition is active');
            assert.equal(base64Encodes, 1, 'speech should be encoded once');

            clock = 1999;
            process(silence);
            assert.ok(base64Encodes > 1, 'the trailing silence window should be encoded');

            // A recognizer that ends after the speech tail flushes captured
            // audio to Gemini but must not restart during subsequent silence.
            socket.failOnSendAttempt = socket.sendAttempts + 2;
            FakeRecognition.instance.onend();
            assert.equal(FakeRecognition.instance.startCalls, 1);
            assert.equal(socket.sent.length, 1, 'the first chunk should stay delivered when the second send fails');

            // The next speech callback first retries the retained tail, then sends
            // the new speech frame. Older audio must stay ahead of newer audio.
            clock = 2000;
            process(speech);
            assert.equal(socket.sent.length, 2, 'the retained tail is retried while the new speech stays in preflight');
            const encodesAtHangoverEnd = base64Encodes;

            clock = 3001;
            process(silence);
            assert.equal(socket.sent.length, 2);
            assert.equal(base64Encodes, encodesAtHangoverEnd, 'silence after the hangover must not be encoded');
            assert.equal(FakeRecognition.instance.startCalls, 2, 'silence must not restart local recognition');

            clock = 3100;
            process(speech);
            assert.equal(FakeRecognition.instance.startCalls, 2, 'a running recognition pass must not be restarted');

            FakeRecognition.instance.onresult({
                resultIndex: 0,
                results: [{ 0: { transcript: 'bonjour' } }]
            });
            // The browser emits onend after the final result for this
            // non-continuous recognition session.
            FakeRecognition.instance.onend();
            controller.handleServerMessage({ type: 'audio_context_ready' });
            assert.equal(FakeRecognition.instance.startCalls, 2, 'server readiness must not restart recognition during silence');
            clock = 3200;
            process(silence);
            assert.equal(FakeRecognition.instance.startCalls, 2, 'silence after server readiness must stay gated');
            clock = 3300;
            process(speech);
            assert.equal(FakeRecognition.instance.startCalls, 3, 'a new voiced frame may start the next recognition pass');

            // If the server acknowledgement is lost during a socket outage,
            // reconnecting must release the stale preflight wait.
            FakeRecognition.instance.onresult({
                resultIndex: 0,
                results: [{ 0: { transcript: 'reconnexion' } }]
            });
            FakeRecognition.instance.onend();
            socket.readyState = 3;
            controller.handleSocketState('close');
            clock = 3350;
            process(speech);
            socket.readyState = 1;
            controller.handleSocketState('open');
            clock = 3360;
            process(speech);
            assert.equal(
                FakeRecognition.instance.startCalls,
                4,
                'a reconnected socket must not leave preflight waiting for a lost server acknowledgement'
            );

            // Persistent transport failures must not grow the fallback queue
            // beyond its configured 256-frame cap.
            clock = 3400;
            process(speech);
            socket.failAllSends = true;
            FakeRecognition.instance.onend();
            const sentBeforePersistentFailure = socket.sent.length;
            for (let frame = 0; frame < 300; frame++) {
                clock += 10;
                process(speech);
            }
            socket.failAllSends = false;
            clock += 10;
            process(speech);
            assert.equal(
                socket.sent.length - sentBeforePersistentFailure,
                256,
                'fallback queue must remain bounded at 256 frames during persistent send failures'
            );

            controller.stop();
            assert.equal(FakeRecognition.instance.stopCalls, 1);
            assert.equal(trackStopCalls, 1, 'stopping Live must release the microphone track');
            assert.equal(processor.onaudioprocess, null, 'stopping Live must detach the audio callback');
        } finally {
            for (const [name, descriptor] of previous) {
                if (descriptor) Object.defineProperty(globalThis, name, descriptor);
                else delete globalThis[name];
            }
        }
    });
});

describe('Live mobile turn boundaries', () => {
    it('waits for setup and sends exactly one end marker after each transmitted tail', async () => {
        const previous = new Map();
        const install = (name, value) => {
            previous.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
            Object.defineProperty(globalThis, name, { configurable: true, value });
        };
        let clock = 1000;
        let ready = false;
        let processor;
        const node = () => ({ connect() {}, disconnect() {} });
        const sent = [];
        const socket = { readyState: 1, send(payload) { sent.push(payload.action); return true; } };
        class AudioContext {
            state = 'running';
            sampleRate = 48000;
            destination = node();
            createMediaStreamSource() { return node(); }
            createScriptProcessor() { processor = node(); return processor; }
            createGain() { return { ...node(), gain: {} }; }
        }
        install('navigator', { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [] }) } });
        install('window', { AudioContext, navigator: { userAgent: 'Android' } });
        install('WebSocket', { OPEN: 1 });
        install('performance', { now: () => clock });
        try {
            // Load an independent instance, with no AudioContext from the desktop test.
            const { initLiveAudioStream: init } = await import('../static/js/audio.js?mobile');
            const controller = await init(socket, () => ready);
            const frame = (ms, amplitude) => {
                clock = ms;
                const samples = new Float32Array(2048).fill(amplitude);
                processor.onaudioprocess({ inputBuffer: { getChannelData: () => samples } });
            };
            frame(1000, 0.1);
            ready = true;
            frame(1001, 0);
            assert.deepEqual(sent, []);
            frame(1200, 0.1);
            frame(2050, 0);
            frame(2120, 0);
            frame(2500, 0);
            assert.deepEqual(sent, ['audio_chunk', 'audio_chunk', 'audio_stream_end']);
            assert.deepEqual(controller.timing.scheduled(2600, 2630), {
                voiceSpanMs: 0, tailMs: 920, responseMs: 480, queueMs: 30, estimatedMs: 1430
            });
            frame(3000, 0.1);
            frame(4000, 0);
            assert.deepEqual(sent.slice(3), ['audio_chunk', 'audio_stream_end']);
            frame(4050, 0.1);
            controller.handleSocketState('close');
            controller.handleSocketState('open');
            frame(5100, 0);
            assert.equal(controller.timing.scheduled(5200, 5230), null);
            assert.equal(sent.at(-1), 'audio_chunk');
            controller.stop();
        } finally {
            for (const [name, descriptor] of previous) {
                if (descriptor) Object.defineProperty(globalThis, name, descriptor);
                else delete globalThis[name];
            }
        }
    });
});

import { createTurnTiming } from '../static/js/audio.js';

it('separates voice span, end marker, first playable packet and output queue', () => {
    const clock = createTurnTiming();
    clock.voice(0);
    clock.voice(2000);
    clock.flushed(2900);
    assert.deepEqual(clock.scheduled(3500, 3540), {
        voiceSpanMs: 2000, tailMs: 900, responseMs: 600, queueMs: 40, estimatedMs: 1540
    });
    assert.equal(clock.scheduled(3600, 3640), null);
    clock.voice(4000);
    assert.equal(clock.scheduled(4200, 4240), null);
    clock.flushed(4900);
    clock.voice(4950);
    assert.equal(clock.scheduled(5000, 5050), null);
    clock.reset();
    clock.voice(6000);
    clock.flushed(6900);
    clock.reset();
    assert.equal(clock.scheduled(7200, 7240), null);
});
