/* Tests of the site tour (resources/tour.js): which items it lights, the buttons, the keys, where the hint goes,
 * and that it is shown once.
 *
 *     node scripts/dev/test_tour.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'tour.js'), 'utf8');

function element(tag = 'div', extra = {}) {
    const listeners = {};
    const attrs = {};
    const props = {};
    const classes = new Set();
    const el = {
        tagName: tag.toUpperCase(),
        children: [],
        parentNode: null,
        hidden: false,
        textContent: '',
        listeners,
        attrs,
        rect: {left: 0, top: 0, width: 0, height: 0},
        style: {setProperty: (k, v) => { props[k] = v; }, props},
        classList: {
            add: (...c) => c.forEach((x) => classes.add(x)), remove: (...c) => c.forEach((x) => classes.delete(x)),
            contains: (c) => classes.has(c),
            toggle: (c, on) => { const want = on === undefined ? !classes.has(c) : !!on; if (want) classes.add(c); else classes.delete(c); return want; },
        },
        set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
        get className() { return [...classes].join(' '); },
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
        removeEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
        setAttribute: (k, v) => { attrs[k] = String(v); },
        getAttribute: (k) => (k in attrs ? attrs[k] : null),
        appendChild: (child) => { el.children.push(child); child.parentNode = el; return child; },
        removeChild: (child) => { el.children = el.children.filter((c) => c !== child); child.parentNode = null; },
        focus: () => { el.focused = true; if (el.doc) el.doc.activeElement = el; },
        click: () => fire(el, 'click'),
        querySelector: () => null,
        closest: () => null,
        getBoundingClientRect: () => {
            const r = el.rect;
            return {left: r.left, top: r.top, width: r.width, height: r.height, right: r.left + r.width, bottom: r.top + r.height};
        },
    };
    return Object.assign(el, extra);
}

function fire(el, type, event = {}) {
    const ev = Object.assign({prevented: false, preventDefault() { ev.prevented = true; }, stopPropagation() {}, target: el}, event);
    (el.listeners[type] || []).forEach((fn) => fn(ev));
    return ev;
}

/* A menu item: `label` is what the menu shows, `rect` where it is, `in` the container it sits in. */
function item(label, rect, container) {
    const span = element('span', {textContent: label});
    const el = element('a', {rect, textContent: ' ' + label + ' '});
    el.querySelector = (sel) => (sel.includes('.nav-label') ? span : null);
    el.closest = (sel) => (sel === '#nav-strip' && container === '#nav-strip' ? {} : null);
    el.scrollIntoView = () => { el.scrolled = (el.scrolled || 0) + 1; };
    return el;
}

const STEPS = [
    {key: 'problems', wide: ['#nav-list a[href="/problems/"]'], phone: ['#bottom-nav a[href="/problems/"]'], text: 'Задачи.'},
    {key: 'quiz', wide: ['#nav-list a[href="/quiz/"]'], phone: ['#nav-strip a[href="/quiz/"]'], text: 'Викторины.'},
    {key: 'games', wide: ['#nav-list a[href="/games/"]'], phone: ['#nav-strip a[href="/games/"]'], text: 'Игры.'},
    {key: 'projects', wide: ['#user-links a[href="/user"]'], phone: ['#bn-me'], text: 'Проекты.'},
];

