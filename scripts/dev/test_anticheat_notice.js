/* Tests of the note a participant sees when a leave or a paste was recorded (resources/editor/anticheat.js):
 * the note shows only when the server says it recorded the event, a second event reuses the open note,
 * and the button closes it. In a training nothing is sent and the note is a reminder.
 *
 *     node scripts/dev/test_anticheat_notice.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'editor', 'anticheat.js'), 'utf8');

class El {
    constructor(doc, tag) {
        this.ownerDocument = doc;
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.children = [];
        this.parentNode = null;
        this.listeners = {};
        this.className = '';
        this.textContent = '';
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    focus() { this.ownerDocument.activeElement = this; }
    descendants() { return this.children.flatMap((c) => [c, ...c.descendants()]); }
    querySelector(sel) {
        const cls = sel.replace(/^\./, '');
        return this.descendants().find((e) => e.className.split(' ').includes(cls)) || null;
    }
    // Enough of a parser for the note's own markup: every element with a class, nested as written.
    set innerHTML(html) {
        this.children = [];
        const stack = [this];
        const re = /<(\/?)(\w+)(?:\s+(?:type="[^"]*"\s*)?class="([^"]*)")?[^>]*>([^<]*)/g;
        let m;
        while ((m = re.exec(html))) {
            if (m[1]) { stack.pop(); continue; }
            const el = new El(this.ownerDocument, m[2]);
            el.className = m[3] || '';
            el.textContent = m[4] || '';
            stack[stack.length - 1].appendChild(el);
            stack.push(el);
        }
    }
    click() { (this.listeners.click || []).forEach((fn) => fn({type: 'click', target: this})); }
}

function setup(answer, remind) {
    const doc = {
        visibilityState: 'visible',
        listeners: {},
        activeElement: null,
        hasFocus() { return true; },
        createElement(tag) { return new El(doc, tag); },
        addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
    };
    doc.body = new El(doc, 'body');
    const store = {};
    const sent = [];
    const win = {
        OLYMP_ANTICHEAT: {
            contest: 'c1', user: 7, warnings: 0, max: 3, url: '/contest/c1/anticheat', csrf: 't',
            remind: !!remind,
            t: {recordedLeave: 'LEAVE', recordedPaste: 'PASTE', juryNote: 'JURY SEES', understood: 'GOT IT',
                remindLeave: 'YOU LEFT', remindPaste: 'YOU PASTED', remindNote: 'TRAINING, NOTHING RECORDED'},
        },
        addEventListener() {},
    };
    const sandbox = {
        window: win, document: doc, setTimeout, clearTimeout, setInterval, clearInterval, Promise, JSON, Date, Math,
        localStorage: {getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; }},
        fetch: (url, opts) => { sent.push(JSON.parse(opts.body)); return Promise.resolve({json: () => answer}); },
    };
    vm.runInNewContext(SOURCE, sandbox);
    return {win, doc, sent};
}

const tick = () => new Promise((r) => setTimeout(r, 0));
const notes = (doc) => doc.body.children.filter((c) => c.className === 'ac-backdrop');

test('a recorded paste shows the note with the jury line', async () => {
    const {win, doc, sent} = setup({ok: true, tracking: true, recorded: true});
    win.OlympAnticheat.onPaste('x'.repeat(50));
    await tick(); await tick();
    assert.strictEqual(sent[0].kind, 'paste');
    assert.strictEqual(notes(doc).length, 1);
    const note = notes(doc)[0];
    assert.strictEqual(note.attrs.role, 'alertdialog');
    assert.strictEqual(note.querySelector('.ac-title').textContent, 'PASTE');
    assert.strictEqual(note.querySelector('.ac-text').textContent, 'JURY SEES');
    assert.strictEqual(note.querySelector('.ac-btn').textContent, 'GOT IT');
});

test('a second event reuses the open note, the button closes it', async () => {
    const {win, doc} = setup({ok: true, tracking: true, recorded: true});
    win.OlympAnticheat.onPaste('a');
    await tick(); await tick();
    win.OlympAnticheat.showNotice('hidden');
    assert.strictEqual(notes(doc).length, 1);
    assert.strictEqual(notes(doc)[0].querySelector('.ac-title').textContent, 'LEAVE');
    notes(doc)[0].querySelector('.ac-btn').click();
    assert.strictEqual(notes(doc).length, 0);
    win.OlympAnticheat.showNotice('blur');
    assert.strictEqual(notes(doc).length, 1);
});

test('nothing is shown when the server did not record it', async () => {
    for (const answer of [{ok: true, tracking: false}, {ok: true, tracking: true, recorded: false}]) {
        const {win, doc} = setup(answer);
        win.OlympAnticheat.onPaste('a');
        await tick(); await tick();
        assert.strictEqual(notes(doc).length, 0);
    }
});

test('in a training a paste only brings up the reminder, nothing is sent', async () => {
    const {win, doc, sent} = setup({ok: true, tracking: true, recorded: true}, true);
    win.OlympAnticheat.onPaste('x'.repeat(50));
    await tick(); await tick();
    assert.strictEqual(sent.length, 0);
    assert.strictEqual(notes(doc).length, 1);
    assert.strictEqual(notes(doc)[0].querySelector('.ac-title').textContent, 'YOU PASTED');
    assert.strictEqual(notes(doc)[0].querySelector('.ac-text').textContent, 'TRAINING, NOTHING RECORDED');
    win.OlympAnticheat.showNotice('hidden');
    assert.strictEqual(notes(doc)[0].querySelector('.ac-title').textContent, 'YOU LEFT');
});
