/* Tests of editing code with the fingers (resources/editor/touch-edit.js): a text field lies over
 * the code, what is typed, deleted or pasted in it goes into the editor, the editor's own changes
 * come back, and the two scroll together.
 *
 *     node scripts/dev/test_touch_edit.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const TE = require(path.join(__dirname, '..', '..', 'resources', 'editor', 'touch-edit.js'));

/* ---- a small DOM ---- */

class El {
    constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.children = [];
        this.attrs = {};
        this.style = {};
        this.listeners = {};
        this.hidden = false;
        this.readOnly = false;
        this.value = '';
        this.selectionStart = 0;
        this.selectionEnd = 0;
        this.selectionDirection = 'forward';
        this.scrollTop = 0;
        this.scrollLeft = 0;
        const classes = new Set();
        this.classList = {add: (c) => classes.add(c), contains: (c) => classes.has(c)};
    }
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    dispatch(type, props) {
        const e = Object.assign({type, defaultPrevented: false, propagationStopped: false,
            preventDefault() { this.defaultPrevented = true; },
            stopPropagation() { this.propagationStopped = true; }}, props || {});
        (this.listeners[type] || []).forEach((fn) => fn(e));
        return e;
    }
    focus() { global.document.activeElement = this; }
    setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; }
    setRangeText(text, a, b) {
        this.value = this.value.slice(0, a) + text + this.value.slice(b);
        this.selectionStart = this.selectionEnd = a + text.length;
    }
    /* What the phone does when the user types or pastes: change the text, then fire input. */
    type(text, inputType) {
        this.setRangeText(text, this.selectionStart, this.selectionEnd);
        this.dispatch('input', {inputType: inputType || 'insertText'});
    }
}

function makeDocument(execCommand) {
    const doc = new El('#document');
    doc.activeElement = null;
    doc.createElement = (tag) => new El(tag);
    doc.execCommand = execCommand || (() => false);
    return doc;
}

/* ---- a small Monaco-like editor ---- */

function makeEditor(text, opts) {
    opts = opts || {};
    let lines = text.split('\n');
    const eol = opts.eol || '\n';
    const offset = (l, c) => lines.slice(0, l - 1).reduce((n, s) => n + s.length + 1, 0) + c - 1;
    const on = {content: [], model: [], scroll: [], layout: [], config: []};
    const model = {
        getValue: (pref) => lines.join(pref === 1 ? '\n' : eol),
        getOptions: () => ({tabSize: 4}),
        replace(r, t) {
            const all = lines.join('\n');
            lines = (all.slice(0, offset(r.startLineNumber, r.startColumn)) + t.replace(/\r\n/g, '\n') +
                all.slice(offset(r.endLineNumber, r.endColumn))).split('\n');
        },
        setValue(v) { lines = v.split('\n'); on.content.forEach((f) => f()); }
    };
    let current = model;
    const ed = {
        dom: new El('div'), model, edits: [], undoStops: 0, triggered: [], selection: null, scrollTop: 0, scrollLeft: 0,
        extraClass: '',
        // Like Monaco: no view without a file, and a new view (a new element) for each file opened.
        getDomNode: () => (current ? ed.dom : null),
        getModel: () => current,
        setModel(m) { current = m; ed.dom = new El('div'); on.model.forEach((f) => f()); },
        updateOptions(o) { if ('extraEditorClassName' in o) ed.extraClass = o.extraEditorClassName; },
        executeEdits(source, edits) {
            ed.edits.push({source, text: edits[0].text, range: edits[0].range});
            edits.forEach((e) => model.replace(e.range, e.text));
            on.content.forEach((f) => f());
            return true;
        },
        pushUndoStop() { ed.undoStops++; },
        trigger(source, id) { ed.triggered.push(id); },
        setSelection(s) { ed.selection = s; },
        getScrollTop: () => ed.scrollTop,
        getScrollLeft: () => ed.scrollLeft,
        setScrollPosition(p) {
            ed.scrollTop = p.scrollTop;
            ed.scrollLeft = p.scrollLeft;
            on.scroll.forEach((f) => f());
        },
        getLayoutInfo: () => ({contentLeft: 52, width: 400, height: 300}),
        getOption(id) {
            if (id === 7) return {fontFamily: 'JetBrains Mono', fontSize: 16, fontWeight: 'normal', lineHeight: 22,
                letterSpacing: 0, fontFeatureSettings: '"liga" off, "calt" off'};
            if (id === 9) return {top: 8, bottom: 0};
            if (id === 39) return ed.extraClass;
            throw new Error('unknown option');
        },
        onDidChangeModelContent: (f) => on.content.push(f),
        onDidChangeModel: (f) => on.model.push(f),
        onDidScrollChange: (f) => on.scroll.push(f),
        onDidLayoutChange: (f) => on.layout.push(f),
        onDidChangeConfiguration: (f) => on.config.push(f)
    };
    return ed;
}

