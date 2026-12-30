/* A course being written: asks how far it is over plain HTTP and reloads the page when something is new. */
(function () {
    'use strict';
    var root = document.getElementById('st-ai');
    if (!root || root.dataset.live !== '1' || !window.fetch) return;
    var seen = root.dataset.done;
    var total = document.querySelectorAll('#st-ai-lessons li').length;

    function next(delay) { setTimeout(check, delay); }

    function check() {
        fetch(root.dataset.url, {credentials: 'same-origin', cache: 'no-store'})
            .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
            .then(function (s) {
                if (s.status !== 'running' || s.stale || String(s.done) !== seen || s.total !== total) {
                    window.location.reload();
                } else {
                    next(4000);
                }
            })
            .catch(function () { next(10000); });
    }
    next(4000);
})();
