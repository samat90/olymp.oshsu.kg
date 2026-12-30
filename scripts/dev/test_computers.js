/* Tests of «Мои компьютеры» (resources/computers/computers.js) and of one computer's screen
 * (resources/computers/view.js): live search, actions on the selected computers or on all, the tiles of the
 * screen and the input that is sent only with «Управлять» on.
 *
 *     node scripts/dev/test_computers.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const DIR = path.join(__dirname, '..', '..', 'resources', 'computers');
const LIST = fs.readFileSync(path.join(DIR, 'computers.js'), 'utf8');
const VIEW = fs.readFileSync(path.join(DIR, 'view.js'), 'utf8');
const TOUCH = fs.readFileSync(path.join(DIR, 'touch.js'), 'utf8');

function node(tag, id) {
    const listeners = {};
    const n = {
        tagName: tag.toUpperCase(), id: id || '', children: [], attrs: {}, dataset: {}, hidden: false,
        value: '', checked: false, className: '', text: '', listeners, files: [],
        classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }},
        addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
        fire(type, ev) {
            ev = Object.assign({type, preventDefault() { this.prevented = true; }}, ev || {});
            (listeners[type] || []).forEach((fn) => fn(ev));
            if (this['on' + type]) this['on' + type](ev);
            return ev;
        },
        appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
        focus() { doc.activeElement = this; },
        click() { this.clicked = true; },
        closest(sel) {
            for (let x = this; x; x = x.parentNode) {
                if (sel.startsWith('.') && (x.className || '').split(' ').includes(sel.slice(1))) return x;
                if (sel === '[data-act]' && x.dataset && x.dataset.act) return x;
            }
            return null;
        },
        contains(x) { for (; x; x = x.parentNode) if (x === this) return true; return false; },
        querySelectorAll(sel) {
            // ".a", ".a[data-id=\"1\"]", "[data-room=\"5\"]" and a descendant chain of those.
            const parts = sel.trim().split(/\s+/);
            const match = (c, part) => {
                const m = /^(?:\.([\w-]+))?(?:\[data-([\w-]+)="([^"]*)"\])?$/.exec(part);
                if (!m) return false;
                if (m[1] && !(c.className || '').split(' ').includes(m[1])) return false;
                if (m[2] && String((c.dataset || {})[m[2]]) !== m[3]) return false;
                return true;
            };
            let roots = [this];
            parts.forEach((part) => {
                const found = [];
                const walk = (x) => x.children.forEach((c) => {
                    if (match(c, part) && !found.includes(c)) found.push(c);
                    walk(c);
                });
                roots.forEach(walk);
                roots = found;
            });
            return roots;
        },
        insertBefore(c, ref) {
            const i = ref ? this.children.indexOf(ref) : -1;
            if (i < 0) this.children.push(c); else this.children.splice(i, 0, c);
            c.parentNode = this;
            return c;
        },
        select() {},
        querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
        style: {},
        getContext() { return {drawImage() {}}; },
        getBoundingClientRect() { return {left: 0, top: 0, width: 500, height: 250}; },
        set textContent(v) { this.text = String(v); if (v === '') this.children = []; },
        get textContent() { return this.text; },
        get childNodes() { return this.children; },
    };
    return n;
}

let doc;

function world(ids, extra) {
    const byId = {};
    ids.forEach((id) => { byId[id] = node(id === 'pc-canvas' ? 'canvas' : 'div', id); });
    const toolbarButtons = ['lock', 'unlock'].map((a) => { const b = node('button'); b.dataset.act = a; return b; });
    const calls = [];
    const timers = [];
    doc = {
        hidden: false, activeElement: null, listeners: {},
        getElementById: (id) => byId[id] || null,
        createElement: (tag) => node(tag),
        querySelectorAll: (sel) => (sel === '[data-room-only]' ? [] : toolbarButtons),
        body: node('body'),
        addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
    };
    const responses = [];
    const sandbox = {
        document: doc,
        window: Object.assign({addEventListener() {}, OlympUI: {
            confirm: () => Promise.resolve(true), toast() {}, ask: () => Promise.resolve(null)}}, extra || {}),
        location: {href: ''},
        Image: function () {},
        FormData: function () { this.items = []; this.append = (k, v) => this.items.push([k, String(v)]); },
    localStorage: {getItem: () => null, setItem() {}},
        fetch(url, opts) {
            calls.push({url, opts: opts || {}});
            const r = responses.shift() || {status: 200, json: {}, headers: {}};
            return Promise.resolve({
                ok: r.status < 400, status: r.status,
                json: () => Promise.resolve(r.json === undefined ? undefined : JSON.parse(JSON.stringify(r.json))),
                arrayBuffer: () => Promise.resolve(r.buffer),
                headers: {get: (k) => (r.headers || {})[k] || null},
            });
        },
        setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
        clearTimeout() {},
        clearInterval() {},
        setInterval: (fn, ms) => { timers.push({fn, ms, every: true}); return timers.length; },
        encodeURIComponent, JSON, Object, Number, Math, Promise, DataView, ArrayBuffer, Uint8Array,
    };
    sandbox.window.document = doc;
    sandbox.window.innerWidth = 1200;
    sandbox.window.innerHeight = 800;
    return {byId, calls, timers, responses, sandbox, toolbarButtons};
}

const LIST_IDS = ['pc-grid', 'pc-groups', 'pc-search', 'pc-count', 'pc-status', 'pc-compose', 'pc-text', 'pc-menu',
                  'pc-target', 'pc-file', 'pc-full-row', 'pc-full', 'pc-cancel', 'pc-toolbar', 'pc-share', 'pc-share-list',
                  'pc-share-user', 'pc-share-title', 'pc-share-form', 'pc-share-close'];
const T = {all: 'Все', locked: 'Заблокирован', offline: 'Не в сети', nobody: '—', lock: 'Заблокировать',
           unlock: 'Разблокировать', lockAll: 'Заблокировать все', unlockAll: 'Разблокировать все', selected: 'выбрано',
           shutdown: 'Выключить', restart: 'Перезагрузить', wake: 'Включить', shutdownAll: 'Выключить всех',
           restartAll: 'Перезагрузить всех', wakeAll: 'Включить всех', confirmShutdown: 'Выключить?',
           confirmRestart: 'Перезагрузить?', reinstall: 'Версия %s: переустановите программу',
           updating: 'Версия %s, обновится сама', updateFailed: 'Не обновляется', waking: 'Включаются', noWake: 'Нет включённого компьютера в той же сети:',
           empty: 'Компьютеров нет', nothing: 'Ничего не найдено', sent: 'Отправлено', error: 'Ошибка',
           online: 'в сети', noGroup: 'Без группы', newRoom: 'Новая группа', open: 'Открыть',
           messageDots: 'Сообщение…', fileDots: 'Файл…', clipboardDots: 'Текст в буфер обмена…',
           moveDots: 'Переместить в группу…', renameItem: 'Переименовать', deleteItem: 'Удалить из списка',
           renameRoom: 'Переименовать', deleteRoom: 'Удалить', messageAll: 'Сообщение всем…', fileAll: 'Файл всем…',
           clipboardAll: 'Текст в буфер всем…', confirmDelete: 'Удалить?', deleteGroup: 'Удалить группу?',
           groupName: 'Название группы', access: 'Доступ…', accessTo: 'Доступ к группе', shared: 'Общая',
           owner: 'Владелец', nobodyShared: 'Доступ есть только у вас', removeAccess: 'Убрать', watching: 'смотрит',
           lockedBy: 'заблокировал', offline: 'не в сети', locked: 'заблокирован', nobody: '—'};
const STATE = {
    computers: [
        {id: 1, name: 'PC-01', user: 'Айбек', online: true, locked: false, group: 5, thumb: 0},
        {id: 2, name: 'PC-02', user: 'Нурлан', online: true, locked: true, group: 5, thumb: 0},
        {id: 3, name: 'Учительский', user: '', online: false, locked: false, group: null, thumb: 0},
    ],
    groups: [{id: 5, name: 'Академия', total: 2, online: 2}],
    none: {total: 1, online: 0}, total: 3, online: 2, room: 'all',
};
const ROOM5 = Object.assign({}, STATE, {computers: STATE.computers.slice(0, 2), room: '5'});

async function settle() { for (let i = 0; i < 60; i++) await Promise.resolve(); }

async function startList() {
    const w = world(LIST_IDS);
    w.sandbox.window.OLYMP_PC = {owner: '', csrf: 'x', t: T, state: '/pc/state', watch: '/pc/watch', action: '/pc/action',
                                 file: '/pc/file', group: '/pc/group', thumb: '/pc/0/thumb', open: '/pc/0/'};
    w.responses.push({status: 200, json: {}}, {status: 200, json: STATE});
    vm.runInNewContext(LIST, w.sandbox);
    await settle();
    return w;
}

function tiles(w) { return w.byId['pc-grid'].children.filter((c) => c.className.indexOf('pc-tile') === 0); }
function name(tile) { return tile.children[1].children[1].text; }

test('the grid shows every computer and the count of those online', async () => {
    const w = await startList();
    assert.deepStrictEqual(tiles(w).map(name), ['PC-01', 'PC-02', 'Учительский']);
    assert.strictEqual(w.byId['pc-count'].text, '2 в сети / 3');
    const tabs = w.byId['pc-groups'].children.map((b) => (b.children[0] ? b.children[0].text : b.text));
    assert.deepStrictEqual(tabs, ['Все', 'Академия', 'Без группы', '+']);
    assert.strictEqual(w.byId['pc-groups'].children[1].children[1].text, '2/2');
    assert.ok(tiles(w)[2].className.includes('pc-tile-off'));
});

test('the search follows the box as it is typed in, by name and by the pupil', async () => {
    const w = await startList();
    w.byId['pc-search'].value = 'нурл';
    w.byId['pc-search'].oninput();
    assert.deepStrictEqual(tiles(w).map(name), ['PC-02']);
    w.byId['pc-search'].value = 'zzz';
    w.byId['pc-search'].oninput();
    assert.strictEqual(tiles(w).length, 0);
    assert.strictEqual(w.byId['pc-grid'].children[0].text, 'Ничего не найдено');
});

test('a group loads only its computers and tells the site which one is open', async () => {
    const w = await startList();
    const tab = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    w.calls.length = 0;
    w.responses.push({status: 200, json: {}}, {status: 200, json: ROOM5});
    tab.onclick();
    await settle();
    const watch = w.calls.find((c) => c.url === '/pc/watch');
    assert.ok(watch.opts.body.items.some(([k, v]) => k === 'room' && v === '5'));
    assert.ok(w.calls.some((c) => c.url === '/pc/state?room=5'));
    assert.deepStrictEqual(tiles(w).map(name), ['PC-01', 'PC-02']);
});

test('leaving the page or another group puts the computers back to the rare poll at once', async () => {
    const w = await startList();
    const beacons = [];
    w.sandbox.navigator = {sendBeacon: (url, form) => { beacons.push([url, form.items]); return true; }};
    const tab = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    w.responses.push({status: 200, json: {}}, {status: 200, json: ROOM5});
    tab.onclick();
    await settle();
    assert.strictEqual(beacons.length, 1);
    assert.strictEqual(beacons[0][0], '/pc/watch');
    assert.ok(beacons[0][1].some(([k, v]) => k === 'leave' && v === '1'));
    assert.ok(beacons[0][1].some(([k, v]) => k === 'room' && v === 'all'));
    assert.ok(beacons[0][1].some(([k]) => k === 'csrfmiddlewaretoken'));
});

test('a computer with an old program says so on its tile', async () => {
    const w = await startList();
    w.responses.push({status: 200, json: Object.assign({}, STATE, {computers: [
        Object.assign({}, STATE.computers[0], {version: '1.0.0', update: 'manual'}),
        Object.assign({}, STATE.computers[1], {version: '1.0.6', update: 'old'}),
        Object.assign({}, STATE.computers[2], {version: '1.0.6', update: 'old', update_error: 'нет доступа к GitHub'}),
    ]})});
    w.timers.filter((x) => x.every && x.ms === 2000)[0].fn();
    await settle();
    const notes = tiles(w).map((t) => (t.children.find((c) => (c.className || '').indexOf('pc-ver') >= 0) || {}).text);
    assert.deepStrictEqual(notes, ['Версия 1.0.0: переустановите программу', 'Версия 1.0.6, обновится сама',
                                   'Не обновляется: нет доступа к GitHub']);
});

test('a computer dragged onto a group moves there', async () => {
    const w = await startList();
    const third = tiles(w)[2];
    const ev = {dataTransfer: {setData() {}, effectAllowed: '', dropEffect: ''}, preventDefault() {}};
    third.ondragstart(ev);
    const tab = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    tab.ondragover(ev);
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    tab.ondrop(ev);
    await settle();
    const call = w.calls.find((c) => c.url === '/pc/action');
    assert.deepStrictEqual(JSON.parse(call.opts.body), {action: 'move', ids: [3], owner: '', to: '5'});
});

function menuItems(w) {
    const menu = w.sandbox.document.body.children.find((c) => c.className === 'pc-ctx');
    return menu.hidden ? [] : menu.children.filter((c) => c.className.startsWith('pc-ctx-item'));
}

function pick(w, label) {
    const item = menuItems(w).find((b) => b.text === label);
    assert.ok(item, 'no «' + label + '» in ' + menuItems(w).map((b) => b.text).join(', '));
    item.onclick();
}

test('the right button on a computer opens its menu and acts on it alone', async () => {
    const w = await startList();
    const second = tiles(w)[1];
    second.fire('contextmenu', {clientX: 300, clientY: 200, stopPropagation() {}});
    assert.deepStrictEqual(menuItems(w).map((b) => b.text), ['Открыть', 'Заблокировать', 'Разблокировать',
        'Перезагрузить', 'Выключить', 'Сообщение…', 'Файл…', 'Текст в буфер обмена…', 'Переместить в группу…', 'Переименовать', 'Удалить из списка']);
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    pick(w, 'Заблокировать');
    await settle();
    const call = w.calls.find((c) => c.url === '/pc/action');
    assert.deepStrictEqual(JSON.parse(call.opts.body), {action: 'lock', ids: [2], owner: ''});
    assert.deepStrictEqual(menuItems(w), []);
});

test('with several selected the menu counts them and acts on all of them', async () => {
    const w = await startList();
    tiles(w)[0].onclick();
    tiles(w)[2].onclick();
    tiles(w)[2].fire('contextmenu', {clientX: 10, clientY: 10, stopPropagation() {}});
    const labels = menuItems(w).map((b) => b.text);
    assert.ok(labels.includes('Заблокировать (2)'));
    assert.ok(!labels.includes('Открыть') && !labels.includes('Переименовать'));
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    pick(w, 'Удалить из списка (2)');
    await settle();
    assert.deepStrictEqual(JSON.parse(w.calls.find((c) => c.url === '/pc/action').opts.body).ids, [1, 3]);
});

test('the right button on empty space acts on every computer shown and creates a group', async () => {
    const w = await startList();
    w.byId['pc-grid'].fire('contextmenu', {target: w.byId['pc-grid'], clientX: 50, clientY: 50, stopPropagation() {}});
    assert.deepStrictEqual(menuItems(w).map((b) => b.text), ['Заблокировать все', 'Разблокировать все',
        'Перезагрузить всех', 'Выключить всех', 'Включить всех', 'Сообщение всем…', 'Файл всем…', 'Текст в буфер всем…', 'Новая группа']);
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    pick(w, 'Заблокировать все');
    await settle();
    assert.deepStrictEqual(JSON.parse(w.calls.find((c) => c.url === '/pc/action').opts.body).ids, [1, 2, 3]);
});

test('power: shutdown asks in the site\'s window, turning on is offered only for computers that are off', async () => {
    const w = await startList();
    let asked = null;
    w.sandbox.window.OlympUI.confirm = (text, opts) => { asked = [text, opts.yes]; return Promise.resolve(true); };
    tiles(w)[0].fire('contextmenu', {clientX: 10, clientY: 10, stopPropagation() {}});
    assert.ok(!menuItems(w).some((b) => b.text === 'Включить'));
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true, count: 1}}, {status: 200, json: STATE});
    pick(w, 'Выключить');
    await settle();
    assert.deepStrictEqual(asked, ['Выключить?', 'Выключить']);
    assert.deepStrictEqual(JSON.parse(w.calls.find((c) => c.url === '/pc/action').opts.body),
                           {action: 'shutdown', ids: [1], owner: ''});

    tiles(w)[2].fire('contextmenu', {clientX: 10, clientY: 10, stopPropagation() {}});
    const labels = menuItems(w).map((b) => b.text);
    assert.ok(labels.includes('Включить') && !labels.includes('Выключить') && !labels.includes('Перезагрузить'));
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true, count: 0, off: 1, nopath: ['Учительский']}});
    pick(w, 'Включить');
    await settle();
    assert.deepStrictEqual(JSON.parse(w.calls.find((c) => c.url === '/pc/action').opts.body),
                           {action: 'wake', ids: [3], owner: ''});
    assert.strictEqual(w.byId['pc-status'].textContent, 'Нет включённого компьютера в той же сети: Учительский');
});

test('the right button on a group renames it in place or deletes it after the site\'s window', async () => {
    const w = await startList();
    const tab = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    tab.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    assert.deepStrictEqual(menuItems(w).map((b) => b.text), ['Открыть', 'Доступ…', 'Переименовать', 'Удалить']);
    w.calls.length = 0;
    pick(w, 'Переименовать');
    const holder = w.byId['pc-groups'].children.find((b) => b.className === 'pc-tab pc-tab-new');
    const input = holder.children[0];
    assert.strictEqual(input.value, 'Академия');
    assert.strictEqual(tab.hidden, true);
    // The refresh every 2 s does not redraw the tabs under the field.
    w.timers.filter((x) => x.every && x.ms === 2000)[0].fn();
    assert.ok(w.byId['pc-groups'].children.includes(holder));
    input.value = 'Академия Купуева';
    w.responses.push({status: 200, json: {ok: true, id: 5}}, {status: 200, json: STATE});
    input.onkeydown({key: 'Enter', preventDefault() {}, stopPropagation() {}});
    await settle();
    const call = w.calls.find((c) => c.url === '/pc/group');
    assert.deepStrictEqual(call.opts.body.items, [['id', '5'], ['name', 'Академия Купуева']]);
    // Esc leaves the name as it was and sends nothing.
    const again = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    again.ondblclick();
    w.calls.length = 0;
    w.byId['pc-groups'].children.find((b) => b.className === 'pc-tab pc-tab-new').children[0]
        .onkeydown({key: 'Escape', preventDefault() {}, stopPropagation() {}});
    await settle();
    assert.ok(!w.calls.some((c) => c.url === '/pc/group'));
    let asked = null;
    w.sandbox.window.OlympUI.confirm = (text) => { asked = text; return Promise.resolve(true); };
    again.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    pick(w, 'Удалить');
    await settle();
    assert.strictEqual(asked, 'Удалить группу?');
    assert.deepStrictEqual(w.calls.find((c) => c.url === '/pc/group').opts.body.items, [['id', '5'], ['delete', '1']]);
});

test('a new group starts as a field in a new tab', async () => {
    const w = await startList();
    const add = w.byId['pc-groups'].children.find((b) => b.className === 'pc-tab pc-tab-add');
    add.onclick();
    const holder = w.byId['pc-groups'].children.find((b) => b.className === 'pc-tab pc-tab-new');
    const input = holder.children[0];
    assert.strictEqual(input.value, '');
    input.value = 'ОшГУ, 305';
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true, id: 8}}, {status: 200, json: {}}, {status: 200, json: STATE});
    input.onblur();
    await settle();
    assert.deepStrictEqual(w.calls.find((c) => c.url === '/pc/group').opts.body.items, [['name', 'ОшГУ, 305']]);
});

test('a computer is renamed in place and removed only after the site\'s window says yes', async () => {
    const w = await startList();
    const first = tiles(w)[0];
    first.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    pick(w, 'Переименовать');
    const name = tiles(w)[0].children[1].children[1];
    const input = name.children[0];
    assert.strictEqual(input.value, 'PC-01');
    input.value = 'ПК учителя';
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true}}, {status: 200, json: STATE});
    input.onkeydown({key: 'Enter', preventDefault() {}, stopPropagation() {}});
    await settle();
    const body = JSON.parse(w.calls.find((c) => c.url === '/pc/action').opts.body);
    assert.deepStrictEqual([body.action, body.name, body.ids], ['rename', 'ПК учителя', [1]]);
    w.sandbox.window.OlympUI.confirm = () => Promise.resolve(false);
    tiles(w)[0].fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    w.calls.length = 0;
    pick(w, 'Удалить из списка');
    await settle();
    assert.ok(!w.calls.some((c) => c.url === '/pc/action'));
});

test('a long press on a phone opens the same menu, Escape closes it', async () => {
    const w = await startList();
    const first = tiles(w)[0];
    first.fire('touchstart', {touches: [{clientX: 40, clientY: 60}]});
    const timer = w.timers.filter((x) => x.ms === 550).pop();
    timer.fn();
    assert.strictEqual(menuItems(w)[0].text, 'Открыть');
    const menu = w.sandbox.document.body.children.find((c) => c.className === 'pc-ctx');
    menu.fire('keydown', {key: 'Escape'});
    assert.deepStrictEqual(menuItems(w), []);
});

const SHARED = Object.assign({}, STATE, {
    groups: STATE.groups.concat([{id: 9, name: 'Школа', total: 1, online: 1, shared: true, owner: 'Асанов'}]),
});
const IN_SHARED = Object.assign({}, SHARED, {room: '9', computers: [
    {id: 7, name: 'PC-07', user: 'Бек', online: true, locked: true, group: 9, thumb: 0, mine: false,
     locked_by: 'Асанов', live_by: ''},
]});

test('a group shared by another teacher is marked and gives only what a guest may do', async () => {
    const w = world(LIST_IDS);
    w.sandbox.window.OLYMP_PC = {owner: '', csrf: 'x', t: T, state: '/pc/state', watch: '/pc/watch', action: '/pc/action',
                                 file: '/pc/file', group: '/pc/group', share: '/pc/share', thumb: '/pc/0/thumb', open: '/pc/0/'};
    w.responses.push({status: 200, json: {}}, {status: 200, json: SHARED});
    vm.runInNewContext(LIST, w.sandbox);
    await settle();
    const tab = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Школа');
    assert.strictEqual(tab.children[1].text, 'Общая');
    tab.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    assert.deepStrictEqual(menuItems(w).map((b) => b.text), ['Открыть']);
    const own = w.byId['pc-groups'].children.find((b) => b.children[0] && b.children[0].text === 'Академия');
    own.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    assert.deepStrictEqual(menuItems(w).map((b) => b.text), ['Открыть', 'Доступ…', 'Переименовать', 'Удалить']);
    pick(w, 'Доступ…');
    assert.strictEqual(w.byId['pc-share'].hidden, false);
    assert.strictEqual(w.byId['pc-share-title'].text, 'Доступ к группе «Академия»');
    w.byId['pc-share-user'].value = 'teacher2';
    w.calls.length = 0;
    w.responses.push({status: 200, json: {ok: true, share: [{username: 'teacher2', name: 'Асанова'}]}},
                     {status: 200, json: SHARED});
    w.byId['pc-share-form'].onsubmit({preventDefault() {}});
    await settle();
    assert.deepStrictEqual(w.calls.find((c) => c.url === '/pc/share').opts.body.items, [['id', '5'], ['username', 'teacher2']]);
    assert.strictEqual(w.byId['pc-share-list'].children[0].children[0].text, 'Асанова');
    w.responses.push({status: 200, json: {}}, {status: 200, json: IN_SHARED});
    tab.onclick();
    await settle();
    const tile = tiles(w)[0];
    assert.strictEqual(tile.children[1].children[3].text, 'заблокировал Асанов');
    assert.strictEqual(tile.draggable, false);
    tile.fire('contextmenu', {clientX: 5, clientY: 5, stopPropagation() {}});
    const labels = menuItems(w).map((b) => b.text);
    assert.ok(labels.includes('Заблокировать') && labels.includes('Сообщение…'));
    assert.ok(!labels.includes('Переместить в группу…') && !labels.includes('Удалить из списка') && !labels.includes('Переименовать'));
});

test('an empty list says so in a short line', async () => {
    const w = world(LIST_IDS);
    w.sandbox.window.OLYMP_PC = {owner: '', csrf: 'x', t: T, state: '/s', watch: '/w', action: '/a', file: '/f',
                                 group: '/g', thumb: '/0/', open: '/0/'};
    w.responses.push({status: 200, json: {}}, {status: 200, json: {computers: [], groups: [], none: {total: 0, online: 0}, total: 0, online: 0, room: 'all'}});
    vm.runInNewContext(LIST, w.sandbox);
    await settle();
    assert.strictEqual(w.byId['pc-grid'].children[0].text, 'Компьютеров нет');
});

test('the developer sees another teacher\'s computers through ?owner=', async () => {
    const w = world(LIST_IDS);
    w.sandbox.window.OLYMP_PC = {owner: 'teacher1', csrf: 'x', t: T, state: '/pc/state', watch: '/pc/watch',
                                 action: '/a', file: '/f', group: '/g', thumb: '/0/', open: '/0/'};
    w.responses.push({status: 200, json: {}}, {status: 200, json: STATE});
    vm.runInNewContext(LIST, w.sandbox);
    await settle();
    assert.ok(w.calls.some((c) => c.url === '/pc/state?owner=teacher1&room=all'));
});

function pack(list) {
    const parts = [];
    list.forEach((t) => {
        const head = Buffer.alloc(12);
        head.writeUInt16LE(t.x, 0); head.writeUInt16LE(t.y, 2); head.writeUInt16LE(t.w, 4); head.writeUInt16LE(t.h, 6);
        head.writeUInt32LE(t.data.length, 8);
        parts.push(head, Buffer.from(t.data));
    });
    const b = Buffer.concat(parts);
    return b.buffer.slice(b.byteOffset, b.byteOffset + b.length);
}

const VIEW_IDS = ['pcv-canvas', 'pcv-wait', 'pcv-link', 'pcv-control', 'pcv-lock', 'pcv-cad', 'pcv-clip', 'pcv-screen'];
const VIEW_T = {site: 'Через сайт', direct: 'Напрямую', offline: 'Не в сети', lock: 'Заблокировать',
                unlock: 'Разблокировать', error: 'Ошибка', sent: 'Отправлено', send: 'Отправить'};

function startView(extra) {
    const w = world(VIEW_IDS);
    w.sandbox.navigator = {userAgent: 'test'};
    w.sandbox.window.OLYMP_PC_VIEW = Object.assign({id: 7, owner: '', csrf: 'x', locked: false, frame: '/pc/7/frame',
                                                    input: '/pc/7/input', action: '/pc/action', back: '/pc/', t: VIEW_T},
                                                   extra || {});
    if (!(extra && extra.rtc)) {
        w.responses.push({status: 204, headers: {'X-Screen': '1000x500', 'X-Seq': '0', 'X-Online': '1'}});
    }
    vm.runInNewContext(TOUCH, w.sandbox);
    vm.runInNewContext(VIEW, w.sandbox);
    return w;
}

/* A browser's WebRTC, enough for the page: the channel opens when the test says so. */
function fakeRtc(w) {
    const made = [];
    w.sandbox.window.RTCPeerConnection = function (config) {
        const pc = this;
        pc.config = config;
        pc.iceGatheringState = 'complete';
        pc.localDescription = null;
        pc.addEventListener = () => {};
        pc.createDataChannel = (label) => {
            pc.dc = {label, sent: [], readyState: 'connecting', send(x) { this.sent.push(x); }};
            return pc.dc;
        };
        pc.createOffer = () => Promise.resolve({type: 'offer', sdp: 'v=0 webrtc-datachannel'});
        pc.setLocalDescription = (d) => { pc.localDescription = d; return Promise.resolve(); };
        pc.setRemoteDescription = (d) => { pc.remote = d; return Promise.resolve(); };
        pc.close = () => { pc.closed = true; };
        made.push(pc);
    };
    return made;
}

