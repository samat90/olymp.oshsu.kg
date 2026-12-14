/* Tests of selecting code with the fingers in the editor (resources/editor/touch-select.js):
 * holding a finger selects a word, the handles move the ends, the bar copies, cuts, pastes,
 * deletes and selects everything, and the editor's tap after a long press does not undo it.
 *
 *     node scripts/dev/test_touch_select.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const TS = require(path.join(__dirname, '..', '..', 'resources', 'editor', 'touch-select.js'));

/* ---- a small Monaco-like editor ---- */

const cmp = (a, b) => a.lineNumber - b.lineNumber || a.column - b.column;

function toRange(s) {
    if ('selectionStartLineNumber' in s) {
        const a = {lineNumber: s.selectionStartLineNumber, column: s.selectionStartColumn};
        const b = {lineNumber: s.positionLineNumber, column: s.positionColumn};
        const [x, y] = cmp(a, b) <= 0 ? [a, b] : [b, a];
        return {startLineNumber: x.lineNumber, startColumn: x.column, endLineNumber: y.lineNumber, endColumn: y.column};
    }
    return {startLineNumber: s.startLineNumber, startColumn: s.startColumn, endLineNumber: s.endLineNumber, endColumn: s.endColumn};
}

function makeModel(text) {
    let lines = text.split('\n');
    const offset = (l, c) => lines.slice(0, l - 1).reduce((n, s) => n + s.length + 1, 0) + c - 1;
    return {
        getValue: () => lines.join('\n'),
        setValue: (v) => { lines = v.split('\n'); },
        getLineContent: (l) => lines[l - 1],
        getWordAtPosition(pos) {
            const s = lines[pos.lineNumber - 1];
            const re = /[A-Za-zА-Яа-яЁё0-9_]+/g;
            let m;
            while ((m = re.exec(s))) {
                if (m.index + 1 <= pos.column && pos.column <= m.index + m[0].length + 1 &&
                    !(pos.column === m.index + m[0].length + 1 && /\w/.test(s.charAt(pos.column - 1)))) {
                    if (pos.column <= m.index + m[0].length) return {word: m[0], startColumn: m.index + 1, endColumn: m.index + m[0].length + 1};
                }
            }
            return null;
        },
        getValueInRange(r) {
            const all = lines.join('\n');
            return all.slice(offset(r.startLineNumber, r.startColumn), offset(r.endLineNumber, r.endColumn));
        },
        getFullModelRange: () => ({startLineNumber: 1, startColumn: 1, endLineNumber: lines.length, endColumn: lines[lines.length - 1].length + 1}),
        replace(r, text) {
            const all = lines.join('\n');
            const v = all.slice(0, offset(r.startLineNumber, r.startColumn)) + text + all.slice(offset(r.endLineNumber, r.endColumn));
            lines = v.split('\n');
        }
    };
}

function makeEditor(text, dom) {
    const model = makeModel(text);
    let sel = {startLineNumber: 1, startColumn: 1, endLineNumber: 1, endColumn: 1};
    const listeners = {sel: [], scroll: []};
    const ed = {
        model, pastes: [], edits: [], focused: 0, scrollTop: 0,
        getModel: () => model,
        getDomNode: () => dom,
        getSelection: () => Object.assign({}, sel),
        setSelection(s) { sel = toRange(s); listeners.sel.forEach((f) => f()); },
        executeEdits(source, edits) {
            ed.edits.push(source);
            edits.forEach((e) => model.replace(e.range, e.text));
            const r = edits[0].range;
            sel = {startLineNumber: r.startLineNumber, startColumn: r.startColumn, endLineNumber: r.startLineNumber, endColumn: r.startColumn};
            listeners.sel.forEach((f) => f());
            return true;
        },
        pushUndoStop() {},
        focus() { ed.focused++; },
        trigger(source, id, args) {
            if (id === 'paste') {
                ed.pastes.push(args.text);
                ed.executeEdits('paste', [{range: sel, text: args.text}]);
            }
        },
        // Characters are 10 px wide and lines 20 px high; the text starts at x = 50.
        getTargetAtClientPoint(x, y) {
            const lineNumber = Math.floor(y / 20) + 1;
            const line = model.getLineContent(lineNumber);
            if (line === undefined) return null;
            const column = Math.max(1, Math.min(line.length + 1, Math.round((x - 50) / 10) + 1));
            return {position: {lineNumber, column}};
        },
        getScrolledVisiblePosition: (p) => ({top: (p.lineNumber - 1) * 20, left: 50 + (p.column - 1) * 10, height: 20}),
        getScrollTop: () => ed.scrollTop,
        setScrollTop(v) { ed.scrollTop = v; },
        onDidChangeCursorSelection: (f) => listeners.sel.push(f),
        onDidScrollChange: (f) => listeners.scroll.push(f)
    };
    return ed;
}

