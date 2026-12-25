/* Phone keyboard over a dialog of private messages. Android shrinks the page itself
 * (interactive-widget=resizes-content); iOS Safari only shrinks the visual viewport and lays the
 * keyboard over the page. Here the chat is cut to the space left above the keyboard, the field is
 * lifted to its edge and the last message stays in sight. */
(function (window, document) {
    'use strict';

    var ROOM = 100;      // field, its margin and the padding under it
    var KEYBOARD = 120;  // a smaller drop of the viewport is the browser's toolbar, not a keyboard

    /* Height for the chat while the keyboard is open, or null when it is closed. */
    function chatHeight(visible, full) {
        if (!(visible > 0) || !(full > 0) || full - visible < KEYBOARD) return null;
        return Math.max(80, Math.round(visible - ROOM));
    }

    /* How far to scroll the page so that the bottom of the field meets the top of the keyboard. */
    function lift(formBottom, viewTop, viewHeight) {
        return Math.round(formBottom - (viewTop + viewHeight) + 6);
    }

    window.OlympPmKeyboard = {chatHeight: chatHeight, lift: lift};

    var vv = window.visualViewport;
    var chat = document.getElementById('pm-chat');
    var form = document.getElementById('pm-form');
    if (!vv || !chat || !form) return;

    var full = vv.height;
    var frame = 0;

    function nearEnd() { return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 80; }

    function apply() {
        frame = 0;
        if (vv.height > full) full = vv.height;
        var keep = nearEnd();
        var h = chatHeight(vv.height, full);
        if (h === null) {
            chat.style.maxHeight = '';
            chat.style.minHeight = '';
        } else {
            chat.style.maxHeight = h + 'px';
            chat.style.minHeight = '0';
            var by = lift(form.getBoundingClientRect().bottom, vv.offsetTop, vv.height);
            if (by) window.scrollBy(0, by);
        }
        if (keep) chat.scrollTop = chat.scrollHeight;
    }

    function later() { if (!frame) frame = window.requestAnimationFrame(apply); }

    vv.addEventListener('resize', later);
    window.addEventListener('orientationchange', function () { full = 0; later(); });
    document.addEventListener('focusin', function (e) { if (form.contains(e.target)) setTimeout(later, 300); });
})(window, document);
