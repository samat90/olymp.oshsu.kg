/* Tests of the platform owner's pages of «Проекты» (resources/hosting/admin.js): charts for a day, a week and a month,
 * live search, actions in rows with the site's own confirmation window, number fields, the refresh of the live part,
 * build logs and the old domain filled in the settings.
 *
 *     node scripts/dev/test_hosting_admin.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

// Objects made inside the script's context have that context's prototypes: compare them as JSON.
const same = (a, b) => assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b);
const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'hosting', 'admin.js'), 'utf8');

function camel(name) { return name.replace(/-([a-z])/g, (_, c) => c.toUpperCase()); }

/* A selector of the kinds the script uses: "tag.class[data-x=\"v\"][attr]", comma lists, no descendants. */
function matches(node, selector) {
    return selector.split(',').some((one) => {
        const m = /^([a-z]+)?((?:\.[\w-]+)*)((?:\[[\w-]+(?:="[^"]*")?\])*)$/i.exec(one.trim());
        if (!m) throw new Error('selector not supported: ' + one);
        if (m[1] && node.tagName !== m[1].toUpperCase()) return false;
        const classes = (node.className || '').split(/\s+/);
        if (m[2] && !m[2].split('.').filter(Boolean).every((c) => classes.includes(c))) return false;
        const attrs = m[3].match(/\[[^\]]+\]/g) || [];
        return attrs.every((a) => {
            const [, name, value] = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(a);
            const actual = node.getAttribute(name);
            return value === undefined ? actual !== null : actual === value;
        });
    });
}

let doc;

function el(tag, props) {
    const listeners = {};
    const n = {
        tagName: tag.toUpperCase(), children: [], dataset: {}, attrs: {}, className: '', value: '', hidden: false,
        open: false, checked: false, type: '', name: '', listeners, parentNode: null, text: '', html: null,
        classList: {
            add(c) { const s = new Set(n.className.split(/\s+/).filter(Boolean)); s.add(c); n.className = [...s].join(' '); },
            remove(c) { n.className = n.className.split(/\s+/).filter((x) => x && x !== c).join(' '); },
            contains(c) { return n.className.split(/\s+/).includes(c); },
        },
        addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
        appendChild(c) { c.parentNode = n; n.children.push(c); return c; },
        removeChild(c) { n.children.splice(n.children.indexOf(c), 1); c.parentNode = null; return c; },
        replaceChild(fresh, old) {
            const i = n.children.indexOf(old);
            n.children[i] = fresh;
            fresh.parentNode = n;
            old.parentNode = null;
            return old;
        },
        setAttribute(k, v) { if (k.startsWith('data-')) n.dataset[camel(k.slice(5))] = String(v); else n.attrs[k] = String(v); },
        getAttribute(k) {
            if (k.startsWith('data-')) { const v = n.dataset[camel(k.slice(5))]; return v === undefined ? null : v; }
            if (k in n.attrs) return n.attrs[k];
            return null;
        },
        hasAttribute(k) { return n.getAttribute(k) !== null; },
        closest(sel) { for (let x = n; x; x = x.parentNode) if (x.tagName && matches(x, sel)) return x; return null; },
        contains(x) { for (; x; x = x.parentNode) if (x === n) return true; return false; },
        querySelectorAll(sel) {
            const found = [];
            const walk = (x) => x.children.forEach((c) => { if (matches(c, sel)) found.push(c); walk(c); });
            walk(n);
            return found;
        },
        querySelector(sel) { return n.querySelectorAll(sel)[0] || null; },
        focus() { doc.activeElement = n; },
        get firstElementChild() { return n.children[0] || null; },
        set innerHTML(v) {
            n.html = v;
            n.children = [];
            const m = /^<(\w+)[^>]*?data-row="([^"]*)"/.exec(v);
            if (m) n.appendChild(el(m[1], {dataset: {row: m[2]}}));
        },
        get innerHTML() { return n.html; },
        set textContent(v) { n.text = String(v); },
        get textContent() { return n.text; },
    };
    Object.assign(n, props || {});
    if (props && props.dataset) n.dataset = Object.assign({}, props.dataset);
    return n;
}

