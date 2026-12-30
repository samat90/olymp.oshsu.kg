/* Tests of «Проекты» in the browser (resources/hosting/*.js): the live repository search and the address check
 * wait for a pause and take only the newest answer, the log grows piece by piece without colour codes and keeps the
 * end in sight unless scrolled up, variables never show their values, the buttons follow the status and rights, the
 * list polls fast only while something changes.
 *
 *     node scripts/dev/test_hosting_ui.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const DIR = path.join(__dirname, '..', '..', 'resources', 'hosting');
const read = (name) => fs.readFileSync(path.join(DIR, name), 'utf8');
const LIB = read('hosting.js');

// ---------------------------------------------------------------- a small fake browser

function timers() {
    let now = 0, seq = 0;
    const queue = new Map();
    return {
        setTimeout(fn, ms) { seq += 1; queue.set(seq, {fn, at: now + (ms || 0)}); return seq; },
        clearTimeout(id) { queue.delete(id); },
        async run(ms) {
            const end = now + ms;
            for (;;) {
                let next = null;
                for (const [id, t] of queue) if (t.at <= end && (!next || t.at < next[1].at)) next = [id, t];
                if (!next) break;
                queue.delete(next[0]);
                now = next[1].at;
                next[1].fn();
                await flush();
            }
            now = end;
            await flush();
        },
        get pending() { return queue.size; },
        get now() { return now; },
    };
}

// Objects made inside the page's context have that context's prototypes: compare them as plain data.
const plain = (x) => JSON.parse(JSON.stringify(x));

async function flush() {
    // Every promise queued so far settles before the next macrotask.
    await new Promise((resolve) => setImmediate(resolve));
}

class Text {
    constructor(text) { this.nodeType = 3; this.textContent = String(text); this.parentNode = null; }
}

class El {
    constructor(doc, tag, id) {
        this.ownerDocument = doc;
        this.tagName = tag.toUpperCase();
        this.nodeType = 1;
        this.id = id || '';
        this.childNodes = [];
        this.parentNode = null;
        this.attrs = {};
        this.listeners = {};
        this.dataset = {};
        this.style = {};
        this.hidden = false;
        this.disabled = false;
        this.value = '';
        this.type = '';
        this._class = '';
        this.scrollTop = 0;
        this.scrollHeight = 0;
        this.clientHeight = 100;
        const self = this;
        this.classList = {
            add(c) { const s = new Set(self._class.split(' ').filter(Boolean)); s.add(c); self._class = [...s].join(' '); },
            remove(c) { self._class = self._class.split(' ').filter((x) => x && x !== c).join(' '); },
            contains(c) { return self._class.split(' ').includes(c); },
        };
    }
    get className() { return this._class; }
    set className(v) { this._class = String(v); }
    get children() { return this.childNodes.filter((n) => n.nodeType === 1); }
    get options() { return this.children.filter((n) => n.tagName === 'OPTION'); }
    get textContent() { return this.childNodes.map((n) => n.textContent).join(''); }
    set textContent(v) {
        this.childNodes.forEach((n) => { n.parentNode = null; });
        this.childNodes = [];
        const text = v == null ? '' : String(v);
        if (text) this.appendChild(new Text(text));
        if (this.tagName === 'PRE') this.scrollHeight = text.split('\n').length * 20;
    }
    appendChild(n) {
        if (n.parentNode) n.parentNode.removeChild(n);
        n.parentNode = this;
        this.childNodes.push(n);
        return n;
    }
    insertBefore(n, ref) {
        if (!ref) return this.appendChild(n);
        if (n.parentNode) n.parentNode.removeChild(n);
        n.parentNode = this;
        this.childNodes.splice(this.childNodes.indexOf(ref), 0, n);
        return n;
    }
    removeChild(n) { this.childNodes = this.childNodes.filter((c) => c !== n); n.parentNode = null; return n; }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    setAttribute(k, v) {
        this.attrs[k] = String(v);
        if (k === 'class') this._class = String(v);
        if (k.startsWith('data-')) this.dataset[k.slice(5)] = String(v);
    }
    getAttribute(k) {
        if (k === 'type') return this.type || this.attrs.type || null;
        return k in this.attrs ? this.attrs[k] : null;
    }
    hasAttribute(k) { return k in this.attrs; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
    fire(type, extra) {
        const ev = Object.assign({type, target: this, prevented: false, preventDefault() { this.prevented = true; }},
            extra || {});
        (this.listeners[type] || []).slice().forEach((fn) => fn(ev));
        return ev;
    }
    click() { this.fire('click'); }
    focus() { this.ownerDocument.activeElement = this; this.fire('focus'); }
    blur() { if (this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = null; this.fire('blur'); }
    select() {}
    scrollIntoView(opts) { this.scrolledIntoView = opts || true; }
    getBoundingClientRect() { return this.rect || {top: 0, bottom: 20}; }
    matches(sel) { return match(this, sel); }
    querySelectorAll(sel) {
        const out = [];
        const walk = (n) => n.children.forEach((c) => { if (match(c, sel)) out.push(c); walk(c); });
        walk(this);
        return out;
    }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function match(el, sel) {
    return sel.split(',').some((part) => {
        part = part.trim();
        const m = /^([a-z]*)(?:#([\w-]+))?(?:\.([\w-]+))?(?:\[([\w-]+)(?:="([^"]*)")?\])?$/i.exec(part);
        if (!m) throw new Error('selector ' + part);
        if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
        if (m[2] && el.id !== m[2]) return false;
        if (m[3] && !el.classList.contains(m[3])) return false;
        if (m[4]) {
            const v = el.getAttribute(m[4]);
            if (v === null) return false;
            if (m[5] !== undefined && v !== m[5]) return false;
        }
        return true;
    });
}

function makeDocument() {
    const doc = {
        hidden: false, activeElement: null, title: '', listeners: {},
        createElement(tag) { return new El(doc, tag); },
        createElementNS(ns, tag) { return new El(doc, tag); },
        createTextNode(text) { return new Text(text); },
        addEventListener(type, fn) { (doc.listeners[type] = doc.listeners[type] || []).push(fn); },
        fire(type, extra) { (doc.listeners[type] || []).forEach((fn) => fn(Object.assign({type}, extra || {}))); },
        // Any id the page asks for exists: the page's frame is the template's business, the tests look at behaviour.
        getElementById(id) {
            let el = doc.body.querySelectorAll('#' + id)[0];
            if (!el) {
                const tag = /log$/.test(id) ? 'pre' : /form/.test(id) ? 'form' : /list|builds/.test(id) ? 'ul' :
                    /branch|stack$/.test(id) ? 'select' : /^hs-(name|slug|repo|root|set-slug|set-root|env-key|env-value)$/.test(id) ? 'input' : 'div';
                el = new El(doc, tag, id);
                doc.body.appendChild(el);
            }
            return el;
        },
        querySelectorAll(sel) { return doc.body.querySelectorAll(sel); },
        querySelector(sel) { return doc.body.querySelector(sel); },
    };
    doc.body = new El(doc, 'body');
    return doc;
}

function makeWindow(extra) {
    const clock = timers();
    const doc = makeDocument();
    const toasts = [];
    const win = Object.assign({
        document: doc, setTimeout: clock.setTimeout, clearTimeout: clock.clearTimeout,
        location: {href: '/projects/1/', hash: '', search: '', pathname: '/projects/1/'},
        history: {replaceState(a, b, url) { win.replaced = url; }},
        innerHeight: 800, navigator: {}, FormData: function (form) { this.form = form; },
        OlympUI: {
            toast(text, kind) { toasts.push([text, kind || 'success']); },
            confirm: () => Promise.resolve(win.answer !== false),
        },
        Promise, Date, Math, JSON, Object, Array, String, Number, isNaN, encodeURIComponent,
    }, extra || {});
    win.window = win;
    win.toasts = toasts;
    win.clock = clock;
    return win;
}

function run(win, ...sources) {
    const context = vm.createContext(win);
    sources.forEach((src) => vm.runInContext(src, context));
    return win;
}

function lib(extra) {
    const win = run(makeWindow(extra), LIB);
    return {H: win.OlympHosting, win};
}

/* fetch that answers by the path; records every request. */
function server(routes) {
    const calls = [];
    const fetch = (url, opts) => {
        calls.push({url, opts: opts || {}});
        const [pathPart, queryPart] = url.split('?');
        const params = Object.fromEntries(new URLSearchParams(queryPart || ''));
        const body = opts && typeof opts.body === 'string' ? JSON.parse(opts.body) : null;
        const route = routes[pathPart];
        let result = route ? route(params, body, opts) : {http: 404, json: {error: 'nope'}};
        if (!result || result.http === undefined) result = {http: 200, json: result};
        return Promise.resolve({ok: result.http < 400, status: result.http,
            json: () => Promise.resolve(result.json)});
    };
    fetch.calls = calls;
    return fetch;
}

