/* «Код Вселенной»: the page — the model, its panels, the clock, search and cards; missions and the laboratory with
 * the PyLand editor; saving that never bothers the server during an olympiad.
 */
import * as THREE from 'three';
import {Engine} from './engine.js';
import {Theatre} from './theatre.js';
import {SIMS} from './scenarios.js';
import {EVENTS, findEvent} from './events.js';
import {hasPhoto} from './near.js';

const page = window.COSMOS_PAGE;
const s = page.strings;
const core = window.Cosmos.core;
const World = () => window.Cosmos && window.Cosmos.world;
const $ = (id) => document.getElementById(id);
const store = core.storage(window.localStorage);
const lang = page.lang === 'ky' ? 'ky' : 'ru';
const mode = page.mode || 'view';
const user = page.signedIn ? page.user : 'guest';
const progress = new core.Progress(store, user);
const explored = new core.Explored(store, user, page.explored || [], Date.now());
let engine = null;
let texts = {};
let catalog = null;

function name(o) {
    if (!o) return '';
    return (lang === 'ky' ? o.ky || o.ru : o.ru) || o.en;
}

function el(tag, className, parent, text) {
    const out = document.createElement(tag);
    if (className) out.className = className;
    if (text !== undefined) out.textContent = text;
    if (parent) parent.appendChild(out);
    return out;
}

function toast(text, kind) {
    if (window.OlympUI && window.OlympUI.toast) window.OlympUI.toast(text, kind);
}

// ---------------------------------------------------------------- server: rare, batched, silent during olympiads

function post(url, body) {
    return fetch(url, {
        method: 'POST', credentials: 'same-origin', keepalive: true,
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': page.csrf, 'X-Requested-With': 'XMLHttpRequest'},
        body: JSON.stringify(body)
    }).then((r) => r.json().catch(() => ({ok: false})).then((data) => {
        data.status = r.status;
        if (r.status === 503) data.busy = true;
        return data;
    })).catch(() => ({ok: false, offline: true}));
}

let busy = !!page.busy;

function sendProgress() {
    if (!page.signedIn || busy || !page.urls.progress) return Promise.resolve(false);
    const items = progress.items();
    if (!items.length) return Promise.resolve(true);
    return post(page.urls.progress, {items: items}).then((r) => {
        if (r.busy) busy = true;
        if (r.ok) progress.sent(items);
        return !!r.ok;
    });
}

function sendExplored(force) {
    if (!page.signedIn || busy || !page.urls.explored) return;
    const now = Date.now();
    if (!explored.due(now, force)) return;
    const names = explored.take(now);
    post(page.urls.explored, {objects: names}).then((r) => {
        if (r.busy) busy = true;
        if (r.ok) explored.sent(names);
    });
}

window.addEventListener('pagehide', () => sendExplored(true));

// ---------------------------------------------------------------- formatting

const SUPER = {'-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹'};

function sci(v, unit) {
    if (!v) return '';
    const p = Math.floor(Math.log10(v));
    const m = v / Math.pow(10, p);
    if (p < 6) return core.num(v) + '\u00a0' + unit;
    return core.num(m, 2) + '·10' + String(p).split('').map((c) => SUPER[c] || c).join('') + '\u00a0' + unit;
}

function days(d) {
    if (!d) return '';
    d = Math.abs(d);
    if (d < 2) return core.num(d * 24, 1) + '\u00a0' + s.units.h;
    if (d < 800) return core.num(d, d < 10 ? 2 : 1) + '\u00a0' + s.units.d;
    return core.num(d / 365.25, 1) + '\u00a0' + s.units.y;
}

const SPEED_TEXT = () => [
    [1, s.speed.s], [60, s.speed.min], [3600, s.speed.h], [86400, s.speed.d], [30 * 86400, s.speed.mo],
    [365.25 * 86400, s.speed.y], [365.25 * 86400 * 1e2, s.speed.c], [365.25 * 86400 * 1e3, s.speed.ky],
    [365.25 * 86400 * 1e4, s.speed.k10], [365.25 * 86400 * 1e6, s.speed.my], [365.25 * 86400 * 1e7, s.speed.m10]];

function speedText(rate) {
    if (!rate) return s.speed.pause;
    const a = Math.abs(rate), sign = rate < 0 ? '−' : '';
    const found = SPEED_TEXT().find((row) => Math.abs(row[0] / a - 1) < 0.01);
    if (found) return sign + found[1];
    // A speed of an event between the steps of the buttons: in its own units.
    const per = (v, unit) => sign + core.num(v, v < 10 ? 1 : 0) + '\u00a0' + unit + '/' + s.scen.sec;
    if (a < 60) return per(a, s.scen.sec);
    if (a < 3600) return per(a / 60, s.units.min);
    if (a < 86400) return per(a / 3600, s.units.h);
    if (a < 365.25 * 86400) return per(a / 86400, s.units.d);
    return per(a / (365.25 * 86400), s.units.y);
}

// ---------------------------------------------------------------- the model

function webgl2() {
    try {
        const c = document.createElement('canvas');
        return !!c.getContext('webgl2');
    } catch (e) {
        return false;
    }
}

function startEngine() {
    const stage = $('cz-stage');
    if (!webgl2()) {
        el('div', 'cz-nogl', stage, s.ui.noWebgl);
        return null;
    }
    const e = new Engine(stage, {
        base: page.base, version: page.version, strings: s, name: name,
        tier: store.get('cosmos:tier') || 'auto'
    });
    e.on('select', showCard);
    e.on('time', () => clockSoon());
    e.on('rate', () => clockSoon());
    e.on('level', showLevel);
    e.on('frame', () => ruler());
    e.on('index', () => {
        searchItems = null;
        if (searchAgain) searchAgain();
    });
    e.on('benchmark', (tier) => markTier(tier));
    e.data('texts.json').then((t) => { texts = t || {}; });
    return e;
}

// ---------------------------------------------------------------- top: levels, search, menu

function levelTitle(n) {
    const lv = (page.levels || [])[n - 1];
    return lv ? lv.title : s.levelNames[n - 1];
}

