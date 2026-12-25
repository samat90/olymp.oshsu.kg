/* Tests of the form builder (resources/exam/builder.js) in jsdom with a fake layout and a fake server: a card is
 * dragged by its handle and the new order is saved, a tap on the handle does nothing, Escape puts the card back,
 * the page scrolls near the edge of the window, the tools stand level with the chosen card, and in a list of
 * choices Enter adds one, Backspace takes an empty one away and pasted lines become choices.
 *
 *     NODE_PATH=/path/to/node_modules node scripts/dev/test_form_builder.js
 *
 * jsdom is needed; without it the tests are skipped.
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');

let JSDOM = null;
try {
    ({JSDOM} = require(require.resolve('jsdom', {paths: [process.cwd()].concat((process.env.NODE_PATH || '').split(path.delimiter).filter(Boolean))})));
} catch (e) {
    JSDOM = null;
}

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'exam', 'builder.js'), 'utf8');
const wait = (ms) => new Promise((res) => setTimeout(res, ms));

const PAGE = `<!DOCTYPE html><html><body>
<div class="fb" id="fb"><div class="fb-main"><div class="fb-head"><span id="fb-count"></span><span id="fb-status"></span></div>
<section id="fb-import" hidden><button id="fb-import-file"></button><div id="fb-import-result"></div></section><div id="fb-list"></div></div>
<aside class="fb-tools"><button type="button" data-fb-add="single"></button><button type="button" data-fb-add="section"></button>
<button type="button" data-fb="import"></button></aside><input type="file" id="fb-file" hidden></div></body></html>`;

function question(id, text, type) {
    const options = type === 'section' ? [] : ['a', 'b', 'c'].map((t, i) => ({id: id * 10 + i, text: t, is_correct: false, image: ''}));
    return {id, type: type || 'single', text, data: type === 'section' ? {title: text} : {}, options, code: '', code_language: '', image: '',
        video: '', points: 1, required: false, rubric: {}, topic: '', difficulty: '', explanation: '', time_limit: 20, weight: 1, problems: []};
}

/* The builder over a fake server and a fake layout: cards are 100px tall and 12px apart, the list starts 200px
   down the page, the window is 1000px tall, the column of tools 260px. */