test('tiles are read from the binary frame and a cut tile is dropped', () => {
    const w = startView();
    const read = w.sandbox.window.OLYMP_PC_READ_TILES;
    const buffer = pack([{x: 0, y: 0, w: 128, h: 128, data: [1, 2, 3]}, {x: 128, y: 256, w: 64, h: 32, data: [9]}]);
    const got = read(buffer);
    assert.strictEqual(JSON.stringify(got.map((t) => [t.x, t.y, t.w, t.h, t.data.byteLength])),
                       JSON.stringify([[0, 0, 128, 128, 3], [128, 256, 64, 32, 1]]));
    assert.strictEqual(read(buffer.slice(0, buffer.byteLength - 1)).length, 1);
    assert.strictEqual(read(new ArrayBuffer(0)).length, 0);
});

test('nothing is sent to the computer until «Управлять» is on', async () => {
    const w = startView();
    await settle();
    const canvas = w.byId['pcv-canvas'];
    const sender = w.timers.find((x) => x.every && x.ms === 80).fn;
    canvas.fire('mousedown', {clientX: 250, clientY: 125, button: 0});
    sender();
    assert.ok(!w.calls.some((c) => c.url.startsWith('/pc/7/input')));

    w.byId['pcv-control'].checked = true;
    w.byId['pcv-control'].onchange();
    canvas.fire('mousedown', {clientX: 250, clientY: 125, button: 0});
    canvas.fire('mouseup', {button: 0});
    canvas.fire('keydown', {code: 'KeyA'});
    canvas.fire('wheel', {deltaY: 10});
    sender();
    const call = w.calls.find((c) => c.url.startsWith('/pc/7/input'));
    assert.deepStrictEqual(JSON.parse(call.opts.body).events, [
        {t: 'move', x: 500, y: 250}, {t: 'down', b: 0}, {t: 'up', b: 0}, {t: 'key', k: 'KeyA', d: true},
        {t: 'wheel', d: -120},
    ]);
});