function fire(target, type, extra) {
    const ev = Object.assign({type, target, prevented: false, preventDefault() { this.prevented = true; }}, extra || {});
    (doc.listeners[type] || []).forEach((fn) => fn(ev));
    return ev;
}

function tick() { return new Promise((resolve) => setImmediate(resolve)); }
async function settle() { for (let i = 0; i < 8; i++) await tick(); }

function page(opts) {
    opts = opts || {};
    doc = el('document');
    doc.body = el('body');
    doc.appendChild(doc.body);
    doc.hidden = false;
    doc.activeElement = doc.body;
    doc.readyState = 'complete';
    doc.getElementById = (id) => {
        let found = null;
        const walk = (x) => x.children.forEach((c) => { if (c.id === id) found = found || c; walk(c); });
        walk(doc);
        return found;
    };
    doc.createElement = (tag) => el(tag);
    const live = el('div', {id: 'ha-live', dataset: {refresh: '30'}});
    doc.body.appendChild(live);
    const calls = [];
    const answers = opts.answers || [];
    const toasts = [];
    const confirms = [];
    const storage = {};
    const win = {
        document: doc,
        OLYMP_HA: {refresh: 30, action: '/projects/admin/action', userAction: '/projects/admin/user-action',
                   metrics: '/projects/admin/metrics', queue: '/projects/admin/queue', csrf: 'tok',
                   t: {error: 'Не получилось', deleteProject: 'Удалить проект %s?', delete: 'Удалить',
                       cpu: 'Процессор', mem: 'Память', disk: 'Диск', noData: 'Данных нет', of: 'из', gb: 'ГБ',
                       mb: 'МБ', badNumber: 'Неверное число', empty: 'Пусто'}},
        OlympUI: {
            toast(text, kind) { toasts.push([text, kind]); },
            confirm(text, o) { confirms.push([text, o]); return Promise.resolve(opts.yes !== false); },
        },
        URLSearchParams,
        location: {pathname: opts.path || '/projects/admin/projects', search: opts.search || ''},
        history: {states: [], replaceState(a, b, url) { this.states.push(url); }},
        localStorage: {getItem: (k) => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); }},
        intervals: [],
        setInterval(fn, ms) { this.intervals.push([fn, ms]); return this.intervals.length; },
        setTimeout, clearTimeout,
        fetch(url, init) {
            calls.push({url, init: init || {}});
            const next = typeof answers === 'function' ? answers(url, init) : (answers.shift() || {});
            const status = next.status || 200;
            return Promise.resolve({
                ok: status < 400, status,
                json: () => Promise.resolve(next.json || {}),
                text: () => Promise.resolve(next.text || ''),
            });
        },
    };
    win.window = win;
    if (opts.build) opts.build(doc, live);
    vm.createContext(win);
    vm.runInContext(SOURCE, win);
    return {win, doc, live, calls, toasts, confirms, storage, A: win.OlympHostingAdmin, ui: win.OlympHostingAdmin.page};
}

function row(id, extra) {
    const r = el('details', Object.assign({className: 'ha-row', dataset: {row: 'p' + id, project: String(id)}}, extra));
    return r;
}

function body(call) { return new URLSearchParams(call.init.body.toString()); }

// ---------------------------------------------------------------- pure functions