// ---------------------------------------------------------------- the shared library

test('colour codes, titles and cursor moves are taken out of a log', () => {
    const {H} = lib();
    assert.strictEqual(H.stripAnsi('\x1b[1;32mOK\x1b[0m done'), 'OK done');
    assert.strictEqual(H.stripAnsi('\x1b]0;title\x07step\x1b[2K\x1b[1A'), 'step');
    assert.strictEqual(H.stripAnsi('a\x1b(Bb\x07c\x00'), 'abc');
    assert.strictEqual(H.stripAnsi(null), '');
    assert.strictEqual(H.carriage('10%\r50%\r100%\nnext'), '100%\nnext');
    assert.strictEqual(H.carriage('a\r\nb'), 'a\nb');
});

test('the log keeps the end in sight, unless the reader scrolled up', () => {
    const {H, win} = lib();
    const pre = win.document.createElement('pre');
    const view = new H.LogView(pre);
    view.append('one\n');
    view.append('\x1b[31mtwo\x1b[0m\n');
    assert.strictEqual(pre.textContent, 'one\ntwo\n');
    assert.strictEqual(pre.scrollTop, pre.scrollHeight);
    // Scrolled up: new text comes, the place stays.
    pre.scrollHeight = 2000;
    pre.scrollTop = 100;
    pre.fire('scroll');
    view.append('three\n');
    assert.strictEqual(pre.scrollTop, 100);
    assert.ok(pre.textContent.endsWith('three\n'));
    // Back at the bottom: it follows again.
    pre.scrollTop = pre.scrollHeight - pre.clientHeight;
    view.append('four\n');
    assert.strictEqual(pre.scrollTop, pre.scrollHeight);
});

test('a progress line split between pieces keeps only its last state; a long log keeps its end', () => {
    const {H, win} = lib();
    const pre = win.document.createElement('pre');
    const view = new H.LogView(pre, {max: 30});
    view.append('Downloading 10%\r');
    view.append('Downloading 90%\rDownloading 100%\n');
    assert.strictEqual(view.text, 'Downloading 100%\n');
    view.append('a long line number one\nand two\nand three\n');
    assert.ok(view.text.length <= 30 + 20);
    assert.ok(view.text.endsWith('and three\n'));
    assert.ok(!view.text.startsWith('Downloading'));
    view.set('fresh\n');
    assert.strictEqual(pre.textContent, 'fresh\n');
});

test('debounce waits for a pause; flush and cancel', async () => {
    const {H, win} = lib();
    const seen = [];
    const fn = H.debounce((v) => seen.push(v), 250);
    fn('a'); fn('ab'); fn('abc');
    await win.clock.run(200);
    assert.deepStrictEqual(seen, []);
    await win.clock.run(60);
    assert.deepStrictEqual(seen, ['abc']);
    fn('x');
    fn.flush();
    assert.deepStrictEqual(seen, ['abc', 'x']);
    fn('y');
    fn.cancel();
    await win.clock.run(500);
    assert.deepStrictEqual(seen, ['abc', 'x']);
});

