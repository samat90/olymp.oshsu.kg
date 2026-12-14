/* «Я не робот» (resources/captcha.js): the browser's SHA-256 gives the same first word as Python's,
 * and the number it finds is accepted by the server's check (judge/utils/captcha.py).
 *
 *     node scripts/dev/test_captcha.js
 */
'use strict';

const assert = require('assert');
const crypto = require('crypto');
const path = require('path');
const test = require('node:test');

const Captcha = require(path.join(__dirname, '..', '..', 'resources', 'captcha.js'));

function nodeFirstWord(text) {
    return crypto.createHash('sha256').update(text, 'latin1').digest().readUInt32BE(0);
}

test('first word of SHA-256 matches for every length of one block', () => {
    for (let n = 0; n <= 55; n++) {
        const text = 'a1:'.repeat(20).slice(0, n);
        assert.strictEqual(Captcha.firstWord(text), nodeFirstWord(text), 'length ' + n);
    }
    for (let i = 0; i < 2000; i++) {
        const text = crypto.randomBytes(8).toString('hex') + ':' + i;
        assert.strictEqual(Captcha.firstWord(text), nodeFirstWord(text));
    }
});

test('leading zero bits', () => {
    assert.strictEqual(Captcha.leadingZeros(0), 32);
    assert.strictEqual(Captcha.leadingZeros(1), 31);
    assert.strictEqual(Captcha.leadingZeros(0x80000000), 0);
    assert.strictEqual(Captcha.leadingZeros(0x0000ffff), 16);
});

test('reads the salt and the strength from a signed task', () => {
    const payload = Buffer.from(JSON.stringify(['0123456789abcdef', 16, 1700000000])).toString('base64')
        .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const info = Captcha.parseTask(payload + ':1rUx:signature');
    assert.deepStrictEqual(info, {salt: '0123456789abcdef', bits: 16});
});

test('finds a number whose hash starts with the zero bits asked for', async () => {
    const salt = crypto.randomBytes(8).toString('hex');
    const nonce = await new Promise((resolve) => Captcha.solve(salt, 12, resolve));
    const digest = crypto.createHash('sha256').update(salt + ':' + nonce).digest();
    assert.strictEqual(digest[0], 0);
    assert.strictEqual(digest[1] >> 4, 0);
});