async function build() {
    const dom = new JSDOM(PAGE, {url: 'http://127.0.0.1/forms/x/questions/', runScripts: 'outside-only', pretendToBeVisual: true});
    const w = dom.window;
    const doc = w.document;
    const server = {order: [1, 2, 3, 4, 5], saved: {}, reorders: 0, next: 6};
    const questions = [question(1, 'Q0'), question(2, 'Q1'), question(3, 'Q2'), question(4, 'Q3'), question(5, 'Sec', 'section')];
    w.FORM_BUILDER = {
        bank: false, difficulties: [], languages: [], maxQuestions: 200, graded: false, topics: [], csrf: 't', questions,
        types: [{code: 'single', icon: 'fa-dot-circle-o', main: true, name: 'Single', scored: true},
            {code: 'open', icon: 'fa-align-left', main: true, name: 'Paragraph', scored: false},
            {code: 'date', icon: 'fa-calendar', main: false, name: 'Date', scored: false},
            {code: 'section', icon: 'fa-bars', main: false, name: 'Section', scored: false}],
        urls: {api: '/api/', meta: '/meta/', preview: '/preview/'}
    };
    const reply = (data) => Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(data)});
    w.fetch = (url, init) => {
        const body = init && init.body && typeof init.body === 'string' ? JSON.parse(init.body) : null;
        if (url === '/api/reorder/') { server.order = body.ids; server.reorders++; return reply({}); }
        if (url === '/api/question/') {
            const q = question(server.next++, '');
            server.order.splice(server.order.indexOf(body.after) + 1, 0, q.id);
            return reply({question: q, order: server.order.slice()});
        }
        const m = url.match(/^\/api\/question\/(\d+)\/$/);
        if (m) {
            server.saved[m[1]] = body;
            const options = body.options.map((o, i) => ({id: o.id || 1000 + i, text: o.text, is_correct: o.is_correct, image: ''}));
            return reply({question: Object.assign({}, body, {id: Number(m[1]), options, problems: []})});
        }
        return reply({});
    };
    const view = {scrollY: 0, phone: false};
    w.innerHeight = 1000;
    Object.defineProperty(w, 'pageYOffset', {get: () => view.scrollY, configurable: true});
    w.scrollBy = (x, y) => { if (typeof x === 'object') y = x.top; view.scrollY = Math.max(0, Math.min(view.scrollY + y, 3000)); };
    w.HTMLElement.prototype.scrollIntoView = function () {};
    w.matchMedia = () => ({get matches() { return view.phone; }, addEventListener() {}});
    const inList = (n) => n.parentNode && n.parentNode.id === 'fb-list' && !n.classList.contains('fb-lifted');
    function layout(n) {
        let y = 200;
        for (const c of doc.getElementById('fb-list').children) {
            if (c.classList.contains('fb-lifted')) continue;
            const h = c.classList.contains('fb-placeholder') ? parseFloat(c.style.height) : 100;
            if (c === n) return {top: y, h};
            y += h + 12;
        }
        return {top: 0, h: 0};
    }
    Object.defineProperty(w.HTMLElement.prototype, 'offsetTop', {get() { return inList(this) ? layout(this).top : 0; }});
    Object.defineProperty(w.HTMLElement.prototype, 'offsetHeight', {get() {
        if (inList(this)) return layout(this).h;
        return this.classList.contains('fb-tools') ? 260 : 0;
    }});
    w.HTMLElement.prototype.getBoundingClientRect = function () {
        let top = 0, height = 0;
        if (inList(this)) { const l = layout(this); top = l.top - view.scrollY; height = l.h; }
        else if (this.classList.contains('fb-lifted')) { top = parseFloat(this.style.top); height = parseFloat(this.style.height); }
        else if (this.id === 'fb') { top = 60 - view.scrollY; height = 2000; }
        return {top, bottom: top + height, height, left: 100, right: 700, width: 600, x: 100, y: top};
    };
    w.eval(SOURCE);
    if (doc.readyState === 'loading') await new Promise((res) => doc.addEventListener('DOMContentLoaded', res));
    await wait(5);
    const $ = (s) => doc.querySelector(s);
    const $$ = (s) => Array.from(doc.querySelectorAll(s));
    const cards = () => $$('#fb-list .fb-card');
    function pointer(target, type, y) {
        const e = new w.MouseEvent(type, {bubbles: true, cancelable: true, clientX: 400, clientY: y, button: 0});
        Object.defineProperty(e, 'pointerId', {value: 1});
        target.dispatchEvent(e);
    }
    async function drag(index, ys) {
        const handle = cards()[index].querySelector('.fb-handle');
        pointer(handle, 'pointerdown', cards()[index].getBoundingClientRect().top + 5);
        for (const y of ys) { pointer(handle, 'pointermove', y); await wait(5); }
        return handle;
    }
    const key = (target, name) => target.dispatchEvent(new w.KeyboardEvent('keydown', {key: name, bubbles: true, cancelable: true}));
    return {w, doc, $, $$, cards, pointer, drag, key, server, view};
}

const skip = JSDOM ? false : 'jsdom is not installed';

