/* Tests of resources/push.js: when the site asks to allow notifications, the iPhone hint, the subscription kept in
 * step with the server, a push reaching an open window and the sounds.
 *
 *     node scripts/dev/test_push_client.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'push.js'), 'utf8');
const DAY = 24 * 3600 * 1000;

function setup(opts = {}) {
    const storage = Object.assign({}, opts.storage || {});
    const swListeners = {};
    const calls = {poll: 0, list: 0, dialogPoll: 0, tones: 0};
    const ctx = {state: opts.audioState || 'running', currentTime: 0, destination: {},
                 createOscillator() { calls.tones++; return {frequency: {}, connect() {}, start() {}, stop() {}}; },
                 createGain() { return {gain: {setValueAtTime() {}, exponentialRampToValueAtTime() {}}, connect() {}}; },
                 resume() { this.state = 'running'; }};
    const window = {
        OLYMP_PUSH: Object.assign({key: 'BAAA', user: 7, sounds: true, t: {}}, opts.cfg || {}),
        localStorage: {getItem: (k) => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); },
                       removeItem: (k) => { delete storage[k]; }},
        navigator: {userAgent: opts.ua || 'Mozilla/5.0 (Linux; Android 14) Chrome/131', maxTouchPoints: 5,
                    standalone: opts.standalone},
        matchMedia: () => ({matches: !!opts.standalone}),
        AudioContext: function () { return ctx; },
        atob: (s) => Buffer.from(s, 'base64').toString('binary'),
        btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
        addEventListener() {},
        OlympNotices: {poll() { calls.poll++; }},
        OlympPm: {refreshList() { calls.list++; }},
        OlympPmDialog: {poll() { calls.dialogPoll++; }},
    };
    if (opts.dialog) window.OLYMP_DIALOG = {other: opts.dialog};
    if (opts.push !== false) {
        window.PushManager = function () {};
        window.Notification = {permission: opts.permission || 'default'};
        window.navigator.serviceWorker = {
            addEventListener: (t, fn) => { swListeners[t] = fn; },
            register: () => new Promise(() => {}),
        };
    }
    const document = {
        readyState: 'loading', body: {className: opts.bodyClass || ''},
        documentElement: {classList: {contains: () => false}},
        addEventListener() {}, removeEventListener() {}, getElementById: () => null,
    };
    vm.runInNewContext(SOURCE, {window, document, Math, String, Number, Date, Promise, Uint8Array, Object,
                                setTimeout: () => 0});
    return {api: window.OlympPush, sound: window.OlympSound, window, storage, calls, swListeners};
}

test('the key of the site turns into bytes and back', () => {
    const {api} = setup();
    const key = 'BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM';
    const bytes = api.keyBytes(key);
    assert.strictEqual(bytes.length, 65);
    assert.strictEqual(bytes[0], 4);
    assert.strictEqual(api.b64u(bytes), key);
});

test('the site asks once a week while the browser has not been asked', () => {
    const now = Date.now();
    assert.strictEqual(setup().api.offer(now), 'ask');
    assert.strictEqual(setup({storage: {'olymp-push-ask': String(now - DAY)}}).api.offer(now), null);
    assert.strictEqual(setup({storage: {'olymp-push-ask': String(now - 8 * DAY)}}).api.offer(now), 'ask');
    assert.strictEqual(setup({permission: 'granted'}).api.offer(now), null);
    assert.strictEqual(setup({permission: 'denied'}).api.offer(now), null);
});

test('no question in a dialog, an olympiad or a full-screen page', () => {
    const now = Date.now();
    assert.strictEqual(setup({dialog: 'ann'}).api.offer(now), null);
    assert.strictEqual(setup({bodyClass: 'oe-fullpage'}).api.offer(now), null);
    const olympiad = setup();
    olympiad.window.OLYMP_ANTICHEAT = {};
    assert.strictEqual(olympiad.api.offer(now), null);
});

test('Safari on iPhone gets the home screen hint once in two weeks, the installed site gets the question', () => {
    const ua = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 Version/18.2 Safari/604.1';
    const now = Date.now();
    assert.strictEqual(setup({ua, push: false}).api.offer(now), 'ios');
    assert.strictEqual(setup({ua, push: false, storage: {'olymp-push-ios': String(now - 3 * DAY)}}).api.offer(now), null);
    assert.strictEqual(setup({ua, push: false, storage: {'olymp-push-ios': String(now - 15 * DAY)}}).api.offer(now), 'ios');
    assert.strictEqual(setup({ua, standalone: true}).api.offer(now), 'ask');
    assert.strictEqual(setup({push: false}).api.offer(now), null, 'other browsers without push: nothing');
});

test('the server hears of the subscription once a day, at once for another person or key', () => {
    const now = Date.now();
    assert.strictEqual(setup().api.needSync(now), true);
    const fresh = {'olymp-push-sync': '7|BAAA|' + (now - 3600 * 1000)};
    assert.strictEqual(setup({storage: fresh}).api.needSync(now), false);
    assert.strictEqual(setup({storage: fresh, cfg: {user: 8}}).api.needSync(now), true);
    assert.strictEqual(setup({storage: fresh, cfg: {key: 'BBBB'}}).api.needSync(now), true);
    assert.strictEqual(setup({storage: {'olymp-push-sync': '7|BAAA|' + (now - 2 * DAY)}}).api.needSync(now), true);
});

test('a push reaching an open window updates the counts, the list and the open dialog', () => {
    const page = setup({dialog: 'ann'});
    page.swListeners.message({data: {olympPush: {kind: 'message', url: '/messages/ann/'}}});
    assert.deepStrictEqual([page.calls.poll, page.calls.list, page.calls.dialogPoll], [1, 1, 1]);
    assert.strictEqual(page.calls.tones, 0, 'the dialog plays its sound when the message shows');
    page.swListeners.message({data: {olympPush: {kind: 'message', url: '/messages/bob/'}}});
    assert.strictEqual(page.calls.dialogPoll, 1);
    assert.ok(page.calls.tones > 0, 'somebody else wrote: a sound');
    page.swListeners.message({data: {other: 1}});
    assert.strictEqual(page.calls.poll, 2);
});

test('sounds: only when on, one for a burst, not before the page may play', () => {
    const page = setup();
    assert.strictEqual(page.sound.play('receive'), true);
    assert.strictEqual(page.sound.play('receive'), false, 'a burst of messages: one sound');
    assert.strictEqual(page.sound.play('send'), true);
    assert.strictEqual(page.sound.play('nothing'), false);
    page.sound.set(false);
    assert.strictEqual(page.sound.play('notice'), false);
    assert.strictEqual(setup({cfg: {sounds: false}}).sound.play('notice'), false);
    assert.strictEqual(setup({audioState: 'suspended'}).sound.play('notice'), false);
});