test('the lock button switches between lock and unlock', async () => {
    const w = startView();
    await settle();
    const button = w.byId['pcv-lock'];
    assert.strictEqual(button.text, 'Заблокировать');
    w.responses.push({status: 200, json: {ok: true}});
    button.onclick();
    await settle();
    const call = w.calls.find((c) => c.url === '/pc/action');
    assert.deepStrictEqual(JSON.parse(call.opts.body), {action: 'lock', ids: [7], owner: ''});
    assert.strictEqual(button.text, 'Разблокировать');
});

test('the screen goes straight over the network when the direct link opens', async () => {
    const v = (() => {
        const x = world(VIEW_IDS);
        x.sandbox.navigator = {userAgent: 'test'};
        x.sandbox.window.OLYMP_PC_VIEW = {id: 7, owner: '', csrf: 'x', locked: false, frame: '/pc/7/frame',
                                          input: '/pc/7/input', action: '/pc/action', back: '/pc/', t: VIEW_T,
                                          rtc: '/pc/7/rtc', stop: '/pc/7/stop'};
        return x;
    })();
    const made = fakeRtc(v);
    v.responses.push({status: 200, json: {id: 'abc'}}, {status: 204}, {status: 200, json: {sdp: 'answer'}});
    vm.runInNewContext(TOUCH, v.sandbox);
    vm.runInNewContext(VIEW, v.sandbox);
    await settle();
    // The 300 ms wait between two asks for the answer.
    v.timers.filter((x) => x.ms === 300).forEach((x) => x.fn());
    await settle();
    assert.strictEqual(made.length, 1);
    assert.strictEqual(made[0].dc.label, 'pc');
    assert.strictEqual(JSON.stringify(made[0].config), JSON.stringify({iceServers: []}));
    const offer = v.calls.find((c) => c.url === '/pc/7/rtc' && c.opts.method === 'POST');
    assert.deepStrictEqual(JSON.parse(offer.opts.body), {sdp: 'v=0 webrtc-datachannel', kind: 'live'});
    assert.strictEqual(made[0].remote.sdp, 'answer');
    // The channel opens: live is asked for, the site's frames are not.
    v.calls.length = 0;
    made[0].dc.onopen();
    await settle();
    assert.strictEqual(v.byId['pcv-link'].text, 'Напрямую');
    assert.deepStrictEqual(made[0].dc.sent.map((m) => JSON.parse(m).t), ['live', 'key']);
    assert.ok(v.calls.some((c) => c.url === '/pc/7/rtc' && JSON.parse(c.opts.body).alive === true));
    v.timers.filter((x) => x.ms === 3000).forEach((x) => x.fn());     // the fallback timer does nothing now
    assert.ok(!v.calls.some((c) => c.url.startsWith('/pc/7/frame')));
    // The computer says its size, then a frame comes as one binary message.
    made[0].dc.onmessage({data: JSON.stringify({t: 'hello', w: 1000, h: 500, v: 1})});
    assert.strictEqual(v.byId['pcv-canvas'].width, 1000);
    // Input goes through the channel too.
    v.byId['pcv-control'].checked = true;
    v.byId['pcv-control'].onchange();
    v.byId['pcv-canvas'].fire('mousedown', {clientX: 250, clientY: 125, button: 0});
    v.timers.find((x) => x.every && x.ms === 25).fn();
    const input = made[0].dc.sent.map((m) => JSON.parse(m)).find((m) => m.t === 'input');
    assert.deepStrictEqual(input.events, [{t: 'move', x: 500, y: 250}, {t: 'down', b: 0}]);
    assert.ok(!v.calls.some((c) => c.url.startsWith('/pc/7/input')));
    // The channel closes: the screen comes through the site again.
    v.calls.length = 0;
    v.responses.push({status: 204, headers: {'X-Screen': '1000x500', 'X-Seq': '0', 'X-Online': '1'}});
    made[0].dc.onclose();
    await settle();
    assert.ok(v.calls.some((c) => c.url.startsWith('/pc/7/frame')));
    assert.strictEqual(v.byId['pcv-link'].text, 'Через сайт');
});

