/* Tests of the live search (resources/live-search.js): lists that follow the search box while it is typed
 * in, and the people search that opens a profile.
 *
 *     node scripts/dev/test_live_search.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'live-search.js'), 'utf8');

function classList() {
    const set = new Set();
    return {
        add: (c) => set.add(c), remove: (c) => set.delete(c), contains: (c) => set.has(c),
        toggle: (c, on) => {
            const want = on === undefined ? !set.has(c) : !!on;
            if (want) set.add(c); else set.delete(c);
            return want;
        },
    };
}

function el(tag, attrs = {}, extra = {}) {
    const listeners = {};
    const node = Object.assign({
        tagName: tag.toUpperCase(),
        attrs: Object.assign({}, attrs),
        classList: classList(),
        listeners,
        children: [],
        parentNode: null,
        hidden: false,
        id: attrs.id || '',
        addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
        dispatchEvent(ev) { (listeners[ev.type] || []).forEach((fn) => fn(ev)); return true; },
        getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
        setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = String(v); },
        removeAttribute(k) { delete this.attrs[k]; },
        hasAttribute(k) { return k in this.attrs; },
        appendChild(child) { this.children.push(child); child.parentNode = this; return child; },
        replaceChild(fresh, old) {
            const i = this.children.indexOf(old);
            this.children[i] = fresh;
            fresh.parentNode = this;
            old.parentNode = null;
        },
        querySelectorAll() { return []; },
        getBoundingClientRect() { return {top: this.top || 0}; },
        scrollIntoView() { this.scrolled = true; },
        set textContent(v) { this.text = v; if (v === '') this.children = []; },
        get textContent() { return this.text || ''; },
    }, extra);
    return node;
}

function field(tag, name, value, attrs = {}) {
    const node = el(tag, Object.assign({name}, attrs));
    node.name = name;
    node.value = value;
    node.type = attrs.type || (tag === 'select' ? 'select-one' : 'text');
    node.disabled = 'disabled' in attrs;
    node.checked = 'checked' in attrs;
    node.multiple = 'multiple' in attrs;
    node.options = attrs.options || [];
    return node;
}

function fire(node, type, extra = {}) {
    const ev = Object.assign({type, target: node, preventDefault() { ev.prevented = true; }}, extra);
    (node.listeners[type] || []).forEach((fn) => fn(ev));
    // input and change reach the form too, as in a page
    if ((type === 'input' || type === 'change') && node.form) node.form.dispatchEvent(ev);
    return ev;
}

function setup({href = 'https://olymp.test/problems/?order=-difficulty&page=3', fields = [], live = '#list, #pages',
                keep = 'order', inputs = []} = {}) {
    const timers = [];
    const fetches = [];
    const replaced = [];
    const scans = [];

    const form = el('form', {'data-live': live, 'data-live-keep': keep, action: ''});
    form.elements = fields;
    fields.forEach((f) => { f.form = form; });

    const parent = el('div');
    const list = parent.appendChild(el('div', {id: 'list'}));
    const pages = parent.appendChild(el('div', {id: 'pages'}));
    const byId = {list, pages};

    const userInputs = inputs.map((attrs) => {
        const box = el('div', {class: 'us-box'});
        const input = field('input', attrs.name || 'handle', '', Object.assign({type: 'search', 'data-user-search': ''}, attrs));
        box.appendChild(input);
        input.parentNode = box;
        return input;
    });

    const document = {
        readyState: 'complete',
        querySelector(sel) { return byId[sel.replace('#', '')] || null; },
        querySelectorAll(sel) {
            if (sel === 'form[data-live]') return live ? [form] : [];
            if (sel === 'input[data-user-search]') return userInputs;
            return [];
        },
        createElement: (tag) => el(tag),
        importNode: (node) => { node.imported = true; return node; },
        addEventListener() {},
    };

    let nextPage = null;
    const window = {
        document,
        location: {href},
        history: {state: null, replaceState(state, title, url) { window.location.href = url; window.replaced = url; }},
        fetch(url, opts) {
            const call = {url, opts};
            fetches.push(call);
            return new Promise((resolve, reject) => { call.resolve = resolve; call.reject = reject; });
        },
        DOMParser: function () { this.parseFromString = () => nextPage; },
        AbortController: function () { this.signal = {}; this.abort = () => { this.aborted = true; }; },
        CustomEvent: function (type, init) { this.type = type; this.detail = init && init.detail; },
        matchMedia: () => ({matches: false}),
        scrollBy() {},
        infinite_scan: (node) => scans.push(node),
        URL, URLSearchParams,
        setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
        clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].fn = null; },
    };
    window.window = window;

    vm.runInNewContext(SOURCE, Object.assign({window, document, URL, URLSearchParams, CustomEvent: window.CustomEvent,
        setTimeout: window.setTimeout, clearTimeout: window.clearTimeout, fetch: window.fetch, Promise}, window));

    return {
        window, document, form, list, pages, fetches, replaced, scans, userInputs, timers,
        page(map) { nextPage = {querySelector: (sel) => (sel in map ? map[sel] : null)}; },
        flushTimers() { timers.splice(0).forEach((t) => t.fn && t.fn()); },
    };
}

async function settle() { for (let i = 0; i < 5; i++) await Promise.resolve(); }

test('typing waits for a pause, then asks for the list with the filled fields and the kept sorting', async () => {
    const search = field('input', 'search', '', {type: 'search'});
    const cat = field('select', 'category', '');
    const hidden = field('input', 'difficulty_start', '1', {type: 'hidden', disabled: ''});
    const box = field('input', 'hide_solved', '1', {type: 'checkbox'});
    const s = setup({fields: [search, cat, hidden, box]});

    search.value = '  би';
    fire(search, 'input');
    search.value = '  бисер ';
    fire(search, 'input');
    assert.strictEqual(s.fetches.length, 0, 'nothing is asked for while typing');
    s.flushTimers();
    assert.strictEqual(s.fetches.length, 1, 'one request after the pause');
    const url = new URL(s.fetches[0].url);
    assert.strictEqual(url.pathname, '/problems/');
    assert.strictEqual(url.searchParams.get('search'), 'бисер', 'trimmed');
    assert.strictEqual(url.searchParams.get('order'), '-difficulty', 'the sorting is kept');
    assert.strictEqual(url.searchParams.get('page'), null, 'a new search starts on the first page');
    assert.strictEqual(url.searchParams.has('category'), false, 'empty lists are left out');
    assert.strictEqual(url.searchParams.has('difficulty_start'), false, 'switched off fields are left out');
    assert.strictEqual(url.searchParams.has('hide_solved'), false, 'boxes not ticked are left out');
    assert.strictEqual(s.fetches[0].opts.headers['X-Requested-With'], 'XMLHttpRequest');
    assert.ok(s.list.classList.contains('live-busy'), 'the old rows fade while the new ones load');
});

test('the answer replaces the named parts and the address follows', async () => {
    const search = field('input', 'search', '', {type: 'search'});
    const s = setup({fields: [search]});
    search.value = 'abc';
    fire(search, 'input');
    s.flushTimers();
    const freshList = el('div', {id: 'list'});
    const freshPages = el('div', {id: 'pages'});
    s.page({'#list': freshList, '#pages': freshPages});
    s.fetches[0].resolve({ok: true, text: () => Promise.resolve('<html>')});
    await settle();
    const parent = freshList.parentNode;
    assert.ok(parent && parent.children.includes(freshList) && parent.children.includes(freshPages));
    assert.ok(!parent.children.includes(s.list), 'old rows are gone');
    assert.ok(freshList.imported);
    assert.strictEqual(s.window.replaced, s.fetches[0].url, 'the address bar shows the search');
    assert.deepStrictEqual(s.scans, [freshList, freshPages], 'long lists load their next pages again');
});

test('an older answer that comes late is dropped', async () => {
    const search = field('input', 'search', '', {type: 'search'});
    const s = setup({fields: [search]});
    search.value = 'a';
    fire(search, 'input');
    s.flushTimers();
    search.value = 'ab';
    fire(search, 'input');
    s.flushTimers();
    assert.strictEqual(s.fetches.length, 2);
    const fresh = el('div', {id: 'list'});
    s.page({'#list': fresh, '#pages': el('div', {id: 'pages'})});
    s.fetches[0].resolve({ok: true, text: () => Promise.resolve('')});
    await settle();
    assert.strictEqual(s.window.replaced, undefined, 'the first answer is not shown');
    s.fetches[1].resolve({ok: true, text: () => Promise.resolve('')});
    await settle();
    assert.strictEqual(new URL(s.window.replaced).searchParams.get('search'), 'ab');
});

test('the same address is not asked for twice; Enter asks at once and stays on the page', () => {
    const search = field('input', 'search', 'x', {type: 'search'});
    const s = setup({fields: [search]});
    fire(search, 'input');
    s.flushTimers();
    assert.strictEqual(s.fetches.length, 0, 'nothing changed since the page was opened');
    const ev = fire(s.form, 'submit');
    assert.ok(ev.prevented, 'the page is not left');
    assert.strictEqual(s.fetches.length, 1);
});

test('lists and boxes apply at once; boxes left to the page script wait for it', () => {
    const cat = field('select', 'category', '');
    const box = field('input', 'hide_solved', '1', {type: 'checkbox', 'data-live-manual': ''});
    const s = setup({fields: [cat, box]});
    cat.value = '3';
    fire(cat, 'change');
    assert.strictEqual(s.fetches.length, 1, 'no pause for a list');
    assert.strictEqual(new URL(s.fetches[0].url).searchParams.get('category'), '3');
    box.checked = true;
    fire(box, 'change');
    assert.strictEqual(s.fetches.length, 1, 'the page script saves the box first');
    s.form.dispatchEvent({type: 'live:refresh'});
    assert.strictEqual(s.fetches.length, 2);
    assert.strictEqual(new URL(s.fetches[1].url).searchParams.get('hide_solved'), '1');
});

test('a page of another shape opens as a whole', async () => {
    const search = field('input', 'search', '', {type: 'search'});
    const s = setup({fields: [search]});
    search.value = 'q';
    fire(search, 'input');
    s.flushTimers();
    s.page({});  // a sign-in page: none of the parts
    s.fetches[0].resolve({ok: true, text: () => Promise.resolve('')});
    await settle();
    assert.strictEqual(s.window.location.href, s.fetches[0].url);
    assert.strictEqual(s.window.replaced, undefined);
});

/* ---------- the people search ---------- */

