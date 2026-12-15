/* A pause between two submissions (OLYMP_SUBMISSION_COOLDOWN): the submit button shows the seconds
 * left and the form is not sent until they run out. The server checks it as well. */
(function () {
    'use strict';

    function start() {
        var btn = document.querySelector('[data-submit-wait]');
        if (!btn) return;
        var left = parseInt(btn.getAttribute('data-submit-wait'), 10) || 0;
        if (left <= 0 || btn.disabled) return;
        var form = btn.form;
        var until = Date.now() + left * 1000;
        var count = document.createElement('span');
        count.className = 'submit-wait-count';
        btn.appendChild(count);
        btn.disabled = true;

        function secondsLeft() {
            return Math.max(0, Math.ceil((until - Date.now()) / 1000));
        }

        var timer = setInterval(tick, 250);

        function tick() {
            var s = secondsLeft();
            if (s <= 0) {
                count.remove();
                btn.disabled = false;
                clearInterval(timer);
                return;
            }
            count.textContent = ' (' + s + ')';
        }

        tick();

        // Ctrl+Enter in the editor sends the form without the button.
        document.addEventListener('submit', function (e) {
            if (e.target !== form) return;
            var s = secondsLeft();
            if (s <= 0) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            var text = (btn.getAttribute('data-submit-wait-text') || '%d').replace('%d', s);
            if (window.OlympUI) window.OlympUI.toast(text, 'info');
        }, true);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
