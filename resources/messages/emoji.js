/* Emoji panel of the dialog (templates/messages/dialog.html): the button next to the field opens a
 * panel; a tap on an emoji puts it where the cursor stands, and the field keeps its focus. */
(function () {
    'use strict';

    var LIST = ['😀', '😂', '😅', '😊', '😍', '🤔', '😎', '😢', '😡', '🥳', '👍', '👎',
        '👏', '🙏', '💪', '🔥', '🎉', '✅', '❌', '⭐', '💯', '❤️', '🏆', '💻'];

    /* The text with `piece` in place of value[start..end), and where the cursor goes after it;
     * null when the result would be longer than `max` (0: no limit). */
    function insert(value, start, end, piece, max) {
        if (typeof start !== 'number' || start < 0 || start > value.length) start = value.length;
        if (typeof end !== 'number' || end < start || end > value.length) end = start;
        var next = value.slice(0, start) + piece + value.slice(end);
        if (max && next.length > max) return null;
        return {value: next, caret: start + piece.length};
    }

    window.OlympEmoji = {list: LIST, insert: insert};

    var doc = window.document;
    var button = doc.getElementById('pm-emoji');
    var panel = doc.getElementById('pm-emoji-panel');
    var input = doc.getElementById('pm-text');
    if (!button || !panel || !input) return;

    LIST.forEach(function (emoji) {
        var b = doc.createElement('button');
        b.type = 'button';
        b.textContent = emoji;
        b.setAttribute('aria-label', emoji);
        panel.appendChild(b);
    });

    function setOpen(open) {
        panel.hidden = !open;
        button.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    button.addEventListener('click', function () { setOpen(panel.hidden); });
    // A press on the panel must not take the focus (and the cursor) away from the field.
    panel.addEventListener('mousedown', function (e) { e.preventDefault(); });
    panel.addEventListener('click', function (e) {
        var b = e.target.closest('button');
        if (!b) return;
        var max = parseInt(input.getAttribute('maxlength'), 10) || 0;
        var r = insert(input.value, input.selectionStart, input.selectionEnd, b.textContent, max);
        if (!r) return;
        input.value = r.value;
        input.focus();
        if (input.setSelectionRange) input.setSelectionRange(r.caret, r.caret);
        input.dispatchEvent(new Event('input', {bubbles: true}));
    });
    doc.addEventListener('click', function (e) {
        if (!panel.hidden && !panel.contains(e.target) && !button.contains(e.target)) setOpen(false);
    });
    doc.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && !panel.hidden) {
            setOpen(false);
            button.focus();
        }
    });
    if (input.form) input.form.addEventListener('submit', function () { setOpen(false); });
})();