test('a card is dragged by its handle, the others make room and the order is saved', {skip}, async () => {
    const b = await build();
    const handle = await b.drag(0, [215, 260, 330, 450]);
    assert.strictEqual(b.$$('.fb-lifted').length, 1);
    assert.ok(b.doc.body.classList.contains('fb-dragging'));
    assert.strictEqual(b.$('.fb-placeholder').style.height, '100px');
    const seen = Array.from(b.$('#fb-list').children).filter((n) => !n.classList.contains('fb-lifted'))
        .map((n) => n.classList.contains('fb-placeholder') ? '_' : n.getAttribute('data-id'));
    assert.deepStrictEqual(seen, ['2', '3', '_', '4', '5']);
    b.pointer(handle, 'pointerup', 450);
    await wait(20);
    assert.strictEqual(b.$$('.fb-lifted, .fb-placeholder').length, 0);
    assert.ok(!b.doc.body.classList.contains('fb-dragging'));
    assert.deepStrictEqual(b.server.order, [2, 3, 1, 4, 5]);
    assert.deepStrictEqual(b.cards().map((c) => c.getAttribute('data-id')), ['2', '3', '1', '4', '5']);
});

test('a section is dragged too', {skip}, async () => {
    const b = await build();
    const handle = await b.drag(4, [640, 400, 205, 150]);
    b.pointer(handle, 'pointerup', 150);
    await wait(20);
    assert.deepStrictEqual(b.server.order, [5, 1, 2, 3, 4]);
});

test('a tap on the handle neither opens the card nor moves it', {skip}, async () => {
    const b = await build();
    const handle = b.cards()[1].querySelector('.fb-handle');
    b.pointer(handle, 'pointerdown', 320);
    b.pointer(handle, 'pointermove', 322);
    b.pointer(handle, 'pointerup', 322);
    handle.click();
    await wait(20);
    assert.strictEqual(b.$$('.fb-active, .fb-lifted, .fb-placeholder').length, 0);
    assert.strictEqual(b.server.reorders, 0);
});

test('Escape puts the card back', {skip}, async () => {
    const b = await build();
    const handle = await b.drag(4, [640, 400, 210]);
    b.key(b.doc, 'Escape');
    b.pointer(handle, 'pointerup', 210);
    await wait(20);
    assert.strictEqual(b.$$('.fb-lifted, .fb-placeholder').length, 0);
    assert.strictEqual(b.server.reorders, 0);
    assert.deepStrictEqual(b.cards().map((c) => c.getAttribute('data-id')), ['1', '2', '3', '4', '5']);
});

test('near the bottom of the window the page scrolls by itself', {skip}, async () => {
    const b = await build();
    await b.drag(1, [330, 800, 990]);
    await wait(150);
    assert.ok(b.view.scrollY > 0);
    b.key(b.doc, 'Escape');
});

test('the tools stand level with the chosen card and stay in the window', {skip}, async () => {
    const b = await build();
    const tools = b.$('.fb-tools');
    await wait(40);
    assert.strictEqual(tools.style.transform, '');
    b.cards()[3].click();
    await wait(40);
    // the card is 200 + 3 * 112 = 536px down, the builder 60px
    assert.strictEqual(tools.style.transform, 'translateY(476px)');
    b.view.scrollY = 900;
    b.w.dispatchEvent(new b.w.Event('scroll'));
    await wait(40);
    assert.strictEqual(tools.style.transform, 'translateY(852px)');
    assert.ok(tools.classList.contains('fb-tools-now'));
    b.view.phone = true;
    b.w.dispatchEvent(new b.w.Event('resize'));
    await wait(40);
    assert.strictEqual(tools.style.transform, '');
});

test('a new question comes after the chosen one with its title focused', {skip}, async () => {
    const b = await build();
    b.cards()[1].click();
    b.$('[data-fb-add="single"]').click();
    await wait(40);
    assert.deepStrictEqual(b.server.order, [1, 2, 6, 3, 4, 5]);
    assert.strictEqual(b.doc.activeElement, b.$('.fb-active .fb-q-text'));
    assert.strictEqual(b.$('.fb-active').getAttribute('data-id'), '6');
});

