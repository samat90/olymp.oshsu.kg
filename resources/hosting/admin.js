/* «Проекты»: the pages of the platform's owner (templates/hosting/admin).
 *
 * - #ha-live[data-refresh] is loaded again (?fragment=1) every N seconds, unless a row is open, a log is shown or a
 *   field inside has the focus;
 * - form[data-search]: the list follows the search box as it is typed in, the address bar follows the search;
 * - [data-act] buttons, form[data-act] and input[data-toggle] inside a row ([data-project] or [data-user]) post to
 *   the action address; the answer's row takes the place of the old one, kept open;
 * - [data-ask] asks first in the site's own window (OlympUI.confirm), never the browser's;
 * - the dashboard draws the VM's load as inline SVG for a day, a week or a month;
 * - in the settings, a new domain fills the old one and the end of its transition.
 * The pure functions are on window.OlympHostingAdmin for scripts/dev/test_hosting_admin.js. */
(function (root) {
    'use strict';
    var A = {};
    var SEARCH_DELAY = 250;
    var CHART_W = 300;
    var CHART_H = 100;
    var KEYS = ['cpu', 'mem', 'disk'];

    /* {ok, value}: value is null for an empty field. */
    A.parseNumber = function (text, min, max, float) {
        var raw = String(text == null ? '' : text).trim().replace(',', '.');
        if (!raw) return {ok: true, value: null};
        if (!(float ? /^\d+(\.\d+)?$/ : /^\d+$/).test(raw)) return {ok: false, value: null};
        var value = Number(raw);
        if ((min != null && value < min) || (max != null && value > max)) return {ok: false, value: value};
        return {ok: true, value: value};
    };

    A.maxOf = function (values) {
        var max = 0;
        (values || []).forEach(function (v) { if (typeof v === 'number' && v > max) max = v; });
        return max;
    };

    /* The line and the filled area of a chart; a missing value (null) breaks the line. */
    A.chartPath = function (values, width, height, max) {
        values = values || [];
        var n = values.length;
        var top = max > 0 ? max : (A.maxOf(values) || 1);
        var line = [], area = [], segment = [];
        function x(i) { return n > 1 ? i * width / (n - 1) : width / 2; }
        function y(v) { return height - Math.max(0, Math.min(1, v / top)) * height; }
        function r(v) { return Math.round(v * 10) / 10; }
        function flush() {
            if (!segment.length) return;
            line.push('M' + segment.map(function (p) { return r(p[0]) + ' ' + r(p[1]); }).join(' L'));
            area.push('M' + r(segment[0][0]) + ' ' + height + ' L' +
                segment.map(function (p) { return r(p[0]) + ' ' + r(p[1]); }).join(' L') +
                ' L' + r(segment[segment.length - 1][0]) + ' ' + height + ' Z');
            segment = [];
        }
        values.forEach(function (v, i) {
            if (typeof v !== 'number' || isNaN(v)) { flush(); return; }
            segment.push([x(i), y(v)]);
        });
        flush();
        return {line: line.join(' '), area: area.join(' ')};
    };

    function pad(n) { return (n < 10 ? '0' : '') + n; }

    /* About four labels under a chart: hours for a day, day.month for a week or a month. */
    A.ticks = function (times, period) {
        times = times || [];
        if (!times.length) return [];
        var count = Math.min(4, times.length);
        var found = [];
        for (var k = 0; k < count; k++) {
            var i = count > 1 ? Math.round(k * (times.length - 1) / (count - 1)) : 0;
            var d = new Date(times[i]);
            if (isNaN(d.getTime())) continue;
            found.push(period === 'day' ? pad(d.getHours()) + ':' + pad(d.getMinutes())
                : pad(d.getDate()) + '.' + pad(d.getMonth() + 1));
        }
        return found;
    };

    function escapeText(s) {
        return String(s).replace(/[&<>"]/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c];
        });
    }

    A.chartSvg = function (times, values, max, period, label) {
        var path = A.chartPath(values, CHART_W, CHART_H, max);
        if (!path.line) return '';
        var grid = [0.25, 0.5, 0.75].map(function (f) {
            var y = CHART_H * f;
            return '<line class="ha-grid" x1="0" x2="' + CHART_W + '" y1="' + y + '" y2="' + y + '"/>';
        }).join('');
        return '<svg viewBox="0 0 ' + CHART_W + ' ' + CHART_H + '" preserveAspectRatio="none" role="img" aria-label="' +
            escapeText(label || '') + '">' + grid + '<path class="ha-area" d="' + path.area + '"/>' +
            '<path class="ha-line" d="' + path.line + '"/></svg><div class="ha-ticks">' +
            A.ticks(times, period).map(function (t) { return '<span>' + escapeText(t) + '</span>'; }).join('') + '</div>';
    };

    A.last = function (values) {
        for (var i = (values || []).length - 1; i >= 0; i--) if (typeof values[i] === 'number') return values[i];
        return null;
    };

    function size(mb, t) {
        return mb >= 1024 ? (Math.round(mb / 102.4) / 10) + ' ' + t.gb : Math.round(mb) + ' ' + t.mb;
    }

    /* The figure beside a chart (stats.vm_series: every series in percent, memory and disk also in MB):
     * "37%" for the processor, "2.1 ГБ из 7.8 ГБ" for memory and disk. */
    A.formatValue = function (key, data, t) {
        var share = A.last(data[key]);
        var mb = key === 'cpu' ? null : A.last(data[key + '_mb']);
        if (mb == null) return share == null ? '' : Math.round(share) + '%';
        var total = data[key + '_total'];
        return size(mb, t) + (total ? ' ' + t.of + ' ' + size(total, t) : '');
    };

    /* Percent charts go up to 100, or higher when a figure is over it. */
    A.chartMax = function (values) {
        return Math.max(100, A.maxOf(values));
    };

    /* "YYYY-MM-DDTHH:MM" of a datetime-local field, `days` after `date`. */
    A.addDays = function (date, days) {
        var d = new Date(date.getTime() + days * 86400000);
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' +
            pad(d.getHours()) + ':' + pad(d.getMinutes());
    };

    /* The query of a search form: its named fields with values, in their order. */
    A.query = function (fields) {
        var parts = [];
        fields.forEach(function (f) {
            if (!f.name || f.value === '' || f.value == null) return;
            parts.push(encodeURIComponent(f.name) + '=' + encodeURIComponent(String(f.value).trim()));
        });
        return parts.join('&');
    };

    A.withFragment = function (url) {
        return url + (url.indexOf('?') < 0 ? '?' : '&') + 'fragment=1';
    };

    A.boot = function (win) {
        var cfg = win.OLYMP_HA;
        var doc = win.document;
        if (!cfg || !doc) return null;
        var t = cfg.t || {};
        var live = doc.getElementById('ha-live');
        var period = 'day';
        try { period = win.localStorage.getItem('ha-period') || 'day'; } catch (e) {}
        if (['day', 'week', 'month'].indexOf(period) < 0) period = 'day';

        function toast(text, kind) {
            if (win.OlympUI) win.OlympUI.toast(text, kind);
        }

        function ask(el) {
            var key = el.dataset && el.dataset.ask;
            if (!key) return Promise.resolve(true);
            var text = (t[key] || '').replace('%s', el.dataset.name || '');
            return win.OlympUI ? win.OlympUI.confirm(text, {yes: t[el.dataset.askYes] || undefined})
                : Promise.resolve(false);
        }

        function post(url, data) {
            var body = new win.URLSearchParams();
            Object.keys(data).forEach(function (k) { if (data[k] != null) body.append(k, data[k]); });
            return win.fetch(url, {method: 'POST', credentials: 'same-origin', body: body,
                                   headers: {'X-CSRFToken': cfg.csrf, 'Accept': 'application/json'}})
                .then(function (r) {
                    return r.json().then(function (j) { if (!r.ok) throw j; return j; });
                });
        }

        function busy(box) {
            if (!box) return false;
            var open = box.querySelectorAll('details');
            for (var i = 0; i < open.length; i++) if (open[i].open) return true;
            var logs = box.querySelectorAll('.ha-log');
            for (var j = 0; j < logs.length; j++) if (!logs[j].hidden) return true;
            return !!(doc.activeElement && doc.activeElement !== doc.body && box.contains(doc.activeElement));
        }

        function load(url) {
            return win.fetch(A.withFragment(url), {credentials: 'same-origin', headers: {'X-Requested-With': 'fetch'}})
                .then(function (r) { if (!r.ok) throw r; return r.text(); })
                .then(function (html) { if (live) live.innerHTML = html; return html; });
        }

        function here() { return win.location.pathname + (win.location.search || ''); }

        function reload(force) {
            if (!live || (!force && (busy(live) || doc.hidden))) return Promise.resolve(null);
            return load(here()).catch(function () { return null; });
        }

        function replaceRow(row, html) {
            if (typeof html !== 'string' || !row.dataset.row || !row.parentNode) return reload(true);
            if (!html) { row.parentNode.removeChild(row); return Promise.resolve(null); }
            var holder = doc.createElement('div');
            holder.innerHTML = html.trim();
            var fresh = holder.firstElementChild;
            if (!fresh) return Promise.resolve(null);
            var wasOpen = !!row.open;
            row.parentNode.replaceChild(fresh, row);
            if (wasOpen) fresh.open = true;
            return Promise.resolve(fresh);
        }

        function act(el, name, extra) {
            var row = el.closest('[data-project], [data-user]');
            if (!row) return Promise.resolve(null);
            var user = row.dataset.user != null && row.dataset.user !== '';
            var data = {action: name};
            data[user ? 'user' : 'project'] = user ? row.dataset.user : row.dataset.project;
            Object.keys(extra || {}).forEach(function (k) { data[k] = extra[k]; });
            return ask(el).then(function (yes) {
                if (!yes) return null;
                row.classList.add('ha-busy');
                return post(user ? cfg.userAction : cfg.action, data).then(function (answer) {
                    row.classList.remove('ha-busy');
                    if (answer.message) toast(answer.message, 'success');
                    return replaceRow(row, answer.row);
                }, function (error) {
                    row.classList.remove('ha-busy');
                    toast((error && error.error) || t.error, 'error');
                    return null;
                });
            });
        }

        /* The fields of a form as {name: value}; numbers are checked against min and max first. */
        function fields(form) {
            var data = {};
            var list = form.querySelectorAll('input, select, textarea');
            for (var i = 0; i < list.length; i++) {
                var f = list[i];
                if (!f.name || f.type === 'submit' || f.type === 'button') continue;
                if (f.type === 'number') {
                    var min = f.getAttribute('min'), max = f.getAttribute('max');
                    var step = f.getAttribute('step');
                    var n = A.parseNumber(f.value, min == null ? null : Number(min), max == null ? null : Number(max),
                                          !!step && step.indexOf('.') >= 0);
                    if (!n.ok) {
                        toast(t.badNumber + (min != null ? ': ' + min + '–' + max : ''), 'error');
                        if (f.focus) f.focus();
                        return null;
                    }
                }
                if (f.type === 'checkbox') data[f.name] = f.checked ? '1' : '';
                else data[f.name] = f.value;
            }
            return data;
        }

        function onClick(e) {
            var target = e.target;
            if (!target || !target.closest) return;
            var periodButton = target.closest('[data-period]');
            if (periodButton) { setPeriod(periodButton.dataset.period); return; }
            var logButton = target.closest('[data-log]');
            if (logButton) { e.preventDefault(); toggleLog(logButton.dataset.log); return; }
            var button = target.closest('[data-act]');
            if (!button || button.tagName === 'FORM') return;
            e.preventDefault();
            var extra = {};
            if (button.dataset.build) extra.build = button.dataset.build;
            if (button.dataset.domain) extra.domain = button.dataset.domain;
            if (button.dataset.semester) extra.semester = '1';
            act(button, button.dataset.act, extra);
        }

        function onSubmit(e) {
            var form = e.target;
            if (!form || !form.dataset) return;
            if (form.hasAttribute && form.hasAttribute('data-search')) {
                e.preventDefault();
                search(form, true);
                return;
            }
            if (!form.dataset.act) return;
            e.preventDefault();
            var data = fields(form);
            if (data) act(form, form.dataset.act, data);
        }

        function onChange(e) {
            var target = e.target;
            if (!target || !target.dataset) return;
            if (target.dataset.toggle) {
                act(target, target.dataset.toggle, {value: target.checked ? '1' : '0'});
                return;
            }
            if (target.dataset.prev != null) domainChanged(target);
            var form = target.tagName === 'SELECT' && target.closest && target.closest('form[data-search]');
            if (form) search(form, true);
        }

        function onInput(e) {
            var target = e.target;
            if (!target || !target.closest) return;
            if (target.dataset && target.dataset.prev != null) domainChanged(target);
            var form = target.closest('form[data-search]');
            if (form) search(form, false);
        }

        var searchTimer = null;
        var searchSeq = 0;
        function search(form, now) {
            clearTimeout(searchTimer);
            var run = function () {
                var list = form.querySelectorAll('input, select');
                var q = A.query(Array.prototype.map.call(list, function (f) { return {name: f.name, value: f.value}; }));
                var url = win.location.pathname + (q ? '?' + q : '');
                var seq = ++searchSeq;
                return win.fetch(A.withFragment(url), {credentials: 'same-origin', headers: {'X-Requested-With': 'fetch'}})
                    .then(function (r) { return r.text(); })
                    .then(function (html) {
                        if (seq !== searchSeq || !live) return;      // a later search is on its way
                        live.innerHTML = html;
                        if (win.history && win.history.replaceState) win.history.replaceState(null, '', url);
                    }).catch(function () {});
            };
            if (now) return run();
            searchTimer = setTimeout(run, SEARCH_DELAY);
            return null;
        }

        function toggleLog(id) {
            var box = (live || doc).querySelector('[data-log-box="' + id + '"]');
            if (!box) return Promise.resolve(null);
            if (!box.hidden) { box.hidden = true; return Promise.resolve(box); }
            return win.fetch(cfg.queue + '?log=' + encodeURIComponent(id), {credentials: 'same-origin'})
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    box.textContent = data.log || data.error || t.empty;
                    box.hidden = false;
                    box.scrollTop = box.scrollHeight || 0;
                    return box;
                }).catch(function () { toast(t.error, 'error'); });
        }

        function domainChanged(input) {
            var old = doc.getElementById('id_old_domain');
            var until = doc.getElementById('id_old_domain_until');
            if (!old || !until) return;
            var prev = input.dataset.prev || '';
            var value = String(input.value || '').trim().toLowerCase();
            if (value && value !== prev) {
                if (!old.value || old.dataset.auto) { old.value = prev; old.dataset.auto = '1'; }
                if (!until.value || until.dataset.auto) {
                    until.value = A.addDays(new Date(), Number(input.dataset.days) || 30);
                    until.dataset.auto = '1';
                }
            } else if (value === prev) {
                if (old.dataset.auto) { old.value = ''; delete old.dataset.auto; }
                if (until.dataset.auto) { until.value = ''; delete until.dataset.auto; }
            }
        }

        var charts = doc.getElementById('ha-charts');
        function draw(data) {
            KEYS.forEach(function (key) {
                var box = doc.querySelector('[data-chart="' + key + '"]');
                var value = doc.querySelector('[data-value="' + key + '"]');
                var values = data[key] || [];
                var svg = A.chartSvg(data.t || [], values, A.chartMax(values), data.period || period, t[key]);
                if (box) box.innerHTML = svg || '<div class="ha-none">' + escapeText(t.noData || '') + '</div>';
                if (value) value.textContent = A.formatValue(key, data, t);
            });
        }

        function loadMetrics() {
            if (!charts) return Promise.resolve(null);
            return win.fetch(cfg.metrics + '?period=' + period, {credentials: 'same-origin'})
                .then(function (r) { return r.json(); })
                .then(function (data) { draw(data); return data; })
                .catch(function () { return null; });
        }

        function setPeriod(next) {
            if (['day', 'week', 'month'].indexOf(next) < 0) return null;
            period = next;
            try { win.localStorage.setItem('ha-period', period); } catch (e) {}
            var buttons = doc.querySelectorAll('[data-period]');
            for (var i = 0; i < buttons.length; i++) {
                var on = buttons[i].dataset.period === period;
                buttons[i].className = 'ha-period' + (on ? ' ha-period-on' : '');
                buttons[i].setAttribute('aria-selected', on ? 'true' : 'false');
            }
            return loadMetrics();
        }

        doc.addEventListener('click', onClick);
        doc.addEventListener('submit', onSubmit);
        doc.addEventListener('change', onChange);
        doc.addEventListener('input', onInput);

        var timer = null;
        var seconds = Number(live && live.dataset.refresh) || Number(cfg.refresh) || 0;
        if (seconds > 0) {
            timer = win.setInterval(function () {
                reload(false);
                if (!doc.hidden) loadMetrics();
            }, seconds * 1000);
        }
        if (charts) setPeriod(period);

        return {act: act, reload: reload, search: search, toggleLog: toggleLog, setPeriod: setPeriod, draw: draw,
                busy: busy, fields: fields, domainChanged: domainChanged, period: function () { return period; },
                timer: timer, onClick: onClick, onSubmit: onSubmit, onChange: onChange, onInput: onInput};
    };

    root.OlympHostingAdmin = A;
    if (root.OLYMP_HA && root.document) {
        var start = function () { A.page = A.boot(root); };
        if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', start);
        else start();
    }
})(typeof window !== 'undefined' ? window : this);
