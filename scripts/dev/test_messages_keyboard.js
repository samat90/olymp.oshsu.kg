/* Tests of the size of the messages screen (resources/messages/keyboard.js): on a phone the dialog takes the visible
 * part of the screen (above the keyboard on iOS), on a computer the columns reach down to the bottom of the window,
 * and the last message stays in sight.
 *
 *     node scripts/dev/test_messages_keyboard.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'messages', 'keyboard.js'), 'utf8');

function load(opts) {
    opts = opts || {};
    const listeners = {};
    const vvListeners = {};
    const chat = {scrollHeight: 2000, scrollTop: 1500, clientHeight: 500, on: {},
                  addEventListener(t, fn) { this.on[t] = fn; }};
    const app = {
        style: {}, top: opts.top || 90,
        classes: new Set(),
        classList: {contains: (c) => c === 'pm-app-dialog' ? opts.dialog !== false : app.classes.has(c),
                    toggle: (c, on) => { if (on) app.classes.add(c); else app.classes.delete(c); },
                    remove: (c) => app.classes.delete(c)},
        getBoundingClientRect() { return {top: this.top}; },
    };
    const vv = {height: opts.vvHeight || 800, offsetTop: 0, scale: 1,
                addEventListener(t, fn) { vvListeners[t] = fn; }};
    const window = {
        innerWidth: opts.width || 400, innerHeight: opts.height || 800, scrollY: 0,
        visualViewport: opts.page === false ? undefined : vv,
        requestAnimationFrame(fn) { fn(); return 0; },
        scrollTo() { window.scrollY = 0; },
        addEventListener(t, fn) { listeners[t] = fn; },
    };
    const document = {
        querySelector: () => (opts.page === false ? null : app),
        getElementById: (id) => (id === 'pm-chat' && opts.page !== false ? chat : null),
        addEventListener: (t, fn) => { listeners[t] = fn; },
    };
    vm.runInNewContext(SOURCE, {window, document, Math, setTimeout: (fn) => fn()});
    return {api: window.OlympPmKeyboard, window, vv, vvListeners, listeners, app, chat};
}

test('the phone frame is the visible part of the screen, none at a zoom', () => {
    const {api} = load({page: false});
    assert.strictEqual(JSON.stringify(api.phoneFrame({height: 812.4, offsetTop: 0, scale: 1})), '{"top":0,"height":812}');
    assert.strictEqual(JSON.stringify(api.phoneFrame({height: 420, offsetTop: 310.6, scale: 1})), '{"top":311,"height":420}');
    assert.strictEqual(api.phoneFrame({height: 420, offsetTop: 0, scale: 2}), null);
    assert.strictEqual(api.phoneFrame(null), null);
    assert.strictEqual(api.phoneFrame({height: 0}), null);
});

test('the computer height reaches the bottom of the window, never too small', () => {
    const {api} = load({page: false});
    assert.strictEqual(api.deskHeight(90, 900), 794);
    assert.strictEqual(api.deskHeight(90, 400), 460);
    assert.strictEqual(api.deskHeight(-20, 900), 884);
});

test('on a phone the dialog follows the keyboard and keeps the last message', () => {
    const env = load({width: 390});
    assert.strictEqual(env.app.style.height, '800px');
    assert.strictEqual(env.app.style.top, '0px');
    env.chat.scrollTop = 1500;
    env.vv.height = 430;
    env.vv.offsetTop = 300;
    env.vvListeners.resize();
    assert.strictEqual(env.app.style.height, '430px');
    assert.strictEqual(env.app.style.top, '300px');
    assert.strictEqual(env.chat.scrollTop, 2000);
    env.vv.height = 800;
    env.vv.offsetTop = 0;
    env.vvListeners.scroll();
    assert.strictEqual(env.app.style.height, '800px');
    // Reading older messages: the keyboard does not throw the dialog to its end.
    env.chat.scrollTop = 200;
    env.chat.on.scroll();
    env.vv.height = 430;
    env.vvListeners.resize();
    assert.strictEqual(env.chat.scrollTop, 200);
});

test('the phone list is a plain page; a computer gets the window height', () => {
    const list = load({width: 390, dialog: false});
    assert.strictEqual(list.app.style.height, '');
    const desk = load({width: 1280, height: 900, top: 100});
    assert.strictEqual(desk.app.style.height, '784px');
    assert.strictEqual(desk.app.style.top, '');
    desk.window.innerHeight = 700;
    desk.listeners.resize();
    assert.strictEqual(desk.app.style.height, '584px');
});

test('a phone on its side counts as a phone: low and up to 999 px wide', () => {
    const {api} = load({page: false});
    assert.strictEqual(api.isPhone(390, 844), true);
    assert.strictEqual(api.isPhone(844, 390), true);
    assert.strictEqual(api.isPhone(932, 430), true);
    assert.strictEqual(api.isPhone(1024, 430), false);
    assert.strictEqual(api.isPhone(900, 800), false);
    assert.strictEqual(api.isPhone(1280, 900), false);
});

test('on its side the dialog takes the whole screen, and with the keyboard only the messages and the field', () => {
    const env = load({width: 844, height: 390, vvHeight: 390});
    assert.strictEqual(env.app.style.height, '390px');
    assert.strictEqual(env.app.classes.has('pm-low'), false);
    env.vv.height = 180;
    env.vv.offsetTop = 0;
    env.vvListeners.resize();
    assert.strictEqual(env.app.style.height, '180px');
    assert.strictEqual(env.app.classes.has('pm-low'), true);
    env.vv.height = 390;
    env.vvListeners.resize();
    assert.strictEqual(env.app.classes.has('pm-low'), false);
});
