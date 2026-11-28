/* A test page: every chosen answer is saved with a plain HTTP request; the timer sends the test when it ends. */
(function () {
    'use strict';
    var form = document.getElementById('st-test');
    var bar = document.getElementById('st-timer');
    if (!form || !bar) return;
    var csrf = form.querySelector('input[name=csrfmiddlewaretoken]').value;
    var lost = document.getElementById('st-lost');
    var sending = false;

    function count() {
        document.getElementById('st-answered').textContent = form.querySelectorAll('input[type=radio]:checked').length;
    }

    form.addEventListener('change', function (e) {
        if (e.target.type !== 'radio') return;
        count();
        if (!window.fetch) return;
        var body = new URLSearchParams();
        body.append(e.target.name, e.target.value);
        fetch(bar.dataset.url, {method: 'POST', credentials: 'same-origin', body: body, keepalive: true,
            headers: {'X-CSRFToken': csrf}})
            .then(function (r) { lost.hidden = r.ok; })
            .catch(function () { lost.hidden = false; });
    });

    form.addEventListener('submit', function (e) {
        var open = form.querySelectorAll('.st-question').length - form.querySelectorAll('input[type=radio]:checked').length;
        if (!sending && open > 0 && !window.confirm(form.dataset.ask)) e.preventDefault();
    });

    if (bar.dataset.left !== '') {
        // Counted from the server's number of seconds, so a wrong clock on the phone does not matter.
        var end = Date.now() + 1000 * parseInt(bar.dataset.left, 10);
        var clock = document.getElementById('st-clock');
        var tick = function () {
            var left = Math.max(Math.round((end - Date.now()) / 1000), 0);
            clock.textContent = Math.floor(left / 60) + ':' + ('0' + left % 60).slice(-2);
            clock.parentNode.classList.toggle('st-bad', left < 300);
            if (!left && !sending) {
                sending = true;
                HTMLFormElement.prototype.submit.call(form);
            }
        };
        tick();
        setInterval(tick, 1000);
    }
    count();
})();