function setup({phone = false, guest = false, stored = null, force = false, missing = [], busy = false} = {}) {
    const timers = [];
    const fetches = [];
    const store = stored === null ? {} : {'olymp-tour': String(stored)};
    const html = element('html');
    if (busy) html.classList.add('ui-modal-open');
    html.classList.add('bars-off');
    const body = element('body');
    const bottom = element('div', {display: phone ? 'flex' : 'none'});
    const items = {
        '#nav-list a[href="/problems/"]': item('Задачи', {left: 100, top: 10, width: 90, height: 30}),
        '#nav-list a[href="/quiz/"]': item('Викторина', {left: 600, top: 10, width: 90, height: 30}),
        '#nav-list a[href="/games/"]': item('Игры', {left: 900, top: 10, width: 70, height: 30}),
        '#user-links a[href="/user"]': item('', {left: 1230, top: 8, width: 36, height: 36}),
        '#bottom-nav a[href="/problems/"]': item('Задачи', {left: 80, top: 780, width: 70, height: 56}),
        '#nav-strip a[href="/quiz/"]': item('Викторина', {left: 140, top: 6, width: 80, height: 32}, '#nav-strip'),
        '#nav-strip a[href="/games/"]': item('Игры', {left: 520, top: 6, width: 70, height: 32}, '#nav-strip'),
        '#bn-me': item('Вы', {left: 330, top: 780, width: 70, height: 56}),
    };
    for (const sel of missing) delete items[sel];
    const doc = element('document', {
        documentElement: html,
        body,
        readyState: 'complete',
        activeElement: null,
        getElementById: (id) => (id === 'bottom-nav' ? bottom : null),
        createElement: (tag) => { const el = element(tag); el.doc = doc; return el; },
        querySelector: (sel) => (sel === '.ui-backdrop' ? null : null),
        querySelectorAll: (sel) => (items[sel] ? [items[sel]] : []),
    });
    Object.values(items).forEach((el) => { el.doc = doc; });
    const win = element('window', {
        document: doc,
        innerWidth: phone ? 400 : 1280,
        innerHeight: phone ? 840 : 800,
        OLYMP_TOUR: {
            version: 1, guest, force, done: '/tour/done/', csrf: 'tok',
            labels: {next: 'Далее', back: 'Назад', skip: 'Пропустить', done: 'Готово', projects: 'Мои проекты'},
            steps: STEPS.map((s) => Object.assign({}, s)),
        },
        localStorage: {getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; }},
        getComputedStyle: (el) => ({display: el.display || 'block', visibility: 'visible'}),
        matchMedia: () => ({matches: phone}),
        fetch: (url, opts) => { fetches.push({url, opts}); return Promise.resolve({}); },
        setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
        requestAnimationFrame: (fn) => { timers.push({fn, ms: 'frame'}); return timers.length; },
    });
    vm.runInNewContext(SOURCE, {window: win});
    const run = (ms) => {
        let ran = 0;
        for (const t of timers) if (t.fn && (ms === undefined || t.ms === ms)) { const fn = t.fn; t.fn = null; fn(); ran++; }
        return ran;
    };
    const pop = () => body.children.find((c) => c.classList.contains('tour-pop'));
    const part = (name) => {
        const find = (el) => (el.classList.contains(name) ? el : el.children.map(find).find(Boolean));
        return pop() && find(pop());
    };
    const spot = () => body.children.find((c) => c.classList.contains('tour-spot'));
    return {win, doc, html, body, items, store, fetches, run, pop, part, spot};
}

test('it starts a moment after the page loads and lights the first menu item', () => {
    const t = setup();
    assert.strictEqual(t.pop(), undefined, 'not at once');
    t.run(600);
    assert.ok(t.pop(), 'shown');
    assert.strictEqual(t.part('tour-title').textContent, 'Задачи');
    assert.strictEqual(t.part('tour-text').textContent, 'Задачи.');
    assert.strictEqual(t.part('tour-count').textContent, '1 / 4');
    assert.strictEqual(t.part('tour-back').hidden, true);
    assert.strictEqual(t.part('tour-next').textContent, 'Далее');
    assert.strictEqual(t.part('tour-skip').textContent, 'Пропустить');
    assert.strictEqual(t.spot().style.left, '96px');
    assert.strictEqual(t.spot().style.width, '98px');
    assert.ok(t.html.classList.contains('tour-open') && t.html.classList.contains('ui-modal-open'), 'page does not scroll');
    assert.ok(!t.html.classList.contains('bars-off'), 'the phone header comes back');
    assert.ok(t.part('tour-next').focused);
});

test('«Далее» and «Назад» walk the steps, the last one says «Готово» and marks it seen', async () => {
    const t = setup();
    t.run(600);
    t.part('tour-next').click();
    assert.strictEqual(t.part('tour-title').textContent, 'Викторина');
    assert.strictEqual(t.part('tour-back').hidden, false);
    t.part('tour-back').click();
    assert.strictEqual(t.part('tour-title').textContent, 'Задачи');
    t.part('tour-next').click();
    t.part('tour-next').click();
    t.part('tour-next').click();
    assert.strictEqual(t.part('tour-title').textContent, 'Мои проекты', 'the avatar has no text: the step names the menu entry');
    assert.strictEqual(t.part('tour-next').textContent, 'Готово');
    t.part('tour-next').click();
    assert.strictEqual(t.body.children.length, 0, 'everything removed');
    assert.ok(!t.html.classList.contains('tour-open') && !t.html.classList.contains('ui-modal-open'));
    assert.strictEqual(t.store['olymp-tour'], '1');
    assert.strictEqual(t.fetches.length, 1);
    assert.strictEqual(t.fetches[0].url, '/tour/done/');
    assert.strictEqual(t.fetches[0].opts.method, 'POST');
    assert.strictEqual(t.fetches[0].opts.headers['X-CSRFToken'], 'tok');
});

test('«Пропустить» and Escape end it at once', () => {
    const t = setup();
    t.run(600);
    t.part('tour-next').click();
    t.part('tour-skip').click();
    assert.strictEqual(t.body.children.length, 0);
    assert.strictEqual(t.fetches.length, 1);

    const k = setup();
    k.run(600);
    const ev = fire(k.doc, 'keydown', {key: 'Escape'});
    assert.ok(ev.prevented);
    assert.strictEqual(k.body.children.length, 0);
    assert.strictEqual(k.fetches.length, 1, 'marked once');
});