test('live repository search asks once after typing and drops late answers', async () => {
    const {H, win} = lib();
    const asked = [];
    const resolvers = [];
    const results = [];
    const search = H.repoSearch({
        fetch: (q) => { asked.push(q); return new Promise((r) => resolvers.push(r)); },
        onResults: (j) => results.push(j.q),
    });
    search.input('s'); search.input('si'); search.input('sit');
    await win.clock.run(300);
    assert.deepStrictEqual(asked, ['sit']);
    search.input('site');
    await win.clock.run(300);
    assert.deepStrictEqual(asked, ['sit', 'site']);
    resolvers[1]({q: 'site'});
    await flush();
    resolvers[0]({q: 'sit'});    // the older answer comes last and is dropped
    await flush();
    assert.deepStrictEqual(results, ['site']);
});

test('the address is normalized as typed and checked after a pause', async () => {
    const {H, win} = lib();
    assert.strictEqual(H.normalizeSlug('My Site_2.0!'), 'my-site-2-0');
    assert.strictEqual(H.normalizeSlug('--a--b'), 'a-b');
    assert.strictEqual(H.normalizeSlug('x'.repeat(50)).length, 40);
    const asked = [], seen = [];
    const check = H.slugCheck({
        fetch: (slug) => { asked.push(slug); return Promise.resolve(slug === 'taken' ? {ok: false, error: 'Этот адрес занят'} : {ok: true, host: slug + '.oshsu.xyz'}); },
        onResult: (j) => seen.push(j),
    });
    check.input('Ta'); check.input('Taken');
    await win.clock.run(400);
    assert.deepStrictEqual(asked, ['taken']);
    assert.deepStrictEqual(plain(seen), [{ok: false, error: 'Этот адрес занят'}]);
    check.input('');
    await win.clock.run(400);
    assert.deepStrictEqual(plain(seen[1]), {ok: false, empty: true});
    check.input('free');
    await win.clock.run(400);
    assert.strictEqual(seen[2].host, 'free.oshsu.xyz');
});

test('the log poller appends pieces until done, starts over on a reset', async () => {
    const {H, win} = lib();
    const pre = win.document.createElement('pre');
    const view = new H.LogView(pre);
    const answers = [
        {text: 'a\n', next: 2, done: false},
        {text: '\x1b[1mb\x1b[0m\n', next: 4, done: false},
        {text: 'all\n', next: 4, done: false, reset: true},
        {text: 'end\n', next: 8, done: true},
    ];
    const asked = [];
    let finished = 0;
    const poller = H.logPoller({
        view, source: () => ({build: 7}), interval: () => 1000,
        fetch: (params) => { asked.push(params); return Promise.resolve(answers.shift()); },
        onDone: () => { finished++; },
    });
    poller.start('build:7');
    await win.clock.run(0);
    assert.strictEqual(pre.textContent, 'a\n');
    await win.clock.run(1000);
    assert.strictEqual(pre.textContent, 'a\nb\n');
    await win.clock.run(1000);
    assert.strictEqual(pre.textContent, 'all\n');
    await win.clock.run(1000);
    assert.strictEqual(pre.textContent, 'all\nend\n');
    assert.deepStrictEqual(asked.map((p) => p.after), [0, 2, 4, 4]);
    assert.ok(asked.every((p) => p.build === 7));
    assert.strictEqual(finished, 1);
    assert.strictEqual(poller.running, false);
    await win.clock.run(5000);
    assert.strictEqual(asked.length, 4);
});

test('the log poller waits longer after errors and stops for an olympiad', async () => {
    const {H, win} = lib();
    const view = new H.LogView(win.document.createElement('pre'));
    let n = 0;
    const errors = [];
    const poller = H.logPoller({
        view, source: () => ({runtime: 1}), interval: () => 1000,
        fetch: () => { n++; return Promise.reject(n < 3 ? {error: 'net'} : {error: 'Идёт олимпиада', busy: true}); },
        onError: (e) => errors.push(e.error),
    });
    poller.start('runtime');
    await win.clock.run(0);
    assert.strictEqual(n, 1);
    await win.clock.run(1999);
    assert.strictEqual(n, 1);     // 2 s after the first error
    await win.clock.run(1);
    assert.strictEqual(n, 2);
    await win.clock.run(4000);    // 4 s after the second
    assert.strictEqual(n, 3);
    assert.strictEqual(poller.running, false);
    assert.deepStrictEqual(errors, ['net', 'net', 'Идёт олимпиада']);
});

test('a switched log ignores the answer to the old one', async () => {
    const {H, win} = lib();
    const pre = win.document.createElement('pre');
    const view = new H.LogView(pre);
    let release;
    let source = {build: 1};
    const poller = H.logPoller({
        view, source: () => source, interval: () => 1000,
        fetch: (p) => (p.build === 1 ? new Promise((r) => { release = r; }) : Promise.resolve({text: 'two\n', next: 4, done: true})),
    });
    poller.start('build:1');
    await win.clock.run(0);
    source = {build: 2};
    poller.start('build:2');
    await win.clock.run(0);
    release({text: 'one\n', next: 4, done: false});
    await flush();
    assert.strictEqual(pre.textContent, 'two\n');
});

test('statuses: how they look and which ones are about to change', () => {
    const {H} = lib();
    assert.strictEqual(H.statusTone('running'), 'ok');
    assert.strictEqual(H.statusTone('building'), 'busy');
    assert.strictEqual(H.statusTone('error'), 'bad');
    assert.strictEqual(H.statusTone('blocked'), 'bad');
    assert.strictEqual(H.statusTone('sleeping'), 'muted');
    assert.strictEqual(H.statusTone('success'), 'ok');
    assert.strictEqual(H.statusTone('failed'), 'bad');
    assert.strictEqual(H.statusTone('whatever'), 'muted');
    assert.ok(H.changing('queued') && H.changing('building') && H.changing('deleting'));
    assert.ok(!H.changing('running') && !H.changing('error'));
});

