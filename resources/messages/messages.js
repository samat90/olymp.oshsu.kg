/* One dialog of private messages: new messages appear while the page is open, sending without a reload.
 * Text is always put in with textContent, never as markup. */
(function (window, document) {
    'use strict';

    // Forms that ask before they act (block, complaint).
    document.addEventListener('submit', function (e) {
        var form = e.target;
        var question = form && form.getAttribute && form.getAttribute('data-confirm');
        if (question && !window.confirm(question)) e.preventDefault();
    }, true);

    var cfg = window.OLYMP_DIALOG;
    var chat = document.getElementById('pm-chat');
    if (!cfg || !chat) return;

    var newest = cfg.newest || 0;
    var timer = null;
    var busy = false;
    var FAST = 4000;
    var SLOW = 15000;
    var idle = 0;

    function pad(n) { return (n < 10 ? '0' : '') + n; }
    function stamp(iso) {
        var d = new Date(iso);
        return pad(d.getDate()) + '.' + pad(d.getMonth() + 1) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
    }

    function atBottom() { return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 60; }
    function toBottom() { chat.scrollTop = chat.scrollHeight; }

    function add(m) {
        if (m.id <= newest || chat.querySelector('[data-id="' + m.id + '"]')) return false;
        var empty = document.getElementById('pm-empty');
        if (empty && empty.parentNode) empty.parentNode.removeChild(empty);
        var box = document.createElement('div');
        box.className = 'pm-msg' + (m.mine ? ' pm-mine' : '');
        box.setAttribute('data-id', m.id);
        var text = document.createElement('div');
        text.className = 'pm-text';
        text.textContent = m.text;
        var foot = document.createElement('div');
        foot.className = 'pm-foot';
        var time = document.createElement('span');
        time.className = 'pm-time';
        time.textContent = stamp(m.time);
        foot.appendChild(time);
        box.appendChild(text);
        box.appendChild(foot);
        chat.appendChild(box);
        newest = Math.max(newest, m.id);
        return true;
    }

    function schedule() {
        clearTimeout(timer);
        if (document.visibilityState === 'hidden') return;
        timer = setTimeout(poll, idle > 15 ? SLOW : FAST);
    }

    function poll() {
        if (busy) return;
        busy = true;
        var stick = atBottom();
        fetch(cfg.poll + '?after=' + newest, {credentials: 'same-origin', headers: {'Accept': 'application/json'}})
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data.locked) { window.location.reload(); return; }
                var got = false;
                (data.messages || []).forEach(function (m) { got = add(m) || got; });
                idle = got ? 0 : idle + 1;
                if (got && stick) toBottom();
                if (got && window.OlympNotices) window.OlympNotices.poll();
            })
            .catch(function () { /* offline: try again later */ })
            .then(function () { busy = false; schedule(); });
    }

    var form = document.getElementById('pm-form');
    var input = document.getElementById('pm-text');
    var error = document.getElementById('pm-error');

    function showError(text) {
        if (!error) return;
        error.textContent = text || '';
        error.hidden = !text;
    }

    if (form && input && window.fetch && window.FormData) {
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            if (!input.value.trim()) return;
            var body = new FormData(form);
            var button = form.querySelector('button[type=submit]');
            if (button) button.disabled = true;
            fetch(cfg.send, {method: 'POST', credentials: 'same-origin', body: body,
                             headers: {'X-CSRFToken': cfg.csrf, 'Accept': 'application/json'}})
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.ok) {
                        input.value = '';
                        showError('');
                        poll();
                    } else {
                        showError(data.error || cfg.t.error);
                    }
                })
                .catch(function () { showError(cfg.t.error); })
                .then(function () { if (button) button.disabled = false; input.focus(); });
        });
        // Enter sends, Shift+Enter makes a new line (on a computer; phones keep Enter for new lines).
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && window.matchMedia &&
                window.matchMedia('(pointer: fine)').matches) {
                e.preventDefault();
                form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event('submit', {cancelable: true}));
            }
        });
    }

    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') { idle = 0; poll(); } else { clearTimeout(timer); }
    });

    toBottom();
    schedule();
})(window, document);
