/* Pull down from the top to reload the page, in the site installed on the home screen (templates/base.html).
 *
 * A browser tab has its own pull to refresh; an installed site on iPhone and Android has none. The circle follows
 * the finger from the top edge and turns into a spinner when let go far enough. Not in editors, the compiler, games,
 * maps, an open dialog of messages (pulling there scrolls to older messages) or a scrolled inner panel.
 * Styles: shell.css, ".pull".
 */
(function (window, document) {
    'use strict';

    var READY = 72;       // px of the finger's way down that reload the page
    var MAX = 120;
    var SKIP = '.ace_editor, .monaco-editor, .CodeMirror, .oe-solve, .pm-app-dialog, canvas, .leaflet-container, ' +
        '[data-no-pull], input, textarea, select, [contenteditable=""], [contenteditable=true]';

    function installed() {
        if (window.navigator && window.navigator.standalone) return true;
        return !!(window.matchMedia && window.matchMedia('(display-mode: standalone)').matches);
    }

    /* How far the circle moves for the finger's way: slower the further it goes. */
    function travel(dy) {
        if (dy <= 0) return 0;
        return Math.min(MAX, dy < READY ? dy : READY + (dy - READY) * 0.35);
    }

    /* Whether a pull that starts on this element may reload the page. */
    function allowed(target, root) {
        if (root.classList.contains('ui-modal-open') || root.classList.contains('me-open') ||
                root.classList.contains('tour-open')) return false;
        var body = document.body;
        if (body && /\b(oe-fullpage|gdb-page|pl-page|cz-page|qz-game-page|pc-view-page|pc-bare|pm-dialog-page)\b/.test(body.className)) return false;
        for (var el = target; el && el.nodeType === 1 && el !== body; el = el.parentElement) {
            if (el.matches && el.matches(SKIP)) return false;
            if (el.scrollTop > 0) return false;   // an inner panel scrolled down: the finger scrolls it back
        }
        return true;
    }

    window.OlympPull = {travel: travel, allowed: allowed, READY: READY, installed: installed};
    if (!installed() || !('ontouchstart' in window)) return;

    var root = document.documentElement;
    var box = null;
    var startY = 0;
    var startX = 0;
    var active = false;
    var dist = 0;

    function circle() {
        if (box) return box;
        box = document.createElement('div');
        box.className = 'pull';
        box.setAttribute('aria-hidden', 'true');
        box.innerHTML = '<i class="fa fa-arrow-down"></i>';
        document.body.appendChild(box);
        return box;
    }

    function show(d) {
        var node = circle();
        var t = travel(d);
        node.style.transform = 'translate(-50%, ' + (t - 48) + 'px)';
        node.style.opacity = String(Math.min(1, t / 40));
        node.classList.toggle('pull-ready', d >= READY);
    }

    function reset() {
        active = false;
        dist = 0;
        if (!box) return;
        box.classList.add('pull-back');
        box.style.transform = '';
        box.style.opacity = '0';
        setTimeout(function () { if (box) box.classList.remove('pull-back', 'pull-ready'); }, 250);
    }

    document.addEventListener('touchstart', function (e) {
        active = false;
        if (e.touches.length !== 1 || (window.scrollY || 0) > 0 || !allowed(e.target, root)) return;
        startY = e.touches[0].clientY;
        startX = e.touches[0].clientX;
        active = true;
        dist = 0;
    }, {passive: true});

    document.addEventListener('touchmove', function (e) {
        if (!active) return;
        var dy = e.touches[0].clientY - startY;
        var dx = e.touches[0].clientX - startX;
        // Sideways, upwards or after the page has scrolled: not a pull.
        if ((window.scrollY || 0) > 0 || (dist === 0 && (dy <= 0 || Math.abs(dx) > Math.abs(dy)))) {
            if (dist) reset(); else active = false;
            return;
        }
        dist = Math.max(0, dy);
        show(dist);
    }, {passive: true});

    function end() {
        if (!active) return;
        if (dist >= READY) {
            var node = circle();
            node.classList.add('pull-spin');
            node.style.transform = 'translate(-50%, ' + (READY - 40) + 'px)';
            node.innerHTML = '<i class="fa fa-refresh"></i>';
            active = false;
            window.location.reload();
        } else {
            reset();
        }
    }

    document.addEventListener('touchend', end, {passive: true});
    document.addEventListener('touchcancel', reset, {passive: true});
})(window, document);
