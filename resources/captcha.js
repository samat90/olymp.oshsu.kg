/* «Я не робот»: finds the number the server asked for (judge/utils/captcha.py) and puts it into the form. */
(function () {
    'use strict';

    var K = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
    ];
    var W = new Array(64);

    // The first 32-bit word of SHA-256 of a short ASCII text (up to 55 characters: one block).
    function firstWord(text) {
        var i, n = text.length;
        for (i = 0; i < 16; i++) W[i] = 0;
        for (i = 0; i < n; i++) W[i >> 2] |= (text.charCodeAt(i) & 0xff) << (24 - (i & 3) * 8);
        W[n >> 2] |= 0x80 << (24 - (n & 3) * 8);
        W[15] = n * 8;
        for (i = 16; i < 64; i++) {
            var a = W[i - 15], b = W[i - 2];
            var s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
            var s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
            W[i] = (W[i - 16] + s0 + W[i - 7] + s1) | 0;
        }
        var h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a,
            h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
        var A = h0, B = h1, C = h2, D = h3, E = h4, F = h5, G = h6, H = h7;
        for (i = 0; i < 64; i++) {
            var S1 = ((E >>> 6) | (E << 26)) ^ ((E >>> 11) | (E << 21)) ^ ((E >>> 25) | (E << 7));
            var ch = (E & F) ^ (~E & G);
            var t1 = (H + S1 + ch + K[i] + W[i]) | 0;
            var S0 = ((A >>> 2) | (A << 30)) ^ ((A >>> 13) | (A << 19)) ^ ((A >>> 22) | (A << 10));
            var maj = (A & B) ^ (A & C) ^ (B & C);
            var t2 = (S0 + maj) | 0;
            H = G; G = F; F = E; E = (D + t1) | 0; D = C; C = B; B = A; A = (t1 + t2) | 0;
        }
        return (h0 + A) >>> 0;
    }

    function leadingZeros(word) {
        return word === 0 ? 32 : Math.clz32(word);
    }

    // Searches in small steps so the page stays responsive; calls done(nonce).
    function solve(salt, bits, done) {
        var nonce = 0, prefix = salt + ':';
        (function step() {
            var stop = nonce + 20000;
            for (; nonce < stop; nonce++) {
                var word = firstWord(prefix + nonce);
                if (leadingZeros(word) >= bits) {
                    done(nonce);
                    return;
                }
            }
            setTimeout(step, 0);
        })();
    }

    function parseTask(task) {
        // django.core.signing.dumps: base64(JSON):timestamp:signature; the JSON is [salt, bits, issued].
        var data = task.split(':')[0].replace(/-/g, '+').replace(/_/g, '/');
        while (data.length % 4) data += '=';
        var value = JSON.parse(atob(data));
        return {salt: value[0], bits: value[1]};
    }

    function init(box) {
        var input = document.getElementById(box.getAttribute('data-input'));
        var check = box.querySelector('.captcha-check');
        if (!input || !check) return;
        if (input.value) {
            box.classList.add('captcha-done');
            check.setAttribute('aria-checked', 'true');
            return;
        }
        var busy = false;

        function start() {
            if (busy || box.classList.contains('captcha-done')) return;
            busy = true;
            box.classList.add('captcha-busy');
            check.setAttribute('aria-busy', 'true');
            var task = box.getAttribute('data-challenge'), info;
            try {
                info = parseTask(task);
            } catch (e) {
                busy = false;
                box.classList.remove('captcha-busy');
                return;
            }
            solve(info.salt, info.bits, function (nonce) {
                input.value = task + '|' + nonce;
                box.classList.remove('captcha-busy', 'captcha-error');
                box.classList.add('captcha-done');
                check.removeAttribute('aria-busy');
                check.setAttribute('aria-checked', 'true');
            });
        }

        check.addEventListener('click', start);
        var label = box.querySelector('.captcha-label');
        if (label) label.addEventListener('click', start);
        check.addEventListener('keydown', function (e) {
            if (e.key === ' ' || e.key === 'Enter') {
                e.preventDefault();
                start();
            }
        });
        var form = box.closest('form');
        if (form) {
            form.addEventListener('submit', function (e) {
                if (!input.value) {
                    e.preventDefault();
                    box.classList.add('captcha-error');
                    check.focus();
                }
            });
        }
    }

    var api = {firstWord: firstWord, leadingZeros: leadingZeros, parseTask: parseTask, solve: solve};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;

    function ready() {
        var boxes = document.querySelectorAll('.captcha-box[data-challenge]');
        for (var i = 0; i < boxes.length; i++) init(boxes[i]);
    }

    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready);
        else ready();
    }
})();
