/* Fireworks at midnight of January 1 (resources/fireworks/fireworks.js): server time, the start, the end.
 *
 *     node scripts/dev/test_fireworks.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const Fireworks = require(path.join(__dirname, '..', '..', 'resources', 'fireworks', 'fireworks.js'));

const MIDNIGHT = Date.UTC(2026, 11, 31, 18, 0, 0);  // January 1, 00:00 in Bishkek
const LENGTH = 300000;

function seeded(seed) {
    let s = seed;
    return () => {
        s = (s * 1103515245 + 12345) % 2147483648;
        return s / 2147483648;
    };
}

function fakePage(options) {
    options = options || {};
    const docListeners = {};
    const winListeners = {};
    const timers = [];
    const frames = [];
    const children = [];
    const fetches = [];
    const ctx = {
        calls: 0,
        setTransform() {}, fillRect() { this.calls++; },
    };
    const doc = {
        hidden: !!options.hidden,
        documentElement: {getAttribute: () => options.theme || null},
        body: {
            appendChild(el) { children.push(el); el.parentNode = this; },
            removeChild(el) { children.splice(children.indexOf(el), 1); el.parentNode = null; },
        },
        createElement() {
            return {style: {}, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, getContext: () => ctx};
        },
        addEventListener(type, fn) { docListeners[type] = fn; },
        removeEventListener(type, fn) { if (docListeners[type] === fn) delete docListeners[type]; },
    };
    const win = {
        innerWidth: options.width || 1366, innerHeight: options.height || 768, devicePixelRatio: 2,
        matchMedia: (q) => ({matches: q.includes('reduced-motion') ? !!options.reduce : false}),
        addEventListener(type, fn) { winListeners[type] = fn; },
        removeEventListener(type) { delete winListeners[type]; },
        setTimeout(fn, ms) { timers.push({fn, ms}); return timers.length; },
        clearTimeout() {},
        requestAnimationFrame(fn) { frames.push(fn); return frames.length; },
        cancelAnimationFrame() {},
        fetch(url, init) {
            fetches.push({url, init});
            return {then() { return {catch() {}}; }};
        },
    };
    return {doc, win, timers, frames, children, fetches, ctx, docListeners};
}

test('the page clock is the server clock', () => {
    const script = {getAttribute: (k) => ({'data-at': String(MIDNIGHT), 'data-now': String(MIDNIGHT - 3600000),
        'data-length': '300'})[k]};
    // The phone is 7 minutes fast.
    const plan = Fireworks.readScript(script, MIDNIGHT - 3600000 + 420000);
    assert.deepStrictEqual(plan, {at: MIDNIGHT, offset: -420000, length: LENGTH});
    assert.strictEqual(Fireworks.readScript({getAttribute: () => null}, 0), null);
});

test('before, during and after', () => {
    assert.strictEqual(Fireworks.phase(MIDNIGHT - 1, MIDNIGHT, LENGTH), 'wait');
    assert.strictEqual(Fireworks.phase(MIDNIGHT, MIDNIGHT, LENGTH), 'show');
    assert.strictEqual(Fireworks.phase(MIDNIGHT + LENGTH - 1, MIDNIGHT, LENGTH), 'show');
    assert.strictEqual(Fireworks.phase(MIDNIGHT + LENGTH, MIDNIGHT, LENGTH), 'done');
});

test('the Date header corrects the clock', () => {
    const header = new Date(MIDNIGHT - 60000).toUTCString();
    // Asked at client 1000, answered at 1200: the server second is in the middle of the trip.
    assert.strictEqual(Fireworks.offsetFromDate(header, 1000, 1200), MIDNIGHT - 60000 + 500 - 1100);
    assert.strictEqual(Fireworks.offsetFromDate('', 0, 0), null);
    assert.strictEqual(Fireworks.offsetFromDate('nonsense', 0, 0), null);
});

test('few sparks on phones', () => {
    assert.strictEqual(Fireworks.budget(360, 640), 160);
    assert.ok(Fireworks.budget(412, 915) <= 260);
    assert.strictEqual(Fireworks.budget(3840, 2160), 700);
});

test('a rocket rises to its height and bursts', () => {
    const rnd = seeded(5);
    for (let k = 0; k < 50; k++) {
        const r = Fireworks.rocket(1000, 800, rnd);
        assert.ok(r.top >= 80 && r.top <= 340, r.top);
        let t = 0;
        while (!Fireworks.stepRocket(r, 1 / 60)) {
            t += 1 / 60;
            assert.ok(t < 5, 'bursts within a few seconds');
        }
        assert.ok(Math.abs(r.y - r.top) < 25, r.y + ' ' + r.top);
    }
});

test('sparks spread, fall and go out', () => {
    const rnd = seeded(9);
    const sparks = Fireworks.burst(500, 300, 200, 100, rnd);
    assert.strictEqual(sparks.length, 100);
    let alive = sparks.slice();
    for (let i = 0; i < 60 * 3; i++) alive = alive.filter((s) => Fireworks.stepSpark(s, 1 / 60));
    assert.strictEqual(alive.length, 0);
    sparks.forEach((s) => assert.ok(s.hue >= 0 && s.hue < 360));
});

test('a page opened in the evening waits, checks the server clock and starts at midnight', () => {
    let clientNow = MIDNIGHT - 3 * 3600000;  // client clock equals server here
    const page = fakePage();
    const run = Fireworks.start(page.doc, page.win, {at: MIDNIGHT, offset: 0, length: LENGTH},
        {now: () => clientNow, random: seeded(1)});
    assert.ok(run);
    assert.strictEqual(page.children.length, 0);
    // One long wait until two minutes before midnight.
    assert.strictEqual(page.timers.length, 1);
    assert.strictEqual(page.timers[0].ms, 3 * 3600000 - 120000);
    clientNow = MIDNIGHT - 120000;
    page.timers[0].fn();
    assert.strictEqual(page.timers[1].ms, 1000);
    assert.strictEqual(page.fetches.length, 0);
    clientNow = MIDNIGHT - 59000;
    page.timers[1].fn();
    assert.strictEqual(page.fetches.length, 1);
    assert.strictEqual(page.fetches[0].init.method, 'HEAD');
    assert.strictEqual(page.fetches[0].init.cache, 'no-store');
    clientNow = MIDNIGHT - 1;
    page.timers[2].fn();
    assert.strictEqual(page.children.length, 0);
    clientNow = MIDNIGHT;
    page.timers[3].fn();
    assert.strictEqual(page.children.length, 1);
    const canvas = page.children[0];
    assert.ok(canvas.style.cssText.includes('pointer-events:none'));
    assert.strictEqual(canvas.attrs['aria-hidden'], 'true');
    assert.strictEqual(page.fetches.length, 1, 'the clock is asked once');
});

test('the server clock wins over a wrong phone clock', () => {
    // The phone is 10 minutes fast: by its clock midnight has passed, by the server not yet.
    const clientNow = MIDNIGHT + 300000;
    const page = fakePage();
    Fireworks.start(page.doc, page.win, {at: MIDNIGHT, offset: -600000, length: LENGTH},
        {now: () => clientNow, random: seeded(2)});
    assert.strictEqual(page.children.length, 0);
});

test('the show runs a few minutes and then goes away by itself', () => {
    let clientNow = MIDNIGHT + 1000;
    const page = fakePage({width: 400, height: 800});
    const run = Fireworks.start(page.doc, page.win, {at: MIDNIGHT, offset: 0, length: LENGTH},
        {now: () => clientNow, random: seeded(3)});
    const show = run.playing();
    assert.ok(show);
    let t = 0;
    let most = 0;
    for (let i = 0; i < 60 * 30; i++) {
        t += 1000 / 30;
        clientNow = MIDNIGHT + 1000 + t;
        show.frame(t);
        most = Math.max(most, show.state().sparks);
    }
    assert.ok(most > 30, 'there were bursts');
    assert.ok(most <= show.state().limit, 'never more sparks than the phone can take');
    assert.ok(page.ctx.calls > 0);
    // Past the end the canvas is removed.
    clientNow = MIDNIGHT + LENGTH + 3000;
    show.frame(t + 40);
    show.frame(t + 80);
    assert.ok(show.state().ended);
    assert.strictEqual(page.children.length, 0);
});

test('nothing after the end, nothing with reduced motion', () => {
    const late = fakePage();
    assert.strictEqual(Fireworks.start(late.doc, late.win, {at: MIDNIGHT, offset: 0, length: LENGTH},
        {now: () => MIDNIGHT + LENGTH}), null);
    assert.strictEqual(late.children.length, 0);

    const calm = fakePage({reduce: true});
    assert.strictEqual(Fireworks.start(calm.doc, calm.win, {at: MIDNIGHT, offset: 0, length: LENGTH},
        {now: () => MIDNIGHT + 1000}), null);
    assert.strictEqual(calm.children.length, 0);
});

test('a hidden tab starts when it is shown again', () => {
    let clientNow = MIDNIGHT - 10000;
    const page = fakePage();
    Fireworks.start(page.doc, page.win, {at: MIDNIGHT, offset: 0, length: LENGTH},
        {now: () => clientNow, random: seeded(4)});
    page.doc.hidden = true;
    clientNow = MIDNIGHT + 60000;  // background timers were held back
    page.doc.hidden = false;
    page.docListeners.visibilitychange();
    assert.strictEqual(page.children.length, 1);
});
