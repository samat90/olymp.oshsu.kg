/* How code got into the solve page's editor: characters typed, characters pasted from outside the page, the own
 * code the editor started with, and the time since the first change. The numbers go with the solution
 * (judge/utils/solution_checks.py) and are kept in localStorage next to the draft of each language.
 *
 *     var typing = OlympTyping.create(function (langId) { return 'typing:' + langId; });
 *     typing.start(langId, code, ownSubmission);   // the editor shows `code` (a draft, or an earlier solution)
 *     typing.edit(langId, monacoChangeEvent, value);
 *     typing.paste(langId, text);                  // text pasted from outside the page
 *     typing.carry(fromLangId, toLangId);          // the code stays when C++14 is switched to C++17
 *     typing.signals(langId, code)                 // {typed, pasted, base, spent}
 *
 * An insertion of up to TYPED_MAX characters is typing (a key, an autocomplete word, a closed bracket); a bigger one
 * is a paste or a moved block and counts as neither. Spaces never count: the editor puts indentation in itself.
 */
(function (root) {
    'use strict';
    var TYPED_MAX = 30;

    function length(text) {
        return String(text || '').replace(/\s/g, '').length;
    }

    function create(keyOf, options) {
        options = options || {};
        var storage = options.storage || (function () {
            try { return root.localStorage; } catch (e) { return null; }
        })();
        var now = options.now || function () { return Date.now(); };
        var counters = {};

        function load(langId) {
            if (counters[langId]) return counters[langId];
            var saved = null;
            try { saved = JSON.parse(storage.getItem(keyOf(langId)) || 'null'); } catch (e) { saved = null; }
            if (saved && typeof saved === 'object') counters[langId] = saved;
            return counters[langId] || null;
        }

        function save(langId) {
            try { storage.setItem(keyOf(langId), JSON.stringify(counters[langId])); } catch (e) { /* ignore */ }
        }

        function fresh() {
            return {typed: 0, pasted: 0, base: 0, first: 0};
        }

        function touch(c) {
            if (!c.first) c.first = now();
        }

        return {
            TYPED_MAX: TYPED_MAX,
            length: length,
            start: function (langId, code, ownSubmission) {
                var c = ownSubmission ? null : load(langId);
                if (!c) {
                    c = fresh();
                    c.base = length(code);
                }
                counters[langId] = c;
                save(langId);
            },
            edit: function (langId, e, value) {
                if (!e || e.isFlush) return;
                var c = counters[langId] || (counters[langId] = fresh());
                if (!String(value || '').trim()) {
                    counters[langId] = fresh();
                    save(langId);
                    return;
                }
                (e.changes || []).forEach(function (change) {
                    var n = length(change.text);
                    if (n && n <= TYPED_MAX) {
                        c.typed += n;
                        touch(c);
                    }
                });
                save(langId);
            },
            paste: function (langId, text) {
                var c = counters[langId] || (counters[langId] = fresh());
                c.pasted += length(text);
                touch(c);
                save(langId);
            },
            carry: function (fromLangId, toLangId) {
                var c = counters[fromLangId] || fresh();
                counters[toLangId] = {typed: c.typed, pasted: c.pasted, base: c.base, first: c.first};
                save(toLangId);
            },
            signals: function (langId) {
                var c = counters[langId] || fresh();
                var out = {typed: c.typed, pasted: c.pasted, base: c.base};
                if (c.first) out.spent = Math.max(0, now() - c.first);
                return out;
            }
        };
    }

    var api = {create: create, length: length, TYPED_MAX: TYPED_MAX};
    root.OlympTyping = api;
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : this);