function buildLevels() {
    const box = $('cz-levels');
    for (let n = 1; n <= 6; n++) {
        const b = el('button', 'cz-crumb', box, levelTitle(n));
        b.type = 'button';
        b.dataset.level = n;
        b.addEventListener('click', () => {
            if (!engine) return;
            endScenario();
            engine.zoomToLevel(n);
        });
    }
}

function showLevel(n) {
    document.querySelectorAll('.cz-crumb').forEach((b) => {
        const k = +b.dataset.level;
        b.classList.toggle('active', k === n);
        b.classList.toggle('past', k < n);
    });
    const active = document.querySelector('.cz-crumb.active');
    if (active && active.scrollIntoView) active.scrollIntoView({block: 'nearest', inline: 'center'});
    clockSoon();
}

let searchItems = null;
let searchAgain = null;

function buildSearch() {
    const input = $('cz-search'), list = $('cz-results');
    let found = [], at = -1;
    const close = () => {
        list.hidden = true;
        list.textContent = '';
        at = -1;
    };
    const choose = (o) => {
        close();
        input.value = '';
        input.blur();
        if (!engine) return;
        endScenario();
        engine.select(o);
        engine.flyTo(o);
    };
    const paint = () => {
        list.textContent = '';
        found.forEach((o, i) => {
            const b = el('button', 'cz-result' + (i === at ? ' active' : ''), list);
            b.type = 'button';
            el('span', 'cz-result-name', b, name(o));
            el('span', 'cz-result-kind', b, (s.kinds[o.kind] || '') + ' · ' + levelTitle(o.level));
            b.addEventListener('pointerdown', (e) => e.preventDefault());
            b.addEventListener('click', () => choose(o));
        });
        if (!found.length && input.value.trim()) el('div', 'cz-empty', list, s.ui.nothing);
        list.hidden = !input.value.trim();
    };
    const run = () => {
        if (!engine || !engine.index) return;
        if (!searchItems) searchItems = engine.index.filter((o) => !o.nosearch);
        found = core.search(searchItems, input.value, 8);
        at = found.length ? 0 : -1;
        paint();
    };
    input.addEventListener('input', run);
    // The whole catalogue, not only the levels already shown: the rest load when the search is opened.
    input.addEventListener('focus', () => {
        if (engine) for (let i = 1; i <= 6; i++) engine.levels[i].load();
    });
    searchAgain = () => { if (input.value.trim() && !list.hidden) run(); };
    input.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowDown' && found.length) { at = (at + 1) % found.length; paint(); e.preventDefault(); }
        else if (e.key === 'ArrowUp' && found.length) { at = (at - 1 + found.length) % found.length; paint(); e.preventDefault(); }
        else if (e.key === 'Enter' && at >= 0) { choose(found[at]); e.preventDefault(); }
        else if (e.key === 'Escape') { close(); input.blur(); }
    });
    input.addEventListener('blur', () => setTimeout(close, 150));
}

function markTier(tier) {
    document.querySelectorAll('[name="cz-tier"]').forEach((r) => {
        r.checked = r.value === (store.get('cosmos:tier') || 'auto');
    });
    const note = $('cz-tier-now');
    if (note) note.textContent = s.ui[tier] || '';
}

function buildMenu() {
    const button = $('cz-menu-btn'), menu = $('cz-menu');
    if (!button) return;
    const toggle = (show) => {
        menu.hidden = show === undefined ? !menu.hidden : !show;
        button.setAttribute('aria-expanded', String(!menu.hidden));
    };
    button.addEventListener('click', (e) => { e.stopPropagation(); toggle(); });
    document.addEventListener('pointerdown', (e) => {
        if (!menu.hidden && !menu.contains(e.target) && e.target !== button) toggle(false);
    });
    document.querySelectorAll('[name="cz-tier"]').forEach((r) => {
        r.addEventListener('change', () => {
            store.set('cosmos:tier', r.value);
            if (!engine) return;
            if (r.value === 'auto') {
                engine.tierFixed = false;
                engine.benchmark();
            } else engine.setTier(r.value, true);
            markTier(engine.tier);
        });
    });
    const lines = $('cz-lines'), labels = $('cz-names');
    lines.checked = store.get('cosmos:lines') !== false;
    labels.checked = store.get('cosmos:labels') !== false;
    const apply = () => {
        if (!engine) return;
        engine.levels[3].showLines = lines.checked;
        engine.labelsOn = labels.checked;
        store.set('cosmos:lines', lines.checked);
        store.set('cosmos:labels', labels.checked);
        engine.wake();
    };
    lines.addEventListener('change', apply);
    labels.addEventListener('change', apply);
    apply();
    $('cz-sources-btn').addEventListener('click', () => {
        toggle(false);
        $('cz-sources').hidden = false;
    });
    $('cz-sources-close').addEventListener('click', () => { $('cz-sources').hidden = true; });
    if (engine) markTier(engine.tier);
}

function buildFullscreen() {
    const app = $('cz-app'), toggle = $('cz-full');
    if (!toggle) return;
    // The Fullscreen API where the browser has it; the iPhone has none for a page, so there the model takes the
    // whole screen inside the page: the bars and the panel go, one button brings them back.
    const state = {on: false, native: false, pending: false};
    const native = () => document.fullscreenElement || document.webkitFullscreenElement || null;
    const paint = () => {
        const on = state.on || !!native();
        toggle.classList.toggle('cz-on', on);
        app.classList.toggle('cz-immersive', state.on && !native() && !state.pending);
        toggle.setAttribute('aria-pressed', String(on));
        setTimeout(() => engine && engine.resize(), 50);
        if (engine) engine.wake();
    };
    const exit = () => {
        state.on = false;
        state.pending = false;
        if (native()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        paint();
    };
    const enter = () => {
        state.on = true;
        const request = app.requestFullscreen || app.webkitRequestFullscreen;
        const allowed = document.fullscreenEnabled || document.webkitFullscreenEnabled;
        if (request && allowed) {
            // Until the browser answers, nothing hides: a computer goes to full screen with its bars.
            const settle = () => { state.pending = false; paint(); };
            state.pending = true;
            try {
                const done = request.call(app);
                if (done && done.catch) done.catch(settle);
            } catch (e) { state.pending = false; }
            setTimeout(settle, 700);
        }
        paint();
    };
    toggle.addEventListener('click', () => { if (state.on || native()) exit(); else enter(); });
    const changed = () => {
        if (native()) state.native = true;
        else if (state.native) {
            // Esc or the system's own gesture left full screen.
            state.native = false;
            state.on = false;
        }
        paint();
    };
    document.addEventListener('fullscreenchange', changed);
    document.addEventListener('webkitfullscreenchange', changed);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && state.on && !native()) exit();
    });
}

