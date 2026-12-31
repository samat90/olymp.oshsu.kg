/* Tests of the «в сети» script of templates/base.html: a hidden tab says "away" once, not while another tab of the
 * site is seen, and says "here" when it is seen again, also on the next page of the same tab.
 *
 *     node scripts/dev/test_presence.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const BASE = fs.readFileSync(path.join(__dirname, '..', '..', 'templates', 'base.html'), 'utf8');
const START = BASE.indexOf('/* «В сети» for others');
const SOURCE = BASE.slice(START, BASE.indexOf('</script>', START))
    .replace("{{ url('online_presence')|htmltojs }}", "'/online/presence'")
    .replace("'{{ csrf_token }}'", "'tok'");

class Store {
    constructor() { this.data = {}; }
    getItem(k) { return k in this.data ? this.data[k] : null; }
    setItem(k, v) { this.data[k] = String(v); }
    removeItem(k) { delete this.data[k]; }
}

function page(session, local, visibility) {
    const doc = {visibilityState: visibility || 'visible', on: {}};
    doc.addEventListener = (type, fn) => { doc.on[type] = fn; };
    const win = {on: {}, OLYMP_TAB_ID: 'me'};
    win.addEventListener = (type, fn) => { win.on[type] = fn; };
    const sent = [];
    class FormData {
        constructor() { this.fields = {}; }
        append(k, v) { this.fields[k] = v; }
    }
    win.FormData = FormData;
    const sandbox = {
        window: win, document: doc, JSON, Date, FormData, sessionStorage: session, localStorage: local,
        navigator: {sendBeacon: (url, body) => { sent.push([url, body.fields.state, body.fields.csrfmiddlewaretoken]); return true; }},
    };
    vm.runInNewContext(SOURCE, sandbox);
    const set = (state) => { doc.visibilityState = state; doc.on.visibilitychange(); };
    return {sent, set, win};
}

test('hidden says away once, seen again says here', () => {
    const p = page(new Store(), new Store());
    assert.deepStrictEqual(p.sent, []);
    p.set('hidden');
    p.win.on.pagehide();
    assert.deepStrictEqual(p.sent, [['/online/presence', 'away', 'tok']]);
    p.set('visible');
    assert.deepStrictEqual(p.sent.map((s) => s[1]), ['away', 'here']);
    p.set('visible');
    assert.strictEqual(p.sent.length, 2);
});

test('the next page of the same tab says here at once', () => {
    const session = new Store();
    const first = page(session, new Store());
    first.set('hidden');
    const next = page(session, new Store());
    assert.deepStrictEqual(next.sent.map((s) => s[1]), ['here']);
    assert.strictEqual(session.getItem('olymp-away'), null);
});

test('no away while another tab of the site is seen', () => {
    const local = new Store();
    local.setItem('olymp-active-tab', JSON.stringify({id: 'other', t: Date.now()}));
    const p = page(new Store(), local);
    p.set('hidden');
    assert.deepStrictEqual(p.sent, []);
    local.setItem('olymp-active-tab', JSON.stringify({id: 'other', t: Date.now() - 10000}));
    p.set('visible');
    p.set('hidden');
    assert.deepStrictEqual(p.sent.map((s) => s[1]), ['here', 'away']);
});

test('a page loaded in a hidden tab waits until it is seen', () => {
    const session = new Store();
    session.setItem('olymp-away', '1');
    const p = page(session, new Store(), 'hidden');
    assert.deepStrictEqual(p.sent, []);
    p.set('visible');
    assert.deepStrictEqual(p.sent.map((s) => s[1]), ['here']);
});
