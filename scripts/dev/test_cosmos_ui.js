/* Tests of the parts of «Код Вселенной» that need no WebGL (resources/games/cosmos/core.js): the levels of
 * scale, unit formatting, dates, clock speeds, search, labels, quality tiers, the save queue and the local
 * cache of stars.
 *
 *     node scripts/dev/test_cosmos_ui.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');

const core = require(path.join(__dirname, '..', '..', 'resources', 'games', 'cosmos', 'core.js'));

const NB = '\u00a0';
const UNITS = {km: 'км', au: 'а.\u00a0е.', ly: ['световой год', 'световых года', 'световых лет'],
               kly: 'тыс. св. лет', mly: 'млн св. лет', gly: 'млрд св. лет'};

function memoryStore() {
    const data = {};
    return core.storage({
        getItem: (k) => (k in data ? data[k] : null),
        setItem: (k, v) => { data[k] = String(v); },
        removeItem: (k) => { delete data[k]; },
        data
    });
}

test('each level owns its band and neighbours cross-fade', () => {
    for (let level = 1; level <= 6; level++) {
        assert.ok(Math.abs(core.weight(level, core.HOME_LOG[level]) - 1) < 1e-9, 'level ' + level + ' at home');
        assert.strictEqual(core.activeLevel(core.HOME_LOG[level]), level);
    }
    // Between the Earth and the Solar System both are partly drawn.
    const mid = (core.BANDS[1][2] + core.BANDS[1][3]) / 2;
    assert.ok(core.weight(1, mid) > 0 && core.weight(1, mid) < 1);
    assert.ok(core.weight(2, mid) > 0);
    assert.strictEqual(core.weight(6, core.HOME_LOG[1]), 0);
    assert.strictEqual(core.clampLog(100), core.MAX_LOG);
    assert.strictEqual(core.clampLog(-1), core.MIN_LOG);
});

test('frames: scene axes and galactic coordinates go back and forth', () => {
    const v = [1.5, -2, 3];
    assert.deepStrictEqual(core.fromScene(core.toScene(v)), v);
    const g = core.eqToGal(core.galToEq([0.3, -0.4, 0.8]));
    [0.3, -0.4, 0.8].forEach((x, i) => assert.ok(Math.abs(g[i] - x) < 1e-9));
    const e = core.eqToEcl(core.eclToEq([0.1, 0.2, 0.3]));
    [0.1, 0.2, 0.3].forEach((x, i) => assert.ok(Math.abs(e[i] - x) < 1e-12));
    // The galactic centre (l = 0, b = 0) lies in Sagittarius: RA ≈ 266.4°, Dec ≈ −28.9°.
    const c = core.galToEq(core.galactic(0, 0, 1));
    const ra = (Math.atan2(c[1], c[0]) * 180 / Math.PI + 360) % 360;
    const dec = Math.asin(c[2]) * 180 / Math.PI;
    assert.ok(Math.abs(ra - 266.4) < 0.2, 'ra ' + ra);
    assert.ok(Math.abs(dec + 28.94) < 0.2, 'dec ' + dec);
});

test('numbers and plurals in Russian', () => {
    assert.strictEqual(core.num(1234567), '1' + NB + '234' + NB + '567');
    assert.strictEqual(core.num(3.14159), '3,14');
    assert.strictEqual(core.num(12.0), '12');
    assert.strictEqual(core.num(-0.5), '−0,5');
    assert.strictEqual(core.num(Infinity), '—');
    const forms = ['год', 'года', 'лет'];
    assert.strictEqual(core.plural(1, forms), 'год');
    assert.strictEqual(core.plural(3, forms), 'года');
    assert.strictEqual(core.plural(11, forms), 'лет');
    assert.strictEqual(core.plural(21, forms), 'год');
    assert.strictEqual(core.plural(4.2, forms), 'года');
});

test('distances pick units a pupil knows', () => {
    assert.strictEqual(core.distance(384400e3, UNITS), '384' + NB + '400' + NB + 'км');
    assert.strictEqual(core.distance(core.AU, UNITS), '1' + NB + UNITS.au);
    assert.strictEqual(core.distance(4.2465 * core.LY, UNITS), '4,25' + NB + 'световых года');
    assert.strictEqual(core.distance(1 * core.LY, UNITS), '1' + NB + 'световой год');
    assert.strictEqual(core.distance(26000 * core.LY, UNITS), '26' + NB + UNITS.kly);
    assert.strictEqual(core.distance(2.5e6 * core.LY, UNITS), '2,5' + NB + UNITS.mly);
    assert.strictEqual(core.distance(46.5e9 * core.LY, UNITS), '46,5' + NB + UNITS.gly);
    assert.deepStrictEqual(core.ruler(1.34 * core.AU, UNITS), {metres: core.AU, text: '1' + NB + UNITS.au});
    assert.strictEqual(core.ruler(2.11 * core.LY, UNITS).text, '2' + NB + 'световых года');
    assert.strictEqual(core.ruler(0.06 * core.AU, UNITS).text, '0,05' + NB + UNITS.au);
    assert.strictEqual(core.ruler(11000 * core.LY, UNITS).text, '10' + NB + UNITS.kly);
    assert.strictEqual(core.ruler(7300e3, UNITS).text, '5' + NB + '000' + NB + 'км');
    assert.strictEqual(core.roundLength(7300), 5000);
    assert.strictEqual(core.roundLength(0.031), 0.02);
    assert.strictEqual(core.roundLength(100), 100);
});

test('dates are shown and typed in Osh time', () => {
    const t = Date.UTC(2027, 7, 2, 6, 7);
    assert.strictEqual(core.formatDate(t), '2027-08-02 12:07');
    assert.strictEqual(core.parseDate('2027-08-02 12:07'), t);
    assert.strictEqual(core.parseDate('2027-8-2'), Date.UTC(2027, 7, 2) - core.OSH_OFFSET);
    assert.strictEqual(core.parseDate('2027-02-30'), null);
    assert.strictEqual(core.parseDate('5000-01-01'), null);
    assert.strictEqual(core.parseDate('завтра'), null);
    const words = {kyr: 'тыс. лет', myr: 'млн лет', gyr: 'млрд лет', later: 'через %s', ago: '%s назад'};
    const now = Date.UTC(2026, 11, 24);
    assert.strictEqual(core.when(t, now, words), '2027-08-02 12:07');
    assert.strictEqual(core.when(now + 12000 * core.YEAR_MS, now, words), 'через 12' + NB + 'тыс. лет');
    assert.strictEqual(core.when(now - 250e6 * core.YEAR_MS, now, words), '250' + NB + 'млн лет назад');
});

test('clock speeds step through pause and stop at the level limits', () => {
    assert.strictEqual(core.nextSpeed(0, 1, 1), 1);
    assert.strictEqual(core.nextSpeed(1, 1, 1), 60);
    assert.strictEqual(core.nextSpeed(1, -1, 1), 0);
    assert.strictEqual(core.nextSpeed(0, -1, 1), -1);
    const top = core.speedsFor(2).slice(-1)[0];
    assert.strictEqual(core.nextSpeed(top, 1, 2), top);
    assert.ok(core.speedsFor(4).slice(-1)[0] > core.speedsFor(3).slice(-1)[0]);
    assert.strictEqual(core.nextSpeed(5, 1, 6), 0);
});

test('star colours and brightness', () => {
    const sun = core.temperature(0.65);
    assert.ok(sun > 5500 && sun < 6000, 'sun ' + sun);
    const blue = core.starColor(-0.3), red = core.starColor(1.8);
    assert.ok(blue[2] > blue[0] && red[0] > red[2]);
    assert.ok(Math.abs(core.apparent(4.83, 10) - 4.83) < 1e-9);
    assert.ok(Math.abs(core.apparent(0, 100) - 5) < 1e-9);
});

test('live search: ё, Greek letters, words and priority', () => {
    const items = [
        {names: ['Альфа Центавра', 'Alpha Centauri'], priority: 50},
        {names: ['Бетельгейзе', 'Betelgeuse', 'α Ori'], priority: 40},
        {names: ['Земля', 'Жер', 'Earth'], priority: 100},
        {names: ['Звёздное скопление Плеяды', 'Pleiades'], priority: 10},
        {names: ['Марс', 'Mars'], priority: 90}
    ];
    assert.strictEqual(core.search(items, 'центавра')[0].names[0], 'Альфа Центавра');
    assert.strictEqual(core.search(items, 'alpha ori')[0].names[0], 'Бетельгейзе');
    assert.strictEqual(core.search(items, 'звездное')[0].names[0], 'Звёздное скопление Плеяды');
    assert.strictEqual(core.search(items, 'жер')[0].names[0], 'Земля');
    assert.strictEqual(core.search(items, 'ма')[0].names[0], 'Марс');
    assert.deepStrictEqual(core.search(items, '   '), []);
    assert.strictEqual(core.search(items, 'a', 1).length, 1);
    assert.strictEqual(core.normalize('Ёж  Αλφα'), 'еж alpha lambda phi alpha');
});

test('labels never overlap and higher priority wins', () => {
    const placed = core.placeLabels([
        {x: 100, y: 100, w: 60, h: 18, priority: 1, name: 'low'},
        {x: 110, y: 104, w: 60, h: 18, priority: 9, name: 'high'},
        {x: 400, y: 100, w: 60, h: 18, priority: 2, name: 'far'},
        {x: -200, y: 100, w: 60, h: 18, priority: 5, name: 'off'}
    ], 800, 600);
    assert.deepStrictEqual(placed.map((p) => p.name), ['high', 'far']);
    const hit = core.nearest([[10, 10, 'a'], [50, 50, 'b']], 46, 47, 12);
    assert.strictEqual(hit[2], 'b');
    assert.strictEqual(core.nearest([[10, 10, 'a']], 100, 100, 12), null);
});

test('quality tiers: first guess and benchmark', () => {
    assert.strictEqual(core.guessTier({webgl2: false}), 'low');
    assert.strictEqual(core.guessTier({mobile: true, cores: 8, memory: 2}), 'low');
    assert.strictEqual(core.guessTier({mobile: true, cores: 2}), 'low');
    assert.strictEqual(core.guessTier({mobile: true, cores: 8, memory: 8}), 'medium');
    // iPhone: Safari gives no memory.
    assert.strictEqual(core.guessTier({mobile: true, cores: 4, webgl2: true}), 'medium');
    assert.strictEqual(core.guessTier({cores: 4, memory: 8}), 'medium');
    assert.strictEqual(core.guessTier({cores: 12, memory: 16}), 'high');
    assert.strictEqual(core.adjustTier('high', 70), 'low');
    assert.strictEqual(core.adjustTier('high', 40), 'medium');
    assert.strictEqual(core.adjustTier('medium', 8), 'high');
    assert.strictEqual(core.adjustTier('medium', 20), 'medium');
    assert.strictEqual(core.adjustTier('low', 50), 'low');
    assert.ok(core.TIERS.low.galaxy < core.TIERS.high.galaxy && !core.TIERS.low.bloom);
});

test('save queue keeps the best result per mission and the local stars cache', () => {
    const store = memoryStore();
    const p = new core.Progress(store, 'ali');
    p.add({mission: 'm1', stars: 2, code: 'a'});
    p.add({mission: 'm1', stars: 1, code: 'b'});
    p.add({mission: 'm2', stars: 3, code: 'c'});
    p.add({mission: 'm1', stars: 3, code: 'd'});
    assert.deepStrictEqual(p.items().map((i) => i.mission + i.stars + i.code).sort(), ['m13d', 'm23c']);
    assert.deepStrictEqual(p.stars(), {m1: 3, m2: 3});
    assert.deepStrictEqual(store.get('cosmos:stars:ali'), {m1: 3, m2: 3});
    // A batch is sent; a mission passed meanwhile stays in the queue.
    const batch = p.items();
    p.add({mission: 'm3', stars: 1, code: 'e'});
    p.sent(batch);
    assert.deepStrictEqual(p.items().map((i) => i.mission), ['m3']);
    // Another user has their own queue.
    assert.deepStrictEqual(new core.Progress(store, 'bek').items(), []);
    for (let i = 0; i < 80; i++) p.add({mission: 'x' + i, stars: 1, code: ''});
    assert.ok(p.items().length <= 60);
});

test('explored objects go in one batch at most once a minute', () => {
    const store = memoryStore();
    const e = new core.Explored(store, 'ali', ['earth'], 0);
    assert.strictEqual(e.add('earth'), false);
    assert.strictEqual(e.add('moon'), true);
    assert.strictEqual(e.add('moon'), false);
    e.add('mars');
    assert.strictEqual(e.due(30000), false);
    assert.strictEqual(e.due(30000, true), true);
    assert.strictEqual(e.due(61000), true);
    const names = e.take(61000);
    assert.deepStrictEqual(names, ['moon', 'mars']);
    e.add('venus');
    e.sent(names);
    assert.strictEqual(e.due(62000), false);
    assert.strictEqual(e.due(122000), true);
    // What was not sent survives a reload.
    const again = new core.Explored(store, 'ali', [], 0);
    assert.deepStrictEqual(again.pending, ['venus']);
    assert.strictEqual(e.count(), 4);
});

test('flights rise over the separation and take a bounded time', () => {
    const from = 7.6, to = 22.5, sep = 22.4;
    assert.ok(Math.abs(core.flightLog(from, to, sep, 0) - from) < 1e-9);
    assert.ok(Math.abs(core.flightLog(from, to, sep, 1) - to) < 1e-9);
    // Earth → Moon at close range: the camera backs out to see both.
    const peak = core.flightLog(7.2, 7.2, 8.6, 0.5);
    assert.ok(peak > 8.6, 'peak ' + peak);
    const s = core.flightSeconds(from, to, sep);
    assert.ok(s >= 1.2 && s <= 5);
    assert.strictEqual(core.flightSeconds(7, 7, 0), 1.2);
});

test('stars up close: radii from the magnitude and the temperature agree with measured ones', () => {
    // [absolute magnitude V, temperature K, measured radius in solar radii]
    const known = [[4.83, 5772, 1.0], [4.38, 5790, 1.22], [5.71, 5260, 0.86], [1.42, 9940, 1.71], [11.18, 25000, 0.0081],
                   [15.45, 3042, 0.154], [13.2, 3134, 0.187], [-0.3, 4286, 25.4]];
    known.forEach(([M, T, R]) => {
        const r = core.starRadius(M, T);
        assert.ok(r / R > 0.8 && r / R < 1.25, M + ' ' + T + ': ' + r + ' vs ' + R);
    });
    assert.ok(Math.abs(core.bolometric(5772) + 0.07) < 0.05);
    // Sgr A* (4.3 million suns): the horizon is 1.27e10 m, about 0.08 au.
    assert.ok(Math.abs(core.horizon(4.297e6) / 1.27e10 - 1) < 0.01);
});

test('visual orbits put the companions where telescopes see them', () => {
    const sep = (o, y) => {
        const p = core.orbitOnSky(o, y);
        return [Math.hypot(p[0], p[1]), (Math.atan2(p[1], p[0]) * 180 / Math.PI + 360) % 360];
    };
    // Alpha Centauri B came closest on the sky in 2016 (4″ at the position angle 300°) and is farthest in 1995.
    const ac = {P: 79.91, T: 1875.66, e: 0.5179, a: 17.66, i: 79.20, node: 205.01, peri: 231.65};
    const [s16, pa16] = sep(ac, 2016.0);
    assert.ok(s16 > 3.5 && s16 < 4.6 && pa16 > 290 && pa16 < 315, s16 + ' ' + pa16);
    assert.ok(sep(ac, 1995.5)[0] > 16);
    // Sirius B: the widest elongation, 11.3″ at about 65°, came in 2022–2023.
    const si = {P: 50.128, T: 1994.571, e: 0.59142, a: 7.4957, i: 136.336, node: 45.40, peri: 149.161};
    const [s23, pa23] = sep(si, 2023.0);
    assert.ok(s23 > 11 && s23 < 11.6 && pa23 > 55 && pa23 < 70, s23 + ' ' + pa23);
    // Kepler's equation for any eccentricity.
    [0, 0.5, 0.9, 0.976].forEach((e) => [0.1, 1, 3, 6].forEach((M) => {
        const E = core.anomaly(M, e);
        assert.ok(Math.abs(E - e * Math.sin(E) - M) < 1e-9);
    }));
    const b = core.skyBasis(266.4, -29.0);
    const dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
    assert.ok(Math.abs(dot(b.north, b.east)) < 1e-12 && Math.abs(dot(b.north, b.los)) < 1e-12);
    assert.ok(Math.abs(core.decimalYear(Date.UTC(2026, 0, 1)) - 2026.0) < 0.002);
});

test('shaders stay defined on the GPUs of iPhones: no pow of a negative, no point on the far plane', () => {
    const fs = require('fs');
    const dir = path.join(__dirname, '..', '..', 'resources', 'games', 'cosmos');
    for (const name of ['shaders.js', 'solar.js', 'stars.js', 'earth.js', 'galaxy.js', 'local.js', 'web.js', 'near.js']) {
        const text = fs.readFileSync(path.join(dir, name), 'utf8');
        // pow(x, 2.0) gives NaN for x < 0 there, and the bloom spreads one NaN pixel over the whole picture.
        assert.ok(!/pow\([^;]*,\s*2\.0\)/.test(text), name + ': a square written as pow');
        // Every vertex with the logarithmic depth is kept off the far plane.
        const depth = text.split('#include <logdepthbuf_vertex>').length - 1;
        const clip = (text.match(/#include <logdepthbuf_vertex>(\\n'\s*\+\s*CLIP|\s*\$\{CLIP\})/g) || []).length;
        assert.strictEqual(clip, depth, name + ': ' + (depth - clip) + ' vertex shaders without CLIP');
    }
    // atan(y, x) of two variables only through cz_atan (undefined at the origin).
    const shaders = fs.readFileSync(path.join(dir, 'shaders.js'), 'utf8');
    const raw = (shaders.match(/[^_]atan\([^)]*,/g) || []).map((m) => m.slice(1));
    raw.forEach((m) => assert.ok(m === 'atan(y,' || m === 'atan(length(cross(a,', 'atan of two variables: ' + m));
});

test('galaxy photographs: each is light, named in the sources and belongs to a far galaxy', () => {
    const fs = require('fs');
    const root = path.join(__dirname, '..', '..');
    const near = fs.readFileSync(path.join(root, 'resources', 'games', 'cosmos', 'near.js'), 'utf8');
    const licenses = fs.readFileSync(path.join(root, 'docs', 'COSMOS-LICENSES.md'), 'utf8');
    const block = near.slice(near.indexOf('const PHOTOS = {'), near.indexOf('};', near.indexOf('const PHOTOS = {')));
    const entries = [...block.matchAll(/'([^']+)'|"([^"]+)"/g)].map((m) => m[1] || m[2]);
    const files = entries.filter((x) => x.startsWith('gal_'));
    const names = entries.filter((x) => !x.startsWith('gal_'));
    assert.ok(files.length >= 6 && files.length === names.length);
    assert.ok(/ANDROMEDA_PHOTO = \['gal_m31'/.test(near));
    files.push('gal_m31');
    names.forEach((en) => assert.ok(near.includes("['" + en + "'") || near.includes('["' + en + '"'), en));
    files.forEach((f) => {
        const file = path.join(root, 'resources', 'games', 'cosmos', 'tex', f + '.webp');
        assert.ok(fs.statSync(file).size < 60 * 1024, f + ' is too heavy for a phone');
        assert.ok(licenses.includes('`' + f + '.webp`'), f + ' has no source');
    });
    // The card of a galaxy seen as a photograph says so, not «модельный вид».
    const app = fs.readFileSync(path.join(root, 'resources', 'games', 'cosmos', 'app.js'), 'utf8');
    const page = fs.readFileSync(path.join(root, 'templates', 'games', 'cosmos', 'play.html'), 'utf8');
    assert.ok(/export function hasPhoto\(en\)/.test(near));
    assert.ok(/hasPhoto\(o\.en\) \? s\.ui\.photoNote/.test(app));
    assert.ok(page.includes("'photoNote': _("));
});

test('Sgr A*: its view stands farther on a phone, and the stops end at the hole', () => {
    const fs = require('fs');
    const dir = path.join(__dirname, '..', '..', 'resources', 'games', 'cosmos');
    const galaxy = fs.readFileSync(path.join(dir, 'galaxy.js'), 'utf8');
    const engine = fs.readFileSync(path.join(dir, 'engine.js'), 'utf8');
    assert.ok(/view: 20\.55, wide: true, stops: \[/.test(galaxy));
    assert.ok(/object\.view \+ \(object\.wide \? Math\.log10\(narrow\) : 0\)/.test(engine));
    assert.ok(/next !== undefined \? next : this\.logD/.test(engine));
});
