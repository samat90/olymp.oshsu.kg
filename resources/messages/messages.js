/* One dialog of private messages: new messages appear while the page is open, sending without a reload, the ticks
 * of own messages turn delivered and read and the line under the name («в сети», «был(а)…») follows the poll.
 * The menu of the header (⋮) holds blocking. Text is always put in with textContent, never as markup. */
(function (window, document) {
    'use strict';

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

    var SVG = 'http://www.w3.org/2000/svg';
    var RANK = {sent: 0, delivered: 1, read: 2};
    var LINES = ['M1.3 5.9 4.5 9.1 11.2 1.6', 'M7.6 8.2 8.5 9.1 15.2 1.6'];

    function statusOf(tick) {
        var m = /\bpm-(sent|delivered|read)\b/.exec(tick.getAttribute('class') || '');
        return m ? m[1] : 'sent';
    }

    function setStatus(tick, status) {
        if (!RANK.hasOwnProperty(status)) status = 'sent';
        if (tick.getAttribute('class') === 'pm-tick pm-' + status) return false;
        tick.setAttribute('class', 'pm-tick pm-' + status);
        var label = cfg.t && cfg.t[status];
        if (label) tick.setAttribute('aria-label', label);
        return true;
    }

    function makeTicks(status) {
        var tick = document.createElementNS(SVG, 'svg');
        tick.setAttribute('viewBox', '0 0 18 11');
        tick.setAttribute('role', 'img');
        LINES.forEach(function (d, i) {
            var line = document.createElementNS(SVG, 'path');
            line.setAttribute('d', d);
            if (i) line.setAttribute('class', 'pm-tick-2');
            tick.appendChild(line);
        });
        setStatus(tick, status);
        return tick;
    }

    /* Everything up to `read` is read, up to `delivered` delivered; ticks only go forward. */
    function seen(delivered, read) {
        var changed = false;
        var boxes = chat.querySelectorAll('.pm-mine');
        for (var i = 0; i < boxes.length; i++) {
            var id = +boxes[i].getAttribute('data-id');
            var tick = boxes[i].querySelector('.pm-tick');
            if (!tick) continue;
            var status = id <= read ? 'read' : (id <= delivered ? 'delivered' : 'sent');
            if (RANK[status] > RANK[statusOf(tick)]) changed = setStatus(tick, status) || changed;
        }
        return changed;
    }

    var presence = document.getElementById('pm-presence');

    function setPresence(p) {
        if (!presence || !p) return false;
        var text = p.text || '';
        var cls = 'pm-presence' + (p.online && text ? ' pm-online' : '');
        if (presence.textContent === text && presence.className === cls) return false;
        presence.textContent = text;
        presence.className = cls;
        presence.hidden = !text;
        return true;
    }

    /* The ⋮ menu: opens under the button, closes on a choice, a click elsewhere or Escape. */
    var menuBtn = document.getElementById('pm-menu-btn');
    var menu = document.getElementById('pm-menu-list');

    function setMenu(open) {
        if (!menuBtn || !menu) return;
        menu.hidden = !open;
        menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) {
            var first = menu.querySelector('[role="menuitem"]');
            if (first && first.focus) first.focus();
        }
    }

    if (menuBtn && menu) {
        menuBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            setMenu(menu.hidden);
        });
        menu.addEventListener('click', function (e) {
            e.stopPropagation();
            setTimeout(function () { setMenu(false); }, 0);
        });
        document.addEventListener('click', function () { if (!menu.hidden) setMenu(false); });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !menu.hidden) {
                setMenu(false);
                if (menuBtn.focus) menuBtn.focus();
            }
        });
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
        if (m.mine) foot.appendChild(makeTicks(m.status));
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
                var moved = seen(+data.delivered || 0, +data.read || 0);
                if (setPresence(data.presence)) moved = true;
                idle = got || moved ? 0 : idle + 1;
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
