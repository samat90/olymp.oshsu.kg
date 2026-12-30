/* New Year snow (resources/newyear/newyear.js): how many flakes, how they fall, the button.
 *
 *     node scripts/dev/test_new_year.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const NewYear = require(path.join(__dirname, '..', '..', 'resources', 'newyear', 'newyear.js'));

function seeded(seed) {
    let s = seed;
    return () => {
        s = (s * 1103515245 + 12345) % 2147483648;
        return s / 2147483648;
    };
}

test('few flakes on phones, at most 45 on big screens', () => {
    assert.strictEqual(NewYear.flakeCount(360, 640), 9);
    assert.strictEqual(NewYear.flakeCount(320, 480), 8);
    assert.strictEqual(NewYear.flakeCount(1366, 768), 40);
    assert.strictEqual(NewYear.flakeCount(3840, 2160), 45);
});

test('flakes are small and faint', () => {
    const rnd = seeded(7);
    for (let i = 0; i < 500; i++) {
        const f = NewYear.makeFlake(1000, 800, rnd, true);
        assert.ok(f.r >= 1 && f.r <= 3.2, f.r);
        assert.ok(f.alpha >= 0.35 && f.alpha <= 0.8, f.alpha);
        assert.ok(f.y >= 0 && f.y <= 800);
        const fresh = NewYear.makeFlake(1000, 800, rnd, false);
        assert.ok(fresh.y < 0, 'a new flake starts above the screen');
    }
});

test('a flake falls down and starts again at the top', () => {
    const rnd = seeded(11);
    const f = NewYear.makeFlake(800, 600, rnd, true);
    const y = f.y;
    NewYear.step(f, 0.1, 800, 600, rnd);
    assert.ok(f.y > y);
    f.y = 620;
    NewYear.step(f, 0.1, 800, 600, rnd);
    assert.ok(f.y < 0);
});

function fakePage(classes, stored) {
    const listeners = {};
    const store = new Map(stored ? [['oshsu-ny', stored]] : []);
    const html = {
        classList: {
            set: new Set(classes),
            contains(c) { return this.set.has(c); },
            toggle(c, on) { if (on) this.set.add(c); else this.set.delete(c); },
            remove(...cs) { cs.forEach((c) => this.set.delete(c)); },
        },
    };
    const button = {
        attrs: {},
        setAttribute(k, v) { this.attrs[k] = v; },
        addEventListener(type, fn) { listeners['btn-' + type] = fn; },
    };
    let appended = 0;
    let frames = 0;
    const doc = {
        documentElement: html,
        hidden: false,
        body: { appendChild() { appended++; } },
        getElementById(id) { return id === 'ny-toggle' ? button : null; },
        createElement() {
            return {setAttribute() {}, getContext() { return {setTransform() {}, clearRect() {}}; }};
        },
        addEventListener() {},
    };
    const win = {
        innerWidth: 400, innerHeight: 700, devicePixelRatio: 2,
        localStorage: {
            getItem: (k) => (store.has(k) ? store.get(k) : null),
            setItem: (k, v) => store.set(k, v),
            removeItem: (k) => store.delete(k),
        },
        matchMedia: () => ({matches: false, addEventListener() {}}),
        addEventListener() {},
        requestAnimationFrame() { frames++; return frames; },
        cancelAnimationFrame() {},
        setTimeout() { return 0; }, clearTimeout() {},
        getComputedStyle: () => ({getPropertyValue: () => ''}),
    };
    return {html, button, doc, win, store, listeners, appended: () => appended, frames: () => frames};
}

test('nothing happens out of season', () => {
    const page = fakePage([]);
    NewYear.start(page.doc, page.win);
    assert.strictEqual(page.appended(), 0);
    assert.strictEqual(page.button.attrs['aria-pressed'], undefined);
});

test('snow starts in season and the button turns it off and on', () => {
    const page = fakePage(['ny']);
    NewYear.start(page.doc, page.win);
    assert.strictEqual(page.appended(), 1);
    assert.strictEqual(page.button.attrs['aria-pressed'], 'true');
    page.listeners['btn-click']();
    assert.strictEqual(page.store.get('oshsu-ny'), 'off');
    assert.ok(page.html.classList.contains('ny-off'));
    assert.strictEqual(page.button.attrs['aria-pressed'], 'false');
    page.listeners['btn-click']();
    assert.ok(!page.store.has('oshsu-ny'));
    assert.ok(!page.html.classList.contains('ny-off'));
});

test('quiet pages and a saved "off" get no snow', () => {
    const quiet = fakePage(['ny', 'ny-quiet']);
    NewYear.start(quiet.doc, quiet.win);
    assert.strictEqual(quiet.appended(), 0);

    const off = fakePage(['ny'], 'off');
    NewYear.start(off.doc, off.win);
    assert.strictEqual(off.appended(), 0);
    assert.ok(off.html.classList.contains('ny-off'));
});

test('reduced motion gets no snow', () => {
    const page = fakePage(['ny']);
    page.win.matchMedia = () => ({matches: true, addEventListener() {}});
    NewYear.start(page.doc, page.win);
    assert.strictEqual(page.frames(), 0);
});
