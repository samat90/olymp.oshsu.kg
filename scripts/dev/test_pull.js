/* Tests of resources/pull.js: pull down from the top to reload the site installed on the home screen.
 *
 *     node scripts/dev/test_pull.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'pull.js'), 'utf8');

function el(tag, {cls = '', parent = null, scrollTop = 0, matches = []} = {}) {
    return {nodeType: 1, tagName: tag, className: cls, parentElement: parent, scrollTop,
            matches: (sel) => matches.some((m) => sel.split(', ').includes(m))};
}

function setup({standalone = true, touch = true, bodyClass = ''} = {}) {
    const listeners = {};
    const rootClasses = new Set();
    const body = el('BODY', {cls: bodyClass});
    const appended = [];
    body.appendChild = (n) => appended.push(n);
    const window = {
        scrollY: 0, navigator: {standalone},
        matchMedia: () => ({matches: false}),
        location: {reloaded: 0, reload() { this.reloaded++; }},
    };
    if (touch) window.ontouchstart = null;
    const document = {
        body,
        documentElement: {classList: {contains: (c) => rootClasses.has(c), add: (c) => rootClasses.add(c)}},
        addEventListener: (t, fn) => { listeners[t] = fn; },
        createElement: () => ({className: '', style: {}, setAttribute() {}, innerHTML: '',
                               classList: {toggle() {}, add() {}, remove() {}}}),
    };
    vm.runInNewContext(SOURCE, {window, document, Math, String, setTimeout: (fn) => fn()});
    const touchAt = (type, y, x = 100, target = body) =>
        listeners[type] && listeners[type]({touches: [{clientX: x, clientY: y}], target});
    return {api: window.OlympPull, window, document, body, listeners, rootClasses, touchAt, appended};
}

test('the circle follows the finger, then slower, never too far', () => {
    const {api} = setup();
    assert.strictEqual(api.travel(-5), 0);
    assert.strictEqual(api.travel(40), 40);
    assert.ok(api.travel(140) < 140 && api.travel(140) > api.READY);
    assert.strictEqual(api.travel(2000), 120);
});

test('only in the installed site with a touch screen', () => {
    assert.strictEqual(setup({standalone: false}).listeners.touchstart, undefined);
    assert.strictEqual(setup({touch: false}).listeners.touchstart, undefined);
    assert.ok(setup().listeners.touchstart);
});

test('a long pull from the top reloads the page, a short one does not', () => {
    const page = setup();
    page.touchAt('touchstart', 100);
    page.touchAt('touchmove', 140);
    page.listeners.touchend({});
    assert.strictEqual(page.window.location.reloaded, 0);
    page.touchAt('touchstart', 100);
    page.touchAt('touchmove', 150);
    page.touchAt('touchmove', 100 + page.api.READY + 30);
    page.listeners.touchend({});
    assert.strictEqual(page.window.location.reloaded, 1);
});

test('not from the middle of the page, sideways or upwards', () => {
    const page = setup();
    page.window.scrollY = 300;
    page.touchAt('touchstart', 100);
    page.touchAt('touchmove', 300);
    page.listeners.touchend({});
    page.window.scrollY = 0;
    page.touchAt('touchstart', 100);
    page.touchAt('touchmove', 140, 260);   // mostly sideways
    page.touchAt('touchmove', 300, 260);
    page.listeners.touchend({});
    page.touchAt('touchstart', 300);
    page.touchAt('touchmove', 200);
    page.listeners.touchend({});
    assert.strictEqual(page.window.location.reloaded, 0);
});

test('not in editors, fields, a scrolled panel, open windows or the full-screen pages', () => {
    const page = setup();
    const {api, body} = page;
    const root = page.document.documentElement;
    assert.strictEqual(api.allowed(el('DIV', {parent: body}), root), true);
    assert.strictEqual(api.allowed(el('DIV', {parent: el('DIV', {parent: body, matches: ['.ace_editor']})}), root), false);
    assert.strictEqual(api.allowed(el('TEXTAREA', {parent: body, matches: ['textarea']}), root), false);
    assert.strictEqual(api.allowed(el('DIV', {parent: el('DIV', {parent: body, scrollTop: 40})}), root), false);
    assert.strictEqual(api.allowed(el('DIV', {parent: el('SECTION', {parent: body, matches: ['.pm-app-dialog']})}), root),
                       false, 'a dialog of messages scrolls to older ones');
    page.rootClasses.add('ui-modal-open');
    assert.strictEqual(api.allowed(el('DIV', {parent: body}), root), false);
    for (const cls of ['oe-fullpage', 'gdb-page', 'pl-page', 'qz-game-page', 'pm-dialog-page']) {
        const other = setup({bodyClass: cls});
        assert.strictEqual(other.api.allowed(el('DIV', {parent: other.body}), other.document.documentElement), false, cls);
    }
});
