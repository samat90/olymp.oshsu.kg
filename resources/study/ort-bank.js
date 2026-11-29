/* The ORT question bank: the list loads on while it is scrolled, ticked rows are counted, and the question
   form offers only the reading texts of the chosen language. */
(function () {
    'use strict';
    var form = document.getElementById('st-bank');
    if (form) {
        var rows = document.getElementById('st-rows');
        var all = document.getElementById('st-all');
        var picked = document.getElementById('st-picked');
        var busy = false;
        var observer = null;

        var count = function () { picked.textContent = rows.querySelectorAll('input[name=id]:checked').length; };

        all.addEventListener('change', function () {
            Array.prototype.forEach.call(rows.querySelectorAll('input[name=id]'),
                function (box) { box.checked = all.checked; });
            count();
        });
        rows.addEventListener('change', function (e) { if (e.target.name === 'id') count(); });
        form.addEventListener('submit', function (e) {
            var button = e.submitter;
            if (button && button.value === 'delete' && !window.confirm(form.dataset.ask)) e.preventDefault();
        });

        var load = function (more) {
            if (busy) return;
            busy = true;
            fetch(more.dataset.next, {credentials: 'same-origin'})
                .then(function (r) {
                    // A lost session answers with the sign-in page: leave the link for the user to follow.
                    if (!r.ok || r.redirected) throw new Error('load');
                    return r.text();
                })
                .then(function (html) {
                    more.remove();
                    rows.insertAdjacentHTML('beforeend', html);
                    all.checked = false;
                    busy = false;
                    watch();
                })
                .catch(function () {
                    busy = false;
                    if (observer) observer.disconnect();
                });
        };
        var watch = function () {
            var more = rows.querySelector('.st-more');
            if (observer) observer.disconnect();
            if (!more || !window.IntersectionObserver || !window.fetch) return;
            observer = new IntersectionObserver(function (entries) {
                if (entries[0].isIntersecting) load(more);
            }, {rootMargin: '600px'});
            observer.observe(more);
        };
        watch();
    }

    var language = document.getElementById('st-q-language');
    var passage = document.getElementById('st-q-passage');
    if (language && passage) {
        var options = Array.prototype.slice.call(passage.options);
        var filter = function () {
            var current = passage.value;
            passage.textContent = '';
            options.forEach(function (option) {
                if (!option.dataset.lang || option.dataset.lang === language.value) passage.appendChild(option);
            });
            passage.value = current;
            if (passage.selectedIndex < 0) passage.value = '';
        };
        language.addEventListener('change', filter);
        filter();
    }
})();