test('without an answer from the computer the screen comes through the site', async () => {
    const v = world(VIEW_IDS);
    v.sandbox.navigator = {userAgent: 'test'};
    v.sandbox.window.OLYMP_PC_VIEW = {id: 7, owner: '', csrf: 'x', locked: false, frame: '/pc/7/frame',
                                      input: '/pc/7/input', action: '/pc/action', back: '/pc/', t: VIEW_T,
                                      rtc: '/pc/7/rtc', stop: '/pc/7/stop'};
    const made = fakeRtc(v);
    v.responses.push({status: 429, json: {error: 'too many'}},
                     {status: 204, headers: {'X-Screen': '1000x500', 'X-Seq': '0', 'X-Online': '1'}});
    vm.runInNewContext(TOUCH, v.sandbox);
    vm.runInNewContext(VIEW, v.sandbox);
    await settle();
    assert.ok(made[0].closed);
    assert.ok(v.calls.some((c) => c.url.startsWith('/pc/7/frame')));
});

test('the clipboard text is asked in the site\'s window, not the browser\'s', async () => {
    const w = startView();
    await settle();
    let asked = null;
    w.sandbox.window.OlympUI.ask = (text, opts) => { asked = opts; return Promise.resolve('привет'); };
    w.responses.push({status: 200, json: {ok: true}});
    w.byId['pcv-clip'].onclick();
    await settle();
    assert.strictEqual(asked.multiline, true);
    const call = w.calls.find((c) => c.url === '/pc/action');
    assert.deepStrictEqual(JSON.parse(call.opts.body), {action: 'clipboard', ids: [7], owner: '', text: 'привет'});
});
