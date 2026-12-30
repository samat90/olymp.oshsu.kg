/* «Проекты»: the list of one's projects, each with the buttons its status allows. Statuses follow the agent: every 3 s for a project that is being built or
 * changed, every 30 s for the rest; nothing while the tab is hidden. */
(function (root) {
    'use strict';
    var H = root.OlympHosting, cfg = root.OLYMP_HOSTING;
    if (!H || !cfg) return;
    var doc = root.document;
    var FAST = 3000, SLOW = 30000, BUSY_FACTOR = 5;
    var timer = null, sinceSlow = 0, lastWait = 0;

    // The notice after connecting GitHub is shown once: the address loses ?github= so a reload does not repeat it.
    if (root.location && /[?&]github=/.test(root.location.search) && root.history && root.history.replaceState) {
        root.history.replaceState(null, '', root.location.pathname);
    }

    function rows() {
        return Array.prototype.slice.call(doc.querySelectorAll('[data-project]'));
    }

    var t = cfg.t || {};
    var perms = {manage: !!cfg.manage, restart: !!cfg.restart};
    var ICONS = {rebuild: 'fa-refresh', restart: 'fa-repeat', stop: 'fa-stop', start: 'fa-play', rollback: 'fa-undo',
        unarchive: 'fa-archive', delete: 'fa-trash'};
    var CONFIRM = {delete: 'confirmDelete', rollback: 'confirmRollback'};

    // The same buttons as on the project's page, as icons: what the status allows.
    function renderActions(row, state) {
        var box = row.querySelector('[data-actions]');
        if (!box) return;
        var names = H.actionsFor(state, perms);
        if (box.getAttribute('data-names') === names.join(' ') && box.childNodes.length === names.length) {
            Array.prototype.forEach.call(box.childNodes, function (b) { b.disabled = false; });
            return;
        }
        box.setAttribute('data-names', names.join(' '));
        box.textContent = '';
        names.forEach(function (name) {
            var b = doc.createElement('button');
            b.type = 'button';
            b.className = 'hs-act hs-act-' + name;
            b.setAttribute('data-action', name);
            b.title = t[name] || name;
            b.setAttribute('aria-label', b.title);
            var icon = doc.createElement('i');
            icon.className = 'fa ' + (ICONS[name] || 'fa-circle');
            icon.setAttribute('aria-hidden', 'true');
            b.appendChild(icon);
            b.addEventListener('click', function () { act(row, name, b); });
            box.appendChild(b);
        });
    }

    function act(row, name, button) {
        var question = CONFIRM[name] && cfg[CONFIRM[name]];
        var ask = !question ? Promise.resolve(true) : root.OlympUI
            ? root.OlympUI.confirm(question, {yes: t[name], danger: name === 'delete'}) : Promise.resolve(false);
        return ask.then(function (yes) {
            if (!yes) return null;
            var buttons = Array.prototype.slice.call(row.querySelectorAll('[data-action]'));
            buttons.forEach(function (b) { b.disabled = true; });
            var id = row.getAttribute('data-project');
            return H.post(cfg.action.replace('/0/', '/' + id + '/'), {action: name}, cfg.csrf).then(function (j) {
                if (j && j.state) paint(row, j.state);
                else return refresh(row);
            }).then(function () {
                if (name !== 'delete') H.toast(cfg.done);
                schedule();
            }, function (error) {
                buttons.forEach(function (b) { b.disabled = false; });
                H.toast((error && error.error) || cfg.error, 'error');
            });
        });
    }

    function changingRow(row) {
        return H.changing(row.getAttribute('data-status')) || row.getAttribute('data-changing') === '1';
    }

    function paint(row, state) {
        row.setAttribute('data-status', state.status);
        row.setAttribute('data-changing', state.changing ? '1' : '');
        renderActions(row, state);
        var badge = row.querySelector('[data-badge]');
        if (badge) {
            badge.textContent = state.label || cfg.statuses[state.status] || state.status;
            badge.className = 'hs-badge hs-tone-' + H.statusTone(state.status);
            badge.title = state.detail || '';
        }
        var commit = row.querySelector('[data-commit]');
        if (commit && state.last_commit) {
            commit.textContent = '';
            if (state.last_commit.short) {
                var code = doc.createElement('code');
                code.textContent = state.last_commit.short;
                commit.appendChild(code);
                commit.appendChild(doc.createTextNode(' ' + (state.last_commit.message || '')));
            }
        }
    }

    function refresh(row) {
        var id = row.getAttribute('data-project');
        return H.get(cfg.state.replace('/0/', '/' + id + '/')).then(function (state) {
            paint(row, state);
            return state;
        }, function (error) {
            if (error && error.error === '404' && row.getAttribute('data-status') === 'deleting') {
                var list = row.parentNode;
                row.parentNode.removeChild(row);
                if (list && !list.children.length && cfg.empty) {
                    var empty = doc.createElement('div');
                    empty.className = 'st-empty';
                    empty.textContent = cfg.empty;
                    list.parentNode.replaceChild(empty, list);
                }
            }
            return null;
        });
    }

    function plan() {
        var list = rows();
        if (!list.length) return null;
        var fast = list.some(changingRow);
        return fast ? FAST : SLOW;
    }

    function tick() {
        timer = null;
        if (doc.hidden) { schedule(); return; }
        sinceSlow += lastWait;
        var slowDue = sinceSlow >= SLOW;
        var list = rows().filter(function (row) {
            return slowDue || changingRow(row);
        });
        if (slowDue) sinceSlow = 0;
        Promise.all(list.map(refresh)).then(function (states) {
            var busy = states.some(function (s) { return s && s.busy; });
            schedule(busy ? BUSY_FACTOR : 1);
        });
    }

    function schedule(factor) {
        var wait = plan();
        if (wait === null) return;
        if (timer) root.clearTimeout(timer);
        lastWait = wait * (factor || 1);
        timer = root.setTimeout(tick, lastWait);
    }

    rows().forEach(function (row) {
        var state = (cfg.projects || {})[row.getAttribute('data-project')];
        if (!state) return;
        row.setAttribute('data-changing', state.changing ? '1' : '');
        renderActions(row, state);
    });

    schedule();
    doc.addEventListener('visibilitychange', function () {
        if (!doc.hidden && !timer) schedule();
    });
    root.OlympHostingList = {paint: paint, plan: plan, tick: tick, renderActions: renderActions};
})(window);