function people(extra = {}) {
    return setup({live: '', fields: [], inputs: [Object.assign({id: 'search-handle', 'data-url': '/widgets/select2/user_search',
        'data-href': '/user/__username__', 'data-empty': 'Не найдено'}, extra)]});
}

const ZARINA = {id: 'zarina', text: 'zarina', gravatar_url: '/a.png', display_rank: 'rate-newbie'};
const ZAR = {id: 'zar', text: 'zar', gravatar_url: '/b.png', display_rank: ''};

test('people show up under the box and each leads to the profile', async () => {
    const s = people();
    const input = s.userInputs[0];
    const list = input.parentNode.children[1];
    assert.strictEqual(list.className, 'us-list');
    assert.ok(list.hidden);
    assert.strictEqual(input.getAttribute('role'), 'combobox');
    assert.strictEqual(input.getAttribute('autocomplete'), 'off');

    input.value = 'za';
    fire(input, 'input');
    s.flushTimers();
    assert.strictEqual(s.fetches.length, 1);
    const url = new URL(s.fetches[0].url, 'https://olymp.test/');
    assert.strictEqual(url.pathname, '/widgets/select2/user_search');
    assert.strictEqual(url.searchParams.get('term'), 'za');
    s.fetches[0].resolve({ok: true, json: () => Promise.resolve({results: [ZARINA, ZAR]})});
    await settle();
    assert.strictEqual(list.hidden, false);
    assert.strictEqual(input.getAttribute('aria-expanded'), 'true');
    assert.strictEqual(list.children.length, 2);
    const link = list.children[0].children[0];
    assert.strictEqual(link.href, '/user/zarina');
    assert.strictEqual(link.children[0].src, '/a.png');
    assert.strictEqual(link.children[1].textContent, 'zarina');
    assert.strictEqual(link.children[1].className, 'rate-newbie');
});

