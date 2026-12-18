/* Tests of how a written answer is entered (resources/answer_signals.js): pasted characters, typed characters
 * with their typing time, pauses, words from a phone keyboard, leaving the page and blocked pastes.
 *
 *     node scripts/dev/test_answer_signals.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const AnswerSignals = require(path.join(__dirname, '..', '..', 'resources', 'answer_signals.js'));

class Target {
    constructor() { this.listeners = {}; }
    addEventListener(name, fn) { (this.listeners[name] = this.listeners[name] || []).push(fn); }
    fire(name, event) { (this.listeners[name] || []).forEach((fn) => fn(event || {})); }
}

function field() {
    const doc = new Target();
    doc.visibilityState = 'visible';
    const el = new Target();
    el.ownerDocument = doc;
    return el;
}

function clock() {
    const c = {t: 1000};
    c.now = () => c.t;
    return c;
}

function type(el, c, text, gap) {
    for (const ch of text) {
        c.t += gap;
        el.fire('input', {inputType: ch === '\n' ? 'insertLineBreak' : 'insertText', data: ch === '\n' ? null : ch});
    }
}

test('pasted text counts without extra spaces', () => {
    const el = field();
    const signals = AnswerSignals.watch(el);
    el.fire('paste', {clipboardData: {getData: () => '  print( 1 )\n\n  print(2)  '}});
    assert.strictEqual(signals.pasted, 'print( 1 ) print(2)'.length);
});

test('typing time is the sum of short gaps between typed characters', () => {
    const el = field();
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now}).attach(el);
    type(el, c, 'abc\nd', 200);
    assert.strictEqual(tracker.signals.typed, 5);
    assert.strictEqual(tracker.signals.active, 800);   // the first character starts the clock
    c.t += AnswerSignals.PAUSE + 1;                    // thinking is not typing
    type(el, c, 'e', 0);
    assert.strictEqual(tracker.signals.active, 800);
});

test('words from a phone keyboard or autocomplete are not typing speed', () => {
    const el = field();
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now}).attach(el);
    c.t += 100;
    el.fire('input', {inputType: 'insertText', data: 'программа '});
    el.fire('input', {inputType: 'insertReplacementText', data: 'цикл'});
    el.fire('input', {inputType: 'deleteContentBackward'});
    assert.deepStrictEqual(tracker.signals, {pasted: 0, typed: 0, active: 0, hidden: 0});
});

test('leaving the page counts only after the answer was started', () => {
    const el = field();
    const signals = AnswerSignals.watch(el);
    el.ownerDocument.visibilityState = 'hidden';
    el.ownerDocument.fire('visibilitychange');
    assert.strictEqual(signals.hidden, 0);
    el.fire('focus');
    el.ownerDocument.fire('visibilitychange');
    el.ownerDocument.visibilityState = 'visible';
    el.ownerDocument.fire('visibilitychange');
    assert.strictEqual(signals.hidden, 1);
});

test('coming back after leaving does not count the time away as typing', () => {
    const el = field();
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now}).attach(el);
    type(el, c, 'ab', 100);
    tracker.left();
    type(el, c, 'c', 100);
    assert.strictEqual(tracker.signals.active, 100);
    assert.strictEqual(tracker.signals.hidden, 1);
});

test('a blocked paste is not counted', () => {
    const el = field();
    const tracker = new AnswerSignals.Tracker({skipPaste: () => true}).attach(el);
    el.fire('paste', {clipboardData: {getData: () => 'answer'}});
    assert.strictEqual(tracker.signals.pasted, 0);
});

test('a question drawn again keeps counting into the same answer', () => {
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now});
    const first = field();
    tracker.attach(first);
    first.fire('paste', {clipboardData: {getData: () => 'abc'}});
    const second = field();
    tracker.attach(second);
    second.fire('paste', {clipboardData: {getData: () => 'de'}});
    assert.strictEqual(tracker.signals.pasted, 5);
});

test('the writing time runs from the first change to the last when asked for', () => {
    const el = field();
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now, spent: true}).attach(el);
    assert.strictEqual(tracker.signals.spent, undefined);
    type(el, c, 'ab', 1000);
    c.t += 30000;
    el.fire('paste', {clipboardData: {getData: () => 'cd'}});
    el.fire('input', {inputType: 'insertFromPaste'});
    assert.strictEqual(tracker.signals.spent, 31000);
});

test('without the option there is no writing time', () => {
    const el = field();
    const c = clock();
    const tracker = new AnswerSignals.Tracker({now: c.now}).attach(el);
    type(el, c, 'ab', 1000);
    assert.strictEqual(tracker.signals.spent, undefined);
});
