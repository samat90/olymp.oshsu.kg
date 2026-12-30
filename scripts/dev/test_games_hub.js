/* The "Games" hub (resources/games/hub.js): progress a browser keeps for guests and during an olympiad.
 *
 *     node scripts/dev/test_games_hub.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const Hub = require(path.join(__dirname, '..', '..', 'resources', 'games', 'hub.js'));

test('levels with stars are counted, stars are kept between 0 and 3', () => {
    assert.deepStrictEqual(Hub.count({'1-1': 3, '1-2': 1, '1-3': 0}, 70), {done: 2, stars: 4, percent: 3});
    assert.deepStrictEqual(Hub.count({a: 9, b: -2, c: '2', d: 'x'}, 26), {done: 2, stars: 5, percent: 8});
});

test('never more than the game has', () => {
    const stored = {};
    for (let i = 0; i < 40; i++) stored['l' + i] = 3;
    assert.deepStrictEqual(Hub.count(stored, 26), {done: 26, stars: 78, percent: 100});
});

test('broken or empty storage gives nothing', () => {
    for (const value of [null, undefined, 5, 'text', [3, 3], {}]) {
        assert.deepStrictEqual(Hub.count(value, 10), {done: 0, stars: 0, percent: 0});
    }
    assert.deepStrictEqual(Hub.count({a: 3}, 0), {done: 0, stars: 0, percent: 0});
});