test('Enter opens the exact name, arrows choose another, Escape closes', async () => {
    const s = people();
    const input = s.userInputs[0];
    const list = input.parentNode.children[1];
    input.value = 'Zar';
    fire(input, 'input');
    s.flushTimers();
    s.fetches[0].resolve({ok: true, json: () => Promise.resolve({results: [ZARINA, ZAR]})});
    await settle();

    let ev = fire(input, 'keydown', {key: 'Enter'});
    assert.ok(ev.prevented);
    assert.strictEqual(s.window.location.href, '/user/zar', 'the exact name, in any case');

    fire(input, 'keydown', {key: 'ArrowDown'});
    assert.ok(list.children[0].classList.contains('on'));
    fire(input, 'keydown', {key: 'Enter'});
    assert.strictEqual(s.window.location.href, '/user/zarina', 'the chosen one');

    fire(input, 'keydown', {key: 'Escape'});
    assert.ok(list.hidden);
});

test('Enter while the list is still coming opens the person when it arrives', async () => {
    const s = people({'data-href': '/contest/c1/participation/__username__'});
    const input = s.userInputs[0];
    input.value = 'zarina';
    fire(input, 'input');
    fire(input, 'keydown', {key: 'Enter'});
    assert.strictEqual(s.fetches.length, 1, 'asked at once, without the pause');
    s.fetches[0].resolve({ok: true, json: () => Promise.resolve({results: [ZARINA]})});
    await settle();
    assert.strictEqual(s.window.location.href, '/contest/c1/participation/zarina');
});

test('nobody found: a short note; an empty box closes the list without asking', async () => {
    const s = people();
    const input = s.userInputs[0];
    const list = input.parentNode.children[1];
    input.value = 'qqq';
    fire(input, 'input');
    s.flushTimers();
    s.fetches[0].resolve({ok: true, json: () => Promise.resolve({results: []})});
    await settle();
    assert.strictEqual(list.children.length, 1);
    assert.strictEqual(list.children[0].className, 'us-none');
    assert.strictEqual(list.children[0].textContent, 'Не найдено');
    let ev = fire(input, 'keydown', {key: 'Enter'});
    assert.ok(ev.prevented);
    assert.notStrictEqual(s.window.location.href.indexOf('/user/'), 0, 'nowhere to go');

    input.value = '';
    fire(input, 'input');
    assert.ok(list.hidden);
    assert.strictEqual(s.fetches.length, 1);
});
