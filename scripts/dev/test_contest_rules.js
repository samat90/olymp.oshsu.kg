/* Tests of the fair play rules window before joining a watched contest (resources/contest-rules.js):
 * a join form with data-integrity-rules opens the window instead of going to the server, "Join" works
 * only after the tick and then sends rules_accepted=1, "Not now", Esc and a click outside close it.
 *
 *     node scripts/dev/test_contest_rules.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const Rules = require(path.join(__dirname, '..', '..', 'resources', 'contest-rules.js'));

/* ---- a small DOM: just what the script uses ---- */

class El {
    constructor(doc, tag, props) {
        this.ownerDocument = doc;
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.children = [];
        this.parentNode = null;
        this.listeners = {};
        this.className = '';
        this.textContent = '';
        this.hidden = false;
        this.disabled = false;
        this.checked = false;
        Object.assign(this, props || {});
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    hasAttribute(k) { return k in this.attrs; }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    focus() { this.ownerDocument.activeElement = this; }
    descendants() { return this.children.flatMap((c) => [c, ...c.descendants()]); }
    querySelector(sel) {
        const m = /^\.(.+)$/.exec(sel);
        const n = /^input\[name="(.+)"\]$/.exec(sel);
        return this.descendants().find((e) => (m && e.className.split(' ').includes(m[1]))
            || (n && e.tagName === 'INPUT' && e.name === n[1])) || null;
    }
    set innerHTML(html) {
        this.children = [];
        if (html === TEMPLATE_HTML) this.ownerDocument.buildModal(this);
    }
    get innerHTML() { return this.html || ''; }
    fire(type, extra) {
        const ev = Object.assign({type, target: this, defaultPrevented: false,
            preventDefault() { this.defaultPrevented = true; }}, extra || {});
        (this.listeners[type] || []).forEach((fn) => fn(ev));
        return ev;
    }
    click() {
        if (this.className.includes('cr-agree')) {
            this.checked = !this.checked;
            return this.fire('change');
        }
        return this.fire('click');
    }
}

const TEMPLATE_HTML = '<div class="cr-modal">…</div>';

function makeDoc(withTemplate) {
    const doc = {
        listeners: {},
        activeElement: null,
        addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
        removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); },
        createElement(tag) { return new El(doc, tag); },
        asked: [],
        getElementById(id) {
            this.asked.push(id);
            if (!withTemplate) return null;
            if (id === 'integrity-rules-template') return doc.template;
            return id === 'integrity-rules-template-training' ? doc.trainingTemplate : null;
        },
        buildModal(wrap) {
            const modal = wrap.appendChild(new El(doc, 'div', {className: 'cr-modal'}));
            modal.appendChild(new El(doc, 'p', {className: 'cr-note', hidden: true}));
            modal.appendChild(new El(doc, 'input', {className: 'cr-agree', type: 'checkbox'}));
            modal.appendChild(new El(doc, 'button', {className: 'cr-cancel'}));
            modal.appendChild(new El(doc, 'button', {className: 'cr-join', disabled: true}));
        },
        fire(type, extra) {
            const ev = Object.assign({type, defaultPrevented: false,
                preventDefault() { this.defaultPrevented = true; }}, extra);
            (this.listeners[type] || []).slice().forEach((fn) => fn(ev));
            return ev;
        },
    };
    doc.body = new El(doc, 'body');
    doc.template = new El(doc, 'template', {html: TEMPLATE_HTML});
    doc.trainingTemplate = new El(doc, 'template', {html: TEMPLATE_HTML});
    return doc;
}

function makeForm(doc, rules) {
    const form = doc.body.appendChild(new El(doc, 'form'));
    form.sent = 0;
    form.submit = function () { this.sent += 1; };
    if (rules !== undefined) form.setAttribute('data-integrity-rules', rules);
    return form;
}

function setup(withTemplate = true, rules = '') {
    const doc = makeDoc(withTemplate);
    Rules.init(doc);
    const form = makeForm(doc, rules);
    return {doc, form, submit: () => doc.fire('submit', {target: form})};
}

const backdrop = (doc) => doc.body.children.find((c) => c.className === 'cr-backdrop') || null;
const part = (doc, cls) => backdrop(doc).querySelector('.' + cls);