test('buttons follow the status and the rights', () => {
    const {H} = lib();
    const owner = {manage: true, restart: true}, teacher = {manage: false, restart: true};
    const web = (status, more) => Object.assign({status, kind: 'web', rollback: false, current_build: 3}, more);
    assert.deepStrictEqual([...H.actionsFor(web('running'), owner)], ['rebuild', 'restart', 'stop', 'delete']);
    assert.deepStrictEqual([...H.actionsFor(web('stopped'), owner)], ['rebuild', 'start', 'delete']);
    assert.deepStrictEqual([...H.actionsFor(web('error', {rollback: true}), owner)],
        ['rebuild', 'restart', 'start', 'rollback', 'delete']);
    assert.deepStrictEqual([...H.actionsFor(web('error', {current_build: null}), owner)], ['rebuild', 'restart', 'delete']);
    assert.deepStrictEqual([...H.actionsFor(web('running'), teacher)], ['restart']);
    assert.deepStrictEqual([...H.actionsFor(web('stopped'), teacher)], []);
    assert.deepStrictEqual([...H.actionsFor(web('archived'), owner)], ['unarchive', 'delete']);
    assert.deepStrictEqual([...H.actionsFor(web('archived'), teacher)], []);
    assert.deepStrictEqual([...H.actionsFor(web('blocked'), owner)], ['delete']);
    assert.deepStrictEqual([...H.actionsFor(web('deleting'), owner)], []);
    assert.deepStrictEqual([...H.actionsFor({status: 'running', kind: 'app'}, owner)], ['restart', 'stop', 'delete']);
    assert.deepStrictEqual([...H.actionsFor({status: 'error', kind: 'app'}, owner)], ['restart', 'start', 'delete']);
});

test('small helpers: masks, durations, dates, chart lines', () => {
    const {H} = lib();
    assert.strictEqual(H.mask('secret'), '••••••••');
    assert.strictEqual(H.mask(''), '');
    assert.strictEqual(H.duration(42), '42 s');
    assert.strictEqual(H.duration(95), '1:35');
    assert.strictEqual(H.duration(3725), '1:02:05');
    assert.strictEqual(H.duration(null), '');
    assert.notStrictEqual(H.when('2026-12-29T10:00:00Z', 'ru'), '');
    assert.strictEqual(H.when('', 'ru'), '');
    assert.notStrictEqual(H.day('2027-03-01', 'ru'), '');
    assert.deepStrictEqual(plain(H.chartPath([0, 5, 10], 100, 50)), {d: 'M0 50L50 25L100 0', max: 10});
    assert.deepStrictEqual(plain(H.chartPath([1, null, 1], 100, 10, 2)), {d: 'M0 5M100 5', max: 2});
    assert.deepStrictEqual(plain(H.chartPath([0, 0], 10, 10)), {d: 'M0 10L10 10', max: 1});
    assert.strictEqual(H.chartPath([3], 100, 10).d, 'M50 0');
    assert.strictEqual(H.query('/x', {a: 1, b: '', c: null, d: 'é'}), '/x?a=1&d=%C3%A9');
});

test('a chart is drawn as an inline picture, an empty one says so', () => {
    const {H, win} = lib();
    const box = win.document.createElement('div');
    assert.strictEqual(H.chart(box, [null, null], {empty: 'Данных нет'}), null);
    assert.strictEqual(box.textContent, 'Данных нет');
    const path = H.chart(box, [1, 4, 2], {label: 'CPU', lastLabel: 'сейчас', maxLabel: 'пик'});
    assert.strictEqual(path.max, 4);
    const svg = box.querySelector('svg');
    assert.strictEqual(svg.getAttribute('aria-label'), 'CPU');
    assert.strictEqual(box.querySelectorAll('path').length, 2);
    assert.strictEqual(box.querySelector('div').textContent, 'сейчас 2 · пик 4');
});

test('renaming in place: Enter saves, Esc puts the old text back, a refusal too', async () => {
    const {H, win} = lib();
    const holder = win.document.createElement('h1');
    holder.textContent = 'Старое';
    const saved = [];
    let edit = H.inlineEdit(holder, 'Старое', {save: (v) => { saved.push(v); }, placeholder: 'Название'});
    assert.strictEqual(holder.querySelector('input'), edit.input);
    edit.input.value = ' Новое ';
    edit.input.fire('keydown', {key: 'Enter'});
    assert.deepStrictEqual(saved, ['Новое']);
    assert.strictEqual(holder.textContent, 'Новое');
    edit = H.inlineEdit(holder, 'Новое', {save: (v) => saved.push(v)});
    edit.input.value = 'Другое';
    edit.input.fire('keydown', {key: 'Escape'});
    assert.strictEqual(holder.textContent, 'Новое');
    assert.strictEqual(saved.length, 1);
    edit = H.inlineEdit(holder, 'Новое', {save: () => Promise.reject(new Error('no'))});
    edit.input.value = 'Плохое';
    edit.input.fire('blur');
    await flush();
    assert.strictEqual(holder.textContent, 'Новое');
});

test('phones: a focused field the keyboard covers is brought into view', async () => {
    const vvListeners = {};
    const vv = {height: 400, offsetTop: 0, addEventListener(t, fn) { vvListeners[t] = fn; }};
    const {H, win} = lib({visualViewport: vv});
    const input = win.document.createElement('input');
    input.type = 'text';
    input.rect = {top: 600, bottom: 640};
    const box = win.document.createElement('input');
    box.type = 'checkbox';
    H.keepInView(win.document, win);
    win.document.activeElement = input;
    win.document.fire('focusin', {target: input});
    await win.clock.run(300);
    assert.deepStrictEqual(plain(input.scrolledIntoView), {block: 'center', behavior: 'smooth'});
    input.scrolledIntoView = null;
    input.rect = {top: 100, bottom: 140};
    vvListeners.resize();
    assert.strictEqual(input.scrolledIntoView, null);
    assert.ok(!H.isField(box) && H.isField(input));
});

