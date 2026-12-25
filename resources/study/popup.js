/* New achievements: shown once, then reported as seen. Plain HTTP only. */
(function () {
    'use strict';
    var box = document.getElementById('st-toasts');
    if (!box) return;
    function close() { box.remove(); }
    box.querySelector('.st-toast-close').addEventListener('click', close);
    if (window.fetch) {
        fetch(box.dataset.url, {method: 'POST', credentials: 'same-origin', keepalive: true,
            headers: {'X-CSRFToken': box.dataset.csrf}}).catch(function () {});
    }
    setTimeout(close, 12000);
})();