const OPTIONS = {fontInfo: 7, padding: 9, extraEditorClassName: 39};

function setup(text, opts) {
    opts = opts || {};
    global.document = makeDocument(opts.execCommand);
    const ed = makeEditor(text, opts);
    const touch = TE.attach(ed, Object.assign({options: OPTIONS}, opts.attach || {}));
    return {ed, touch, area: touch.area};
}

/* ---- tests ---- */

test('the field lies over the code with the same text, font and lines', () => {
    const {ed, area} = setup('int main() {\n    return 0;\n}');
    assert.strictEqual(area.tagName, 'TEXTAREA');
    assert.ok(ed.dom.children.includes(area));
    assert.ok(ed.dom.classList.contains('ote-on'));
    assert.strictEqual(area.value, 'int main() {\n    return 0;\n}');
    assert.strictEqual(area.style.left, '52px');
    assert.strictEqual(area.style.width, '348px');
    assert.strictEqual(area.style.height, '300px');
    assert.strictEqual(area.style.fontSize, '16px');
    assert.strictEqual(area.style.lineHeight, '22px');
    assert.strictEqual(area.style.fontFamily, 'JetBrains Mono');
    assert.strictEqual(area.style.paddingTop, '8px');
    assert.strictEqual(area.style.tabSize, '4');
    // No phone autocorrect in code.
    assert.strictEqual(area.getAttribute('autocorrect'), 'off');
    assert.strictEqual(area.getAttribute('autocapitalize'), 'off');
    assert.strictEqual(area.getAttribute('spellcheck'), 'false');
    assert.strictEqual(area.getAttribute('wrap'), 'off');
});

test('typing goes into the editor as one small edit', () => {
    const {ed, area} = setup('print(1)\nprint(2)');
    area.focus();
    area.setSelectionRange(15, 15); // after "print(" on line 2
    area.type('4');
    assert.strictEqual(ed.model.getValue(), 'print(1)\nprint(42)');
    assert.deepStrictEqual(ed.edits[0].range, {startLineNumber: 2, startColumn: 7, endLineNumber: 2, endColumn: 7});
    assert.strictEqual(ed.edits[0].text, '4');
    assert.strictEqual(ed.edits[0].source, 'touch');
    // The editor's cursor follows.
    assert.deepStrictEqual(ed.selection, {selectionStartLineNumber: 2, selectionStartColumn: 8,
        positionLineNumber: 2, positionColumn: 8});
});

test('a selected piece is deleted or replaced', () => {
    const {ed, area} = setup('a = 1\nb = 2\nc = 3');
    area.focus();
    area.setSelectionRange(2, 14); // "= 1\nb = 2\nc " -> across lines
    area.type('');
    assert.strictEqual(ed.model.getValue(), 'a = 3');
    assert.strictEqual(ed.edits.length, 1);
    assert.strictEqual(ed.edits[0].range.startLineNumber, 1);
    assert.strictEqual(ed.edits[0].range.endLineNumber, 3);
    area.setSelectionRange(0, 5); // select all and type over it
    area.type('x');
    assert.strictEqual(ed.model.getValue(), 'x');
});

test('a paste is its own undo step and goes to the contest check with the pasted text', () => {
    const pastes = [];
    const {ed, area} = setup('x = 1\n', {attach: {onPaste: (text, undo) => pastes.push({text, undo})}});
    area.focus();
    area.setSelectionRange(6, 6);
    area.dispatch('paste');
    area.type('for i in range(10):\n    print(i)', 'insertFromPaste');
    assert.strictEqual(ed.model.getValue(), 'x = 1\nfor i in range(10):\n    print(i)');
    assert.strictEqual(ed.edits[0].source, 'touch-paste');
    assert.strictEqual(ed.undoStops, 2);
    assert.strictEqual(pastes.length, 1);
    assert.strictEqual(pastes[0].text, 'for i in range(10):\n    print(i)');
    pastes[0].undo();
    assert.deepStrictEqual(ed.triggered, ['undo']);
    // Typing after it is not a paste.
    area.type('#');
    assert.strictEqual(pastes.length, 1);
    assert.strictEqual(ed.edits[1].source, 'touch');
});

