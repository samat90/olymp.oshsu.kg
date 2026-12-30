/* The text of a hint is asked for only when the reader opens it. */
(function () {
    'use strict';
    document.querySelectorAll('.st-hints .st-hint-button').forEach(function (button) {
        var box = button.parentNode.querySelector('.st-hint-text');
        button.addEventListener('click', function () {
            if (box.dataset.loaded) {
                box.hidden = !box.hidden;
                button.setAttribute('aria-expanded', String(!box.hidden));
                return;
            }
            button.disabled = true;
            fetch(button.dataset.url, {method: 'POST', credentials: 'same-origin',
                headers: {'X-CSRFToken': button.closest('.st-hints').dataset.csrf}})
                .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
                .then(function (data) {
                    // Server-rendered markdown, cleaned the same way as problem statements.
                    box.innerHTML = data.html;
                    box.dataset.loaded = '1';
                    box.hidden = false;
                    button.setAttribute('aria-expanded', 'true');
                    if (window.MathJax && window.MathJax.Hub) window.MathJax.Hub.Queue(['Typeset', window.MathJax.Hub, box]);
                })
                .catch(function () { box.textContent = '⚠'; box.hidden = false; })
                .then(function () { button.disabled = false; });
        });
    });
})();