// ---------------------------------------------------------------- the clock

let clockTimer = 0;

function clockSoon() {
    if (clockTimer) return;
    clockTimer = setTimeout(() => {
        clockTimer = 0;
        clock();
    }, 120);
}

function clock() {
    if (!engine) return;
    if (theatre) return theatreClock();
    const editing = $('cz-date-input');
    if (!editing.hidden) return;
    const level = engine.active;
    const timeless = level >= 5;
    $('cz-time').classList.toggle('cz-timeless', timeless);
    $('cz-date').textContent = core.when(engine.t, engine.now, s.when);
    $('cz-speed').textContent = speedText(engine.playing ? engine.rate : 0);
    $('cz-play').textContent = engine.playing && engine.rate ? '❚❚' : '▶';
    $('cz-play').setAttribute('aria-label', engine.playing && engine.rate ? s.ui.pause : s.ui.play);
}

function buildClock() {
    let lastRate = 1;
    $('cz-play').addEventListener('click', () => {
        if (theatre) return theatre.play(!theatre.playing);
        if (engine.playing && engine.rate) {
            lastRate = engine.rate;
            engine.setRate(0);
        } else engine.setRate(lastRate || 1);
    });
    $('cz-slower').addEventListener('click', () => {
        if (theatre) return theatre.setSpeed(-1);
        engine.setRate(core.nextSpeed(engine.playing ? engine.rate : 0, -1, engine.active));
    });
    $('cz-faster').addEventListener('click', () => {
        if (theatre) return theatre.setSpeed(1);
        engine.setRate(core.nextSpeed(engine.playing ? engine.rate : 0, 1, engine.active));
    });
    $('cz-now').addEventListener('click', () => {
        endScenario();
        engine.setTime(Date.now());
        engine.setRate(1);
    });
    const button = $('cz-date'), input = $('cz-date-input');
    button.addEventListener('click', () => {
        if (theatre) return;
        input.value = core.formatDate(Math.min(Math.max(engine.t, Date.UTC(-2999, 0, 1)), Date.UTC(2999, 0, 1)));
        button.hidden = true;
        input.hidden = false;
        input.focus();
        input.select();
    });
    const done = (apply) => {
        if (input.hidden) return;
        if (apply) {
            const t = core.parseDate(input.value);
            if (t === null) {
                input.classList.add('cz-bad');
                setTimeout(() => input.classList.remove('cz-bad'), 600);
                return;
            }
            engine.setTime(t);
        }
        input.hidden = true;
        button.hidden = false;
        clock();
    };
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); done(true); }
        if (e.key === 'Escape') done(false);
    });
    input.addEventListener('blur', () => done(true));
}

// ---------------------------------------------------------------- scenarios: real events and models

let theatre = null;
let eventView = null;     // the camera of a real event that differs from the usual one (a narrow view)
let storyAt = 0, storyStage = '';

function storyShow(title, text, truth, note) {
    $('cz-story').hidden = false;
    $('cz-story-title').textContent = title;
    $('cz-story-badge').textContent = s.scen[truth] || '';
    $('cz-story-badge').className = 'cz-badge cz-badge-' + truth;
    storyText(text);
    $('cz-story-note').textContent = note || '';
    document.body.classList.add('cz-story-open');
}

function storyText(text) {
    if (text === storyStage) return;
    storyStage = text;
    const p = $('cz-story-text');
    p.classList.remove('cz-fresh');
    void p.offsetWidth;
    p.textContent = text;
    p.classList.add('cz-fresh');
}

function storyHide() {
    $('cz-story').hidden = true;
    storyStage = '';
    document.body.classList.remove('cz-story-open');
}

/** Back to the usual model: the theatre ends, a narrow view of an event widens again. */
function endScenario() {
    if (theatre) {
        const th = theatre;
        theatre = null;
        engine.stopTheatre(th);
        $('cz-app').classList.remove('cz-theatre');
        $('cz-scrub').hidden = true;
        $('cz-date').disabled = false;
    }
    if (eventView) {
        eventView = null;
        engine.markersOff = false;
        engine.narrow = false;
        zoomFov(50);
    }
    storyHide();
    clock();
}

function zoomFov(to, seconds) {
    const cam = engine.camera, from = cam.fov, began = performance.now(), ms = (seconds || 0.9) * 1000;
    const step = () => {
        const k = Math.min(1, (performance.now() - began) / ms), e = k * k * (3 - 2 * k);
        cam.fov = Math.exp(Math.log(from) + (Math.log(to) - Math.log(from)) * e);
        cam.updateProjectionMatrix();
        engine.wake();
        if (k < 1) requestAnimationFrame(step);
    };
    step();
}

/** A real event after the model's date: the clock, the camera, the caption. */
function startEvent(id) {
    endScenario();
    let ev = null;
    try {
        ev = findEvent(window.Astronomy, id, engine.t, lang);
    } catch (err) {
        console.error(err);
    }
    if (!ev) {
        toast(s.ui.nothing, 'info');
        return;
    }
    engine.setRate(0);
    engine.setTime(ev.at);
    const o = engine.find(ev.focus);
    if (!o) return;
    storyShow(ev.title, ev.text, 'real');
    engine.select(null);
    if (ev.fov || ev.markers === false) {
        eventView = ev;
        engine.markersOff = ev.markers === false;
        engine.narrow = !!ev.fov;
    }
    engine.flyTo(o, {log: ev.log, dir: ev.dir}).then(() => {
        if (ev.fov && eventView === ev) zoomFov(ev.fov, 1.4);
        engine.setRate(ev.rate);
    });
}

