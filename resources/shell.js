/* The frame of every page (templates/base.html, styles in shell.css):
 * - «Вы» in the bottom menu of phones opens a sheet with the profile, the language, the theme and the account;
 * - the row of sections in the phone header shows the open section and can be dragged with a mouse too;
 * - while the next page loads, the content area turns into grey placeholders;
 * - the home banner spans the window exactly, scrollbar or not.
 */
(function () {
    'use strict';

    var doc = window.document;
    var root = doc.documentElement;

    /* ---------- the «Вы» sheet ---------- */
    var sheet = doc.getElementById('me-sheet');
    var opener = doc.getElementById('bn-me');
    var panel = sheet && sheet.querySelector('.me-sheet-panel');
    var lastFocus = null;
    var closeTimer = 0;

    function isOpen() { return !!sheet && sheet.classList.contains('open'); }

    function openSheet() {
        if (!sheet || isOpen()) return;
        clearTimeout(closeTimer);
        lastFocus = doc.activeElement;
        sheet.hidden = false;
        void sheet.offsetWidth;  // the panel slides up from its hidden place
        sheet.classList.add('open');
        root.classList.add('me-open');
        if (opener) opener.setAttribute('aria-expanded', 'true');
        panel.focus({preventScroll: true});
    }

    function closeSheet() {
        if (!isOpen()) return;
        sheet.classList.remove('open');
        sheet.style.removeProperty('--sheet-drag');
        root.classList.remove('me-open');
        if (opener) opener.setAttribute('aria-expanded', 'false');
        closeTimer = setTimeout(function () { sheet.hidden = true; }, 320);
        if (lastFocus && lastFocus.focus) lastFocus.focus({preventScroll: true});
    }

    if (sheet && opener) {
        opener.setAttribute('aria-expanded', 'false');
        opener.addEventListener('click', function (e) {
            // Only where the bottom menu shows; elsewhere the link leads to the profile or the sign-in page.
            if (!window.matchMedia || !window.matchMedia('(max-width: 799px)').matches) return;
            e.preventDefault();
            if (isOpen()) closeSheet(); else openSheet();
        });
        sheet.addEventListener('click', function (e) {
            if (e.target.closest('[data-sheet-close]')) closeSheet();
        });
        doc.addEventListener('keydown', function (e) {
            if (!isOpen()) return;
            if (e.key === 'Escape') { closeSheet(); return; }
            if (e.key !== 'Tab') return;
            // Focus stays inside the sheet while it is open.
            var items = panel.querySelectorAll('a[href], button:not([disabled])');
            if (!items.length) return;
            var first = items[0], last = items[items.length - 1];
            if (e.shiftKey && doc.activeElement === first) { e.preventDefault(); last.focus(); }
            else if (!e.shiftKey && doc.activeElement === last) { e.preventDefault(); first.focus(); }
        });
        // Pulled down by the finger, the sheet follows it and closes past a third of its height.
        var startY = null, dy = 0;
        panel.addEventListener('touchstart', function (e) {
            if (panel.scrollTop > 0 || e.touches.length !== 1) { startY = null; return; }
            startY = e.touches[0].clientY;
            dy = 0;
        }, {passive: true});
        panel.addEventListener('touchmove', function (e) {
            if (startY === null) return;
            dy = Math.max(0, e.touches[0].clientY - startY);
            if (dy > 4) {
                sheet.classList.add('dragging');
                sheet.style.setProperty('--sheet-drag', dy + 'px');
            }
        }, {passive: true});
        panel.addEventListener('touchend', function () {
            if (startY === null) return;
            sheet.classList.remove('dragging');
            if (dy > panel.offsetHeight / 3) closeSheet();
            else sheet.style.removeProperty('--sheet-drag');
            startY = null;
        });
        // Widened past the phone layout: the sheet is not shown there, so it must not keep the page locked.
        if (window.matchMedia) {
            var phone = window.matchMedia('(max-width: 799px)');
            var onChange = function () { if (!phone.matches) closeSheet(); };
            if (phone.addEventListener) phone.addEventListener('change', onChange);
            else if (phone.addListener) phone.addListener(onChange);
        }
        // Back to a page kept by the browser: the sheet starts closed.
        window.addEventListener('pageshow', function () { if (isOpen()) closeSheet(); });
    }

    /* ---------- the row of sections ---------- */
    var strip = doc.getElementById('nav-strip');
    if (strip) {
        var active = strip.querySelector('.ns-chip.active');
        if (active && strip.scrollWidth > strip.clientWidth) {
            strip.scrollLeft = Math.max(0, active.offsetLeft - (strip.clientWidth - active.offsetWidth) / 2);
        }
        // Fingers scroll it natively; a mouse drags it, and a drag never counts as a click on a chip.
        var down = null, moved = false;
        strip.addEventListener('pointerdown', function (e) {
            if (e.pointerType !== 'mouse' || e.button !== 0) return;
            down = {x: e.clientX, left: strip.scrollLeft};
            moved = false;
        });
        strip.addEventListener('pointermove', function (e) {
            if (!down) return;
            var dx = e.clientX - down.x;
            if (!moved && Math.abs(dx) > 5) {
                moved = true;
                strip.classList.add('ns-drag');
                try { strip.setPointerCapture(e.pointerId); } catch (err) {}
            }
            if (moved) strip.scrollLeft = down.left - dx;
        });
        var end = function () {
            down = null;
            strip.classList.remove('ns-drag');
        };
        strip.addEventListener('pointerup', end);
        strip.addEventListener('pointercancel', end);
        strip.addEventListener('click', function (e) {
            if (moved) { e.preventDefault(); e.stopPropagation(); moved = false; }
        }, true);
    }

    /* ---------- rows of tabs in pages: the open tab is in view when the row scrolls ---------- */
    var tabRows = doc.querySelectorAll('.tabs > ul, .ha-tabs');
    Array.prototype.forEach.call(tabRows, function (row) {
        var on = row.querySelector('li.active, .ha-tab-on');
        if (on && row.scrollWidth > row.clientWidth) {
            row.scrollLeft = Math.max(0, on.offsetLeft - (row.clientWidth - on.offsetWidth) / 2);
        }
    });

    /* ---------- placeholders while the next page loads ---------- */
    var content = doc.getElementById('content');
    var skelTimer = 0;
    function skeleton() {
        if (!content || content.querySelector('.page-skel-box')) return;
        var box = doc.createElement('div');
        box.className = 'page-skel-box';
        box.setAttribute('aria-hidden', 'true');
        var html = '<span class="skel skel-title"></span><span class="skel skel-bar"></span><div class="skel-grid">';
        for (var i = 0; i < 4; i++) html += '<span class="skel skel-card"></span>';
        html += '</div>';
        for (var j = 0; j < 6; j++) html += '<span class="skel skel-row"></span>';
        box.innerHTML = html;
        content.appendChild(box);
        content.classList.add('page-skel');
    }
    function clearSkeleton() {
        clearTimeout(skelTimer);
        if (!content) return;
        content.classList.remove('page-skel');
        var box = content.querySelector('.page-skel-box');
        if (box) box.remove();
    }
    doc.addEventListener('click', function (e) {
        var a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
        var nav = window.OlympNavMotion;
        if (!nav || !nav.leadsAway(e, a, window.location)) return;
        clearTimeout(skelTimer);
        // A fast page opens before the placeholders would show: no flash. A file that downloads, or a page that
        // never comes, does not leave them for good.
        skelTimer = setTimeout(function () {
            skeleton();
            skelTimer = setTimeout(clearSkeleton, 10000);
        }, 350);
    });
    window.addEventListener('pageshow', clearSkeleton);
    window.addEventListener('pagehide', function () { clearTimeout(skelTimer); });

    /* ---------- pictures of cards: the shimmer stops when the picture is in ---------- */
    function markLoaded(img) { img.classList.add('is-loaded'); }
    doc.querySelectorAll('.hm-cover img, .qz-cover img, .co-cover img').forEach(function (img) {
        if (img.complete) markLoaded(img);
        else {
            img.addEventListener('load', function () { markLoaded(img); });
            img.addEventListener('error', function () { markLoaded(img); });
        }
    });

    /* ---------- the home banner: as wide as the window without its scrollbar ---------- */
    if (doc.querySelector('.hm-hero')) {
        var setBar = function () { root.style.setProperty('--sbw', (window.innerWidth - root.clientWidth) + 'px'); };
        setBar();
        window.addEventListener('resize', setBar);
        window.addEventListener('load', setBar);
    }

    window.OlympShell = {open: openSheet, close: closeSheet, skeleton: skeleton, clearSkeleton: clearSkeleton};
})();
