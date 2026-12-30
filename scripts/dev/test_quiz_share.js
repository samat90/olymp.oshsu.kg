/* Tests of «Поделиться» in a group game (resources/quiz/share.js): a phone opens its own share menu with the link,
 * a computer and a phone without that menu get the window with the link and «Копировать», the copy goes to the
 * clipboard (or the old way), the window closes with the cross and a click outside and is made only once.
 *
 *     node scripts/dev/test_quiz_share.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

/* ---- a small DOM: just what the script uses ---- */

class El {
    constructor(doc, tag) {
        this.ownerDocument = doc;
        this.tagName = tag.toUpperCase();
        this.attrs = {};
        this.children = [];
        this.listeners = {};
        this.className = '';
        this.textContent = '';
        this.value = '';
        this.open = false;
        this.selected = false;
    }
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'open') this.open = true; }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    removeAttribute(k) { delete this.attrs[k]; if (k === 'open') this.open = false; }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    descendants() { return this.children.flatMap((c) => [c, ...c.descendants()]); }
    querySelector(sel) {
        const cls = sel.replace(/^\./, '');
        return this.descendants().find((e) => e.className.split(' ').includes(cls)) || null;
    }
    focus() { this.ownerDocument.activeElement = this; }
    select() { this.selected = true; }
    showModal() { this.open = true; this.modal = true; }
    close() { this.open = false; }
    fire(type, target) {
        const ev = {type, target: target || this};
        (this.listeners[type] || []).forEach((fn) => fn(ev));
        return ev;
    }
    click() { return this.fire('click'); }
}

function setup(opts) {
    opts = opts || {};
    const doc = {
        copied: 0,
        createElement(tag) { return new El(doc, tag); },
        execCommand(cmd) { if (cmd === 'copy') doc.copied++; return opts.execWorks !== false; },
    };
    doc.body = new El(doc, 'body');
    const shared = [];
    const written = [];
    const nav = {};
    if (opts.share) {
        nav.share = (data) => {
            shared.push(data);
            return opts.share === 'ok' ? Promise.resolve() : Promise.reject(Object.assign(new Error('x'), {name: opts.share}));
        };
    }
    if (opts.canShare !== undefined) nav.canShare = () => opts.canShare;
    if (opts.clipboard) nav.clipboard = {writeText(t) { written.push(t); return Promise.resolve(); }};
    globalThis.document = doc;
    Object.defineProperty(globalThis, 'navigator', {value: nav, configurable: true, writable: true});
    globalThis.isSecureContext = true;
    globalThis.matchMedia = (q) => ({matches: q === '(pointer: coarse)' && !!opts.phone});
    globalThis.QZ_L = opts.L;
    delete require.cache[require.resolve(MODULE)];
    const api = require(MODULE);
    return {api, doc, shared, written, dialogs: () => doc.body.children.filter((c) => c.tagName === 'DIALOG')};
}

const MODULE = path.join(__dirname, '..', '..', 'resources', 'quiz', 'share.js');
const DATA = {title: 'Столицы', text: 'Викторина «Столицы» · PIN 123456', url: 'https://olymp.oshsu.kg/quiz/join/?pin=123456'};
const tick = () => new Promise((r) => setTimeout(r, 0));

test('a phone opens its own share menu with the link, no window', async () => {
    const t = setup({phone: true, share: 'ok'});
    assert.strictEqual(await t.api.share(DATA), 'shared');
    assert.deepStrictEqual(t.shared, [DATA]);
    assert.strictEqual(t.dialogs().length, 0);
});

test('closing the phone menu does nothing more', async () => {
    const t = setup({phone: true, share: 'AbortError'});
    assert.strictEqual(await t.api.share(DATA), 'cancelled');
    assert.strictEqual(t.dialogs().length, 0);
});

test('a phone menu that fails gives the window with the link', async () => {
    const t = setup({phone: true, share: 'NotAllowedError'});
    assert.strictEqual(await t.api.share(DATA), 'dialog');
    const box = t.dialogs()[0];
    assert.ok(box.open && box.modal);
    assert.strictEqual(box.querySelector('.qz-share-link').value, DATA.url);
});

test('a computer gets the window even when its browser has a share menu', async () => {
    const t = setup({phone: false, share: 'ok'});
    assert.strictEqual(await t.api.share(DATA), 'dialog');
    assert.deepStrictEqual(t.shared, []);
    const box = t.dialogs()[0];
    assert.ok(box.open);
    const input = box.querySelector('.qz-share-link');
    assert.strictEqual(input.value, DATA.url);
    assert.strictEqual(input.getAttribute('readonly'), 'readonly');
    assert.ok(input.selected);
    assert.strictEqual(box.querySelector('.qz-share-copy').textContent, 'Копировать');
});

test('a phone without the menu, or one that cannot share this, gets the window', async () => {
    assert.strictEqual(await setup({phone: true}).api.share(DATA), 'dialog');
    const t = setup({phone: true, share: 'ok', canShare: false});
    assert.strictEqual(await t.api.share(DATA), 'dialog');
    assert.deepStrictEqual(t.shared, []);
});

test('«Копировать» puts the link on the clipboard and says so for a moment', async () => {
    const t = setup({clipboard: true});
    await t.api.share(DATA);
    const button = t.dialogs()[0].querySelector('.qz-share-copy');
    button.click();
    await tick();
    assert.deepStrictEqual(t.written, [DATA.url]);
    assert.strictEqual(button.textContent, 'Скопировано');
    await new Promise((r) => setTimeout(r, 1600));
    assert.strictEqual(button.textContent, 'Копировать');
});

test('without the clipboard the link is copied the old way', async () => {
    const t = setup({});
    await t.api.share(DATA);
    const button = t.dialogs()[0].querySelector('.qz-share-copy');
    button.click();
    assert.strictEqual(t.doc.copied, 1);
    assert.strictEqual(button.textContent, 'Скопировано');
    clearTimeout(button.qzTimer);
});

test('the cross and a click outside close the window; it is made once and shows the new link', async () => {
    const t = setup({});
    await t.api.share(DATA);
    const box = t.dialogs()[0];
    box.querySelector('.qz-share-x').click();
    assert.strictEqual(box.open, false);
    await t.api.share(Object.assign({}, DATA, {url: 'https://olymp.oshsu.kg/quiz/join/?pin=654321'}));
    assert.strictEqual(t.dialogs().length, 1);
    assert.ok(box.open);
    assert.strictEqual(box.querySelector('.qz-share-link').value, 'https://olymp.oshsu.kg/quiz/join/?pin=654321');
    box.querySelector('.qz-share-in').fire('click', box.querySelector('.qz-share-row'));
    box.fire('click', box.querySelector('.qz-share-link'));
    assert.ok(box.open, 'a click inside keeps it open');
    box.fire('click');
    assert.strictEqual(box.open, false);
});

test('the window speaks the page language', async () => {
    const ky = {'Поделиться': 'Бөлүшүү', 'Копировать': 'Көчүрүү', 'Закрыть': 'Жабуу', 'Ссылка': 'Шилтеме'};
    const t = setup({L: (s) => ky[s] || s});
    await t.api.share(DATA);
    const box = t.dialogs()[0];
    assert.strictEqual(box.getAttribute('aria-label'), 'Бөлүшүү');
    assert.strictEqual(box.querySelector('.qz-share-copy').textContent, 'Көчүрүү');
    assert.strictEqual(box.querySelector('.qz-share-x').getAttribute('aria-label'), 'Жабуу');
    assert.strictEqual(box.querySelector('.qz-share-link').getAttribute('aria-label'), 'Шилтеме');
});