/** A model played in the theatre: its module is loaded now, the screen is its until the caption is closed. */
function startSim(id) {
    endScenario();
    const meta = SIMS.find((m) => m.id === id);
    if (!meta || !engine) return;
    storyShow(meta[lang] || meta.ru, s.ui.loading, meta.truth);
    const asked = meta;
    import(page.base + 'sims/' + id + '.js').then((mod) => {
        if ($('cz-story').hidden || $('cz-story-title').textContent !== (asked[lang] || asked.ru)) return;
        const th = new Theatre(engine, mod.default, meta, mod.stages, s, lang);
        theatre = th;
        $('cz-app').classList.add('cz-theatre');
        $('cz-scrub').hidden = false;
        $('cz-date').disabled = true;
        engine.startTheatre(th);
        th.on(() => theatreSoon());
        return th.start().then(() => {
            $('cz-story-note').textContent = mod.note ? mod.note[lang] || mod.note.ru : '';
            theatreSoon();
        });
    }).catch((err) => {
        console.error(err);
        endScenario();
        toast(s.ui.noWebgl, 'error');
    });
}

let theatreTimer = 0;

function theatreSoon() {
    if (theatreTimer) return;
    theatreTimer = setTimeout(() => {
        theatreTimer = 0;
        theatreClock();
    }, 100);
}

function theatreClock() {
    const th = theatre;
    if (!th) return;
    $('cz-time').classList.remove('cz-timeless');
    $('cz-date').textContent = th.clockText();
    $('cz-speed').textContent = th.rateText();
    const on = th.playing;
    $('cz-play').textContent = on ? '❚❚' : '▶';
    $('cz-play').setAttribute('aria-label', on ? s.ui.pause : s.ui.play);
    const scrub = $('cz-scrub');
    if (!scrub.dragging) scrub.value = String(Math.round(th.p / th.duration * 1000));
    if (th.ready) storyText(th.stageText());
}

function buildScenarios() {
    const sheet = $('cz-scenes');
    const tile = (box, name, onClick, tag) => {
        const b = el('button', 'cz-scene', box);
        b.type = 'button';
        el('span', 'cz-scene-name', b, name);
        if (tag) el('span', 'cz-scene-tag', b, tag);
        b.addEventListener('click', () => {
            sheet.hidden = true;
            onClick();
        });
    };
    EVENTS.forEach((e) => tile($('cz-scene-events'), e[lang] || e.ru, () => startEvent(e.id)));
    SIMS.forEach((m) => tile($('cz-scene-sims'), m[lang] || m.ru, () => startSim(m.id), s.scen[m.truth]));
    $('cz-scen-btn').addEventListener('click', () => { sheet.hidden = false; });
    $('cz-scenes-close').addEventListener('click', () => { sheet.hidden = true; });
    sheet.addEventListener('click', (e) => { if (e.target === sheet) sheet.hidden = true; });
    $('cz-story-close').addEventListener('click', endScenario);
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        if (!sheet.hidden) sheet.hidden = true;
        else if (theatre) endScenario();
    });
    const scrub = $('cz-scrub');
    scrub.addEventListener('input', () => {
        scrub.dragging = true;
        if (theatre) theatre.seek(scrub.value / 1000 * theatre.duration);
    });
    scrub.addEventListener('change', () => { scrub.dragging = false; });
    engine.on('frame', () => { if (theatre) theatreSoon(); });
}

// ---------------------------------------------------------------- the scale ruler

let rulerAt = 0;

function ruler() {
    const now = performance.now();
    if (now - rulerAt < 150 || !engine) return;
    rulerAt = now;
    const mpp = engine.metresPerPixel();
    const r = core.ruler(mpp * 110, s.units);
    $('cz-ruler-bar').style.width = Math.round(r.metres / mpp) + 'px';
    $('cz-ruler-text').textContent = r.text;
}

// ---------------------------------------------------------------- the card of an object

function fact(list, label, value) {
    if (value === undefined || value === null || value === '' || (typeof value === 'number' && !isFinite(value))) return;
    const row = el('div', 'cz-fact', list);
    el('span', 'cz-fact-k', row, label);
    el('span', 'cz-fact-v', row, value);
}

function distances(o) {
    const pos = o.pos(new THREE.Vector3());
    const unit = core.UNIT[o.level];
    const earth = engine.convert(new THREE.Vector3(), 1, o.level, new THREE.Vector3());
    const sun = o.level >= 2 ? engine.convert(new THREE.Vector3(), 2, o.level, new THREE.Vector3()) : null;
    return {earth: earth.distanceTo(pos) * unit, sun: sun ? sun.distanceTo(pos) * unit : null};
}

function showCard(o) {
    const card = $('cz-card');
    if (!o) {
        card.hidden = true;
        document.body.classList.remove('cz-card-open');
        if (engine) engine.setInset(0);
        return;
    }
    if (page.signedIn && explored.add(o.en)) sendExplored(false);
    card.hidden = false;
    document.body.classList.add('cz-card-open');
    $('cz-card-name').textContent = name(o);
    $('cz-card-kind').textContent = (s.kinds[o.kind] || '') + ' · ' + levelTitle(o.level);
    const list = $('cz-card-facts');
    list.textContent = '';
    const info = o.info || {};
    const d = distances(o);
    const self = o.id === 'earth';
    if (!self && o.kind !== 'constellation' && o.kind !== 'universe') fact(list, s.facts.fromEarth, core.distance(d.earth, s.units));
    if (d.sun !== null && o.id !== 'sun' && o.level <= 2 && o.kind !== 'orbit') fact(list, s.facts.fromSun, core.distance(d.sun, s.units));
    if (info.d !== undefined && o.level >= 3 && o.id !== 'sun-star') fact(list, s.facts.fromSun, core.distance(info.d * core.LY, s.units));
    if (info.radius) fact(list, s.facts.radius, core.num(info.radius, info.radius < 100 ? 1 : 0) + '\u00a0' + s.units.km);
    if (info.radiusLy) fact(list, s.facts.radius, core.distance(info.radiusLy * core.LY, s.units));
    if (info.height) fact(list, s.facts.height, core.num(info.height) + '\u00a0' + s.units.km);
    if (info.mass) fact(list, s.facts.mass, sci(info.mass, s.units.kg));
    if (info.period) fact(list, o.kind === 'orbit' ? s.facts.turn : s.facts.period, o.kind === 'orbit'
        ? core.num(info.period, 1) + '\u00a0' + s.units.min : days(info.period));
    if (info.day) fact(list, s.facts.day, core.num(info.day, 2) + '\u00a0' + s.units.h);
    if (info.a && o.kind !== 'moon') fact(list, s.facts.a, core.num(info.a, 2) + '\u00a0' + s.units.au);
    if (info.a && o.kind === 'moon') fact(list, s.facts.a, core.num(info.a) + '\u00a0' + s.units.km);
    if (info.temp) fact(list, s.facts.temp, core.num(info.temp) + '\u00a0K');
    if (info.mag !== undefined && o.kind === 'star') fact(list, s.facts.mag, core.num(info.mag, 2));
    if (info.absmag !== undefined && o.kind === 'star') fact(list, s.facts.absmag, core.num(info.absmag, 2));
    if (info.spect) fact(list, s.facts.spect, info.spect);
    if (info.type) fact(list, s.facts.type, s.types[info.type] || info.type);
    if (info.planets) fact(list, s.facts.planets, String(info.planets));
    const text = texts[o.en];
    $('cz-card-text').textContent = text ? text[lang] || text.ru || '' : '';
    const real = (page.levels || [])[o.level - 1];
    $('cz-card-note').textContent = hasPhoto(o.en) ? s.ui.photoNote : o.level >= 4 && real ? real.real : '';
    cardInset();
}

