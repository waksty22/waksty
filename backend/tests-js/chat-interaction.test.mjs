import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const app = (await readFile(new URL('../static/js/app.js', import.meta.url), 'utf8'))
    .replace(/^import .*;$/gm, '');
const html = await readFile(new URL('../static/index.html', import.meta.url), 'utf8');

function page() {
    const listeners = {};
    const calls = [], spoken = [];
    function element(id) {
        return {
            value: '', children: [], textContent: '',
            addEventListener(event, callback) { listeners[id + event] = callback; },
            append(...items) { this.children.push(...items); },
            replaceChildren() { this.children = []; },
        };
    }
    const nodes = Object.fromEntries(['token', 'chatHistory', 'out', 'msg', 'sendBtn', 'micBtn']
        .map(id => [id, element(id)]));
    const win = {
        savedToken: '', console, AbortController, setTimeout: () => 1, clearTimeout,
        document: {
            getElementById: id => nodes[id] || null,
            addEventListener(event, callback) { listeners[event] = callback; },
            createElement: () => element(''),
        },
        addEventListener() {},
        initSpeechRecognition() {},
        playTextToSpeech: message => spoken.push(message),
        apiCall: (url, options) => new Promise(resolve => calls.push({ resolve, url, options })),
    };
    win.window = win;
    runInNewContext(app, win);
    listeners.DOMContentLoaded();
    return { win, nodes, calls, spoken, listeners };
}

test('completed chat pairs are rendered as text and do not erase a newer draft', async () => {
    const { win, nodes, calls, spoken } = page();
    nodes.msg.value = 'bonjour';
    const sent = win.sendMessage();
    nodes.msg.value = 'suite';
    calls[0].resolve({ reply: '<em>salut</em>' });
    await sent;
    assert.equal(nodes.msg.value, 'suite');
    assert.deepEqual(nodes.chatHistory.children.map(c => c.textContent), ['Toi : bonjour', 'Chappie : <em>salut</em>']);
    assert.deepEqual(spoken, ['<em>salut</em>']);
});

test('keyboard submit preserves multiline input, ignores IME and cannot double send', async () => {
    const { nodes, listeners, calls } = page();
    nodes.msg.value = 'une question';
    const key = extra => listeners.msgkeydown({ key: 'Enter', preventDefault() {}, ...extra });
    key({});
    key({ ctrlKey: true, isComposing: true });
    assert.equal(calls.length, 0);
    key({ ctrlKey: true });
    key({ metaKey: true });
    assert.equal(calls.length, 1);
    calls[0].resolve({ reply: '' });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(nodes.msg.value, 'une question');
    assert.equal(nodes.sendBtn.disabled, false);
    assert.deepEqual(nodes.chatHistory.children, []);
});

test('changing credentials clears local chat and suppresses a late response and speech', async () => {
    const { win, nodes, listeners, calls, spoken } = page();
    nodes.msg.value = 'ancien compte';
    const sent = win.sendMessage();
    nodes.token.value = 'new';
    listeners.tokeninput();
    calls[0].resolve({ reply: 'privé' });
    await sent;
    assert.equal(calls[0].options.signal.aborted, true);
    assert.deepEqual(spoken, []);
    assert.deepEqual(nodes.chatHistory.children, []);
    assert.equal(nodes.msg.value, '');
    assert.doesNotMatch(nodes.out.textContent, /privé/);
});

test('navigation keeps focus on a visible heading, synchronizes mobile and desktop and safely ignores unknown targets', () => {
    const buttons = ['accueil', 'chat', 'chat'].map(id => ({
        attrs: { 'aria-controls': 'section-' + id },
        getAttribute(name) { return this.attrs[name]; },
        setAttribute(name, val) { this.attrs[name] = val; },
        removeAttribute(name) { delete this.attrs[name]; },
        classList: { toggle() {} },
    }));
    const sections = ['section-accueil', 'section-chat'].map(id => ({
        id, classList: { toggle(_name, selected) { this.selected = selected; } },
    }));
    const title = { focus() { this.focused = true; } };
    const document = {
        getElementById: id => id === 'pageTitle' ? title : sections.find(el => el.id === id),
        querySelectorAll: selector => selector === '.tab-section' ? sections : buttons,
    };
    const script = html.slice(html.indexOf('const pageTitles'), html.indexOf('/*', html.indexOf('function switchTab')));
    const context = { document, window: {} };
    runInNewContext(script, context);
    context.switchTab('chat');
    assert.equal(title.focused, true);
    assert.equal(title.textContent, 'Chat & Direct');
    assert.deepEqual(buttons.map(b => b.attrs['aria-current']), [undefined, 'page', 'page']);
    context.switchTab('missing');
    assert.equal(sections[1].classList.selected, true);
    assert.equal(title.textContent, 'Chat & Direct');
});

test('dictation respects new typing and cannot cross a credential change', () => {
    const { win, nodes, listeners } = page();
    const mics = [];
    win.initSpeechRecognition = receive => {
        const mic = { receive, start() {}, abort() { this.stopped = true; } };
        mics.push(mic);
        return mic;
    };
    assert.equal(listeners.micBtnclick, undefined);
    win.toggleMic();
    nodes.msg.value = 'brouillon récent';
    mics[0].receive('résultat tardif');
    assert.equal(nodes.msg.value, 'brouillon récent');
    win.toggleMic();
    listeners.tokeninput();
    mics[1].receive('ancien compte');
    assert.equal(nodes.msg.value, '');
    assert.ok(mics.every(mic => mic.stopped));
});

test('keyboard send keeps a retry target without stealing focus on a late failure', async () => {
    const { win, nodes, calls } = page();
    nodes.msg.value = 'brouillon';
    win.document.activeElement = nodes.sendBtn;
    nodes.msg.focus = () => { win.document.activeElement = nodes.msg; };
    const pending = win.sendMessage();
    assert.equal(win.document.activeElement, nodes.msg);
    assert.equal(nodes.sendBtn.disabled, true);
    win.document.activeElement = nodes.token;
    calls[0].resolve({detail: 'indisponible'});
    await pending;
    assert.equal(win.document.activeElement, nodes.token);
    assert.equal(nodes.msg.value, 'brouillon');
    assert.match(nodes.out.textContent, /indisponible/);
    assert.equal(nodes.sendBtn.disabled, false);
});
