/* Size of the messages screen (templates/messages/layout.html).
 *
 * Phone, upright or on its side (messages.css: max-width 799px, or max-width 999px and max-height 500px), a dialog: the dialog covers the whole screen. Android shrinks the page itself when the keyboard opens
 * (interactive-widget=resizes-content); iOS Safari only shrinks the visual viewport and lays the keyboard over the
 * page, so the dialog is cut to the visible part and moved to its top: the field stays right above the keyboard and
 * the last message in sight.
 * Computer: the two columns reach down to the bottom of the window. */
(function (window, document) {
    'use strict';

    var PHONE = 799;
    var SIDE_WIDTH = 999;   // a phone on its side: wider, but low
    var SIDE_HEIGHT = 500;
    var LOW = 260;          // a dialog lower than this shows only the messages and the field

    function isPhone(width, height) {
        return width <= PHONE || (width <= SIDE_WIDTH && height > 0 && height <= SIDE_HEIGHT);
    }

    /* Where the dialog stands on a phone: {top, height} of the visible part, or null at a zoom. */
    function phoneFrame(vv) {
        if (!vv || !(vv.height > 0) || (vv.scale && Math.abs(vv.scale - 1) > 0.01)) return null;
        return {top: Math.max(0, Math.round(vv.offsetTop || 0)), height: Math.round(vv.height)};
    }

    /* Height of the two columns on a computer: from their top to the bottom of the window, with a margin. */
    function deskHeight(top, windowHeight) {
        return Math.max(460, Math.round(windowHeight - Math.max(0, top) - 16));
    }

    window.OlympPmKeyboard = {phoneFrame: phoneFrame, deskHeight: deskHeight, isPhone: isPhone};

    var app = document.querySelector('.pm-app');
    if (!app) return;
    var chat = document.getElementById('pm-chat');
    var dialog = app.classList.contains('pm-app-dialog');
    var vv = window.visualViewport;
    var frame = 0;

    function phone() { return isPhone(window.innerWidth || 0, window.innerHeight || 0); }
    function nearEnd() { return !!chat && chat.scrollHeight - chat.scrollTop - chat.clientHeight < 80; }
    // Whether the dialog stood at its end before the size changed: after the change it is too late to ask.
    var atEnd = true;
    if (chat && chat.addEventListener) chat.addEventListener('scroll', function () { atEnd = nearEnd(); });

    function apply() {
        frame = 0;
        var keep = atEnd || nearEnd();
        if (phone()) {
            var f = dialog ? phoneFrame(vv) : null;
            app.style.top = f ? f.top + 'px' : '';
            app.style.height = f ? f.height + 'px' : '';
            var low = !!f && f.height < LOW;
            if (app.classList.toggle) app.classList.toggle('pm-low', low);
            if (f && window.scrollY) window.scrollTo(0, 0);
        } else {
            app.style.top = '';
            if (app.classList.remove) app.classList.remove('pm-low');
            app.style.height = deskHeight(app.getBoundingClientRect().top, window.innerHeight) + 'px';
        }
        if (keep && chat) chat.scrollTop = chat.scrollHeight;
    }

    function later() { if (!frame) frame = window.requestAnimationFrame(apply); }

    if (vv) {
        vv.addEventListener('resize', later);
        vv.addEventListener('scroll', later);
    }
    window.addEventListener('resize', later);
    window.addEventListener('orientationchange', later);
    document.addEventListener('focusin', function (e) {
        if (e.target && e.target.id === 'pm-text') setTimeout(later, 300);
    });
    apply();
})(window, document);
