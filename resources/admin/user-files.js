/* The admin explorer of users' compiler files. Texts from users reach the page only through textContent. */
(function () {
    'use strict';

    var root = document.querySelector('.ufx');
    if (!root) return;
    var config = JSON.parse(document.getElementById('ufx-config').textContent);
    var S = config.strings;
    var may = config.perms;
    var csrf = root.querySelector('input[name=csrfmiddlewaretoken]').value;
    var itemBase = root.dataset.item.replace(/0\/$/, '');
    var MAX_SELECTION = 500;

    var $ = function (id) { return document.getElementById(id); };
    var rows = $('ufx-rows'), view = $('ufx-view'), ask = $('ufx-ask');
    var state = {folder: null, owner: '', offset: 0, more: false, busy: false, serial: 0};
    var selected = {};

    function el(tag, props, children) {
        var node = document.createElement(tag);
        Object.keys(props || {}).forEach(function (key) {
            if (key === 'class') node.className = props[key];
            else if (key === 'text') node.textContent = props[key];
            else if (key.slice(0, 2) === 'on') node.addEventListener(key.slice(2), props[key]);
            else node.setAttribute(key, props[key]);
        });
        (children || []).forEach(function (child) { if (child) node.appendChild(child); });
        return node;
    }
    function button(text, onclick, extra) {
        return el('button', {type: 'button', 'class': 'ufx-btn' + (extra ? ' ' + extra : ''), text: text, onclick: onclick});
    }

    function size(bytes) {
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
        return (bytes / 1048576).toFixed(1) + ' MB';
    }
    function when(iso) {
        return new Date(iso).toLocaleString(document.documentElement.lang || 'ru',
            {day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit'});
    }

    function request(url, body) {
        var options = {credentials: 'same-origin', headers: {'X-CSRFToken': csrf}};
        if (body !== undefined) {
            options.method = 'POST';
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(body);
        }
        return fetch(url, options).then(function (response) {
            return response.json().catch(function () { throw new Error(S.failed); });
        }).then(function (data) {
            if (!data.ok) throw new Error(data.error || S.failed);
            return data;
        });
    }
    function fail(error) {
        if (window.OlympUI) window.OlympUI.toast(error.message || S.failed, 'error');
        else window.alert(error.message || S.failed);
    }

    /* ---- the list ---- */

    function params() {
        var sort = $('ufx-sort').value.split(':');
        var out = new URLSearchParams({sort: sort[0], dir: sort[1]});
        if ($('ufx-q').value.trim()) out.set('q', $('ufx-q').value.trim());
        if ($('ufx-type').value) out.set('type', $('ufx-type').value);
        if (state.folder) out.set('folder', state.folder);
        else if ($('ufx-user').value.trim()) out.set('user', $('ufx-user').value.trim());
        return out;
    }

    function reload() {
        state.serial += 1;
        state.offset = 0;
        state.more = false;
        state.busy = false;
        selected = {};
        rows.textContent = '';
        showSelection();
        load();
    }

    function load() {
        if (state.busy) return;
        state.busy = true;
        var serial = state.serial;
        var query = params();
        query.set('offset', state.offset);
        $('ufx-note').textContent = S.loading;
        request(root.dataset.list + '?' + query).then(function (data) {
            if (serial !== state.serial) return;
            if (state.offset === 0) showHead(data);
            data.items.forEach(function (item) { rows.appendChild(row(item)); });
            state.offset += data.items.length;
            state.more = data.more;
            state.busy = false;
            $('ufx-note').textContent = rows.children.length ? '' : S.empty;
            // The observer speaks only on a change: ask again if the end is still in sight.
            if (state.more) { observer.unobserve($('ufx-sentinel')); observer.observe($('ufx-sentinel')); }
        }).catch(function (error) {
            if (serial !== state.serial) return;
            state.busy = false;
            state.more = false;
            $('ufx-note').textContent = error.message;
        });
    }

    var observer = new IntersectionObserver(function (entries) {
        if (entries[0].isIntersecting && state.more) load();
    }, {rootMargin: '400px'});

    function showHead(data) {
        state.owner = data.owner;
        var s = data.stats;
        $('ufx-stats').textContent = S.users + ': ' + s.users + ' · ' + S.files + ': ' + s.files + ' · ' +
            S.folders + ': ' + s.folders + ' · ' + size(s.size) + ' · ' + S.found + ': ' + data.total;
        var path = $('ufx-path');
        path.textContent = '';
        $('ufx-zip-user').hidden = !state.owner;
        if (!state.owner) return;
        path.appendChild(button(S.all, function () { $('ufx-user').value = ''; open(null); }, 'ufx-link'));
        path.appendChild(button(state.owner, function () { $('ufx-user').value = state.owner; open(null); }, 'ufx-link'));
        data.crumbs.forEach(function (crumb) {
            path.appendChild(button(crumb.name, function () { open(crumb.id); }, 'ufx-link'));
        });
    }

    function open(folderId) {
        state.folder = folderId;
        $('ufx-q').value = '';
        $('ufx-type').value = '';
        reload();
    }

    function row(item) {
        var box = el('input', {type: 'checkbox', 'aria-label': item.name, onchange: function () {
            if (box.checked) selected[item.id] = true; else delete selected[item.id];
            showSelection();
        }});
        var name = button((item.folder ? '📁 ' : '📄 ') + item.name, function () {
            if (!item.folder) { preview(item.id); return; }
            $('ufx-user').value = item.owner;
            open(item.id);
        }, 'ufx-link ufx-name');
        var hint = item.path !== item.name ? item.path : '';
        var meta = [item.owner, when(item.modified)].join(' · ');
        return el('tr', {'data-id': item.id}, [
            el('td', {'class': 'ufx-check'}, [box]),
            el('td', {}, [
                name,
                item.folder ? button('⋯', function () { details(item); }, 'ufx-link ufx-dots') : null,
                hint ? el('small', {text: hint}) : null,
                el('small', {'class': 'ufx-narrow', text: meta})
            ]),
            el('td', {'class': 'ufx-wide'}, [button(item.owner, function () {
                $('ufx-user').value = item.owner;
                open(null);
            }, 'ufx-link')]),
            el('td', {'class': 'ufx-num', text: size(item.size)}),
            el('td', {'class': 'ufx-wide', text: when(item.modified)})
        ]);
    }

    function showSelection() {
        var n = Object.keys(selected).length;
        $('ufx-selection').hidden = !n;
        $('ufx-count').textContent = S.selected + ': ' + n;
        if (!n) $('ufx-all').checked = false;
    }

    /* ---- dialogs ---- */

    // A small form in a dialog; `submit` returns a promise, the dialog closes when it succeeds.
    function dialog(title, fields, okText, submit, danger) {
        ask.textContent = '';
        var error = el('p', {'class': 'ufx-error', role: 'alert'});
        var ok = el('button', {type: 'submit', 'class': 'ufx-btn ' + (danger ? 'ufx-danger' : 'ufx-primary'), text: okText});
        var form = el('form', {onsubmit: function (event) {
            event.preventDefault();
            ok.disabled = true;
            submit().then(function () { ask.close(); }).catch(function (e) {
                ok.disabled = false;
                error.textContent = e.message || S.failed;
            });
        }}, [el('h2', {text: title})].concat(fields, [
            error,
            el('div', {'class': 'ufx-foot'}, [button(S.cancel, function () { ask.close(); }), ok])
        ]));
        ask.appendChild(form);
        ask.showModal();
    }

    function field(label, control) {
        return el('label', {}, [el('span', {text: label}), control]);
    }

    function confirmDelete(ids, after) {
        request(root.dataset['delete'], {ids: ids}).then(function (data) {
            var summary = S.files + ': ' + data.files + ' · ' + S.folders + ': ' + data.folders + ' · ' +
                S.users + ': ' + data.users;
            var list = el('ul', {}, data.names.map(function (n) { return el('li', {text: n}); }));
            if (ids.length > data.names.length) list.appendChild(el('li', {text: '…'}));
            dialog(S.deleteTitle, [el('p', {text: summary}), list], S['delete'], function () {
                return request(root.dataset['delete'], {ids: ids, confirm: true}).then(function () {
                    if (window.OlympUI) window.OlympUI.toast(window.OLYMP_UI.deleted);
                    if (after) after();
                    // The folder being looked at may be gone with the rest.
                    if (ids.indexOf(state.folder) >= 0) state.folder = null;
                    reload();
                });
            }, true);
        }).catch(fail);
    }

    function renameDialog(item, after) {
        var input = el('input', {type: 'text', maxlength: 100, required: ''});
        input.value = item.name;
        dialog(S.rename, [field(S.name, input)], S.save, function () {
            return request(itemBase + item.id + '/rename/', {name: input.value}).then(after);
        });
        input.select();
    }

    function moveDialog(item, after) {
        request(root.dataset.folders + '?user=' + encodeURIComponent(item.owner)).then(function (data) {
            var select = el('select', {}, [el('option', {value: '', text: '/ ' + S.top})]);
            data.folders.forEach(function (f) {
                // Not into itself or its own folders.
                if (item.folder && (f.id === item.id || f.path.indexOf(item.path + '/') === 0)) return;
                select.appendChild(el('option', {value: f.id, text: f.path}));
            });
            select.value = item.parent || '';
            dialog(S.move, [field(S.moveTo, select)], S.move, function () {
                var parent = select.value ? Number(select.value) : null;
                return request(itemBase + item.id + '/move/', {parent: parent}).then(after);
            });
        }).catch(fail);
    }

    function createDialog(folder) {
        var user = state.folder ? state.owner : $('ufx-user').value.trim();
        if (!user) { window.alert(S.chooseUser); $('ufx-user').focus(); return; }
        var name = el('input', {type: 'text', maxlength: 100, required: ''});
        var text = folder ? null : el('textarea', {rows: 8, spellcheck: 'false'});
        dialog((folder ? S.newFolder : S.newFile) + ' · ' + user,
            [field(S.name, name), text], S.save, function () {
                var body = {user: user, name: name.value, folder: folder, parent: state.folder};
                if (text) body.content = text.value;
                return request(root.dataset.create, body).then(function () {
                    $('ufx-user').value = user;
                    open(state.folder);
                });
            });
        name.focus();
    }

    /* ---- one file or folder ---- */

    var editing = null;   // {area, original} while the text is being changed

    function closeView() {
        if (editing && editing.area.value !== editing.original) {
            var ask = window.OlympUI ? window.OlympUI.confirm(S.unsaved) : Promise.resolve(window.confirm(S.unsaved));
            return ask.then(function (yes) {
                if (!yes) return;
                editing = null;
                view.close();
            });
        }
        editing = null;
        view.close();
    }

    function changed(data) {
        editing = null;
        view.close();
        if (window.OlympUI) window.OlympUI.toast(S.saved);
        reload();
        preview(data.item.id);
    }

    function actions(item) {
        var bar = [el('a', {'class': 'ufx-btn', href: root.dataset.download + '?ids=' + item.id, text: S.download})];
        if (may.change) {
            bar.push(button(S.rename, function () { renameDialog(item, changed); }));
            bar.push(button(S.move, function () { moveDialog(item, changed); }));
        }
        if (may['delete']) {
            bar.push(button(S['delete'], function () {
                confirmDelete([item.id], function () { editing = null; view.close(); });
            }, 'ufx-danger'));
        }
        return el('div', {'class': 'ufx-actions'}, bar);
    }

    function drawer(item, body) {
        editing = null;
        view.textContent = '';
        var meta = [item.owner, item.language, size(item.size), when(item.modified)];
        if (item.folder) meta.push(S.inside + ': ' + item.inside);
        view.appendChild(el('div', {'class': 'ufx-view-head'}, [
            el('h2', {text: item.path}),
            button('✕', closeView, 'ufx-link')
        ]));
        view.appendChild(el('p', {'class': 'ufx-meta', text: meta.filter(Boolean).join(' · ')}));
        view.appendChild(actions(item));
        body.forEach(function (node) { if (node) view.appendChild(node); });
        if (!view.open) view.showModal();
    }

    function details(item) { drawer(item, []); }

    function preview(id) {
        request(itemBase + id + '/').then(function (data) {
            var item = data.item;
            var body = [];
            if (data.share_key) {
                body.push(el('p', {}, [el('a', {href: root.dataset.share.replace('KEY', data.share_key),
                                                target: '_blank', rel: 'noopener', text: S.share})]));
            }
            if (data.binary) {
                body.push(el('p', {'class': 'ufx-meta', text: S.binary}));
            } else if (!item.folder) {
                var code = el('pre', {text: data.content});
                if (may.change && !data.truncated) {
                    var edit = button(S.edit, function () {
                        var area = el('textarea', {spellcheck: 'false'});
                        area.value = data.content;
                        editing = {area: area, original: area.value};
                        code.replaceWith(area);
                        edit.replaceWith(button(S.save, function () {
                            request(itemBase + id + '/save/', {content: area.value}).then(changed).catch(fail);
                        }, 'ufx-primary'));
                        area.focus();
                    });
                    body.push(edit);
                }
                body.push(code);
                if (data.truncated) body.push(el('p', {'class': 'ufx-meta', text: S.truncated}));
                if (data.stdin) {
                    body.push(el('p', {'class': 'ufx-meta', text: S.input}));
                    body.push(el('pre', {text: data.stdin}));
                }
            }
            drawer(item, body);
        }).catch(fail);
    }

    view.addEventListener('cancel', function (event) { event.preventDefault(); closeView(); });
    view.addEventListener('click', function (event) { if (event.target === view) closeView(); });

    /* ---- controls ---- */

    var typing = null;
    function later() {
        clearTimeout(typing);
        typing = setTimeout(reload, 300);
    }
    $('ufx-q').addEventListener('input', later);
    $('ufx-user').addEventListener('input', function () {
        state.folder = null;
        later();
    });
    $('ufx-type').addEventListener('change', reload);
    $('ufx-sort').addEventListener('change', reload);

    root.querySelectorAll('th button[data-sort]').forEach(function (head) {
        head.addEventListener('click', function () {
            var key = head.dataset.sort;
            var current = $('ufx-sort').value;
            var first = key === 'size' || key === 'modified' ? 'desc' : 'asc';
            var other = first === 'asc' ? 'desc' : 'asc';
            $('ufx-sort').value = key + ':' + (current === key + ':' + first ? other : first);
            reload();
        });
    });

    $('ufx-all').addEventListener('change', function () {
        var on = this.checked;
        selected = {};
        rows.querySelectorAll('tr').forEach(function (tr, index) {
            var pick = on && index < MAX_SELECTION;
            tr.querySelector('input').checked = pick;
            if (pick) selected[tr.dataset.id] = true;
        });
        showSelection();
    });

    function chosenIds() {
        var ids = Object.keys(selected).map(Number);
        return ids.slice(0, MAX_SELECTION);
    }
    $('ufx-clear').addEventListener('click', function () {
        selected = {};
        rows.querySelectorAll('input').forEach(function (box) { box.checked = false; });
        showSelection();
    });
    $('ufx-bulk-download').addEventListener('click', function () {
        location.href = root.dataset.download + '?ids=' + chosenIds().join(',');
    });
    if ($('ufx-bulk-delete')) $('ufx-bulk-delete').addEventListener('click', function () { confirmDelete(chosenIds()); });
    if ($('ufx-new-file')) $('ufx-new-file').addEventListener('click', function () { createDialog(false); });
    if ($('ufx-new-folder')) $('ufx-new-folder').addEventListener('click', function () { createDialog(true); });
    $('ufx-zip-user').addEventListener('click', function () {
        location.href = root.dataset.download + '?user=' + encodeURIComponent(state.owner);
    });

    reload();
    observer.observe($('ufx-sentinel'));
})();
