/* Tests of switching the language in the Compiler section (resources/editor/compiler.js):
 * a run started right after the switch goes out in the new language, not in the old one.
 *
 *     node scripts/dev/test_compiler_language.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'editor', 'compiler.js'), 'utf8');

/* Anything the page touches and these tests do not look at: every property and call gives another stub. */
function stub(store) {
    store = store || {};
    const target = function () {};
    return new Proxy(target, {
        get(t, prop) {
            if (prop in store) return store[prop];
            if (prop === 'then') return undefined;
            if (prop === Symbol.toPrimitive) return () => '';
            if (prop === Symbol.iterator) return function* () {};
            if (prop === 'length') return 0;
            if (typeof prop === 'symbol') return undefined;
            store[prop] = stub();
            return store[prop];
        },
        set(t, prop, value) { store[prop] = value; return true; },
        has(t, prop) { return prop in store; },
        apply() { return stub(); },
        construct() { return stub(); },
    });
}

function element(name) {
    const listeners = {};
    const inner = {};
    const el = stub({
        tagName: name, value: '', disabled: false, checked: false, children: [], options: [],
        style: stub(), classList: stub({contains: () => false}), dataset: stub(),
        addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
        removeEventListener() {},
        querySelector: (sel) => (inner[sel] = inner[sel] || element(sel)),
        querySelectorAll: () => [],
        appendChild(child) { el.children.push(child); return child; },
        getBoundingClientRect: () => ({left: 0, top: 0, width: 800, height: 600, right: 800, bottom: 600}),
    });
    el.fire = (type, extra) => (listeners[type] || []).forEach((fn) => fn(Object.assign(
        {type, target: el, preventDefault() {}, stopPropagation() {}}, extra || {})));
    return el;
}

const LANGUAGES = [
    {key: 'CPP17', name: 'GNU C++17', ext: 'cpp', ace: 'c_cpp'},
    {key: 'CSHARP', name: 'C# (.NET 10)', ext: 'cs', ace: 'csharp'},
    {key: 'FSHARP', name: 'F# (.NET 10)', ext: 'fs', ace: 'fsharp'},
    {key: 'PAS', name: 'Free Pascal', ext: 'pas', ace: 'pascal'},
    {key: 'PY3', name: 'Python 3.14', ext: 'py', ace: 'python'},
];

function loadPage() {
    const elements = {};
    const byId = (sel) => (elements[sel] = elements[sel] || element(sel));
    const docListeners = {};
    const storage = {};
    const runs = [];
    const errors = [];

    const document = stub({
        readyState: 'loading',
        visibilityState: 'visible',
        addEventListener(type, fn) { (docListeners[type] = docListeners[type] || []).push(fn); },
        getElementById: (id) => byId('#' + id),
        querySelector(sel) {
            if (sel === 'input[name=cc-mode]:checked') return {value: 'text'};
            return byId(sel);
        },
        querySelectorAll: () => [],
        createElement: (tag) => element(tag),
        createTextNode: (text) => ({textContent: text}),
        body: element('body'),
        documentElement: element('html'),
    });

    function Model(value) {
        this.value = value;
    }
    Model.prototype.getValue = function () { return this.value; };
    Model.prototype.setValue = function (v) { this.value = v; };
    Model.prototype.getOptions = function () { return {tabSize: 4}; };
    Model.prototype.onDidChangeContent = function () { return {dispose() {}}; };
    Model.prototype.dispose = function () {};

    function Runner() { this.url = 'https://runner.test'; }
    Runner.prototype.run = function (language, source) {
        runs.push({language, source});
        return Promise.resolve({status: 'ok', verdict: 'OK', stdout: '', stderr: '', exit_code: 0, time: 0, memory: 0});
    };
    Runner.prototype.getToken = () => Promise.resolve('token');

    const window = stub({
        OLYMP_WORKSPACE: {
            api: '/compiler/api/files/', languages: LANGUAGES, runnerEnabled: true, guest: true, user: 0,
            maxFiles: 500, loginUrl: '/accounts/login/?next=/compiler/', registerUrl: '/accounts/register/',
            shareBase: '/compiler/s/', downloadUrl: '/compiler/download/',
        },
        OLYMP_EDITOR: {csrf: 'x'},
        OlympEditor: stub({
            T: stub(), Runner, SCRATCH_HELLO: '', escape: (s) => String(s),
            monacoLanguage: (ace) => ace,
            create: () => Promise.resolve({editor: stub({hasTextFocus: () => false}), focus() {}}),
        }),
        monaco: {editor: {createModel: (v) => new Model(v), setModelLanguage() {}}},
        OlympUI: {toast: (text, kind) => { if (kind === 'error') errors.push(text); }, confirm: () => Promise.resolve(true)},
        addEventListener() {},
        innerWidth: 1280,
        innerHeight: 800,
        confirm: () => true,
        location: stub({href: 'https://olymp.test/compiler/', pathname: '/compiler/', search: '', hash: ''}),
    });

    const context = {
        window, document,
        localStorage: {
            getItem: (k) => (k in storage ? storage[k] : null),
            setItem: (k, v) => { storage[k] = String(v); },
            removeItem: (k) => { delete storage[k]; },
        },
        navigator: stub({userAgent: 'node'}),
        fetch: () => Promise.reject(new Error('no network in tests')),
        alert: (text) => errors.push(String(text)),
        setTimeout, clearTimeout, setInterval, clearInterval, requestAnimationFrame: (fn) => setTimeout(fn, 0),
        console, Promise, JSON, Object, Array, Date, Math, Error, RegExp, String, Number, Boolean, encodeURIComponent,
        decodeURIComponent, URL, Blob: function () {}, FileReader: function () {},
        ResizeObserver: function () { return {observe() {}, disconnect() {}}; },
        MutationObserver: function () { return {observe() {}, disconnect() {}}; },
    };
    window.document = document;
    window.localStorage = context.localStorage;
    vm.createContext(context);
    vm.runInContext(SOURCE, context, {filename: 'compiler.js'});
    (docListeners.DOMContentLoaded || []).forEach((fn) => fn());
    return {select: byId('#cc-language'), run: byId('#cc-run'), runs, errors};
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

test('a run right after switching the language uses the new language', async () => {
    const page = loadPage();
    await settle();
    page.select.value = 'CPP17';
    page.select.fire('change');
    await settle();

    for (const key of ['CSHARP', 'FSHARP', 'PAS', 'PY3', 'CPP17']) {
        page.select.value = key;
        page.select.fire('change');
        page.run.fire('click');   // no waiting for the save of the language
        await settle();
        const last = page.runs[page.runs.length - 1];
        assert.ok(last, 'nothing was run for ' + key + ': ' + page.errors.join('; '));
        assert.strictEqual(last.language, key);
    }
});

test('an untouched Hello World turns into the new language and runs in it', async () => {
    const page = loadPage();
    await settle();
    page.select.value = 'PY3';
    page.select.fire('change');
    await settle();
    page.run.fire('click');
    await settle();
    const before = page.runs[page.runs.length - 1];
    assert.strictEqual(before.language, 'PY3');
    assert.match(before.source, /print/);
    page.select.value = 'CSHARP';
    page.select.fire('change');
    page.run.fire('click');
    await settle();
    const after = page.runs[page.runs.length - 1];
    assert.strictEqual(after.language, 'CSHARP');
    assert.match(after.source, /Console\.WriteLine/);
});