/* ---- a small DOM ---- */

class El {
    constructor(tag) {
        this.tagName = tag;
        this.children = [];
        this.parent = null;
        this.listeners = {};
        this.style = {};
        this.attrs = {};
        this.hidden = false;
        this.className = '';
        this.textContent = '';
        this.clientWidth = 400;
        this.clientHeight = 200;
        this.offsetWidth = 300;
        this.offsetHeight = 40;
    }
    appendChild(c) { c.parent = this; this.children.push(c); return c; }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); }
    set innerHTML(v) { this.children = []; }
    get firstChild() { return this.children[0] || null; }
    contains(el) { for (let e = el; e; e = e.parent) if (e === this) return true; return false; }
    setAttribute(k, v) { this.attrs[k] = v; }
    select() {}
    addEventListener(type, f, opts) {
        const capture = opts === true || (opts && opts.capture);
        (this.listeners[type] = this.listeners[type] || []).push({f, capture});
    }
    getBoundingClientRect() { return {left: 0, top: 0, right: 400, bottom: 200}; }
    find(cls) {
        if (String(this.className).split(' ').includes(cls)) return this;
        for (const c of this.children) { const r = c.find(cls); if (r) return r; }
        return null;
    }
    buttons() { return this.find('ots-bar').children.map((b) => b.textContent); }
}

function dispatch(target, type, touches) {
    const path = [];
    for (let e = target; e; e = e.parent) path.unshift(e);
    const ev = {
        type, target, touches: touches || [], defaultPrevented: false, stopped: false,
        preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }
    };
    for (const el of path) {   // capture
        for (const l of el.listeners[type] || []) if (l.capture) l.f(ev);
    }
    for (const el of path.reverse()) {   // target and bubble
        if (ev.stopped) break;
        for (const l of el.listeners[type] || []) if (!l.capture || el === target) l.f(ev);
    }
    return ev;
}

function setup(text, opts) {
    global.document = {
        createElement: (t) => new El(t),
        body: new El('body'),
        execCommand: () => true
    };
    const dom = new El('div');
    dom.className = 'monaco-editor';
    const view = dom.appendChild(new El('div'));
    view.className = 'view-lines';
    const editor = makeEditor(text, dom);
    const clip = {text: 'pasted'};
    const env = {
        navigator: {clipboard: {
            writeText: (t) => { clip.text = t; return Promise.resolve(); },
            readText: () => Promise.resolve(clip.text)
        }}
    };
    const remembered = [];
    const touch = TS.attach(editor, Object.assign({env, remember: (t) => remembered.push(t)}, opts || {}));
    return {dom, view, editor, clip, remembered, touch};
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const tick = () => wait(5);

function click(dom, label) {
    const bar = dom.find('ots-bar');
    const b = bar.children.find((c) => c.textContent === label);
    assert.ok(b, 'no button ' + label + ' in ' + JSON.stringify(dom.buttons()));
    dispatch(b, 'click');
}

async function longPress(s, x, y) {
    dispatch(s.view, 'touchstart', [{clientX: x, clientY: y}]);
    await wait(TS.HOLD_MS + 30);
    dispatch(s.view, 'touchend', []);
    // The editor treats the lifted finger as a tap and puts the cursor there.
    const p = s.editor.getTargetAtClientPoint(x, y).position;
    s.editor.setSelection({startLineNumber: p.lineNumber, startColumn: p.column, endLineNumber: p.lineNumber, endColumn: p.column});
    await tick();
}

/* ---- tests ---- */

test('the word under the finger, punctuation runs and spaces', () => {
    const m = makeModel('int main() {\n    return 0;\n}');
    assert.deepStrictEqual(TS.wordSelection(m, {lineNumber: 1, column: 6}),
        {startLineNumber: 1, startColumn: 5, endLineNumber: 1, endColumn: 9});
    // "()" has no word: the run "main()" is not taken since "main" is a word, "() " ends at the space.
    const paren = TS.wordSelection(m, {lineNumber: 1, column: 12});
    assert.strictEqual(m.getValueInRange(paren), '{');
    const space = TS.wordSelection(m, {lineNumber: 2, column: 2});
    assert.strictEqual(space.startColumn, space.endColumn);
});

test('the bar stays inside the editor', () => {
    const bar = {width: 300, height: 40};
    const box = {width: 400, height: 200};
    assert.deepStrictEqual(TS.barPosition({top: 100, left: 50, height: 20}, {top: 100, left: 90, height: 20}, bar, box), {top: 52, left: 50});
    // No room above the first line: under the selection.
    assert.deepStrictEqual(TS.barPosition({top: 0, left: 380, height: 20}, {top: 0, left: 390, height: 20}, bar, box), {top: 48, left: 100});
});

test('holding a finger selects the word and shows the handles and the bar', async () => {
    const s = setup('int main() {\n    return 0;\n}');
    await longPress(s, 50 + 6 * 10, 5);   // over "main"
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), 'main');
    assert.strictEqual(s.dom.find('ots-start').hidden, false);
    assert.strictEqual(s.dom.find('ots-end').hidden, false);
    assert.strictEqual(s.dom.find('ots-bar').hidden, false);
    assert.deepStrictEqual(s.dom.buttons(), ['Копировать', 'Вырезать', 'Вставить', 'Удалить', 'Выделить всё']);
});