test('numbers: empty is null, limits and decimals are checked', () => {
    const {A} = page();
    same(A.parseNumber('', 1, 10), {ok: true, value: null});
    same(A.parseNumber(' 5 ', 1, 10), {ok: true, value: 5});
    assert.strictEqual(A.parseNumber('0', 1, 10).ok, false);
    assert.strictEqual(A.parseNumber('11', 1, 10).ok, false);
    assert.strictEqual(A.parseNumber('1.5', 0, 10).ok, false);
    same(A.parseNumber('1,5', 0.05, 64, true), {ok: true, value: 1.5});
    assert.strictEqual(A.parseNumber('abc', null, null, true).ok, false);
    assert.strictEqual(A.parseNumber('-3', null, null).ok, false);
});

test('chart paths for a day, a week and a month', () => {
    const {A} = page();
    for (const [n, period] of [[144, 'day'], [168, 'week'], [150, 'month']]) {
        const values = Array.from({length: n}, (_, i) => i % 100);
        const p = A.chartPath(values, 300, 100, 100);
        const points = p.line.slice(1).split(' L');
        assert.strictEqual(points.length, n, period);
        assert.strictEqual(points[0], '0 100');
        assert.strictEqual(points[n - 1].split(' ')[0], '300');
        assert.ok(p.area.startsWith('M0 100 L0 100') && p.area.endsWith('L300 100 Z'), period);
        const svg = A.chartSvg(values.map((_, i) => new Date(Date.UTC(2026, 11, 1) + i * 3600000).toISOString()),
                               values, 100, period, 'CPU');
        assert.ok(svg.includes('<path class="ha-line" d="M0 100'), period);
        assert.strictEqual((svg.match(/<span>/g) || []).length, 4, period);
    }
});

test('a gap in the figures breaks the line; values over the top stay inside', () => {
    const {A} = page();
    const p = A.chartPath([10, null, 20, 30], 300, 100, 20);
    assert.strictEqual(p.line, 'M0 50 M200 0 L300 0');
    assert.strictEqual((p.area.match(/Z/g) || []).length, 2);
    assert.strictEqual(A.chartPath([], 300, 100, 1).line, '');
    assert.strictEqual(A.chartSvg([], [], 100, 'day', 'x'), '');
    assert.strictEqual(A.chartPath([5], 300, 100, 10).line, 'M150 50');
    assert.strictEqual(A.chartPath([0, 0], 300, 100, 0).line, 'M0 100 L300 100');
});

test('ticks: hours for a day, dates for a week and a month', () => {
    const {A} = page();
    const times = [new Date(2026, 11, 28, 9, 5).toISOString(), new Date(2026, 11, 29, 14, 30).toISOString()];
    same(A.ticks(times, 'day'), ['09:05', '14:30']);
    same(A.ticks(times, 'week'), ['28.12', '29.12']);
    same(A.ticks(times, 'month'), ['28.12', '29.12']);
    same(A.ticks([], 'day'), []);
});

test('figures beside the charts', () => {
    const {A} = page();
    const t = {of: 'из', gb: 'ГБ', mb: 'МБ'};
    assert.strictEqual(A.formatValue('cpu', {cpu: [10, 37.4]}, t), '37%');
    assert.strictEqual(A.formatValue('mem', {mem: [26.9], mem_mb: [2150], mem_total: 8000}, t), '2.1 ГБ из 7.8 ГБ');
    assert.strictEqual(A.formatValue('disk', {disk: [1], disk_mb: [700], disk_total: 0}, t), '700 МБ');
    assert.strictEqual(A.formatValue('disk', {disk: [41.6]}, t), '42%');
    assert.strictEqual(A.formatValue('mem', {mem: [], mem_mb: []}, t), '');
    assert.strictEqual(A.chartMax([20, 50]), 100);
    assert.strictEqual(A.chartMax([180]), 180);
    assert.strictEqual(A.chartMax([]), 100);
    assert.strictEqual(A.last([1, 2, null]), 2);
    assert.strictEqual(A.last([]), null);
});

