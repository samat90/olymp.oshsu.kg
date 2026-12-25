/* Tests of the phone keyboard in a dialog (resources/messages/keyboard.js): the chat shrinks to the
 * space above the keyboard, the field is lifted to its edge, the last message stays in sight.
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

function load(withPage) {
    const listeners = {};
    const vvListeners = {};
    const scrolled = [];
    const chat = {style: {}, scrollHeight: 2000, scrollTop: 1500, clientHeight: 500};
    const form = {bottom: 820, getBoundingClientRect() { return {bottom: this.bottom}; }, contains: () => true};
    const vv = {height: 800, offsetTop: 0, addEventListener(t, fn) { vvListeners[t] = fn; }};
    const window = {
        visualViewport: withPage ? vv : undefined,
        requestAnimationFrame(fn) { fn(); return 0; },
        scrollBy(x, y) { scrolled.push(y); },
        addEventListener(t, fn) { listeners[t] = fn; },
    };
    const document = {
        getElementById: (id) => (withPage ? {'pm-chat': chat, 'pm-form': form}[id] : null),
        addEventListener() {},
    };
    vm.runInNewContext(SOURCE, {window, document, setTimeout: (fn) => fn(), Math});
    return {api: window.OlympPmKeyboard, chat, form, vv, resize: () => vvListeners.resize(), scrolled};
}

test('no keyboard: the chat keeps its size from the stylesheet', () => {
    const {api} = load(false);
    assert.strictEqual(api.chatHeight(800, 800), null);
    // The address bar of the browser hiding is not a keyboard.
    assert.strictEqual(api.chatHeight(740, 800), null);
});

test('keyboard open: the chat takes what is left above it', () => {
    const {api} = load(false);
    assert.strictEqual(api.chatHeight(420, 800), 320);
    assert.strictEqual(api.chatHeight(150, 800), 80);
});

test('the field is lifted to the top of the keyboard', () => {
    const {api} = load(false);
    assert.strictEqual(api.lift(820, 0, 420), 406);
    assert.strictEqual(api.lift(420, 380, 420), -374);
});

test('opening the keyboard shrinks the chat, lifts the field and keeps the last message', () => {
    const page = load(true);
    page.vv.height = 420;
    page.resize();
    assert.strictEqual(page.chat.style.maxHeight, '320px');
    assert.strictEqual(page.chat.style.minHeight, '0');
    assert.deepStrictEqual(page.scrolled, [406]);
    assert.strictEqual(page.chat.scrollTop, 2000);
});

test('closing the keyboard gives the chat its size back', () => {
    const page = load(true);
    page.vv.height = 420;
    page.resize();
    page.vv.height = 800;
    page.resize();
    assert.strictEqual(page.chat.style.maxHeight, '');
    assert.strictEqual(page.chat.style.minHeight, '');
});

test('a reader scrolled up in the history stays where they are', () => {
    const page = load(true);
    page.chat.scrollTop = 100;
    page.vv.height = 420;
    page.resize();
    assert.strictEqual(page.chat.scrollTop, 100);
});
