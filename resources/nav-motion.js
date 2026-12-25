/* The menu in motion (templates/base.html, styles in modern.css):
 * - a thin line runs along the top of the window from a click on a link until the next page opens;
 * - the top menu shows its icons only while all the items still fit in one row next to the buttons
 *   on the right: the width of the labels depends on the language, so it is measured, not guessed.
 */
(function () {
    'use strict';

    /* True when a click on the link `a` opens another page of the site in this tab. */
    function leadsAway(event, a, here) {
        if (!a || event.defaultPrevented || event.button !== 0) return false;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
        if ((a.target && a.target !== '_self') || a.hasAttribute('download')) return false;
        var href = a.getAttribute('href');
        if (!href || href.charAt(0) === '#' || /^\s*(javascript|mailto|tel):/i.test(href)) return false;
        if (a.protocol !== here.protocol || a.host !== here.host) return false;
        if (a.pathname === here.pathname && a.search === here.search && a.hash) return false;
        return true;
    }

    /* True when the items (their rectangles) stand in one row and end before `limit`. The items differ
     * in height (the logo is the tallest), so an item has gone to a second row only when it starts
     * below the bottom of the first one. */
    function fits(items, limit) {
        if (!items.length) return true;
        var rowBottom = items[0].bottom;
        for (var i = 0; i < items.length; i++) {
            if (items[i].top >= rowBottom - 2 || items[i].right > limit) return false;
        }
        return true;
    }

    window.OlympNavMotion = {leadsAway: leadsAway, fits: fits};

    var doc = window.document;
    var root = doc.documentElement;
    var bar = doc.getElementById('nav-progress');
    var list = doc.getElementById('nav-list');
    if (!bar || !list) return;

    var hideTimer = 0;
    function stop() {
        bar.classList.remove('run');
        clearTimeout(hideTimer);
    }
    doc.addEventListener('click', function (event) {
        var a = event.target && event.target.closest ? event.target.closest('a[href]') : null;
        if (!leadsAway(event, a, window.location)) return;
        stop();
        void bar.offsetWidth;  // starts the line again from the left
        bar.classList.add('run');
        // A file that downloads, or a page that never opens: the line does not stay forever.
        hideTimer = setTimeout(stop, 10000);
    });
    // Back to a page kept by the browser: no line left over from the click that left it.
    window.addEventListener('pageshow', stop);

    var wide = window.matchMedia ? window.matchMedia('(min-width: 1151px)') : null;
    function edge() {
        var limit = Infinity;
        ['theme-toggle', 'user-links'].forEach(function (id) {
            var el = doc.getElementById(id);
            var first = el && (id === 'user-links' ? el.firstElementChild : el);
            if (first) {
                var r = first.getBoundingClientRect();
                if (r.width) limit = Math.min(limit, r.left);
            }
        });
        return limit - 8;
    }
    function measure() {
        if (!wide || !wide.matches) {
            root.classList.remove('nav-icons');
            return;
        }
        root.classList.add('nav-icons');
        var items = [];
        var lis = list.children;
        for (var i = 0; i < lis.length; i++) {
            var r = lis[i].getBoundingClientRect();
            if (r.width) items.push(r);
        }
        if (!fits(items, edge())) root.classList.remove('nav-icons');
    }
    var pending = 0;
    function later() {
        cancelAnimationFrame(pending);
        pending = requestAnimationFrame(measure);
    }
    measure();
    window.addEventListener('resize', later);
    // The labels are measured again once the web font is in: it is wider than the fallback.
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(later);
})();
