/* Tests of the dialog page script (resources/messages/messages.js) and the list of dialogs (list.js) on a small
 * fake page: messages drawn as plain text, own ones with ticks that only go forward, days and groups, edits and
 * deletions from the poll, older messages when scrolled up, the menu of a message (a right click, a long press) with
 * answer, copy, forward, edit, delete for me / for everyone and a complaint, all through the site's own windows.
 *
 *     node scripts/dev/test_messages_dialog.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const DIR = path.join(__dirname, '..', '..', 'resources', 'messages');
const DIALOG = fs.readFileSync(path.join(DIR, 'messages.js'), 'utf8');
const LIST = fs.readFileSync(path.join(DIR, 'list.js'), 'utf8');

/* ---------- a small DOM ---------- */

function parse(selector) {
    return selector.trim().split(/\s+/).map((part) => {
        const simple = {tag: null, id: null, classes: [], attrs: []};
        const re = /([.#]?[\w-]+)|\[([\w-]+)(?:="?([^"\]]*)"?)?\]/g;
        let m;
        while ((m = re.exec(part))) {
            if (m[2]) simple.attrs.push([m[2], m[3]]);
            else if (m[1][0] === '.') simple.classes.push(m[1].slice(1));
            else if (m[1][0] === '#') simple.id = m[1].slice(1);
            else simple.tag = m[1].toUpperCase();
        }
        return simple;
    });
}

function matchSimple(node, s) {
    if (!node || node.nodeType !== 1) return false;
    if (s.tag && node.tagName !== s.tag) return false;
    if (s.id && node.id !== s.id) return false;
    const cls = node.classList;
    if (s.classes.some((c) => !cls.contains(c))) return false;
    return s.attrs.every(([k, v]) => {
        const have = node.getAttribute(k);
        return v === undefined ? have !== null : have === v;
    });
}

function matches(node, selector) {
    return selector.split(',').some((one) => {
        const chain = parse(one);
        if (!matchSimple(node, chain[chain.length - 1])) return false;
        let i = chain.length - 2;
        let up = node.parentNode;
        while (i >= 0 && up) {
            if (matchSimple(up, chain[i])) i--;
            up = up.parentNode;
        }
        return i < 0;
    });
}

class ClassList {
    constructor(node) { this.node = node; }
    list() { return (this.node.getAttribute('class') || '').split(/\s+/).filter(Boolean); }
    set(list) { this.node.setAttribute('class', list.join(' ')); }
    contains(c) { return this.list().includes(c); }
    add(c) { if (!this.contains(c)) this.set(this.list().concat(c)); }
    remove(c) { this.set(this.list().filter((x) => x !== c)); }
    toggle(c, on) {
        if (on === undefined) on = !this.contains(c);
        if (on) this.add(c); else this.remove(c);
        return on;
    }
}

class Text {
    constructor(text) { this.nodeType = 3; this.data = String(text); this.parentNode = null; }
    get textContent() { return this.data; }
}

class El {
    constructor(tag, doc) {
        this.nodeType = 1;
        this.tagName = tag.toUpperCase();
        this.ownerDocument = doc;
        this.attrs = {};
        this.childNodes = [];
        this.parentNode = null;
        this.style = {};
        this.classList = new ClassList(this);
        this.on = {};
        this.hidden = false;
        this.value = '';
        this.scrollTop = 0;
        this.scrollHeight = 1000;
        this.clientHeight = 500;
        this.offsetWidth = 200;
        this.offsetHeight = 180;
    }
    get id() { return this.getAttribute('id') || ''; }
    set id(v) { this.setAttribute('id', v); }
    get className() { return this.getAttribute('class') || ''; }
    set className(v) { this.setAttribute('class', v); }
    get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
    get firstChild() { return this.childNodes[0] || null; }
    get textContent() { return this.childNodes.map((c) => c.textContent).join(''); }
    set textContent(v) { this.childNodes.forEach((c) => { c.parentNode = null; }); this.childNodes = []; if (v !== '' && v != null) this.appendChild(new Text(v)); }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
    hasAttribute(k) { return this.getAttribute(k) !== null; }
    removeAttribute(k) { delete this.attrs[k]; }
    detach(c) { if (c.parentNode) c.parentNode.removeChild(c); }
    appendChild(c) { this.detach(c); c.parentNode = this; this.childNodes.push(c); return c; }
    insertBefore(c, ref) {
        if (!ref) return this.appendChild(c);
        this.detach(c);
        c.parentNode = this;
        this.childNodes.splice(this.childNodes.indexOf(ref), 0, c);
        return c;
    }
    removeChild(c) { this.childNodes = this.childNodes.filter((x) => x !== c); c.parentNode = null; return c; }
    replaceChild(fresh, old) {
        this.detach(fresh);
        this.childNodes[this.childNodes.indexOf(old)] = fresh;
        fresh.parentNode = this;
        old.parentNode = null;
        return old;
    }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    contains(n) { while (n) { if (n === this) return true; n = n.parentNode; } return false; }
    all() { return this.children.flatMap((c) => [c, ...c.all()]); }
    querySelectorAll(sel) { return this.all().filter((n) => matches(n, sel)); }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    matches(sel) { return matches(this, sel); }
    closest(sel) { let n = this; while (n && n.nodeType === 1) { if (matches(n, sel)) return n; n = n.parentNode; } return null; }
    addEventListener(type, fn) { (this.on[type] = this.on[type] || []).push(fn); }
    removeEventListener(type, fn) { this.on[type] = (this.on[type] || []).filter((f) => f !== fn); }
    dispatch(type, extra) {
        const e = Object.assign({type, target: this, defaultPrevented: false, stopped: false,
                                 preventDefault() { this.defaultPrevented = true; },
                                 stopPropagation() { this.stopped = true; }}, extra || {});
        let n = this;
        while (n && !e.stopped) {
            (n.on[type] || []).slice().forEach((fn) => fn(e));
            n = n.parentNode || (n === this.ownerDocument.documentElement ? null : null);
        }
        if (!e.stopped) (this.ownerDocument.on[type] || []).slice().forEach((fn) => fn(e));
        return e;
    }
    click() { return this.dispatch('click'); }
    focus() { this.ownerDocument.activeElement = this; }
    select() {}
    setSelectionRange() {}
    getBoundingClientRect() { return {left: 100, right: 300, top: 200, bottom: 240}; }
    get offsetParent() { return this.hidden ? null : {}; }
    set innerHTML(html) { this.textContent = ''; this.html = html; }
}

function makeDocument() {
    const doc = {on: {}, activeElement: null, visibilityState: 'visible'};
    doc.documentElement = new El('html', doc);
    doc.body = new El('body', doc);
    doc.documentElement.appendChild(doc.body);
    doc.createElement = (tag) => new El(tag, doc);
    doc.createElementNS = (ns, tag) => new El(tag, doc);
    doc.createTextNode = (text) => new Text(text);
    doc.getElementById = (id) => doc.documentElement.querySelector('#' + id);
    doc.querySelector = (sel) => doc.documentElement.querySelector(sel);
    doc.querySelectorAll = (sel) => doc.documentElement.querySelectorAll(sel);
    doc.addEventListener = (type, fn) => { (doc.on[type] = doc.on[type] || []).push(fn); };
    doc.removeEventListener = (type, fn) => { doc.on[type] = (doc.on[type] || []).filter((f) => f !== fn); };
    doc.execCommand = () => true;
    return doc;
}

function add(doc, parent, tag, attrs) {
    const node = doc.createElement(tag);
    Object.keys(attrs || {}).forEach((k) => {
        if (k === 'hidden') node.hidden = attrs[k]; else node.setAttribute(k, attrs[k]);
    });
    parent.appendChild(node);
    return node;
}

/* ---------- the page ---------- */

const T = {error: 'Not sent', sent: 'Sent', delivered: 'Delivered', read: 'Read', you: 'You', reply: 'Reply',
           copy: 'Copy', forward: 'Forward', edit: 'Edit', delete_me: 'Delete for me',
           delete_all: 'Delete for everyone', report: 'Report', copied: 'Copied', deleted: 'Message deleted',
           edited: 'edited', forwarded: 'Forwarded', editing: 'Editing', reported: 'Complaint sent',
           ask_delete_me: 'Delete for you?', ask_delete_all: 'Delete for everyone?', ask_report: 'Complain?',
           delete: 'Delete', send_report: 'Report', forward_to: 'Forward to', forwarded_to: 'Forwarded!',
           cancel: 'Cancel', search: 'Search', nobody: 'Nobody', menu: 'Menu'};

const iso = (h, m, day) => new Date(2026, 11, day || 31, h, m || 0).toISOString();
const NOW = new Date(2026, 11, 31, 18, 0).getTime();

function setup(opts) {
    opts = opts || {};
    const doc = makeDocument();
    const list = add(doc, doc.body, 'div', {id: 'pm-list'});
    const ul = add(doc, list, 'ul', {class: 'pm-dialogs'});
    (opts.people || ['bob', 'cat']).forEach((user) => {
        const li = add(doc, ul, 'li', {class: 'pm-dialog', 'data-user': user, 'data-name': user === 'cat' ? 'Кот Мурзик' : ''});
        const a = add(doc, li, 'a');
        add(doc, a, 'img', {src: '/avatar/' + user + '.svg'});
    });
    add(doc, doc.body, 'span', {id: 'pm-presence', class: 'pm-presence'});
    const chat = add(doc, doc.body, 'div', {id: 'pm-chat'});
    if (opts.older) add(doc, chat, 'a', {id: 'pm-older', href: '?before=1'});
    const empty = add(doc, chat, 'p', {id: 'pm-empty'});
    add(doc, doc.body, 'button', {id: 'pm-down', hidden: true});
    const bar = add(doc, doc.body, 'div', {id: 'pm-bar', hidden: true});
    add(doc, bar, 'i', {id: 'pm-bar-icon'});
    add(doc, bar, 'b', {id: 'pm-bar-title'});
    add(doc, bar, 'span', {id: 'pm-bar-text'});
    add(doc, bar, 'button', {id: 'pm-bar-close'});
    const form = add(doc, doc.body, 'form', {id: 'pm-form'});
    add(doc, form, 'input', {id: 'pm-reply-to'});
    const input = add(doc, form, 'textarea', {id: 'pm-text'});
    add(doc, form, 'button', {type: 'submit'});
    add(doc, doc.body, 'p', {id: 'pm-error', hidden: true});
    const menuBtn = add(doc, doc.body, 'button', {id: 'pm-menu-btn'});
    const headMenu = add(doc, doc.body, 'div', {id: 'pm-menu-list', hidden: true});
    add(doc, headMenu, 'button', {role: 'menuitem'});

    const calls = [];
    const answers = opts.answers || [];
    const routes = opts.routes || {};
    const timers = [];
    const toasts = [];
    const asked = [];
    let reloaded = false;
    let copied = null;
    class FakeDate extends Date {
        constructor(...a) { if (a.length) super(...a); else super(NOW); }
        static now() { return NOW; }
    }
    class FormData {
        constructor() { this.list = []; }
        append(k, v) { this.list.push([k, String(v)]); }
        all(k) { return this.list.filter((e) => e[0] === k).map((e) => e[1]); }
    }
    const win = {
        OLYMP_PM: {list: '', t: {today: 'Today', yesterday: 'Yesterday', day: '{day} {month}',
                   day_year: '{day} {month} {year}', months: ['January', 'February', 'March', 'April', 'May', 'June',
                   'July', 'August', 'September', 'October', 'November', 'December']}},
        OLYMP_DIALOG: Object.assign({poll: '/messages/bob/poll', send: '/messages/bob/send', edit: '/messages/edit/0',
                       remove: '/messages/delete/0', forward: '/messages/forward/0', report: '/messages/report/0',
                       csrf: 't', other: 'bob', newest: 0, now: '2026-12-31T12:00:00+00:00', hasOlder: !!opts.older,
                       chat: opts.chat || [], t: T}, opts.cfg || {}),
        OlympUI: {
            confirm: (text, o) => { asked.push([text, o && o.yes]); return Promise.resolve(opts.yes !== false); },
            toast: (text, kind) => toasts.push([text, kind || 'success']),
        },
        location: {reload() { reloaded = true; }},
        innerWidth: 1280, innerHeight: 800,
        matchMedia: () => ({matches: true}),
        addEventListener: () => {},
    };
    const navigator = {clipboard: {writeText: (t) => { copied = t; return Promise.resolve(); }}};
    const sandbox = {
        window: win, document: doc, navigator, Promise, JSON, Math, Date: FakeDate, FormData, Array, Object, String,
        encodeURIComponent, isNaN, Error,
        setTimeout: (fn, ms) => { if (!ms) { fn(); return 0; } timers.push({fn, ms}); return timers.length; },
        clearTimeout: (id) => { if (id && timers[id - 1]) timers[id - 1].fn = null; },
        setInterval: () => 0,
        fetch: (url, init) => {
            const method = (init && init.method) || 'GET';
            calls.push({url, method, body: init && init.body});
            const route = routes[url.split('?')[0]];
            const answer = method === 'POST' && route ? route(init.body, url) : (answers.shift() || {messages: []});
            return Promise.resolve({ok: true, json: () => answer, text: () => ''});
        },
    };
    win.fetch = sandbox.fetch;
    win.FormData = FormData;
    vm.createContext(sandbox);
    vm.runInContext(LIST, sandbox);
    vm.runInContext(DIALOG, sandbox);
    const runTimers = (ms) => {
        timers.splice(0).forEach((t) => { if (t.fn && t.ms <= ms) t.fn(); else if (t.fn) timers.push(t); });
    };
    return {doc, chat, empty, input, form, bar, menuBtn, headMenu, calls, toasts, asked, win, runTimers,
            api: win.OlympPmDialog, pm: win.OlympPm, copied: () => copied, isReloaded: () => reloaded};
}

const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };

async function poll(env) {
    env.doc.on.visibilitychange.forEach((fn) => fn());
    await settle();
}

const msg = (id, extra) => Object.assign({id, mine: false, text: 'm' + id, time: iso(10, id), deleted: false,
                                          edited: false, forwarded: false}, extra || {});
const mine = (id, extra) => msg(id, Object.assign({mine: true, status: 'sent'}, extra || {}));
const boxes = (env) => env.chat.querySelectorAll('.pm-msg');
const box = (env, id) => env.chat.querySelector('.pm-msg[data-id="' + id + '"]');
const text = (env, id) => box(env, id).querySelector('.pm-text').childNodes[0].textContent;

/* ---------- drawing and the poll ---------- */

test('the first messages come from the page, as text, own ones with ticks', () => {
    const env = setup({chat: [msg(1, {text: '<b>hi</b>'}), mine(2, {status: 'read'})]});
    assert.deepStrictEqual(boxes(env).map((b) => b.className), ['pm-msg pm-first', 'pm-msg pm-mine pm-first']);
    assert.strictEqual(text(env, 1), '<b>hi</b>');
    assert.strictEqual(box(env, 1).querySelector('.pm-text').querySelector('b'), null);
    assert.strictEqual(box(env, 1).querySelector('.pm-tick'), null);
    assert.strictEqual(box(env, 2).querySelector('.pm-tick').getAttribute('class'), 'pm-tick pm-read');
    assert.strictEqual(box(env, 2).querySelector('.pm-time').textContent, '10:02');
    assert.strictEqual(env.empty.hidden, true);
});

test('days get their lines and messages in a row of one person are grouped', () => {
    const env = setup({chat: [msg(1, {time: iso(9, 0, 14)}), msg(2, {time: iso(9, 1, 14)}),
                              msg(3, {time: iso(9, 30, 14)}), mine(4, {time: iso(9, 31, 14)}),
                              msg(5, {time: iso(8, 0, 30)}), msg(6, {time: iso(8, 1, 31)})]});
    const days = env.chat.querySelectorAll('.pm-day').map((d) => d.textContent);
    assert.deepStrictEqual(days, ['14 December', 'Yesterday', 'Today']);
    const first = boxes(env).map((b) => b.classList.contains('pm-first'));
    assert.deepStrictEqual(first, [true, false, true, true, true, true]);
    // Each day line stands right before the first message of its day.
    const order = env.chat.children.map((c) => (c.classList.contains('pm-day') ? 'day' : c.getAttribute('data-id')));
    assert.deepStrictEqual(order.filter((x) => x), ['day', '1', '2', '3', '4', 'day', '5', 'day', '6']);
});

test('the poll adds new messages once and asks after the newest and since the last answer', async () => {
    const env = setup({cfg: {newest: 5}, answers: [
        {messages: [msg(7)], now: '2026-12-31T12:00:04+00:00'},
        {messages: [msg(7)], now: '2026-12-31T12:00:08+00:00'},
    ]});
    await poll(env);
    assert.strictEqual(env.calls[0].url, '/messages/bob/poll?after=5&since=2026-12-31T12%3A00%3A00%2B00%3A00');
    await poll(env);
    assert.strictEqual(env.calls[1].url, '/messages/bob/poll?after=7&since=2026-12-31T12%3A00%3A04%2B00%3A00');
    assert.strictEqual(boxes(env).length, 1);
    assert.strictEqual(env.empty.hidden, true);
});

test('edits and deletions come through the poll, in place', async () => {
    const env = setup({chat: [msg(1), mine(2), msg(3)], cfg: {newest: 3}, answers: [
        {messages: [], changed: [msg(1, {text: 'fixed', edited: true}), mine(2, {deleted: true, text: ''}),
                                 {id: 3, gone: true}]},
    ]});
    await poll(env);
    assert.deepStrictEqual(boxes(env).map((b) => b.getAttribute('data-id')), ['1', '2']);
    assert.strictEqual(text(env, 1), 'fixed');
    assert.strictEqual(box(env, 1).querySelector('.pm-edited').textContent, 'edited');
    assert.ok(box(env, 2).classList.contains('pm-deleted'));
    assert.strictEqual(box(env, 2).querySelector('.pm-gone').textContent, 'Message deleted');
    assert.strictEqual(box(env, 2).querySelector('.pm-tick'), null);
});

test('an edit of a message the page does not show is not drawn; a deletion reaches the quotes of it', async () => {
    const env = setup({chat: [msg(20), mine(21, {reply: {id: 20, mine: false, text: 'm20', deleted: false}})],
                       cfg: {newest: 21}, answers: [{messages: [], changed: [msg(3, {edited: true}),
                                                                           msg(20, {deleted: true, text: ''})]}]});
    await poll(env);
    assert.deepStrictEqual(boxes(env).map((b) => b.getAttribute('data-id')), ['20', '21']);
    const quote = box(env, 21).querySelector('.pm-quote');
    assert.ok(quote.classList.contains('pm-quote-gone'));
    assert.strictEqual(quote.querySelector('span').textContent, 'Message deleted');
});

test('answers, forwards and quotes are drawn', () => {
    const env = setup({chat: [mine(1), msg(2, {reply: {id: 1, mine: true, text: 'm1', deleted: false}}),
                              msg(3, {forwarded: true, reply: {id: 9, mine: false, text: '', deleted: true}})]});
    const quote = box(env, 2).querySelector('.pm-quote');
    assert.strictEqual(quote.getAttribute('data-to'), '1');
    assert.strictEqual(quote.textContent, 'Youm1');
    assert.strictEqual(box(env, 3).querySelector('.pm-fwd').textContent, 'Forwarded');
    assert.strictEqual(box(env, 3).querySelector('.pm-quote').textContent, 'bobMessage deleted');
    quote.click();
    assert.ok(box(env, 1).classList.contains('pm-flash'));
});

test('a locked answer reloads the page', async () => {
    const env = setup({answers: [{locked: true, messages: []}]});
    await poll(env);
    assert.ok(env.isReloaded());
});

test('own messages get ticks that turn delivered and read, never back', async () => {
    const env = setup({answers: [
        {messages: [mine(10), mine(11), msg(12)], delivered: 0, read: 0},
        {messages: [], delivered: 11, read: 10},
        {messages: [], delivered: 0, read: 0},
    ]});
    const status = (id) => box(env, id).querySelector('.pm-tick').getAttribute('class');
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-sent');
    assert.strictEqual(box(env, 10).querySelector('.pm-tick').children.length, 2);
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-read');
    assert.strictEqual(status(11), 'pm-tick pm-delivered');
    assert.strictEqual(box(env, 10).querySelector('.pm-tick').getAttribute('aria-label'), 'Read');
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-read');
    assert.strictEqual(status(11), 'pm-tick pm-delivered');
});

test('the line under the name follows the poll', async () => {
    const env = setup({answers: [
        {messages: [], presence: {online: false, text: 'был(а) сегодня в 14:05'}},
        {messages: [], presence: {online: false, text: ''}},
        {messages: [], presence: {online: true, text: 'в сети'}},
    ]});
    const line = env.doc.getElementById('pm-presence');
    await poll(env);
    assert.strictEqual(line.textContent, 'был(а) сегодня в 14:05');
    assert.strictEqual(line.hidden, false);
    await poll(env);
    assert.strictEqual(line.hidden, true);
    await poll(env);
    assert.strictEqual(line.className, 'pm-presence pm-online');
});

test('older messages load when the dialog is scrolled up, and the view stays put', async () => {
    const env = setup({older: true, chat: [msg(50), msg(51)], answers: [{older: [msg(48), msg(49)], has_older: false}]});
    env.chat.scrollTop = 10;
    env.chat.dispatch('scroll');
    await settle();
    assert.strictEqual(env.calls[0].url, '/messages/bob/poll?before=50');
    assert.deepStrictEqual(boxes(env).map((b) => b.getAttribute('data-id')), ['48', '49', '50', '51']);
    assert.strictEqual(env.doc.getElementById('pm-older'), null);
    env.chat.dispatch('scroll');
    await settle();
    assert.strictEqual(env.calls.length, 1);
});

/* ---------- the menu of a message ---------- */

test('the menu offers what fits the message', () => {
    const env = setup();
    const acts = (m) => Array.from(env.api.itemsFor(m), (i) => i.act);
    const later = new Date(NOW + 60000).toISOString();
    const earlier = new Date(NOW - 60000).toISOString();
    assert.deepStrictEqual(acts(mine(1, {edit_until: later})),
                           ['reply', 'copy', 'forward', 'edit', 'delete_me', 'delete_all']);
    assert.deepStrictEqual(acts(mine(1, {edit_until: earlier})), ['reply', 'copy', 'forward', 'delete_me', 'delete_all']);
    assert.deepStrictEqual(acts(msg(1)), ['reply', 'copy', 'forward', 'delete_me', 'report']);
    assert.deepStrictEqual(acts(msg(1, {reported: true})), ['reply', 'copy', 'forward', 'delete_me']);
    assert.deepStrictEqual(acts(mine(1, {deleted: true})), ['delete_me']);
});

test('a right click opens the menu at the pointer, Escape and a click elsewhere close it', () => {
    const env = setup({chat: [msg(1)]});
    const e = box(env, 1).querySelector('.pm-text').dispatch('contextmenu', {clientX: 400, clientY: 300});
    assert.ok(e.defaultPrevented);
    const menu = env.api.menu();
    assert.strictEqual(menu.hidden, false);
    assert.deepStrictEqual(menu.children.map((b) => b.textContent),
                           ['Reply', 'Copy', 'Forward', 'Delete for me', 'Report']);
    assert.strictEqual(menu.style.left, '400px');
    assert.ok(box(env, 1).classList.contains('pm-picked'));
    env.doc.on.keydown.forEach((fn) => fn({key: 'Escape'}));
    assert.strictEqual(menu.hidden, true);
    assert.ok(!box(env, 1).classList.contains('pm-picked'));
    box(env, 1).querySelector('.pm-more').click();
    assert.strictEqual(menu.hidden, false);
    env.doc.on.mousedown.forEach((fn) => fn({target: env.chat}));
    assert.strictEqual(menu.hidden, true);
});

test('a long press opens the menu, a moving finger does not', () => {
    const env = setup({chat: [msg(1)]});
    const target = box(env, 1).querySelector('.pm-text');
    target.dispatch('touchstart', {touches: [{clientX: 10, clientY: 10}]});
    target.dispatch('touchmove', {touches: [{clientX: 10, clientY: 40}]});
    env.runTimers(1000);
    assert.strictEqual(env.api.menu(), null);
    target.dispatch('touchstart', {touches: [{clientX: 10, clientY: 10}]});
    env.runTimers(1000);
    assert.strictEqual(env.api.menu().hidden, false);
    // The click that follows the finger does nothing else.
    const click = target.dispatch('click');
    assert.ok(click.defaultPrevented);
});

test('«Удалить у всех» asks in the site window, then the message shows as deleted', async () => {
    const env = setup({chat: [mine(2)], routes: {'/messages/delete/2': (body) => {
        assert.deepStrictEqual(body.all('everyone'), ['1']);
        return {ok: true, message: mine(2, {deleted: true, text: ''})};
    }}});
    box(env, 2).dispatch('contextmenu', {clientX: 1, clientY: 1});
    env.api.menu().querySelector('[data-act="delete_all"]').click();
    await settle();
    assert.deepStrictEqual(env.asked, [['Delete for everyone?', 'Delete']]);
    assert.strictEqual(env.calls[0].url, '/messages/delete/2');
    assert.ok(box(env, 2).classList.contains('pm-deleted'));
});

test('«Удалить у меня» takes the message away; a «no» changes nothing', async () => {
    const env = setup({chat: [msg(3), msg(4)], routes: {'/messages/delete/3': (body) => {
        assert.deepStrictEqual(body.all('everyone'), []);
        return {ok: true, message: {id: 3, gone: true}};
    }}});
    await env.api.act('delete_me', env.api.data[3]);
    await settle();
    assert.deepStrictEqual(boxes(env).map((b) => b.getAttribute('data-id')), ['4']);
    const shy = setup({chat: [msg(3)], yes: false});
    await shy.api.act('delete_me', shy.api.data[3]);
    await settle();
    assert.strictEqual(shy.calls.length, 0);
    assert.strictEqual(boxes(shy).length, 1);
});

test('«Ответить» shows the quote over the field and sends it with the message', async () => {
    const env = setup({chat: [msg(5, {text: 'Когда олимпиада?'})], routes: {'/messages/bob/send': (body) => {
        assert.deepStrictEqual(body.all('reply_to'), ['5']);
        assert.deepStrictEqual(body.all('text'), ['В субботу']);
        return {ok: true, message: mine(6, {text: 'В субботу', reply: {id: 5, mine: false, text: 'Когда олимпиада?'}})};
    }}});
    env.api.act('reply', env.api.data[5]);
    assert.strictEqual(env.bar.hidden, false);
    assert.strictEqual(env.doc.getElementById('pm-bar-title').textContent, 'bob');
    assert.strictEqual(env.doc.getElementById('pm-bar-text').textContent, 'Когда олимпиада?');
    assert.strictEqual(env.doc.getElementById('pm-reply-to').value, '5');
    env.input.value = 'В субботу';
    await env.api.send();
    await settle();
    assert.strictEqual(env.bar.hidden, true);
    assert.strictEqual(env.input.value, '');
    assert.ok(box(env, 6).querySelector('.pm-quote'));
});

test('«Изменить» puts the text in the field and saves it in place', async () => {
    const later = new Date(NOW + 60000).toISOString();
    const env = setup({chat: [mine(7, {text: 'опечтка', edit_until: later})], routes: {'/messages/edit/7': (body) => {
        assert.deepStrictEqual(body.all('text'), ['опечатка']);
        return {ok: true, message: mine(7, {text: 'опечатка', edited: true, edit_until: later})};
    }}});
    env.api.act('edit', env.api.data[7]);
    assert.strictEqual(env.input.value, 'опечтка');
    assert.strictEqual(env.doc.getElementById('pm-bar-title').textContent, 'Editing');
    env.input.value = 'опечатка';
    await env.api.send();
    await settle();
    assert.strictEqual(text(env, 7), 'опечатка');
    assert.strictEqual(env.api.mode(), null);
    assert.strictEqual(env.input.value, '');
    assert.strictEqual(env.calls.filter((c) => c.url === '/messages/bob/send').length, 0);
});

test('Escape in the field drops the answer or the edit', () => {
    const env = setup({chat: [msg(1)]});
    env.api.act('reply', env.api.data[1]);
    env.input.dispatch('keydown', {key: 'Escape'});
    assert.strictEqual(env.bar.hidden, true);
    assert.strictEqual(env.doc.getElementById('pm-reply-to').value, '');
});

test('«Копировать» copies the text and says so', async () => {
    const env = setup({chat: [msg(1, {text: 'скопируй меня'})]});
    await env.api.act('copy', env.api.data[1]);
    assert.strictEqual(env.copied(), 'скопируй меня');
    assert.deepStrictEqual(env.toasts, [['Copied', 'success']]);
});

test('«Пожаловаться» asks, sends and leaves the menu', async () => {
    const env = setup({chat: [msg(8)], routes: {'/messages/report/8': () => ({ok: true})}});
    await env.api.act('report', env.api.data[8]);
    await settle();
    assert.deepStrictEqual(env.asked, [['Complain?', 'Report']]);
    assert.deepStrictEqual(env.toasts, [['Complaint sent', 'success']]);
    assert.ok(!env.api.itemsFor(env.api.data[8]).some((i) => i.act === 'report'));
});

test('an error of the server shows as the site notice', async () => {
    const env = setup({chat: [mine(2)], routes: {'/messages/delete/2': () => ({ok: false, error: 'Nope'})}});
    await env.api.act('delete_all', env.api.data[2]);
    await settle();
    assert.deepStrictEqual(env.toasts, [['Nope', 'error']]);
    assert.ok(!box(env, 2).classList.contains('pm-deleted'));
});

test('«Переслать» picks people from the list of dialogs and sends to them', async () => {
    const env = setup({chat: [msg(9, {text: 'задача'})], routes: {'/messages/forward/9': (body) => {
        assert.deepStrictEqual(body.all('to'), ['cat']);
        return {ok: true, sent: ['cat'], failed: {}};
    }}});
    const done = env.api.act('forward', env.api.data[9]);
    const modal = env.doc.querySelector('.pm-fwd-modal');
    assert.ok(modal);
    const checks = modal.querySelectorAll('input').filter((i) => i.type === 'checkbox');
    assert.deepStrictEqual(checks.map((c) => c.value), ['bob', 'cat']);
    const yes = modal.querySelector('.ui-yes');
    assert.strictEqual(yes.disabled, true);
    checks[1].checked = true;
    checks[1].dispatch('change');
    assert.strictEqual(yes.disabled, false);
    modal.dispatch('submit');
    await done;
    await settle();
    assert.strictEqual(env.doc.querySelector('.ui-backdrop'), null);
    assert.deepStrictEqual(env.toasts, [['Forwarded!', 'success']]);
});

test('the search of the forward window filters by name and login', () => {
    const people = ['bob', 'cat', 'dan', 'eve', 'fay', 'gus', 'hal'];
    const env = setup({chat: [msg(1)], people});
    env.api.act('forward', env.api.data[1]);
    const modal = env.doc.querySelector('.pm-fwd-modal');
    const search = modal.querySelector('.ui-field');
    search.value = 'мурз';
    search.dispatch('input');
    const shown = modal.querySelectorAll('li').filter((li) => !li.hidden).map((li) => li.getAttribute('data-user'));
    assert.deepStrictEqual(shown, ['cat']);
    search.value = 'zzz';
    search.dispatch('input');
    assert.strictEqual(modal.querySelector('.pm-fwd-none').hidden, false);
});

test('no more than five people at once', () => {
    const env = setup({chat: [msg(1)], people: ['a1', 'a2', 'a3', 'a4', 'a5', 'a6']});
    env.api.act('forward', env.api.data[1]);
    const modal = env.doc.querySelector('.pm-fwd-modal');
    const checks = modal.querySelectorAll('input').filter((i) => i.type === 'checkbox');
    checks.slice(0, 5).forEach((c) => { c.checked = true; });
    checks[0].dispatch('change');
    assert.strictEqual(checks[5].disabled, true);
    assert.strictEqual(checks[4].disabled, false);
});

test('the ⋮ menu of the header opens on its button and closes on a choice, outside or Escape', () => {
    const env = setup();
    const open = () => env.headMenu.hidden === false && env.menuBtn.getAttribute('aria-expanded') === 'true';
    env.menuBtn.click();
    assert.ok(open());
    env.menuBtn.click();
    assert.ok(!open());
    env.menuBtn.click();
    env.headMenu.querySelector('button').click();
    assert.ok(!open());
    env.menuBtn.click();
    env.doc.on.keydown.forEach((fn) => fn({key: 'Escape'}));
    assert.ok(!open());
});

/* ---------- the list of dialogs ---------- */

test('times and days of the list', () => {
    const env = setup();
    const now = new Date(2026, 11, 31, 18, 0);
    assert.strictEqual(env.pm.when(new Date(2026, 11, 31, 9, 5), now), '09:05');
    assert.strictEqual(env.pm.when(new Date(2026, 11, 30, 23, 59), now), 'Yesterday');
    assert.strictEqual(env.pm.when(new Date(2026, 11, 14, 10, 0), now), '14.12.2026');
    assert.strictEqual(env.pm.dayLabel(new Date(2025, 0, 2), now), '2 January 2025');
    assert.strictEqual(env.pm.dayLabel(new Date(2027, 0, 1, 0, 5), new Date(2027, 0, 1, 12)), 'Today');
    assert.strictEqual(env.pm.dayLabel(new Date(2026, 11, 31, 23), new Date(2027, 0, 1, 12)), 'Yesterday');
});

test('the search of the list looks at the login and the name, every word', () => {
    const env = setup();
    const li = env.doc.querySelector('.pm-dialog[data-user="cat"]');
    assert.ok(env.pm.matches('', li));
    assert.ok(env.pm.matches('CAT', li));
    assert.ok(env.pm.matches('мурзик кот', li));
    assert.ok(!env.pm.matches('мурзик пёс', li));
});
