/* Courses: lesson tree on phones. Dangerous buttons ask through data-confirm (resources/ui.js). */
(function () {
    'use strict';
    // The topics of the course on phones: a sheet from the bottom with the current lesson in view.
    function topics(open) {
        var sheet = document.getElementById('co-topics');
        if (!sheet) return;
        var back = document.querySelector('.co-sheet-back'), button = document.querySelector('[data-co-topics]');
        sheet.classList.toggle('co-open', open);
        if (back) back.hidden = !open;
        if (button) button.setAttribute('aria-expanded', open ? 'true' : 'false');
        document.documentElement.classList.toggle('co-noscroll', open);
        if (open) {
            var current = sheet.querySelector('.co-current');
            if (current) sheet.scrollTop = Math.max(0, current.offsetTop - sheet.clientHeight / 2);
        }
    }
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') topics(false);
    });
    document.addEventListener('click', function (e) {
        if (e.target.closest('[data-co-topics]')) topics(true);
        else if (e.target.closest('[data-co-topics-close]')) topics(false);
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
    // Grading settings: the fields of the chosen scale only; another kind of course starts from its own settings.
    var grading = document.getElementById('co-grading');
    if (grading) {
        var scale = grading.querySelector('[data-scale]');
        var showScale = function () {
            var value = scale.value;
            var parts = grading.querySelectorAll('[data-scale-is], [data-scale-not]');
            for (var p = 0; p < parts.length; p++) {
                var is = parts[p].getAttribute('data-scale-is');
                var not = parts[p].getAttribute('data-scale-not');
                parts[p].hidden = (is !== null && is !== value) || (not !== null && not === value);
            }
        };
        scale.addEventListener('change', showScale);
        showScale();
        var kind = grading.querySelector('[data-kind-confirm]');
        var was = kind.value;
        kind.addEventListener('change', function () {
            var ask = window.OlympUI ? window.OlympUI.confirm(kind.getAttribute('data-kind-confirm'), {danger: false})
                : Promise.resolve(window.confirm(kind.getAttribute('data-kind-confirm')));
            ask.then(function (yes) {
                if (!yes) {
                    kind.value = was;
                    return;
                }
                grading._uiConfirmed = true;
                if (grading.requestSubmit) grading.requestSubmit(); else grading.submit();
            });
        });
    }
    // A step's way of checking shows only its own fields.
    var modes = document.querySelectorAll('[data-mode-select]');
    for (var ms = 0; ms < modes.length; ms++) {
        (function (select) {
            var show = function () {
                var form = select.form;
                var parts = form.querySelectorAll('[data-mode-is], [data-mode-not]');
                for (var q = 0; q < parts.length; q++) {
                    var is = parts[q].getAttribute('data-mode-is');
                    var not = parts[q].getAttribute('data-mode-not');
                    parts[q].hidden = (is !== null && is !== select.value) || (not !== null && not === select.value);
                }
            };
            select.addEventListener('change', show);
            show();
        })(modes[ms]);
    }
    // Code tasks: Tab indents by four spaces; a try being checked refreshes the page when its result is ready.
    document.addEventListener('keydown', function (e) {
        var area = e.target;
        if (e.key !== 'Tab' || e.shiftKey || !area.hasAttribute || !area.hasAttribute('data-code-editor')) return;
        e.preventDefault();
        var start = area.selectionStart;
        area.setRangeText('    ', start, area.selectionEnd, 'end');
        area.dispatchEvent(new Event('input', {bubbles: true}));
    });
    if (document.querySelector('[data-code-pending]')) {
        var waits = 0;
        var timer = setInterval(function () {
            waits += 1;
            if (waits > 30) return clearInterval(timer);
            fetch(location.href, {credentials: 'same-origin'}).then(function (r) { return r.text(); }).then(function (html) {
                if (html.indexOf('data-code-pending') < 0) {
                    clearInterval(timer);
                    location.reload();
                }
            });
        }, 4000);
    }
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
    // «Объясни свой код»: no pasting, a timer, the answers go when the time is over.
    var explain = document.querySelector('form[data-no-paste]');
    if (explain) {
        var hidden = 0;
        ['paste', 'drop'].forEach(function (name) {
            explain.addEventListener(name, function (e) { e.preventDefault(); });
        });
        document.addEventListener('visibilitychange', function () {
            if (document.visibilityState === 'hidden') hidden += 1;
        });
        var out = explain.querySelector('input[name=signals]');
        explain.addEventListener('submit', function () { out.value = JSON.stringify({hidden: hidden}); });
        var end = Date.now() + parseInt(explain.getAttribute('data-left') || '0', 10) * 1000;
        var clock = explain.querySelector('[data-timer]');
        var sent = false;
        var tick = function () {
            var left = Math.max(0, Math.round((end - Date.now()) / 1000));
            clock.textContent = Math.floor(left / 60) + ':' + ('0' + left % 60).slice(-2);
            if (!left && !sent) {
                sent = true;
                out.value = JSON.stringify({hidden: hidden});
                explain.submit();
            }
        };
        tick();
        setInterval(tick, 1000);
    }
    var current = document.querySelector('.co-tree .co-current');
    if (current && current.scrollIntoView && !window.matchMedia('(max-width: 900px)').matches) {
        var box = current.closest('.co-tree');
        if (box) box.scrollTop = Math.max(0, current.offsetTop - box.clientHeight / 2);
    }
})();
