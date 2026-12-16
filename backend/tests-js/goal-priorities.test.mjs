import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const app = (await readFile(new URL('../static/js/app.js', import.meta.url), 'utf8'))
    .replace(/^import .*;$/gm, '');
const html = await readFile(new URL('../static/index.html', import.meta.url), 'utf8');

function element(tag) {
    return {
        tag, children: [], value: '', textContent: '',
        addEventListener(event, callback) { this['on' + event] = callback; },
        replaceChildren() { this.children = []; this.textContent = ''; },
        append(...nodes) { this.children.push(...nodes); },
        appendChild(node) { this.children.push(node); },
    };
}

async function setup() {
    const ids = ['token', 'compareGoals', 'goalPriority', 'personalGoalProposals',
        'personalGoalsList', 'personalGoalsStatus'];
    const nodes = Object.fromEntries(ids.map(id => [id, element(id)]));
    const calls = [];
    const goals = Array.from({length: 12}, (_, i) => ({
        id: i + 1, title: 'Objectif ' + i, status: i === 11 ? 'completed' : 'active',
        steps: [{status: 'pending', description: 'Exercice'}],
    }));
    const win = {
        document: { ...element('document'), getElementById: id => nodes[id], createElement: element },
        console, addEventListener() {}, initSpeechRecognition() {},
        apiCall(url, options) {
            if (url === '/api/learning/goals') return Promise.resolve({ persisted: {goals} });
            return new Promise((resolve, reject) => calls.push({url, options, resolve, reject}));
        },
    };
    win.window = win;
    runInNewContext(app, win);
    win.document.onDOMContentLoaded();
    win.loadSkillCatalog = async () => {};
    await win.loadPersonalLearningGoals();
    const boxes = nodes.personalGoalsList.children.flatMap(card =>
        card.children.filter(child => child.tag === 'label').map(label => label.children[0]));
    function select(i, checked = true) {
        boxes[i].checked = checked;
        boxes[i].onchange();
    }
    return {win, nodes, calls, boxes, select, button: nodes.compareGoals};
}

test('only active goals can be compared explicitly and recommendations are inert text', async () => {
    assert.match(html, /id="goalPriority"[^>]+role="status"/);
    const {calls, nodes, boxes, select, button} = await setup();
    assert.equal(boxes.length, 11);
    assert.equal(calls.length, 0);
    select(0);
    assert.ok(button.disabled);
    select(1);
    assert.equal(button.disabled, false);
    const pending = button.onclick();
    assert.equal(calls[0].url, '/api/cognition/priorities');
    assert.deepEqual([...calls[0].options.body.goal_ids], [1, 2]);
    calls[0].resolve({recommended_goal_id: 1, reason: 'documented_preference',
        goals: [{id: 1, title: '<i>lecture</i>'}]});
    await pending;
    assert.match(nodes.goalPriority.textContent, /<i>lecture<\/i>.*préférence/);
    assert.equal(nodes.goalPriority.children.length, 0);
    assert.equal(calls.length, 1);
    for (let i = 2; i < 11; i++) select(i);
    assert.ok(button.disabled);
    await button.onclick();
    assert.equal(calls.length, 1);
});

test('selection changes and credential changes discard late recommendations', async () => {
    const {calls, nodes, select, button, win} = await setup();
    select(0); select(1);
    const first = button.onclick();
    select(2);
    calls[0].reject(new Error('old'));
    await first;
    assert.equal(nodes.goalPriority.textContent, '');
    const next = button.onclick();
    nodes.token.value = 'new-owner';
    win.syncTokens('desktop');
    calls[1].resolve({goals: [{id: 1, title: 'privé'}], recommended_goal_id: 1});
    await next;
    assert.equal(nodes.goalPriority.textContent, '');
    assert.equal(nodes.personalGoalsList.children.length, 0);
    assert.ok(button.disabled);
    assert.equal(button.onclick, null);
});

test('sentence exercises show sourced plain text and ignore replies after edits or logout', async () => {
    const ids = ['token', 'sentenceForm', 'sentenceText', 'sentenceResult', 'sentenceCheck', 'vocabularyOutput'];
    const nodes = Object.fromEntries(ids.map(id => [id, element(id)]));
    const calls = [];
    const win = {
        document: { ...element('document'), getElementById: id => nodes[id], createElement: element },
        console, addEventListener() {}, initSpeechRecognition() {},
        apiCall(url, options) { return new Promise(resolve => calls.push({url, options, resolve})); },
    };
    win.window = win;
    runInNewContext(app, win);
    win.document.onDOMContentLoaded();
    const submit = () => nodes.sentenceForm.onsubmit({preventDefault() {}});
    nodes.sentenceText.value = 'Lina aime ?';
    const first = submit();
    assert.equal(calls[0].url, '/api/language/sentence');
    assert.equal(calls[0].options.body.text, 'Lina aime ?');
    calls[0].resolve({sentence:'Lina aime Milo.', relation:{source_type:'confirmed', id:23}});
    await first;
    assert.match(nodes.sentenceResult.textContent, /Milo.*confirmée.*23/);
    const second = submit();
    nodes.sentenceText.value = 'Nina aime ?';
    nodes.sentenceText.oninput();
    calls[1].resolve({reason:'ambiguous'});
    await second;
    assert.equal(nodes.sentenceResult.textContent, '');
    const pending = submit();
    const vocab = win.loadVocabulary();
    nodes.token.value = 'changed';
    win.syncTokens('desktop');
    calls[2].resolve({reason:'insufficient_vocabulary', missing:['ancien']});
    calls[3].resolve({vocabulary: [{word:'ancien'}]});
    await Promise.all([pending, vocab]);
    assert.equal(nodes.sentenceText.value, '');
    assert.equal(nodes.sentenceResult.textContent, '');
    assert.equal(nodes.vocabularyOutput.textContent, '');
    assert.equal(nodes.sentenceCheck.disabled, false);
});
