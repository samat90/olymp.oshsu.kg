/* Tests of resources/turn.js: after the phone turns, the fixed bottom menu is laid out again, and again while it
 * still stands away from the bottom edge of the window.
 *
 *     node scripts/dev/test_turn.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'turn.js'), 'utf8');

function setup({width = 390, height = 844, navBottom = 844, display = 'flex', scale = 1} = {}) {
    const listeners = {};
    const timers = [];
    const nav = {
        style: {display: ''}, relaid: 0, bottom: navBottom,
        getBoundingClientRect() { return {bottom: this.bottom, height: 53}; },
        get offsetHeight() { if (this.style.display === 'none') this.relaid++; return 53; },
    };
    const window = {
        innerWidth: width, innerHeight: height,
        visualViewport: {scale, addEventListener(t, fn) { listeners['vv-' + t] = fn; }},
        getComputedStyle: () => ({display, visibility: 'visible', position: 'fixed'}),
        addEventListener: (t, fn) => { listeners[t] = fn; },
    };
    const document = {getElementById: (id) => (id === 'bottom-nav' ? nav : null)};
    vm.runInNewContext(SOURCE, {
        window, document, Math, String,
        setTimeout: (fn, ms) => { const t = {fn, ms, off: false}; timers.push(t); return t; },
        clearTimeout: (t) => { if (t) t.off = true; },
    });
    const flush = () => { while (timers.length) { const t = timers.shift(); if (!t.off) t.fn(); } };
    return {api: window.OlympTurn, window, nav, listeners, timers, flush};
}

test('a menu at the bottom edge is in place, one in the middle of the screen is not', () => {
    const page = setup({navBottom: 844});
    assert.strictEqual(page.api.misplaced(page.nav), false);
    page.nav.bottom = 430;   // laid out for the height of the phone on its side
    assert.strictEqual(page.api.misplaced(page.nav), true);
});

test('a hidden menu or a zoomed page is left alone', () => {
    assert.strictEqual(setup({navBottom: 430, display: 'none'}).api.misplaced(setup().nav), false);
    const zoomed = setup({navBottom: 430, scale: 2});
    assert.strictEqual(zoomed.api.misplaced(zoomed.nav), false);
});

test('turning the phone lays the menu out again even where it reports the right place', () => {
    const page = setup();
    page.window.innerWidth = 844;
    page.window.innerHeight = 390;
    page.nav.bottom = 390;
    page.listeners.resize();
    page.window.innerWidth = 390;
    page.window.innerHeight = 844;
    page.nav.bottom = 844;
    page.listeners.resize();
    page.flush();
    assert.strictEqual(page.nav.relaid, 1);
    assert.strictEqual(page.nav.style.display, '');
});

test('a menu left in the middle after the turn is laid out until it reaches the bottom', () => {
    const page = setup();
    page.nav.bottom = 430;
    page.listeners.orientationchange();
    page.flush();
    assert.ok(page.nav.relaid >= 3, 'every pass while it is away');
});

test('the address bar and the keyboard (height only) do not lay out a menu in place', () => {
    const page = setup();
    page.window.innerHeight = 700;
    page.nav.bottom = 700;
    page.listeners['vv-resize']();
    page.flush();
    assert.strictEqual(page.nav.relaid, 0);
});
