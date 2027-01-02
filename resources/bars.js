/* Phones, upright or turned on the side, on every page but the home page (templates/base.html puts "bars-auto" on
 * <html>): the header and the bottom menu move away while the page scrolls down and come back when it scrolls up,
 * near the top and at the end of the page. Styles: shell.css, "html.bars-off".
 */
(function () {
    'use strict';

    var doc = window.document;
    var root = doc.documentElement;
    if (!root.classList.contains('bars-auto')) return;

    var TOP = 64;      // this close to the top the bars always show
    var END = 24;      // and this close to the end of the page
    var HIDE = 24;     // the page goes down this far before they move away
    var SHOW = 48;     // and up this far before they come back
    // A phone on its side is wider than 799 px but low: the same media as in shell.css.
    var phone = window.matchMedia ? window.matchMedia('(max-width: 799px), (max-width: 999px) and (max-height: 500px)')
        : {matches: false};
    var lastY = window.scrollY || 0;
    var run = 0;       // distance scrolled in one direction: positive down, negative up
    var queued = false;

    function busy() {
        // A menu, a sheet or a dialog is open: the bars stay as they are.
        if (root.classList.contains('me-open') || root.classList.contains('ui-modal-open')) return true;
        var list = doc.getElementById('nav-list');
        return !!(list && list.classList.contains('show-list'));
    }

    function hide(off) {
        if (off === root.classList.contains('bars-off')) return;
        if (off) root.classList.add('bars-off'); else root.classList.remove('bars-off');
    }

    function update() {
        queued = false;
        var y = Math.max(window.scrollY || 0, 0);
        var dy = y - lastY;
        lastY = y;
        if (!phone.matches) { run = 0; hide(false); return; }
        if (busy()) { run = 0; return; }
        var end = Math.max(root.scrollHeight, doc.body ? doc.body.scrollHeight : 0) - window.innerHeight;
        if (y < TOP || y >= end - END) { run = 0; hide(false); return; }
        if (!dy) return;
        run = (dy > 0) === (run > 0) ? run + dy : dy;
        if (run > HIDE) hide(true);
        else if (run < -SHOW) hide(false);
    }

    function queue() {
        if (queued) return;
        queued = true;
        (window.requestAnimationFrame || window.setTimeout)(update);
    }

    window.addEventListener('scroll', queue, {passive: true});
    window.addEventListener('resize', queue);
    // Turning a tablet can cross the width of phones.
    if (phone.addEventListener) phone.addEventListener('change', queue);
    // Focus moving to the header (Tab from the keyboard) brings it back.
    doc.addEventListener('focusin', function (e) {
        var nav = doc.getElementById('navigation');
        if (nav && e.target && nav.contains(e.target)) { run = 0; hide(false); }
    });
})();