/** On a phone the card is a sheet over the lower part of the stage: the object stays in sight above it. */
function cardInset() {
    const card = $('cz-card');
    if (!engine) return;
    const stage = $('cz-stage');
    const sheet = !card.hidden && card.getBoundingClientRect().width >= stage.clientWidth - 2;
    engine.setInset(sheet ? card.offsetHeight : 0);
}

function buildCard() {
    window.addEventListener('resize', () => cardInset());
    $('cz-card-close').addEventListener('click', () => engine && engine.select(null));
    $('cz-fly').addEventListener('click', () => engine && engine.selected && engine.flyTo(engine.selected));
    $('cz-follow').addEventListener('click', () => {
        if (!engine || !engine.selected) return;
        engine.flyTo(engine.selected, {log: Math.max(engine.minLog() + 0.3, Math.min(engine.logD, engine.viewLog(engine.selected) + 1.5)),
                                       seconds: 0.9});
    });
    // The bottom sheet on a phone: a pull down closes it.
    const card = $('cz-card');
    let y0 = null;
    card.addEventListener('touchstart', (e) => { y0 = e.touches[0].clientY; }, {passive: true});
    card.addEventListener('touchend', (e) => {
        if (y0 !== null && e.changedTouches[0].clientY - y0 > 70 && card.scrollTop <= 0) engine && engine.select(null);
        y0 = null;
    });
}

// ---------------------------------------------------------------- data for programs

function loadCatalog() {
    if (catalog) return Promise.resolve(catalog);
    const get = (n) => fetch(page.base + 'data/' + n + '?v=' + page.version).then((r) => (r.ok ? (n.endsWith('.bin')
        ? r.arrayBuffer() : r.json()) : null)).catch(() => null);
    const names = ['near.json', 'moons.json', 'small.json', 'clusters.json', 'nebulae.json', 'localgroup.json',
                   'superclusters.json', 'exoplanets.json', 'stars.idx.json', 'stars.bin'];
    return Promise.all(names.map(get)).then((r) => {
        catalog = {near: r[0], moons: r[1], small: r[2], clusters: r[3], nebulae: r[4], localgroup: r[5],
                   superclusters: r[6], exoplanets: r[7], starsIdx: r[8], stars: r[9] ? new Float32Array(r[9]) : null};
        if (World()) World().setCatalog(catalog);
        return catalog;
    });
}

// ---------------------------------------------------------------- drawings of programs (units of the level)

const KM_AU = 149597870.7;

function drawingPoint(level, v) {
    let p;
    if (level === 1) p = core.eclToEq([v[0] / 1000, v[1] / 1000, v[2] / 1000]);
    else if (level === 2) p = core.eclToEq([v[0] / KM_AU, v[1] / KM_AU, v[2] / KM_AU]);
    else if (level === 3) p = v;
    else if (level === 4) p = core.galToEq([v[0] / 1000, v[1] / 1000, v[2] / 1000]);
    else if (level === 5) p = core.galToEq([v[0] / 1e6, v[1] / 1e6, v[2] / 1e6]);
    else p = core.galToEq(v);
    return new THREE.Vector3(p[0], p[2], -p[1]);
}

const COLORS = {red: '#ff5a5f', orange: '#ff9a3c', yellow: '#ffd23f', green: '#4ade80', cyan: '#22d3ee', blue: '#60a5fa',
                purple: '#c084fc', pink: '#f472b6', white: '#ffffff', gray: '#9ca3af', brown: '#c08457'};

function colorOf(c) { return new THREE.Color(COLORS[c] || c || '#ffffff'); }

function drawLine(level, points, color, opacity) {
    const L = engine.levels[level];
    const g = new THREE.BufferGeometry().setFromPoints(points);
    const m = new THREE.LineBasicMaterial({color: colorOf(color), transparent: true, opacity: opacity || 0.95,
                                           depthWrite: false, blending: THREE.AdditiveBlending});
    const line = new THREE.Line(g, m);
    line.frustumCulled = false;
    L.drawings.add(line);
    return line;
}

function drawPoint(level, at, color, size) {
    const L = engine.levels[level];
    const g = new THREE.BufferGeometry().setFromPoints([at]);
    const m = new THREE.PointsMaterial({color: colorOf(color), size: 5 * (size || 1), sizeAttenuation: false,
                                        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending});
    const p = new THREE.Points(g, m);
    p.frustumCulled = false;
    L.drawings.add(p);
}

function clearAll() {
    if (!engine) return;
    for (let i = 1; i <= 6; i++) {
        engine.levels[i].clearDrawings();
        engine.levels[i].drawLabels = null;
        engine.levels[i].programLabels = [];
    }
    engine.setHighlights([]);
}

function addLabel(level, pos, text) {
    const L = engine.levels[level];
    L.programLabels = L.programLabels || [];
    L.programLabels.push({pos: pos, text: text});
}

// ---------------------------------------------------------------- missions and the laboratory

let editor = null;
let run = null;
const mission = page.mission;
const solution = mission ? decode(mission.solution) : '';

