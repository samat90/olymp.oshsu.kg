/* The fair play rules before joining a watched contest. A join form with data-integrity-rules
 * does not go straight to the server: a window shows the rules (template #integrity-rules-template)
 * (or the one the form names in data-integrity-template) and the "Join" button works only after
 * the participant ticks "I have read the rules".
 * The server checks the same tick (rules_accepted=1), so without scripts it shows its own rules page. */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else {
        root.OlympContestRules = api;
        api.init(root.document);
    }
})(this, function () {
    'use strict';

    var ATTR = 'data-integrity-rules';

    function close(doc, state) {
        if (!state.wrap) return;
        if (state.wrap.parentNode) state.wrap.parentNode.removeChild(state.wrap);
        doc.removeEventListener('keydown', state.onKey, true);
        state.wrap = null;
        if (state.opener && state.opener.focus) state.opener.focus();
    }

    function open(doc, form, template) {
        var state = {wrap: doc.createElement('div'), opener: doc.activeElement};
        var wrap = state.wrap;
        wrap.className = 'cr-backdrop';
        wrap.innerHTML = template.innerHTML;
        doc.body.appendChild(wrap);

        var agree = wrap.querySelector('.cr-agree');
        var join = wrap.querySelector('.cr-join');
        var cancel = wrap.querySelector('.cr-cancel');
        var note = wrap.querySelector('.cr-note');
        var text = form.getAttribute(ATTR);
        if (note && text) {
            note.textContent = text;
            note.hidden = false;
        }

        join.disabled = true;
        agree.addEventListener('change', function () { join.disabled = !agree.checked; });
        join.addEventListener('click', function () {
            if (!agree.checked) return;
            var input = doc.createElement('input');
            input.type = 'hidden';
            input.name = 'rules_accepted';
            input.value = '1';
            form.appendChild(input);
            close(doc, state);
            form.submit();
        });
        cancel.addEventListener('click', function () { close(doc, state); });
        wrap.addEventListener('click', function (e) { if (e.target === wrap) close(doc, state); });
        state.onKey = function (e) { if (e.key === 'Escape') close(doc, state); };
        doc.addEventListener('keydown', state.onKey, true);
        agree.focus();
        return state;
    }

    function init(doc) {
        if (!doc || doc.__olympContestRules) return;
        doc.__olympContestRules = true;
        doc.addEventListener('submit', function (e) {
            var form = e.target;
            if (!form || !form.hasAttribute || !form.hasAttribute(ATTR)) return;
            if (form.querySelector('input[name="rules_accepted"]')) return;
            // A training names its own window, which says that nothing is recorded there.
            var template = doc.getElementById(form.getAttribute('data-integrity-template') ||
                                              'integrity-rules-template');
            if (!template) return;  // the server shows its own rules page
            e.preventDefault();
            open(doc, form, template);
        }, true);
    }

    return {init: init, open: open};
});