// ---------------------------------------------------------------- the project's page

const PROJECT = read('project.js');

function projectPage(state, opts) {
    opts = opts || {};
    const builds = opts.builds || [{id: 9, number: 2, status: 'building', label: 'Собирается', trigger_label: 'Вручную',
        short: 'abc1234', message: 'fix', created: '2026-12-29T10:00:00Z', duration: null, error: ''}];
    const log = opts.log || [{text: '\x1b[32mStep 1\x1b[0m\n', next: 10, done: false,
        build: {number: 2, label: 'Собирается'}}, {text: 'Step 2\n', next: 17, done: true, build: {number: 2, label: 'Готово'}}];
    const env = {items: [{key: 'SECRET', updated: '2026-12-29T10:00:00Z'}], max: 50, max_value: 8000};
    const posted = [];
    const fetch = server({
        '/projects/1/state': () => state,
        '/projects/1/builds': () => ({builds, more: false}),
        '/projects/1/logs': (p) => (p.runtime ? {text: 'GET / 200\n', next: 10, done: false} : log.shift() || {text: '', next: 17, done: true}),
        '/projects/1/env': (p, body) => {
            if (body) {
                posted.push(body);
                if (body.op === 'set') env.items = [{key: body.key}].concat(env.items.filter((i) => i.key !== body.key));
                if (body.op === 'delete') env.items = env.items.filter((i) => i.key !== body.key);
                return Object.assign({ok: true}, env);
            }
            return env;
        },
        '/projects/1/action': (p, body) => {
            posted.push(body);
            return body.action === 'delete' ? {ok: true, redirect: '/projects/'} : {ok: true, state: Object.assign({}, state, {status: 'queued', label: 'В очереди'})};
        },
        '/projects/1/stats': (p) => ({period: p.period, series: {visits: [1, 2], cpu: [5, 10], mem: [30, 40]}}),
        '/projects/1/settings': (p, body) => { posted.push(body); return {ok: true, changed: ['slug'], state, branch: 'main'}; },
    });
    const win = makeWindow({fetch});
    if (opts.hash) win.location.hash = '#' + opts.hash;
    win.OLYMP_HOSTING_PROJECT = {
        id: 1, kind: state.kind, web: state.kind === 'web', manage: opts.manage !== false, restart: true, own: true,
        state, branch: 'main', repo: 'stud/site', statuses: {running: 'Работает'}, csrf: 'tok', lang: 'ru',
        max_env: 50, max_value: 8000,
        urls: {state: '/projects/1/state', logs: '/projects/1/logs', action: '/projects/1/action', env: '/projects/1/env',
            settings: '/projects/1/settings', stats: '/projects/1/stats', builds: '/projects/1/builds',
            check: '/projects/check-name', branches: '/projects/branches', index: '/projects/'},
        t: {rebuild: 'Пересобрать', restart: 'Перезапустить', stop: 'Остановить', start: 'Запустить', rollback: 'Откатить',
            delete: 'Удалить', unarchive: 'Вернуть', confirmDelete: 'Удалить проект?', confirmRollback: 'Откатить?',
            confirmEnv: 'Удалить переменную %s?', archivedUntil: 'В архиве до %s', buildN: 'Сборка №%s',
            runtime: 'Работа проекта', change: 'Изменить', remove: 'Удалить', saved: 'Сохранено', done: 'Готово',
            noEnv: 'Переменных нет', noBuilds: 'Сборок нет', noLog: 'Журнал пуст', copied: 'Скопировано', error: 'Ошибка'},
    };
    const doc = win.document;
    const tabs = (opts.tabs || ['builds', 'log', 'env', 'settings', 'stats']).map((name) => {
        const b = new El(doc, 'button');
        b.setAttribute('data-tab', name);
        doc.body.appendChild(b);
        doc.getElementById('hs-panel-' + name);
        return b;
    });
    ['build', 'runtime'].forEach((name) => {
        const p = new El(doc, 'button');
        p.setAttribute('data-log', name);
        doc.body.appendChild(p);
    });
    run(win, LIB, PROJECT);
    return {win, doc, fetch, posted, tabs, api: win.OlympHostingProject};
}

const RUNNING = {id: 1, name: 'Сайт', slug: 'site', kind: 'web', status: 'running', label: 'Работает', detail: '',
    url: 'https://site.oshsu.xyz/', build: {id: 9, number: 2, status: 'success'}, last_commit: {short: 'abc1234', message: 'fix'},
    rollback: false, current_build: 9, busy: false, archived_until: null};

test('the page paints its header and the buttons of its status', async () => {
    const {doc} = projectPage(RUNNING);
    assert.strictEqual(doc.getElementById('hs-badge').textContent, 'Работает');
    assert.ok(doc.getElementById('hs-badge').className.includes('hs-tone-ok'));
    assert.strictEqual(doc.getElementById('hs-url').textContent, 'site.oshsu.xyz');
    const buttons = doc.getElementById('hs-actions').querySelectorAll('[data-action]').map((b) => b.getAttribute('data-action'));
    assert.deepStrictEqual(buttons, ['rebuild', 'restart', 'stop', 'delete']);
});

test('a build log polls until done, without colour codes, then the builds are reloaded', async () => {
    const {win, doc, fetch} = projectPage(Object.assign({}, RUNNING, {status: 'building'}), {hash: 'log'});
    await win.clock.run(0);
    assert.strictEqual(doc.getElementById('hs-log').textContent, 'Step 1\n');
    assert.strictEqual(doc.getElementById('hs-log-title').textContent, 'Сборка №2 · Собирается');
    await win.clock.run(1200);
    assert.strictEqual(doc.getElementById('hs-log').textContent, 'Step 1\nStep 2\n');
    const logCalls = fetch.calls.filter((c) => c.url.startsWith('/projects/1/logs'));
    assert.deepStrictEqual(logCalls.map((c) => c.url), ['/projects/1/logs?after=0', '/projects/1/logs?after=10']);
    await win.clock.run(5000);
    assert.strictEqual(fetch.calls.filter((c) => c.url.startsWith('/projects/1/logs')).length, 2);
});