test('a paste is known from the paste event too (browsers without inputType)', () => {
    const pastes = [];
    const {area} = setup('', {attach: {onPaste: (text) => pastes.push(text)}});
    area.focus();
    area.dispatch('paste');
    area.type('abc', undefined);
    assert.deepStrictEqual(pastes, ['abc']);
});

test('changes of the editor itself come back into the field', () => {
    const {ed, area} = setup('one');
    area.focus();
    area.setSelectionRange(3, 3);
    ed.model.setValue('one\ntwo');
    assert.strictEqual(area.value, 'one\ntwo');
    assert.strictEqual(area.selectionStart, 3);
    // Undo in the editor (the contest check takes a paste back) shows in the field too.
    ed.model.setValue('');
    assert.strictEqual(area.value, '');
    assert.strictEqual(area.selectionStart, 0);
});

test('another file opened in the editor shows in the field; no file hides it', () => {
    const {ed, area} = setup('main.cpp');
    const other = makeEditor('print("other")').model;
    ed.setModel(other);
    assert.strictEqual(area.value, 'print("other")');
    assert.strictEqual(area.hidden, false);
    ed.setModel(null);
    assert.strictEqual(area.hidden, true);
});

test('Windows line ends in the code do not shift the edits', () => {
    const {ed, area} = setup('a\nb\nc', {eol: '\r\n'});
    assert.strictEqual(area.value, 'a\nb\nc');
    area.focus();
    area.setSelectionRange(4, 4);
    area.type('X');
    assert.deepStrictEqual(ed.edits[0].range, {startLineNumber: 3, startColumn: 1, endLineNumber: 3, endColumn: 1});
    assert.strictEqual(ed.model.getValue(1), 'a\nb\nXc');
});

test('a new line keeps the indent and indents after an opening bracket or a colon', () => {
    const {ed, area} = setup('def f():');
    area.focus();
    area.setSelectionRange(8, 8);
    const e = area.dispatch('keydown', {key: 'Enter'});
    assert.ok(e.defaultPrevented);
    assert.strictEqual(ed.model.getValue(), 'def f():\n    ');
    area.type('x = 1');
    area.dispatch('keydown', {key: 'Enter'});
    assert.strictEqual(ed.model.getValue(), 'def f():\n    x = 1\n    ');
    assert.strictEqual(TE.indentAfter('    if (a) {', '    '), '        ');
    assert.strictEqual(TE.indentAfter('\tx', '    '), '\t');
});

test('the phone\'s own insert command is used when the browser has it', () => {
    const calls = [];
    let area;
    const exec = (cmd, ui, text) => { calls.push([cmd, text]); area.type(text); return true; };
    ({area} = setup('{', {execCommand: exec}));
    area.focus();
    area.setSelectionRange(1, 1);
    area.dispatch('keydown', {key: 'Enter'});
    assert.deepStrictEqual(calls, [['insertText', '\n    ']]);
    assert.strictEqual(area.value, '{\n    ');
});

test('Tab puts spaces; a word being composed on the keyboard is left alone', () => {
    const {ed, area} = setup('');
    area.focus();
    area.dispatch('keydown', {key: 'Tab'});
    assert.strictEqual(ed.model.getValue(), '    ');
    const e = area.dispatch('keydown', {key: 'Enter', isComposing: true});
    assert.ok(!e.defaultPrevented);
    const e2 = area.dispatch('keydown', {key: 'Enter', keyCode: 229});
    assert.ok(!e2.defaultPrevented);
});

test('run, submit and save keys work from the field and only once', () => {
    const calls = [];
    const {area} = setup('x', {attach: {onRun: () => calls.push('run'), onSubmit: () => calls.push('submit'),
        onSave: () => calls.push('save')}});
    let e = area.dispatch('keydown', {key: 'Enter', ctrlKey: true});
    assert.ok(e.defaultPrevented && e.propagationStopped);
    area.dispatch('keydown', {key: 'Enter', metaKey: true, shiftKey: true});
    area.dispatch('keydown', {key: 's', ctrlKey: true});
    assert.deepStrictEqual(calls, ['run', 'submit', 'save']);
    // Without a handler the key goes on to the page (the Compiler listens there).
    const {area: area2} = setup('x');
    e = area2.dispatch('keydown', {key: 'Enter', ctrlKey: true});
    assert.ok(!e.propagationStopped);
});