function decode(text) {
    if (!text) return '';
    const raw = atob(text), bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    return new TextDecoder('utf-8').decode(bytes);
}

function missionLevel() {
    if (mission) return mission.level;
    return +($('cz-lab-level') ? $('cz-lab-level').value : 2) || 2;
}

function spec() {
    const base = Object.assign({}, mission ? mission.scene || {} : {});
    const variant = mission && mission.variants ? mission.variants[0] : null;
    if (variant) Object.assign(base, variant);
    if (mission && mission.steps) base.steps = mission.steps;
    return base;
}

const PALETTE = {
    c_body: 'mars = body("Mars")', c_dist: 'd = mars.distance', c_bodies: 'for p in bodies("planet"):',
    c_print: 'print(p.name, p.period)', c_date: 'print(date())', c_set: 'set_date("2027-08-02")', c_wait: 'wait(1)',
    c_phase: 'f = phase()', c_angle: 'a = angle("Sun", "Moon")', c_alt: 'h = altitude("Sun")',
    c_launch: 's = launch(7.7)', c_add: 'add_body("Планета", 6e24, 1.5e8, 0, 0, 30)', c_sim: 'simulate(365)',
    c_point: 'point(x, y, color="yellow")', c_line: 'line(0, 0, x, y)', c_path: 'path(points, color="cyan")',
    c_label: 'label(x, y, "Марс")', c_clear: 'clear()', c_look: 'look_at("Moon")', c_zoom: 'zoom(2)',
    c_high: 'highlight("Sirius", "yellow")', c_obs: 'observer("Proxima Centauri")', c_math: 'import math',
    c_sqrt: 'v = math.sqrt(G * M_EARTH / r)'
};

function buildEditor() {
    const P = window.PyLand;
    Object.keys(PALETTE).forEach((k) => { P.palette.BLOCKS[k] = PALETTE[k]; });
    const keep = ['print', 'for', 'if', 'list', 'tuple', 'dict', 'set', 'str', 'def', 'class', 'try', 'import'];
    const groups = [{key: s.ui.cosmos, blocks: Object.keys(PALETTE)}]
        .concat(P.palette.GROUPS.filter((g) => keep.indexOf(g.key) >= 0));
    const key = 'cosmos:' + user + ':' + (mission ? mission.id : 'lab:' + (page.project && page.project.key || 'new'));
    let code = null;
    try { code = localStorage.getItem(key); } catch (e) { /* private mode */ }
    if (code === null) code = mission ? page.saved || mission.start || '' : (page.project && page.project.code) || s.starter;
    editor = new P.Editor($('cz-editor'), {
        code: code, view: 'code', blocks: null, strings: s.editor, groups: groups,
        onChange: (text) => {
            if (page.readOnly) return;
            try { localStorage.setItem(key, text); } catch (e) { /* full */ }
        }
    });
    editor.clearKey = key;
}

function say(text, kind) {
    const m = $('cz-message');
    m.textContent = '';
    m.className = 'cz-message' + (kind ? ' cz-' + kind : '');
    m.hidden = !text;
    if (typeof text === 'string') m.textContent = text;
    else if (text) m.appendChild(text);
}

function output(text, append) {
    const out = $('cz-output');
    out.textContent = append ? out.textContent + text : text;
    out.hidden = !out.textContent;
    out.scrollTop = out.scrollHeight;
}

function errorText(error) {
    return (error.line ? s.ui.line + ' ' + error.line + ': ' : '') + error.message;
}

function running(on) {
    $('cz-run').hidden = on;
    $('cz-stop').hidden = !on;
}

function prepare() {
    if (theatre || eventView) endScenario();
    clearAll();
    output('');
    say('');
    if (!engine) return;
    const sp = spec();
    const t = core.parseDate(sp.date || '2027-01-01 00:00');
    if (t !== null) engine.setTime(t);
    engine.setRate(0);
}

/** Runs the whole program headless, then plays its events (or one per press of «Шаг»). */
function start(stepping) {
    const W = World();
    if (!W) {
        say(s.ui.loading);
        return;
    }
    stop();
    return loadCatalog().then(() => {
        prepare();
        const code = editor.getCode();
        const result = W.simulate(code, spec(), {maxSteps: mission ? mission.steps : 300000});
        run = {events: result.events || [], at: 0, result: result, stepping: !!stepping, stopped: false,
               code: code};
        const times = run.events.filter((e) => e.type === 'wait' || e.type === 'date').length;
        run.budget = times ? Math.max(0.04, Math.min(1.2, 14 / times)) : 1;
        running(true);
        if (stepping) return next();
        return play();
    });
}

function stop() {
    if (run) run.stopped = true;
    running(false);
    if (editor) editor.show(0);
}

function play() {
    const r = run;
    const loop = () => {
        if (r.stopped || r !== run) return Promise.resolve();
        if (r.at >= r.events.length) return finish(r);
        return next().then(loop);
    };
    return loop();
}

function next() {
    const r = run;
    if (!r) return Promise.resolve();
    if (r.at >= r.events.length) return finish(r);
    const event = r.events[r.at++];
    if (editor && event.line) editor.show(event.line);
    return replay(event, r).then(() => {
        if (r.stepping && r.at >= r.events.length) return finish(r);
        return null;
    });
}

function pause(ms) { return new Promise((res) => setTimeout(res, ms)); }

