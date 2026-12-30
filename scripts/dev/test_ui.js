/* Tests of the site-wide confirmation window and notices (resources/ui.js): a form with data-confirm
 * is sent only after "Yes", with the pressed button; "No", Esc and a click outside cancel; data-confirm-if
 * asks only when it matches; a checkbox with data-confirm-check is ticked only after "Yes"; OlympUI.ask gives a
 * field in the same window in place of prompt(); alert() and
 * Django messages show as notices.
 *
 *     node scripts/dev/test_ui.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'ui.js'), 'utf8');

class Ev {
    constructor(type, opts) {
        this.type = type;
        this.bubbles = !!(opts && opts.bubbles);
        this.defaultPrevented = false;
        this.stopped = false;
        Object.assign(this, opts || {});
    }
    preventDefault() { this.defaultPrevented = true; }
    stopPropagation() { this.stopped = true; }
    stopImmediatePropagation() { this.stopped = true; }
}

class El {
    constructor(doc, tag) {
        this.ownerDocument = doc;
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.childNodes = [];
        this.parentNode = null;
        this.className = '';
        this.textContent = '';
        this.listeners = {};
        this.classList = {
            items: new Set(),
            add: (c) => this.classList.items.add(c),
            remove: (c) => this.classList.items.delete(c),
            contains: (c) => this.classList.items.has(c),
        };
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    hasAttribute(k) { return k in this.attrs; }
    appendChild(c) { c.parentNode = this; this.childNodes.push(c); return c; }
    remove() {
        if (this.parentNode) this.parentNode.childNodes = this.parentNode.childNodes.filter((x) => x !== this);
        this.parentNode = null;
    }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    focus() { this.ownerDocument.activeElement = this; }
    all() { return this.childNodes.reduce((acc, c) => acc.concat([c], c.all()), []); }
    find(test) { return this.all().find(test) || null; }
    matches(sel) {
        if (sel === ':modal') return true;
        const m = /^(\w+)?(?:\[(\w[\w-]*)\])?$/.exec(sel);
        return !!m && (!m[1] || this.tagName === m[1].toUpperCase()) && (!m[2] || this.hasAttribute(m[2]));
    }
    closest(sel) {
        for (let el = this; el; el = el.parentNode) if (el.matches && el.matches(sel)) return el;
        return null;
    }
    querySelector(sel) {
        if (sel.startsWith('.')) return this.find((x) => x.className.split(' ').includes(sel.slice(1)));
        if (sel === 'input:checked') return this.find((x) => x.tagName === 'INPUT' && x.checked);
        return null;
    }
    click() { this.ownerDocument.dispatch(this, new Ev('click', {bubbles: true})); }
    dispatchEvent(e) { this.ownerDocument.dispatch(this, e); }
}

function setup(extra) {
    const doc = {
        readyState: 'complete',
        listeners: {},
        activeElement: null,
        createElement(tag) { return new El(doc, tag); },
        addEventListener(type, fn) { (doc.listeners[type] = doc.listeners[type] || []).push(fn); },
        removeEventListener(type, fn) { doc.listeners[type] = (doc.listeners[type] || []).filter((f) => f !== fn); },
        querySelectorAll(sel) { return sel === 'dialog[open]' ? doc.body.all().filter((x) => x.tagName === 'DIALOG') : []; },
        querySelector(sel) { return doc.body.querySelector(sel); },
        contains(el) { return el === doc.body || doc.body.all().includes(el); },
        // Capture on the document first, then the element's own listeners.
        dispatch(target, e) {
            e.target = target;
            for (const fn of (doc.listeners[e.type] || []).slice()) {
                fn(e);
                if (e.stopped) return;
            }
            for (let el = target; el; el = e.bubbles ? el.parentNode : null) {
                for (const fn of (el.listeners[e.type] || []).slice()) fn(e);
            }
        },
    };
    doc.body = new El(doc, 'body');
    doc.documentElement = new El(doc, 'html');
    const win = Object.assign({
        OLYMP_UI: {yes: 'Да', no: 'Нет', close: 'Закрыть', messages: []},
        alert: () => { throw new Error('native alert'); },
    }, extra || {});
    win.document = doc;
    vm.runInNewContext(SOURCE, {window: win, Promise, Event: Ev, Math, setTimeout: () => 0, clearTimeout: () => {}});
    return {win, doc};
}

function modal(doc) { return doc.body.querySelector('.ui-backdrop'); }
function button(doc, cls) { return modal(doc).find((x) => x.className.split(' ').includes(cls)); }
const tick = () => new Promise((resolve) => setImmediate(resolve));

function form(doc, attrs) {
    const f = new El(doc, 'form');
    Object.assign(f.attrs, attrs || {});
    f.sent = [];
    f.requestSubmit = (submitter) => {
        const e = new Ev('submit', {bubbles: true, submitter: submitter || null});
        doc.dispatch(f, e);
        if (!e.defaultPrevented) f.sent.push(submitter || null);
    };
    doc.body.appendChild(f);
    return f;
}

test('confirm: yes, no, Esc and the backdrop', async () => {
    const {win, doc} = setup();
    let answer = win.OlympUI.confirm('Удалить?');
    assert.strictEqual(button(doc, 'ui-no').textContent, 'Нет');
    assert.strictEqual(doc.activeElement, button(doc, 'ui-no'), '"No" has the focus');
    assert.ok(button(doc, 'ui-yes').className.includes('ui-danger'));
    button(doc, 'ui-yes').click();
    assert.strictEqual(await answer, true);
    assert.strictEqual(modal(doc), null);

    answer = win.OlympUI.confirm('Удалить?');
    button(doc, 'ui-no').click();
    assert.strictEqual(await answer, false);

    answer = win.OlympUI.confirm('Удалить?', {danger: false, yes: 'Отправить'});
    assert.ok(!button(doc, 'ui-yes').className.includes('ui-danger'));
    assert.strictEqual(button(doc, 'ui-yes').textContent, 'Отправить');
    doc.dispatch(doc.body, new Ev('keydown', {key: 'Escape'}));
    assert.strictEqual(await answer, false);

    answer = win.OlympUI.confirm('Удалить?');
    const backdrop = modal(doc);
    backdrop.listeners.mousedown[0]({target: backdrop});
    assert.strictEqual(await answer, false);
});

test('a form with data-confirm is sent only after "Yes", with the pressed button', async () => {
    const {doc} = setup();
    const f = form(doc, {'data-confirm': 'Удалить файл?'});
    const pressed = new El(doc, 'button');
    pressed.form = f;
    pressed.name = 'action';
    pressed.value = 'delete';

    f.requestSubmit(pressed);
    assert.deepStrictEqual(f.sent, []);
    assert.strictEqual(modal(doc).find((x) => x.className === 'ui-modal-text').textContent, 'Удалить файл?');
    button(doc, 'ui-no').click();
    await tick();
    assert.deepStrictEqual(f.sent, [], '"No" sends nothing');

    f.requestSubmit(pressed);
    button(doc, 'ui-yes').click();
    await tick();
    assert.deepStrictEqual(f.sent, [pressed]);
});

test('data-confirm on the button asks only for that button; data-no-confirm skips the form question', async () => {
    const {doc} = setup();
    const f = form(doc);
    const save = new El(doc, 'button');
    save.form = f;
    const remove = new El(doc, 'button');
    remove.form = f;
    remove.attrs['data-confirm'] = 'Убрать?';
    f.requestSubmit(save);
    assert.deepStrictEqual(f.sent, [save]);
    f.requestSubmit(remove);
    assert.ok(modal(doc));
    button(doc, 'ui-yes').click();
    await tick();
    assert.deepStrictEqual(f.sent, [save, remove]);

    const g = form(doc, {'data-confirm': 'Удалить?'});
    const plain = new El(doc, 'button');
    plain.form = g;
    plain.attrs['data-no-confirm'] = '';
    g.requestSubmit(plain);
    assert.deepStrictEqual(g.sent, [plain]);
});

test('data-confirm-if asks only when the form has a match', async () => {
    const {doc} = setup();
    const f = form(doc, {'data-confirm': 'Удалить отмеченные?', 'data-confirm-if': 'input:checked'});
    const box = new El(doc, 'input');
    f.appendChild(box);
    f.requestSubmit();
    assert.strictEqual(f.sent.length, 1, 'nothing ticked: sent at once');
    box.checked = true;
    f.requestSubmit();
    assert.ok(modal(doc));
    assert.strictEqual(f.sent.length, 1);
    button(doc, 'ui-yes').click();
    await tick();
    assert.strictEqual(f.sent.length, 2);
});

test('a link with data-confirm opens only after "Yes"', async () => {
    const {doc} = setup();
    const link = new El(doc, 'a');
    link.attrs['data-confirm'] = 'Выйти?';
    let opened = 0;
    link.addEventListener('click', (e) => { if (!e.defaultPrevented) opened++; });
    doc.body.appendChild(link);
    link.click();
    assert.strictEqual(opened, 0);
    button(doc, 'ui-yes').click();
    await tick();
    assert.strictEqual(opened, 1);
});

test('a checkbox with data-confirm-check stays unticked after "No"', async () => {
    const {doc} = setup();
    const box = new El(doc, 'input');
    box.type = 'checkbox';
    box.attrs['data-confirm-check'] = 'Удалить карточку при сохранении?';
    doc.body.appendChild(box);
    let changes = 0;
    box.addEventListener('change', () => changes++);
    box.checked = true;
    box.dispatchEvent(new Ev('change', {bubbles: true}));
    assert.strictEqual(box.checked, false);
    button(doc, 'ui-no').click();
    await tick();
    assert.strictEqual(box.checked, false);
    assert.strictEqual(changes, 0);

    box.checked = true;
    box.dispatchEvent(new Ev('change', {bubbles: true}));
    button(doc, 'ui-yes').click();
    await tick();
    assert.strictEqual(box.checked, true);
    assert.strictEqual(changes, 1, 'the page hears the change once, after "Yes"');
    assert.strictEqual(modal(doc), null, 'not asked a second time');
});

test('notices: Django messages, alert() and the close button', () => {
    const {win, doc} = setup({OLYMP_UI: {yes: 'Да', no: 'Нет', close: 'Закрыть',
        messages: [['Изменения сохранены', 'success'], ['Ошибка', 'error']]}});
    const host = doc.body.querySelector('.ui-toasts');
    assert.ok(host);
    assert.deepStrictEqual(host.childNodes.map((t) => [t.className, t.childNodes[1].textContent]), [
        ['ui-toast ui-toast-success', 'Изменения сохранены'],
        ['ui-toast ui-toast-error', 'Ошибка'],
    ]);
    win.alert('Не удалось сохранить');
    assert.strictEqual(host.childNodes.length, 3);
    assert.strictEqual(host.childNodes[2].className, 'ui-toast ui-toast-error');
    const close = host.childNodes[2].childNodes[2];
    assert.strictEqual(close.getAttribute('aria-label'), 'Закрыть');
    close.click();
    assert.ok(host.childNodes[2].classList.contains('ui-toast-out'));
});

test('inside an open modal dialog the window goes into the dialog', async () => {
    const {win, doc} = setup();
    const dialog = new El(doc, 'dialog');
    doc.body.appendChild(dialog);
    const answer = win.OlympUI.confirm('Удалить?');
    assert.ok(dialog.querySelector('.ui-backdrop'));
    button(doc, 'ui-no').click();
    assert.strictEqual(await answer, false);
});

test('ask: a field in the site\'s window; Enter gives the text, Cancel and Esc give null', async () => {
    const {win, doc} = setup({OLYMP_UI: {yes: 'Да', no: 'Нет', close: 'Закрыть', ok: 'Готово', cancel: 'Отмена',
                                         messages: []}});
    let answer = win.OlympUI.ask('Имя компьютера', {value: 'ПК-01', max: 64});
    const field = modal(doc).find((x) => x.className === 'ui-field');
    assert.strictEqual(field.tagName, 'INPUT');
    assert.strictEqual(field.value, 'ПК-01');
    assert.strictEqual(field.maxLength, 64);
    assert.strictEqual(doc.activeElement, field, 'the field has the focus');
    assert.strictEqual(button(doc, 'ui-no').textContent, 'Отмена');
    assert.strictEqual(button(doc, 'ui-yes').textContent, 'Готово');
    field.value = 'ПК учителя';
    const box = modal(doc).find((x) => x.tagName === 'FORM');
    doc.dispatch(box, new Ev('submit', {bubbles: true}));
    assert.strictEqual(await answer, 'ПК учителя');
    assert.strictEqual(modal(doc), null);

    answer = win.OlympUI.ask('', {placeholder: 'Текст', multiline: true});
    assert.strictEqual(modal(doc).find((x) => x.className === 'ui-field').tagName, 'TEXTAREA');
    button(doc, 'ui-no').click();
    assert.strictEqual(await answer, null);

    answer = win.OlympUI.ask('Текст');
    doc.dispatch(doc.body, new Ev('keydown', {key: 'Escape'}));
    assert.strictEqual(await answer, null);

    // Read only (a link to copy): one button, and it gives nothing back.
    answer = win.OlympUI.ask('Ссылка скопирована', {value: 'https://x/1/', readonly: true});
    assert.strictEqual(modal(doc).find((x) => x.className === 'ui-field').readOnly, true);
    assert.strictEqual(button(doc, 'ui-no'), null);
    doc.dispatch(modal(doc).find((x) => x.tagName === 'FORM'), new Ev('submit', {bubbles: true}));
    assert.strictEqual(await answer, null);
});
