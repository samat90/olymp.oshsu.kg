/* «Код Вселенной»: the model a program works with, its Python commands and the check of a mission.
 * No DOM here: the page plays the events of a run, node tests run every mission with this file.
 *
 * Units: the Solar System in km, km/s, kg and days; stars and everything farther in light-years (ly).
 * Frames: Solar System bodies - heliocentric ecliptic J2000 (km); stars - heliocentric equatorial J2000 (ly);
 * clusters, nebulae, galaxies - galactocentric (ly), the Sun at (-26000, 0, 65).
 * The clock is Osh time (UTC+6), written "YYYY-MM-DD HH:MM".
 */
(function (root) {
    'use strict';

    var node = typeof module !== 'undefined' && module.exports;
    var interp = node ? require('../pyland/interp.js') : root.PyLand.interp;
    var Astronomy = node ? require('./vendor/astronomy/astronomy.min.js') : root.Astronomy;
    var kit = interp.kit;
    var PyError = interp.PyError;
    var fail = kit.fail;

    var MAX_EVENTS = 4000;
    var MAX_LAUNCHES = 300;
    // Work limits of one run beyond the steps of the interpreter: integration steps of flights, steps times pairs of
    // own bodies, objects made by body() and bodies().
    var MAX_FLY_STEPS = 2000000;
    var MAX_SIM_STEPS = 4000000;
    var MAX_OBJECTS = 300000;
    var MAX_DRAWN = 20000;
    var DEFAULT_DATE = '2027-01-01 00:00';
    var OSH_OFFSET = 6 * 3600000;
    var DAY_MS = 86400000;

    var G = 6.674e-20;
    var AU = 149597870.7;
    var LY = 9460730472580.8;
    var PC = 30856775814913.67;
    var C = 299792.458;
    var M_SUN = 1.989e30;
    var M_EARTH = 5.972e24;
    var M_MOON = 7.342e22;
    var R_EARTH = 6371;
    var R_MOON = 1737.4;
    var KM_PER_AU = Astronomy.KM_PER_AU;
    var LY_PER_PC = PC / LY;
    var GAL_SUN = [-26000, 0, 65];
    var OSH = new Astronomy.Observer(40.53, 72.80, 1000);
    // A flight "around the Moon" passes nearer than this to its centre (km).
    var MOON_NEAR = 20000;

    var CONSTANTS = {
        G: G, AU: AU, LY: LY, PC: PC, C: C, M_SUN: M_SUN, M_EARTH: M_EARTH, M_MOON: M_MOON,
        R_EARTH: 6371, DAY: 86400, YEAR: 365.25
    };

    /** Sun, planets, Pluto and the Moon: radius km, mass kg, semi-major axis km, sidereal period days. */
    var SOLAR = [
        ['Sun', 'Солнце', 'Күн', 'sun', 695700, 1.989e30, null, null],
        ['Mercury', 'Меркурий', 'Меркурий', 'planet', 2439.7, 3.3011e23, 57909050, 87.969],
        ['Venus', 'Венера', 'Чолпон', 'planet', 6051.8, 4.8675e24, 108208000, 224.701],
        ['Earth', 'Земля', 'Жер', 'planet', 6371.0, 5.972e24, 149598023, 365.256],
        ['Mars', 'Марс', 'Марс', 'planet', 3389.5, 6.4171e23, 227939200, 686.980],
        ['Jupiter', 'Юпитер', 'Юпитер', 'planet', 69911, 1.8982e27, 778570000, 4332.59],
        ['Saturn', 'Сатурн', 'Сатурн', 'planet', 58232, 5.6834e26, 1433530000, 10759.22],
        ['Uranus', 'Уран', 'Уран', 'planet', 25362, 8.6810e25, 2872460000, 30688.5],
        ['Neptune', 'Нептун', 'Нептун', 'planet', 24622, 1.02413e26, 4495060000, 60182],
        ['Pluto', 'Плутон', 'Плутон', 'dwarf', 1188.3, 1.303e22, 5906380000, 90560],
        ['Moon', 'Луна', 'Ай', 'moon', 1737.4, 7.342e22, 384399, 27.321661]
    ];
    var GALILEAN = {Io: 'io', Europa: 'europa', Ganymede: 'ganymede', Callisto: 'callisto'};

    // Short names people use: they lead to an object of the catalog when it has no such name itself.
    var ALIASES = {
        'Andromeda': 'Andromeda Galaxy', 'M31': 'Andromeda Galaxy', 'Андромеда': 'Andromeda Galaxy',
        'Triangulum': 'Triangulum Galaxy', 'M33': 'Triangulum Galaxy', 'Треугольник': 'Triangulum Galaxy',
        'LMC': 'Large Magellanic Cloud', 'SMC': 'Small Magellanic Cloud', 'Sgr A*': 'Sagittarius A*',
        'Alpha Centauri': 'Alpha Centauri A', 'Rigil Kentaurus': 'Alpha Centauri A', 'Proxima': 'Proxima Centauri',
        'Альфа Центавра': 'Alpha Centauri A', 'Проксима': 'Proxima Centauri', 'M45': 'Pleiades', 'M42': 'Orion Nebula',
        'M1': 'Crab Nebula', 'M87': 'Virgo Cluster'
    };

    var COLORS = {
        white: '#ffffff', yellow: '#ffd43b', red: '#ff5c5c', orange: '#ff922b', green: '#51cf66', blue: '#4d7cff',
        lightblue: '#9cc3ff', cyan: '#22d3ee', purple: '#b06cff', violet: '#b06cff', pink: '#f783ac',
        gray: '#9aa3b5', grey: '#9aa3b5', brown: '#b07a4f', gold: '#fcc419', lightyellow: '#fff3bf',
        black: '#1f2430',
        'белый': '#ffffff', 'жёлтый': '#ffd43b', 'желтый': '#ffd43b', 'красный': '#ff5c5c', 'оранжевый': '#ff922b',
        'зелёный': '#51cf66', 'зеленый': '#51cf66', 'синий': '#4d7cff', 'голубой': '#9cc3ff',
        'фиолетовый': '#b06cff', 'розовый': '#f783ac', 'серый': '#9aa3b5', 'коричневый': '#b07a4f',
        'золотой': '#fcc419', 'чёрный': '#1f2430', 'черный': '#1f2430',
        'ак': '#ffffff', 'сары': '#ffd43b', 'кызыл': '#ff5c5c', 'жашыл': '#51cf66', 'көк': '#4d7cff'
    };

    // ---------------------------------------------------------------- small helpers

    function sub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
    function add3(a, b) { return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]; }
    function scale3(a, k) { return [a[0] * k, a[1] * k, a[2] * k]; }
    function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
    function len3(a) { return Math.sqrt(dot(a, a)); }
    function cross(a, b) {
        return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    }
    function unit(a) { return scale3(a, 1 / len3(a)); }
    function round6(v) { return Math.round(v * 1e6) / 1e6; }

    function rotate(rot, v) {
        var r = rot.rot;
        return [r[0][0] * v[0] + r[1][0] * v[1] + r[2][0] * v[2],
                r[0][1] * v[0] + r[1][1] * v[1] + r[2][1] * v[2],
                r[0][2] * v[0] + r[1][2] * v[1] + r[2][2] * v[2]];
    }
    var EQJ_ECL = Astronomy.Rotation_EQJ_ECL();
    var ECL_EQJ = Astronomy.Rotation_ECL_EQJ();
    var EQJ_GAL = Astronomy.Rotation_EQJ_GAL();
    var GAL_EQJ = Astronomy.Rotation_GAL_EQJ();

    function vecOf(v, k) { return [v.x * k, v.y * k, v.z * k]; }

    function normalName(text) {
        return String(text).toLowerCase().replace(/ё/g, 'е').replace(/[^0-9a-zа-яөүңӊ\u0370-\u03ff]+/g, ' ').trim();
    }

    // ---------------------------------------------------------------- time

    function pad(n) { return (n < 10 ? '0' : '') + n; }

    function dateText(ms) {
        var d = new Date(Math.round(ms / 60000) * 60000 + OSH_OFFSET);
        return d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()) + ' ' +
            pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes());
    }

    function parseDate(text, line) {
        var m = typeof text === 'string' &&
            /^\s*(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?\s*$/.exec(text);
        if (!m) fail('Дата пишется так: "2027-03-20 14:30"', line, 'ValueError');
        var year = +m[1], month = +m[2], day = +m[3], hours = +(m[4] || 0), minutes = +(m[5] || 0);
        if (month < 1 || month > 12 || day < 1 || day > 31 || hours > 23 || minutes > 59) {
            fail('Такой даты нет: ' + text, line, 'ValueError');
        }
        if (year < 1700 || year > 2300) fail('Модель считает даты от 1700 до 2300 года', line, 'ValueError');
        return Date.UTC(year, month - 1, day, hours, minutes, +(m[6] || 0)) - OSH_OFFSET;
    }

    function astroTime(ms) { return Astronomy.MakeTime(new Date(ms)); }

    // ---------------------------------------------------------------- catalog

    var catalog = {};
    var index = {};
    var lists = {};

    function record(base, extra) {
        Object.keys(extra).forEach(function (k) { base[k] = extra[k]; });
        return base;
    }

    function addName(rec) {
        [rec.en, rec.ru, rec.ky, rec.b].forEach(function (name) {
            if (!name) return;
            var k = normalName(name);
            if (k && !index[k]) index[k] = rec;
        });
    }

    /** Heliocentric equatorial (ly) to galactocentric (ly). */
    function eqToGal(p) { return add3(rotate(EQJ_GAL, p), GAL_SUN); }
    function galToEq(p) { return rotate(GAL_EQJ, sub(p, GAL_SUN)); }

    function tempFromColor(ci) {
        if (typeof ci !== 'number') return null;
        return Math.round(4600 * (1 / (0.92 * ci + 1.7) + 1 / (0.92 * ci + 0.62)));
    }

    /**
     * catalog: the data files by name: near, moons, small, clusters, nebulae, localgroup, superclusters, exoplanets,
     * starsIdx ("stars.idx") and stars (Float32Array of stars.bin). Missing parts are skipped.
     */
    function setCatalog(data) {
        data = data || {};
        catalog = data;
        index = {};
        lists = {planet: [], dwarf: [], moon: [], asteroid: [], comet: [], star: [], cluster: [], nebula: [],
                 galaxy: [], supercluster: [], void: [], wall: [], web: []};
        SOLAR.forEach(function (row) {
            var rec = {en: row[0], ru: row[1], ky: row[2], kind: row[3], radius: row[4], mass: row[5], a: row[6],
                       period: row[7], solar: true, astro: row[0]};
            addName(rec);
            if (lists[rec.kind]) lists[rec.kind].push(rec);
        });
        (data.moons || []).forEach(function (m) {
            if (m.en === 'Moon' || m.planet === 'Earth') return;
            var rec = {en: m.en, ru: m.ru, ky: m.ky, kind: 'moon', radius: m.r, mass: null, a: m.a, e: m.e || 0,
                       i: m.i || 0, period: m.period, planet: m.planet, solar: true, galilean: GALILEAN[m.en]};
            addName(rec);
            lists.moon.push(rec);
        });
        var small = data.small || {};
        (small.named || []).forEach(function (s) {
            if (s.en === 'Pluto') return;
            var kind = s.kind === 'dwarf' || s.kind === 'comet' ? s.kind : 'asteroid';
            var rec = {en: s.en, ru: s.ru, ky: s.ky, kind: kind, radius: s.r || null, mass: null, a: s.a * AU,
                       period: 365.25636 * Math.pow(s.a, 1.5), solar: true,
                       orbit: {a: s.a, e: s.e, i: s.i, node: s.node, peri: s.peri, M: s.M,
                               epoch: s.epoch || small.epoch}};
            addName(rec);
            lists[kind].push(rec);
        });
        (data.near || []).forEach(function (s) {
            var rec = {en: s.en, ru: s.ru, ky: s.ky, kind: 'star', eq: [s.x, s.y, s.z], d: s.d, mag: s.mag,
                       absmag: s.absmag, ci: s.ci, temp: s.temp || tempFromColor(s.ci), spect: s.spect || null};
            addName(rec);
            lists.star.push(rec);
        });
        var named = (data.starsIdx || data['stars.idx'] || {}).names || {};
        var bin = data.stars;
        if (bin && bin.length) {
            Object.keys(named).forEach(function (i) {
                var n = named[i], at = +i * 8;
                if (at + 7 >= bin.length) return;
                var eq = [bin[at] * LY_PER_PC, bin[at + 1] * LY_PER_PC, bin[at + 2] * LY_PER_PC];
                var d = len3(eq), absmag = bin[at + 3], ci = bin[at + 4];
                var rec = {en: n.en, ru: n.ru, ky: n.ky, b: n.b, kind: 'star', eq: eq, d: d, absmag: absmag, ci: ci,
                           mag: d > 0 ? absmag + 5 * Math.log10(d / LY_PER_PC / 10) : absmag,
                           temp: tempFromColor(ci), spect: null};
                addName(rec);
            });
        }
        function deep(list, kind) {
            (list || []).forEach(function (o) {
                var rec = {en: o.en, ru: o.ru, ky: o.ky, kind: kind, gal: [o.x, o.y, o.z], d: o.d,
                           type: o.type || null, radius: o.r || null, velocity: o.v === undefined ? null : o.v,
                           mv: o.mv === undefined ? null : o.mv};
                if (rec.d === undefined || rec.d === null) rec.d = len3(sub(rec.gal, GAL_SUN));
                addName(rec);
                lists[kind].push(rec);
            });
        }
        deep(data.clusters, 'cluster');
        deep(data.nebulae, 'nebula');
        deep(data.localgroup, 'galaxy');
        if (!index[normalName('Milky Way')]) {
            addName({en: 'Milky Way', ru: 'Млечный Путь', ky: 'Саманчынын жолу', kind: 'galaxy', gal: [0, 0, 0],
                     d: 26000, type: 'SBbc', radius: 50000, velocity: null, mv: null});
        }
        (data.superclusters || []).forEach(function (o) {
            var kind = o.kind === 'void' || o.kind === 'wall' || o.kind === 'supercluster' ? o.kind : 'cluster';
            var gal = [o.x * 1e6, o.y * 1e6, o.z * 1e6];
            var rec = {en: o.en, ru: o.ru, ky: o.ky, kind: kind, gal: gal, d: len3(sub(gal, GAL_SUN)),
                       type: o.kind, radius: o.r * 1e6, velocity: null, mv: null};
            addName(rec);
            lists.web.push(rec);
            if (lists[kind] && kind !== 'cluster') lists[kind].push(rec);
        });
        Object.keys(ALIASES).forEach(function (alias) {
            var k = normalName(alias), target = index[normalName(ALIASES[alias])];
            if (target && !index[k]) index[k] = target;
        });
    }
    setCatalog({});

    // ---------------------------------------------------------------- positions

    /** Heliocentric ecliptic position (km) of a Solar System record at the time. */
    function solarPosition(rec, time) {
        if (rec.en === 'Sun') return [0, 0, 0];
        if (rec.en === 'Moon') {
            return add3(solarPosition(index.earth, time), rotate(EQJ_ECL, vecOf(Astronomy.GeoMoon(time), KM_PER_AU)));
        }
        if (rec.astro) return rotate(EQJ_ECL, vecOf(Astronomy.HelioVector(rec.astro, time), KM_PER_AU));
        if (rec.orbit) return kepler(rec.orbit, time);
        if (rec.planet) {
            var host = index[normalName(rec.planet)];
            var center = host ? solarPosition(host, time) : [0, 0, 0];
            if (rec.galilean) {
                var moons = Astronomy.JupiterMoons(time)[rec.galilean];
                return add3(center, rotate(EQJ_ECL, [moons.x * KM_PER_AU, moons.y * KM_PER_AU, moons.z * KM_PER_AU]));
            }
            var angle = 2 * Math.PI * (time.tt / rec.period + seed(rec.en));
            var inc = rec.i * Math.PI / 180;
            return add3(center, [rec.a * Math.cos(angle), rec.a * Math.sin(angle) * Math.cos(inc),
                                 rec.a * Math.sin(angle) * Math.sin(inc)]);
        }
        return [0, 0, 0];
    }

    function seed(text) {
        var h = 0;
        for (var i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) % 1000;
        return h / 1000;
    }

    function kepler(o, time) {
        var rad = Math.PI / 180, jd = time.tt + 2451545.0;
        var n = 0.9856076686 / Math.pow(o.a, 1.5);
        var M = ((o.M + n * (jd - o.epoch)) % 360) * rad, e = Math.min(o.e, 0.999), E = e < 0.8 ? M : Math.PI;
        for (var k = 0; k < 50; k++) {
            var dE = (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
            E -= dE;
            if (Math.abs(dE) < 1e-12) break;
        }
        var xv = o.a * (Math.cos(E) - e), yv = o.a * Math.sqrt(1 - e * e) * Math.sin(E);
        var w = o.peri * rad, N = o.node * rad, i = o.i * rad;
        var cw = Math.cos(w), sw = Math.sin(w), cN = Math.cos(N), sN = Math.sin(N), ci = Math.cos(i), si = Math.sin(i);
        var x1 = cw * xv - sw * yv, y1 = sw * xv + cw * yv;
        return [(cN * x1 - sN * ci * y1) * AU, (sN * x1 + cN * ci * y1) * AU, si * y1 * AU];
    }

    function solarVelocity(rec, time) {
        if (rec.en === 'Sun') return 0;
        if (rec.en === 'Moon') {
            var s = Astronomy.GeoMoonState(time);
            return len3([s.vx, s.vy, s.vz]) * KM_PER_AU / 86400;
        }
        if (rec.astro) {
            var h = Astronomy.HelioState(rec.astro, time);
            return len3([h.vx, h.vy, h.vz]) * KM_PER_AU / 86400;
        }
        if (rec.planet) return 2 * Math.PI * rec.a / (rec.period * 86400);
        if (rec.orbit) {
            var r = len3(kepler(rec.orbit, time)) / AU;
            return Math.sqrt(G * M_SUN * (2 / (r * AU) - 1 / (rec.orbit.a * AU)));
        }
        return 0;
    }

    /** Galactocentric position (ly) of anything: the Solar System counts as the Sun. */
    function galPosition(rec) {
        if (rec.gal) return rec.gal;
        if (rec.eq) return eqToGal(rec.eq);
        return GAL_SUN;
    }

    /** Direction and distance seen from Osh: {vec: EQJ unit vector, dist: km (Solar System) or ly}. */
    function topocentric(rec, time) {
        var v;
        if (rec.solar && (rec.astro || rec.en === 'Moon')) {
            var eq = Astronomy.Equator(rec.en, time, OSH, false, true);
            v = vecOf(eq.vec, KM_PER_AU);
            return {vec: unit(v), dist: len3(v), km: true};
        }
        if (rec.solar) {
            var here = add3(solarPosition(index.earth, time),
                            rotate(EQJ_ECL, vecOf(Astronomy.ObserverVector(time, OSH, false), KM_PER_AU)));
            v = rotate(ECL_EQJ, sub(solarPosition(rec, time), here));
            return {vec: unit(v), dist: len3(v), km: true};
        }
        v = rec.eq || galToEq(galPosition(rec));
        return {vec: unit(v), dist: len3(v), km: false};
    }

    // ---------------------------------------------------------------- the world of one run

    function World(spec) {
        spec = spec || {};
        this.spec = spec;
        this.time = parseDate(spec.date || DEFAULT_DATE, 0);
        this.start = this.time;
        this.own = {};
        this.ownOrder = [];
        this.drawn = [];
        this.highlights = {};
        this.look = spec.focus || null;
        this.zoomLevel = null;
        this.observerName = spec.observer || null;
        this.satellites = [];
        this.sims = [];
        this.simSteps = 0;
        this.flySteps = 0;
        this.objects = 0;
        this.events = [];
    }

    World.prototype.astro = function () {
        if (this.cachedMs !== this.time) {
            this.cachedMs = this.time;
            this.cachedTime = astroTime(this.time);
        }
        return this.cachedTime;
    };

    function find(world, name, line) {
        if (name instanceof kit.PyInstance && name.attrs.has('name')) name = name.attrs.get('name');
        if (typeof name !== 'string') fail('Название пишется в кавычках: body("Mars")', line, 'TypeError');
        if (Object.prototype.hasOwnProperty.call(world.own, name)) return world.own[name];
        var rec = index[normalName(name)];
        if (!rec) fail('Не знаю объект «' + name + '»', line, 'ValueError');
        return rec;
    }

    /** A body seen on the sky of Osh: not the Earth itself and not an own body. */
    function seen(world, name, what, line) {
        var rec = find(world, name, line);
        if (rec.en === 'Earth' || rec.own) fail(what + ': «' + rec.en + '» не видно на небе Оша', line, 'ValueError');
        return rec;
    }

    // ---------------------------------------------------------------- Python values

    function F(v) { return v === null || v === undefined || !isFinite(v) ? null : kit.float(v); }

    function num(v, name, line) {
        if (!kit.isNumber(v)) fail(name + ': нужно число', line, 'TypeError');
        var n = kit.toNum(v);
        if (!isFinite(n)) fail(name + ': нужно конечное число', line, 'ValueError');
        return n;
    }

    function text(v) { return kit.str(v); }

    /** Positional and named arguments by a list of [name, default]; a default of undefined is required. */
    function params(name, args, kwargs, list, line) {
        if (args.length > list.length) fail(name + ': слишком много значений в скобках', line, 'TypeError');
        var out = [];
        Object.keys(kwargs).forEach(function (k) {
            if (!list.some(function (p) { return p[0] === k; })) {
                fail(name + ': нет параметра «' + k + '»', line, 'TypeError');
            }
        });
        list.forEach(function (p, i) {
            var has = Object.prototype.hasOwnProperty.call(kwargs, p[0]);
            if (i < args.length && has) fail(name + ': «' + p[0] + '» задано дважды', line, 'TypeError');
            if (i < args.length) out.push(args[i]);
            else if (has) out.push(kwargs[p[0]]);
            else if (p[1] !== undefined) out.push(p[1]);
            else fail(name + ': не хватает значения «' + p[0] + '»', line, 'TypeError');
        });
        return out;
    }

    function color(v, line) {
        var s = typeof v === 'string' ? v.trim().toLowerCase() : null;
        if (s && /^#[0-9a-f]{6}$/.test(s)) return s;
        if (s && Object.prototype.hasOwnProperty.call(COLORS, s)) return COLORS[s];
        return fail('Не знаю цвет «' + text(v) + '». Есть: white, yellow, red, orange, green, blue, lightblue, ' +
                    'purple, pink, gray', line, 'ValueError');
    }

    function short(v) {
        if (v === 0) return '0';
        var a = Math.abs(v);
        if (a >= 1e6 || a < 0.01) return v.toExponential(3).replace(/\.?0+e/, 'e');
        return String(Math.round(v * 100) / 100);
    }

    /** The Python object of a record, as seen at the time of the world. */
    function bodyObject(world, rec, line) {
        if (++world.objects > MAX_OBJECTS) fail('Программа обрабатывает слишком много данных', line);
        var attrs = {name: rec.en, kind: rec.kind}, time = world.astro(), units = 'ly';
        if (rec.own) {
            attrs.mass = F(rec.mass);
            attrs.x = F(rec.x);
            attrs.y = F(rec.y);
            attrs.z = F(0);
            attrs.vx = F(rec.vx);
            attrs.vy = F(rec.vy);
            attrs.distance = F(Math.sqrt(rec.x * rec.x + rec.y * rec.y));
            units = 'km';
        } else if (rec.solar) {
            var p = solarPosition(rec, time), earth = solarPosition(index.earth, time);
            attrs.x = F(p[0]);
            attrs.y = F(p[1]);
            attrs.z = F(p[2]);
            attrs.distance = F(len3(sub(p, earth)));
            attrs.radius = F(rec.radius);
            attrs.mass = F(rec.mass);
            if (rec.kind !== 'sun') {
                attrs.period = F(rec.period);
                attrs.a = F(rec.a);
                attrs.speed = F(solarVelocity(rec, time));
            }
            if (rec.planet) attrs.planet = rec.planet;
            units = 'km';
        } else if (rec.kind === 'star') {
            attrs.x = F(rec.eq[0]);
            attrs.y = F(rec.eq[1]);
            attrs.z = F(rec.eq[2]);
            attrs.distance = F(rec.d);
            attrs.radius = null;
            attrs.mass = null;
            attrs.mag = F(rec.mag);
            attrs.absmag = F(rec.absmag);
            attrs.temp = rec.temp ? rec.temp : null;
            attrs.color = F(rec.ci);
            attrs.spect = rec.spect;
        } else {
            attrs.x = F(rec.gal[0]);
            attrs.y = F(rec.gal[1]);
            attrs.z = F(rec.gal[2]);
            attrs.distance = F(rec.d);
            attrs.radius = F(rec.radius);
            attrs.mass = null;
            attrs.type = rec.type;
            attrs.velocity = F(rec.velocity);
        }
        attrs.ru = rec.ru || rec.en;
        attrs.ky = rec.ky || rec.ru || rec.en;
        var distance = attrs.distance ? kit.toNum(attrs.distance) : 0;
        return kit.makeObject('Body', attrs, {
            distance_to: function (args, kwargs, line) {
                var other = find(world, params('distance_to', args, kwargs, [['other']], line)[0], line);
                return kit.float(distanceBetween(world, rec, other));
            }
        }, function () { return '<' + rec.en + ': ' + rec.kind + ', ' + short(distance) + ' ' + units + '>'; });
    }

    /** km between two bodies of the Solar System (or own bodies), ly otherwise. */
    function distanceBetween(world, a, b) {
        if (a.own && b.own) return Math.sqrt(Math.pow(a.x - b.x, 2) + Math.pow(a.y - b.y, 2));
        if (a.solar && b.solar) {
            var time = world.astro();
            return len3(sub(solarPosition(a, time), solarPosition(b, time)));
        }
        if (a.kind === 'star' && b.kind === 'star') return len3(sub(a.eq, b.eq));
        if (a.solar && b.kind === 'star') return b.d;
        if (b.solar && a.kind === 'star') return a.d;
        return len3(sub(galPosition(a), galPosition(b)));
    }

    // ---------------------------------------------------------------- the flight of a satellite

    var moonCache = [];

    /** Positions of the Moon each hour after t0 (km, geocentric EQJ), shared by the runs. */
    function moonSamples(t0, hours) {
        for (var i = 0; i < moonCache.length; i++) {
            if (moonCache[i].t0 === t0 && moonCache[i].list.length > hours) return moonCache[i].list;
        }
        var list = [], start = astroTime(t0);
        for (var h = 0; h <= hours; h++) list.push(vecOf(Astronomy.GeoMoon(start.AddDays(h / 24)), KM_PER_AU));
        moonCache.unshift({t0: t0, list: list});
        if (moonCache.length > 12) moonCache.pop();
        return list;
    }

    var GM_EARTH = G * M_EARTH;
    var GM_MOON = G * M_MOON;

    /**
     * A flight in the plane of the Moon's orbit. The satellite starts at the height (km) over the point opposite the
     * Moon, moved by `angle` degrees along the motion, with the speed (km/s) along the horizon, prograde.
     * Runge-Kutta 4 with a step that depends only on the state, so the same launch always gives the same flight.
     */
    function fly(t0, speed, angle, height, days, budget) {
        budget = budget || MAX_FLY_STEPS;
        var r0 = R_EARTH + height;
        var energy = speed * speed / 2 - GM_EARTH / r0;
        var a = energy < 0 ? -GM_EARTH / (2 * energy) : Infinity;
        var period = energy < 0 ? 2 * Math.PI * Math.sqrt(a * a * a / GM_EARTH) : null;
        var apogee = energy < 0 ? 2 * a - r0 : Infinity;
        if (days === null) days = apogee < 100000 ? Math.min(3 * period / 86400, 15) : 15;
        var total = days * 86400, hours = Math.ceil(days * 24) + 2;
        var moon = moonSamples(t0, hours);
        var e1 = scale3(unit(moon[0]), -1), n = unit(cross(moon[0], sub(moon[1], moon[0]))), e2 = cross(n, e1);
        var mx = [], my = [];
        for (var h = 0; h <= hours; h++) { mx.push(dot(moon[h], e1)); my.push(dot(moon[h], e2)); }
        var p = angle * Math.PI / 180, c = Math.cos(p), s = Math.sin(p);
        var st = [r0 * c, r0 * s, -speed * s, speed * c];
        var mxNow = 0, myNow = 0;
        function moonAt(t) {
            var hh = t / 3600, i = Math.min(Math.floor(hh), hours - 1), f = hh - i;
            mxNow = mx[i] + (mx[i + 1] - mx[i]) * f;
            myNow = my[i] + (my[i + 1] - my[i]) * f;
        }
        function deriv(S, t, out) {
            moonAt(t);
            var x = S[0], y = S[1], r2 = x * x + y * y, r = Math.sqrt(r2);
            var dx = x - mxNow, dy = y - myNow, d2 = dx * dx + dy * dy, d = Math.sqrt(d2);
            var R2 = mxNow * mxNow + myNow * myNow, R = Math.sqrt(R2);
            out[0] = S[2];
            out[1] = S[3];
            out[2] = -GM_EARTH * x / (r2 * r) - GM_MOON * dx / (d2 * d) - GM_MOON * mxNow / (R2 * R);
            out[3] = -GM_EARTH * y / (r2 * r) - GM_MOON * dy / (d2 * d) - GM_MOON * myNow / (R2 * R);
        }
        var k1 = [0, 0, 0, 0], k2 = [0, 0, 0, 0], k3 = [0, 0, 0, 0], k4 = [0, 0, 0, 0], tmp = [0, 0, 0, 0];
        var t = 0, steps = 0, swept = 0, lastAngle = Math.atan2(st[1], st[0]);
        var result = {crashed: false, escaped: false, returned: false, landed: false, closest: Infinity,
                      minR: Infinity, maxR: 0};
        var far = false, path = [], times = [], moonPath = [];
        function keep() {
            path.push([st[0], st[1]]);
            times.push(t);
            moonPath.push([mxNow, myNow]);
        }
        moonAt(0);
        keep();
        while (t < total) {
            moonAt(t);
            var r = Math.sqrt(st[0] * st[0] + st[1] * st[1]);
            var d = Math.sqrt(Math.pow(st[0] - mxNow, 2) + Math.pow(st[1] - myNow, 2));
            if (d < result.closest) result.closest = d;
            if (r < result.minR) result.minR = r;
            if (r > result.maxR) result.maxR = r;
            if (r < R_EARTH) { result.crashed = true; break; }
            if (d < R_MOON) { result.crashed = true; result.landed = true; break; }
            if (r > 250000) far = true;
            if (far && r < 50000) { result.returned = true; break; }
            if (r > 1500000) { result.escaped = true; break; }
            var dt = 0.005 * Math.min(Math.pow(r, 1.5) / Math.sqrt(GM_EARTH), Math.pow(d, 1.5) / Math.sqrt(GM_MOON));
            dt = Math.min(dt, 3600, total - t);
            var j;
            deriv(st, t, k1);
            for (j = 0; j < 4; j++) tmp[j] = st[j] + k1[j] * dt / 2;
            deriv(tmp, t + dt / 2, k2);
            for (j = 0; j < 4; j++) tmp[j] = st[j] + k2[j] * dt / 2;
            deriv(tmp, t + dt / 2, k3);
            for (j = 0; j < 4; j++) tmp[j] = st[j] + k3[j] * dt;
            deriv(tmp, t + dt, k4);
            for (j = 0; j < 4; j++) st[j] += dt / 6 * (k1[j] + 2 * k2[j] + 2 * k3[j] + k4[j]);
            t += dt;
            var now = Math.atan2(st[1], st[0]), turn = now - lastAngle;
            if (turn > Math.PI) turn -= 2 * Math.PI;
            if (turn < -Math.PI) turn += 2 * Math.PI;
            swept += turn;
            lastAngle = now;
            if (++steps % 4 === 0) keep();
            if (steps >= budget) { result.cut = true; break; }
        }
        moonAt(t);
        keep();
        // Fewer points for the page: at most 1500, the first and the last kept.
        var every = Math.ceil(path.length / 1500), points = [], at = [], moonAtPoints = [];
        for (var i = 0; i < path.length; i++) {
            if (i % every && i !== path.length - 1) continue;
            points.push(add3(scale3(e1, path[i][0]), scale3(e2, path[i][1])).map(Math.round));
            moonAtPoints.push(add3(scale3(e1, moonPath[i][0]), scale3(e2, moonPath[i][1])).map(Math.round));
            at.push(Math.round(times[i]));
        }
        return {
            speed: speed, angle: angle, height: height, days: t / 86400, period: period ? period / 60 : null,
            orbits: Math.floor(Math.abs(swept) / (2 * Math.PI) + 1e-9), crashed: result.crashed,
            landed: result.landed, escaped: result.escaped, returned: result.returned,
            min_height: result.minR - R_EARTH, max_height: result.maxR - R_EARTH, closest_moon: result.closest,
            path: points, times: at, moon: moonAtPoints, steps: steps, cut: !!result.cut
        };
    }

    // ---------------------------------------------------------------- own bodies (2D, N bodies)

    function nbody(world, days, line) {
        var list = world.ownOrder.map(function (name) { return world.own[name]; });
        var n = list.length, total = days * 86400, t = 0, steps = 0;
        var paths = list.map(function (b) { return [[b.x, b.y]]; });
        if (!n || total <= 0) return paths;
        var S = [];
        list.forEach(function (b) { S.push(b.x, b.y, b.vx, b.vy); });
        var mass = list.map(function (b) { return b.mass; });
        function deriv(state, out) {
            var i, j;
            for (i = 0; i < n; i++) {
                out[4 * i] = state[4 * i + 2];
                out[4 * i + 1] = state[4 * i + 3];
                out[4 * i + 2] = 0;
                out[4 * i + 3] = 0;
            }
            for (i = 0; i < n; i++) {
                for (j = i + 1; j < n; j++) {
                    var dx = state[4 * j] - state[4 * i], dy = state[4 * j + 1] - state[4 * i + 1];
                    var d2 = Math.max(dx * dx + dy * dy, 1), f = G / (d2 * Math.sqrt(d2));
                    out[4 * i + 2] += f * mass[j] * dx;
                    out[4 * i + 3] += f * mass[j] * dy;
                    out[4 * j + 2] -= f * mass[i] * dx;
                    out[4 * j + 3] -= f * mass[i] * dy;
                }
            }
        }
        function timeStep(state) {
            var best = Infinity;
            for (var i = 0; i < n; i++) {
                for (var j = i + 1; j < n; j++) {
                    var dx = state[4 * j] - state[4 * i], dy = state[4 * j + 1] - state[4 * i + 1];
                    var d = Math.max(Math.sqrt(dx * dx + dy * dy), 1), gm = G * (mass[i] + mass[j]);
                    if (gm > 0) best = Math.min(best, 0.005 * Math.pow(d, 1.5) / Math.sqrt(gm));
                    var dvx = state[4 * j + 2] - state[4 * i + 2], dvy = state[4 * j + 3] - state[4 * i + 3];
                    var v = Math.sqrt(dvx * dvx + dvy * dvy);
                    if (v > 0) best = Math.min(best, 0.01 * d / v);
                }
            }
            return best;
        }
        var size = S.length, k1 = new Array(size), k2 = new Array(size), k3 = new Array(size), k4 = new Array(size),
            tmp = new Array(size), every = 1, j;
        while (t < total) {
            var dt = Math.min(timeStep(S), total - t, total / 200);
            deriv(S, k1);
            for (j = 0; j < size; j++) tmp[j] = S[j] + k1[j] * dt / 2;
            deriv(tmp, k2);
            for (j = 0; j < size; j++) tmp[j] = S[j] + k2[j] * dt / 2;
            deriv(tmp, k3);
            for (j = 0; j < size; j++) tmp[j] = S[j] + k3[j] * dt;
            deriv(tmp, k4);
            for (j = 0; j < size; j++) S[j] += dt / 6 * (k1[j] + 2 * k2[j] + 2 * k3[j] + k4[j]);
            t += dt;
            world.simSteps += Math.max(1, n * (n - 1) / 2);
            if (world.simSteps > MAX_SIM_STEPS) fail('Модель не успевает считать: тела слишком сблизились', line);
            if (++steps % every === 0) {
                for (var b = 0; b < n; b++) paths[b].push([S[4 * b], S[4 * b + 1]]);
                if (paths[0].length > 1000) {
                    paths = paths.map(function (p) { return p.filter(function (x, i) { return i % 2 === 0; }); });
                    every *= 2;
                }
            }
        }
        list.forEach(function (b, i) {
            b.x = S[4 * i];
            b.y = S[4 * i + 1];
            b.vx = S[4 * i + 2];
            b.vy = S[4 * i + 3];
            paths[i].push([b.x, b.y]);
        });
        return paths;
    }

    // ---------------------------------------------------------------- commands

    function nameOf(world, value, line) { return find(world, value, line).en; }

    function commands(world, emit) {
        function push(event, line) {
            event.line = line;
            emit(event);
        }

        function now(args, kwargs, name, line) {
            params(name, args, kwargs, [], line);
            return world.astro();
        }

        function draw(kind, points, colour, extra, line) {
            if (world.drawn.length >= MAX_DRAWN) fail('Слишком много рисунков. Похоже на бесконечный цикл', line);
            var item = {kind: kind, points: points, color: colour};
            world.drawn.push(item);
            var event = {type: kind, color: colour};
            Object.keys(extra).forEach(function (k) { event[k] = extra[k]; });
            push(event, line);
        }

        function coords(value, line) {
            var items = kit.toList(value, line);
            if (items.length < 2 || items.length > 3) fail('path: каждая точка - это (x, y) или (x, y, z)', line);
            return [num(items[0], 'path', line), num(items[1], 'path', line),
                    items.length > 2 ? num(items[2], 'path', line) : 0];
        }

        var table = {
            body: function (args, kwargs, line) {
                var name = params('body', args, kwargs, [['name']], line)[0];
                return bodyObject(world, find(world, name, line), line);
            },
            bodies: function (args, kwargs, line) {
                var kind = text(params('bodies', args, kwargs, [['kind']], line)[0]).toLowerCase();
                if (!Object.prototype.hasOwnProperty.call(lists, kind)) {
                    fail('bodies: есть planet, dwarf, moon, asteroid, comet, star, cluster, nebula, galaxy', line,
                         'ValueError');
                }
                return lists[kind].map(function (rec) { return bodyObject(world, rec, line); });
            },
            date: function (args, kwargs, line) {
                params('date', args, kwargs, [], line);
                return dateText(world.time);
            },
            set_date: function (args, kwargs, line) {
                world.time = parseDate(params('set_date', args, kwargs, [['text']], line)[0], line);
                push({type: 'date', t: world.time}, line);
            },
            wait: function (args, kwargs, line) {
                var days = num(params('wait', args, kwargs, [['days', 1]], line)[0], 'wait', line);
                if (Math.abs(days) > 36525) fail('wait: не больше 100 лет за раз', line, 'ValueError');
                var from = world.time;
                world.time = from + days * DAY_MS;
                parseDate(dateText(world.time), line);
                push({type: 'wait', from: from, to: world.time}, line);
            },
            phase: function (args, kwargs, line) {
                return kit.float(Astronomy.Illumination('Moon', now(args, kwargs, 'phase', line)).phase_fraction);
            },
            phase_angle: function (args, kwargs, line) {
                return kit.float(Astronomy.MoonPhase(now(args, kwargs, 'phase_angle', line)));
            },
            angle: function (args, kwargs, line) {
                var p = params('angle', args, kwargs, [['a'], ['b']], line), time = world.astro();
                var a = topocentric(seen(world, p[0], 'angle', line), time);
                var b = topocentric(seen(world, p[1], 'angle', line), time);
                var c = Math.max(-1, Math.min(1, dot(a.vec, b.vec)));
                return kit.float(Math.acos(c) * 180 / Math.PI);
            },
            altitude: function (args, kwargs, line) {
                var rec = seen(world, params('altitude', args, kwargs, [['name']], line)[0], 'altitude', line);
                var time = world.astro(), eq;
                if (rec.solar && (rec.astro || rec.en === 'Moon')) {
                    eq = Astronomy.Equator(rec.en, time, OSH, true, true);
                } else {
                    var v = rotate(Astronomy.Rotation_EQJ_EQD(time), topocentric(rec, time).vec);
                    eq = Astronomy.EquatorFromVector(new Astronomy.Vector(v[0], v[1], v[2], time));
                }
                return kit.float(Astronomy.Horizon(time, OSH, eq.ra, eq.dec, 'normal').altitude);
            },
            size: function (args, kwargs, line) {
                var rec = seen(world, params('size', args, kwargs, [['name']], line)[0], 'size', line);
                var view = topocentric(rec, world.astro()), radius = rec.radius || 0;
                if (rec.kind === 'star') radius = 0;
                return kit.float(2 * Math.atan(radius / view.dist) * 180 / Math.PI);
            },
            launch: function (args, kwargs, line) {
                var p = params('launch', args, kwargs, [['speed'], ['angle', 0], ['height', 400], ['days', null]],
                               line);
                var speed = num(p[0], 'launch', line), angle = num(p[1], 'launch', line);
                var height = num(p[2], 'launch', line), days = p[3] === null ? null : num(p[3], 'launch', line);
                if (speed < 0 || speed > 30) fail('launch: скорость от 0 до 30 км/с', line, 'ValueError');
                if (height < 100 || height > 400000) fail('launch: высота от 100 до 400000 км', line, 'ValueError');
                if (days !== null && (days <= 0 || days > 60)) fail('launch: days от 0 до 60', line, 'ValueError');
                if (world.satellites.length >= MAX_LAUNCHES) {
                    fail('Слишком много запусков. Похоже на бесконечный цикл', line);
                }
                var flight = fly(world.time, speed, angle, height, days, MAX_FLY_STEPS - world.flySteps);
                world.flySteps += flight.steps;
                if (flight.cut) fail('Полёты считаются слишком долго: уменьши days или число запусков', line);
                var result = {orbits: flight.orbits, crashed: flight.crashed, landed: flight.landed,
                              escaped: flight.escaped, returned: flight.returned, period: flight.period,
                              min_height: flight.min_height, max_height: flight.max_height,
                              closest_moon: flight.closest_moon, days: flight.days, speed: speed, angle: angle,
                              height: height};
                world.satellites.push(result);
                push({type: 'launch', t: world.time, path: flight.path, times: flight.times, moon: flight.moon,
                      result: result}, line);
                var attrs = {};
                Object.keys(result).forEach(function (k) {
                    var v = result[k];
                    attrs[k] = typeof v === 'boolean' || k === 'orbits' ? v : F(v);
                });
                return kit.makeObject('Satellite', attrs, null, function () {
                    var state = result.crashed ? 'crashed' : result.escaped ? 'escaped' : result.returned ? 'returned'
                        : result.orbits + ' orbits';
                    return '<satellite: ' + state + ', ' + short(result.min_height) + '..' +
                        short(result.max_height) + ' km>';
                });
            },
            add_body: function (args, kwargs, line) {
                var p = params('add_body', args, kwargs, [['name'], ['mass'], ['x'], ['y'], ['vx', 0], ['vy', 0]],
                               line);
                var name = p[0];
                if (typeof name !== 'string' || !name) fail('add_body: имя пишется в кавычках', line, 'TypeError');
                if (!Object.prototype.hasOwnProperty.call(world.own, name)) {
                    if (world.ownOrder.length >= 50) fail('add_body: не больше 50 своих тел', line);
                    world.ownOrder.push(name);
                }
                var mass = num(p[1], 'add_body', line);
                if (mass < 0) fail('add_body: масса не бывает меньше нуля', line, 'ValueError');
                world.own[name] = {own: true, en: name, kind: 'own', mass: mass, x: num(p[2], 'add_body', line),
                                   y: num(p[3], 'add_body', line), vx: num(p[4], 'add_body', line),
                                   vy: num(p[5], 'add_body', line)};
            },
            simulate: function (args, kwargs, line) {
                var days = num(params('simulate', args, kwargs, [['days']], line)[0], 'simulate', line);
                if (days < 0) fail('simulate: время не может быть меньше нуля', line, 'ValueError');
                var paths = nbody(world, days, line);
                var bodies = world.ownOrder.map(function (name, i) {
                    var b = world.own[name];
                    return {name: name, mass: b.mass, path: paths[i]};
                });
                world.sims.push(world.ownOrder.map(function (name) {
                    var b = world.own[name];
                    return {name: name, x: b.x, y: b.y, vx: b.vx, vy: b.vy};
                }));
                push({type: 'sim', days: days, bodies: bodies}, line);
            },
            point: function (args, kwargs, line) {
                var p = params('point', args, kwargs, [['x'], ['y'], ['z', 0], ['color', 'white'], ['size', 1]],
                               line);
                var at = [num(p[0], 'point', line), num(p[1], 'point', line), num(p[2], 'point', line)];
                var size = Math.min(Math.max(num(p[4], 'point', line), 0.2), 10), colour = color(p[3], line);
                draw('point', [at], colour, {x: at[0], y: at[1], z: at[2], size: size}, line);
            },
            line: function (args, kwargs, line) {
                var named = Object.keys(kwargs).filter(function (k) { return k !== 'color'; });
                if (named.length) fail('line: нет параметра «' + named[0] + '»', line, 'TypeError');
                if (args.length !== 4 && args.length !== 6) {
                    fail('line: нужно line(x1, y1, x2, y2) или line(x1, y1, z1, x2, y2, z2)', line, 'TypeError');
                }
                var v = args.map(function (x) { return num(x, 'line', line); });
                var a = args.length === 4 ? [v[0], v[1], 0] : [v[0], v[1], v[2]];
                var b = args.length === 4 ? [v[2], v[3], 0] : [v[3], v[4], v[5]];
                var colour = color(kwargs.color === undefined ? 'white' : kwargs.color, line);
                draw('line', [a, b], colour, {a: a, b: b}, line);
            },
            path: function (args, kwargs, line) {
                var p = params('path', args, kwargs, [['points'], ['color', 'white']], line);
                var points = kit.toList(p[0], line).map(function (item) { return coords(item, line); });
                if (points.length > 20000) fail('path: не больше 20000 точек', line);
                draw('path', points, color(p[1], line), {points: points}, line);
            },
            label: function (args, kwargs, line) {
                if (Object.keys(kwargs).length) fail('label: пиши значения без имён', line, 'TypeError');
                if (args.length !== 3 && args.length !== 4) {
                    fail('label: нужно label(x, y, "текст") или label(x, y, z, "текст")', line, 'TypeError');
                }
                var z = args.length === 4 ? num(args[2], 'label', line) : 0;
                var at = [num(args[0], 'label', line), num(args[1], 'label', line), z];
                var words = text(args[args.length - 1]).slice(0, 80);
                draw('label', [at], '#ffffff', {x: at[0], y: at[1], z: at[2], text: words}, line);
                world.drawn[world.drawn.length - 1].text = words;
            },
            clear: function (args, kwargs, line) {
                params('clear', args, kwargs, [], line);
                world.drawn = [];
                push({type: 'clear'}, line);
            },
            look_at: function (args, kwargs, line) {
                world.look = nameOf(world, params('look_at', args, kwargs, [['name']], line)[0], line);
                push({type: 'look', name: world.look}, line);
            },
            zoom: function (args, kwargs, line) {
                var level = num(params('zoom', args, kwargs, [['level']], line)[0], 'zoom', line);
                if (level < 1 || level > 6) fail('zoom: уровень от 1 до 6', line, 'ValueError');
                world.zoomLevel = level;
                push({type: 'zoom', level: level}, line);
            },
            highlight: function (args, kwargs, line) {
                var p = params('highlight', args, kwargs, [['name'], ['color', 'yellow']], line);
                var name = nameOf(world, p[0], line), colour = color(p[1], line);
                if (!Object.prototype.hasOwnProperty.call(world.highlights, name) &&
                        Object.keys(world.highlights).length >= 5000) {
                    fail('highlight: слишком много объектов', line);
                }
                world.highlights[name] = colour;
                push({type: 'highlight', name: name, color: colour}, line);
            },
            observer: function (args, kwargs, line) {
                var rec = find(world, params('observer', args, kwargs, [['name']], line)[0], line);
                if (rec.kind !== 'star' && rec.kind !== 'sun' && rec.en !== 'Earth') {
                    fail('observer: смотреть можно с Земли, Солнца или звезды', line, 'ValueError');
                }
                world.observerName = rec.en;
                push({type: 'observer', name: rec.en}, line);
            },
            next_eclipse: function (args, kwargs, line) {
                var p = params('next_eclipse', args, kwargs, [['date', null]], line);
                var from = p[0] === null ? world.time : parseDate(p[0], line);
                var eclipse = Astronomy.SearchLocalSolarEclipse(astroTime(from), OSH);
                return dateText(eclipse.peak.time.date.getTime());
            }
        };
        return table;
    }

    // ---------------------------------------------------------------- runs

    function constants() {
        var out = {};
        Object.keys(CONSTANTS).forEach(function (k) {
            var v = CONSTANTS[k];
            out[k] = Number.isInteger(v) && k !== 'YEAR' ? v : kit.float(v);
        });
        return out;
    }

    /** A fresh run: {world, interpreter, events: generator}. options: input, random, maxSteps. */
    function start(tree, spec, options) {
        spec = spec || {};
        options = options || {};
        var world = new World(spec);
        var interpreter;
        var input = options.input !== undefined ? options.input : spec.input;
        interpreter = new interp.Interpreter({
            rawCommands: commands(world, function (event) { interpreter.emit(event); }),
            globals: spec.vars || {}, random: options.random, input: input,
            maxSteps: options.maxSteps || spec.steps
        });
        var values = constants();
        Object.keys(values).forEach(function (k) {
            if (!interpreter.globals.has(k)) interpreter.globals.set(k, values[k]);
        });
        if (spec.focus) world.events.push({type: 'look', name: spec.focus, line: 0});
        if (spec.observer) world.events.push({type: 'observer', name: spec.observer, line: 0});
        return {world: world, interpreter: interpreter, events: interpreter.run(tree)};
    }

    var DROPPABLE = {wait: 1, date: 1, point: 1};

    /** Keeps at most MAX_EVENTS: first neighbouring waits are joined, then the oldest of wait/date/point go. */
    function thin(events, limit) {
        var guard = 0;
        while (events.length > limit && guard++ < 30) {
            var out = [], joined = false;
            for (var i = 0; i < events.length; i++) {
                var e = events[i], next = events[i + 1];
                if (e.type === 'wait' && next && next.type === 'wait') {
                    out.push({type: 'wait', from: e.from, to: next.to, line: next.line});
                    i++;
                    joined = true;
                } else out.push(e);
            }
            events = out;
            if (!joined) break;
        }
        if (events.length > limit) {
            var extra = events.length - limit;
            events = events.filter(function (e) {
                if (extra > 0 && DROPPABLE[e.type]) { extra--; return false; }
                return true;
            });
        }
        if (events.length > limit) events = events.slice(events.length - limit);
        return events;
    }

    /**
     * Runs a program to the end without showing it: {world, output, error, events}.
     * options: maxSteps, random, input (lines for input()).
     */
    function simulate(source, spec, options) {
        spec = spec || {};
        options = options || {};
        var tree;
        try {
            tree = typeof source === 'string' ? interp.parse(source) : source;
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            return {world: new World(spec), output: '', error: error, events: []};
        }
        var run = start(tree, spec, {random: options.random, maxSteps: options.maxSteps,
                                     input: options.input !== undefined ? options.input : spec.input || []});
        var failure = null, events = run.world.events, next;
        try {
            while (!(next = run.events.next()).done) {
                var event = next.value;
                // The interpreter tells each line it runs; a drawn line has its ends a and b.
                if (event.type === 'tick' || (event.type === 'line' && !event.a)) continue;
                if (event.line === undefined) event.line = run.interpreter.line;
                events.push(event);
                if (events.length > 50 * MAX_EVENTS) events = run.world.events = thin(events, MAX_EVENTS);
            }
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            failure = error;
        }
        run.world.events = thin(run.world.events, MAX_EVENTS);
        return {world: run.world, output: run.interpreter.output, error: failure, events: run.world.events};
    }

    // ---------------------------------------------------------------- checks

    var DATE_RE = /\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?/g;
    var NUMBER_RE = /[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g;

    function lines(output) {
        var list = output.split('\n').map(function (l) { return l.replace(/\s+$/, ''); });
        while (list.length && !list[list.length - 1]) list.pop();
        return list.join('\n');
    }

    function numbers(output) {
        var clean = output.replace(DATE_RE, ' ').replace(/(\d),(?=\d{3}\b)/g, '$1');
        return (clean.match(NUMBER_RE) || []).map(Number);
    }

    function dates(output) {
        return (output.match(DATE_RE) || []).map(function (d) { return parseDate(d, 0); });
    }

    function near(a, b, tol) {
        return Math.abs(a - b) <= tol * Math.max(Math.abs(a), Math.abs(b)) || Math.abs(a - b) < 1e-9;
    }

    function sameNumbers(got, want, tol) {
        if (got.length !== want.length) return false;
        for (var i = 0; i < got.length; i++) {
            if (!near(got[i], want[i], tol)) return false;
        }
        return true;
    }

    /** Points of drawings: every point, every corner of a path, a few points along each line. */
    function marks(drawn) {
        var out = [];
        drawn.forEach(function (item) {
            if (item.kind === 'label') return;
            var pts = item.points;
            if (item.kind === 'line') {
                for (var k = 0; k <= 4; k++) {
                    out.push({p: add3(pts[0], scale3(sub(pts[1], pts[0]), k / 4)), c: item.color});
                }
            } else pts.forEach(function (p) { out.push({p: p, c: item.color}); });
        });
        return out;
    }

    function extent(list) {
        var big = 0;
        list.forEach(function (m) { big = Math.max(big, Math.abs(m.p[0]), Math.abs(m.p[1]), Math.abs(m.p[2])); });
        return big || 1;
    }

    /** Every mark of a has a mark of b of the same colour nearer than tol. */
    function covered(a, b, tol) {
        var cells = {}, size = tol;
        b.forEach(function (m) {
            var k = Math.floor(m.p[0] / size) + ',' + Math.floor(m.p[1] / size) + ',' + Math.floor(m.p[2] / size);
            (cells[k] = cells[k] || []).push(m);
        });
        return a.every(function (m) {
            var cx = Math.floor(m.p[0] / size), cy = Math.floor(m.p[1] / size), cz = Math.floor(m.p[2] / size);
            for (var dx = -1; dx <= 1; dx++) {
                for (var dy = -1; dy <= 1; dy++) {
                    for (var dz = -1; dz <= 1; dz++) {
                        var list = cells[(cx + dx) + ',' + (cy + dy) + ',' + (cz + dz)] || [];
                        for (var i = 0; i < list.length; i++) {
                            if (list[i].c === m.c && len3(sub(list[i].p, m.p)) <= tol) return true;
                        }
                    }
                }
            }
            return false;
        });
    }

    function sameDrawing(got, want, tol) {
        var a = marks(got.world.drawn), b = marks(want.world.drawn);
        if (!b.length) return !a.length;
        if (!a.length) return false;
        var limit = Math.max(tol, 0.01) * extent(b);
        return covered(a, b, limit) && covered(b, a, limit);
    }

    /** A drawing with random parts: the same number of points and the same picture in coarse cells. */
    function sameShape(got, want) {
        var a = marks(got.world.drawn), b = marks(want.world.drawn);
        if (!b.length) return !a.length;
        if (Math.abs(a.length - b.length) > 0.05 * b.length + 2) return false;
        var big = extent(b), cells = 8;
        function histogram(list) {
            var h = {};
            list.forEach(function (m) {
                var x = Math.min(cells - 1, Math.max(0, Math.floor((m.p[0] / big + 1) / 2 * cells)));
                var y = Math.min(cells - 1, Math.max(0, Math.floor((m.p[1] / big + 1) / 2 * cells)));
                var k = x + ',' + y + ',' + m.c;
                h[k] = (h[k] || 0) + 1 / list.length;
            });
            return h;
        }
        var ha = histogram(a), hb = histogram(b), keys = {}, diff = 0;
        Object.keys(ha).concat(Object.keys(hb)).forEach(function (k) { keys[k] = true; });
        Object.keys(keys).forEach(function (k) { diff += Math.abs((ha[k] || 0) - (hb[k] || 0)); });
        return diff < 0.35;
    }

    function sameOrbits(got, want, tol) {
        var t = Math.max(tol, 0.02);
        var ws = want.world.satellites, gs = got.world.satellites;
        if (ws.length) {
            if (!gs.length) return false;
            var w = ws[ws.length - 1], g = gs[gs.length - 1];
            var flags = ['crashed', 'escaped', 'returned', 'landed'];
            if (flags.some(function (k) { return g[k] !== w[k]; })) return false;
            if (w.returned) {
                if ((g.closest_moon < MOON_NEAR) !== (w.closest_moon < MOON_NEAR)) return false;
            } else if (!w.crashed && !w.escaped) {
                if (!near(g.min_height + R_EARTH, w.min_height + R_EARTH, t) ||
                        !near(g.max_height + R_EARTH, w.max_height + R_EARTH, t)) return false;
                if ((g.period === null) !== (w.period === null)) return false;
                if (w.period !== null && !near(g.period, w.period, t)) return false;
            }
        }
        var wsim = want.world.sims, gsim = got.world.sims;
        if (wsim.length) {
            if (!gsim.length) return false;
            var a = gsim[gsim.length - 1], b = wsim[wsim.length - 1], big = 0;
            b.forEach(function (x) { big = Math.max(big, Math.abs(x.x), Math.abs(x.y)); });
            if (a.length !== b.length) return false;
            for (var i = 0; i < b.length; i++) {
                var other = a.filter(function (x) { return x.name === b[i].name; })[0];
                if (!other || Math.sqrt(Math.pow(other.x - b[i].x, 2) + Math.pow(other.y - b[i].y, 2)) > t * big) {
                    return false;
                }
            }
        }
        return true;
    }

    function sortedText(map) {
        return Object.keys(map).sort().map(function (k) { return k + '=' + map[k]; }).join(';');
    }

    var CHECKS = {
        numbers: function (got, want, mission) {
            var tol = mission.tol === undefined ? 0.01 : mission.tol;
            return sameNumbers(numbers(got.output), numbers(want.output), tol);
        },
        output: function (got, want) { return lines(got.output) === lines(want.output); },
        date: function (got, want, mission) {
            var tol = (mission.date_tol || 1) * DAY_MS, a = dates(got.output), b = dates(want.output);
            if (!b.length) { a = [got.world.time]; b = [want.world.time]; }
            if (a.length !== b.length) return false;
            return b.every(function (t, i) { return Math.abs(a[i] - t) <= tol; });
        },
        orbit: function (got, want, mission) { return sameOrbits(got, want, mission.tol || 0.01); },
        drawing: function (got, want, mission) { return sameDrawing(got, want, mission.tol || 0.01); },
        shape: function (got, want) { return sameShape(got, want); },
        camera: function (got, want) {
            var a = got.world, b = want.world;
            return (!b.look || a.look === b.look) && (b.zoomLevel === null || a.zoomLevel === b.zoomLevel) &&
                (!b.observerName || a.observerName === b.observerName);
        },
        highlight: function (got, want) {
            return sortedText(got.world.highlights) === sortedText(want.world.highlights);
        }
    };

    function variants(mission) {
        var base = mission.scene || {};
        return (mission.variants || [{}]).map(function (extra) {
            var spec = {};
            [base, extra].forEach(function (part) {
                Object.keys(part).forEach(function (name) { spec[name] = part[name]; });
            });
            return spec;
        });
    }

    function stars(size, par) {
        if (size <= par) return 3;
        return size <= par + Math.max(2, Math.ceil(par / 2)) ? 2 : 1;
    }

    /** The same random numbers in both runs of a check. */
    function seeded(value) {
        var s = value >>> 0;
        return function () {
            s = (s + 0x6D2B79F5) >>> 0;
            var t = s;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }

    var solved = {};
    var solvedKeys = [];

    function reference(mission, solution, spec, i) {
        var key = mission.id + '|' + i + '|' + solution + '|' + JSON.stringify(spec);
        if (Object.prototype.hasOwnProperty.call(solved, key)) return solved[key];
        var result = simulate(solution, spec, {maxSteps: mission.steps || 20000, random: seeded(1000 + i)});
        solved[key] = result;
        solvedKeys.push(key);
        if (solvedKeys.length > 60) delete solved[solvedKeys.shift()];
        return result;
    }

    /**
     * Runs the code on every variant of the mission and compares it with the reference solution.
     * Returns {ok, stars, size, par} or {ok: false, why, variant, error, missing}; why is 'error', 'require',
     * 'forbid' or a check name. catalog (optional) is given to setCatalog first.
     */
    function check(mission, code, solution, data) {
        if (data) setCatalog(data);
        var tree, info;
        try {
            tree = interp.parse(code);
            info = interp.analyze(tree);
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            return {ok: false, why: 'error', variant: 0, error: error};
        }
        var banned = (mission.forbid || []).filter(function (name) { return info.calls[name]; });
        if (banned.length) return {ok: false, why: 'forbid', variant: 0, missing: banned};
        var specs = variants(mission);
        for (var i = 0; i < specs.length; i++) {
            var got = simulate(tree, specs[i], {maxSteps: mission.steps || 20000, random: seeded(1000 + i)});
            if (got.error) return {ok: false, why: 'error', variant: i, error: got.error};
            var want = reference(mission, solution, specs[i], i);
            if (want.error) throw new Error('the solution of ' + mission.id + ' fails: ' + want.error.message);
            for (var k = 0; k < mission.check.length; k++) {
                var name = mission.check[k];
                if (!CHECKS[name](got, want, mission)) return {ok: false, why: name, variant: i};
            }
        }
        var missing = (mission.require || []).filter(function (name) { return !info.uses[name]; });
        if (missing.length) return {ok: false, why: 'require', variant: 0, missing: missing};
        var par = mission.par || interp.analyze(interp.parse(solution)).size;
        return {ok: true, stars: stars(info.size, par), size: info.size, par: par};
    }

    var api = {
        World: World, start: start, simulate: simulate, check: check, setCatalog: setCatalog, variants: variants,
        stars: stars, CHECKS: CHECKS, COLORS: COLORS, CONSTANTS: CONSTANTS, dateText: dateText,
        parseDate: parseDate, fly: fly, numbers: numbers, MOON_NEAR: MOON_NEAR, galToEq: galToEq, eqToGal: eqToGal,
        GAL_SUN: GAL_SUN, OSH: {lat: 40.53, lon: 72.80, height: 1000}, Astronomy: Astronomy,
        FRAMES: {1: 'km, geocentric ecliptic J2000', 2: 'km, heliocentric ecliptic J2000',
                 3: 'ly, heliocentric equatorial J2000', 4: 'ly, galactocentric', 5: 'ly, galactocentric',
                 6: 'Mly, galactocentric'}
    };
    if (node) module.exports = api;
    else {
        root.Cosmos = root.Cosmos || {};
        root.Cosmos.world = api;
    }
})(this);
