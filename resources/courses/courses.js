/* Courses: lesson tree on phones. Dangerous buttons ask through data-confirm (resources/ui.js). */
(function () {
    'use strict';
    document.addEventListener('click', function (e) {
        var toggle = e.target.closest('[data-co-tree]');
        if (toggle) {
            var tree = document.querySelector('.co-tree');
            if (tree) tree.classList.toggle('co-collapsed');
        }
        // The site disables every submit button when a form is submitted, which drops the name and value
        // of the pressed button: keep them in a hidden field instead.
        var button = e.target.closest('button[name], input[type=submit][name]');
        if (button && button.form && (button.type === 'submit')) {
            var old = button.form.querySelectorAll('input.co-submitter');
            for (var i = 0; i < old.length; i++) old[i].remove();
            var field = document.createElement('input');
            field.type = 'hidden';
            field.className = 'co-submitter';
            field.name = button.name;
            field.value = button.value;
            button.form.appendChild(field);
        }
    });
    // Checkboxes that exclude each other: ticking one clears the other.
    document.addEventListener('change', function (e) {
        var name = e.target.getAttribute('data-excludes');
        var other = name && e.target.checked && e.target.form && e.target.form.elements[name];
        if (other) other.checked = false;
    });
    // On phones the settings sections scroll sideways: bring the open one into view.
    var section = document.querySelector('.co-snav .co-on');
    if (section) section.parentNode.scrollLeft = section.offsetLeft - section.parentNode.offsetLeft - 8;
    // A written answer carries how it was entered (resources/answer_signals.js).
    if (window.AnswerSignals) {
        var forms = document.querySelectorAll('form[data-signals]');
        for (var f = 0; f < forms.length; f++) {
            (function (form) {
                var area = form.querySelector('textarea[name=text]');
                var out = form.querySelector('input[name=signals]');
                if (!area || !out) return;
                var signals = window.AnswerSignals.watch(area, {spent: true});
                form.addEventListener('submit', function () { out.value = JSON.stringify(signals); });
            })(forms[f]);
        }
    }
    var tree = document.querySelector('.co-tree');
    if (tree && window.matchMedia('(max-width: 900px)').matches) tree.classList.add('co-collapsed');
    var current = document.querySelector('.co-tree .co-current');
    if (current && current.scrollIntoView && !window.matchMedia('(max-width: 900px)').matches) {
        var box = current.closest('.co-tree');
        if (box) box.scrollTop = Math.max(0, current.offsetTop - box.clientHeight / 2);
    }
})();