test('query and fragment addresses', () => {
    const {A} = page();
    assert.strictEqual(A.query([{name: 'q', value: ' a b '}, {name: 'status', value: ''}, {name: '', value: 'x'}]), 'q=a%20b');
    assert.strictEqual(A.withFragment('/p'), '/p?fragment=1');
    assert.strictEqual(A.withFragment('/p?q=1'), '/p?q=1&fragment=1');
    assert.strictEqual(A.addDays(new Date(2026, 11, 29, 10, 7), 30), '2027-01-28T10:07');
});

// ---------------------------------------------------------------- the dashboard

test('charts load for the stored period and switch with the buttons', async () => {
    const series = {t: [new Date().toISOString(), new Date().toISOString()], cpu: [10, 40], mem: [12.2, 25],
                    disk: [4, 5], mem_mb: [1000, 2048], disk_mb: [5000, 6000], mem_total: 8192, disk_total: 0};
    const ctx = page({
        path: '/projects/admin/',
        answers: () => ({json: series}),
        build(d, live) {
            const charts = el('div', {id: 'ha-charts'});
            d.body.appendChild(charts);
            for (const k of ['cpu', 'mem', 'disk']) {
                charts.appendChild(el('div', {dataset: {chart: k}}));
                charts.appendChild(el('span', {dataset: {value: k}}));
            }
            for (const p of ['day', 'week', 'month']) d.body.appendChild(el('button', {className: 'ha-period', dataset: {period: p}}));
        },
    });
    ctx.storage['ha-period'] = 'week';
    await settle();
    assert.strictEqual(ctx.calls[0].url, '/projects/admin/metrics?period=day');   // stored after boot: read once
    const cpu = ctx.doc.querySelector('[data-chart="cpu"]');
    assert.ok(cpu.innerHTML.includes('<svg'));
    assert.strictEqual(ctx.doc.querySelector('[data-value="mem"]').textContent, '2 ГБ из 8 ГБ');
    assert.strictEqual(ctx.doc.querySelector('[data-value="cpu"]').textContent, '40%');
    fire(ctx.doc.querySelector('[data-period="month"]'), 'click');
    await settle();
    assert.strictEqual(ctx.calls[1].url, '/projects/admin/metrics?period=month');
    assert.strictEqual(ctx.storage['ha-period'], 'month');
    assert.ok(ctx.doc.querySelector('[data-period="month"]').className.includes('ha-period-on'));
    assert.ok(!ctx.doc.querySelector('[data-period="day"]').className.includes('ha-period-on'));
    assert.strictEqual(ctx.win.intervals[0][1], 30000);
});

test('no figures: the charts say so', async () => {
    const ctx = page({
        path: '/projects/admin/',
        answers: () => ({json: {t: [], cpu: [], mem: [], disk: []}}),
        build(d) {
            const charts = el('div', {id: 'ha-charts'});
            d.body.appendChild(charts);
            charts.appendChild(el('div', {dataset: {chart: 'cpu'}}));
        },
    });
    await settle();
    assert.ok(ctx.doc.querySelector('[data-chart="cpu"]').innerHTML.includes('Данных нет'));
});

// ---------------------------------------------------------------- live search and refresh

function searchPage(answers) {
    let input, select;
    const ctx = page({
        answers,
        build(d, live) {
            const form = el('form', {dataset: {search: '#ha-live'}});
            input = el('input', {type: 'search', name: 'q'});
            select = el('select', {name: 'status'});
            form.appendChild(input);
            form.appendChild(select);
            d.body.children.unshift(form);
            form.parentNode = d.body;
        },
    });
    return Object.assign(ctx, {input, select});
}

