/* «Ханойская башня»: the rules of every variant, the shortest solutions, hints and the run of a Python program.
 * No DOM here: the page draws the board, node tests check everything with this file.
 *
 * A state is a list of rods, a rod is a list of disks from the bottom up. A disk is a number: its size, or in the
 * two-colour variant 2 * size - 1 (red) and 2 * size (blue).
 */
(function (root) {
    'use strict';

    var node = typeof module !== 'undefined' && module.exports;
    var interp = node ? require('../pyland/interp.js') : root.PyLand.interp;
    var fail = interp.kit.fail;

    var NAMES = ['A', 'B', 'C', 'D'];
    var MAX_MOVES = 20000;
    var MAX_STEPS = 400000;
    var MAX_STATES = 300000;

    // links: any - between any two rods; line - only neighbours; ring - only to the next rod, C back to A.
    var VARIANTS = {
        classic: {rods: 3, links: 'any'},
        adjacent: {rods: 3, links: 'line'},
        cyclic: {rods: 3, links: 'ring'},
        four: {rods: 4, links: 'any'},
        shuffled: {rods: 3, links: 'any'},
        bicolor: {rods: 3, links: 'any', bicolor: true}
    };

    var MESSAGES = {
        ru: {
            args: 'move: нужны два стержня, например move("A", "C")',
            one: '{f}: нужен один стержень, например {f}("A")',
            rod: 'Нет стержня «{a}». Есть: {list}',
            same: 'Укажи два разных стержня',
            empty: 'На стержне {a} нет дисков',
            size: 'Нельзя класть больший диск на меньший',
            link: 'Так ходить нельзя: {a} → {b}',
            many: 'Слишком много ходов',
            notDone: 'Башня не собрана',
            otherSize: 'С {n} дисками башня не собрана',
            otherStart: 'При другой расстановке башня не собрана'
        },
        ky: {
            args: 'move: эки таякча керек, мисалы move("A", "C")',
            one: '{f}: бир таякча керек, мисалы {f}("A")',
            rod: '«{a}» таякчасы жок. Бар: {list}',
            same: 'Эки башка таякчаны жаз',
            empty: '{a} таякчасында диск жок',
            size: 'Чоң дискти кичинесинин үстүнө коюуга болбойт',
            link: 'Мындай жүрүүгө болбойт: {a} → {b}',
            many: 'Жүрүштөр өтө көп',
            notDone: 'Мунара чогултулган жок',
            otherSize: '{n} диск менен мунара чогултулган жок',
            otherStart: 'Башка жайгашууда мунара чогултулган жок'
        }
    };

    function text(lang, key, values) {
        var table = MESSAGES[lang] || MESSAGES.ru;
        return (table[key] || MESSAGES.ru[key]).replace(/\{(\w+)\}/g, function (m, name) {
            return values && values[name] !== undefined ? values[name] : m;
        });
    }

    /** The rules of a level: variant, number of sizes n, rods, links, the rod of the goal. */
    function spec(variant, n) {
        var base = VARIANTS[variant];
        if (!base) throw new Error('unknown variant ' + variant);
        return {variant: variant, n: n, rods: base.rods, links: base.links, bicolor: !!base.bicolor,
                disks: base.bicolor ? 2 * n : n, goal: base.rods - 1};
    }

    function size(s, disk) { return s.bicolor ? Math.ceil(disk / 2) : disk; }
    function color(s, disk) { return s.bicolor ? (disk % 2 ? 'red' : 'blue') : null; }

    function linked(s, a, b) {
        if (a === b) return false;
        if (s.links === 'line') return Math.abs(a - b) === 1;
        if (s.links === 'ring') return b === (a + 1) % s.rods;
        return true;
    }

    function clone(state) { return state.map(function (rod) { return rod.slice(); }); }
    function key(state) { return state.map(function (rod) { return rod.join(','); }).join('|'); }
    function top(rod) { return rod.length ? rod[rod.length - 1] : 0; }

    /** null when the move is allowed, otherwise why not: 'same', 'empty', 'link' or 'size'. */
    function why(s, state, a, b) {
        if (a === b) return 'same';
        if (!state[a].length) return 'empty';
        if (!linked(s, a, b)) return 'link';
        var target = top(state[b]);
        if (target && size(s, target) < size(s, top(state[a]))) return 'size';
        return null;
    }

    function apply(state, a, b) { state[b].push(state[a].pop()); return state; }

    /** The start of the canonical tower: everything on A, the biggest at the bottom; red under blue of a size. */
    function tower(s) {
        var rod = [];
        for (var k = s.n; k >= 1; k--) {
            if (s.bicolor) rod.push(2 * k - 1, 2 * k);
            else rod.push(k);
        }
        var state = [rod];
        for (var i = 1; i < s.rods; i++) state.push([]);
        return state;
    }

    function goalState(s) {
        var state = [];
        for (var i = 0; i < s.rods; i++) state.push([]);
        for (var k = s.n; k >= 1; k--) {
            if (s.bicolor) {
                state[1].push(2 * k - 1);
                state[2].push(2 * k);
            } else {
                state[s.goal].push(k);
            }
        }
        return state;
    }

    function solved(s, state) { return key(state) === key(goalState(s)); }

    /** Small deterministic random numbers (mulberry32), the same in every browser. */
    function random(seed) {
        var a = seed >>> 0;
        return function () {
            a = (a + 0x6D2B79F5) >>> 0;
            var t = a;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }

    function seedOf(textValue) {
        var h = 2166136261;
        for (var i = 0; i < textValue.length; i++) h = Math.imul(h ^ textValue.charCodeAt(i), 16777619) >>> 0;
        return h;
    }

    /** A legal scattered start of n disks on 3 rods that is not the goal yet. */
    function scattered(s, rand) {
        for (;;) {
            var state = [[], [], []];
            for (var k = s.n; k >= 1; k--) state[Math.floor(rand() * 3)].push(k);
            if (!solved(s, state)) return state;
        }
    }

    // ---------------------------------------------------------------- the shortest solutions

    var CACHE = {};

    function cached(name, fn) {
        if (!(name in CACHE)) CACHE[name] = fn();
        return CACHE[name];
    }

    function cyclicPair(n) {
        // q: a tower to the next rod, r: to the rod after it.
        var q = 0, r = 0;
        for (var k = 1; k <= n; k++) {
            var nq = 2 * r + 1, nr = 2 * r + q + 2;
            q = nq;
            r = nr;
        }
        return {q: q, r: r};
    }

    function frameStewart(n) {
        return cached('fs' + n, function () {
            var f = [0];
            for (var k = 1; k <= n; k++) {
                var best = Infinity;
                for (var m = 0; m < k; m++) best = Math.min(best, 2 * f[m] + Math.pow(2, k - m) - 1);
                f.push(best);
            }
            return f[n];
        });
    }

    /** Fewest moves from a start of 3 rods with every link to the tower on rod t. */
    function gather(state, t) {
        var where = {};
        state.forEach(function (rod, i) { rod.forEach(function (d) { where[d] = i; }); });
        var total = 0, target = t;
        for (var k = Object.keys(where).length; k >= 1; k--) {
            if (where[k] === target) continue;
            total += Math.pow(2, k - 1);
            target = 3 - where[k] - target;
        }
        return total;
    }

    function neighbours(s, state, reverse) {
        var out = [];
        for (var a = 0; a < s.rods; a++) {
            for (var b = 0; b < s.rods; b++) {
                // A move back from a to b undoes the move b -> a, so it needs the link b -> a.
                if (a === b || !state[a].length || !(reverse ? linked(s, b, a) : linked(s, a, b))) continue;
                var target = top(state[b]);
                if (target && size(s, target) < size(s, top(state[a]))) continue;
                out.push([a, b]);
            }
        }
        return out;
    }

    /** Distances to the goal of every state that can reach it (BFS backwards), or null when there are too many. */
    function distances(s) {
        return cached('bfs:' + s.variant + ':' + s.n, function () {
            var start = goalState(s), dist = new Map(), queue = [start], head = 0;
            dist.set(key(start), 0);
            while (head < queue.length) {
                var state = queue[head++], d = dist.get(key(state));
                var moves = neighbours(s, state, true);
                for (var i = 0; i < moves.length; i++) {
                    var next = apply(clone(state), moves[i][0], moves[i][1]), k = key(next);
                    if (dist.has(k)) continue;
                    if (dist.size >= MAX_STATES) return null;
                    dist.set(k, d + 1);
                    queue.push(next);
                }
            }
            return dist;
        });
    }

    function searched(s, state) {
        var dist = distances(s);
        return dist ? dist.get(key(state)) : undefined;
    }

    /** The fewest moves from a state to the goal. */
    function optimal(s, state) {
        var canonical = key(state) === key(tower(s));
        if (canonical && s.variant === 'classic') return Math.pow(2, s.n) - 1;
        if (canonical && s.variant === 'adjacent') return Math.pow(3, s.n) - 1;
        if (canonical && s.variant === 'cyclic') return cyclicPair(s.n).r;
        if (canonical && s.variant === 'four') return frameStewart(s.n);
        if (!s.bicolor && s.rods === 3 && s.links === 'any') return gather(state, s.goal);
        return searched(s, state);
    }

    /** A move [from, to] on a shortest way to the goal, or null when solved or unknown. */
    function hint(s, state) {
        var dist = distances(s);
        if (!dist) return null;
        var here = dist.get(key(state));
        if (!here) return null;
        var moves = neighbours(s, state, false);
        for (var i = 0; i < moves.length; i++) {
            if (dist.get(key(apply(clone(state), moves[i][0], moves[i][1]))) === here - 1) return moves[i];
        }
        return null;
    }

    function starsFor(moves, best) {
        if (moves <= best) return 3;
        return moves <= Math.ceil(best * 1.5) ? 2 : 1;
    }

    // ---------------------------------------------------------------- a Python program

    function rodNames(s) { return NAMES.slice(0, s.rods); }

    /**
     * Runs a program on a state. Returns {events: [{type: 'move', from, to, line} | {type: 'print', text}],
     * state, moves, solved, error: {message, line} | null}. Events stop at the first error.
     */
    function run(s, start, code, lang) {
        var state = clone(start), events = [], moves = 0, names = rodNames(s), machine = null;
        var result = {events: events, state: state, moves: 0, solved: false, error: null};

        function rod(value, line) {
            var name = typeof value === 'string' ? value.trim().toUpperCase() : value;
            var index = names.indexOf(name);
            if (index < 0) fail(text(lang, 'rod', {a: interp.str(value), list: names.join(', ')}), line);
            return index;
        }

        function oneRod(f, args, line) {
            if (args.length !== 1) fail(text(lang, 'one', {f: f}), line);
            return rod(args[0], line);
        }

        var commands = {
            move: function (args, line) {
                if (args.length !== 2) fail(text(lang, 'args'), line);
                var a = rod(args[0], line), b = rod(args[1], line), reason = why(s, state, a, b);
                if (reason) fail(text(lang, reason, {a: names[a], b: names[b]}), line);
                if (++moves > MAX_MOVES) fail(text(lang, 'many'), line);
                apply(state, a, b);
                machine.emit({type: 'move', from: a, to: b, line: line});
            },
            tower: function (args, line) {
                return state[oneRod('tower', args, line)].map(function (d) { return size(s, d); });
            }
        };
        if (s.bicolor) {
            commands.colors = function (args, line) {
                return state[oneRod('colors', args, line)].map(function (d) { return color(s, d); });
            };
        }
        try {
            var tree = interp.parse(code);
            machine = new interp.Interpreter({maxSteps: MAX_STEPS, input: [], commands: commands,
                                              globals: {n: s.n, rods: names}});
            var steps = machine.run(tree);
            for (var item = steps.next(); !item.done; item = steps.next()) {
                if (item.value.type === 'move' || item.value.type === 'print') events.push(item.value);
            }
        } catch (error) {
            if (!(error instanceof interp.PyError)) throw error;
            result.error = {message: error.message, line: error.line || 0};
        }
        result.moves = moves;
        result.solved = !result.error && solved(s, state);
        return result;
    }

    /**
     * The other starts a program must pass besides the level's own: fewer and more disks, other scatterings.
     * Returns [{spec, start, what: 'size' | 'start'}].
     */
    function variantsOf(level) {
        var out = [], s = spec(level.variant, level.n);
        if (level.variant === 'shuffled') {
            var rand = random(seedOf(level.id));
            for (var i = 0; i < 4; i++) out.push({spec: s, start: scattered(s, rand), what: 'start'});
            out.push({spec: s, start: tower(s), what: 'start'});
            var bigger = spec(level.variant, level.n + 1);
            out.push({spec: bigger, start: scattered(bigger, rand), what: 'size'});
            return out;
        }
        var sizes = [level.n - 1];
        if (!s.bicolor) sizes.push(level.n + 1);
        sizes.forEach(function (n) {
            if (n < 1) return;
            var other = spec(level.variant, n);
            out.push({spec: other, start: tower(other), what: 'size'});
        });
        return out;
    }

    /**
     * The check of a program on a level: its own start first, then the other starts.
     * Returns {ok, stars, moves (on the level's own start), run (of the own start), message}.
     */
    function check(level, code, lang) {
        var s = spec(level.variant, level.n), own = run(s, level.start, code, lang);
        var out = {ok: false, stars: 0, moves: own.moves, run: own, message: ''};
        if (own.error) {
            out.message = own.error.message;
            return out;
        }
        if (!own.solved) {
            out.message = text(lang, 'notDone');
            return out;
        }
        var stars = starsFor(own.moves, level.par || optimal(s, level.start));
        var others = variantsOf(level);
        for (var i = 0; i < others.length; i++) {
            var other = others[i], result = run(other.spec, other.start, code, lang);
            if (result.error || !result.solved) {
                out.message = other.what === 'size' ? text(lang, 'otherSize', {n: other.spec.n})
                    : text(lang, 'otherStart');
                if (result.error) out.message += ': ' + result.error.message;
                return out;
            }
            var best = optimal(other.spec, other.start);
            if (best !== undefined) stars = Math.min(stars, starsFor(result.moves, best));
        }
        out.ok = true;
        out.stars = stars;
        return out;
    }

    // ---------------------------------------------------------------- the board and the saved results

    /** Sizes of the board in SVG units: columns, disks and where each disk stands. */
    function geometry(s) {
        var col = 120, disk = s.disks > 6 ? 18 : 22, rodHeight = s.disks * disk + 24;
        var lift = 18, base = lift + 40 + rodHeight, width = col * s.rods + 20;
        var g = {col: col, disk: disk, rodHeight: rodHeight, lift: lift, base: base, width: width,
                 height: base + (s.links === 'ring' ? 62 : 40)};
        g.x = function (rod) { return 10 + col * rod + col / 2; };
        g.y = function (place) { return base - (place + 1) * disk; };
        g.w = function (d) { return s.n > 1 ? 30 + (col - 44) * (size(s, d) - 1) / (s.n - 1) : col - 14; };
        g.rodAt = function (x) { return Math.max(0, Math.min(s.rods - 1, Math.floor((x - 10) / col))); };
        return g;
    }

    /** The better of two results {stars, moves, code}: more stars, then fewer moves; a program is kept. */
    function better(a, b) {
        if (!a) return b;
        if (!b) return a;
        var best = b.stars > a.stars || (b.stars === a.stars && b.moves < a.moves) ? b : a;
        var code = best.code || (best === a ? b.code : a.code) || '';
        return {level: best.level, stars: best.stars, moves: best.moves, code: code};
    }

    var api = {
        NAMES: NAMES, VARIANTS: VARIANTS, MAX_MOVES: MAX_MOVES, spec: spec, size: size, color: color,
        linked: linked, why: why, apply: apply, clone: clone, key: key, tower: tower, goalState: goalState,
        solved: solved, random: random, seedOf: seedOf, scattered: scattered, optimal: optimal, hint: hint,
        distances: distances, neighbours: neighbours, frameStewart: frameStewart, cyclic: cyclicPair, gather: gather,
        starsFor: starsFor, run: run, check: check, variantsOf: variantsOf, text: text, rodNames: rodNames,
        geometry: geometry, better: better
    };
    if (node) module.exports = api;
    else {
        root.Hanoi = root.Hanoi || {};
        root.Hanoi.core = api;
    }
})(this);