test('the field and the code scroll together', () => {
    const {ed, area} = setup('a\n'.repeat(200));
    area.scrollTop = 440;
    area.scrollLeft = 30;
    area.dispatch('scroll');
    assert.strictEqual(ed.scrollTop, 440);
    assert.strictEqual(ed.scrollLeft, 30);
    // The editor scrolls by itself (an error line is shown): the field follows.
    ed.setScrollPosition({scrollTop: 100, scrollLeft: 0});
    assert.strictEqual(area.scrollTop, 100);
    assert.strictEqual(area.scrollLeft, 0);
});

test('a read-only editor gives a read-only field (select and copy only)', () => {
    const {area} = setup('x', {attach: {readOnly: true}});
    assert.strictEqual(area.readOnly, true);
    const e = area.dispatch('keydown', {key: 'Enter'});
    assert.ok(!e.defaultPrevented);
});

test('a selection made with the phone\'s handles is the editor\'s selection too', () => {
    const {ed, area} = setup('alpha beta\ngamma');
    area.focus();
    area.setSelectionRange(6, 16);
    area.selectionDirection = 'backward';
    global.document.dispatch('selectionchange');
    assert.deepStrictEqual(ed.selection, {selectionStartLineNumber: 2, selectionStartColumn: 6,
        positionLineNumber: 1, positionColumn: 7});
    // Without the focus in the field nothing is changed.
    ed.selection = null;
    global.document.activeElement = null;
    global.document.dispatch('selectionchange');
    assert.strictEqual(ed.selection, null);
});

test('the smallest change never splits an emoji', () => {
    assert.deepStrictEqual(TE.diff('abc', 'abXc'), {start: 2, end: 2, text: 'X'});
    assert.deepStrictEqual(TE.diff('a😀b', 'a😃b'), {start: 1, end: 3, text: '😃'});
    assert.deepStrictEqual(TE.diff('aa', 'aaa'), {start: 2, end: 2, text: 'a'});
    assert.deepStrictEqual(TE.diff('same', 'same'), {start: 4, end: 4, text: ''});
    assert.deepStrictEqual(TE.posAt('ab\ncd', 4), {lineNumber: 2, column: 2});
    assert.deepStrictEqual(TE.posAt('ab\n', 3), {lineNumber: 2, column: 1});
});

test('phones and tablets get the field, computers do not', () => {
    const win = (coarse) => ({matchMedia: () => ({matches: coarse})});
    assert.strictEqual(TE.isTouchDevice(win(true)), true);
    assert.strictEqual(TE.isTouchDevice(win(false)), false);
    assert.strictEqual(TE.isTouchDevice({ontouchstart: null}), true);
    assert.strictEqual(TE.isTouchDevice({}), false);
});

test('focus goes to the field so the phone keyboard types into it', () => {
    const {touch, area} = setup('x');
    touch.focus();
    assert.strictEqual(global.document.activeElement, area);
});

test('the field stays over the code when another file is opened (Monaco builds a new view)', () => {
    const {ed, area} = setup('a');
    // The mark is an editor option, so every new view of Monaco keeps it.
    assert.strictEqual(ed.extraClass, 'ote-on');
    const second = Object.assign({}, ed.model, {getValue: () => 'Console.WriteLine();'});
    ed.setModel(null);
    assert.strictEqual(area.hidden, true);
    ed.setModel(second);
    assert.ok(ed.dom.children.includes(area), 'the field is in the new view');
    assert.strictEqual(area.parentNode, ed.dom);
    assert.ok(ed.dom.classList.contains('ote-on'));
    assert.strictEqual(area.hidden, false);
    assert.strictEqual(area.value, 'Console.WriteLine();');
});

test('the mark keeps the editor\'s own extra classes', () => {
    global.document = makeDocument();
    const ed = makeEditor('x');
    ed.extraClass = 'mine';
    TE.attach(ed, {options: OPTIONS});
    assert.strictEqual(ed.extraClass, 'mine ote-on');
    TE.attach(ed, {options: OPTIONS});
    assert.strictEqual(ed.extraClass, 'mine ote-on');
});