test('a moving finger scrolls and selects nothing', async () => {
    const s = setup('int main() {\n    return 0;\n}');
    dispatch(s.view, 'touchstart', [{clientX: 110, clientY: 5}]);
    dispatch(s.view, 'touchmove', [{clientX: 110, clientY: 40}]);
    await wait(TS.HOLD_MS + 30);
    dispatch(s.view, 'touchend', []);
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), '');
    assert.strictEqual(s.dom.find('ots-bar').hidden, true);
});

test('dragging the end handle selects several words and lines', async () => {
    const s = setup('int main() {\n    return 0;\n}');
    await longPress(s, 50, 5);   // "int"
    const end = s.dom.find('ots-end');
    // The handle sits under the end of "int": x = 80, line middle y = 10.
    dispatch(end, 'touchstart', [{clientX: 80, clientY: 30}]);
    dispatch(end, 'touchmove', [{clientX: 50 + 13 * 10, clientY: 20 + 30}]);   // to line 2, after "return 0;"
    dispatch(end, 'touchend', []);
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), 'int main() {\n    return 0;');
    assert.strictEqual(s.dom.find('ots-bar').hidden, false);
});

test('dragging the start handle past the end keeps a selection', async () => {
    const s = setup('alpha beta gamma');
    await longPress(s, 50 + 7 * 10, 5);   // "beta"
    const start = s.dom.find('ots-start');
    dispatch(start, 'touchstart', [{clientX: 110, clientY: 30}]);
    dispatch(start, 'touchmove', [{clientX: 50 + 16 * 10, clientY: 30}]);   // to the end of the line
    dispatch(start, 'touchend', []);
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), ' gamma');
});

test('copy puts the text in the clipboard and remembers it as copied inside the site', async () => {
    const s = setup('print(42)');
    await longPress(s, 60, 5);
    click(s.dom, 'Копировать');
    await tick();
    assert.strictEqual(s.clip.text, 'print');
    assert.deepStrictEqual(s.remembered, ['print']);
    assert.strictEqual(s.editor.model.getValue(), 'print(42)');
});

test('cut and delete remove the selection', async () => {
    const s = setup('one two three');
    await longPress(s, 50 + 5 * 10, 5);
    click(s.dom, 'Вырезать');
    await tick();
    assert.strictEqual(s.clip.text, 'two');
    assert.strictEqual(s.editor.model.getValue(), 'one  three');

    await longPress(s, 50 + 6 * 10, 5);
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), 'three');
    click(s.dom, 'Удалить');
    assert.strictEqual(s.editor.model.getValue(), 'one  ');
    assert.strictEqual(s.dom.find('ots-bar').hidden, true);
});

test('select all, then delete everything', async () => {
    const s = setup('a = 1\nb = 2\nprint(a + b)');
    await longPress(s, 50, 5);
    click(s.dom, 'Выделить всё');
    assert.strictEqual(s.editor.model.getValueInRange(s.editor.getSelection()), 'a = 1\nb = 2\nprint(a + b)');
    assert.strictEqual(s.dom.find('ots-bar').hidden, false);
    click(s.dom, 'Удалить');
    assert.strictEqual(s.editor.model.getValue(), '');
});

test("paste goes through the editor's own paste, so the contest check sees it", async () => {
    const s = setup('x = \n');
    s.clip.text = 'input()';
    await longPress(s, 50, 5);
    click(s.dom, 'Вставить');
    await tick();
    assert.deepStrictEqual(s.editor.pastes, ['input()']);
    assert.strictEqual(s.editor.model.getValue(), 'input() = \n');
});

