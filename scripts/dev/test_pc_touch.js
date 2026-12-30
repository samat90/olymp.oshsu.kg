/* Tests of the touch control of a pupil's computer (resources/computers/touch.js).
 *
 *     node scripts/dev/test_pc_touch.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'computers', 'touch.js'), 'utf8');

function make(mode, opts) {
    const sandbox = {window: {}};
    vm.runInNewContext(SRC, sandbox);
    const events = [], zooms = [], pans = [], timers = [];
    let watching = false;
    const t = sandbox.window.OlympPcTouch.create(Object.assign({
        mode,
        emit: (e) => events.push(e),
        zoom: (f, x, y) => zooms.push([f, x, y]),
        pan: (dx, dy) => pans.push([dx, dy]),
        toRemote: (x, y) => ({x: x * 2, y: y * 2}),    // the picture is shown at half size
        scale: () => 2,
        size: () => ({w: 1920, h: 1080}),
        active: () => !watching,
        schedule: (fn, ms) => { timers.push({fn, ms, live: true}); return timers.length - 1; },
        cancel: (id) => { if (timers[id]) timers[id].live = false; },
    }, opts || {}));
    const fire = (ms) => timers.filter((x) => x.live && x.ms === ms).forEach((x) => { x.live = false; x.fn(); });
    return {t, events, zooms, pans, timers, fire, watch: (v) => { watching = v; }};
}

const plain = (x) => JSON.parse(JSON.stringify(x));
const kinds = (events) => events.map((e) => e.t + (e.b !== undefined ? e.b : '') + (e.d !== undefined ? e.d : ''));

test('touchpad: one finger moves the cursor by its way, faster moves go farther', () => {
    const w = make('touchpad');
    w.t.setCursor(500, 500);
    w.t.start([{id: 1, x: 100, y: 100}], 0);
    w.t.move([{id: 1, x: 120, y: 100}], 100);     // past the tap distance: the cursor starts to go
    w.t.move([{id: 1, x: 130, y: 100}], 200);     // slow: 10 px → a little more than 20 remote px
    const slow = w.events[w.events.length - 1].x;
    w.t.move([{id: 1, x: 140, y: 100}], 205);     // fast: the same 10 px go farther
    const fast = w.events[w.events.length - 1].x;
    w.t.end([], 210);
    assert.ok(w.events.every((e) => e.t === 'move'));
    assert.ok(fast - slow > slow - 540, [slow, fast].join());
    assert.ok(w.events.every((e) => e.x <= 1919 && e.y <= 1079));
});

test('touchpad: a tap clicks at the cursor after a short wait, two taps double-click', () => {
    const w = make('touchpad');
    w.t.setCursor(300, 200);
    w.t.start([{id: 1, x: 50, y: 50}], 0);
    w.t.end([], 80);
    assert.deepStrictEqual(plain(w.events), []);            // it waits: a double tap or a drag may follow
    w.fire(250);
    assert.deepStrictEqual(kinds(w.events), ['down0', 'up0']);
    w.events.length = 0;
    w.t.start([{id: 1, x: 50, y: 50}], 1000);
    w.t.end([], 1060);
    w.t.start([{id: 2, x: 55, y: 52}], 1150);
    w.t.end([], 1200);
    w.fire(250);
    assert.deepStrictEqual(kinds(w.events), ['down0', 'up0', 'down0', 'up0']);
});

test('touchpad: a tap and then a drag holds the left button', () => {
    const w = make('touchpad');
    w.t.setCursor(300, 200);
    w.t.start([{id: 1, x: 50, y: 50}], 0);
    w.t.end([], 60);
    w.t.start([{id: 2, x: 52, y: 50}], 150);
    w.t.move([{id: 2, x: 90, y: 50}], 250);
    w.t.move([{id: 2, x: 120, y: 60}], 350);
    w.t.end([], 400);
    w.fire(250);
    const k = kinds(w.events);
    assert.strictEqual(k[0], 'down0');
    assert.strictEqual(k[k.length - 1], 'up0');
    assert.ok(k.slice(1, -1).every((x) => x === 'move'));
    assert.strictEqual(k.filter((x) => x === 'down0').length, 1);   // the first tap did not click on its own
});

test('touchpad: a tap with two fingers is the right button, two fingers moved scroll', () => {
    const w = make('touchpad');
    w.t.start([{id: 1, x: 100, y: 100}, {id: 2, x: 160, y: 100}], 0);
    w.t.end([], 120);
    assert.deepStrictEqual(kinds(w.events), ['down2', 'up2']);
    w.events.length = 0;
    w.t.start([{id: 1, x: 100, y: 300}, {id: 2, x: 160, y: 300}], 1000);
    w.t.move([{id: 1, x: 100, y: 240}, {id: 2, x: 160, y: 240}], 1100);    // up 60 px: the page goes down
    w.t.end([{id: 2, x: 160, y: 240}], 1150);
    w.t.end([], 1160);
    assert.ok(w.events.length >= 2 && w.events.every((e) => e.t === 'wheel' && e.d === -120), JSON.stringify(w.events));
});

test('pinching zooms the picture only and sends nothing to the computer', () => {
    const w = make('touchpad');
    w.t.start([{id: 1, x: 100, y: 100}, {id: 2, x: 200, y: 100}], 0);
    w.t.move([{id: 1, x: 80, y: 100}, {id: 2, x: 220, y: 100}], 50);
    w.t.move([{id: 1, x: 50, y: 100}, {id: 2, x: 250, y: 100}], 100);
    w.t.end([], 150);
    assert.deepStrictEqual(plain(w.events), []);
    const total = w.zooms.reduce((a, z) => a * z[0], 1);
    assert.ok(Math.abs(total - 2) < 1e-9, String(total));
    assert.deepStrictEqual(plain(w.zooms[0].slice(1)), [150, 100]);
});

test('touch: a tap clicks where the finger is, a long press is the right button, a drag holds the left', () => {
    const w = make('touch');
    w.t.start([{id: 1, x: 100, y: 50}], 0);
    w.t.end([], 90);
    assert.deepStrictEqual(plain(w.events), [{t: 'move', x: 200, y: 100}, {t: 'down', b: 0}, {t: 'up', b: 0}]);
    w.events.length = 0;
    w.t.start([{id: 1, x: 10, y: 20}], 1000);
    w.fire(550);
    w.t.end([], 1700);
    assert.deepStrictEqual(kinds(w.events), ['move', 'down2', 'up2']);
    w.events.length = 0;
    w.t.start([{id: 1, x: 10, y: 20}], 2000);
    w.t.move([{id: 1, x: 40, y: 20}], 2100);
    w.fire(550);                                       // moved: no right button
    w.t.end([], 2200);
    assert.deepStrictEqual(kinds(w.events), ['move', 'down0', 'move', 'up0']);
    assert.deepStrictEqual(plain(w.events[2]), {t: 'move', x: 80, y: 40});
});

test('while only watching nothing is sent; one finger pans a zoomed picture', () => {
    const w = make('touchpad');
    w.watch(true);
    w.t.start([{id: 1, x: 100, y: 100}], 0);
    w.t.end([], 50);
    w.fire(250);
    w.t.start([{id: 1, x: 100, y: 100}], 1000);
    w.t.move([{id: 1, x: 130, y: 90}], 1100);
    w.t.move([{id: 1, x: 140, y: 90}], 1150);
    w.t.end([], 1200);
    assert.deepStrictEqual(plain(w.events), []);
    assert.deepStrictEqual(plain(w.pans), [[30, -10], [10, 0]]);
});
