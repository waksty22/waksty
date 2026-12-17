import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const load = async name => (await readFile(new URL('../static/js/' + name, import.meta.url), 'utf8'))
    .replace(/^import .*;$/gm, '').replace(/^export /gm, '');
const app = await load('app.js');
const audio = await load('audio.js');

function pending() {
    let resolve;
    const promise = new Promise(done => { resolve = done; });
    return { promise, resolve };
}

function browser() {
    const events = {};
    const nodes = Object.fromEntries(['token', 'tokenMobile', 'tokenMemory', 'camera', 'visionOut',
        'liveBtn', 'liveStatus', 'locationStatus', 'visionObservationId'].map(id => [id, { value: '' }]));
    const calls = [], watches = [], streams = [], sockets = [];
    const permissions = pending(), session = pending(), analysis = pending();
    const video = { stopped: false, stop() { this.stopped = true; } };
    const register = (name, callback) => { events[name] = callback; };
    const w = {
        console: { log() {}, error() {}, warn() {} },
        location: { protocol: 'https:', host: 'local.test' },
        addEventListener: register,
        document: {
            addEventListener: register, getElementById: id => nodes[id] || null,
            createElement: () => ({ getContext: () => ({ drawImage() {} }), toDataURL: () => 'synthetic' }),
        },
        navigator: {
            mediaDevices: { getUserMedia: () => permissions.promise },
            geolocation: {
                watchPosition(success, error) { watches.push({ success, error }); return watches.length - 1; },
                clearWatch(id) { watches[id].stopped = true; },
            },
        },
        async apiCall(url, options) {
            calls.push([url, options]);
            if (url.endsWith('/session')) return session.promise;
            if (url.endsWith('/analyze')) return analysis.promise;
            return {};
        },
        AbortController, WebSocket: { OPEN: 1 },
        initWebSocket(factory, message, state) {
            const socket = { readyState: 0, close() { this.closed = true; }, state };
            sockets.push(socket);
            return socket;
        },
        initSpeechRecognition() {},
        async initLiveAudioStream() {
            const stream = { stop() { this.stopped = true; } };
            streams.push(stream);
            return stream;
        },
        interruptAudioPlayback() { w.interrupted = true; },
    };
    w.window = w;
    runInNewContext(app, w);
    events.DOMContentLoaded();
    w.loadWorldMap = async () => {};
    nodes.token.value = 'synthetic';
    return { w, nodes, events, calls, watches, session, permissions, video, streams, sockets, analysis };
}

test('the modular application boots without a global token and respects edits and clearing', () => {
    const { w, nodes } = browser();
    nodes.tokenMobile.value = 'new';
    w.syncTokens('mobile');
    assert.equal(nodes.token.value, 'new');
    nodes.tokenMemory.value = '';
    w.syncTokens('memory');
    assert.equal(nodes.tokenMobile.value, '');
    assert.equal(nodes.token.value, '');
});

test('stop while reconnecting closes the original microphone and socket', async () => {
    const { w, sockets, streams } = browser();
    await w.toggleLive();
    await w.toggleLive();
    assert.equal(streams.length, 1);
    assert.ok(sockets[0].closed && streams[0].stopped && w.interrupted);
});

test('late camera permission is released after stop', async () => {
    const { w, nodes, permissions, video } = browser();
    const start = w.startCamera();
    w.stopCamera();
    permissions.resolve({ getTracks: () => [video] });
    await start;
    assert.ok(video.stopped);
    assert.equal(nodes.camera.srcObject, null);
});

test('pagehide releases devices and ignores a late visual result', async () => {
    const { w, nodes, events, permissions, video, analysis, streams, sockets } = browser();
    permissions.resolve({ getTracks: () => [video] });
    await w.startCamera();
    await w.toggleLive();
    const capture = w.captureVision();
    events.pagehide();
    analysis.resolve({ analysis: 'stale', observation_id: 23 });
    await capture;
    assert.ok(video.stopped && streams[0].stopped && sockets[0].closed);
    assert.equal(nodes.visionObservationId.value, '');
    assert.doesNotMatch(nodes.visionOut.textContent, /stale/);
});

test('stop during GPS consent closes the late session without installing a watch', async () => {
    const { w, calls, session, watches } = browser();
    const start = w.startLocationTracking();
    const second = w.startLocationTracking();
    await w.stopLocationTracking();
    session.resolve({ session: { session_id: 'a' } });
    await Promise.all([start, second]);
    assert.equal(watches.length, 0);
    assert.equal(calls.filter(([url]) => url.endsWith('/session')).length, 1);
    assert.equal(calls.at(-1)[0], '/api/world/location/session/stop');
    assert.equal(calls.at(-1)[1].body.session_id, 'a');
});

test('stale GPS callbacks cannot publish coordinates or close a new watch', async () => {
    const { w, calls, session, watches } = browser();
    session.resolve({ session: { session_id: 'a' } });
    await w.startLocationTracking();
    await w.stopLocationTracking();
    await w.startLocationTracking();
    await watches[0].success({ coords: { accuracy: 10 }, timestamp: 0 });
    watches[0].error({ message: 'late' });
    assert.ok(watches[0].stopped && !watches[1].stopped);
    assert.ok(!calls.some(([url]) => url.endsWith('/location')));
});

test('interrupt during audio resume discards the old chunk and permits the next one', async () => {
    const resume = pending();
    let starts = 0, resumes = 0;
    class AudioContext {
        state = 'suspended';
        currentTime = 1;
        async resume() { resumes++; await resume.promise; this.state = 'running'; }
        createBuffer() { return { duration: 0.1, copyToChannel() {} }; }
        createBufferSource() { return { connect() {}, start() { starts++; } }; }
    }
    const context = { window: { AudioContext }, atob, console, performance: { now: () => 2000 } };
    const times = [];
    const play = data => context.playAudioChunk(data, 24000, ms => times.push(Math.round(ms)));
    runInNewContext(audio, context);
    const old = play('AAAAAAAAAAAAAA==');
    context.interruptAudioPlayback();
    resume.resolve();
    await old;
    assert.equal(starts, 0);
    assert.equal(resumes, 1);
    await play('AQI=');
    assert.deepEqual(times, []);
    await play('AAAAAAAAAAAAAA==');
    await play('AAAAAAAAAAAAAA==');
    assert.equal(starts, 2);
    assert.deepEqual(times, [2030, 2130]);
});

for (const stage of ['permission', 'resume']) {
    test('stop releases the microphone during pending ' + stage, async () => {
        const permission = pending(), resume = pending(), started = pending();
        let stopped = 0;
        class AudioContext {
            state = 'suspended';
            resume() { started.resolve(); return resume.promise; }
        }
        const context = {
            window: { AudioContext }, WebSocket: { OPEN: 1 }, console,
            navigator: { mediaDevices: { getUserMedia: () => permission.promise } },
            createLiveAudioActivityGate: () => ({}),
        };
        runInNewContext(audio, context);
        const controller = new AbortController();
        const recorder = context.initLiveAudioStream({}, () => true, controller.signal);
        if (stage === 'permission') controller.abort();
        permission.resolve({ getTracks: () => [{ stop() { stopped++; } }] });
        if (stage === 'resume') {
            await started.promise;
            controller.abort();
            assert.equal(stopped, 1);
            resume.resolve();
        }
        assert.equal(await recorder, null);
        assert.equal(stopped, 1);
    });
}
