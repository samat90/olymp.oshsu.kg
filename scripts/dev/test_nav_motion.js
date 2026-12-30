/* Tests of the menu script (resources/nav-motion.js): which clicks start the loading line, and when
 * the icons of the top menu are shown.
 *
 *     node scripts/dev/test_nav_motion.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'nav-motion.js'), 'utf8');
const HERE = {protocol: 'https:', host: 'olymp.oshsu.kg', pathname: '/problems/', search: ''};

function classList() {
    const set = new Set();
    return {
        add: (c) => set.add(c), remove: (c) => set.delete(c), contains: (c) => set.has(c),
    };
}

function rect(left, right, top, height = 36) {
    return {left, right, top, bottom: top + height, width: right - left};
}

/* A page with the menu: `items` are the rectangles of the menu items with the icons on,
 * `plain` without them; the buttons on the right start at `edge`. */
function setup({items = [], plain = items, edge = 1200, wide = true} = {}) {
    const root = {classList: classList()};
    const listeners = {};
    const bar = {classList: classList(), offsetWidth: 0};
    const lis = items.map((r, i) => ({getBoundingClientRect: () => (root.classList.contains('nav-icons') ? r : plain[i])}));
    const doc = {
        documentElement: root,
        getElementById: (id) => ({
            'nav-progress': bar,
            'nav-list': {children: lis},
            'theme-toggle': {getBoundingClientRect: () => rect(edge, edge + 40, 0)},
            'user-links': {firstElementChild: {getBoundingClientRect: () => rect(edge + 50, edge + 200, 0)}},
        })[id] || null,
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
    };
    const win = {
        document: doc,
        location: HERE,
        addEventListener: (type, fn) => { (listeners['win:' + type] = listeners['win:' + type] || []).push(fn); },
        matchMedia: () => ({matches: wide}),
    };
    vm.runInNewContext(SOURCE, {
        window: win, setTimeout: () => 1, clearTimeout: () => {},
        requestAnimationFrame: (fn) => { fn(); return 1; }, cancelAnimationFrame: () => {},
    });
    return {root, bar, listeners, api: win.OlympNavMotion};
}

function link(href, extra = {}) {
    const u = new URL(href, 'https://olymp.oshsu.kg/problems/');
    return Object.assign({
        protocol: u.protocol, host: u.host, pathname: u.pathname, search: u.search, hash: u.hash, target: '',
        getAttribute: (k) => (k === 'href' ? href : null),
        hasAttribute: () => false,
        closest() { return this; },
    }, extra);
}

const click = (extra = {}) => Object.assign({button: 0, defaultPrevented: false}, extra);

test('a plain click on a link of the site starts the line', () => {
    const {api} = setup();
    assert.ok(api.leadsAway(click(), link('/contests/'), HERE));
    assert.ok(api.leadsAway(click(), link('?page=2'), HERE));
});

test('clicks that stay on the page or leave the tab do not', () => {
    const {api} = setup();
    assert.ok(!api.leadsAway(click(), link('#comments'), HERE));
    assert.ok(!api.leadsAway(click(), link('/problems/#top'), HERE));
    assert.ok(!api.leadsAway(click(), link('https://example.com/'), HERE));
    assert.ok(!api.leadsAway(click(), link('/compiler/', {target: '_blank'}), HERE));
    assert.ok(!api.leadsAway(click({ctrlKey: true}), link('/contests/'), HERE));
    assert.ok(!api.leadsAway(click({button: 1}), link('/contests/'), HERE));
    assert.ok(!api.leadsAway(click({defaultPrevented: true}), link('/contests/'), HERE));
    assert.ok(!api.leadsAway(click(), link('javascript:void(0)'), HERE));
    assert.ok(!api.leadsAway(click(), link('/file.zip', {hasAttribute: (k) => k === 'download'}), HERE));
    assert.ok(!api.leadsAway(click(), null, HERE));
});

test('the click handler lights the line, coming back to the page puts it out', () => {
    const env = setup();
    const a = link('/users/');
    env.listeners.click[0](Object.assign(click(), {target: a}));
    assert.ok(env.bar.classList.contains('run'));
    env.listeners['win:pageshow'][0]();
    assert.ok(!env.bar.classList.contains('run'));
    env.listeners.click[0](Object.assign(click(), {target: link('#x')}));
    assert.ok(!env.bar.classList.contains('run'));
});

test('items fit when they stand in one row before the edge', () => {
    const {api} = setup();
    assert.ok(api.fits([rect(0, 100, 0), rect(100, 300, 0)], 400));
    assert.ok(!api.fits([rect(0, 100, 0), rect(100, 420, 0)], 400));
    assert.ok(!api.fits([rect(0, 100, 0, 44), rect(0, 100, 44)], 400));
    assert.ok(api.fits([], 400));
});

test('items of different heights in one row still fit', () => {
    const {api} = setup();
    // The logo is 44 px tall, the divider and the menu items stand lower and are shorter.
    assert.ok(api.fits([rect(0, 60, 0, 44), rect(60, 64, 10, 24), rect(64, 160, 4, 36)], 400));
});

test('the top menu keeps its icons while the row fits', () => {
    const env = setup({items: [rect(0, 60, 0), rect(60, 900, 0)], edge: 1200});
    assert.ok(env.root.classList.contains('nav-icons'));
});

test('the icons go when they push the row under the buttons on the right', () => {
    const env = setup({items: [rect(0, 60, 0), rect(60, 1195, 0)], plain: [rect(0, 60, 0), rect(60, 1000, 0)], edge: 1200});
    assert.ok(!env.root.classList.contains('nav-icons'));
});

test('no top-menu icons below the hamburger width (the drawer draws its own)', () => {
    const env = setup({items: [rect(0, 60, 0)], wide: false});
    assert.ok(!env.root.classList.contains('nav-icons'));
});
