/* The site tour (judge/utils/tour.py, templates/base.html): short hints over the menu items, one after another,
 * with «Пропустить», «Назад» and «Далее». Shown once: signed-in users are marked on the server, guests in the
 * browser. On phones the hints point at the bottom menu and the row of sections in the header. Styles: tour.css.
 */
(function (root) {
    'use strict';

    var KEY = 'olymp-tour';
    var PHONE = '(max-width: 799px)';

    function seen(version) {
        try { return Number(root.localStorage.getItem(KEY)) >= version; } catch (e) { return false; }
    }

    function remember(version) {
        try { root.localStorage.setItem(KEY, String(version)); } catch (e) { /* private mode */ }
    }

    function isPhone(doc) {
        var bottom = doc.getElementById('bottom-nav');
        if (bottom) return root.getComputedStyle(bottom).display !== 'none';
        return !!(root.matchMedia && root.matchMedia(PHONE).matches);
    }

    function shown(el) {
        var r = el.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) return false;
        var style = root.getComputedStyle(el);
        return style.visibility !== 'hidden' && style.display !== 'none';
    }

    function target(doc, step, phone) {
        var list = (phone ? step.phone : step.wide) || [];
        for (var i = 0; i < list.length; i++) {
            var found = doc.querySelectorAll(list[i]);
            for (var j = 0; j < found.length; j++) {
                if (shown(found[j])) return found[j];
            }
        }
        return null;
    }

    function label(el) {
        var part = el.querySelector('.nav-label, .bn-label');
        return ((part || el).textContent || '').replace(/\s+/g, ' ').trim();
    }

    function clamp(value, low, high) {
        return Math.max(low, Math.min(high, value));
    }

    /* Where the hint goes: under the item when it fits there, otherwise above it. */
    function place(rect, box, view) {
        var gap = 12, edge = 12;
        var width = Math.min(box.width, view.width - 2 * edge);
        var center = rect.left + rect.width / 2;
        var left = clamp(center - width / 2, edge, view.width - width - edge);
        var below = view.height - rect.bottom - gap - edge >= box.height;
        var top = below ? rect.bottom + gap : rect.top - gap - box.height;
        top = clamp(top, edge, Math.max(edge, view.height - box.height - edge));
        return {left: left, top: top, width: width, below: below, arrow: clamp(center - left, 18, width - 18)};
    }

    function start(data) {
        var doc = root.document;
        var html = doc.documentElement;
        var labels = data.labels || {};
        var index = 0;
        var current = null;
        var queued = false;
        var finished = false;

        function make(tag, name, parent, type) {
            var el = doc.createElement(tag);
            el.className = name;
            if (type) el.type = type;
            if (parent) parent.appendChild(el);
            return el;
        }

        var shade = make('div', 'tour-shade');
        var spot = make('div', 'tour-spot');
        var pop = make('div', 'tour-pop');
        pop.setAttribute('role', 'dialog');
        pop.setAttribute('aria-modal', 'true');
        var title = make('div', 'tour-title', pop);
        var text = make('div', 'tour-text', pop);
        var foot = make('div', 'tour-foot', pop);
        var skip = make('button', 'tour-skip', foot, 'button');
        var count = make('span', 'tour-count', foot);
        var back = make('button', 'ui-btn ui-no tour-back', foot, 'button');
        var next = make('button', 'ui-btn ui-yes tour-next', foot, 'button');
        skip.textContent = labels.skip || 'Skip';
        back.textContent = labels.back || 'Back';

        function available() {
            var phone = isPhone(doc);
            return data.steps.filter(function (step) { return !!target(doc, step, phone); });
        }

        var steps = available();
        if (!steps.length) return false;

        function draw() {
            queued = false;
            if (finished) return;
            var step = steps[index];
            var phone = isPhone(doc);
            var el = target(doc, step, phone);
            if (!el) {
                // The page changed under the tour (a phone turned, the window narrowed): only what is still there.
                steps = available();
                if (!steps.length) { finish(); return; }
                index = Math.min(index, steps.length - 1);
                step = steps[index];
                el = target(doc, step, phone);
            }
            current = el;
            if (el.closest && el.closest('#nav-strip') && el.scrollIntoView) {
                el.scrollIntoView({block: 'nearest', inline: 'center'});
            }
            title.textContent = step.key === 'projects' ? (labels.projects || label(el)) : label(el);
            text.textContent = step.text;
            count.textContent = (index + 1) + ' / ' + steps.length;
            back.hidden = index === 0;
            next.textContent = index === steps.length - 1 ? (labels.done || 'Done') : (labels.next || 'Next');
            pop.setAttribute('aria-label', title.textContent);

            var rect = el.getBoundingClientRect();
            var pad = 4;
            spot.style.left = (rect.left - pad) + 'px';
            spot.style.top = (rect.top - pad) + 'px';
            spot.style.width = (rect.width + 2 * pad) + 'px';
            spot.style.height = (rect.height + 2 * pad) + 'px';

            var view = {width: root.innerWidth || html.clientWidth, height: root.innerHeight || html.clientHeight};
            pop.style.width = '';
            var box = pop.getBoundingClientRect();
            var at = place({left: rect.left - pad, top: rect.top - pad, right: rect.right + pad,
                            bottom: rect.bottom + pad, width: rect.width + 2 * pad, height: rect.height + 2 * pad},
                           {width: box.width || 320, height: box.height || 140}, view);
            pop.style.width = at.width + 'px';
            pop.style.left = at.left + 'px';
            pop.style.top = at.top + 'px';
            pop.style.setProperty('--tour-arrow', at.arrow + 'px');
            pop.classList.toggle('tour-below', at.below);
            pop.classList.toggle('tour-above', !at.below);
        }

        function redraw() {
            if (queued || finished) return;
            queued = true;
            (root.requestAnimationFrame || root.setTimeout)(draw);
        }

        function go(to) {
            index = clamp(to, 0, steps.length - 1);
            draw();
            next.focus();
        }

        function finish() {
            if (finished) return;
            finished = true;
            remember(data.version);
            if (!data.guest && data.done && root.fetch) {
                root.fetch(data.done, {method: 'POST', credentials: 'same-origin', keepalive: true,
                                       headers: {'X-CSRFToken': data.csrf || ''}}).catch(function () {});
            }
            [shade, spot, pop].forEach(function (el) { if (el.parentNode) el.parentNode.removeChild(el); });
            html.classList.remove('tour-open');
            if (!doc.querySelector('.ui-backdrop')) html.classList.remove('ui-modal-open');
            doc.removeEventListener('keydown', onKey, true);
            root.removeEventListener('resize', redraw);
            root.removeEventListener('scroll', redraw, true);
        }

        function onKey(e) {
            if (e.key === 'Escape') { e.preventDefault(); finish(); return; }
            if (e.key === 'ArrowRight') { e.preventDefault(); next.click(); return; }
            if (e.key === 'ArrowLeft' && index > 0) { e.preventDefault(); go(index - 1); return; }
            if (e.key === 'Tab') {
                // Focus stays on the hint's buttons.
                var keys = [skip, back, next].filter(function (b) { return !b.hidden; });
                var at = keys.indexOf(doc.activeElement);
                e.preventDefault();
                keys[(at + (e.shiftKey ? keys.length - 1 : 1)) % keys.length].focus();
            }
        }

        skip.addEventListener('click', finish);
        back.addEventListener('click', function () { go(index - 1); });
        next.addEventListener('click', function () {
            if (index >= steps.length - 1) finish(); else go(index + 1);
        });
        // A tap on the dark part does nothing: a stray tap must not end the tour or open a page under it.
        shade.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); });

        html.classList.add('tour-open', 'ui-modal-open');
        html.classList.remove('bars-off');
        doc.body.appendChild(shade);
        doc.body.appendChild(spot);
        doc.body.appendChild(pop);
        doc.addEventListener('keydown', onKey, true);
        root.addEventListener('resize', redraw);
        root.addEventListener('scroll', redraw, true);
        draw();
        next.focus();
        root.setTimeout(redraw, 320);  // the phone header coming back (bars.js) settles by then
        return {finish: finish, go: go, steps: function () { return steps; }, index: function () { return index; },
                current: function () { return current; }};
    }

    function busy(doc) {
        // Another window, the «Вы» sheet or the phone menu is open: the tour waits.
        var html = doc.documentElement;
        if (html.classList.contains('ui-modal-open') || html.classList.contains('me-open')) return true;
        var list = doc.getElementById('nav-list');
        return !!(list && list.classList.contains('show-list'));
    }

    function boot() {
        var data = root.OLYMP_TOUR;
        if (!data || !data.steps || !data.steps.length) return;
        if (data.guest && !data.force && seen(data.version)) return;
        var tries = 0;
        (function attempt() {
            if (busy(root.document) && tries++ < 20) { root.setTimeout(attempt, 1500); return; }
            if (busy(root.document)) return;
            root.OLYMP_TOUR_RUN = start(data) || null;
        })();
    }

    root.OlympTour = {start: start, place: place, seen: seen, boot: boot};
    if (root.OLYMP_TOUR_NO_AUTOSTART) return;
    var wait = function () { root.setTimeout(boot, 600); };
    if (root.document.readyState === 'complete') wait(); else root.addEventListener('load', wait);
})(window);
