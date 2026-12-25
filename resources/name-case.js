/* Surname, name and patronymic fields: a capital first letter in every word while typing,
 * the same rule as the server (judge/utils/person_name.py).
 *
 * Fields: autocomplete="family-name" / "given-name" / "additional-name", or data-name-case.
 */
(function (root) {
    'use strict';

    var PARTICLES = {
        'уулу': 1, 'кызы': 1, 'улы': 1, 'ұлы': 1, 'қызы': 1, 'оглы': 1, 'огли': 1, 'угли': 1, 'кзы': 1, 'гызы': 1,
        'uulu': 1, 'kyzy': 1, 'kizi': 1, 'ogly': 1, 'ogli': 1, 'ugli': 1, 'uly': 1, 'qizi': 1
    };
    var PART = /([-‐‑–.])/;

    function word(text) {
        return text.toLowerCase().split(PART).map(function (part) {
            return part.charAt(0).toUpperCase() + part.slice(1);
        }).join('');
    }

    // Keeps the spaces as typed, so the caret does not move.
    function live(value) {
        var index = 0;
        return String(value || '').replace(/\S+/g, function (token) {
            var lowered = token.toLowerCase();
            var out = index && PARTICLES[lowered] ? lowered : word(token);
            index++;
            return out.length === token.length ? out : token;
        });
    }

    // What the server stores: no extra spaces.
    function normalize(value) {
        return live(String(value || '').trim().replace(/\s+/g, ' '));
    }

    var SELECTOR = 'input[autocomplete="family-name"], input[autocomplete="given-name"], ' +
        'input[autocomplete="additional-name"], input[data-name-case]';

    function fix(input, full) {
        var value = input.value;
        var next = full ? normalize(value) : live(value);
        if (next === value) return;
        var start = input.selectionStart, end = input.selectionEnd;
        input.value = next;
        if (!full && start !== null && root.document.activeElement === input) {
            try {
                input.setSelectionRange(start, end);
            } catch (e) { /* types without a caret */ }
        }
    }

    function attach(doc) {
        doc.addEventListener('input', function (e) {
            if (e.isComposing || !e.target.matches || !e.target.matches(SELECTOR)) return;
            fix(e.target, false);
        });
        doc.addEventListener('change', function (e) {
            if (e.target.matches && e.target.matches(SELECTOR)) fix(e.target, true);
        });
        doc.addEventListener('compositionend', function (e) {
            if (e.target.matches && e.target.matches(SELECTOR)) fix(e.target, false);
        });
    }

    var api = {live: live, normalize: normalize, attach: attach, SELECTOR: SELECTOR};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (root.document) attach(root.document);
    root.OlympNameCase = api;
})(typeof window !== 'undefined' ? window : globalThis);
