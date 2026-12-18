/* Tests of how code got into the solve page's editor (resources/editor/typing.js).
 *
 *     node scripts/dev/test_typing.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const T = require(path.join(__dirname, '..', '..', 'resources', 'editor', 'typing.js'));

function memory() {
    const data = {};
    return {
        data,
        getItem: (k) => (k in data ? data[k] : null),
        setItem: (k, v) => { data[k] = String(v); },
    };
}

function make(storage, clock) {
    return T.create((lang) => 'typing:' + lang, {storage, now: () => clock.t});
}

function insert(text) {
    return {changes: [{text}]};
}

test('keys and short completions count as typed, spaces do not', () => {
    const clock = {t: 1000};
    const t = make(memory(), clock);
    t.start(1, '', false);
    t.edit(1, insert('p'), 'p');
    t.edit(1, insert('rint'), 'print');
    t.edit(1, insert('\n    '), 'print\n    ');
    clock.t = 61000;
    assert.deepStrictEqual(t.signals(1), {typed: 5, pasted: 0, base: 0, spent: 60000});
});

test('a big insertion is neither typing nor a paste', () => {
    const t = make(memory(), {t: 1});
    t.start(1, '', false);
    t.edit(1, insert('x'.repeat(T.TYPED_MAX + 1)), 'x');
    assert.strictEqual(t.signals(1).typed, 0);
    assert.strictEqual(t.signals(1).pasted, 0);
});

test('pastes from outside are counted', () => {
    const t = make(memory(), {t: 1});
    t.start(1, '', false);
    t.paste(1, 'a = 1\nb = 2\n');
    assert.strictEqual(t.signals(1).pasted, 6);
});

test('the code the editor starts with is the base; a flush changes nothing', () => {
    const t = make(memory(), {t: 1});
    t.start(1, 'print(1)', true);
    t.edit(1, {isFlush: true, changes: [{text: 'print(2)'}]}, 'print(2)');
    assert.deepStrictEqual(t.signals(1), {typed: 0, pasted: 0, base: 8});
});

test('clearing the editor starts over', () => {
    const t = make(memory(), {t: 1});
    t.start(1, 'print(1)', false);
    t.paste(1, 'print(1)');
    t.edit(1, {changes: [{text: ''}]}, '   ');
    assert.deepStrictEqual(t.signals(1), {typed: 0, pasted: 0, base: 0});
});

test('the counters outlive a reload, but not an earlier solution opened again', () => {
    const storage = memory();
    const clock = {t: 1};
    const first = make(storage, clock);
    first.start(1, '', false);
    first.edit(1, insert('abc'), 'abc');
    const again = make(storage, clock);
    again.start(1, 'abc', false);
    assert.strictEqual(again.signals(1).typed, 3);
    const opened = make(storage, clock);
    opened.start(1, 'abcdef', true);
    assert.deepStrictEqual(opened.signals(1), {typed: 0, pasted: 0, base: 6});
});

test('switching the language keeps the counters with the code', () => {
    const t = make(memory(), {t: 1});
    t.start(1, '', false);
    t.edit(1, insert('int'), 'int');
    t.carry(1, 2);
    assert.strictEqual(t.signals(2).typed, 3);
});

test('a broken store is not an error', () => {
    const storage = {getItem: () => '{bad', setItem: () => { throw new Error('full'); }};
    const t = make(storage, {t: 1});
    t.start(1, 'ab', false);
    t.edit(1, insert('c'), 'abc');
    assert.strictEqual(t.signals(1).typed, 1);
});
