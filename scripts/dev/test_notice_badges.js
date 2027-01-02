/* Tests of the counts on the envelope and the bell (resources/notifications/notifications.js): a count shows
 * only when something is unread, a big count reads 9+, and both copies of a count (the header and the avatar
 * menu) change together; a page brought back by the browser asks for them at once.
 *
 *     node scripts/dev/test_notice_badges.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'notifications', 'notifications.js'),
                               'utf8');

function badge(name) {
    return {
        name: name,
        textContent: '',
        attrs: {},
        setAttribute(k, v) { this.attrs[k] = String(v); },
        removeAttribute(k) { delete this.attrs[k]; },
        get hidden() { return 'hidden' in this.attrs; },
    };
}

function setup(cfg) {
    const nodes = [badge('notices'), badge('notices'), badge('messages'), badge('messages')];
    const document = {
        visibilityState: 'visible',
        addEventListener() {},
        querySelectorAll(sel) {
            const name = /data-badge="(\w+)"/.exec(sel)[1];
            return nodes.filter((n) => n.name === name);
        },
    };
    const listeners = {};
    const asked = [];
    const window = {OLYMP_NOTICES: Object.assign({url: '/p', page: '/n', t: {}}, cfg),
                    addEventListener: (t, fn) => { listeners[t] = fn; }};
    const fetch = (url) => { asked.push(url); return new Promise(() => {}); };
    const context = {window, document, fetch, setTimeout() { return 0; }, clearTimeout() {}, localStorage: null};
    vm.runInNewContext(SOURCE, context);
    return {nodes, api: window.OlympNotices, listeners, asked};
}

test('nothing unread: every count is hidden', () => {
    const {nodes} = setup({unread: 0, messages: 0});
    nodes.forEach((n) => assert.ok(n.hidden, n.name));
});

test('a count shows and both copies agree', () => {
    const {nodes} = setup({unread: 3, messages: 0});
    const notices = nodes.filter((n) => n.name === 'notices');
    notices.forEach((n) => { assert.ok(!n.hidden); assert.strictEqual(n.textContent, '3'); });
    nodes.filter((n) => n.name === 'messages').forEach((n) => assert.ok(n.hidden));
});

test('a big count reads 9+, and it hides again when read', () => {
    const {nodes, api} = setup({unread: 0, messages: 0});
    api.setCounts(0, 27);
    nodes.filter((n) => n.name === 'messages').forEach((n) => {
        assert.ok(!n.hidden);
        assert.strictEqual(n.textContent, '9+');
    });
    api.setCounts(0, 0);
    nodes.forEach((n) => assert.ok(n.hidden));
});

test('a page the browser brings back asks for the counts at once', () => {
    const page = setup({unread: 0, messages: 0});
    page.listeners.pageshow({persisted: false});
    assert.strictEqual(page.asked.length, 0, 'a page loaded anew already has them');
    page.listeners.pageshow({persisted: true});
    assert.strictEqual(page.asked.length, 1);
});