test('live search follows the box after a pause and keeps the address', async () => {
    const ctx = searchPage(() => ({text: '<div class="ha-list">found</div>'}));
    ctx.input.value = 'al';
    fire(ctx.input, 'input');
    ctx.input.value = 'alpha';
    fire(ctx.input, 'input');
    assert.strictEqual(ctx.calls.length, 0);
    await new Promise((r) => setTimeout(r, 300));
    await settle();
    assert.strictEqual(ctx.calls.length, 1);
    assert.strictEqual(ctx.calls[0].url, '/projects/admin/projects?q=alpha&fragment=1');
    assert.strictEqual(ctx.live.innerHTML, '<div class="ha-list">found</div>');
    same(ctx.win.history.states, ['/projects/admin/projects?q=alpha']);
    ctx.select.value = 'error';
    fire(ctx.select, 'change');
    await settle();
    assert.strictEqual(ctx.calls[1].url, '/projects/admin/projects?q=alpha&status=error&fragment=1');
    const ev = fire(ctx.input.parentNode, 'submit');
    assert.ok(ev.prevented);
});

test('a late answer of an older search is dropped', async () => {
    const resolvers = [];
    const ctx = searchPage();
    ctx.win.fetch = (url) => new Promise((resolve) => {
        resolvers.push(() => resolve({ok: true, text: () => Promise.resolve(url)}));
    });
    ctx.input.value = 'a';
    ctx.ui.search(ctx.input.parentNode, true);
    ctx.input.value = 'ab';
    ctx.ui.search(ctx.input.parentNode, true);
    resolvers[1]();
    await settle();
    resolvers[0]();
    await settle();
    assert.strictEqual(ctx.live.innerHTML, '/projects/admin/projects?q=ab&fragment=1');
});

test('refresh skips an open row, a shown log and a focused field', async () => {
    const ctx = page({answers: () => ({text: 'fresh'}), search: '?q=x'});
    const r = row(1);
    ctx.live.appendChild(r);
    r.open = true;
    await ctx.ui.reload(false);
    assert.strictEqual(ctx.calls.length, 0);
    r.open = false;
    const log = el('pre', {className: 'ha-log'});
    ctx.live.appendChild(log);
    await ctx.ui.reload(false);
    assert.strictEqual(ctx.calls.length, 0);
    log.hidden = true;
    const field = el('input');
    ctx.live.appendChild(field);
    field.focus();
    await ctx.ui.reload(false);
    assert.strictEqual(ctx.calls.length, 0);
    ctx.doc.activeElement = ctx.doc.body;
    await ctx.ui.reload(false);
    assert.strictEqual(ctx.calls[0].url, '/projects/admin/projects?q=x&fragment=1');
    assert.strictEqual(ctx.live.innerHTML, 'fresh');
    ctx.doc.hidden = true;
    await ctx.ui.reload(false);
    assert.strictEqual(ctx.calls.length, 1);
});

// ---------------------------------------------------------------- actions

function actionPage(answers, opts) {
    let r;
    const ctx = page(Object.assign({
        answers,
        build(d, live) {
            const list = el('div', {className: 'ha-list'});
            live.appendChild(list);
            r = row(5);
            list.appendChild(r);
        },
    }, opts || {}));
    return Object.assign(ctx, {row: r});
}

test('delete asks in the site window and replaces the row, kept open', async () => {
    const ctx = actionPage([{json: {ok: true, message: 'Проект удаляется', row: '<details class="ha-row" data-row="p5">'}}]);
    ctx.row.open = true;
    const button = el('button', {dataset: {act: 'delete', ask: 'deleteProject', askYes: 'delete', name: 'site'}});
    ctx.row.appendChild(button);
    const ev = fire(button, 'click');
    assert.ok(ev.prevented);
    await settle();
    same(ctx.confirms, [['Удалить проект site?', {yes: 'Удалить'}]]);
    assert.strictEqual(ctx.calls.length, 1);
    const call = ctx.calls[0];
    assert.strictEqual(call.url, '/projects/admin/action');
    assert.strictEqual(call.init.method, 'POST');
    assert.strictEqual(call.init.headers['X-CSRFToken'], 'tok');
    assert.strictEqual(body(call).get('action'), 'delete');
    assert.strictEqual(body(call).get('project'), '5');
    const fresh = ctx.live.querySelector('.ha-list').children[0];
    assert.notStrictEqual(fresh, ctx.row);
    assert.strictEqual(fresh.dataset.row, 'p5');
    assert.strictEqual(fresh.open, true);
    same(ctx.toasts, [['Проект удаляется', 'success']]);
});

