/* Name fields (resources/name-case.js): capital first letters while typing, same rule as the server.
 *
 *     node scripts/dev/test_name_case.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const NameCase = require(path.join(__dirname, '..', '..', 'resources', 'name-case.js'));

test('capital first letter, the rest small', () => {
    assert.strictEqual(NameCase.normalize('иВАНОВ'), 'Иванов');
    assert.strictEqual(NameCase.normalize('  петр   ПЕТРОВИЧ '), 'Петр Петрович');
    assert.strictEqual(NameCase.normalize('өмүрбеков'), 'Өмүрбеков');
    assert.strictEqual(NameCase.normalize('ҮСӨНОВА'), 'Үсөнова');
});

test('hyphen, initials, particles', () => {
    assert.strictEqual(NameCase.normalize('абду-рахман'), 'Абду-Рахман');
    assert.strictEqual(NameCase.normalize('а.б.'), 'А.Б.');
    assert.strictEqual(NameCase.normalize('асанбек УУЛУ'), 'Асанбек уулу');
    assert.strictEqual(NameCase.normalize('айгуль Кызы'), 'Айгуль кызы');
    assert.strictEqual(NameCase.normalize('уулу'), 'Уулу');
    assert.strictEqual(NameCase.normalize("sa'dulla"), "Sa'dulla");
});

test('while typing the spaces stay and the length does not change', () => {
    assert.strictEqual(NameCase.live('асанбек '), 'Асанбек ');
    assert.strictEqual(NameCase.live('асанбек у'), 'Асанбек У');
    assert.strictEqual(NameCase.live('асанбек уулу'), 'Асанбек уулу');
    assert.strictEqual(NameCase.live(' и'), ' И');
    for (const value of ['иВАНОВ  петр', 'абду-', 'а.б', 'straße']) {
        assert.strictEqual(NameCase.live(value).length, value.length);
    }
});

test('typing letter by letter gives the stored form', () => {
    let value = '';
    for (const ch of 'нурлан асанбек уулу') value = NameCase.live(value + ch);
    assert.strictEqual(value, 'Нурлан Асанбек уулу');
});

test('fields it works on', () => {
    for (const kind of ['family-name', 'given-name', 'additional-name']) {
        assert.ok(NameCase.SELECTOR.includes('"' + kind + '"'));
    }
    assert.ok(NameCase.SELECTOR.includes('data-name-case'));
});