/* ---- tests ---- */

test('a join form with the rules opens the window and does not go to the server', () => {
    const {doc, form, submit} = setup();
    const ev = submit();
    assert.ok(ev.defaultPrevented);
    assert.ok(backdrop(doc));
    assert.strictEqual(form.sent, 0);
    assert.ok(part(doc, 'cr-join').disabled, 'Join is off until the tick');
    assert.strictEqual(doc.activeElement, part(doc, 'cr-agree'));
});

test('Join works only after the tick and sends rules_accepted=1', () => {
    const {doc, form, submit} = setup();
    submit();
    part(doc, 'cr-join').click();
    assert.strictEqual(form.sent, 0, 'no tick, no join');
    part(doc, 'cr-agree').click();
    assert.strictEqual(part(doc, 'cr-join').disabled, false);
    part(doc, 'cr-join').click();
    assert.strictEqual(form.sent, 1);
    const input = form.querySelector('input[name="rules_accepted"]');
    assert.ok(input);
    assert.strictEqual(input.type, 'hidden');
    assert.strictEqual(input.value, '1');
    assert.strictEqual(backdrop(doc), null, 'the window closes');
});

test('unticking switches Join off again', () => {
    const {doc, submit} = setup();
    submit();
    part(doc, 'cr-agree').click();
    part(doc, 'cr-agree').click();
    assert.ok(part(doc, 'cr-join').disabled);
});

test('Not now, Esc and a click outside close the window without joining', () => {
    const {doc, form, submit} = setup();
    submit();
    part(doc, 'cr-cancel').click();
    assert.strictEqual(backdrop(doc), null);

    submit();
    doc.fire('keydown', {key: 'Escape'});
    assert.strictEqual(backdrop(doc), null);
    assert.deepStrictEqual(doc.listeners.keydown, [], 'the Esc listener goes away with the window');

    submit();
    const wrap = backdrop(doc);
    part(doc, 'cr-modal').fire('click');
    assert.ok(backdrop(doc), 'a click inside keeps it open');
    wrap.fire('click');
    assert.strictEqual(backdrop(doc), null);
    assert.strictEqual(form.sent, 0);
});

test('the note about the timer is shown only when the form has one', () => {
    let s = setup(true, '');
    s.submit();
    assert.ok(part(s.doc, 'cr-note').hidden);

    s = setup(true, 'Your time starts when you join.');
    s.submit();
    const note = part(s.doc, 'cr-note');
    assert.strictEqual(note.hidden, false);
    assert.strictEqual(note.textContent, 'Your time starts when you join.');
});

test('forms without the rules and forms already ticked go straight on', () => {
    const doc = makeDoc(true);
    Rules.init(doc);
    const plain = makeForm(doc);
    assert.strictEqual(doc.fire('submit', {target: plain}).defaultPrevented, false);

    const ticked = makeForm(doc, '');
    ticked.appendChild(new El(doc, 'input', {name: 'rules_accepted', value: '1'}));
    assert.strictEqual(doc.fire('submit', {target: ticked}).defaultPrevented, false);
    assert.strictEqual(backdrop(doc), null);
});

test('without the window template the server shows its own rules page', () => {
    const {doc, submit} = setup(false);
    assert.strictEqual(submit().defaultPrevented, false);
    assert.strictEqual(backdrop(doc), null);
});

test('init twice does not open two windows', () => {
    const {doc, submit} = setup();
    Rules.init(doc);
    submit();
    assert.strictEqual(doc.body.children.filter((c) => c.className === 'cr-backdrop').length, 1);
});

test('a training join form opens the training window', () => {
    const {doc, form, submit} = setup();
    form.setAttribute('data-integrity-template', 'integrity-rules-template-training');
    assert.ok(submit().defaultPrevented);
    assert.ok(backdrop(doc));
    assert.deepStrictEqual(doc.asked, ['integrity-rules-template-training']);
});

test('an ordinary join form opens the ordinary window', () => {
    const {doc, submit} = setup();
    submit();
    assert.deepStrictEqual(doc.asked, ['integrity-rules-template']);
});
