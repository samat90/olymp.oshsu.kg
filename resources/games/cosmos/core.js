/* «Код Вселенной»: the logic of the model that needs no WebGL — scales and levels, units, dates, the queue of
 * saves, labels, quality, colours of stars. The page (app.js, engine.js) and the node tests use this file.
 */
(function (root) {
    'use strict';

    var LY = 9.4607304725808e15;
    var AU = 1.495978707e11;
    // Metres in one unit of each level's coordinates (index = level number).
    var UNIT = [1, 1e6, AU, LY, 1e3 * LY, 1e6 * LY, 1e6 * LY];
    // Visibility of each level against log10 of the camera distance in metres: 0 below a, 1 from b to c, 0 above d.
    var BANDS = [null,
        [-Infinity, -Infinity, 8.9, 9.9],
        [-Infinity, -Infinity, 14.4, 15.4],
        [-Infinity, -Infinity, 18.4, 19.3],
        [18.0, 19.0, 21.6, 22.6],
        [20.6, 21.5, 23.6, 24.4],
        [22.9, 23.7, Infinity, Infinity]];
    // Upper limits (log10 m) of the level the camera "is in": breadcrumbs, labels, search order.
    var ACTIVE = [null, 9.4, 14.9, 18.8, 22.0, 24.0, Infinity];
    var MIN_LOG = 5.8;
    var MAX_LOG = 27.0;
    // A typical camera distance for zoom(level) and the level buttons.
    var HOME_LOG = [null, 7.9, 12.3, 17.2, 20.9, 22.6, 25.6];
    // Galactic coordinates → equatorial J2000 is the transpose of this (galactic = T · equatorial).
    var GAL = [[-0.0548755604, -0.8734370902, -0.4838350155],
               [0.4941094279, -0.4448296300, 0.7469822445],
               [-0.8676661490, -0.1980763734, 0.4559837762]];
    var OBLIQUITY = 23.4392811 * Math.PI / 180;
    var OSH_OFFSET = 6 * 3600 * 1000;
    var YEAR_MS = 365.25 * 86400000;
    var J2000 = Date.UTC(2000, 0, 1, 12);

    function smooth(edge0, edge1, x) {
        if (edge1 === edge0) return x < edge0 ? 0 : 1;
        var t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
        return t * t * (3 - 2 * t);
    }

    /** How much of a level is drawn when the camera is 10^logD metres from what the level is about. */
    function weight(level, logD) {
        var b = BANDS[level];
        if (!b) return 0;
        var up = b[0] === -Infinity ? 1 : smooth(b[0], b[1], logD);
        var down = b[3] === Infinity ? 1 : 1 - smooth(b[2], b[3], logD);
        return up * down;
    }

    function activeLevel(logD) {
        for (var i = 1; i <= 6; i++) {
            if (logD < ACTIVE[i]) return i;
        }
        return 6;
    }

    function clampLog(logD) { return Math.min(MAX_LOG, Math.max(MIN_LOG, logD)); }

    // ---------------------------------------------------------------- frames (astronomical x, y, z → three.js)

    /** Astronomical axes (z up) to the scene's axes (y up). */
    function toScene(v) { return [v[0], v[2], -v[1]]; }
    function fromScene(v) { return [v[0], -v[2], v[1]]; }

    function galToEq(v) {
        return [GAL[0][0] * v[0] + GAL[1][0] * v[1] + GAL[2][0] * v[2],
                GAL[0][1] * v[0] + GAL[1][1] * v[1] + GAL[2][1] * v[2],
                GAL[0][2] * v[0] + GAL[1][2] * v[1] + GAL[2][2] * v[2]];
    }

    function eqToGal(v) {
        return [GAL[0][0] * v[0] + GAL[0][1] * v[1] + GAL[0][2] * v[2],
                GAL[1][0] * v[0] + GAL[1][1] * v[1] + GAL[1][2] * v[2],
                GAL[2][0] * v[0] + GAL[2][1] * v[1] + GAL[2][2] * v[2]];
    }

    function eclToEq(v) {
        var c = Math.cos(OBLIQUITY), s = Math.sin(OBLIQUITY);
        return [v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c];
    }

    function eqToEcl(v) {
        var c = Math.cos(OBLIQUITY), s = Math.sin(OBLIQUITY);
        return [v[0], v[1] * c + v[2] * s, -v[1] * s + v[2] * c];
    }

    /** Galactic longitude, latitude (degrees) and distance → galactic x, y, z (same units as the distance). */
    function galactic(l, b, d) {
        var L = l * Math.PI / 180, B = b * Math.PI / 180;
        return [d * Math.cos(B) * Math.cos(L), d * Math.cos(B) * Math.sin(L), d * Math.sin(B)];
    }

    /** The direction "up" for the camera on each level, in scene axes. */
    function upOf(level) {
        if (level === 1 || level === 3) return [0, 1, 0];
        if (level === 2) return toScene(eclToEq([0, 0, 1]));
        return toScene(galToEq([0, 0, 1]));
    }

    // ---------------------------------------------------------------- numbers and units

    function group(text) {
        return text.replace(/\B(?=(\d{3})+(?!\d))/g, '\u00a0');
    }

    /** A number in the Russian way: decimal comma, thin spaces between thousands. */
    function num(value, digits) {
        if (!isFinite(value)) return '—';
        var d = digits === undefined ? (Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2) : digits;
        var fixed = Math.abs(value).toFixed(d);
        var parts = fixed.split('.');
        var out = group(parts[0]) + (parts[1] && /[1-9]/.test(parts[1]) ? ',' + parts[1].replace(/0+$/, '') : '');
        return (value < 0 && Number(fixed) !== 0 ? '−' : '') + out;
    }

    /** Russian word form for a count: forms = [1, 2–4, 5+]; fractions take the second form. */
    function plural(n, forms) {
        if (Math.floor(n) !== n) return forms[1];
        var a = Math.abs(n) % 100, b = a % 10;
        if (a > 10 && a < 20) return forms[2];
        if (b === 1) return forms[0];
        if (b >= 2 && b <= 4) return forms[1];
        return forms[2];
    }

    /**
     * A distance in metres in units a pupil knows. u: {km, au, ly: [1, 2, 5], kly, mly, gly}.
     */
    function distance(m, u) {
        var km = m / 1000;
        if (m < 0.05 * AU) return num(km, km < 10 ? 1 : 0) + '\u00a0' + u.km;
        if (m < 0.3 * LY) return num(m / AU, m / AU < 10 ? 2 : m / AU < 100 ? 1 : 0) + '\u00a0' + u.au;
        var ly = m / LY;
        if (ly < 1000) {
            var shown = Number(ly.toFixed(ly < 10 ? 2 : ly < 100 ? 1 : 0));
            return num(shown) + '\u00a0' + plural(shown, u.ly);
        }
        if (ly < 1e6) return num(ly / 1e3, ly < 1e4 ? 1 : 0) + '\u00a0' + u.kly;
        if (ly < 1e9) return num(ly / 1e6, ly < 1e7 ? 2 : ly < 1e8 ? 1 : 0) + '\u00a0' + u.mly;
        return num(ly / 1e9, 1) + '\u00a0' + u.gly;
    }

    /** A length for the scale ruler: the round value (1, 2 or 5 × 10^n) nearest below `m`. */
    function roundLength(m) {
        var p = Math.pow(10, Math.floor(Math.log10(m)));
        var f = m / p;
        return (f >= 5 ? 5 : f >= 2 ? 2 : 1) * p;
    }

    /**
     * The scale ruler: the round length (1, 2 or 5 of a unit a pupil knows) not longer than `m` metres.
     * Returns {metres, text}; u as in distance().
     */
    function ruler(m, u) {
        var unit, f;
        if (m < 0.05 * AU) { unit = u.km; f = 1000; }
        else if (m < LY) { unit = u.au; f = AU; }
        else if (m < 1000 * LY) { unit = null; f = LY; }
        else if (m < 1e6 * LY) { unit = u.kly; f = 1e3 * LY; }
        else if (m < 1e9 * LY) { unit = u.mly; f = 1e6 * LY; }
        else { unit = u.gly; f = 1e9 * LY; }
        var value = roundLength(m / f);
        var shown = num(value, Math.max(0, -Math.floor(Math.log10(value) + 1e-9)));
        return {metres: value * f, text: shown + '\u00a0' + (unit || plural(value, u.ly))};
    }

    // ---------------------------------------------------------------- dates (model clock = Osh time, UTC+6)

    function pad(n) { return (n < 10 ? '0' : '') + n; }

    /** "2027-08-02 12:07" in Osh time, years beyond ±9999 never reach here (see when()). */
    function formatDate(ms) {
        var d = new Date(ms + OSH_OFFSET);
        var y = d.getUTCFullYear();
        var year = y < 0 ? '−' + String(-y).padStart(4, '0') : String(y).padStart(4, '0');
        return year + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()) + ' ' + pad(d.getUTCHours()) + ':' +
            pad(d.getUTCMinutes());
    }

    /** "2027-08-02", "2027-08-02 12:07", "2027-8-2 9:5" → ms (Osh time), or null. */
    function parseDate(text) {
        var m = /^\s*(-?\d{1,4})[-.\/](\d{1,2})[-.\/](\d{1,2})(?:[ T]+(\d{1,2})(?::(\d{1,2}))?)?\s*$/.exec(text || '');
        if (!m) return null;
        var y = +m[1], mo = +m[2], d = +m[3], h = m[4] ? +m[4] : 0, mi = m[5] ? +m[5] : 0;
        if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || y < -3000 || y > 3000) return null;
        var date = new Date(0);
        date.setUTCFullYear(y, mo - 1, d);
        date.setUTCHours(h, mi, 0, 0);
        if (date.getUTCDate() !== d) return null;
        return date.getTime() - OSH_OFFSET;
    }

    function yearsFromNow(ms, now) { return (ms - now) / YEAR_MS; }

    /** The clock text: a date within ±3000 years, otherwise "через 12 тыс. лет" style. w: words. */
    function when(ms, now, w) {
        var year = new Date(ms).getUTCFullYear();
        if (year >= -3000 && year <= 3000 && isFinite(ms)) return formatDate(ms);
        var years = yearsFromNow(ms, now), a = Math.abs(years), text;
        if (a < 1e6) text = num(a / 1e3, a < 1e4 ? 1 : 0) + '\u00a0' + w.kyr;
        else if (a < 1e9) text = num(a / 1e6, a < 1e7 ? 1 : 0) + '\u00a0' + w.myr;
        else text = num(a / 1e9, 2) + '\u00a0' + w.gyr;
        return years > 0 ? w.later.replace('%s', text) : w.ago.replace('%s', text);
    }

    // Speeds of the clock, model seconds per real second; the levels of stars and galaxies get long ones.
    var SPEEDS_NEAR = [1, 60, 3600, 86400, 30 * 86400, 365.25 * 86400];
    var SPEEDS_FAR = [365.25 * 86400 * 1e2, 365.25 * 86400 * 1e3, 365.25 * 86400 * 1e4];
    var SPEEDS_GALAXY = [365.25 * 86400 * 1e6, 365.25 * 86400 * 1e7];

    function speedsFor(level) {
        if (level <= 2) return SPEEDS_NEAR;
        if (level === 3) return SPEEDS_NEAR.concat(SPEEDS_FAR);
        if (level === 4) return SPEEDS_NEAR.concat(SPEEDS_FAR, SPEEDS_GALAXY);
        return [];
    }

    /** The next speed up (dir 1) or down (dir -1) in signed steps through pause: …, −1 h/s, 0, 1 s/s, 1 min/s, … */
    function nextSpeed(current, dir, level) {
        var list = speedsFor(level);
        if (!list.length) return 0;
        var signed = list.slice().reverse().map(function (s) { return -s; }).concat([0], list);
        var index = 0, best = Infinity;
        signed.forEach(function (s, i) {
            var diff = Math.abs(s - current);
            if (diff < best) { best = diff; index = i; }
        });
        return signed[Math.max(0, Math.min(signed.length - 1, index + dir))];
    }

    // ---------------------------------------------------------------- stars

    /** B−V colour index → effective temperature, K (Ballesteros 2012). */
    function temperature(bv) {
        var c = Math.max(-0.4, Math.min(2.0, bv));
        return 4600 * (1 / (0.92 * c + 1.7) + 1 / (0.92 * c + 0.62));
    }

    /** Temperature → linear RGB 0..1 of a black body as the eye sees it (approximation of Tanner Helland). */
    function blackBody(t) {
        var k = Math.max(1000, Math.min(40000, t)) / 100, r, g, b;
        r = k <= 66 ? 255 : 329.698727446 * Math.pow(k - 60, -0.1332047592);
        g = k <= 66 ? 99.4708025861 * Math.log(k) - 161.1195681661 : 288.1221695283 * Math.pow(k - 60, -0.0755148492);
        b = k >= 66 ? 255 : k <= 19 ? 0 : 138.5177312231 * Math.log(k - 10) - 305.0447927307;
        return [r, g, b].map(function (v) {
            var s = Math.max(0, Math.min(255, v)) / 255;
            return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
        });
    }

    function starColor(bv) { return blackBody(temperature(bv)); }

    /** Apparent magnitude of a star of absolute magnitude M seen from d parsecs. */
    function apparent(absmag, parsecs) {
        return absmag + 5 * Math.log10(Math.max(parsecs, 1e-6) / 10);
    }

    // ---------------------------------------------------------------- names and search

    var GREEK = {'α': 'alpha', 'β': 'beta', 'γ': 'gamma', 'δ': 'delta', 'ε': 'epsilon', 'ζ': 'zeta', 'η': 'eta',
                 'θ': 'theta', 'ι': 'iota', 'κ': 'kappa', 'λ': 'lambda', 'μ': 'mu', 'ν': 'nu', 'ξ': 'xi',
                 'ο': 'omicron', 'π': 'pi', 'ρ': 'rho', 'σ': 'sigma', 'τ': 'tau', 'υ': 'upsilon', 'φ': 'phi',
                 'χ': 'chi', 'ψ': 'psi', 'ω': 'omega'};

    function normalize(text) {
        return String(text || '').toLowerCase().replace(/ё/g, 'е')
            .replace(/[αβγδεζηθικλμνξοπρστυφχψω]/g, function (c) { return GREEK[c] + ' '; })
            .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
            .replace(/[^0-9a-zа-яөүң*+\- ]+/g, ' ').replace(/\s+/g, ' ').trim();
    }

    /**
     * Live search: items [{names: [...], priority}], best first. A name that starts with the query beats one
     * that contains it; words of a name count too ("центавра" finds "Альфа Центавра").
     */
    function search(items, query, limit) {
        var q = normalize(query);
        if (!q) return [];
        var found = [];
        items.forEach(function (item) {
            var best = 0;
            (item.keys || (item.keys = item.names.map(normalize))).forEach(function (name) {
                var score = 0;
                if (name === q) score = 4;
                else if (name.indexOf(q) === 0) score = 3;
                else if ((' ' + name).indexOf(' ' + q) >= 0) score = 2;
                else if (q.length > 2 && name.indexOf(q) >= 0) score = 1;
                if (score > best) best = score;
            });
            if (best) found.push({item: item, score: best * 1000 + (item.priority || 0)});
        });
        found.sort(function (a, b) { return b.score - a.score; });
        return found.slice(0, limit || 8).map(function (f) { return f.item; });
    }

    // ---------------------------------------------------------------- labels

    /**
     * Places labels without overlaps: items [{x, y, w, h, priority}] (x, y: the anchor; the box goes right and
     * up of it). Returns the items that fit, highest priority first.
     */
    function placeLabels(items, width, height) {
        var placed = [];
        items.slice().sort(function (a, b) { return b.priority - a.priority; }).forEach(function (item) {
            var box = {l: item.x + 6, r: item.x + 6 + item.w, t: item.y - item.h / 2, b: item.y + item.h / 2};
            if (box.r < 0 || box.l > width || box.b < 0 || box.t > height) return;
            for (var i = 0; i < placed.length; i++) {
                var p = placed[i].box;
                if (box.l < p.r + 4 && box.r + 4 > p.l && box.t < p.b + 2 && box.b + 2 > p.t) return;
            }
            item.box = box;
            placed.push(item);
        });
        return placed;
    }

    /** The point of `points` ([[x, y, ref], ...] in screen pixels) nearest to (x, y) within maxPx, or null. */
    function nearest(points, x, y, maxPx) {
        var best = null, bestD = maxPx * maxPx;
        for (var i = 0; i < points.length; i++) {
            var dx = points[i][0] - x, dy = points[i][1] - y, d = dx * dx + dy * dy;
            if (d <= bestD) { bestD = d; best = points[i]; }
        }
        return best;
    }

    // ---------------------------------------------------------------- quality

    var TIERS = {
        low: {ratio: 1, bloom: false, galaxy: 30000, stars: 9000, segments: 48, web: 40000, local: 6000},
        medium: {ratio: 1.5, bloom: true, galaxy: 80000, stars: 16000, segments: 96, web: 90000, local: 14000},
        high: {ratio: 2, bloom: true, galaxy: 200000, stars: 30000, segments: 128, web: 180000, local: 30000}
    };
    var TIER_NAMES = ['low', 'medium', 'high'];

    /** A first guess before any frame is drawn. */
    function guessTier(info) {
        if (!info || info.webgl2 === false) return 'low';
        var mobile = !!info.mobile, cores = info.cores || 4, memory = info.memory || 4;
        // Safari tells neither the memory nor the true number of cores, and every iPhone of the last years draws the
        // glow easily: a phone starts with it unless it says it is weak; the benchmark steps down if it is slow.
        if (mobile) return cores < 4 || memory < 4 ? 'low' : 'medium';
        if (cores <= 2 || memory <= 2) return 'low';
        return cores >= 8 && memory >= 8 ? 'high' : 'medium';
    }

    /** After the benchmark: average milliseconds per frame → the tier to keep. */
    function adjustTier(tier, averageMs) {
        var i = TIER_NAMES.indexOf(tier);
        if (averageMs > 34 && i > 0) return TIER_NAMES[averageMs > 60 && i > 1 ? 0 : i - 1];
        if (averageMs < 12 && i < 2) return TIER_NAMES[i + 1];
        return tier;
    }

    // ---------------------------------------------------------------- saving

    function storage(local) {
        return {
            get: function (key) {
                try { return JSON.parse(local.getItem(key)); } catch (e) { return null; }
            },
            set: function (key, value) {
                try { local.setItem(key, JSON.stringify(value)); } catch (e) { /* full or private: ignore */ }
            },
            remove: function (key) {
                try { local.removeItem(key); } catch (e) { /* ignore */ }
            }
        };
    }

    /**
     * Passed missions waiting to be sent (the server is busy with an olympiad, or offline). One entry per
     * mission, the best one kept. Stars are also kept for the map page (cosmos:stars:<user>).
     */
    function Progress(store, user) {
        this.store = store;
        this.queueKey = 'cosmos:queue:' + user;
        this.starsKey = 'cosmos:stars:' + user;
    }

    Progress.prototype = {
        items: function () { return this.store.get(this.queueKey) || []; },
        stars: function () { return this.store.get(this.starsKey) || {}; },
        add: function (item) {
            var list = this.items().filter(function (old) {
                return old.mission !== item.mission || old.stars > item.stars;
            });
            if (!list.some(function (old) { return old.mission === item.mission; })) list.push(item);
            this.store.set(this.queueKey, list.slice(-60));
            this.remember(item);
        },
        remember: function (item) {
            var stars = this.stars();
            if (!stars[item.mission] || stars[item.mission] < item.stars) stars[item.mission] = item.stars;
            this.store.set(this.starsKey, stars);
        },
        /** Takes the sent items off the queue (newer ones added meanwhile stay). */
        sent: function (items) {
            var done = {};
            items.forEach(function (i) { done[i.mission + ':' + i.stars] = true; });
            this.store.set(this.queueKey, this.items().filter(function (i) { return !done[i.mission + ':' + i.stars]; }));
        }
    };

    /** Objects whose cards were opened, sent at most once a minute in one batch. */
    function Explored(store, user, known, now) {
        this.store = store;
        this.key = 'cosmos:explored:' + user;
        this.known = {};
        (known || []).forEach(function (name) { this.known[name] = true; }, this);
        this.pending = this.store.get(this.key) || [];
        this.lastSent = now || 0;
    }

    Explored.prototype = {
        add: function (name) {
            if (!name || this.known[name]) return false;
            this.known[name] = true;
            this.pending.push(name);
            this.store.set(this.key, this.pending.slice(-500));
            return true;
        },
        due: function (now, force) {
            return this.pending.length > 0 && (force || now - this.lastSent >= 60000);
        },
        take: function (now) {
            this.lastSent = now;
            return this.pending.slice(0, 200);
        },
        sent: function (names) {
            var gone = {};
            names.forEach(function (n) { gone[n] = true; });
            this.pending = this.pending.filter(function (n) { return !gone[n]; });
            this.store.set(this.key, this.pending);
        },
        count: function () { return Object.keys(this.known).length; }
    };

    // ---------------------------------------------------------------- flights

    /**
     * The camera's path between two distances (log10 m): it rises over the separation of the two points, so a
     * flight from the Earth to Andromeda leaves the Galaxy first. Returns logD at t in 0..1.
     */
    function flightLog(fromLog, toLog, sepLog, t) {
        var top = Math.max(fromLog, toLog, sepLog + 0.35);
        var e = t * t * (3 - 2 * t);
        var straight = fromLog + (toLog - fromLog) * e;
        var bump = Math.max(0, top - Math.max(fromLog, toLog)) * Math.sin(Math.PI * t);
        return straight + bump;
    }

    function flightSeconds(fromLog, toLog, sepLog) {
        var travel = Math.abs(toLog - fromLog) + 2 * Math.max(0, sepLog + 0.35 - Math.max(fromLog, toLog));
        return Math.min(5, Math.max(1.2, 0.9 + travel * 0.28));
    }


    // ---------------------------------------------------------------- stars and orbits up close

    var R_SUN = 6.957e8;
    var G_SI = 6.674e-11;
    var C_SI = 2.99792458e8;
    var M_SUN_KG = 1.989e30;

    /** The bolometric correction of a main-sequence or giant star of temperature T (Flower 1996, Torres 2010). */
    function bolometric(T) {
        var L = Math.log10(Math.max(2300, Math.min(50000, T)));
        if (L >= 3.9) {
            return -0.118115450538963e6 + L * (0.137145973583929e6 + L * (-0.636233812100225e5 +
                L * (0.147412923562646e5 + L * (-0.170587278406872e4 + L * 0.788731721804990e2))));
        }
        if (L >= 3.7) {
            return -0.370510203809015e5 + L * (0.385672629965804e5 + L * (-0.150651486316025e5 +
                L * (0.261724637119416e4 + L * -0.170623810323864e3)));
        }
        return -0.190537291496456e5 + L * (0.155144866764412e5 + L * (-0.421278819301717e4 +
            L * 0.381476328422343e3));
    }

    /** The radius of a star in solar radii from its absolute magnitude (V) and temperature: L = 4πR²σT⁴. */
    // Red dwarfs, where the colour gives too low a temperature: radius against the absolute magnitude (V) of
    // known stars (M0 V … M8 V, Proxima, Barnard's Star, Wolf 359, TRAPPIST-1).
    var DWARFS = [[8.9, 0.62], [10.2, 0.45], [11.0, 0.39], [13.2, 0.19], [15.45, 0.154], [16.6, 0.144], [18.8, 0.12]];

    function starRadius(absmag, T) {
        if (!isFinite(absmag) || !(T > 0)) return 1;
        if (absmag > DWARFS[0][0] && T < 4300) {
            for (var k = 1; k < DWARFS.length; k++) {
                if (absmag <= DWARFS[k][0] || k === DWARFS.length - 1) {
                    var a = DWARFS[k - 1], b = DWARFS[k];
                    var t = Math.min(1.5, (absmag - a[0]) / (b[0] - a[0]));
                    return Math.max(0.08, a[1] + (b[1] - a[1]) * t);
                }
            }
        }
        var lum = Math.pow(10, -0.4 * (absmag + bolometric(T) - 4.74));
        var r = Math.sqrt(lum) * (5772 / T) * (5772 / T);
        return Math.max(0.005, Math.min(2000, r));
    }

    /** The Schwarzschild radius (m) of a mass in solar masses. */
    function horizon(massSun) { return 2 * G_SI * massSun * M_SUN_KG / (C_SI * C_SI); }

    /** Eccentric anomaly of the mean anomaly M (radians) and eccentricity e. */
    function anomaly(M, e) {
        M = M - 2 * Math.PI * Math.floor(M / (2 * Math.PI));
        var E = e < 0.8 ? M : Math.PI;
        for (var i = 0; i < 30; i++) {
            var d = (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
            E -= d;
            if (Math.abs(d) < 1e-12) break;
        }
        return E;
    }

    /**
     * A visual orbit at a decimal year: o = {P (years), T (year of periastron), e, a (any unit), i, node, peri (°)}.
     * Returns [north, east, along the line of sight away from us] of the companion around the primary (units of a),
     * by the Thiele–Innes constants.
     */
    function orbitOnSky(o, year) {
        var E = anomaly(2 * Math.PI * (year - o.T) / o.P, o.e);
        var X = Math.cos(E) - o.e, Y = Math.sqrt(1 - o.e * o.e) * Math.sin(E);
        var w = o.peri * Math.PI / 180, W = o.node * Math.PI / 180, i = o.i * Math.PI / 180;
        var cw = Math.cos(w), sw = Math.sin(w), cW = Math.cos(W), sW = Math.sin(W), ci = Math.cos(i);
        var A = o.a * (cw * cW - sw * sW * ci), B = o.a * (cw * sW + sw * cW * ci);
        var F = o.a * (-sw * cW - cw * sW * ci), G = o.a * (-sw * sW + cw * cW * ci);
        var C = o.a * sw * Math.sin(i), H = o.a * cw * Math.sin(i);
        return [A * X + F * Y, B * X + G * Y, C * X + H * Y];
    }

    /** North, east and the line of sight at (ra, dec) as equatorial unit vectors. */
    function skyBasis(ra, dec) {
        var a = ra * Math.PI / 180, d = dec * Math.PI / 180;
        var los = [Math.cos(d) * Math.cos(a), Math.cos(d) * Math.sin(a), Math.sin(d)];
        var east = [-Math.sin(a), Math.cos(a), 0];
        var north = [-Math.sin(d) * Math.cos(a), -Math.sin(d) * Math.sin(a), Math.cos(d)];
        return {north: north, east: east, los: los};
    }

    /** Decimal year of a time in milliseconds. */
    function decimalYear(ms) { return 2000 + (ms - J2000) / YEAR_MS; }

    var api = {
        LY: LY, AU: AU, UNIT: UNIT, BANDS: BANDS, ACTIVE: ACTIVE, HOME_LOG: HOME_LOG, MIN_LOG: MIN_LOG,
        MAX_LOG: MAX_LOG, J2000: J2000, YEAR_MS: YEAR_MS, OSH_OFFSET: OSH_OFFSET, OBLIQUITY: OBLIQUITY,
        smooth: smooth, weight: weight, activeLevel: activeLevel, clampLog: clampLog,
        toScene: toScene, fromScene: fromScene, galToEq: galToEq, eqToGal: eqToGal, eclToEq: eclToEq,
        eqToEcl: eqToEcl, galactic: galactic, upOf: upOf,
        num: num, plural: plural, distance: distance, roundLength: roundLength, ruler: ruler,
        formatDate: formatDate, parseDate: parseDate, when: when, speedsFor: speedsFor, nextSpeed: nextSpeed,
        temperature: temperature, blackBody: blackBody, starColor: starColor, apparent: apparent,
        normalize: normalize, search: search, placeLabels: placeLabels, nearest: nearest,
        TIERS: TIERS, guessTier: guessTier, adjustTier: adjustTier,
        storage: storage, Progress: Progress, Explored: Explored, flightLog: flightLog, flightSeconds: flightSeconds,
        R_SUN: R_SUN, bolometric: bolometric, starRadius: starRadius, horizon: horizon, anomaly: anomaly,
        orbitOnSky: orbitOnSky, skyBasis: skyBasis, decimalYear: decimalYear
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.Cosmos = root.Cosmos || {};
        root.Cosmos.core = api;
    }
})(this);
