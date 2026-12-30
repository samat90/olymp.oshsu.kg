/* «Проекты»: what the pages of the section share (the learner's pages, and the admin's and teachers' ones may reuse
 * it). window.OlympHosting:
 *   get(url, params) / post(url, data, csrf)  JSON requests; a refusal rejects with {error}
 *   debounce(fn, ms)                          a call after a pause, with .cancel() and .flush()
 *   latest(fetcher)                           only the answer to the newest request is taken
 *   stripAnsi(text)                           colour codes and cursor moves of build tools removed
 *   LogView(pre)                              a log that grows, keeps the end in sight unless scrolled up
 *   logPoller({...})                          the log of a build or of the running project, piece by piece
 *   statusTone(status) / changing(status)     how a status looks and whether it is about to change
 *   repoSearch / slugCheck                    live search and the address check of the creating form
 *   mask(value), chartPath(values, w, h), chart(box, series, opts), inlineEdit(holder, value, opts),
 *   copy(text), keepInView(doc), duration(seconds), when(iso), actionsFor(state, perms)
 */
(function (root) {
    'use strict';

    var BUSY = ['new', 'queued', 'building', 'deleting'];
    var TONES = {
        running: 'ok', success: 'ok', queued: 'busy', building: 'busy', new: 'busy', deleting: 'busy',
        error: 'bad', failed: 'bad', blocked: 'bad', sleeping: 'muted', stopped: 'muted', archived: 'muted',
        cancelled: 'muted',
    };

    function statusTone(status) { return TONES[status] || 'muted'; }

    function changing(status) { return BUSY.indexOf(status) >= 0; }

    function query(url, params) {
        if (!params) return url;
        var parts = [];
        Object.keys(params).forEach(function (key) {
            var value = params[key];
            if (value === undefined || value === null || value === '') return;
            parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(value));
        });
        return parts.length ? url + (url.indexOf('?') < 0 ? '?' : '&') + parts.join('&') : url;
    }

    function answer(r) {
        return r.json().then(function (j) {
            if (!r.ok) throw j && j.error ? j : {error: (root.OLYMP_UI && root.OLYMP_UI.error) || String(r.status)};
            return j;
        }, function () {
            throw {error: String(r.status)};
        });
    }

    function get(url, params) {
        return root.fetch(query(url, params), {credentials: 'same-origin', headers: {'Accept': 'application/json'}})
            .then(answer);
    }

    function post(url, data, csrf) {
        return root.fetch(url, {
            method: 'POST', credentials: 'same-origin',
            headers: {'Accept': 'application/json', 'Content-Type': 'application/json', 'X-CSRFToken': csrf || ''},
            body: JSON.stringify(data || {}),
        }).then(answer);
    }

    function debounce(fn, ms, timers) {
        timers = timers || root;
        var timer = null, args = null;
        function run() {
            timer = null;
            var a = args;
            args = null;
            fn.apply(null, a);
        }
        function call() {
            args = Array.prototype.slice.call(arguments);
            if (timer) timers.clearTimeout(timer);
            timer = timers.setTimeout(run, ms);
        }
        call.cancel = function () { if (timer) timers.clearTimeout(timer); timer = null; args = null; };
        call.flush = function () { if (timer) { timers.clearTimeout(timer); run(); } };
        return call;
    }

    /* Wraps a function that returns a promise: answers to older calls are dropped. */
    function latest(fetcher) {
        var seq = 0;
        return function () {
            var mine = ++seq;
            return Promise.resolve(fetcher.apply(null, arguments)).then(function (value) {
                if (mine !== seq) throw {stale: true};
                return value;
            }, function (error) {
                if (mine !== seq) throw {stale: true};
                throw error;
            });
        };
    }

    // CSI (colours, cursor), OSC (titles, links) and the remaining two-character escapes.
    var CSI = /\x1b\[[0-?]*[ -/]*[@-~]/g;
    var OSC = /\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g;
    var CHARSET = /\x1b[()*+][0-9A-Za-z]/g;
    var ESC = /\x1b[@-Z\\-_]?/g;
    var CTRL = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g;

    function stripAnsi(text) {
        return String(text == null ? '' : text).replace(OSC, '').replace(CSI, '').replace(CHARSET, '').replace(ESC, '').replace(CTRL, '');
    }

    /* A progress line rewritten with "\r" keeps only its last state. */
    function carriage(text) {
        return text.replace(/\r\n/g, '\n').split('\n').map(function (line) {
            var i = line.lastIndexOf('\r');
            return i < 0 ? line : line.slice(i + 1);
        }).join('\n');
    }

    var MAX_LOG = 400000;

    function LogView(pre, opts) {
        this.pre = pre;
        this.max = (opts && opts.max) || MAX_LOG;
        this.done = '';       // whole lines, cleaned
        this.pending = '';    // the last line, still open to "\r" rewrites
        this.text = '';
        this.follow = true;
        var self = this;
        if (pre && pre.addEventListener) {
            pre.addEventListener('scroll', function () { self.follow = self.atBottom(); });
        }
    }

    LogView.prototype.atBottom = function () {
        var p = this.pre;
        return !p || p.scrollHeight - p.scrollTop - p.clientHeight < 40;
    };

    LogView.prototype.render = function () {
        this.text = this.done + carriage(this.pending);
        this.pre.textContent = this.text;
        if (this.follow) this.pre.scrollTop = this.pre.scrollHeight;
    };

    LogView.prototype.append = function (chunk) {
        if (!chunk) return;
        this.follow = this.atBottom();
        var joined = this.pending + stripAnsi(chunk);
        var cut = joined.lastIndexOf('\n');
        if (cut >= 0) {
            this.done += carriage(joined.slice(0, cut + 1));
            this.pending = joined.slice(cut + 1);
        } else {
            this.pending = joined;
        }
        if (this.done.length > this.max) {
            var from = this.done.indexOf('\n', this.done.length - this.max);
            this.done = this.done.slice(from < 0 ? this.done.length - this.max : from + 1);
        }
        this.render();
    };

    LogView.prototype.set = function (text) {
        this.done = '';
        this.pending = '';
        this.follow = true;
        if (text) this.append(text);
        else this.render();
    };

    /* Asks for the log after the last position until it says done; `source()` gives the request's parameters
     * ({build: id} or {runtime: 1}), or null to stop. */
    function logPoller(opts) {
        var timers = opts.timers || root;
        var timer = null, position = 0, running = false, key = null, failures = 0;

        function schedule(ms) {
            if (timer) timers.clearTimeout(timer);
            timer = timers.setTimeout(tick, ms);
        }

        function tick() {
            timer = null;
            if (!running) return;
            var params = opts.source();
            if (!params) { running = false; return; }
            var mine = key;
            var request = {};
            Object.keys(params).forEach(function (k) { request[k] = params[k]; });
            request.after = position;
            opts.fetch(request).then(function (j) {
                if (!running || mine !== key) return;
                failures = 0;
                if (j.reset) {
                    opts.view.set(j.text || '');
                } else {
                    opts.view.append(j.text || '');
                }
                position = j.next || 0;
                if (opts.onData) opts.onData(j);
                if (j.done) {
                    running = false;
                    if (opts.onDone) opts.onDone(j);
                    return;
                }
                schedule(opts.interval(j));
            }, function (error) {
                if (!running || mine !== key) return;
                failures++;
                if (opts.onError) opts.onError(error);
                if (error && error.busy) { running = false; return; }
                schedule(Math.min(30000, opts.interval({}) * Math.pow(2, failures)));
            });
        }

        return {
            start: function (name) {
                key = name;
                position = 0;
                failures = 0;
                running = true;
                opts.view.set('');
                schedule(0);
            },
            resume: function () {
                if (running) return;
                running = true;
                schedule(0);
            },
            stop: function () {
                running = false;
                if (timer) timers.clearTimeout(timer);
                timer = null;
            },
            get running() { return running; },
            get position() { return position; },
        };
    }

    /* The repository picker's search: after a pause in typing, only the newest answer is shown. */
    function repoSearch(opts) {
        var fetchLatest = latest(opts.fetch);
        var run = debounce(function (q) {
            fetchLatest(q).then(opts.onResults, function (error) {
                if (error && error.stale) return;
                if (opts.onError) opts.onError(error);
            });
        }, opts.delay == null ? 250 : opts.delay, opts.timers);
        return {input: run, cancel: run.cancel, flush: run.flush};
    }

    /* The address check: normalized as typed, the site says whether it is free. */
    function normalizeSlug(value) {
        return String(value || '').toLowerCase().replace(/[\s_.]+/g, '-').replace(/[^a-z0-9-]/g, '')
            .replace(/-{2,}/g, '-').replace(/^-+/, '').slice(0, 40);
    }

    function slugCheck(opts) {
        var fetchLatest = latest(opts.fetch);
        var run = debounce(function (slug) {
            if (!slug) { opts.onResult({ok: false, empty: true}); return; }
            fetchLatest(slug).then(opts.onResult, function (error) {
                if (error && error.stale) return;
                opts.onResult({ok: false, error: error && error.error});
            });
        }, opts.delay == null ? 300 : opts.delay, opts.timers);
        return {input: function (value) { run(normalizeSlug(value)); }, cancel: run.cancel, flush: run.flush};
    }

    function mask(value) {
        return value ? '••••••••' : '';
    }

    function duration(seconds) {
        if (seconds == null) return '';
        seconds = Math.max(0, Math.round(seconds));
        if (seconds < 60) return seconds + ' s';
        var m = Math.floor(seconds / 60), s = seconds % 60;
        if (m < 60) return m + ':' + (s < 10 ? '0' : '') + s;
        var h = Math.floor(m / 60);
        m %= 60;
        return h + ':' + (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
    }

    function when(iso, lang) {
        if (!iso) return '';
        var d = new Date(iso);
        if (isNaN(d.getTime())) return '';
        try {
            return d.toLocaleString(lang || undefined, {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
        } catch (e) {
            return d.toISOString().slice(0, 16).replace('T', ' ');
        }
    }

    function day(iso, lang) {
        if (!iso) return '';
        var d = new Date(iso.length === 10 ? iso + 'T12:00:00' : iso);
        if (isNaN(d.getTime())) return '';
        try {
            return d.toLocaleDateString(lang || undefined, {day: 'numeric', month: 'short', year: 'numeric'});
        } catch (e) {
            return iso.slice(0, 10);
        }
    }

    /* "d" of an SVG path over `values` in a w×h box (gaps for nulls), and the largest value it was scaled to. */
    function chartPath(values, w, h, max) {
        var nums = (values || []).map(function (v) { return v == null || isNaN(v) ? null : +v; });
        var top = max || Math.max.apply(null, [0].concat(nums.filter(function (v) { return v !== null; })));
        if (!top) top = 1;
        var n = nums.length;
        var step = n > 1 ? w / (n - 1) : 0;
        var d = '', pen = false;
        nums.forEach(function (v, i) {
            if (v === null) { pen = false; return; }
            var x = n > 1 ? i * step : w / 2;
            var y = h - (Math.min(v, top) / top) * h;
            d += (pen ? 'L' : 'M') + (Math.round(x * 10) / 10) + ' ' + (Math.round(y * 10) / 10);
            pen = true;
        });
        return {d: d, max: top};
    }

    var SVG = 'http://www.w3.org/2000/svg';

    /* A small line chart: the line, the area under it, the largest and the last value. */
    function chart(box, values, opts) {
        opts = opts || {};
        var doc = box.ownerDocument || root.document;
        var w = 300, h = 80;
        box.textContent = '';
        var has = (values || []).some(function (v) { return v != null; });
        if (!has) {
            var empty = doc.createElement('div');
            empty.className = 'hs-chart-empty st-muted st-small';
            empty.textContent = opts.empty || '';
            box.appendChild(empty);
            return null;
        }
        var path = chartPath(values, w, h);
        var svg = doc.createElementNS(SVG, 'svg');
        svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
        svg.setAttribute('preserveAspectRatio', 'none');
        svg.setAttribute('class', 'hs-chart-svg');
        svg.setAttribute('role', 'img');
        if (opts.label) svg.setAttribute('aria-label', opts.label);
        var area = doc.createElementNS(SVG, 'path');
        area.setAttribute('class', 'hs-chart-area');
        area.setAttribute('d', path.d.replace(/M/g, 'L').replace(/^L/, 'M') + 'L' + w + ' ' + h + 'L0 ' + h + 'Z');
        var line = doc.createElementNS(SVG, 'path');
        line.setAttribute('class', 'hs-chart-line');
        line.setAttribute('d', path.d);
        line.setAttribute('vector-effect', 'non-scaling-stroke');
        svg.appendChild(area);
        svg.appendChild(line);
        box.appendChild(svg);
        var last = null;
        for (var i = values.length - 1; i >= 0; i--) if (values[i] != null) { last = values[i]; break; }
        var meta = doc.createElement('div');
        meta.className = 'hs-chart-meta st-muted st-small';
        var fmt = opts.format || function (v) { return String(Math.round(v * 10) / 10); };
        meta.textContent = (opts.lastLabel || '') + ' ' + fmt(last) + ' · ' + (opts.maxLabel || '') + ' ' + fmt(path.max);
        box.appendChild(meta);
        return path;
    }

    /* Renaming in place: the text turns into a field; Enter or leaving saves, Esc cancels. */
    function inlineEdit(holder, value, opts) {
        var doc = holder.ownerDocument || root.document;
        var input = doc.createElement('input');
        input.type = 'text';
        input.className = 'st-input hs-inline';
        input.value = value || '';
        input.maxLength = opts.max || 60;
        input.placeholder = opts.placeholder || '';
        input.setAttribute('aria-label', opts.placeholder || '');
        var old = Array.prototype.slice.call(holder.childNodes);
        holder.textContent = '';
        holder.appendChild(input);
        var done = false;
        function restore(textValue) {
            holder.textContent = '';
            if (textValue != null) holder.textContent = textValue;
            else old.forEach(function (n) { holder.appendChild(n); });
        }
        function finish(keep) {
            if (done) return;
            done = true;
            var next = input.value.trim();
            if (keep && next && next !== (value || '')) {
                restore(next);
                Promise.resolve(opts.save(next)).catch(function () { restore(null); });
            } else {
                restore(null);
            }
            if (opts.onClose) opts.onClose();
        }
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); finish(true); }
            else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
        });
        input.addEventListener('blur', function () { finish(true); });
        if (input.focus) input.focus();
        if (input.select) input.select();
        return {input: input, cancel: function () { finish(false); }};
    }

    function copy(textValue) {
        var nav = root.navigator;
        if (nav && nav.clipboard && nav.clipboard.writeText) return nav.clipboard.writeText(textValue);
        return new Promise(function (resolve, reject) {
            var doc = root.document;
            var area = doc.createElement('textarea');
            area.value = textValue;
            area.setAttribute('readonly', '');
            area.style.position = 'fixed';
            area.style.opacity = '0';
            doc.body.appendChild(area);
            area.select();
            var ok = false;
            try { ok = doc.execCommand('copy'); } catch (e) { ok = false; }
            area.remove();
            if (ok) resolve(); else reject();
        });
    }

    /* Phones: a field that gets the focus, or that the opening keyboard covers, is brought into view. */
    function isField(el) {
        if (!el || !el.tagName) return false;
        if (el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') return true;
        if (el.tagName !== 'INPUT') return false;
        return !/^(checkbox|radio|button|submit|reset|file|hidden)$/i.test(el.type || 'text');
    }

    function covered(el, vv, win) {
        if (!el.getBoundingClientRect) return false;
        var rect = el.getBoundingClientRect();
        var top = vv ? vv.offsetTop : 0;
        var bottom = vv ? vv.offsetTop + vv.height : win.innerHeight;
        return rect.bottom > bottom - 8 || rect.top < top + 8;
    }

    function keepInView(doc, win) {
        win = win || root;
        doc = doc || win.document;
        var vv = win.visualViewport;
        function bring() {
            var el = doc.activeElement;
            if (isField(el) && covered(el, vv, win) && el.scrollIntoView) {
                el.scrollIntoView({block: 'center', behavior: 'smooth'});
            }
        }
        doc.addEventListener('focusin', function (e) {
            if (isField(e.target)) win.setTimeout(bring, 300);
        });
        if (vv) vv.addEventListener('resize', bring);
        return bring;
    }

    /* The buttons a project's page shows for its status and the viewer's rights ({manage, restart}). */
    function actionsFor(state, perms) {
        var s = state.status, out = [];
        if (s === 'deleting') return perms.manage && state.detail ? ['delete'] : out;  // the agent refused: again
        if (s === 'archived') return perms.manage ? ['unarchive', 'delete'] : [];
        if (s === 'blocked') return perms.manage ? ['delete'] : [];
        var awake = s === 'running' || s === 'sleeping';
        if (perms.manage && state.kind === 'web') out.push('rebuild');
        if (perms.restart && (awake || s === 'error')) out.push('restart');
        if (perms.manage && awake) out.push('stop');
        if (perms.manage && (s === 'stopped' || (s === 'error' && (state.current_build || state.kind === 'app')))) out.push('start');
        if (perms.manage && state.rollback) out.push('rollback');
        if (perms.manage) out.push('delete');
        return out;
    }

    function toast(message, kind) {
        if (root.OlympUI) root.OlympUI.toast(message, kind);
    }

    root.OlympHosting = {
        get: get, post: post, query: query, debounce: debounce, latest: latest, stripAnsi: stripAnsi,
        carriage: carriage, LogView: LogView, logPoller: logPoller, statusTone: statusTone, changing: changing,
        repoSearch: repoSearch, slugCheck: slugCheck, normalizeSlug: normalizeSlug, mask: mask, duration: duration,
        when: when, day: day, chartPath: chartPath, chart: chart, inlineEdit: inlineEdit, copy: copy, keepInView: keepInView,
        isField: isField, toast: toast, actionsFor: actionsFor,
    };
})(window);
