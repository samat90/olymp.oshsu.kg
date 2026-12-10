/* Tests of the sky of the home page: sunrise and sunset in Osh and the phases around them.
 *
 *     node scripts/dev/test_sun.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const {sunTimes, skyAt} = require(path.join(__dirname, '..', '..', 'resources', 'home', 'sun.js'));

const osh = (text) => Date.parse(text + ':00+06:00');
const near = (moment, expected) => assert.ok(Math.abs(moment - osh(expected)) < 3 * 60000,
    new Date(moment).toISOString() + ' is not ' + expected + ' in Osh');

// The expected times are those of api.sunrise-sunset.org for 40.5283, 72.7985.
test('sunrise and sunset in Osh', () => {
    for (const [date, rise, set] of [['2026-06-21', '05:38', '20:43'], ['2026-12-10', '08:21', '17:42']]) {
        const times = sunTimes(osh(date + 'T12:00'));
        near(times.rise, date + 'T' + rise);
        near(times.set, date + 'T' + set);
    }
});

test('any moment of an Osh day gives the same sunrise', () => {
    assert.strictEqual(sunTimes(osh('2026-12-10T00:01')).rise, sunTimes(osh('2026-12-10T23:59')).rise);
});

test('the phases of a winter day', () => {
    const at = (time) => {
        const sky = skyAt(osh('2026-12-10T' + time));
        assert.ok(sky.part >= 0 && sky.part <= 1, time + ': ' + sky.part);
        return sky.body + ' ' + sky.phase;
    };
    assert.strictEqual(at('03:00'), 'moon night');
    assert.strictEqual(at('08:00'), 'moon dawn');
    assert.strictEqual(at('08:40'), 'sun dawn');
    assert.strictEqual(at('13:00'), 'sun day');
    assert.strictEqual(at('17:20'), 'sun dusk');
    assert.strictEqual(at('18:00'), 'moon dusk');
    assert.strictEqual(at('23:30'), 'moon night');
});

test('the colours change gradually', () => {
    for (let minute = 0; minute < 1440; minute++) {
        const now = skyAt(osh('2026-12-10T00:00') + minute * 60000).colours;
        const next = skyAt(osh('2026-12-10T00:00') + (minute + 1) * 60000).colours;
        now.forEach((colour, i) => [1, 3, 5].forEach((at) => assert.ok(
            Math.abs(parseInt(colour.substr(at, 2), 16) - parseInt(next[i].substr(at, 2), 16)) <= 8,
            'jump at minute ' + minute)));
    }
});
