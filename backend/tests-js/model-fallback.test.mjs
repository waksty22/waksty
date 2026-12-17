import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, access } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const html = await readFile(new URL('../static/index.html', import.meta.url), 'utf8');
const code = html.slice(html.indexOf('function resetRobotView('),
    html.indexOf('window.addEventListener("DOMContentLoaded"', html.indexOf('function setupRobotModel(')));

function page(loaded, reduced) {
    const events = {}, buttons = [{}, {}, {}];
    const model = {
        loaded, requests: [],
        getAttribute(name) { return name === 'data-model-src' ? 'model.glb' : null; },
        setAttribute(name, value) { if (name === 'src') this.requests.push(value); },
        addEventListener(name, cb) { events[name] = cb; }
    };
    const nodes = { chappieModelMain: model, modelFallback: {}, modelStatusMain: {}, modelRotation: buttons[1] };
    const context = {
        document: { getElementById: id => nodes[id], querySelectorAll: () => buttons },
        window: { matchMedia: () => ({ matches: reduced, addEventListener: (_, cb) => {events.motion = cb;} }) },
        setTimeout(cb) { events.timeout = cb; return 1; },
        clearTimeout() { delete events.timeout; },
    };
    runInNewContext(code, context);
    context.setupRobotModel();
    return { events, nodes, buttons, model, context };
}

test('offline component and unavailable asset use a local portrait and allow late recovery', async () => {
    await access(new URL('../static/chappie-hero.png', import.meta.url));
    assert.match(html, /id="modelStatusMain"[^>]+role="status"/);
    assert.match(html, /id="modelControls"/);
    assert.match(html, /id="modelFallback"[^>]+src="\/static\/chappie-hero.png"/);
    for (const failure of ['timeout', 'error']) {
        const { events, nodes, buttons, model, context } = page(false, false);
        context.startRobotModel();
        events[failure]();
        assert.equal(model.hidden, true);
        assert.equal(nodes.modelFallback.hidden, false);
        assert.ok(buttons.every(button => button.disabled));
        events.load();
        assert.equal(model.hidden, false);
        assert.equal(nodes.modelFallback.hidden, true);
        assert.ok(buttons.every(button => !button.disabled));
        assert.equal(events.timeout, undefined);
    }
});

test('early load and a camera reset respect reduced motion and a manual pause', () => {
    const { events, model, buttons, context } = page(true, true);
    assert.equal(model.autoRotate, false);
    assert.equal(events.timeout, undefined);
    context.toggleRobotRotation('chappieModelMain', buttons[1]);
    assert.equal(model.autoRotate, true);
    events.motion({ matches: true });
    context.resetRobotView('chappieModelMain');
    assert.equal(model.autoRotate, false);
    assert.match(buttons[1].textContent, /Reprendre/);
    assert.equal(model.cameraOrbit, '0deg 75deg 2.8m');
});


test('manual pause survives model error and late recovery', () => {
    const { events, model, buttons, context } = page(true, false);
    assert.equal(model.autoRotate, true);
    context.toggleRobotRotation('chappieModelMain', buttons[1]);
    assert.equal(model.autoRotate, false);
    events.error();
    events.load();
    assert.equal(model.autoRotate, false);
    assert.match(buttons[1].textContent, /Reprendre/);
});

test('the large GLB and fallback timer start only when opening the 3D tab', () => {
    const tag = html.match(/<model-viewer\s+id="chappieModelMain"[\s\S]*?>/)[0];
    assert.match(tag, /data-model-src="https:\/\/[^"]+model\.glb"/);
    assert.doesNotMatch(tag, /\ssrc=/);
    const {events, model, context} = page(false, false);
    assert.deepEqual(model.requests, []);
    assert.equal(events.timeout, undefined);
    context.startRobotModel();
    assert.deepEqual(model.requests, ['model.glb']);
    const timeout = events.timeout;
    assert.equal(typeof timeout, 'function');
    context.startRobotModel();
    assert.deepEqual(model.requests, ['model.glb']);
    assert.equal(events.timeout, timeout);
});
