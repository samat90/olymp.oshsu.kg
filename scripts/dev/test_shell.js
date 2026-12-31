/* Tests of the frame script (resources/shell.js): the «Вы» sheet of phones, the row of sections in the
 * header, the grey placeholders while the next page loads and the width of the home banner.
 *
 *     node scripts/dev/test_shell.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'shell.js'), 'utf8');

function classList() {
    const set = new Set();
    return {
        add: (c) => set.add(c), remove: (c) => set.delete(c), contains: (c) => set.has(c),
        toggle: (c) => (set.has(c) ? (set.delete(c), false) : (set.add(c), true)),
    };
}

function element(extra = {}) {
    const listeners = {};
    const attrs = {};
    const props = {};
    const el = Object.assign({
        classList: classList(),
        style: {setProperty: (k, v) => { props[k] = v; }, removeProperty: (k) => { delete props[k]; }, props},
        listeners,
        attrs,
        hidden: false,
        offsetWidth: 0,
        children: [],
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
        setAttribute: (k, v) => { attrs[k] = String(v); },
        getAttribute: (k) => (k in attrs ? attrs[k] : null),
        hasAttribute: (k) => k in attrs,
        focus: () => { el.focused = true; },
        appendChild: (child) => { el.children.push(child); child.parentNode = el; return child; },
        querySelector: () => null,
        querySelectorAll: () => [],
        closest: () => null,
        remove: () => {
            if (el.parentNode) el.parentNode.children = el.parentNode.children.filter((c) => c !== el);
        },
    }, extra);
    return el;
}

function fire(el, type, event = {}) {
    const ev = Object.assign({preventDefault() { ev.prevented = true; }, stopPropagation() {}, target: el}, event);
    (el.listeners[type] || []).forEach((fn) => fn(ev));
    return ev;
}

/* A page: `phone` says whether the window is narrow enough for the bottom menu. */
function setup({phone = true, hero = false, chips = null, leadsAway = true, tabRows = []} = {}) {
    const timers = [];
    const root = element({clientWidth: 1265});
    const panel = element({scrollTop: 0, offsetHeight: 600});
    const sheet = element({hidden: true});
    sheet.querySelector = (sel) => (sel === '.me-sheet-panel' ? panel : null);
    const opener = element();
    const strip = chips ? element(Object.assign({scrollLeft: 0}, chips.strip)) : null;
    if (strip) strip.querySelector = (sel) => (sel === '.ns-chip.active' ? chips.active : null);
    const content = element();
    content.querySelector = (sel) => (sel === '.page-skel-box' ? content.children.find((c) => c.className === 'page-skel-box') || null : null);
    const ids = {'me-sheet': sheet, 'bn-me': opener, 'nav-strip': strip, 'content': content};
    const doc = element({
        documentElement: root,
        activeElement: null,
        getElementById: (id) => ids[id] || null,
        createElement: () => element(),
        querySelector: (sel) => (sel === '.hm-hero' && hero ? element() : null),
        querySelectorAll: (sel) => (sel === '.tabs > ul, .ha-tabs' ? tabRows : []),
    });
    const win = element({
        document: doc,
        innerWidth: 1280,
        location: {href: 'https://olymp.oshsu.kg/'},
        OlympNavMotion: {leadsAway: () => leadsAway},
        matchMedia: () => ({matches: phone, addEventListener() {}}),
    });
    vm.runInNewContext(SOURCE, {
        window: win,
        setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
        clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].fn = null; },
    });
    const run = (ms) => timers.filter((t) => t.fn && t.ms === ms).forEach((t) => { const fn = t.fn; t.fn = null; fn(); });
    return {win, doc, root, sheet, panel, opener, strip, content, run};
}

test('«Вы» opens the sheet on phones instead of following the link', () => {
    const {sheet, opener, root, panel} = setup();
    const ev = fire(opener, 'click');
    assert.ok(ev.prevented);
    assert.strictEqual(sheet.hidden, false);
    assert.ok(sheet.classList.contains('open'));
    assert.ok(root.classList.contains('me-open'), 'the page under the sheet does not scroll');
    assert.strictEqual(opener.getAttribute('aria-expanded'), 'true');
    assert.ok(panel.focused, 'the focus moves into the sheet');
});

test('on wide screens the link leads to the profile as before', () => {
    const {sheet, opener} = setup({phone: false});
    const ev = fire(opener, 'click');
    assert.ok(!ev.prevented);
    assert.ok(!sheet.classList.contains('open'));
});