test('the running log is chosen with its pill and polls every 1.5 s', async () => {
    const {win, doc, fetch} = projectPage(RUNNING, {hash: 'log'});
    await win.clock.run(0);
    doc.querySelector('[data-log="runtime"]').click();
    await win.clock.run(0);
    assert.strictEqual(doc.getElementById('hs-log').textContent, 'GET / 200\n');
    assert.ok(doc.querySelector('[data-log="runtime"]').classList.contains('hs-pill-on'));
    await win.clock.run(1500);
    const runtime = fetch.calls.filter((c) => c.url.includes('runtime=1'));
    assert.deepStrictEqual(runtime.map((c) => c.url), ['/projects/1/logs?runtime=1&after=0', '/projects/1/logs?runtime=1&after=10']);
    // Leaving the section stops it.
    doc.querySelector('[data-tab="stats"]').click();
    await win.clock.run(6000);
    assert.strictEqual(fetch.calls.filter((c) => c.url.includes('runtime=1')).length, 2);
});

test('variables show names only; adding and deleting go through the site', async () => {
    const {win, doc, posted} = projectPage(RUNNING, {hash: 'env'});
    await win.clock.run(0);
    const list = doc.getElementById('hs-env-list');
    assert.strictEqual(list.querySelector('code').textContent, 'SECRET');
    assert.strictEqual(list.querySelector('span').textContent, '••••••••');
    assert.strictEqual(doc.getElementById('hs-env-count').textContent, '1 / 50');
    doc.getElementById('hs-env-key').value = 'API_TOKEN';
    doc.getElementById('hs-env-value').value = 'very-secret';
    doc.getElementById('hs-env-form').fire('submit');
    await win.clock.run(0);
    assert.deepStrictEqual(posted[0], {op: 'set', key: 'API_TOKEN', value: 'very-secret'});
    assert.strictEqual(doc.getElementById('hs-env-value').value, '');
    assert.ok(!list.textContent.includes('very-secret'));
    assert.strictEqual(list.querySelectorAll('li').length, 2);
    // Delete asks with the site's window first.
    const remove = list.querySelector('li').querySelectorAll('button')[1];
    remove.click();
    await win.clock.run(0);
    assert.deepStrictEqual(posted[1], {op: 'delete', key: 'API_TOKEN'});
    assert.strictEqual(list.querySelectorAll('li').length, 1);
});

test('delete asks first and leaves for the list; "No" sends nothing', async () => {
    const page = projectPage(RUNNING);
    page.win.answer = false;
    await page.api.act('delete');
    assert.strictEqual(page.posted.length, 0);
    page.win.answer = true;
    await page.api.act('delete');
    await flush();
    assert.deepStrictEqual(page.posted, [{action: 'delete'}]);
    assert.strictEqual(page.win.location.href, '/projects/');
});

test('rebuild takes the new status at once and polls fast', async () => {
    const page = projectPage(RUNNING);
    await page.api.act('rebuild');
    await flush();
    assert.strictEqual(page.api.state().status, 'queued');
    assert.strictEqual(page.doc.getElementById('hs-badge').textContent, 'В очереди');
    assert.deepStrictEqual(page.win.toasts.slice(-1), [['Готово', 'success']]);
    const before = page.fetch.calls.filter((c) => c.url === '/projects/1/state').length;
    await page.win.clock.run(2000);
    assert.strictEqual(page.fetch.calls.filter((c) => c.url === '/projects/1/state').length, before + 1);
});

test('the status is asked slowly when nothing changes, five times slower during an olympiad', async () => {
    const page = projectPage(RUNNING);
    const count = () => page.fetch.calls.filter((c) => c.url === '/projects/1/state').length;
    await page.win.clock.run(9999);
    assert.strictEqual(count(), 0);
    await page.win.clock.run(1);
    assert.strictEqual(count(), 1);
    const busy = projectPage(Object.assign({}, RUNNING, {busy: true}));
    const busyCount = () => busy.fetch.calls.filter((c) => c.url === '/projects/1/state').length;
    await busy.win.clock.run(49999);
    assert.strictEqual(busyCount(), 0);
    await busy.win.clock.run(1);
    assert.strictEqual(busyCount(), 1);
});

test('statistics are drawn for the chosen period', async () => {
    const page = projectPage(RUNNING, {hash: 'stats'});
    await page.win.clock.run(0);
    assert.ok(page.fetch.calls.some((c) => c.url === '/projects/1/stats?period=day'));
    assert.ok(page.doc.getElementById('hs-chart-cpu').querySelector('svg'));
    const week = new El(page.doc, 'button');
    week.setAttribute('data-period', 'week');
    page.api.loadStats('week');
    await page.win.clock.run(0);
    assert.ok(page.fetch.calls.some((c) => c.url === '/projects/1/stats?period=week'));
});

test('a teacher sees only the restart button and cannot rename', async () => {
    const page = projectPage(RUNNING, {manage: false, tabs: ['builds', 'log', 'stats']});
    const buttons = page.doc.getElementById('hs-actions').querySelectorAll('[data-action]').map((b) => b.getAttribute('data-action'));
    assert.deepStrictEqual(buttons, ['restart']);
    page.doc.getElementById('hs-name').click();
    assert.strictEqual(page.doc.getElementById('hs-name').querySelector('input'), null);
});

test('the owner renames the project in place', async () => {
    const page = projectPage(RUNNING);
    const title = page.doc.getElementById('hs-name');
    title.click();
    const input = title.querySelector('input');
    assert.ok(input);
    input.value = 'Магазин';
    input.fire('keydown', {key: 'Enter'});
    await flush();
    assert.deepStrictEqual(page.posted, [{action: 'rename', name: 'Магазин'}]);
    assert.strictEqual(title.textContent, 'Магазин');
});