test('Enter adds a choice below, Backspace takes an empty one away, pasted lines become choices', {skip}, async () => {
    const b = await build();
    b.cards()[0].click();
    await wait(10);
    const inputs = () => b.$$('.fb-active .fb-option input[type=text]');
    b.key(inputs()[0], 'Enter');
    assert.deepStrictEqual(inputs().map((i) => i.value), ['a', '', 'b', 'c']);
    assert.strictEqual(b.doc.activeElement, inputs()[1]);
    b.key(inputs()[1], 'Backspace');
    assert.deepStrictEqual(inputs().map((i) => i.value), ['a', 'b', 'c']);
    assert.strictEqual(b.doc.activeElement, inputs()[0]);
    // a choice with text is not taken away, and two choices are the least
    b.key(inputs()[1], 'Backspace');
    assert.strictEqual(inputs().length, 3);
    inputs()[2].value = '';
    inputs()[2].dispatchEvent(new b.w.Event('input', {bubbles: true}));
    b.key(inputs()[2], 'Backspace');
    inputs()[1].value = '';
    inputs()[1].dispatchEvent(new b.w.Event('input', {bubbles: true}));
    b.key(inputs()[1], 'Backspace');
    assert.deepStrictEqual(inputs().map((i) => i.value), ['a', '']);
    const paste = new b.w.Event('paste', {bubbles: true, cancelable: true});
    paste.clipboardData = {getData: () => 'Ош\nБишкек\r\n\n  Нарын  \n'};
    inputs()[1].dispatchEvent(paste);
    assert.deepStrictEqual(inputs().map((i) => i.value), ['a', 'Ош', 'Бишкек', 'Нарын']);
    assert.strictEqual(b.doc.activeElement, inputs()[3]);
    await wait(1000);
    assert.deepStrictEqual(b.server.saved['1'].options.map((o) => o.text), ['a', 'Ош', 'Бишкек', 'Нарын']);
});

test('pasted lines stop at the most choices a question takes', {skip}, async () => {
    const b = await build();
    b.cards()[0].click();
    await wait(10);
    const paste = new b.w.Event('paste', {bubbles: true, cancelable: true});
    paste.clipboardData = {getData: () => Array.from({length: 40}, (_, i) => 'v' + i).join('\n')};
    b.$$('.fb-active .fb-option input[type=text]')[2].dispatchEvent(paste);
    const values = b.$$('.fb-active .fb-option input[type=text]').map((i) => i.value);
    assert.strictEqual(values.length, 30);
    assert.deepStrictEqual(values.slice(0, 4), ['a', 'b', 'cv0', 'v1']);
});

test('the type of a question is picked from a list with an icon at each type', {skip}, async () => {
    const b = await build();
    b.cards()[0].click();
    await wait(10);
    const btn = b.$$('.fb-active .fb-type-btn')[0];
    assert.ok(btn.querySelector('.fa-dot-circle-o'));
    assert.strictEqual(btn.getAttribute('aria-expanded'), 'false');
    btn.click();
    assert.strictEqual(btn.getAttribute('aria-expanded'), 'true');
    const items = b.$$('.fb-active .fb-type-option');
    // a form without points lists the main types; the kinds of a test come with points and correct answers
    assert.deepStrictEqual(items.map((li) => li.getAttribute('data-type')), ['single', 'open']);
    assert.ok(items.every((li) => li.querySelector('i.fa')));
    assert.strictEqual(b.doc.activeElement, items[0]);
    // arrows move, Escape closes and gives the focus back
    b.key(items[0], 'ArrowDown');
    assert.strictEqual(b.doc.activeElement, items[1]);
    b.key(items[1], 'Escape');
    assert.strictEqual(b.$$('.fb-type-menu').length, 0);
    // a press on a type changes the question and the button shows it
    b.$$('.fb-active .fb-type-btn')[0].click();
    b.$$('.fb-active .fb-type-option[data-type="open"]')[0].click();
    await wait(10);
    assert.strictEqual(b.$$('.fb-type-menu').length, 0);
    const shown = b.$$('.fb-active .fb-type-btn')[0];
    assert.ok(shown.querySelector('.fa-align-left'));
    assert.strictEqual(shown.querySelector('.fb-type-name').textContent, 'Paragraph');
    await wait(1000);
    assert.strictEqual(b.server.saved['1'].type, 'open');
});
