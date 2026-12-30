/* Tests of resources/bars.js: on phones the header and the bottom menu move away while the page scrolls
 * down and come back when it scrolls up, near the top and at the end of the page.
 *
 *     node scripts/dev/test_bars.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'bars.js'), 'utf8');

function classList(initial = []) {
    const set = new Set(initial);
    return {add: (c) => set.add(c), remove: (c) => set.delete(c), contains: (c) => set.has(c), set};
}

function setup({auto = true, phone = true, height = 3000, inner = 800} = {}) {
    const winListeners = {};
    const docListeners = {};
    const root = {classList: classList(auto ? ['bars-auto'] : []), scrollHeight: height};
    const navList = {classList: classList()};
    const nav = {contains: (el) => el === nav.link, link: {}};
    const media = {matches: phone, listeners: [], addEventListener(type, fn) { this.listeners.push(fn); }};
    const window = {
        scrollY: 0, innerHeight: inner,
        matchMedia: () => media,
        addEventListener: (type, fn) => { (winListeners[type] = winListeners[type] || []).push(fn); },
        requestAnimationFrame: (fn) => fn(),
        setTimeout: (fn) => fn(),
    };
    window.document = {
        documentElement: root,
        body: {scrollHeight: height},
        getElementById: (id) => ({'nav-list': navList, navigation: nav}[id] || null),
        addEventListener: (type, fn) => { (docListeners[type] = docListeners[type] || []).push(fn); },
    };
    vm.runInNewContext(SOURCE, {window, Math});
    const scrollTo = (y) => { window.scrollY = y; (winListeners.scroll || []).forEach((fn) => fn()); };
    const off = () => root.classList.contains('bars-off');
    return {window, root, navList, nav, media, scrollTo, off, winListeners, docListeners};
}

test('nothing happens on pages without bars-auto', () => {
    const page = setup({auto: false});
    assert.strictEqual(page.winListeners.scroll, undefined);
});

test('scrolling down hides the bars, scrolling up brings them back', () => {
    const page = setup();
    page.scrollTo(100);
    page.scrollTo(140);
    assert.ok(page.off(), 'away after going down');
    page.scrollTo(120);
    assert.ok(page.off(), 'a little way up is not enough');
    page.scrollTo(60 + 30);
    assert.ok(!page.off(), 'back after going up');
});

test('a small jiggle does not move them', () => {
    const page = setup();
    page.scrollTo(200);
    assert.ok(page.off());
    page.scrollTo(180);
    page.scrollTo(190);
    page.scrollTo(170);
    assert.ok(page.off(), 'up 20, down 10, up 20: the run up starts over at each turn');
});

test('near the top and at the end the bars always show', () => {
    const page = setup({height: 3000, inner: 800});
    page.scrollTo(500);
    assert.ok(page.off());
    page.scrollTo(2190);
    assert.ok(!page.off(), 'end of the page');
    page.scrollTo(1500);
    assert.ok(!page.off(), 'going up from the end');
    page.scrollTo(1600);
    assert.ok(page.off());
    page.scrollTo(30);
    assert.ok(!page.off(), 'top of the page');
});

test('wide windows keep the bars', () => {
    const page = setup({phone: false});
    page.scrollTo(400);
    page.scrollTo(900);
    assert.ok(!page.off());
});

test('turning to a wide window brings the bars back', () => {
    const page = setup();
    page.scrollTo(600);
    assert.ok(page.off());
    page.media.matches = false;
    page.media.listeners.forEach((fn) => fn());
    assert.ok(!page.off());
});

test('an open menu, sheet or dialog keeps the bars as they are', () => {
    const page = setup();
    page.navList.classList.add('show-list');
    page.scrollTo(600);
    assert.ok(!page.off(), 'burger menu open');
    page.navList.classList.remove('show-list');
    page.root.classList.add('ui-modal-open');
    page.scrollTo(900);
    assert.ok(!page.off(), 'dialog open');
});

test('focus in the header brings it back', () => {
    const page = setup();
    page.scrollTo(600);
    assert.ok(page.off());
    page.docListeners.focusin.forEach((fn) => fn({target: page.nav.link}));
    assert.ok(!page.off());
});
