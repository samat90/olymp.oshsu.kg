/* One dialog of private messages, as in a messenger (templates/messages/dialog.html).
 *
 * The page draws the messages from OLYMP_DIALOG.chat and then from the poll: own ones on the right with the time and
 * the ticks inside the bubble, days under «Сегодня», «Вчера», «14 декабря», messages in a row of one person grouped.
 * New, edited and deleted messages come while the page is open; older ones load when the dialog is scrolled up.
 *
 * A message's menu opens by a long press on a phone, a right click or the arrow of the bubble on a computer:
 * Ответить, Копировать, Переслать, Изменить (own, for a while), Удалить у меня, Удалить у всех (own), Пожаловаться
 * (someone else's). Every question is the site's own window (OlympUI), never the browser's.
 * Text always goes in with textContent, never as markup.
 */
(function (window, document) {
    'use strict';

    var cfg = window.OLYMP_DIALOG;
    var chat = document.getElementById('pm-chat');
    if (!cfg || !chat) return;

    var T = cfg.t || {};
    var PM = window.OlympPm || {
        clock: function (d) { return d.toTimeString().slice(0, 5); },
        dayKey: function (d) { return d.toDateString(); },
        dayLabel: function (d) { return d.toLocaleDateString(); }
    };
    var UI = window.OlympUI;

    var FAST = 4000;
    var SLOW = 15000;
    var GAP = 10 * 60 * 1000;   // a longer pause between two messages of one person starts a new group
    var HOLD = 450;             // long press
    var MOVE = 10;

    var newest = cfg.newest || 0;
    var since = cfg.now || '';
    var hasOlder = !!cfg.hasOlder;
    var data = {};              // id -> what the server said about the message
    var timer = null;
    var busy = false;
    var idle = 0;

    /* ---------- drawing ---------- */

    var SVG = 'http://www.w3.org/2000/svg';
    var RANK = {sent: 0, delivered: 1, read: 2};
    var LINES = ['M1.3 5.9 4.5 9.1 11.2 1.6', 'M7.6 8.2 8.5 9.1 15.2 1.6'];

    function el(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text != null) node.textContent = text;
        return node;
    }

    function icon(name) {
        var i = el('i', 'fa fa-' + name);
        i.setAttribute('aria-hidden', 'true');
        return i;
    }

    function statusOf(tick) {
        var m = /\bpm-(sent|delivered|read)\b/.exec(tick.getAttribute('class') || '');
        return m ? m[1] : 'sent';
    }

    function setStatus(tick, status) {
        if (!RANK.hasOwnProperty(status)) status = 'sent';
        if (tick.getAttribute('class') === 'pm-tick pm-' + status) return false;
        tick.setAttribute('class', 'pm-tick pm-' + status);
        if (T[status]) tick.setAttribute('aria-label', T[status]);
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

    function short(text, size) {
        text = String(text || '').replace(/\s+/g, ' ').trim();
        size = size || 120;
        return text.length <= size ? text : text.slice(0, size - 1) + '…';
    }

    function render(m) {
        var box = el('div', 'pm-msg' + (m.mine ? ' pm-mine' : '') + (m.deleted ? ' pm-deleted' : ''));
        box.setAttribute('data-id', m.id);
        var time = new Date(m.time);
        box.setAttribute('data-time', isNaN(time) ? '' : String(time.getTime()));
        if (m.forwarded) {
            var fwd = el('div', 'pm-fwd');
            fwd.appendChild(icon('share'));
            fwd.appendChild(el('span', null, T.forwarded));
            box.appendChild(fwd);
        }
        if (m.reply) {
            var quote = el('button', 'pm-quote' + (m.reply.mine ? ' pm-quote-mine' : '') +
                           (m.reply.deleted ? ' pm-quote-gone' : ''));
            quote.type = 'button';
            quote.setAttribute('data-to', m.reply.id);
            quote.appendChild(el('b', null, m.reply.mine ? T.you : cfg.other));
            quote.appendChild(el('span', null, m.reply.deleted ? T.deleted : m.reply.text));
            box.appendChild(quote);
        }
        var text = el('div', 'pm-text');
        if (m.deleted) {
            text.appendChild(icon('ban'));
            text.appendChild(el('span', 'pm-gone', T.deleted));
        } else {
            text.appendChild(document.createTextNode(m.text));
        }
        var foot = el('span', 'pm-foot');
        if (m.edited) foot.appendChild(el('span', 'pm-edited', T.edited));
        foot.appendChild(el('span', 'pm-time', isNaN(time) ? '' : PM.clock(time)));
        if (m.mine && !m.deleted) foot.appendChild(makeTicks(m.status));
        text.appendChild(foot);
        box.appendChild(text);
        var more = el('button', 'pm-more');
        more.type = 'button';
        more.setAttribute('aria-label', T.menu || '');
        more.setAttribute('aria-haspopup', 'menu');
        more.appendChild(icon('angle-down'));
        box.appendChild(more);
        return box;
    }

    function boxes() { return chat.querySelectorAll('.pm-msg'); }
    function boxOf(id) { return chat.querySelector('.pm-msg[data-id="' + id + '"]'); }
    function idOf(box) { return +box.getAttribute('data-id'); }

    /* A message deleted for everyone: the answers to it quote «Сообщение удалено». */
    function quotesGone(id) {
        var quotes = chat.querySelectorAll('.pm-quote[data-to="' + id + '"]');
        for (var i = 0; i < quotes.length; i++) {
            quotes[i].classList.add('pm-quote-gone');
            var span = quotes[i].querySelector('span');
            if (span) span.textContent = T.deleted;
        }
        Object.keys(data).forEach(function (key) {
            var r = data[key].reply;
            if (r && r.id === id) { r.deleted = true; r.text = ''; }
        });
    }

    /* Puts a message in its place by id, draws it anew when it changed, takes it away when it is gone.
     * `known`: only a message the page shows already (edits and deletions of the poll). */
    function apply(m, known) {
        if (!m || !m.id) return false;
        var old = boxOf(m.id);
        if (known && !old) return false;
        if (m.deleted) quotesGone(m.id);
        if (m.gone) {
            delete data[m.id];
            if (old) { old.parentNode.removeChild(old); return true; }
            return false;
        }
        var prev = data[m.id];
        data[m.id] = m;
        if (old) {
            if (prev && JSON.stringify(prev) === JSON.stringify(m)) return false;
            var fresh = render(m);
            old.parentNode.replaceChild(fresh, old);
            if (picked === old) closeMenu();
            return true;
        }
        var box = render(m);
        var list = boxes();
        var before = null;
        for (var i = list.length - 1; i >= 0; i--) {
            if (idOf(list[i]) < m.id) break;
            before = list[i];
        }
        if (before) chat.insertBefore(box, before); else chat.appendChild(box);
        if (m.id > newest) newest = m.id;
        return true;
    }

    /* Day lines and groups of messages of one person. */
    function layout() {
        var days = chat.querySelectorAll('.pm-day');
        for (var i = 0; i < days.length; i++) days[i].parentNode.removeChild(days[i]);
        var list = boxes();
        var now = new Date();
        var last = null;
        for (var j = 0; j < list.length; j++) {
            var box = list[j];
            var ms = +box.getAttribute('data-time');
            var d = new Date(ms);
            var key = ms ? PM.dayKey(d) : '';
            var lastKey = last ? last.key : null;
            if (key && key !== lastKey) {
                var line = el('div', 'pm-day');
                line.appendChild(el('span', null, PM.dayLabel(d, now)));
                chat.insertBefore(line, box);
            }
            var mine = box.classList.contains('pm-mine');
            var first = !last || last.mine !== mine || key !== lastKey || ms - last.ms > GAP;
            box.classList.toggle('pm-first', first);
            last = {mine: mine, key: key, ms: ms};
        }
        var empty = document.getElementById('pm-empty');
        if (empty) empty.hidden = list.length > 0;
    }

    /* Everything up to `read` is read, up to `delivered` delivered; ticks only go forward. */
    function seen(delivered, read) {
        var changed = false;
        var list = chat.querySelectorAll('.pm-mine');
        for (var i = 0; i < list.length; i++) {
            var id = idOf(list[i]);
            var tick = list[i].querySelector('.pm-tick');
            if (!tick) continue;
            var status = id <= read ? 'read' : (id <= delivered ? 'delivered' : 'sent');
            if (RANK[status] > RANK[statusOf(tick)]) {
                changed = setStatus(tick, status) || changed;
                if (data[id]) data[id].status = status;
            }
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

    /* ---------- scrolling ---------- */

    var down = document.getElementById('pm-down');

    function fromBottom() { return chat.scrollHeight - chat.scrollTop - chat.clientHeight; }
    function atBottom() { return fromBottom() < 60; }
    function toBottom() { chat.scrollTop = chat.scrollHeight; }

    function showDown() { if (down) down.hidden = fromBottom() < 300; }

    var loading = false;
    var olderLink = document.getElementById('pm-older');

    function loadOlder() {
        var first = boxes()[0];
        if (!hasOlder || loading || !first) return;
        loading = true;
        fetch(cfg.poll + '?before=' + idOf(first), {credentials: 'same-origin', headers: {'Accept': 'application/json'}})
            .then(function (r) { return r.json(); })
            .then(function (answer) {
                if (answer.locked) { window.location.reload(); return; }
                var height = chat.scrollHeight;
                var top = chat.scrollTop;
                (answer.older || []).forEach(function (m) { apply(m); });
                layout();
                chat.scrollTop = top + chat.scrollHeight - height;
                hasOlder = !!answer.has_older;
                if (!hasOlder && olderLink && olderLink.parentNode) olderLink.parentNode.removeChild(olderLink);
            })
            .catch(function () { /* try again on the next scroll */ })
            .then(function () { loading = false; });
    }

    chat.addEventListener('scroll', function () {
        // Not the scroll that came with opening the menu (the browser bringing the message into view).
        if (Date.now() - openedAt > 400) closeMenu();
        showDown();
        if (chat.scrollTop < 120) loadOlder();
    });
    if (olderLink) {
        olderLink.addEventListener('click', function (e) { e.preventDefault(); loadOlder(); });
    }
    if (down) down.addEventListener('click', function () { toBottom(); showDown(); });

    /* ---------- the poll ---------- */

    function schedule() {
        clearTimeout(timer);
        if (document.visibilityState === 'hidden') return;
        timer = setTimeout(poll, idle > 15 ? SLOW : FAST);
    }

    function poll() {
        if (busy) return;
        busy = true;
        var stick = atBottom();
        var url = cfg.poll + '?after=' + newest + (since ? '&since=' + encodeURIComponent(since) : '');
        fetch(url, {credentials: 'same-origin', headers: {'Accept': 'application/json'}})
            .then(function (r) { return r.json(); })
            .then(function (answer) {
                if (answer.locked) { window.location.reload(); return; }
                var got = false;
                var moved = false;
                var heard = false;
                (answer.messages || []).forEach(function (m) {
                    var fresh = apply(m);
                    got = fresh || got;
                    if (fresh && !m.mine) heard = true;
                });
                if (heard && window.OlympSound) window.OlympSound.play('receive');
                (answer.changed || []).forEach(function (m) { moved = apply(m, true) || moved; });
                if (got || moved) layout();
                if (answer.now) since = answer.now;
                if (seen(+answer.delivered || 0, +answer.read || 0)) moved = true;
                if (setPresence(answer.presence)) moved = true;
                idle = got || moved ? 0 : idle + 1;
                if (got && stick) toBottom();
                showDown();
                if (got && window.OlympNotices) window.OlympNotices.poll();
            })
            .catch(function () { /* offline: try again later */ })
            .then(function () { busy = false; schedule(); });
    }

    /* ---------- talking to the server ---------- */

    function toast(text, kind) { if (UI && text) UI.toast(text, kind); }

    function post(url, fields) {
        var body = new FormData();
        Object.keys(fields || {}).forEach(function (key) {
            var value = fields[key];
            (Array.isArray(value) ? value : [value]).forEach(function (v) { body.append(key, v); });
        });
        return fetch(url, {method: 'POST', credentials: 'same-origin', body: body,
                           headers: {'X-CSRFToken': cfg.csrf, 'Accept': 'application/json'}})
            .then(function (r) { return r.json(); })
            .then(function (answer) {
                if (!answer || answer.ok === false) throw new Error(answer && answer.error || T.error);
                return answer;
            });
    }

    function at(url, id) { return String(url).replace(/0$/, String(id)); }

    function fail(e) { toast(e && e.message || T.error, 'error'); }

    /* ---------- the field: answer, edit ---------- */

    var form = document.getElementById('pm-form');
    var input = document.getElementById('pm-text');
    var error = document.getElementById('pm-error');
    var bar = document.getElementById('pm-bar');
    var barIcon = document.getElementById('pm-bar-icon');
    var barTitle = document.getElementById('pm-bar-title');
    var barText = document.getElementById('pm-bar-text');
    var barClose = document.getElementById('pm-bar-close');
    var replyField = document.getElementById('pm-reply-to');
    var mode = null;            // {kind: 'reply' | 'edit', id}

    function showError(text) {
        if (!error) return;
        error.textContent = text || '';
        error.hidden = !text;
    }

    function grow() {
        if (!input || !input.style) return;
        input.style.height = 'auto';
        input.style.height = Math.min(input.scrollHeight || 0, 140) + 'px';
    }

    function setMode(next) {
        var was = mode;
        mode = next;
        if (replyField) replyField.value = next && next.kind === 'reply' ? String(next.id) : '';
        if (!bar) return;
        bar.hidden = !next;
        if (!next) {
            if (was && was.kind === 'edit' && input) { input.value = ''; grow(); }
            return;
        }
        var m = data[next.id] || {};
        if (barIcon) barIcon.className = 'fa fa-' + (next.kind === 'edit' ? 'pencil' : 'reply') + ' pm-bar-icon';
        if (barTitle) barTitle.textContent = next.kind === 'edit' ? T.editing : (m.mine ? T.you : cfg.other);
        if (barText) barText.textContent = short(m.text, 90);
    }

    function focusInput(atEnd) {
        if (!input || !input.focus) return;
        input.focus();
        if (atEnd && input.setSelectionRange) input.setSelectionRange(input.value.length, input.value.length);
    }

    if (barClose) barClose.addEventListener('click', function () { setMode(null); focusInput(); });

    function send() {
        var text = input.value;
        if (!text.trim()) return;
        var button = form.querySelector('button[type=submit]');
        if (button) button.disabled = true;
        var job;
        if (mode && mode.kind === 'edit') {
            var id = mode.id;
            job = post(at(cfg.edit, id), {text: text}).then(function (answer) {
                if (apply(answer.message)) layout();
                setMode(null);
            });
        } else {
            var fields = {text: text};
            if (mode && mode.kind === 'reply') fields.reply_to = mode.id;
            job = post(cfg.send, fields).then(function (answer) {
                if (window.OlympSound) window.OlympSound.play('send');
                input.value = '';
                grow();
                setMode(null);
                if (apply(answer.message)) layout();
                toBottom();
                poll();
                if (window.OlympPm && window.OlympPm.refreshList) window.OlympPm.refreshList();
            });
        }
        return job.then(function () { showError(''); },
                        function (e) { showError(e && e.message || T.error); })
            .then(function () { if (button) button.disabled = false; focusInput(); });
    }

    if (form && input && window.fetch && window.FormData) {
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            send();
        });
        input.addEventListener('input', grow);
        // Enter sends, Shift+Enter makes a new line (on a computer; phones keep Enter for new lines).
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && mode) {
                e.preventDefault();
                setMode(null);
            } else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && window.matchMedia &&
                       window.matchMedia('(pointer: fine)').matches) {
                e.preventDefault();
                send();
            }
        });
    }

    /* ---------- the menu of a message ---------- */

    function editable(m, now) {
        return !!(m && m.mine && !m.deleted && m.edit_until && (now || Date.now()) < Date.parse(m.edit_until));
    }

    /* What the menu offers for a message, in order. */
    function itemsFor(m, now) {
        if (!m) return [];
        if (m.deleted) return [{act: 'delete_me', icon: 'trash-o', danger: true}];
        var items = [{act: 'reply', icon: 'reply'}, {act: 'copy', icon: 'files-o'}, {act: 'forward', icon: 'share'}];
        if (editable(m, now)) items.push({act: 'edit', icon: 'pencil'});
        items.push({act: 'delete_me', icon: 'trash-o', danger: true});
        if (m.mine) items.push({act: 'delete_all', icon: 'trash', danger: true});
        else if (!m.reported) items.push({act: 'report', icon: 'flag-o', danger: true});
        return items;
    }

    var menu = null;
    var picked = null;
    var openedAt = 0;

    function closeMenu() {
        if (!menu || menu.hidden) return;
        menu.hidden = true;
        if (picked) picked.classList.remove('pm-picked');
        picked = null;
    }

    function place(x, y, anchor) {
        var w = window.innerWidth || 0;
        var h = window.innerHeight || 0;
        var width = menu.offsetWidth || 200;
        var height = menu.offsetHeight || 0;
        var left, top;
        if (anchor) {
            var r = anchor.getBoundingClientRect();
            left = anchor.classList.contains('pm-mine') ? r.right - width : r.left;
            top = r.bottom + 6;
            if (top + height > h - 8) top = r.top - height - 6;
        } else {
            left = x;
            top = y;
            if (left + width > w - 8) left = x - width;
            if (top + height > h - 8) top = y - height;
        }
        left = Math.max(8, Math.min(left, w - width - 8));
        top = Math.max(8, Math.min(top, h - height - 8));
        menu.style.left = left + 'px';
        menu.style.top = top + 'px';
    }

    function openMenu(box, x, y, byTouch) {
        var m = data[idOf(box)];
        var items = itemsFor(m);
        if (!items.length) return;
        if (!menu) {
            menu = el('div', 'pm-ctx');
            menu.setAttribute('role', 'menu');
            menu.hidden = true;
            document.body.appendChild(menu);
            menu.addEventListener('click', function (e) {
                var b = e.target.closest ? e.target.closest('button') : null;
                if (!b || !picked) return;
                var target = data[idOf(picked)];
                closeMenu();
                act(b.getAttribute('data-act'), target);
            });
            menu.addEventListener('keydown', function (e) {
                var list = menu.querySelectorAll('button');
                var i = Array.prototype.indexOf.call(list, document.activeElement);
                if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    e.preventDefault();
                    i = (i + (e.key === 'ArrowDown' ? 1 : list.length - 1)) % list.length;
                    if (list[i]) list[i].focus();
                } else if (e.key === 'Tab') {
                    closeMenu();
                }
            });
        }
        closeMenu();
        while (menu.firstChild) menu.removeChild(menu.firstChild);
        items.forEach(function (item) {
            var b = el('button', item.danger ? 'pm-danger' : '');
            b.type = 'button';
            b.setAttribute('role', 'menuitem');
            b.setAttribute('data-act', item.act);
            b.appendChild(icon(item.icon));
            b.appendChild(el('span', null, T[item.act]));
            menu.appendChild(b);
        });
        picked = box;
        openedAt = Date.now();
        box.classList.add('pm-picked');
        menu.hidden = false;
        place(x, y, byTouch || x == null ? box : null);
        var first = menu.querySelector('button');
        if (first && !byTouch && first.focus) first.focus();
    }

    var api = {itemsFor: itemsFor, editable: editable, apply: apply, layout: layout, openMenu: openMenu,
               closeMenu: closeMenu, act: null, setMode: setMode, mode: function () { return mode; },
               menu: function () { return menu; }, data: data, send: send, poll: poll};
    window.OlympPmDialog = api;

    /* ---------- what the items do ---------- */

    function copy(text) {
        var done = function () { toast(T.copied, 'success'); };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            return navigator.clipboard.writeText(text).then(done, function () { copyOld(text) && done(); });
        }
        if (copyOld(text)) done();
        return Promise.resolve();
    }

    function copyOld(text) {
        var area = el('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        var ok = false;
        try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
        document.body.removeChild(area);
        return ok;
    }

    function ask(text, yes) {
        return UI ? UI.confirm(text, {yes: yes}) : Promise.resolve(false);
    }

    function changed(answer) { if (apply(answer.message)) layout(); }

    function act(what, m) {
        if (!m) return null;
        switch (what) {
            case 'reply':
                setMode({kind: 'reply', id: m.id});
                focusInput();
                return null;
            case 'edit':
                setMode({kind: 'edit', id: m.id});
                input.value = m.text;
                grow();
                focusInput(true);
                return null;
            case 'copy':
                return copy(m.text);
            case 'forward':
                return forwardTo(m);
            case 'delete_me':
            case 'delete_all':
                return ask(what === 'delete_me' ? T.ask_delete_me : T.ask_delete_all, T['delete']).then(function (yes) {
                    if (!yes) return null;
                    if (mode && mode.id === m.id) setMode(null);
                    return post(at(cfg.remove, m.id), what === 'delete_all' ? {everyone: '1'} : {})
                        .then(changed, fail);
                });
            case 'report':
                return ask(T.ask_report, T.send_report).then(function (yes) {
                    if (!yes) return null;
                    return post(at(cfg.report, m.id), {}).then(function () {
                        m.reported = true;
                        toast(T.reported, 'success');
                    }, fail);
                });
        }
        return null;
    }
    api.act = act;

    /* Forwarding: whom to, from the list of dialogs, with a search over the names. */
    function people() {
        var rows = document.querySelectorAll('#pm-list .pm-dialog');
        var list = [];
        for (var i = 0; i < rows.length; i++) {
            var img = rows[i].querySelector('img');
            list.push({user: rows[i].getAttribute('data-user'), name: rows[i].getAttribute('data-name') || '',
                       avatar: img ? img.getAttribute('src') : ''});
        }
        return list;
    }

    var MAX_FORWARD = 5;

    function forwardTo(m) {
        var list = people();
        var backdrop = el('div', 'ui-backdrop');
        var box = el('form', 'ui-modal pm-fwd-modal');
        box.setAttribute('role', 'dialog');
        box.setAttribute('aria-modal', 'true');
        box.noValidate = true;
        var title = el('div', 'ui-modal-text', T.forward_to);
        var search = el('input', 'ui-field');
        search.type = 'search';
        search.placeholder = T.search;
        search.setAttribute('aria-label', T.search);
        search.setAttribute('autocomplete', 'off');
        var ul = el('ul', 'pm-fwd-list');
        var none = el('p', 'pm-fwd-none', T.nobody);
        none.hidden = list.length > 0;
        var buttons = el('div', 'ui-modal-buttons');
        var no = el('button', 'ui-btn ui-no', T.cancel);
        no.type = 'button';
        var yes = el('button', 'ui-btn ui-yes', T.forward);
        yes.type = 'submit';
        yes.disabled = true;
        buttons.appendChild(no);
        buttons.appendChild(yes);

        var boxes = [];
        list.forEach(function (p) {
            var li = el('li');
            li.setAttribute('data-user', p.user);
            li.setAttribute('data-name', p.name);
            var label = el('label', 'pm-fwd-row');
            var check = el('input');
            check.type = 'checkbox';
            check.value = p.user;
            var img = el('img', 'pm-avatar');
            img.setAttribute('alt', '');
            if (p.avatar) img.setAttribute('src', p.avatar);
            var who = el('span', 'pm-fwd-who');
            who.appendChild(el('b', null, p.user));
            if (p.name) who.appendChild(el('small', null, p.name));
            label.appendChild(check);
            label.appendChild(img);
            label.appendChild(who);
            li.appendChild(label);
            ul.appendChild(li);
            boxes.push({li: li, check: check});
        });

        function chosen() { return boxes.filter(function (b) { return b.check.checked; }).map(function (b) { return b.check.value; }); }

        function update() {
            var n = chosen().length;
            yes.disabled = !n;
            boxes.forEach(function (b) { b.check.disabled = !b.check.checked && n >= MAX_FORWARD; });
        }

        search.addEventListener('input', function () {
            var q = search.value.trim();
            var shown = 0;
            boxes.forEach(function (b) {
                var ok = PM.matches ? PM.matches(q, b.li) : true;
                b.li.hidden = !ok;
                if (ok) shown++;
            });
            none.hidden = shown > 0;
        });
        ul.addEventListener('change', update);

        box.appendChild(title);
        if (list.length > 6) box.appendChild(search);
        box.appendChild(ul);
        box.appendChild(none);
        box.appendChild(buttons);
        backdrop.appendChild(box);
        document.body.appendChild(backdrop);
        document.documentElement.classList.add('ui-modal-open');

        var last = document.activeElement;
        function finish() {
            document.removeEventListener('keydown', onKey, true);
            if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
            if (!document.querySelector('.ui-backdrop')) document.documentElement.classList.remove('ui-modal-open');
            if (last && last.focus) last.focus();
        }
        function onKey(e) {
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(); }
        }
        document.addEventListener('keydown', onKey, true);
        no.addEventListener('click', finish);
        backdrop.addEventListener('mousedown', function (e) { if (e.target === backdrop) finish(); });

        var sending = new Promise(function (resolve) {
            box.addEventListener('submit', function (e) {
                e.preventDefault();
                var to = chosen();
                if (!to.length) return;
                yes.disabled = true;
                post(at(cfg.forward, m.id), {to: to}).then(function (answer) {
                    finish();
                    var failed = answer.failed || {};
                    var names = Object.keys(failed);
                    if (names.length) {
                        toast(names.map(function (n) { return n + ': ' + failed[n]; }).join('\n'), 'error');
                    } else {
                        toast(T.forwarded_to, 'success');
                    }
                    if ((answer.sent || []).indexOf(cfg.other) >= 0) poll();
                    if (window.OlympPm && window.OlympPm.refreshList) window.OlympPm.refreshList();
                    resolve(answer);
                }, function (err) {
                    update();
                    fail(err);
                    resolve(null);
                });
            });
        });
        var first = list.length > 6 ? search : (boxes[0] && boxes[0].check);
        if (first && first.focus) first.focus();
        api.forwarding = {box: box, finish: finish, sending: sending};
        return sending;
    }

    /* ---------- opening the menu ---------- */

    var press = null;           // a finger on a message
    var pressedAt = 0;

    function messageOf(target) { return target && target.closest ? target.closest('.pm-msg') : null; }

    chat.addEventListener('contextmenu', function (e) {
        var box = messageOf(e.target);
        if (!box) return;
        e.preventDefault();
        if (Date.now() - pressedAt < 800) return;   // the long press opened it already
        openMenu(box, e.clientX, e.clientY, false);
    });

    chat.addEventListener('touchstart', function (e) {
        var box = messageOf(e.target);
        if (!box || !e.touches || e.touches.length !== 1) { press = null; return; }
        var t = e.touches[0];
        press = {box: box, x: t.clientX, y: t.clientY, timer: setTimeout(function () {
            pressedAt = Date.now();
            press = null;
            if (navigator.vibrate) { try { navigator.vibrate(12); } catch (err) { /* not allowed */ } }
            openMenu(box, null, null, true);
        }, HOLD)};
    }, {passive: true});

    function release() { if (press) { clearTimeout(press.timer); press = null; } }

    chat.addEventListener('touchmove', function (e) {
        if (!press || !e.touches || !e.touches[0]) return;
        var t = e.touches[0];
        if (Math.abs(t.clientX - press.x) > MOVE || Math.abs(t.clientY - press.y) > MOVE) release();
    }, {passive: true});
    chat.addEventListener('touchend', release);
    chat.addEventListener('touchcancel', release);

    chat.addEventListener('click', function (e) {
        if (Date.now() - pressedAt < 800) { e.preventDefault(); return; }
        var more = e.target.closest ? e.target.closest('.pm-more') : null;
        if (more) {
            e.stopPropagation();
            openMenu(messageOf(more), null, null, false);
            return;
        }
        var quote = e.target.closest ? e.target.closest('.pm-quote') : null;
        if (quote) {
            var target = boxOf(quote.getAttribute('data-to'));
            if (target) {
                if (target.scrollIntoView) target.scrollIntoView({block: 'center', behavior: 'smooth'});
                target.classList.add('pm-flash');
                setTimeout(function () { target.classList.remove('pm-flash'); }, 1400);
            }
        }
    });

    document.addEventListener('mousedown', function (e) {
        // Not the mouse events a phone makes up after the long press itself.
        if (Date.now() - pressedAt < 800) return;
        if (menu && !menu.hidden && !menu.contains(e.target)) closeMenu();
    });
    document.addEventListener('touchstart', function (e) {
        if (menu && !menu.hidden && !menu.contains(e.target)) closeMenu();
    }, {passive: true});
    window.addEventListener('resize', closeMenu);

    /* The ⋮ menu of the header: opens under the button, closes on a choice, a click elsewhere or Escape. */
    var menuBtn = document.getElementById('pm-menu-btn');
    var headMenu = document.getElementById('pm-menu-list');

    function setHeadMenu(open) {
        if (!menuBtn || !headMenu) return;
        headMenu.hidden = !open;
        menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) {
            var first = headMenu.querySelector('[role="menuitem"]');
            if (first && first.focus) first.focus();
        }
    }

    if (menuBtn && headMenu) {
        menuBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            setHeadMenu(headMenu.hidden);
        });
        headMenu.addEventListener('click', function (e) {
            e.stopPropagation();
            setTimeout(function () { setHeadMenu(false); }, 0);
        });
        document.addEventListener('click', function () { if (!headMenu.hidden) setHeadMenu(false); });
    }

    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape') return;
        if (menu && !menu.hidden) {
            closeMenu();
        } else if (headMenu && !headMenu.hidden) {
            setHeadMenu(false);
            if (menuBtn.focus) menuBtn.focus();
        }
    });

    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') { idle = 0; poll(); } else { clearTimeout(timer); }
    });
    // The dialog brought back by the browser (back button, the app coming back): news since then, at once.
    window.addEventListener('pageshow', function (e) { if (e.persisted) { idle = 0; busy = false; poll(); } });

    (cfg.chat || []).forEach(function (m) { apply(m); });
    layout();
    toBottom();
    schedule();
})(window, document);
