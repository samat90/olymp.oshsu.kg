/* Tests of the student's test page (resources/exam/take.js) in a small fake page: an answer is saved and the
 * work is not handed in by it, the Submit button hands it in after the question, and the timer hands it in;
 * a self-check sends the answer on Check and shows the explanation, an adaptive test asks the server for the next
 * question, and a test on material shows the questions after the material.
 *
 *     node scripts/dev/test_exam_take.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'exam', 'take.js'), 'utf8');

class ClassList {
    constructor() { this.names = new Set(); }
    add(...names) { names.forEach((n) => this.names.add(n)); }
    remove(...names) { names.forEach((n) => this.names.delete(n)); }
    contains(name) { return this.names.has(name); }
    toggle(name, force) {
        const on = force === undefined ? !this.names.has(name) : !!force;
        if (on) this.names.add(name); else this.names.delete(name);
        return on;
    }
}

class Node {
    constructor(doc, tag) {
        this.ownerDocument = doc;
        this.tagName = (tag || '#text').toUpperCase();
        this.attrs = {};
        this.children = [];
        this.parent = null;
        this.listeners = {};
        this.classList = new ClassList();
        this.style = {};
        this.text = '';
        this.html = '';
        this.value = '';
        this.checked = false;
        this.disabled = false;
        this.hidden = false;
    }
    set className(v) { this.classList = new ClassList(); String(v).split(/\s+/).filter(Boolean).forEach((n) => this.classList.add(n)); }
    get className() { return [...this.classList.names].join(' '); }
    get textContent() { return this.text + this.children.map((c) => c.textContent).join(''); }
    set textContent(v) { this.children = []; this.text = String(v); }
    set innerHTML(v) { this.children = []; this.text = ''; this.html = String(v); }
    get innerHTML() { return this.html; }
    get firstChild() { return this.children[0] || null; }
    appendChild(child) {
        if (child.parent) child.remove();
        child.parent = this;
        this.children.push(child);
        return child;
    }
    insertBefore(child, ref) {
        if (child.parent) child.remove();
        child.parent = this;
        const at = this.children.indexOf(ref);
        this.children.splice(at < 0 ? this.children.length : at, 0, child);
        return child;
    }
    remove() {
        if (!this.parent) return;
        this.parent.children = this.parent.children.filter((c) => c !== this);
        this.parent = null;
    }
    setAttribute(name, value) {
        this.attrs[name] = String(value);
        if (name === 'disabled') this.disabled = true;
        if (name === 'checked') this.checked = true;
        if (name === 'value') this.value = String(value);
        if (name === 'id') this.ownerDocument.ids[value] = this;
    }
    getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    dispatch(type, event) { (this.listeners[type] || []).forEach((fn) => fn.call(this, Object.assign({preventDefault() {}}, event))); }
    click() { if (!this.disabled) this.dispatch('click'); }
    all() { return [this].concat(...this.children.map((c) => c.all())); }
    querySelectorAll(selector) {
        const m = /^input\[name="([^"]+)"\](:checked)?$/.exec(selector);
        return this.all().filter((n) => n !== this && n.tagName === 'INPUT' && m && n.attrs.name === m[1] && (!m[2] || n.checked));
    }
    find(test) { return this.all().find(test) || null; }
    findAll(test) { return this.all().filter(test); }
}

function page(config) {
    const doc = {ids: {}, listeners: {}, readyState: 'complete', visibilityState: 'visible', activeElement: null};
    doc.createElement = (tag) => new Node(doc, tag);
    doc.createTextNode = (text) => { const n = new Node(doc); n.text = String(text); return n; };
    doc.getElementById = (id) => doc.ids[id] || null;
    doc.addEventListener = (type, fn) => { (doc.listeners[type] = doc.listeners[type] || []).push(fn); };
    doc.hasFocus = () => true;
    doc.body = new Node(doc, 'body');
    doc.documentElement = new Node(doc, 'html');
    for (const id of ['ex-take', 'ex-questions', 'ex-foot', 'ex-nav', 'ex-saved', 'ex-progress', 'ex-timer', 'ex-qtimer',
                      'ex-events']) {
        const node = new Node(doc, 'div');
        node.setAttribute('id', id);
        doc.body.appendChild(node);
    }
    doc.ids['ex-progress'].appendChild(new Node(doc, 'div'));

    const timers = [];
    let clock = 0;
    const requests = [];
    const replies = {};
    const sandbox = {
        document: doc,
        location: {href: ''},
        navigator: {},
        console,
        JSON, Promise, Object, Array, String, Number, Math, Error,
        Date: {now: () => clock},
        setTimeout: (fn, ms) => { timers.push({fn, at: clock + (ms || 0)}); return timers.length; },
        clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].fn = null; },
        fetch: (url, options) => {
            const body = options && options.body ? JSON.parse(options.body) : null;
            requests.push({url, body});
            const reply = (replies[url] || (() => ({ok: true})))(body);
            return Promise.resolve({ok: reply.status ? reply.status < 400 : true, status: reply.status || 200,
                                    json: () => Promise.resolve(reply)});
        },
    };
    sandbox.window = Object.assign(sandbox, {
        EXAM: config, EX_L: {question: '%(n)s / %(t)s', submit: 'Submit', next: 'Next', prev: 'Back', confirm: 'Hand in?', check: 'Check',
               fb_right: 'Right', fb_wrong: 'Wrong', fb_correct: 'Answer:', material: 'Material', to_questions: 'To questions'},
        addEventListener() {}, scrollTo() {},
        confirm: () => true,
    });
    vm.createContext(sandbox);
    vm.runInContext(SOURCE, sandbox);

    return {
        doc, requests, replies,
        box: doc.ids['ex-questions'],
        foot: doc.ids['ex-foot'],
        async run(ms) {
            clock += ms;
            for (;;) {
                const due = timers.find((t) => t.fn && t.at <= clock);
                if (!due) break;
                const fn = due.fn;
                due.fn = null;
                fn();
                await new Promise((resolve) => setImmediate(resolve));
            }
            await new Promise((resolve) => setImmediate(resolve));
        },
        button(text) {
            return [this.box, this.foot].map((root) => root.find((n) => n.tagName === 'BUTTON' && n.textContent.trim().indexOf(text) === 0))
                .find(Boolean);
        },
    };
}

const URLS = {answer: '/t/1/answer/', event: '/t/1/event/', submit: '/t/1/submit/', state: '/t/1/state/', start: '/t/1/'};

function question(i, n) {
    return {i, n, type: 'single', text: 'Q' + i, scored: true, points: 1,
            options: [{id: 10 * i + 1, text: 'yes'}, {id: 10 * i + 2, text: 'no'}]};
}

function exam(settings, extra) {
    return Object.assign({
        code: '123456', questions: [question(0, 2), question(1, 2)], answers: {}, position: 0, left: null,
        settings: Object.assign({one_per_page: true, navigation: 'free', progress: true, protection: 'off'}, settings),
        urls: URLS, live: false, liveState: {}, events: 0,
    }, extra || {});
}

function choose(p, optionId) {
    const input = p.box.find((n) => n.tagName === 'INPUT' && Number(n.attrs.value) === optionId);
    assert.ok(input, 'no option ' + optionId);
    input.checked = true;
    input.dispatch('change');
}

test('an answer is saved and the work is not handed in by it', async () => {
    const p = page(exam({}));
    choose(p, 1);
    await p.run(10);
    assert.deepStrictEqual(p.requests.map((r) => r.url), [URLS.answer]);
    assert.deepStrictEqual(p.requests[0].body.value, 1);
    assert.strictEqual(p.requests[0].body.index, 0);
});

test('the Submit button on the last question hands the work in once', async () => {
    const p = page(exam({}));
    p.replies[URLS.submit] = () => ({ok: true, url: '/t/1/result/5/'});
    choose(p, 1);
    p.button('Next').click();
    await p.run(10);
    choose(p, 12);
    p.button('Submit').click();
    await p.run(10);
    const urls = p.requests.map((r) => r.url);
    assert.deepStrictEqual(urls.filter((u) => u === URLS.answer).length, 2);
    assert.deepStrictEqual(urls.filter((u) => u === URLS.submit).length, 1);
    assert.strictEqual(urls[urls.length - 1], URLS.submit);
});

test('the end of the time hands the work in', async () => {
    const p = page(exam({}, {left: 5}));
    p.replies[URLS.submit] = () => ({ok: true, url: '/t/1/result/5/'});
    await p.run(6000);
    assert.deepStrictEqual(p.requests.map((r) => r.url), [URLS.submit]);
    assert.strictEqual(p.requests[0].body.timer, true);
});

test('a self-check sends the answer on Check and shows the explanation', async () => {
    const p = page(exam({instant_feedback: true}));
    p.replies[URLS.answer] = () => ({ok: true, feedback: {right: false, correct: 'yes', explanation: 'because'}});
    choose(p, 2);
    await p.run(5000);
    assert.deepStrictEqual(p.requests, []);           // nothing is sent while the student thinks
    p.button('Check').click();
    await p.run(10);
    assert.deepStrictEqual(p.requests.map((r) => r.body.value), [2]);
    const box = p.box.find((n) => n.classList.contains('ex-feedback'));
    assert.ok(box, 'no explanation');
    assert.ok(box.textContent.indexOf('Wrong') >= 0 && box.textContent.indexOf('yes') >= 0);
    assert.ok(!p.button('Check'));
});

test('an adaptive test asks the server for the next question', async () => {
    const p = page(exam({adaptive: true, navigation: 'forward'}, {questions: [question(0, 3)], total: 3}));
    p.replies[URLS.answer] = () => ({ok: true, next: question(1, 3)});
    assert.ok(p.box.textContent.indexOf('1 / 3') >= 0);
    choose(p, 1);
    await p.run(5000);
    assert.deepStrictEqual(p.requests, []);
    p.button('Next').click();
    await p.run(10);
    assert.deepStrictEqual(p.requests.map((r) => r.url), [URLS.answer]);
    assert.ok(p.box.find((n) => n.tagName === 'INPUT' && n.attrs.value === '12'), 'the next question is not shown');
    assert.ok(p.box.textContent.indexOf('2 / 3') >= 0);
});

test('a test on material shows the questions after the material', async () => {
    const p = page(exam({}, {material: {html: 'Ohm law', video: null}, materialRead: false}));
    assert.ok(!p.box.find((n) => n.tagName === 'INPUT'));
    assert.ok(p.box.find((n) => n.html.indexOf('Ohm law') >= 0), 'no material');
    p.button('To questions').click();
    await p.run(10);
    assert.deepStrictEqual(p.requests.map((r) => [r.url, r.body.kind]), [[URLS.event, 'read']]);
    assert.ok(p.box.find((n) => n.tagName === 'INPUT'), 'the questions are not shown');
});