function replay(e, r) {
    const level = missionLevel();
    if (e.type === 'print') {
        output(e.text, true);
        return Promise.resolve();
    }
    if (!engine) return Promise.resolve();
    switch (e.type) {
    case 'date':
        engine.setTime(e.t);
        return pause(80 * r.budget);
    case 'wait': {
        const span = Math.abs(e.to - e.from) / 86400000;
        const seconds = Math.min(1.6, 0.25 + Math.log10(1 + span) * 0.5) * r.budget;
        if (seconds < 0.03) {
            engine.setTime(e.to);
            return Promise.resolve();
        }
        engine.t = e.from;
        return engine.animateTime(e.to, seconds);
    }
    case 'launch': {
        const pts = (e.path || []).map((p) => new THREE.Vector3(p[0] / 1000, p[2] / 1000, -p[1] / 1000));
        const line = drawLine(1, pts, e.result && e.result.crashed ? '#ff6b6b' : '#7fffd4', 0.95);
        line.geometry.setDrawRange(0, 0);
        const far = pts.reduce((m, p) => Math.max(m, p.length()), 10);
        const earth = engine.find('Earth');
        if (earth && (engine.focusLevel() !== 1 || Math.abs(engine.logD - Math.log10(far * 2.6e6)) > 0.6)) {
            engine.flyTo(earth, {log: Math.log10(far * 2.6e6), seconds: 0.8});
        }
        return new Promise((res) => {
            const total = pts.length, began = performance.now(), ms = 1400 * Math.max(0.3, r.budget);
            const step = () => {
                if (r.stopped) return res();
                const k = Math.min(1, (performance.now() - began) / ms);
                line.geometry.setDrawRange(0, Math.max(2, Math.floor(total * k)));
                engine.wake();
                if (k < 1) requestAnimationFrame(step);
                else res();
            };
            step();
        });
    }
    case 'sim':
        (e.bodies || []).forEach((b, i) => {
            const pts = (b.path || []).map((p) => drawingPoint(2, [p[0], p[1], 0]));
            if (pts.length > 1) drawLine(2, pts, ['#ffd23f', '#60a5fa', '#f472b6', '#4ade80', '#c084fc'][i % 5], 0.9);
        });
        return pause(400 * r.budget);
    case 'point':
        drawPoint(level, drawingPoint(level, [e.x, e.y, e.z || 0]), e.color, e.size);
        return pause(Math.min(40, 30 * r.budget));
    case 'line':
        drawLine(level, [drawingPoint(level, e.a), drawingPoint(level, e.b)], e.color);
        return pause(Math.min(40, 30 * r.budget));
    case 'path':
        drawLine(level, (e.points || []).map((p) => drawingPoint(level, p)), e.color);
        return pause(120 * r.budget);
    case 'label':
        addLabel(level, drawingPoint(level, [e.x, e.y, e.z || 0]), e.text);
        return pause(60 * r.budget);
    case 'clear':
        clearAll();
        return Promise.resolve();
    case 'look': {
        const o = engine.find(e.name);
        if (!o) return Promise.resolve();
        // The mission's own focus of a bigger level is already in view (see focusDefault).
        if (mission && o.level > missionLevel() && e.name === spec().focus) return Promise.resolve();
        engine.select(o);
        return engine.flyTo(o, {seconds: Math.min(2.5, 1.6 * Math.max(0.4, r.budget))});
    }
    case 'zoom':
        return engine.zoomToLevel(e.level).then(() => pause(500));
    case 'highlight': {
        const o = engine.find(e.name);
        if (o) engine.setHighlights(engine.highlights.concat([o]));
        return pause(Math.min(60, 40 * r.budget));
    }
    case 'observer': {
        const o = engine.find(e.name);
        if (!o) return Promise.resolve();
        const pos = o.pos(new THREE.Vector3());
        const dir = pos.length() > 0 ? pos.clone().normalize() : null;
        return engine.flyTo(o, {log: 13.2, dir: dir, seconds: 2.4});
    }
    default:
        return Promise.resolve();
    }
}

function finish(r) {
    if (r.finished) return Promise.resolve();
    r.finished = true;
    running(false);
    if (editor) editor.show(0);
    if (r.result.error) {
        say(errorText(r.result.error), 'error');
        if (editor && r.result.error.line) editor.show(r.result.error.line, true);
        return Promise.resolve();
    }
    if (!mission) return Promise.resolve();
    const W = World();
    let verdict;
    try {
        verdict = W.check(mission, r.code, solution, catalog);
    } catch (err) {
        console.error(err);
        say(s.ui.tryAgain, 'error');
        return Promise.resolve();
    }
    if (!verdict.ok) {
        let text = s.why[verdict.why] || s.ui.tryAgain;
        if (verdict.why === 'error' && verdict.error) text = errorText(verdict.error);
        if (verdict.why === 'require') text = s.ui.require + ' ' + verdict.missing.join(', ');
        if (verdict.why === 'forbid') text = s.ui.forbid + ' ' + verdict.missing.join(', ');
        if (verdict.variant > 0 && verdict.why !== 'error') text = s.ui.otherData + ' ' + text;
        say(text, 'error');
        return Promise.resolve();
    }
    win(verdict.stars, r.code);
    return Promise.resolve();
}

function starsText(n) { return '★★★☆☆☆'.slice(3 - n, 6 - n); }

function win(stars, code) {
    const box = el('div', 'cz-win');
    el('span', 'cz-win-stars', box, starsText(stars));
    el('span', 'cz-win-text', box, stars === 3 ? s.ui.win : s.ui.win + ' ' + s.ui.shorter);
    if (page.next) {
        const a = el('a', 'pl-btn pl-btn-primary', box, s.ui.next);
        a.href = page.next;
    } else {
        const a = el('a', 'pl-btn', box, s.ui.map);
        a.href = page.urls.map;
    }
    say(box, 'win');
    const best = Math.max(stars, page.stars || 0);
    $('cz-stars').textContent = starsText(best);
    page.stars = best;
    const item = {mission: mission.id, stars: stars, code: code.slice(0, 8000)};
    if (!page.signedIn) return;
    progress.add(item);
    if (busy) {
        toast(s.ui.later, 'info');
        return;
    }
    sendProgress().then((ok) => {
        if (!ok && busy) toast(s.ui.later, 'info');
    });
}

function buildMission() {
    buildEditor();
    $('cz-run').addEventListener('click', () => start(false));
    $('cz-stop').addEventListener('click', stop);
    $('cz-step').addEventListener('click', () => {
        if (run && run.stepping && !run.finished && !run.stopped) next();
        else start(true);
    });
    $('cz-reset').addEventListener('click', () => {
        stop();
        prepare();
        focusDefault();
    });
    if (mission) {
        $('cz-stars').textContent = starsText(page.stars || 0);
        const hints = $('cz-hints'), button = $('cz-hint');
        let shown = 0;
        button.hidden = !(mission.hints || []).length;
        button.addEventListener('click', () => {
            if (shown >= mission.hints.length) return;
            el('li', '', hints, mission.hints[shown++]);
            hints.hidden = false;
            if (shown >= mission.hints.length) button.disabled = true;
        });
        $('cz-clear').addEventListener('click', () => {
            const ask = window.OlympUI && window.OlympUI.confirm ? window.OlympUI.confirm(s.ui.confirmClear)
                : Promise.resolve(true);
            ask.then((yes) => {
                if (!yes) return;
                editor.setCode(mission.start || '');
                try { localStorage.removeItem(editor.clearKey); } catch (e) { /* ignore */ }
            });
        });
    } else buildLab();
    $('cz-panel-toggle').addEventListener('click', () => {
        document.body.classList.toggle('cz-panel-min');
        setTimeout(() => engine && engine.resize(), 260);
    });
}