test('settings are sent as one request; the address is checked first', async () => {
    const page = projectPage(RUNNING, {hash: 'settings'});
    await page.win.clock.run(0);
    const slug = page.doc.getElementById('hs-set-slug');
    slug.value = 'site';
    page.doc.getElementById('hs-settings-form').fire('submit');
    await flush();
    assert.strictEqual(page.posted.length, 1);
    assert.strictEqual(page.posted[0].slug, 'site');
});

// ---------------------------------------------------------------- the list and the creating form

const LIST = read('list.js');
const NEW = read('new.js');

test('the list polls only changing projects every 3 s and all of them every 30 s', async () => {
    const states = {1: {status: 'building', label: 'Собирается', last_commit: {short: 'a1', message: 'x'}}, 2: {status: 'running', label: 'Работает'}};
    const fetch = server({
        '/projects/1/state': () => states[1],
        '/projects/2/state': () => states[2],
    });
    const win = makeWindow({fetch});
    win.location.search = '?github=ok';
    win.location.pathname = '/projects/';
    win.OLYMP_HOSTING = {state: '/projects/0/state', statuses: {}};
    const doc = win.document;
    [1, 2].forEach((id) => {
        const li = new El(doc, 'li');
        li.setAttribute('data-project', id);
        li.setAttribute('data-status', states[id].status);
        const badge = new El(doc, 'span');
        badge.setAttribute('data-badge', '');
        const commit = new El(doc, 'div');
        commit.setAttribute('data-commit', '');
        li.appendChild(badge);
        li.appendChild(commit);
        doc.body.appendChild(li);
    });
    run(win, LIB, LIST);
    assert.strictEqual(win.replaced, '/projects/');
    await win.clock.run(3000);
    assert.deepStrictEqual(fetch.calls.map((c) => c.url), ['/projects/1/state']);
    states[1] = {status: 'running', label: 'Работает', last_commit: {short: 'b2', message: 'y'}};
    await win.clock.run(3000);
    const row = doc.querySelector('[data-project="1"]');
    assert.strictEqual(row.getAttribute('data-status'), 'running');
    assert.strictEqual(row.querySelector('[data-badge]').textContent, 'Работает');
    assert.strictEqual(row.querySelector('[data-commit]').textContent, 'b2 y');
    // Nothing changes now: the next round is the slow one, for both.
    const made = fetch.calls.length;
    await win.clock.run(29000);
    assert.strictEqual(fetch.calls.length, made);
    await win.clock.run(1500);
    assert.deepStrictEqual(fetch.calls.slice(made).map((c) => c.url).sort(), ['/projects/1/state', '/projects/2/state']);
});

test('the list polls fast while an order to the agent is not done yet, then slowly', async () => {
    let state = {id: 1, kind: 'web', status: 'stopped', label: 'Остановлен', changing: true};
    const fetch = server({'/projects/1/state': () => state});
    const win = makeWindow({fetch});
    win.location.pathname = '/projects/';
    win.OLYMP_HOSTING = {state: '/projects/0/state', statuses: {}, projects: {1: state}};
    const doc = win.document;
    const li = new El(doc, 'li');
    li.setAttribute('data-project', 1);
    li.setAttribute('data-status', 'stopped');
    doc.body.appendChild(li);
    run(win, LIB, LIST);
    await win.clock.run(3000);
    assert.strictEqual(fetch.calls.length, 1);
    state = {id: 1, kind: 'web', status: 'running', label: 'Работает', changing: false};
    await win.clock.run(3000);
    assert.strictEqual(li.getAttribute('data-status'), 'running');
    const made = fetch.calls.length;
    await win.clock.run(27000);
    assert.strictEqual(fetch.calls.length, made);
});

test('the list has the buttons the status allows; stop repaints the card, delete asks first', async () => {
    let state = {id: 1, kind: 'web', status: 'running', label: 'Работает', rollback: false};
    const posted = [];
    const fetch = server({
        '/projects/1/state': () => state,
        '/projects/1/action': (p, body) => {
            posted.push(body);
            if (body.action === 'delete') { state = Object.assign({}, state, {status: 'deleting', label: 'Удаляется'}); return {ok: true, redirect: '/projects/'}; }
            state = Object.assign({}, state, {status: 'stopped', label: 'Остановлен'});
            return {ok: true, state};
        },
    });
    const win = makeWindow({fetch});
    win.location.pathname = '/projects/';
    win.OLYMP_HOSTING = {state: '/projects/0/state', action: '/projects/0/action', statuses: {}, csrf: 'tok',
        manage: true, restart: true, projects: {1: state}, done: 'Готово', confirmDelete: 'Удалить?',
        t: {rebuild: 'Пересобрать', restart: 'Перезапустить', stop: 'Остановить', start: 'Запустить', delete: 'Удалить'}};
    const doc = win.document;
    const li = new El(doc, 'li');
    li.setAttribute('data-project', 1);
    li.setAttribute('data-status', 'running');
    const actions = new El(doc, 'div');
    actions.setAttribute('data-actions', '');
    li.appendChild(actions);
    doc.body.appendChild(li);
    run(win, LIB, LIST);
    const names = () => actions.querySelectorAll('[data-action]').map((b) => b.getAttribute('data-action'));
    assert.deepStrictEqual(names(), ['rebuild', 'restart', 'stop', 'delete']);
    assert.strictEqual(actions.querySelector('[data-action="stop"]').title, 'Остановить');
    actions.querySelector('[data-action="stop"]').fire('click');
    await flush();
    assert.deepStrictEqual(posted, [{action: 'stop'}]);
    assert.deepStrictEqual(names(), ['rebuild', 'start', 'delete']);
    assert.strictEqual(li.getAttribute('data-status'), 'stopped');
    // A poll with the same status keeps the very same buttons, so a tap in between is not lost.
    const start = actions.querySelector('[data-action="start"]');
    win.OlympHostingList.paint(li, state);
    assert.strictEqual(actions.querySelector('[data-action="start"]'), start);
    win.answer = false;
    actions.querySelector('[data-action="delete"]').fire('click');
    await flush();
    assert.strictEqual(posted.length, 1);
    win.answer = true;
    actions.querySelector('[data-action="delete"]').fire('click');
    await flush();
    assert.deepStrictEqual(posted[1], {action: 'delete'});
    assert.strictEqual(li.getAttribute('data-status'), 'deleting');
    assert.deepStrictEqual(names(), []);
});