test('holding a finger on spaces offers paste and select all', async () => {
    const s = setup('    x');
    await longPress(s, 60, 5);
    assert.deepStrictEqual(s.dom.buttons(), ['Вставить', 'Выделить всё']);
    assert.strictEqual(s.dom.find('ots-start').hidden, true);
});

test('a read-only editor only copies and selects', async () => {
    const s = setup('read only text', {readOnly: true});
    await longPress(s, 60, 5);
    assert.deepStrictEqual(s.dom.buttons(), ['Копировать', 'Выделить всё']);
});

test('when the browser refuses the clipboard the bar says how to paste', async () => {
    const s = setup('abc', {env: {navigator: {clipboard: {readText: () => Promise.reject(new Error('denied'))}}}});
    await longPress(s, 50, 5);
    s.editor.focused = 0;
    click(s.dom, 'Вставить');
    await tick();
    assert.strictEqual(s.editor.model.getValue(), 'abc');
    assert.ok(s.editor.focused > 0, 'the editor gets the focus, so the keyboard opens');
    const note = s.dom.find('ots-note');
    assert.ok(note && /буфер/.test(note.textContent), 'no paste hint');
});

test('a tap after the selection clears it and hides the handles', async () => {
    const s = setup('alpha beta');
    await longPress(s, 60, 5);
    assert.ok(!s.dom.find('ots-start').hidden);
    await wait(450);   // later than the lifted finger of the long press
    dispatch(s.view, 'touchstart', [{clientX: 140, clientY: 5}]);
    dispatch(s.view, 'touchend', []);
    s.editor.setSelection({startLineNumber: 1, startColumn: 10, endLineNumber: 1, endColumn: 10});
    assert.strictEqual(s.dom.find('ots-start').hidden, true);
    assert.strictEqual(s.dom.find('ots-bar').hidden, true);
});

test('strings in the site language replace the Russian ones', async () => {
    const s = setup('word', {strings: {tsCopy: 'Copy', tsSelectAll: 'Select all'}});
    await longPress(s, 55, 5);
    assert.deepStrictEqual(s.dom.buttons(), ['Copy', 'Вырезать', 'Вставить', 'Удалить', 'Select all']);
});

test('copy falls back to the old copy command without the clipboard API', async () => {
    global.document = {createElement: (t) => new El(t), body: new El('body'), execCommand: (c) => c === 'copy'};
    await TS.writeClipboard('text', {document: global.document, navigator: {}});
    await assert.rejects(TS.writeClipboard('text', {document: {createElement: (t) => new El(t), body: new El('body'),
        execCommand: () => false}, navigator: {}}));
});

test('phones and tablets count as touch devices, computers with a mouse do not', () => {
    assert.strictEqual(TS.isTouchDevice({matchMedia: (q) => ({matches: q === '(pointer: coarse)'})}), true);
    assert.strictEqual(TS.isTouchDevice({matchMedia: () => ({matches: false}), ontouchstart: null}), false);
    assert.strictEqual(TS.isTouchDevice({ontouchstart: null}), true);
    assert.strictEqual(TS.isTouchDevice({}), false);
});

test('a double tap that selects a word also shows the handles and the bar', async () => {
    const s = setup('alpha beta');
    dispatch(s.view, 'touchstart', [{clientX: 120, clientY: 5}]);
    dispatch(s.view, 'touchend', []);
    // The editor itself selects the word on the second tap.
    s.editor.setSelection({startLineNumber: 1, startColumn: 7, endLineNumber: 1, endColumn: 11});
    assert.strictEqual(s.dom.find('ots-end').hidden, false);
    assert.strictEqual(s.dom.find('ots-bar').hidden, false);
});

test("no menu of the editor or the browser over the bar", async () => {
    const s = setup('alpha beta');
    await longPress(s, 60, 5);
    for (const type of ['contextmenu', '-monaco-gesturecontextmenu']) {
        const ev = dispatch(s.view, type);
        assert.ok(ev.defaultPrevented && ev.stopped, type);
    }
});

test('a selection made with the keyboard or a mouse gets no handles', async () => {
    const s = setup('alpha beta');
    s.editor.setSelection({startLineNumber: 1, startColumn: 1, endLineNumber: 1, endColumn: 6});
    assert.strictEqual(s.dom.find('ots-start').hidden, true);
    assert.strictEqual(s.dom.find('ots-bar').hidden, true);
    const ev = dispatch(s.view, 'contextmenu');
    assert.strictEqual(ev.defaultPrevented, false);
});
