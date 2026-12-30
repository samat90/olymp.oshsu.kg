/* «Мои компьютеры»: groups as tabs (folders of computers, drag a computer onto a tab to move it), the grid of the
 * open group, actions on the selected computers (or on all shown when none is selected).
 * Only the open group is loaded: its state every 2 s, and the page tells the site every 10 s which group is open,
 * so only its computers poll fast and send small screenshots (klass/PROTOCOL.md). */
(function () {
    'use strict';
    var cfg = window.OLYMP_PC;
    if (!cfg) return;
    var t = cfg.t;
    var $ = function (id) { return document.getElementById(id); };
    var grid = $('pc-grid'), groupsBox = $('pc-groups'), search = $('pc-search'), count = $('pc-count');
    var status = $('pc-status'), compose = $('pc-compose'), text = $('pc-text');
    var target = $('pc-target'), fileInput = $('pc-file');
    var data = {computers: [], groups: [], none: {total: 0, online: 0}, total: 0, online: 0};
    var selected = {};
    var roomKey = 'pc-room:' + (cfg.owner || '');
    var room = 'all';        // 'all', 'none' (without a group) or a group id as text
    try { room = localStorage.getItem(roomKey) || 'all'; } catch (e) {}
    var dragging = null;     // ids of computers being dragged
    var composing = null;    // 'message' | 'clipboard' | 'move'

    function query(url, extra) {
        var params = [];
        if (cfg.owner) params.push('owner=' + encodeURIComponent(cfg.owner));
        if (extra) params.push(extra);
        return params.length ? url + (url.indexOf('?') < 0 ? '?' : '&') + params.join('&') : url;
    }

    function post(url, body, json) {
        var headers = {'X-CSRFToken': cfg.csrf, 'Accept': 'application/json'};
        if (json) headers['Content-Type'] = 'application/json';
        return fetch(url, {method: 'POST', credentials: 'same-origin', headers: headers,
                           body: json ? JSON.stringify(body) : body})
            .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw j; return j; }); });
    }

    function say(message, bad) {
        status.textContent = message;
        status.className = 'pc-status' + (bad ? ' st-bad' : ' st-ok');
        clearTimeout(say.timer);
        say.timer = setTimeout(function () { status.textContent = ''; }, 4000);
    }

    function visible() {
        var q = search.value.trim().toLowerCase();
        return data.computers.filter(function (c) {
            if (!q) return true;
            return (c.name + ' ' + c.user).toLowerCase().indexOf(q) >= 0;
        });
    }

    function chosen() {
        var ids = Object.keys(selected).map(Number).filter(function (id) {
            return data.computers.some(function (c) { return c.id === id; });
        });
        return ids.length ? ids : visible().map(function (c) { return c.id; });
    }

    function el(tag, cls, content) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (content != null) node.textContent = content;
        return node;
    }

    function tab(key, name, counts) {
        var on = key === room;
        var b = el('button', 'pc-tab' + (on ? ' pc-tab-on' : ''));
        b.type = 'button';
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        b.dataset.room = key;
        b.appendChild(el('span', '', name));
        if (counts && counts.shared) {
            b.appendChild(el('span', 'pc-tab-shared', t.shared));
            b.title = t.owner + ': ' + counts.owner;
        }
        if (counts) b.appendChild(el('span', 'pc-tab-count', counts.online + '/' + counts.total));
        b.onclick = function () { openRoom(key); };
        var group = data.groups.filter(function (g) { return String(g.id) === key; })[0] || null;
        bindMenu(b, function () { return roomMenu(key, group); });
        if (key !== 'all' && !(group && group.shared)) {
            b.ondragover = function (e) {
                if (!dragging) return;
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                b.classList.add('pc-tab-drop');
            };
            b.ondragleave = function () { b.classList.remove('pc-tab-drop'); };
            b.ondrop = function (e) {
                e.preventDefault();
                b.classList.remove('pc-tab-drop');
                var ids = dragging;
                dragging = null;
                if (ids && ids.length) act('move', {to: key}, ids).then(function () { selected = {}; });
            };
        }
        return b;
    }

    function renderGroups() {
        groupsBox.textContent = '';
        groupsBox.appendChild(tab('all', t.all, {online: data.online, total: data.total}));
        data.groups.forEach(function (g) {
            var b = tab(String(g.id), g.name, g);
            if (!g.shared) b.ondblclick = function () { editGroup(g); };
            groupsBox.appendChild(b);
        });
        if (data.none.total || room === 'none' || dragging) groupsBox.appendChild(tab('none', t.noGroup, data.none));
        var add = el('button', 'pc-tab pc-tab-add', '+');
        add.type = 'button';
        add.title = t.newRoom;
        add.setAttribute('aria-label', t.newRoom);
        add.onclick = function () { editGroup(null); };
        groupsBox.appendChild(add);
    }

    function currentRoom() {
        return data.groups.filter(function (g) { return String(g.id) === room; })[0] || null;
    }

    function openRoom(key) {
        if (key === room) return;
        leave();
        room = key;
        selected = {};
        try { localStorage.setItem(roomKey, room); } catch (e) {}
        data = Object.assign({}, data, {computers: []});
        render();
        watch();
        load();
    }

    /* Renaming in place: the name turns into a field; Enter or leaving the field saves, Esc cancels.
     * While a field is open the 2-second refresh does not redraw the page under it. */
    var editing = null;

    function inlineEdit(holder, value, placeholder, max, save) {
        if (editing) editing.cancel();
        var input = el('input', 'pc-inline st-input');
        input.type = 'text';
        input.value = value || '';
        input.placeholder = placeholder;
        input.maxLength = max;
        input.setAttribute('aria-label', placeholder);
        var old = Array.prototype.slice.call(holder.childNodes);
        holder.textContent = '';
        holder.appendChild(input);
        var done = false;
        function finish(keep) {
            if (done) return;
            done = true;
            editing = null;
            var name = input.value.trim();
            if (keep && name && name !== (value || '')) {
                save(name);
            } else {
                holder.textContent = '';
                old.forEach(function (n) { holder.appendChild(n); });
            }
            render();
        }
        editing = {cancel: function () { finish(false); }};
        input.onkeydown = function (e) {
            e.stopPropagation();
            if (e.key === 'Enter') { e.preventDefault(); finish(true); }
            else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
        };
        input.onblur = function () { finish(true); };
        input.onclick = function (e) { e.stopPropagation(); };
        input.ondblclick = function (e) { e.stopPropagation(); };
        input.focus();
        input.select();
        return input;
    }

    function saveGroup(g, name) {
        var form = new FormData();
        if (cfg.owner) form.append('owner', cfg.owner);
        if (g) form.append('id', g.id);
        form.append('name', name);
        post(cfg.group, form).then(function (j) {
            if (!g && j.id) {
                room = String(j.id);
                try { localStorage.setItem(roomKey, room); } catch (e) {}
                watch();
            }
            return load();
        }, function (e) { say(e.error || t.error, true); });
    }

    function editGroup(g) {
        // The tab is a button, and a field cannot be inside one: a field takes the tab's place.
        var old = g ? groupsBox.querySelector('[data-room="' + g.id + '"]') : null;
        var holder = el('span', 'pc-tab pc-tab-new');
        groupsBox.insertBefore(holder, old || groupsBox.querySelector('.pc-tab-add'));
        if (old) old.hidden = true;
        inlineEdit(holder, g ? g.name : '', t.groupName, 60, function (name) { saveGroup(g, name); });
    }

    function tile(c) {
        var node = el('div', 'pc-tile' + (selected[c.id] ? ' pc-tile-on' : '') + (c.online ? '' : ' pc-tile-off'));
        node.dataset.id = c.id;
        node.tabIndex = 0;
        node.setAttribute('role', 'button');
        node.setAttribute('aria-pressed', selected[c.id] ? 'true' : 'false');
        var shot = el('div', 'pc-shot');
        if (c.locked) shot.appendChild(el('span', 'pc-lock', t.locked));
        else if (c.online && c.thumb) {
            var img = new Image();
            img.alt = '';
            img.src = cfg.thumb.replace('/0/', '/' + c.id + '/') + '?v=' + c.thumb;
            shot.appendChild(img);
        }
        node.appendChild(shot);
        var row = el('div', 'pc-row');
        row.appendChild(el('span', 'pc-dot ' + (!c.online ? 'pc-dot-off' : c.locked ? 'pc-dot-lock' : 'pc-dot-on')));
        row.appendChild(el('b', 'pc-name', c.name));
        row.appendChild(el('span', 'st-spacer'));
        row.appendChild(el('span', 'st-muted st-small pc-who', who(c)));
        node.appendChild(row);
        var version = versionNote(c);
        if (version) node.appendChild(el('div', 'st-small pc-ver' + (c.update === 'manual' || c.update_error ? ' st-bad' : ' st-muted'), version));
        node.onclick = function () { toggle(c.id); };
        node.ondblclick = function () { location.href = query(cfg.open.replace('/0/', '/' + c.id + '/')); };
        node.onkeydown = function (e) {
            if (e.key === 'F2' && c.mine !== false) { e.preventDefault(); renameComputer(c); }
            else if (e.key === 'Enter') location.href = query(cfg.open.replace('/0/', '/' + c.id + '/'));
            else if (e.key === ' ') { e.preventDefault(); toggle(c.id); }
        };
        bindMenu(node, function () { return computerMenu(c); });
        node.draggable = c.mine !== false;
        node.ondragstart = function (e) {
            dragging = selected[c.id] ? Object.keys(selected).map(Number) : [c.id];
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', dragging.join(','));
            node.classList.add('pc-tile-drag');
            renderGroups();
        };
        node.ondragend = function () {
            node.classList.remove('pc-tile-drag');
            setTimeout(function () { dragging = null; renderGroups(); }, 0);
        };
        node.ondragover = function (e) { if (!dragging) e.preventDefault(); };
        node.ondrop = function (e) {
            e.preventDefault();
            if (!dragging && e.dataTransfer.files.length) sendFile(e.dataTransfer.files[0], [c.id]);
        };
        return node;
    }

    function versionNote(c) {
        if (c.update === 'manual') return t.reinstall.replace('%s', c.version);
        if (c.update && c.update_error) return t.updateFailed + ': ' + c.update_error;
        if (c.update) return t.updating.replace('%s', c.version);
        return '';
    }

    function who(c) {
        if (!c.online) return t.offline;
        if (c.live_by) return t.watching + ' ' + c.live_by;
        if (c.locked) return c.locked_by ? t.lockedBy + ' ' + c.locked_by : t.locked;
        return c.user || t.nobody;
    }

    function toggle(id) {
        if (selected[id]) delete selected[id]; else selected[id] = true;
        render();
    }

    function render() {
        if (editing) return;
        renderGroups();
        var list = visible();
        grid.textContent = '';
        if (!list.length) {
            grid.appendChild(el('div', 'st-panel st-empty', search.value.trim() ? t.nothing : t.empty));
        }
        list.forEach(function (c) { grid.appendChild(tile(c)); });
        var picked = Object.keys(selected).length;
        var online = data.computers.filter(function (c) { return c.online; }).length;
        count.textContent = picked ? picked + ' ' + t.selected : online + ' ' + t.online + ' / ' + data.computers.length;
    }

    function load() {
        var asked = room;
        return fetch(query(cfg.state, 'room=' + encodeURIComponent(room)),
                     {credentials: 'same-origin', headers: {'Accept': 'application/json'}})
            .then(function (r) { return r.json(); })
            .then(function (j) {
                if (asked !== room) return;      // another group was opened meanwhile
                if (!j || !Array.isArray(j.computers) || !Array.isArray(j.groups)) return;   // an error answer
                data = j;
                if (j.room !== room) {
                    room = j.room;
                    try { localStorage.setItem(roomKey, room); } catch (e) {}
                }
                render();
            }, function () {});
    }

    function act(action, extra, ids) {
        var body = {action: action, ids: ids || chosen(), owner: cfg.owner || ''};
        for (var k in extra || {}) body[k] = extra[k];
        return post(cfg.action, body, true).then(function () {
            say(t.sent);
            return load();
        }, function (e) { say((e && e.error) || t.error, true); });
    }

    function sendFile(file, ids) {
        var form = new FormData();
        form.append('file', file);
        (ids || chosen()).forEach(function (id) { form.append('ids', id); });
        if (cfg.owner) form.append('owner', cfg.owner);
        say('…');
        post(cfg.file, form).then(function () { say(t.sent); }, function (e) { say((e && e.error) || t.error, true); });
    }

    function openCompose(kind) {
        composing = kind;
        compose.hidden = false;
        text.hidden = kind === 'move';
        target.hidden = kind !== 'move';
        $('pc-full-row').hidden = kind !== 'message';
        text.placeholder = kind === 'clipboard' ? t.clipboardPh : t.messagePh;
        if (kind === 'move') {
            target.textContent = '';
            [{id: 'none', name: t.noGroup}].concat(data.groups).forEach(function (g) {
                var o = el('option', '', g.name);
                o.value = g.id;
                target.appendChild(o);
            });
            target.focus();
        } else {
            text.value = '';
            text.focus();
        }
    }

    compose.onsubmit = function (e) {
        e.preventDefault();
        var kind = composing;
        var done = function () { compose.hidden = true; composing = null; };
        if (kind === 'move') act('move', {to: target.value}).then(done);
        else if (text.value.trim()) act(kind, {text: text.value, full: $('pc-full').checked}).then(done);
    };
    $('pc-cancel').onclick = function () { compose.hidden = true; composing = null; };

    // ---- the menu of the right mouse button (a long press on a phone, the Menu key or Shift+F10) ----

    var ctx = el('div', 'pc-ctx');
    ctx.setAttribute('role', 'menu');
    ctx.hidden = true;
    document.body.appendChild(ctx);

    function closeMenu() {
        ctx.hidden = true;
        ctx.textContent = '';
    }

    function openMenu(items, x, y) {
        ctx.textContent = '';
        items.forEach(function (it) {
            if (!it) return;
            if (it === '-') {
                if (ctx.lastChild && ctx.lastChild.className !== 'pc-ctx-sep') ctx.appendChild(el('div', 'pc-ctx-sep'));
                return;
            }
            var b = el('button', 'pc-ctx-item' + (it.danger ? ' pc-ctx-danger' : ''), it.label);
            b.type = 'button';
            b.setAttribute('role', 'menuitem');
            b.onclick = function () { closeMenu(); it.run(); };
            ctx.appendChild(b);
        });
        ctx.hidden = false;
        var w = ctx.offsetWidth || 240, h = ctx.offsetHeight || 320;
        var vw = window.innerWidth || 1024, vh = window.innerHeight || 768;
        ctx.style.left = Math.max(4, Math.min(x, vw - w - 4)) + 'px';
        ctx.style.top = Math.max(4, Math.min(y, vh - h - 4)) + 'px';
        var first = ctx.querySelector ? ctx.querySelector('.pc-ctx-item') : null;
        if (first) first.focus();
    }

    ctx.addEventListener('keydown', function (e) {
        var items = Array.prototype.slice.call(ctx.querySelectorAll('.pc-ctx-item'));
        var i = items.indexOf(document.activeElement);
        if (e.key === 'Escape') { e.preventDefault(); closeMenu(); }
        else if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    });
    document.addEventListener('mousedown', function (e) { if (!ctx.hidden && !ctx.contains(e.target)) closeMenu(); });
    document.addEventListener('touchstart', function (e) { if (!ctx.hidden && !ctx.contains(e.target)) closeMenu(); });
    window.addEventListener('resize', closeMenu);
    window.addEventListener('scroll', closeMenu, true);

    /* Right click, the Menu key, or a press held half a second on a touch screen. */
    function bindMenu(node, build, skip) {
        node.addEventListener('contextmenu', function (e) {
            if (skip && skip(e)) return;
            e.preventDefault();
            e.stopPropagation();
            var x = e.clientX, y = e.clientY;
            if (!x && !y && node.getBoundingClientRect) {
                var r = node.getBoundingClientRect();
                x = r.left + 12;
                y = r.top + 12;
            }
            openMenu(build(), x, y);
        });
        var timer = null, held = false;
        node.addEventListener('touchstart', function (e) {
            held = false;
            if (skip && skip(e)) return;
            var touch = e.touches && e.touches[0];
            timer = setTimeout(function () {
                held = true;
                openMenu(build(), touch ? touch.clientX : 20, touch ? touch.clientY : 20);
            }, 550);
        }, {passive: true});
        var cancel = function () { clearTimeout(timer); };
        node.addEventListener('touchmove', cancel, {passive: true});
        node.addEventListener('touchend', function (e) {
            cancel();
            if (held) { e.preventDefault(); held = false; }
        });
    }

    function many(label) {
        var n = Object.keys(selected).length;
        return n > 1 ? label + ' (' + n + ')' : label;
    }

    function computerMenu(c) {
        if (!selected[c.id]) {
            selected = {};
            selected[c.id] = true;
            render();
        }
        var one = Object.keys(selected).length === 1;
        var mine = c.mine !== false;
        return [
            one && {label: t.open, run: function () { location.href = query(cfg.open.replace('/0/', '/' + c.id + '/')); }},
            '-',
            {label: many(t.lock), run: function () { act('lock'); }},
            {label: many(t.unlock), run: function () { act('unlock'); }},
            '-',
        ].concat(powerItems(false), [
            '-',
            {label: t.messageDots, run: function () { openCompose('message'); }},
            {label: t.fileDots, run: function () { fileInput.click(); }},
            {label: t.clipboardDots, run: function () { openCompose('clipboard'); }},
            '-',
            mine && {label: t.moveDots, run: function () { openCompose('move'); }},
            mine && one && {label: t.renameItem, run: function () { renameComputer(c); }},
            mine && {label: many(t.deleteItem), danger: true, run: function () {
                window.OlympUI.confirm(t.confirmDelete, {yes: t.deleteRoom}).then(function (yes) {
                    if (yes) act('delete').then(function () { selected = {}; render(); });
                });
            }},
        ]);
    }

    // ---- power: «Выключить», «Перезагрузить» through the program, «Включить» through a neighbour that is on ----

    function chosenComputers() {
        var ids = chosen();
        return data.computers.filter(function (c) { return ids.indexOf(c.id) >= 0; });
    }

    function power(kind) {
        var question = kind === 'shutdown' ? t.confirmShutdown : t.confirmRestart;
        window.OlympUI.confirm(question, {yes: kind === 'shutdown' ? t.shutdown : t.restart}).then(function (yes) {
            if (yes) act(kind);
        });
    }

    function wake() {
        post(cfg.action, {action: 'wake', ids: chosen(), owner: cfg.owner || ''}, true).then(function (j) {
            var missed = (j && j.nopath) || [];
            if (missed.length) say(t.noWake + ' ' + missed.join(', '), true);
            else say(t.waking);
        }, function (e) { say((e && e.error) || t.error, true); });
    }

    function powerItems(all) {
        var list = chosenComputers();
        var on = list.some(function (c) { return c.online; }), off = list.some(function (c) { return !c.online; });
        return [
            on && {label: all ? t.restartAll : many(t.restart), run: function () { power('restart'); }},
            on && {label: all ? t.shutdownAll : many(t.shutdown), danger: true, run: function () { power('shutdown'); }},
            off && {label: all ? t.wakeAll : many(t.wake), run: wake},
        ];
    }

    function renameComputer(c) {
        var card = grid.querySelector('.pc-tile[data-id="' + c.id + '"]');
        var node = card && card.querySelector('.pc-name');
        if (!node) return;
        card.draggable = false;
        inlineEdit(node, c.name, t.rename, 64, function (name) {
            c.name = name;
            act('rename', {name: name}, [c.id]);
        });
    }

    // ---- «Доступ»: which teachers may use a group ----

    var sharePanel = $('pc-share');

    function openShare(g) {
        if (!sharePanel) return;
        sharePanel.hidden = false;
        var list = $('pc-share-list'), input = $('pc-share-user');
        $('pc-share-title').textContent = t.accessTo + ' «' + g.name + '»';
        function draw(share) {
            list.textContent = '';
            if (!share.length) list.appendChild(el('div', 'st-muted st-small', t.nobodyShared));
            share.forEach(function (p) {
                var row = el('div', 'pc-share-row');
                row.appendChild(el('span', '', p.name));
                row.appendChild(el('span', 'st-muted st-small', p.username));
                row.appendChild(el('span', 'st-spacer'));
                var remove = el('button', 'st-btn st-btn-sm', t.removeAccess);
                remove.type = 'button';
                remove.onclick = function () { send({username: p.username, remove: '1'}); };
                row.appendChild(remove);
                list.appendChild(row);
            });
        }
        function send(extra) {
            var form = new FormData();
            if (cfg.owner) form.append('owner', cfg.owner);
            form.append('id', g.id);
            for (var k in extra) form.append(k, extra[k]);
            return post(cfg.share, form).then(function (j) {
                g.share = j.share;
                draw(j.share);
                input.value = '';
                load();
            }, function (e) { say((e && e.error) || t.error, true); });
        }
        draw(g.share || []);
        $('pc-share-form').onsubmit = function (e) {
            e.preventDefault();
            if (input.value.trim()) send({username: input.value.trim()});
        };
        $('pc-share-close').onclick = function () { sharePanel.hidden = true; };
        input.focus();
    }

    function deleteRoom(g) {
        window.OlympUI.confirm(t.deleteGroup, {yes: t.deleteRoom}).then(function (yes) {
            if (yes) removeRoom(g);
        });
    }

    function removeRoom(g) {
        var form = new FormData();
        if (cfg.owner) form.append('owner', cfg.owner);
        form.append('id', g.id);
        form.append('delete', '1');
        post(cfg.group, form).then(function () {
            if (room === String(g.id)) openRoom('all'); else load();
        }, function (e) { say(e.error || t.error, true); });
    }

    function roomMenu(key, g) {
        return [
            key !== room && {label: t.open, run: function () { openRoom(key); }},
            g && !g.shared && {label: t.access, run: function () { openShare(g); }},
            g && !g.shared && {label: t.renameRoom, run: function () { editGroup(g); }},
            g && !g.shared && {label: t.deleteRoom, danger: true, run: function () { deleteRoom(g); }},
            !g && {label: t.newRoom, run: function () { editGroup(null); }},
        ];
    }

    function spaceMenu() {
        if (Object.keys(selected).length) {
            selected = {};
            render();
        }
        return [
            {label: t.lockAll, run: function () { act('lock'); }},
            {label: t.unlockAll, run: function () { act('unlock'); }},
            '-',
        ].concat(powerItems(true), [
            '-',
            {label: t.messageAll, run: function () { openCompose('message'); }},
            {label: t.fileAll, run: function () { fileInput.click(); }},
            {label: t.clipboardAll, run: function () { openCompose('clipboard'); }},
            '-',
            {label: t.newRoom, run: function () { editGroup(null); }},
        ]);
    }

    bindMenu(grid, spaceMenu, function (e) { return e.target && e.target.closest && e.target.closest('.pc-tile'); });

    fileInput.onchange = function () {
        if (fileInput.files.length) sendFile(fileInput.files[0]);
        fileInput.value = '';
    };
    search.oninput = render;

    var codeButton = $('pc-code-new');
    if (codeButton) codeButton.onclick = function () {
        post(codeButton.dataset.url, new FormData()).then(function (j) { $('pc-code').textContent = j.code; });
    };

    function watch() {
        var form = new FormData();
        if (cfg.owner) form.append('owner', cfg.owner);
        form.append('room', room);
        post(cfg.watch, form).catch(function () {});
    }

    watch();
    load();
    setInterval(function () { if (!document.hidden) watch(); }, 10000);
    setInterval(function () { if (!document.hidden) load(); }, 2000);
    /* Leaving the page or hiding it: the computers go back to the rare poll at once, not 30 s later. */
    function leave() {
        var form = new FormData();
        form.append('csrfmiddlewaretoken', cfg.csrf);
        if (cfg.owner) form.append('owner', cfg.owner);
        form.append('room', room);
        form.append('leave', '1');
        // A browser without sendBeacon simply stops saying the page is open: the same happens 30 s later.
        if (typeof navigator !== 'undefined' && navigator.sendBeacon) navigator.sendBeacon(cfg.watch, form);
    }

    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) { watch(); load(); } else leave();
    });
    window.addEventListener('pagehide', leave);
})();