test('a "no" in the window sends nothing', async () => {
    const ctx = actionPage([], {yes: false});
    const button = el('button', {dataset: {act: 'delete', ask: 'deleteProject', name: 'x'}});
    ctx.row.appendChild(button);
    fire(button, 'click');
    await settle();
    assert.strictEqual(ctx.confirms.length, 1);
    assert.strictEqual(ctx.calls.length, 0);
});

test('a refusal is shown as an error notice and the row stays', async () => {
    const ctx = actionPage([{status: 400, json: {error: 'Нет прошлой сборки'}}]);
    const button = el('button', {dataset: {act: 'rollback'}});
    ctx.row.appendChild(button);
    fire(button, 'click');
    await settle();
    same(ctx.toasts, [['Нет прошлой сборки', 'error']]);
    assert.strictEqual(ctx.live.querySelector('.ha-list').children[0], ctx.row);
    assert.ok(!ctx.row.className.includes('ha-busy'));
    assert.strictEqual(ctx.confirms.length, 0);
});

test('number fields are checked before sending', async () => {
    const ctx = actionPage([{json: {ok: true, message: 'Лимиты сохранены', row: '<details data-row="p5">'}}]);
    const form = el('form', {dataset: {act: 'limits'}});
    const mem = el('input', {type: 'number', name: 'memory_mb', value: '10'});
    mem.attrs = {min: '32', max: '262144'};
    const cpus = el('input', {type: 'number', name: 'cpus', value: '1,5'});
    cpus.attrs = {min: '0.05', max: '64', step: '0.05'};
    const disk = el('input', {type: 'number', name: 'disk_mb', value: ''});
    disk.attrs = {min: '64', max: '10000000'};
    [mem, cpus, disk].forEach((f) => form.appendChild(f));
    ctx.row.appendChild(form);
    let ev = fire(form, 'submit');
    assert.ok(ev.prevented);
    await settle();
    assert.strictEqual(ctx.calls.length, 0);
    same(ctx.toasts, [['Неверное число: 32–262144', 'error']]);
    assert.strictEqual(ctx.doc.activeElement, mem);
    mem.value = '1024';
    ev = fire(form, 'submit');
    await settle();
    const sent = body(ctx.calls[0]);
    assert.strictEqual(sent.get('action'), 'limits');
    assert.strictEqual(sent.get('memory_mb'), '1024');
    assert.strictEqual(sent.get('cpus'), '1,5');
    assert.strictEqual(sent.get('disk_mb'), '');
});

test('toggles, extra values of buttons and the users list', async () => {
    const ctx = actionPage(() => ({json: {ok: true, message: 'ok', row: ''}}));
    const box = el('input', {type: 'checkbox', checked: true, dataset: {toggle: 'always_on'}});
    ctx.row.appendChild(box);
    fire(box, 'change');
    await settle();
    let sent = body(ctx.calls[0]);
    assert.strictEqual(sent.get('action'), 'always_on');
    assert.strictEqual(sent.get('value'), '1');
    assert.strictEqual(ctx.live.querySelector('.ha-list').children.length, 0);   // an empty row: removed

    const ctx2 = actionPage(() => ({json: {ok: true, message: 'ok'}, text: 'reloaded'}));
    const semester = el('button', {dataset: {act: 'extend', semester: '1'}});
    ctx2.row.appendChild(semester);
    fire(semester, 'click');
    await settle();
    sent = body(ctx2.calls[0]);
    assert.strictEqual(sent.get('semester'), '1');
    assert.strictEqual(ctx2.calls[1].url, '/projects/admin/projects?fragment=1');   // no row in the answer
    assert.strictEqual(ctx2.live.innerHTML, 'reloaded');

    const ctx3 = page({answers: [{json: {ok: true, message: 'Квота сохранена', row: '<details data-row="u9">'}}]});
    const user = el('details', {dataset: {row: 'u9', user: '9'}});
    ctx3.live.appendChild(user);
    const form = el('form', {dataset: {act: 'quota'}});
    const field = el('input', {type: 'number', name: 'projects', value: '5'});
    field.attrs = {min: '0', max: '1000'};
    form.appendChild(field);
    user.appendChild(form);
    fire(form, 'submit');
    await settle();
    assert.strictEqual(ctx3.calls[0].url, '/projects/admin/user-action');
    sent = body(ctx3.calls[0]);
    assert.strictEqual(sent.get('user'), '9');
    assert.strictEqual(sent.get('projects'), '5');
    assert.strictEqual(sent.get('project'), null);
});

