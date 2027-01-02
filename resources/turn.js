/* Phones after turning the screen (templates/base.html, every page).
 *
 * Safari on iPhone can lay the fixed bottom menu out for the old height of the window when the phone turns from its
 * side back upright: the menu then hangs in the middle of the screen until the page is reloaded. After every change
 * of the window size the menu is laid out again, and while it still stands away from the bottom edge, once more.
 */
(function (window, document) {
    'use strict';

    var DELAYS = [60, 250, 600, 1200];   // a turn takes a while to settle
    var timers = [];
    var lastWidth = window.innerWidth;

    function vvScale() {
        var vv = window.visualViewport;
        return vv && vv.scale ? vv.scale : 1;
    }

    /* Whether a shown menu fixed to the bottom does not reach the bottom edge of the window. */
    function misplaced(nav) {
        if (!nav || Math.abs(vvScale() - 1) > 0.01) return false;
        var cs = window.getComputedStyle(nav);
        if (cs.display === 'none' || cs.visibility === 'hidden' || cs.position !== 'fixed') return false;
        var r = nav.getBoundingClientRect();
        if (!r.height) return false;
        return Math.abs(r.bottom - window.innerHeight) > 3;
    }

    /* Lays the element out from scratch: out of the page for a moment and back. */
    function relayout(nav) {
        nav.style.display = 'none';
        void nav.offsetHeight;
        nav.style.display = '';
    }

    function check(force) {
        var nav = document.getElementById('bottom-nav');
        if (!nav) return false;
        if (force || misplaced(nav)) { relayout(nav); return true; }
        return false;
    }

    function settle() {
        // A turn changes the width; the address bar and the keyboard change only the height.
        var turned = window.innerWidth !== lastWidth;
        lastWidth = window.innerWidth;
        timers.forEach(clearTimeout);
        timers = DELAYS.map(function (ms, i) {
            // After a turn the menu is laid out again in any case: Safari may report the right place and still
            // paint it at the old one.
            return setTimeout(function () { check(turned && i === 1); }, ms);
        });
    }

    window.OlympTurn = {misplaced: misplaced, check: check, settle: settle};

    window.addEventListener('orientationchange', function () { lastWidth = -1; settle(); });
    window.addEventListener('resize', settle);
    window.addEventListener('pageshow', function (e) { if (e.persisted) settle(); });
    if (window.visualViewport) window.visualViewport.addEventListener('resize', settle);
})(window, document);