function newPage(kind) {
    const repos = [{id: 1, full_name: 'stud/site', name: 'site', private: false, default_branch: 'dev'},
        {id: 2, full_name: 'stud/shop', name: 'shop', private: true, default_branch: 'main'}];
    const fetch = server({
        '/projects/repos': (p) => ({repos: repos.filter((r) => r.full_name.includes(p.q || ''))}),
        '/projects/branches': () => ({branches: ['main', 'dev']}),
        '/projects/detect': () => ({stack: 'django', label: 'Django'}),
        '/projects/check-name': (p) => (p.name ? {slug: 'stud-' + p.name, host: 'stud-' + p.name + '.oshsu.xyz'}
            : p.slug === 'taken' ? {ok: false, error: 'Этот адрес занят'} : {ok: true, slug: p.slug, host: p.slug + '.oshsu.xyz'}),
        '/projects/new/': () => ({http: 400, json: {error: 'Достигнут лимит проектов: 1'}}),
    });
    const win = makeWindow({fetch});
    win.OLYMP_HOSTING_NEW = {kind, repos: '/projects/repos', branches: '/projects/branches', detect: '/projects/detect',
        check: '/projects/check-name', create: '/projects/new/', domain: 'oshsu.xyz', csrf: 'tok',
        stacks: {auto: 'Определить само', django: 'Django', flask: 'Flask'},
        t: {nothing: 'Ничего не нашлось', branch: 'Ветка', detected: 'Определено:', needName: 'Введите название',
            needRepo: 'Выберите репозиторий', badSlug: 'Этот адрес занят', error: 'Ошибка'}};
    const doc = win.document;
    doc.getElementById('hs-form');
    run(win, LIB, NEW);
    return {win, doc, fetch, api: win.OlympHostingNew};
}

test('the repository picker: live search, arrows, Enter, then branches and the stack', async () => {
    const {win, doc, fetch} = newPage('web');
    const repo = doc.getElementById('hs-repo');
    repo.focus();
    repo.value = 'sh';
    repo.fire('input');
    await win.clock.run(300);
    const list = doc.getElementById('hs-repo-list');
    assert.strictEqual(list.hidden, false);
    assert.deepStrictEqual(list.querySelectorAll('[role="option"]').map((o) => o.textContent), ['stud/shop']);
    repo.value = '';
    repo.fire('input');
    await win.clock.run(300);
    assert.strictEqual(list.querySelectorAll('[role="option"]').length, 2);
    repo.fire('keydown', {key: 'ArrowDown'});
    assert.strictEqual(list.querySelectorAll('[role="option"]')[1].getAttribute('aria-selected'), 'true');
    repo.fire('keydown', {key: 'Enter'});
    await win.clock.run(1000);
    assert.strictEqual(repo.value, 'stud/shop');
    assert.strictEqual(list.hidden, true);
    assert.strictEqual(doc.getElementById('hs-name').value, 'shop');
    assert.strictEqual(doc.getElementById('hs-slug').value, 'stud-shop');
    const branch = doc.getElementById('hs-branch');
    assert.deepStrictEqual(branch.options.map((o) => o.value), ['main', 'dev']);
    assert.strictEqual(doc.getElementById('hs-stack').value, 'django');
    const searches = fetch.calls.filter((c) => c.url.startsWith('/projects/repos'));
    assert.strictEqual(searches.length, 2);
});

test('a stack picked by hand is not replaced by the guess', async () => {
    const {win, doc, api} = newPage('web');
    const stack = doc.getElementById('hs-stack');
    stack.value = 'flask';
    stack.fire('change');
    api.choose({full_name: 'stud/site', name: 'site', default_branch: 'dev'});
    await win.clock.run(1000);
    assert.strictEqual(stack.value, 'flask');
});

test('the address: suggested from the name, checked when typed, refusals shown as notices', async () => {
    const {win, doc, fetch} = newPage('app');
    const name = doc.getElementById('hs-name'), slug = doc.getElementById('hs-slug');
    name.value = 'base';
    name.fire('input');
    await win.clock.run(400);
    assert.strictEqual(slug.value, 'stud-base');
    slug.value = 'Taken!';
    slug.fire('input');
    assert.strictEqual(slug.value, 'taken');
    await win.clock.run(400);
    assert.strictEqual(doc.getElementById('hs-slug-state').textContent, 'Этот адрес занят');
    const ev = doc.getElementById('hs-form').fire('submit');
    assert.ok(ev.prevented);
    assert.ok(!fetch.calls.some((c) => c.url === '/projects/new/'));
    slug.value = 'mine';
    slug.fire('input');
    await win.clock.run(400);
    doc.getElementById('hs-form').fire('submit');
    await flush();
    const sent = fetch.calls.filter((c) => c.url === '/projects/new/');
    assert.strictEqual(sent.length, 1);
    assert.strictEqual(sent[0].opts.headers['X-CSRFToken'], 'tok');
    assert.deepStrictEqual(win.toasts.slice(-1), [['Достигнут лимит проектов: 1', 'error']]);
    assert.strictEqual(doc.getElementById('hs-submit').disabled, false);
});

test('no page script opens the browser\'s own dialogs', () => {
    for (const name of ['hosting.js', 'list.js', 'new.js', 'project.js']) {
        assert.ok(!/(^|[^\w.])(alert|confirm|prompt)\s*\(/m.test(read(name).replace(/OlympUI\.confirm/g, '')), name);
    }
});
