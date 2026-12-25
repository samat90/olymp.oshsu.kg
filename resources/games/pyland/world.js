/* PyLand: the world a program acts in, the commands it can give, and the check of a level.
 * No DOM here: the scene (scene.js) only plays the events; node tests run the levels with this file.
 */
(function (root) {
    'use strict';

    var interp = typeof module !== 'undefined' && module.exports ? require('./interp.js') : root.PyLand.interp;
    var PyError = interp.PyError;

    var DEFAULT_WIDTH = 10;
    var DEFAULT_HEIGHT = 7;
    var MAX_STEP = 50;
    var MAX_EVENTS = 4000;

    var COLORS = {
        'красный': '#e5484d', 'оранжевый': '#f76b15', 'жёлтый': '#ffc53d', 'желтый': '#ffc53d',
        'зелёный': '#30a46c', 'зеленый': '#30a46c', 'голубой': '#00b5d8', 'синий': '#3e63dd',
        'фиолетовый': '#8e4ec6', 'розовый': '#e93d82', 'чёрный': '#1f2430', 'черный': '#1f2430',
        'белый': '#ffffff', 'коричневый': '#a0603a', 'серый': '#8b93a7',
        red: '#e5484d', orange: '#f76b15', yellow: '#ffc53d', green: '#30a46c', cyan: '#00b5d8', blue: '#3e63dd',
        purple: '#8e4ec6', pink: '#e93d82', black: '#1f2430', white: '#ffffff', brown: '#a0603a', gray: '#8b93a7'
    };
    var NOTES = {
        'до': 261.63, 'ре': 293.66, 'ми': 329.63, 'фа': 349.23, 'соль': 392.00, 'ля': 440.00, 'си': 493.88,
        'до2': 523.25, 'ре2': 587.33, 'ми2': 659.25, c: 261.63, d: 293.66, e: 329.63, f: 349.23, g: 392.00,
        a: 440.00, b: 493.88, c5: 523.25, d5: 587.33, e5: 659.25
    };
    var STAMPS = {
        'звезда': 'star', 'сердце': 'heart', 'цветок': 'flower', 'дерево': 'tree', 'круг': 'circle',
        'квадрат': 'square', 'юрта': 'yurt', 'гора': 'mountain',
        star: 'star', heart: 'heart', flower: 'flower', tree: 'tree', circle: 'circle', square: 'square',
        yurt: 'yurt', mountain: 'mountain'
    };
    var HEROES = {'кот': 'cat', 'верблюд': 'camel', 'машинка': 'car', 'робот': 'robot',
                  cat: 'cat', camel: 'camel', car: 'car', robot: 'robot'};
    var BACKGROUNDS = {'луг': 'meadow', 'пустыня': 'desert', 'горы': 'mountains', 'космос': 'space',
                       'море': 'sea', 'ночь': 'night', meadow: 'meadow', desert: 'desert',
                       mountains: 'mountains', space: 'space', sea: 'sea', night: 'night'};

    // The commands are named in English, as in real Python libraries. The older names still work, so that
    // saved programs run: short English ones and the Russian ones of the first version.
    var ALIASES = {
        go: 'move', right: 'turn_right', left: 'turn_left',
        'идти': 'move', 'назад': 'back', 'направо': 'turn_right', 'налево': 'turn_left', 'прыгнуть': 'jump',
        'взять': 'take', 'сказать': 'say', 'нота': 'note', 'барабан': 'drum', 'ждать': 'wait',
        'цвет': 'color', 'перо_вверх': 'pen_up', 'перо_вниз': 'pen_down', 'толщина': 'width',
        'штамп': 'stamp', 'герой': 'hero', 'фон': 'background', 'очистить': 'clear',
        'стена_впереди': 'wall_ahead', 'ловушка_впереди': 'trap_ahead', 'монета_здесь': 'coin_here',
        'у_флага': 'at_flag'
    };

    function fail(message, line) { throw new PyError(message, line); }

    function key(x, y) { return x + ',' + y; }

    function round(v) { return Math.round(v * 1000) / 1000; }

    /**
     * spec: {map: ['S..*.F', ...], width, height, start: [x, y], dir: degrees (0 is east, 90 south),
     *        pen: bool, hero, background}
     * Map letters: . empty, # rock, * coin, x trap, F flag, S start.
     */
    function World(spec) {
        spec = spec || {};
        var map = spec.map || null;
        this.width = map ? map[0].length : spec.width || DEFAULT_WIDTH;
        this.height = map ? map.length : spec.height || DEFAULT_HEIGHT;
        this.walls = {};
        this.coins = {};
        this.traps = {};
        this.flag = null;
        var start = spec.start || [0, Math.floor(this.height / 2)];
        for (var y = 0; map && y < this.height; y++) {
            for (var x = 0; x < this.width; x++) {
                var cell = map[y][x];
                if (cell === '#') this.walls[key(x, y)] = true;
                else if (cell === '*') this.coins[key(x, y)] = true;
                else if (cell === 'x') this.traps[key(x, y)] = true;
                else if (cell === 'F') this.flag = [x, y];
                else if (cell === 'S') start = [x, y];
            }
        }
        this.x = start[0];
        this.y = start[1];
        this.start = [start[0], start[1]];
        this.angle = spec.dir || 0;
        this.startAngle = this.angle;
        this.pen = !!spec.pen;
        this.penColor = '#3e63dd';
        this.penWidth = spec.width_pen || 5;
        this.hero = spec.hero || 'cat';
        this.background = spec.background || 'meadow';
        this.coinsTotal = Object.keys(this.coins).length;
        this.collected = 0;
        this.segments = [];
        this.stamps = [];
        this.said = [];
        this.notes = [];
        this.events = 0;
    }

    World.prototype = {
        inside: function (x, y) { return x >= 0 && y >= 0 && x < this.width && y < this.height; },

        cellAt: function (distance) {
            var a = this.angle * Math.PI / 180;
            return [this.x + Math.cos(a) * distance, this.y + Math.sin(a) * distance];
        },

        blocked: function (x, y) {
            var cx = Math.round(x), cy = Math.round(y);
            return !this.inside(cx, cy) || !!this.walls[key(cx, cy)];
        },

        on: function (set, x, y) { return !!set[key(Math.round(x), Math.round(y))]; },

        atFlag: function () {
            return !!this.flag && Math.round(this.x) === this.flag[0] && Math.round(this.y) === this.flag[1];
        }
    };

    function number(value, name, line) {
        if (typeof value !== 'number') fail(name + ': в скобках нужно число', line, 'TypeError');
        return value;
    }

    function text(value) {
        if (value === true) return 'True';
        if (value === false) return 'False';
        return value === null ? 'None' : String(value);
    }

    function pick(table, value, name, line) {
        var k = String(value).toLowerCase();
        if (typeof value !== 'string' || !Object.prototype.hasOwnProperty.call(table, k)) {
            var options = Object.keys(table).filter(function (n) { return /^[a-z]/.test(n); });
            fail(name + ': не знаю «' + value + '». Есть: ' + options.slice(0, 8).join(', '), line, 'ValueError');
        }
        return table[k];
    }

    function arity(args, name, min, max, line) {
        if (args.length < min || args.length > max) {
            fail(name + ': неверное количество значений в скобках', line, 'TypeError');
        }
    }

    /** The commands of one world; emit(event) hands an event to the interpreter. */
    function commands(world, emit) {
        function push(event, line) {
            if (++world.events > MAX_EVENTS) fail('Слишком много действий. Похоже на бесконечный цикл', line);
            emit(event);
        }

        function moveTo(x, y, line, jump) {
            var from = [world.x, world.y];
            world.x = round(x);
            world.y = round(y);
            if (world.pen && !jump) {
                world.segments.push([from[0], from[1], world.x, world.y, world.penColor, world.penWidth]);
            }
            push({type: jump ? 'jump' : 'move', from: from, to: [world.x, world.y], pen: world.pen && !jump,
                  color: world.penColor, width: world.penWidth}, line);
        }

        function checkLanding(line) {
            if (world.on(world.traps, world.x, world.y)) {
                push({type: 'bump', what: 'trap'}, line);
                fail('Ай! Ловушка. Её нужно перепрыгнуть или обойти', line);
            }
        }

        function crash(x, y, line) {
            push({type: 'bump', what: 'wall'}, line);
            fail(world.inside(Math.round(x), Math.round(y)) ? 'Бум! Впереди камень' : 'Бум! Дальше края идти некуда',
                 line);
        }

        function walk(distance, line) {
            if (Math.abs(distance) > MAX_STEP) fail('Слишком далеко: не больше ' + MAX_STEP + ' шагов', line);
            var sign = distance < 0 ? -1 : 1, left = Math.abs(distance);
            while (left > 1e-9) {
                var d = Math.min(1, left);
                var next = world.cellAt(sign * d);
                if (world.blocked(next[0], next[1])) crash(next[0], next[1], line);
                moveTo(next[0], next[1], line, false);
                left -= d;
                checkLanding(line);
            }
        }

        function turn(degrees, line) {
            world.angle = ((world.angle + degrees) % 360 + 360) % 360;
            push({type: 'turn', angle: world.angle, by: degrees}, line);
        }

        var table = {
            move: function (args, line) {
                arity(args, 'move', 0, 1, line);
                walk(args.length ? number(args[0], 'move', line) : 1, line);
            },
            back: function (args, line) {
                arity(args, 'back', 0, 1, line);
                walk(-(args.length ? number(args[0], 'back', line) : 1), line);
            },
            turn_right: function (args, line) {
                arity(args, 'turn_right', 0, 1, line);
                turn(args.length ? number(args[0], 'turn_right', line) : 90, line);
            },
            turn_left: function (args, line) {
                arity(args, 'turn_left', 0, 1, line);
                turn(-(args.length ? number(args[0], 'turn_left', line) : 90), line);
            },
            jump: function (args, line) {
                arity(args, 'jump', 0, 0, line);
                var target = world.cellAt(2);
                if (world.blocked(target[0], target[1])) crash(target[0], target[1], line);
                moveTo(target[0], target[1], line, true);
                checkLanding(line);
            },
            take: function (args, line) {
                arity(args, 'take', 0, 0, line);
                var k = key(Math.round(world.x), Math.round(world.y));
                if (!world.coins[k]) fail('Здесь нет монеты', line);
                delete world.coins[k];
                world.collected++;
                push({type: 'take', cell: k}, line);
            },
            say: function (args, line) {
                arity(args, 'say', 1, 5, line);
                var message = args.map(text).join(' ').slice(0, 200);
                world.said.push(message);
                push({type: 'say', text: message}, line);
            },
            note: function (args, line) {
                arity(args, 'note', 1, 2, line);
                var pitch = args[0];
                if (typeof pitch === 'string') pitch = pick(NOTES, pitch, 'note', line);
                else if (!(number(pitch, 'note', line) >= 50 && pitch <= 4000)) {
                    fail('note: частота от 50 до 4000', line);
                }
                var seconds = args.length > 1 ? number(args[1], 'note', line) : 0.4;
                seconds = Math.min(Math.max(seconds, 0.05), 2);
                world.notes.push([pitch, seconds]);
                push({type: 'note', pitch: pitch, seconds: seconds}, line);
            },
            drum: function (args, line) {
                arity(args, 'drum', 0, 0, line);
                world.notes.push([0, 0.2]);
                push({type: 'drum'}, line);
            },
            wait: function (args, line) {
                arity(args, 'wait', 0, 1, line);
                var seconds = args.length ? number(args[0], 'wait', line) : 1;
                push({type: 'wait', seconds: Math.min(Math.max(seconds, 0), 5)}, line);
            },
            color: function (args, line) {
                arity(args, 'color', 1, 1, line);
                world.penColor = pick(COLORS, args[0], 'color', line);
            },
            width: function (args, line) {
                arity(args, 'width', 1, 1, line);
                world.penWidth = Math.min(Math.max(number(args[0], 'width', line), 1), 30);
            },
            pen_up: function (args, line) { arity(args, 'pen_up', 0, 0, line); world.pen = false; },
            pen_down: function (args, line) { arity(args, 'pen_down', 0, 0, line); world.pen = true; },
            stamp: function (args, line) {
                arity(args, 'stamp', 0, 1, line);
                var shape = args.length ? pick(STAMPS, args[0], 'stamp', line) : 'star';
                world.stamps.push([round(world.x), round(world.y), shape, world.penColor]);
                push({type: 'stamp', at: [world.x, world.y], shape: shape, color: world.penColor}, line);
            },
            hero: function (args, line) {
                arity(args, 'hero', 1, 1, line);
                world.hero = pick(HEROES, args[0], 'hero', line);
                push({type: 'hero', hero: world.hero}, line);
            },
            background: function (args, line) {
                arity(args, 'background', 1, 1, line);
                world.background = pick(BACKGROUNDS, args[0], 'background', line);
                push({type: 'background', background: world.background}, line);
            },
            clear: function (args, line) {
                arity(args, 'clear', 0, 0, line);
                world.segments = [];
                world.stamps = [];
                push({type: 'clear'}, line);
            },
            wall_ahead: function (args, line) {
                arity(args, 'wall_ahead', 0, 0, line);
                var next = world.cellAt(1);
                return world.blocked(next[0], next[1]);
            },
            trap_ahead: function (args, line) {
                arity(args, 'trap_ahead', 0, 0, line);
                var next = world.cellAt(1);
                return world.on(world.traps, next[0], next[1]);
            },
            coin_here: function (args, line) {
                arity(args, 'coin_here', 0, 0, line);
                return world.on(world.coins, world.x, world.y);
            },
            at_flag: function (args, line) {
                arity(args, 'at_flag', 0, 0, line);
                return world.atFlag();
            }
        };
        var out = {};
        Object.keys(table).forEach(function (name) { out[name] = table[name]; });
        Object.keys(ALIASES).forEach(function (name) { out[name] = table[ALIASES[name]]; });
        return out;
    }

    /** A program ready to run in a fresh world: {world, events: generator, interpreter}. */
    function start(tree, spec, options) {
        var world = new World(spec);
        var interpreter;
        var table = commands(world, function (event) { interpreter.emit(event); });
        // A level gives input() its lines; without them (the workshop) input() asks on the page.
        var input = options && options.input !== undefined ? options.input : spec && spec.input;
        interpreter = new interp.Interpreter({
            commands: table, globals: (spec && spec.vars) || {}, random: options && options.random, input: input
        });
        // Variables a level gave under their first, Russian names: old solutions still find them.
        var legacy = (spec && spec.legacy) || {};
        Object.keys(legacy).forEach(function (old) {
            if (interpreter.globals.has(legacy[old])) interpreter.globals.set(old, interpreter.globals.get(legacy[old]));
        });
        return {world: world, interpreter: interpreter, events: interpreter.run(tree)};
    }

    /** Runs a program to the end without showing it: {world, output, error}. */
    function simulate(source, spec, options) {
        var tree;
        try {
            tree = typeof source === 'string' ? interp.parse(source) : source;
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            return {world: new World(spec), output: '', error: error};
        }
        var run = start(tree, spec, {random: options && options.random, input: (spec && spec.input) || []});
        var failure = null;
        try {
            while (!run.events.next().done) { /* nothing to show */ }
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            failure = error;
        }
        return {world: run.world, output: run.interpreter.output, error: failure};
    }

    // ---------------------------------------------------------------- checks

    function lines(output) {
        var list = output.split('\n').map(function (l) { return l.replace(/\s+$/, ''); });
        while (list.length && !list[list.length - 1]) list.pop();
        return list.join('\n');
    }

    /** Points along every drawn line, so that the order and the splitting of lines do not matter. */
    function points(segments) {
        var out = [];
        segments.forEach(function (s) {
            var length = Math.sqrt(Math.pow(s[2] - s[0], 2) + Math.pow(s[3] - s[1], 2));
            var steps = Math.max(1, Math.ceil(length / 0.25));
            for (var i = 0; i <= steps; i++) {
                out.push([s[0] + (s[2] - s[0]) * i / steps, s[1] + (s[3] - s[1]) * i / steps]);
            }
        });
        return out;
    }

    function distanceToSegments(point, segments) {
        var best = Infinity;
        for (var i = 0; i < segments.length; i++) {
            var s = segments[i], dx = s[2] - s[0], dy = s[3] - s[1], len = dx * dx + dy * dy;
            var t = len ? Math.max(0, Math.min(1, ((point[0] - s[0]) * dx + (point[1] - s[1]) * dy) / len)) : 0;
            var d = Math.pow(point[0] - s[0] - t * dx, 2) + Math.pow(point[1] - s[1] - t * dy, 2);
            if (d < best) best = d;
        }
        return Math.sqrt(best);
    }

    function covers(a, b) {
        return points(a).every(function (p) { return distanceToSegments(p, b) < 0.15; });
    }

    function sameDrawing(a, b) {
        return covers(a, b) && covers(b, a);
    }

    function sorted(list) { return list.map(function (x) { return JSON.stringify(x); }).sort().join(); }

    var CHECKS = {
        flag: function (got) { return got.world.atFlag(); },
        coins: function (got) { return got.world.collected === got.world.coinsTotal; },
        output: function (got, want) { return lines(got.output) === lines(want.output); },
        say: function (got, want) { return got.world.said.join('\n') === want.world.said.join('\n'); },
        trail: function (got, want) { return sameDrawing(got.world.segments, want.world.segments); },
        colors: function (got, want) {
            function names(segments) {
                return sorted(Array.from(new Set(segments.map(function (s) { return s[4]; }))));
            }
            return names(got.world.segments) === names(want.world.segments);
        },
        notes: function (got, want) {
            function pitches(notes) { return notes.map(function (n) { return n[0]; }).join(); }
            return pitches(got.world.notes) === pitches(want.world.notes);
        },
        stamps: function (got, want) {
            function marks(list) {
                return sorted(list.map(function (s) { return [Math.round(s[0]), Math.round(s[1]), s[2]]; }));
            }
            return marks(got.world.stamps) === marks(want.world.stamps);
        }
    };

    /** Every variant of a level: the base with the fields of the variant over it. */
    function variants(level) {
        var base = level.scene || {};
        return (level.variants || [{}]).map(function (extra) {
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

    /**
     * Runs the code on every variant of the level and compares with the reference solution.
     * Returns {ok, stars} or {ok: false, why, variant, error}; why is 'error', 'require' or a check name.
     */
    function check(level, code, solution) {
        var tree, info;
        try {
            tree = interp.parse(code);
            info = interp.analyze(tree);
        } catch (error) {
            if (!(error instanceof PyError)) throw error;
            return {ok: false, why: 'error', variant: 0, error: error};
        }
        var specs = variants(level);
        for (var i = 0; i < specs.length; i++) {
            var got = simulate(tree, specs[i]);
            if (got.error) return {ok: false, why: 'error', variant: i, error: got.error};
            var want = simulate(solution, specs[i]);
            for (var k = 0; k < level.check.length; k++) {
                if (!CHECKS[level.check[k]](got, want)) return {ok: false, why: level.check[k], variant: i};
            }
        }
        var missing = (level.require || []).filter(function (name) { return !info.uses[name]; });
        if (missing.length) return {ok: false, why: 'require', variant: 0, missing: missing};
        var banned = (level.forbid || []).filter(function (name) { return info.calls[name]; });
        if (banned.length) return {ok: false, why: 'forbid', variant: 0, missing: banned};
        var par = level.par || interp.analyze(interp.parse(solution)).size;
        return {ok: true, stars: stars(info.size, par), size: info.size, par: par};
    }

    var api = {
        World: World, commands: commands, start: start, simulate: simulate, check: check, variants: variants,
        stars: stars, COLORS: COLORS, NOTES: NOTES, STAMPS: STAMPS, HEROES: HEROES, BACKGROUNDS: BACKGROUNDS,
        ALIASES: ALIASES, CHECKS: CHECKS
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.PyLand.world = api;
})(this);