test('the backdrop, a second tap and Escape close the sheet', () => {
    const {sheet, opener, doc, root, run} = setup();
    fire(opener, 'click');
    fire(sheet, 'click', {target: {closest: (sel) => (sel === '[data-sheet-close]' ? {} : null)}});
    assert.ok(!sheet.classList.contains('open'));
    assert.ok(!root.classList.contains('me-open'));
    run(320);
    assert.strictEqual(sheet.hidden, true, 'hidden again once it has slid away');

    fire(opener, 'click');
    fire(opener, 'click');
    assert.ok(!sheet.classList.contains('open'));

    fire(opener, 'click');
    fire(doc, 'keydown', {key: 'Escape'});
    assert.ok(!sheet.classList.contains('open'));
    assert.strictEqual(opener.getAttribute('aria-expanded'), 'false');
});

test('pulled down far enough, the sheet closes; a short pull puts it back', () => {
    const {sheet, opener, panel} = setup();
    fire(opener, 'click');
    fire(panel, 'touchstart', {touches: [{clientY: 100}]});
    fire(panel, 'touchmove', {touches: [{clientY: 150}]});
    assert.strictEqual(sheet.style.props['--sheet-drag'], '50px');
    fire(panel, 'touchend');
    assert.ok(sheet.classList.contains('open'));
    assert.ok(!('--sheet-drag' in sheet.style.props));

    fire(panel, 'touchstart', {touches: [{clientY: 100}]});
    fire(panel, 'touchmove', {touches: [{clientY: 400}]});
    fire(panel, 'touchend');
    assert.ok(!sheet.classList.contains('open'));
});

test('the open section is brought into view in the row of sections', () => {
    const active = {offsetLeft: 500, offsetWidth: 100};
    const {strip} = setup({chips: {strip: {scrollWidth: 900, clientWidth: 250}, active}});
    assert.strictEqual(strip.scrollLeft, 500 - (250 - 100) / 2);
});

test('the open tab is brought into view in a row of tabs that scrolls, and a row that fits stays put', () => {
    const on = {offsetLeft: 420, offsetWidth: 80};
    const wide = element({scrollWidth: 700, clientWidth: 360, scrollLeft: 0});
    wide.querySelector = (sel) => (sel === 'li.active, .ha-tab-on' ? on : null);
    const fits = element({scrollWidth: 300, clientWidth: 360, scrollLeft: 0});
    fits.querySelector = () => on;
    setup({tabRows: [wide, fits]});
    assert.strictEqual(wide.scrollLeft, 420 - (360 - 80) / 2);
    assert.strictEqual(fits.scrollLeft, 0);
});

test('a mouse drags the row of sections, and the drag is not a click on a chip', () => {
    const {strip} = setup({chips: {strip: {scrollWidth: 900, clientWidth: 250, scrollLeft: 100, setPointerCapture() {}}, active: null}});
    fire(strip, 'pointerdown', {pointerType: 'mouse', button: 0, clientX: 200});
    fire(strip, 'pointermove', {pointerType: 'mouse', clientX: 120});
    assert.strictEqual(strip.scrollLeft, 180);
    fire(strip, 'pointerup');
    const click = fire(strip, 'click');
    assert.ok(click.prevented, 'the chip under the mouse does not open');
    assert.ok(!fire(strip, 'click').prevented, 'the next real click works');
});

test('placeholders show only when the next page is slow, and go when the page is back', () => {
    const {doc, content, run, win} = setup();
    fire(doc, 'click', {target: {closest: () => ({})}, button: 0});
    assert.ok(!content.classList.contains('page-skel'), 'not at once: a fast page opens without a flash');
    run(350);
    assert.ok(content.classList.contains('page-skel'));
    assert.strictEqual(content.children.length, 1);
    fire(win, 'pageshow');
    assert.ok(!content.classList.contains('page-skel'));
    assert.strictEqual(content.children.length, 0);
});

test('placeholders do not stay for good when the page never comes', () => {
    const {doc, content, run} = setup();
    fire(doc, 'click', {target: {closest: () => ({})}, button: 0});
    run(350);
    run(10000);
    assert.ok(!content.classList.contains('page-skel'));
});

test('clicks that stay on the page bring no placeholders', () => {
    const {doc, content, run} = setup({leadsAway: false});
    fire(doc, 'click', {target: {closest: () => ({})}, button: 0});
    run(350);
    assert.ok(!content.classList.contains('page-skel'));
});

test('the home banner knows the width of the scrollbar', () => {
    const {root} = setup({hero: true});
    assert.strictEqual(root.style.props['--sbw'], '15px');
    const other = setup({hero: false});
    assert.ok(!('--sbw' in other.root.style.props));
});