test('arrow keys move, Tab keeps the focus on the hint', () => {
    const t = setup();
    t.run(600);
    fire(t.doc, 'keydown', {key: 'ArrowRight'});
    assert.strictEqual(t.part('tour-count').textContent, '2 / 4');
    fire(t.doc, 'keydown', {key: 'ArrowLeft'});
    assert.strictEqual(t.part('tour-count').textContent, '1 / 4');
    const ev = fire(t.doc, 'keydown', {key: 'Tab'});
    assert.ok(ev.prevented);
    assert.strictEqual(t.doc.activeElement, t.part('tour-skip'), 'from «Далее» round to «Пропустить» (back is hidden)');
});

test('a tap on the dark part neither ends it nor reaches the page', () => {
    const t = setup();
    t.run(600);
    const shade = t.body.children.find((c) => c.classList.contains('tour-shade'));
    const ev = fire(shade, 'click');
    assert.ok(ev.prevented);
    assert.ok(t.pop());
});

test('on phones it lights the bottom menu and the row of sections, scrolled to the item', () => {
    const t = setup({phone: true});
    t.run(600);
    assert.strictEqual(t.part('tour-title').textContent, 'Задачи');
    assert.ok(t.pop().classList.contains('tour-above'), 'the bottom menu: the hint is above it');
    t.part('tour-next').click();
    assert.ok(t.items['#nav-strip a[href="/quiz/"]'].scrolled, 'the row of sections scrolls to the chip');
    assert.ok(t.pop().classList.contains('tour-below'), 'the header: the hint is under it');
    t.part('tour-next').click();
    t.part('tour-next').click();
    assert.strictEqual(t.spot().style.left, '326px', '«Вы» in the bottom menu for the projects');
    const width = parseFloat(t.pop().style.width);
    const left = parseFloat(t.pop().style.left);
    assert.ok(left >= 12 && left + width <= 388, 'the hint stays inside the screen');
});

test('only the items that the page has', () => {
    const t = setup({missing: ['#nav-list a[href="/games/"]']});
    t.run(600);
    assert.strictEqual(t.part('tour-count').textContent, '1 / 3');
});

test('nothing to light, nothing shown', () => {
    const t = setup({missing: ['#nav-list a[href="/problems/"]', '#nav-list a[href="/quiz/"]',
                               '#nav-list a[href="/games/"]', '#user-links a[href="/user"]']});
    t.run(600);
    assert.strictEqual(t.body.children.length, 0);
});

test('a guest sees it once in this browser, unless asked for', () => {
    const seen = setup({guest: true, stored: 1});
    seen.run();
    assert.strictEqual(seen.body.children.length, 0);

    const fresh = setup({guest: true});
    fresh.run(600);
    assert.ok(fresh.pop());
    fresh.part('tour-skip').click();
    assert.strictEqual(fresh.store['olymp-tour'], '1');
    assert.strictEqual(fresh.fetches.length, 0, 'guests have nothing to mark on the server');

    const forced = setup({guest: true, stored: 1, force: true});
    forced.run(600);
    assert.ok(forced.pop());
});

test('it waits while another window is open', () => {
    const t = setup({busy: true});
    t.run(600);
    assert.strictEqual(t.pop(), undefined);
    t.html.classList.remove('ui-modal-open');
    t.run(1500);
    assert.ok(t.pop());
});

test('the hint goes under the item when it fits, above it otherwise, and inside the screen', () => {
    const {place} = setup().win.OlympTour;
    const view = {width: 1280, height: 800};
    let at = place({left: 100, top: 10, width: 90, height: 30, bottom: 40}, {width: 320, height: 140}, view);
    assert.ok(at.below);
    assert.strictEqual(at.top, 52);
    assert.strictEqual(at.left, 12, 'pushed off the left edge');
    assert.strictEqual(at.arrow, 133, 'the arrow points at the item');
    at = place({left: 1230, top: 8, width: 36, height: 36, bottom: 44}, {width: 320, height: 140}, view);
    assert.strictEqual(at.left, 1280 - 320 - 12);
    assert.strictEqual(at.arrow, 300);
    at = place({left: 1266, top: 8, width: 10, height: 30, bottom: 38}, {width: 320, height: 140}, view);
    assert.strictEqual(at.arrow, 320 - 18, 'kept on the box');
    at = place({left: 80, top: 780, width: 70, height: 56, bottom: 836}, {width: 320, height: 140}, {width: 360, height: 840});
    assert.ok(!at.below);
    assert.strictEqual(at.top, 780 - 12 - 140);
    assert.strictEqual(at.width, 320);
    at = place({left: 10, top: 10, width: 50, height: 30, bottom: 40}, {width: 320, height: 140}, {width: 300, height: 600});
    assert.strictEqual(at.width, 276, 'a narrow screen narrows the hint');
});