test('cancel of a build sends its number', async () => {
    const ctx = page({answers: () => ({json: {ok: true, message: 'Сборка отменена', row: ''}, text: 'q'}),
                      path: '/projects/admin/queue'});
    const b = el('div', {className: 'ha-build', dataset: {row: 'b7', project: '3'}});
    ctx.live.appendChild(b);
    const button = el('button', {dataset: {act: 'cancel_build', build: '7'}});
    b.appendChild(button);
    fire(button, 'click');
    await settle();
    const sent = body(ctx.calls[0]);
    assert.strictEqual(sent.get('build'), '7');
    assert.strictEqual(sent.get('project'), '3');
});

// ---------------------------------------------------------------- logs and settings

test('a build log opens on demand and closes again', async () => {
    const ctx = page({answers: [{json: {log: 'npm install\nok'}}], path: '/projects/admin/queue'});
    const box = el('pre', {className: 'ha-log', hidden: true, dataset: {logBox: '7'}});
    ctx.live.appendChild(box);
    const button = el('button', {dataset: {log: '7'}});
    ctx.live.appendChild(button);
    fire(button, 'click');
    await settle();
    assert.strictEqual(ctx.calls[0].url, '/projects/admin/queue?log=7');
    assert.strictEqual(box.textContent, 'npm install\nok');
    assert.strictEqual(box.hidden, false);
    fire(button, 'click');
    await settle();
    assert.strictEqual(box.hidden, true);
    assert.strictEqual(ctx.calls.length, 1);
});

test('a new domain fills the old one and its end; going back clears them', () => {
    let domain, old, until;
    const ctx = page({
        path: '/projects/admin/settings',
        build(d) {
            domain = el('input', {id: 'id_domain', name: 'domain', value: 'oshsu.xyz', dataset: {prev: 'oshsu.xyz', days: '30'}});
            old = el('input', {id: 'id_old_domain', name: 'old_domain'});
            until = el('input', {id: 'id_old_domain_until', name: 'old_domain_until'});
            [domain, old, until].forEach((f) => d.body.appendChild(f));
        },
    });
    domain.value = 'new.kg';
    fire(domain, 'input');
    assert.strictEqual(old.value, 'oshsu.xyz');
    assert.strictEqual(until.value, ctx.A.addDays(new Date(), 30).slice(0, 10) + until.value.slice(10));
    assert.ok(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(until.value));
    domain.value = 'oshsu.xyz';
    fire(domain, 'input');
    assert.strictEqual(old.value, '');
    assert.strictEqual(until.value, '');
    old.value = 'kept.kg';
    domain.value = 'other.kg';
    fire(domain, 'change');
    assert.strictEqual(old.value, 'kept.kg');      // the owner's own value stays
});

test('the script opens none of the browser\'s own dialogs', () => {
    const code = SOURCE.split('\n').filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join('\n');
    assert.ok(!/(^|[^\w.])(alert|prompt|confirm)\s*\(/.test(code));
    assert.ok(/OlympUI\.confirm\(/.test(code));
});
