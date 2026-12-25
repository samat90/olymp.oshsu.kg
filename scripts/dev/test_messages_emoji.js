/* Tests of the emoji panel of a dialog (resources/messages/emoji.js): the emoji goes where the cursor
 * stands, the length limit of the field holds, the panel opens and closes.
 *
 *     node scripts/dev/test_messages_emoji.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'messages', 'emoji.js'), 'utf8');

class El {
    constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.children = [];
        this.listeners = {};
        this.hidden = false;
        this.textContent = '';
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    fire(type, event = {}) { (this.listeners[type] || []).forEach((fn) => fn(Object.assign({target: this, preventDefault() {}}, event))); }
    contains(el) { return el === this || this.children.includes(el); }
    closest(sel) { return sel === 'button' && this.tagName === 'BUTTON' ? this : null; }
    focus() { this.focused = true; }
}

function setup(value = '', start = value.length, end = start, max = '2000') {
    const button = new El('button');
    const panel = new El('div');
    panel.hidden = true;
    const input = new El('textarea');
    input.value = value;
    input.selectionStart = start;
    input.selectionEnd = end;
    input.setAttribute('maxlength', max);
    input.setSelectionRange = (a, b) => { input.selectionStart = a; input.selectionEnd = b; };
    input.dispatchEvent = () => { input.inputs = (input.inputs || 0) + 1; };
    input.form = new El('form');
    const docListeners = {};
    const doc = {
        getElementById: (id) => ({'pm-emoji': button, 'pm-emoji-panel': panel, 'pm-text': input})[id] || null,
        createElement: (tag) => new El(tag),
        addEventListener: (type, fn) => { (docListeners[type] = docListeners[type] || []).push(fn); },
    };
    const win = {document: doc};
    vm.runInNewContext(SOURCE, {window: win, Event: class { constructor(t) { this.type = t; } }});
    return {button, panel, input, docListeners, api: win.OlympEmoji};
}

const pick = (env, emoji) => {
    const b = env.panel.children.find((c) => c.textContent === emoji);
    env.panel.fire('click', {target: b});
};

test('the emoji goes where the cursor stands', () => {
    const env = setup('Привет мир', 6);
    pick(env, '👍');
    assert.strictEqual(env.input.value, 'Привет👍 мир');
    assert.strictEqual(env.input.selectionStart, 6 + '👍'.length);
    assert.ok(env.input.focused);
    assert.strictEqual(env.input.inputs, 1);
});

test('a selected piece of text is replaced', () => {
    const env = setup('Это плохо', 4, 9);
    pick(env, '🔥');
    assert.strictEqual(env.input.value, 'Это 🔥');
});

test('the length limit of the field holds', () => {
    const env = setup('x'.repeat(1999), 1999, 1999, '2000');
    pick(env, '😀');  // two code units: 2001 > 2000
    assert.strictEqual(env.input.value.length, 1999);
});

test('insert puts text at the end when the cursor is unknown', () => {
    const {api} = setup();
    const r = api.insert('ab', undefined, undefined, '✅', 0);
    assert.strictEqual(r.value, 'ab✅');
    assert.strictEqual(r.caret, 3);
    assert.strictEqual(api.insert('ab', 1, 1, '✅', 2), null);
});

test('the panel has its emoji as buttons that never send the form', () => {
    const env = setup();
    assert.strictEqual(env.panel.children.length, env.api.list.length);
    assert.ok(env.panel.children.every((b) => b.type === 'button'));
});

test('the button opens and closes the panel, Escape and sending close it', () => {
    const env = setup();
    env.button.fire('click');
    assert.strictEqual(env.panel.hidden, false);
    assert.strictEqual(env.button.getAttribute('aria-expanded'), 'true');
    env.docListeners.keydown[0]({key: 'Escape'});
    assert.strictEqual(env.panel.hidden, true);
    env.button.fire('click');
    env.input.form.fire('submit');
    assert.strictEqual(env.panel.hidden, true);
});

test('a click elsewhere on the page closes the panel', () => {
    const env = setup();
    env.button.fire('click');
    env.docListeners.click[0]({target: new El('div')});
    assert.strictEqual(env.panel.hidden, true);
});
