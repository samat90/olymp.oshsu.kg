/* Tests of the dialog page script (resources/messages/messages.js): new messages are added as plain text,
 * a message is never added twice, a locked answer reloads the page, ticks of own messages only go forward, the line
 * under the name follows the poll, the ⋮ menu opens and closes.
 *
 *     node scripts/dev/test_messages_dialog.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'messages', 'messages.js'), 'utf8');

class El {
    constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.children = [];
        this.parentNode = null;
        this.className = '';
        this.textContent = '';
        this.scrollTop = 0;
        this.scrollHeight = 100;
        this.clientHeight = 100;
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
    all() { return this.children.flatMap((c) => [c, ...c.all()]); }
    classes() { return (this.attrs.class || this.className || '').split(/\s+/); }
    querySelectorAll(sel) {
        const m = /^\.([\w-]+)$/.exec(sel);
        return m ? this.all().filter((c) => c.classes().includes(m[1])) : [];
    }
    querySelector(sel) {
        const m = /^\[data-id="(\d+)"\]$/.exec(sel);
        if (m) return this.children.find((c) => c.attrs['data-id'] === m[1]) || null;
        return this.querySelectorAll(sel)[0] || null;
    }
    addEventListener(type, fn) { (this.on = this.on || {})[type] = fn; }
    fire(type, e) { if (this.on && this.on[type]) this.on[type](Object.assign({stopPropagation() {}}, e || {})); }
    focus() { this.focused = true; }
}

function setup(answers, extra) {
    const listeners = {};
    const chat = new El('div');
    const nodes = Object.assign({'pm-chat': chat}, extra || {});
    const doc = {
        visibilityState: 'visible',
        createElement: (tag) => new El(tag),
        createElementNS: (ns, tag) => new El(tag),
        getElementById: (id) => nodes[id] || null,
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
    };
    const calls = [];
    let reloaded = false;
    const win = {
        OLYMP_DIALOG: {poll: '/messages/bob/poll', send: '/messages/bob/send', csrf: 't', newest: 5,
                       t: {sent: 'Sent', delivered: 'Delivered', read: 'Read'}},
        location: {reload() { reloaded = true; }},
    };
    const sandbox = {
        window: win, document: doc, Promise, JSON, Math, Date,
        setTimeout: (fn, ms) => { if (ms === 0) fn(); return 0; }, clearTimeout: () => {},
        fetch: (url) => { calls.push(url); return Promise.resolve({json: () => answers.shift() || {messages: []}}); },
    };
    vm.runInNewContext(SOURCE, sandbox);
    return {chat, listeners, calls, win, isReloaded: () => reloaded};
}

const tick = () => new Promise((r) => setTimeout(r, 0));

async function poll(env) {
    env.listeners.visibilitychange.forEach((fn) => fn());
    await tick(); await tick(); await tick();
}

test('new messages are added as text, once, and the poll asks after the newest', async () => {
    const message = {id: 7, mine: false, text: '<b>hi</b>', time: '2026-12-14T10:00:00Z'};
    const env = setup([{messages: [message]}, {messages: [message]}]);
    await poll(env);
    assert.strictEqual(env.calls[0], '/messages/bob/poll?after=5');
    assert.strictEqual(env.chat.children.length, 1);
    const box = env.chat.children[0];
    assert.strictEqual(box.className, 'pm-msg');
    assert.strictEqual(box.children[0].textContent, '<b>hi</b>');
    assert.strictEqual(box.children[0].children.length, 0);
    await poll(env);
    assert.strictEqual(env.calls[1], '/messages/bob/poll?after=7');
    assert.strictEqual(env.chat.children.length, 1);
});

test('own messages get their own side', async () => {
    const env = setup([{messages: [{id: 9, mine: true, text: 'ok', time: '2026-12-14T10:00:00Z'}]}]);
    await poll(env);
    assert.strictEqual(env.chat.children[0].className, 'pm-msg pm-mine');
});

test('a locked answer reloads the page', async () => {
    const env = setup([{locked: true, messages: []}]);
    await poll(env);
    assert.ok(env.isReloaded());
});

test('own messages get ticks that turn delivered and read, never back', async () => {
    const mine = (id) => ({id, mine: true, text: 'ok', time: '2026-12-31T10:00:00Z', status: 'sent'});
    const env = setup([
        {messages: [mine(10), mine(11), {id: 12, mine: false, text: 'hi', time: '2026-12-31T10:01:00Z'}],
         delivered: 0, read: 0},
        {messages: [], delivered: 11, read: 10},
        {messages: [], delivered: 0, read: 0},
    ]);
    const status = (id) => env.chat.querySelector('[data-id="' + id + '"]').querySelector('.pm-tick').attrs.class;
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-sent');
    assert.strictEqual(status(11), 'pm-tick pm-sent');
    assert.strictEqual(env.chat.querySelector('[data-id="12"]').querySelector('.pm-tick'), null);
    const tick = env.chat.querySelector('[data-id="10"]').querySelector('.pm-tick');
    assert.strictEqual(tick.children.length, 2);
    assert.strictEqual(tick.attrs['aria-label'], 'Sent');
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-read');
    assert.strictEqual(status(11), 'pm-tick pm-delivered');
    assert.strictEqual(tick.attrs['aria-label'], 'Read');
    await poll(env);
    assert.strictEqual(status(10), 'pm-tick pm-read');
    assert.strictEqual(status(11), 'pm-tick pm-delivered');
});

test('a message sent from this page shows its status from the answer', async () => {
    const env = setup([{messages: [{id: 20, mine: true, text: 'x', time: '2026-12-31T10:00:00Z', status: 'read'}],
                        delivered: 20, read: 20}]);
    await poll(env);
    assert.strictEqual(env.chat.querySelector('[data-id="20"]').querySelector('.pm-tick').attrs.class,
                       'pm-tick pm-read');
});

test('the line under the name follows the poll', async () => {
    const line = new El('span');
    line.className = 'pm-presence pm-online';
    line.textContent = 'в сети';
    const env = setup([
        {messages: [], presence: {online: false, text: 'был(а) сегодня в 14:05'}},
        {messages: [], presence: {online: false, text: ''}},
        {messages: [], presence: {online: true, text: 'в сети'}},
    ], {'pm-presence': line});
    await poll(env);
    assert.strictEqual(line.textContent, 'был(а) сегодня в 14:05');
    assert.strictEqual(line.className, 'pm-presence');
    assert.strictEqual(line.hidden, false);
    await poll(env);
    assert.strictEqual(line.hidden, true);
    await poll(env);
    assert.strictEqual(line.textContent, 'в сети');
    assert.strictEqual(line.className, 'pm-presence pm-online');
    assert.strictEqual(line.hidden, false);
});

test('the menu opens on its button and closes on a choice, outside or Escape', () => {
    const button = new El('button');
    const list = new El('div');
    list.hidden = true;
    const item = new El('button');
    item.setAttribute('role', 'menuitem');
    list.querySelector = (sel) => (sel === '[role="menuitem"]' ? item : null);
    const env = setup([], {'pm-menu-btn': button, 'pm-menu-list': list});
    const open = () => list.hidden === false && button.attrs['aria-expanded'] === 'true';
    button.fire('click');
    assert.ok(open());
    assert.ok(item.focused);
    button.fire('click');
    assert.ok(!open());
    button.fire('click');
    list.fire('click');
    assert.ok(!open());
    button.fire('click');
    env.listeners.click.forEach((fn) => fn());
    assert.ok(!open());
    button.fire('click');
    env.listeners.keydown.forEach((fn) => fn({key: 'Escape'}));
    assert.ok(!open());
    assert.ok(button.focused);
});
