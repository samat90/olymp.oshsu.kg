/* A project's page: the header (name renamed in place, status, address), the buttons its status allows, and the
 * sections Сборки, Журнал, Переменные, Настройки, Статистика. The status is asked every 2 s while the project is
 * being built or changed and every 10 s otherwise (five times slower while an olympiad runs, nothing while the tab
 * is hidden); a log grows piece by piece every 1.2 s for a build and 1.5 s for the running project. */
(function (root) {
    'use strict';
    var H = root.OlympHosting, cfg = root.OLYMP_HOSTING_PROJECT;
    if (!H || !cfg) return;
    var doc = root.document;
    var $ = function (id) { return doc.getElementById(id); };
    var t = cfg.t || {};
    var urls = cfg.urls;
    var perms = {manage: !!cfg.manage, restart: !!cfg.restart};
    var state = cfg.state;
    var FAST = 2000, SLOW = 10000, BUSY_FACTOR = 5, BUILD_LOG = 1200, RUN_LOG = 1500;
    var CONFIRM = {delete: 'confirmDelete', rollback: 'confirmRollback', stop: null, unarchive: null};

    H.keepInView(doc, root);

    function el(tag, cls, text) {
        var node = doc.createElement(tag);
        if (cls) node.className = cls;
        if (text != null) node.textContent = text;
        return node;
    }

    function post(url, data) { return H.post(url, data, cfg.csrf); }

    function fail(error) { H.toast((error && error.error) || t.error, 'error'); }

    function ask(text, opts) {
        return root.OlympUI ? root.OlympUI.confirm(text, opts) : Promise.resolve(false);
    }

    // ---------------------------------------------------------------- header and buttons

    function paint() {
        var badge = $('hs-badge');
        badge.textContent = state.label || cfg.statuses[state.status] || state.status;
        badge.className = 'hs-badge hs-tone-' + H.statusTone(state.status);
        var detail = $('hs-detail');
        detail.textContent = state.detail || '';
        detail.hidden = !state.detail;
        var link = $('hs-url');
        link.href = state.url;
        link.textContent = state.url.replace(/^https?:\/\//, '').replace(/\/$/, '');
        var archived = $('hs-archived');
        if (archived) {
            archived.hidden = !state.archived_until;
            if (state.archived_until) archived.textContent = t.archivedUntil.replace('%s', H.day(state.archived_until, cfg.lang));
        }
        var commit = $('hs-commit');
        if (commit) {
            commit.textContent = '';
            if (state.last_commit && state.last_commit.short) {
                commit.appendChild(el('code', '', state.last_commit.short));
                commit.appendChild(doc.createTextNode(' ' + (state.last_commit.message || '')));
            }
        }
        renderActions();
    }

    function renderActions() {
        var box = $('hs-actions');
        var names = H.actionsFor(state, perms);
        // The same buttons stay in place, so a tap is not lost to a status poll that redraws them.
        if (box.getAttribute('data-names') === names.join(' ') && box.childNodes.length === names.length) {
            Array.prototype.forEach.call(box.childNodes, function (b) { b.disabled = false; });
            return;
        }
        box.setAttribute('data-names', names.join(' '));
        box.textContent = '';
        names.forEach(function (name) {
            var b = el('button', 'st-btn st-btn-sm' + (name === 'delete' ? ' st-btn-danger' : '') +
                (name === 'rebuild' || name === 'start' || name === 'unarchive' ? ' st-btn-primary' : ''), t[name]);
            b.type = 'button';
            b.setAttribute('data-action', name);
            b.addEventListener('click', function () { act(name, b); });
            box.appendChild(b);
        });
        box.hidden = !box.childNodes.length;
    }

    function act(name, button) {
        var question = CONFIRM[name] ? t[CONFIRM[name]] : null;
        var go = question ? ask(question, {yes: t[name], danger: name === 'delete'}) : Promise.resolve(true);
        return go.then(function (yes) {
            if (!yes) return null;
            if (button) button.disabled = true;
            return post(urls.action, {action: name}).then(function (j) {
                if (j.redirect) { root.location.href = j.redirect; return j; }
                if (j.state) setState(j.state);
                H.toast(t.done);
                if (name === 'rebuild' || name === 'rollback') {
                    loadBuilds();
                    follow = true;
                    if (current === 'log') openLog({build: null});
                }
                return j;
            }, function (error) {
                if (button) button.disabled = false;
                fail(error);
            });
        });
    }

    // ---------------------------------------------------------------- the status

    var stateTimer = null;
    var seenBuild = state.build ? state.build.id + ':' + state.build.status : '';

    function setState(next) {
        state = next;
        paint();
        var key = next.build ? next.build.id + ':' + next.build.status : '';
        if (key !== seenBuild) {
            var newBuild = next.build && seenBuild.split(':')[0] !== String(next.build.id);
            seenBuild = key;
            if (loaded.builds) loadBuilds();
            if (newBuild && follow && current === 'log' && logMode === 'build') openLog({build: null});
        }
        scheduleState();
    }

    function scheduleState() {
        if (stateTimer) root.clearTimeout(stateTimer);
        var wait = H.changing(state.status) || state.changing || (state.build && !/success|failed|cancelled/.test(state.build.status))
            ? FAST : SLOW;
        stateTimer = root.setTimeout(pollState, wait * (state.busy ? BUSY_FACTOR : 1));
    }

    function pollState() {
        stateTimer = null;
        if (doc.hidden) { scheduleState(); return; }
        H.get(urls.state).then(setState, function () { scheduleState(); });
    }

    // ---------------------------------------------------------------- sections

    var current = null, loaded = {};
    var tabs = Array.prototype.slice.call(doc.querySelectorAll('[data-tab]'));

    function openTab(name) {
        if (!$('hs-panel-' + name)) name = tabs.length ? tabs[0].getAttribute('data-tab') : null;
        if (!name) return;
        current = name;
        tabs.forEach(function (tab) {
            var on = tab.getAttribute('data-tab') === name;
            tab.classList[on ? 'add' : 'remove']('hs-tab-on');
            tab.setAttribute('aria-selected', on ? 'true' : 'false');
            var panel = $('hs-panel-' + tab.getAttribute('data-tab'));
            if (panel) panel.hidden = !on;
        });
        if (root.history && root.history.replaceState) root.history.replaceState(null, '', '#' + name);
        if (name !== 'log') logs.stop();
        if (name === 'builds' && !loaded.builds) loadBuilds();
        if (name === 'log') openLog(logMode === 'runtime' ? {runtime: true} : {build: chosenBuild});
        if (name === 'env' && !loaded.env) loadEnv();
        if (name === 'settings' && !loaded.settings) loadSettings();
        if (name === 'stats') loadStats(period);
    }

    tabs.forEach(function (tab) {
        tab.addEventListener('click', function () { openTab(tab.getAttribute('data-tab')); });
    });

    // ---------------------------------------------------------------- Сборки

    var builds = [], oldest = null;

    function buildRow(b) {
        var li = el('li', 'hs-build');
        li.tabIndex = 0;
        li.setAttribute('data-build', b.id);
        var head = el('div', 'hs-build-head');
        head.appendChild(el('b', '', '#' + b.number));
        head.appendChild(el('span', 'hs-badge hs-tone-' + H.statusTone(b.status), b.label));
        head.appendChild(el('span', 'st-muted st-small', b.trigger_label));
        head.appendChild(el('span', 'st-spacer'));
        head.appendChild(el('span', 'st-muted st-small', H.when(b.created, cfg.lang)));
        if (b.duration != null) head.appendChild(el('span', 'st-muted st-small', H.duration(b.duration)));
        li.appendChild(head);
        var line = el('div', 'hs-build-commit st-small');
        if (b.short) line.appendChild(el('code', '', b.short));
        line.appendChild(doc.createTextNode(' ' + (b.message || '')));
        li.appendChild(line);
        if (b.error) li.appendChild(el('div', 'hs-build-error st-small st-bad', b.error));
        function open() {
            chosenBuild = b.id;
            follow = false;
            logMode = 'build';
            openTab('log');
        }
        li.addEventListener('click', open);
        li.addEventListener('keydown', function (e) { if (e.key === 'Enter') open(); });
        return li;
    }

    function renderBuilds() {
        var list = $('hs-builds');
        if (!list) return;
        list.textContent = '';
        if (!builds.length) list.appendChild(el('li', 'st-empty', t.noBuilds));
        builds.forEach(function (b) { list.appendChild(buildRow(b)); });
    }

    function loadBuilds(more) {
        if (!$('hs-builds')) return Promise.resolve();
        loaded.builds = true;
        return H.get(urls.builds, more ? {before: oldest} : null).then(function (j) {
            builds = more ? builds.concat(j.builds) : j.builds;
            oldest = builds.length ? builds[builds.length - 1].id : null;
            renderBuilds();
            $('hs-builds-more').hidden = !j.more;
            renderLogChoice();
        }, fail);
    }

    if ($('hs-builds-more')) $('hs-builds-more').addEventListener('click', function () { loadBuilds(true); });

    // ---------------------------------------------------------------- Журнал

    var view = new H.LogView($('hs-log'));
    var logMode = cfg.web ? 'build' : 'runtime';
    var chosenBuild = null, follow = true, logSource = null;

    var logs = H.logPoller({
        view: view,
        source: function () { return logSource; },
        fetch: function (params) { return H.get(urls.logs, params); },
        interval: function () { return (logMode === 'runtime' ? RUN_LOG : BUILD_LOG) * (state.busy ? BUSY_FACTOR : 1); },
        onData: function (j) {
            if (j.build && logMode === 'build') {
                $('hs-log-title').textContent = t.buildN.replace('%s', j.build.number) + ' · ' + j.build.label;
            }
            var hint = $('hs-log-hint');
            if (hint) {
                hint.textContent = (logMode === 'build' && j.build && j.build.hint) || '';
                hint.hidden = !hint.textContent;
            }
            $('hs-log-empty').hidden = !!view.text;
        },
        onDone: function () { if (loaded.builds) loadBuilds(); },
        onError: function (error) {
            if (error && error.busy) {
                $('hs-log-empty').hidden = false;
                $('hs-log-empty').textContent = error.error;
            }
        },
    });

    function openLog(how) {
        logMode = how.runtime ? 'runtime' : 'build';
        if (!how.runtime) chosenBuild = how.build;
        logSource = how.runtime ? {runtime: 1} : (chosenBuild ? {build: chosenBuild} : {});
        $('hs-log-title').textContent = how.runtime ? t.runtime : '';
        $('hs-log-empty').textContent = t.noLog;
        $('hs-log-empty').hidden = true;
        renderLogChoice();
        logs.start(logMode + ':' + (chosenBuild || ''));
    }

    function renderLogChoice() {
        var pills = doc.querySelectorAll('[data-log]');
        Array.prototype.forEach.call(pills, function (p) {
            var on = p.getAttribute('data-log') === logMode;
            p.classList[on ? 'add' : 'remove']('hs-pill-on');
            p.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
    }

    Array.prototype.forEach.call(doc.querySelectorAll('[data-log]'), function (p) {
        p.addEventListener('click', function () {
            var runtime = p.getAttribute('data-log') === 'runtime';
            follow = !runtime;
            openLog(runtime ? {runtime: true} : {build: null});
        });
    });

    if ($('hs-log-copy')) {
        $('hs-log-copy').addEventListener('click', function () {
            H.copy(view.text).then(function () { H.toast(t.copied); }, function () { H.toast(t.error, 'error'); });
        });
    }

    doc.addEventListener('visibilitychange', function () {
        if (doc.hidden) logs.stop();
        else if (current === 'log') logs.resume();
    });

    // ---------------------------------------------------------------- Переменные

    var envItems = [];

    function envRow(item) {
        var li = el('li', 'hs-env-row');
        li.setAttribute('data-key', item.key);
        li.appendChild(el('code', 'hs-env-key', item.key));
        var value = el('span', 'hs-env-value st-muted', H.mask(true));
        value.title = t.change;
        li.appendChild(value);
        var change = el('button', 'st-btn st-btn-sm', t.change);
        change.type = 'button';
        change.addEventListener('click', function () { editValue(item, value); });
        value.addEventListener('click', function () { editValue(item, value); });
        var remove = el('button', 'st-btn st-btn-sm st-btn-danger', t.remove);
        remove.type = 'button';
        remove.setAttribute('aria-label', t.remove + ' ' + item.key);
        remove.addEventListener('click', function () {
            ask(t.confirmEnv.replace('%s', item.key), {yes: t.remove}).then(function (yes) {
                if (yes) saveEnv({op: 'delete', key: item.key});
            });
        });
        li.appendChild(change);
        li.appendChild(remove);
        return li;
    }

    function editValue(item, holder) {
        if (holder.querySelector && holder.querySelector('input')) return;
        H.inlineEdit(holder, '', {
            placeholder: t.newValue, max: cfg.max_value,
            save: function (value) { return saveEnv({op: 'set', key: item.key, value: value}); },
            onClose: function () { holder.textContent = H.mask(true); },
        });
    }

    function renderEnv(j) {
        envItems = j.items || [];
        var list = $('hs-env-list');
        list.textContent = '';
        if (!envItems.length) list.appendChild(el('li', 'st-empty', t.noEnv));
        envItems.forEach(function (item) { list.appendChild(envRow(item)); });
        $('hs-env-count').textContent = envItems.length + ' / ' + (j.max || cfg.max_env);
    }

    function loadEnv() {
        loaded.env = true;
        return H.get(urls.env).then(renderEnv, fail);
    }

    function saveEnv(data) {
        return post(urls.env, data).then(function (j) {
            renderEnv(j);
            H.toast(j.rebuilding ? t.savedRebuild : t.saved);
            if (j.state) setState(j.state);
            if (j.rebuilding) loadBuilds();
            return j;
        }, function (error) { fail(error); throw error; });
    }

    var envForm = $('hs-env-form');
    if (envForm) {
        envForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var key = $('hs-env-key'), value = $('hs-env-value');
            if (!key.value.trim()) { key.focus(); return; }
            saveEnv({op: 'set', key: key.value.trim(), value: value.value}).then(function () {
                key.value = '';
                value.value = '';
                key.focus();
            }, function () {});
        });
    }

    // ---------------------------------------------------------------- Настройки

    var slugOk = true;

    function loadSettings() {
        loaded.settings = true;
        var branch = $('hs-set-branch');
        if (!branch || !cfg.repo) return Promise.resolve();
        return H.get(urls.branches, {repo: cfg.repo}).then(function (j) {
            branch.textContent = '';
            var names = j.branches || [];
            if (names.indexOf(cfg.branch) < 0 && cfg.branch) names = [cfg.branch].concat(names);
            names.forEach(function (name) {
                var option = el('option', '', name);
                option.value = name;
                if (name === cfg.branch) option.selected = true;
                branch.appendChild(option);
            });
        }, fail);
    }

    var slugInput = $('hs-set-slug'), slugState = $('hs-set-slug-state');
    var checker = slugInput ? H.slugCheck({
        fetch: function (slug) { return H.get(urls.check, {slug: slug, exclude: cfg.id}); },
        onResult: function (j) {
            slugOk = !!j.ok;
            slugState.textContent = j.empty ? '' : (j.ok ? j.host : j.error);
            slugState.className = 'hs-hint st-small' + (j.ok ? ' st-ok' : ' st-bad');
        },
    }) : null;

    if (slugInput) {
        slugInput.addEventListener('input', function () {
            var clean = H.normalizeSlug(slugInput.value);
            if (clean !== slugInput.value) slugInput.value = clean;
            slugOk = false;
            checker.input(clean);
        });
    }

    var setForm = $('hs-settings-form');
    if (setForm) {
        setForm.addEventListener('submit', function (e) {
            e.preventDefault();
            if (slugInput && slugInput.value !== state.slug && !slugOk) {
                checker.flush();
                slugInput.focus();
                return;
            }
            var data = {};
            if (slugInput) data.slug = slugInput.value;
            if ($('hs-set-branch') && $('hs-set-branch').value) data.branch = $('hs-set-branch').value;
            if ($('hs-set-stack')) data.stack = $('hs-set-stack').value;
            if ($('hs-set-root')) data.root_dir = $('hs-set-root').value;
            var button = setForm.querySelector('[type="submit"]');
            if (button) button.disabled = true;
            post(urls.settings, data).then(function (j) {
                if (button) button.disabled = false;
                cfg.branch = j.branch;
                if (j.state) setState(j.state);
                H.toast(j.changed && j.changed.length ? t.saved : t.nothingChanged);
                if (j.changed && j.changed.length && j.changed.some(function (f) { return f !== 'slug'; })) {
                    loadBuilds();
                }
            }, function (error) {
                if (button) button.disabled = false;
                fail(error);
            });
        });
    }

    // ---------------------------------------------------------------- Статистика

    var period = 'day';

    function loadStats(which) {
        period = which;
        Array.prototype.forEach.call(doc.querySelectorAll('[data-period]'), function (p) {
            var on = p.getAttribute('data-period') === which;
            p.classList[on ? 'add' : 'remove']('hs-pill-on');
            p.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        return H.get(urls.stats, {period: which}).then(function (j) {
            var s = j.series || {};
            var common = {empty: t.noData, lastLabel: t.last, maxLabel: t.max};
            H.chart($('hs-chart-visits'), s.visits || [], Object.assign({label: t.visits,
                format: function (v) { return String(Math.round(v)); }}, common));
            H.chart($('hs-chart-cpu'), s.cpu || [], Object.assign({label: t.cpu,
                format: function (v) { return (Math.round(v * 10) / 10) + '%'; }}, common));
            H.chart($('hs-chart-mem'), s.mem || [], Object.assign({label: t.mem,
                format: function (v) { return Math.round(v) + ' ' + t.mb; }}, common));
        }, fail);
    }

    Array.prototype.forEach.call(doc.querySelectorAll('[data-period]'), function (p) {
        p.addEventListener('click', function () { loadStats(p.getAttribute('data-period')); });
    });

    // ---------------------------------------------------------------- the name, renamed in place

    var title = $('hs-name');
    if (title && perms.manage) {
        title.classList.add('hs-renamable');
        title.tabIndex = 0;
        var editing = null;
        var rename = function () {
            if (editing) return;
            editing = H.inlineEdit(title, state.name, {
                placeholder: t.name, max: 60,
                save: function (name) {
                    return post(urls.action, {action: 'rename', name: name}).then(function (j) {
                        if (j.state) setState(j.state);
                        doc.title = name;
                    }, function (error) { fail(error); throw error; });
                },
                onClose: function () { editing = null; },
            });
        };
        title.addEventListener('click', rename);
        title.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !editing) { e.preventDefault(); rename(); } });
    }

    // ---------------------------------------------------------------- copy buttons of the app's addresses

    Array.prototype.forEach.call(doc.querySelectorAll('[data-copy]'), function (b) {
        b.addEventListener('click', function () {
            H.copy(b.getAttribute('data-copy')).then(function () { H.toast(t.copied); }, function () {});
        });
    });

    paint();
    scheduleState();
    openTab((root.location && root.location.hash || '').replace('#', '') || (cfg.web && H.changing(state.status) ? 'log' : null));
    doc.addEventListener('visibilitychange', function () { if (!doc.hidden) pollState(); });

    root.OlympHostingProject = {
        state: function () { return state; }, setState: setState, openTab: openTab, act: act, openLog: openLog,
        loadEnv: loadEnv, loadStats: loadStats, logs: logs, view: view,
        mode: function () { return {logMode: logMode, chosenBuild: chosenBuild, current: current, follow: follow}; },
    };
})(window);