function buildLab() {
    const levelSelect = $('cz-lab-level');
    if (page.project && page.project.level) levelSelect.value = String(page.project.level);
    levelSelect.addEventListener('change', () => focusDefault());
    const save = $('cz-save');
    if (!save) return;
    save.addEventListener('click', () => {
        const title = ($('cz-title') && $('cz-title').value.trim()) || '';
        const body = {key: page.project && page.project.mine ? page.project.key : '', title: title,
                      code: editor.getCode(), level: +levelSelect.value,
                      public: !!($('cz-public') && $('cz-public').checked)};
        if (busy) {
            toast(s.ui.busySave, 'error');
            return;
        }
        save.disabled = true;
        post(page.urls.save, body).then((r) => {
            save.disabled = false;
            if (r.busy) {
                busy = true;
                toast(s.ui.busySave, 'error');
                return;
            }
            if (!r.ok) {
                toast(r.error || s.ui.notSaved, 'error');
                return;
            }
            toast(s.ui.saved);
            if (!page.project || page.project.key !== r.key) {
                window.location.href = page.urls.project.replace('KEY', r.key);
            }
        });
    });
    const share = $('cz-share');
    if (share && page.project && page.project.key) {
        share.hidden = false;
        share.addEventListener('click', () => {
            const url = window.location.origin + page.urls.project.replace('KEY', page.project.key);
            (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject()).then(
                () => toast(s.ui.copied), () => toast(url, 'info'));
        });
    }
    const del = $('cz-delete');
    if (del) {
        del.addEventListener('click', () => {
            window.OlympUI.confirm(s.ui.confirmDelete, {danger: true}).then((yes) => {
                if (!yes) return;
                post(page.urls.delete, {}).then((r) => {
                    if (r.ok) window.location.href = page.urls.my || page.urls.map;
                    else toast(s.ui.notSaved, 'error');
                });
            });
        });
    }
    const mod = $('cz-moderate');
    if (mod) {
        mod.addEventListener('click', () => {
            post(page.urls.moderate, {hidden: !page.project.hidden}).then((r) => {
                if (r.ok) window.location.reload();
            });
        });
    }
}

function focusDefault() {
    if (!engine) return;
    const level = missionLevel();
    const sp = spec();
    // A name of a bigger level ("Milky Way" in a mission inside the Galaxy) means the centre of this one.
    const named = sp.focus && engine.find(sp.focus);
    const target = (named && named.level <= level ? named : null) || engine.centreOf(level);
    if (target) engine.jumpTo(target, level === 1 ? 7.9 : core.HOME_LOG[level]);
    else engine.goalLog = engine.logD = core.HOME_LOG[level];
    const dir = engine.homeDir(level);
    if (dir && (!named || named === target || named.level > level)) engine.dir.copy(dir);
    if (sp.observer) {
        const o = engine.find(sp.observer);
        if (o) engine.jumpTo(o, 13.2);
    }
    engine.wake();
}

// ---------------------------------------------------------------- phones: the keyboard does not cover fields

function viewport() {
    const vv = window.visualViewport;
    const apply = () => {
        const h = vv ? vv.height : window.innerHeight;
        document.documentElement.style.setProperty('--cz-vh', h + 'px');
        document.documentElement.style.setProperty('--cz-top', (vv ? vv.offsetTop : 0) + 'px');
        const active = document.activeElement;
        if (active && /INPUT|TEXTAREA/.test(active.tagName) && active.scrollIntoView) {
            active.scrollIntoView({block: 'nearest'});
        }
        if (engine) engine.resize();
    };
    if (vv) {
        vv.addEventListener('resize', apply);
        vv.addEventListener('scroll', apply);
    }
    window.addEventListener('resize', apply);
    apply();
}

// ---------------------------------------------------------------- start

function startView() {
    // A first look at the Earth from the side of the evening: day, night and the city lights at once.
    let placed = false;
    engine.on('index', () => {
        if (placed) return;
        const earth = engine.find('Earth');
        if (!earth) return;
        placed = true;
        if (mode !== 'view') return focusDefault();
        engine.jumpTo(earth, 7.62);
        requestAnimationFrame(() => {
            if (engine.sunDirection) {
                const sun = engine.sunDirection.clone();
                const side = new THREE.Vector3(0, 1, 0).cross(sun).normalize();
                engine.dir.copy(sun.multiplyScalar(0.35).addScaledVector(side, 0.9).add(new THREE.Vector3(0, 0.3, 0))
                    .normalize());
                engine.wake();
            }
        });
    });
}

function main() {
    document.documentElement.classList.add('cz-html');
    viewport();
    buildLevels();
    engine = startEngine();
    buildSearch();
    buildMenu();
    buildFullscreen();
    if (engine) {
        buildClock();
        buildScenarios();
        buildCard();
        startView();
        const first3 = [1, 2, 3].map((i) => engine.levels[i].load());
        engine.wake();
        // The measure of the device waits for the loading, so its answer is the same every time.
        Promise.all(first3).then(() => setTimeout(() => engine.benchmark(), 1500));
        let first = true;
        engine.on('frame', () => {
            if (first) {
                first = false;
                const loading = $('cz-loading');
                if (loading) loading.hidden = true;
            }
        });
        setInterval(() => sendExplored(false), 60000);
    } else {
        const loading = $('cz-loading');
        if (loading) loading.hidden = true;
        $('cz-time').hidden = true;
    }
    if (mode !== 'view') {
        buildMission();
        loadCatalog();
    }
    if (page.signedIn && !busy) setTimeout(sendProgress, 4000);
    showLevel(1);
}

main();
