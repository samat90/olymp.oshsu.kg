/* Tests of «Код Вселенной»: the model, the additions to the interpreter and every mission.
 *
 *     node scripts/dev/test_cosmos.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const {execFileSync} = require('child_process');

const root = path.join(__dirname, '..', '..');
const world = require(path.join(root, 'resources', 'games', 'cosmos', 'world.js'));
const interp = require(path.join(root, 'resources', 'games', 'pyland', 'interp.js'));
const Astronomy = world.Astronomy;
const dataDir = path.join(root, 'resources', 'games', 'cosmos', 'data');

function python(code) {
    // On Windows "python3" is only a stub that opens the store, so "python" is tried there first.
    const names = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];
    let failure = null;
    for (const name of [process.env.PYTHON, ...names].filter(Boolean)) {
        try {
            return execFileSync(name, ['-B', '-c', code], {cwd: root, encoding: 'utf8', maxBuffer: 64 << 20});
        } catch (error) {
            failure = failure || error;
        }
    }
    throw failure;
}

function loadMissions() {
    return JSON.parse(python('import sys, json; sys.path.insert(0, "judge/utils"); import cosmos; ' +
                             'json.dump({"levels": cosmos.LEVELS, "missions": cosmos.MISSIONS}, sys.stdout)'));
}

/** The data files as the page gives them to setCatalog. */
function loadCatalog() {
    const catalog = {};
    for (const file of fs.readdirSync(dataDir)) {
        if (file.endsWith('.json') && file !== 'texts.json') {
            const name = file.replace(/\.json$/, '').replace('.idx', 'Idx');
            catalog[name] = JSON.parse(fs.readFileSync(path.join(dataDir, file), 'utf8'));
        }
    }
    const bin = path.join(dataDir, 'stars.bin');
    if (fs.existsSync(bin)) {
        const bytes = fs.readFileSync(bin);
        catalog.stars = new Float32Array(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length));
    }
    return catalog;
}

const data = loadMissions();
const catalog = loadCatalog();
world.setCatalog(catalog);

function run(code, spec, options) {
    return world.simulate(code, spec || {date: '2027-01-01 00:00'}, options);
}

function output(code, spec) {
    const result = run(code, spec);
    assert.strictEqual(result.error, null, result.error && result.error.message);
    return result.output;
}

function value(code, spec) {
    return Number(output('print(' + code + ')', spec));
}

test('the math module knows atan2, asin, acos, atan, exp and logarithms', () => {
    assert.strictEqual(output('import math\nprint(math.atan2(1, -1), math.asin(1), math.acos(1), math.atan(1))'),
                       '2.356194490192345 1.5707963267948966 0.0 0.7853981633974483\n');
    assert.strictEqual(output('import math\nprint(math.exp(0), math.log(math.e), math.log(8, 2), math.log10(1000))'),
                       '1.0 1.0 3.0 3.0\n');
    const failure = run('import math\ntry:\n    math.log(0)\nexcept ValueError:\n    print("ok")');
    assert.strictEqual(failure.output, 'ok\n');
    assert.ok(run('import math\nprint(math.asin(2))').error);
});

test('format specs e, g, % and thousands separators follow Python', () => {
    assert.strictEqual(output('print(f"{1234567.891:,.2f} {0.000123:.2e} {123456789:.3g} {0.5:.1%} {1234567:,}")'),
                       '1,234,567.89 1.23e-04 1.23e+08 50.0% 1,234,567\n');
    assert.strictEqual(output('print(f"{2.5:.3g} {0.00001234:g} {1e20:g} {7:5d}|", "{:.1e}".format(15000))'),
                       '2.5 1.234e-05 1e+20     7| 1.5e+04\n');
    assert.ok(run('print(f"{3:q}")').error);
});

test('scene commands take Python values and keywords and give objects with attributes', () => {
    const calls = [];
    const machine = new interp.Interpreter({
        rawCommands: {
            make: (args, kwargs) => {
                calls.push([args.length, Object.keys(kwargs)]);
                return interp.kit.makeObject('Thing', {x: interp.kit.float(1.5), name: 'a', items: [1, 2]},
                                             {twice: (a) => interp.kit.toNum(a[0]) * 2}, () => '<thing a>');
            }
        }
    });
    const events = machine.run(interp.parse('t = make([1], size=2)\nprint(t, t.x, t.name, t.items, t.twice(4))\n' +
                                            't.x = 3\nprint(t.x, type(t).__name__, hasattr(t, "y"))'));
    while (!events.next().done) { /* run to the end */ }
    assert.deepStrictEqual(calls, [[1, ['size']]]);
    assert.strictEqual(machine.output, '<thing a> 1.5 a [1, 2] 8\n3 Thing False\n');
});

test('bodies of every level: positions, distances and units', () => {
    const moon = value('body("Moon").distance');
    assert.ok(moon > 356000 && moon < 407000, moon);
    for (const day of ['2027-02-01', '2027-05-17', '2028-08-30']) {
        const d = value('body("Луна").distance', {date: day + ' 00:00'});
        assert.ok(d > 356000 && d < 407000, day + ': ' + d);
    }
    assert.ok(Math.abs(value('body("Sirius").distance') - 8.6) < 0.05);
    assert.ok(Math.abs(value('body("Сириус").distance_to(body("Sun"))') - 8.6) < 0.05);
    assert.ok(Math.abs(value('body("Alpha Centauri A").distance_to(body("Proxima Centauri"))') - 0.21) < 0.03);
    const sun = value('body("Sun").distance');
    assert.ok(sun > 1.47e8 && sun < 1.53e8, sun);
    assert.ok(Math.abs(value('body("Mars").period') - 686.98) < 0.01);
    assert.ok(Math.abs(value('body("Andromeda").distance') / 1e6 - 2.54) < 0.1);
    assert.ok(value('body("Virgo Cluster").distance') > 4e7);
    assert.ok(value('body("Ceres").distance') > 1e8);
    assert.ok(value('body("Titan").distance') > 1e9);
    assert.ok(value('len(bodies("star"))') > 1000);
    assert.strictEqual(value('len(bodies("planet"))'), 8);
    assert.match(output('print(body("Mars"), body("Mars").kind, body("Ай").name)'),
                 /^<Mars: planet, .* km> planet Moon/);
    assert.strictEqual(output('try:\n    body("Нибиру")\nexcept ValueError:\n    print("нет")'), 'нет\n');
});

test('the clock, the phase of the Moon and the sky of Osh', () => {
    assert.strictEqual(output('print(date())\nwait(1.5)\nprint(date())\nset_date("2030-06-01 12:00")\nprint(date())'),
                       '2027-01-01 00:00\n2027-01-02 12:00\n2030-06-01 12:00\n');
    const moment = Astronomy.SearchMoonPhase(180, Astronomy.MakeTime(new Date(Date.UTC(2027, 0, 1))), 40);
    const when = world.dateText(moment.date.getTime());
    const full = output('print(phase(), phase_angle())', {date: when}).split(' ').map(Number);
    assert.ok(full[0] > 0.999 && Math.abs(full[1] - 180) < 1, full.join());
    // The Sun is high at noon in June and under the horizon at midnight.
    assert.ok(value('altitude("Sun")', {date: '2027-06-21 13:10'}) > 70);
    assert.ok(value('altitude("Sun")', {date: '2027-06-21 01:00'}) < 0);
    const sizes = output('print(round(size("Sun"), 2), round(size("Moon"), 2))').split(' ').map(Number);
    assert.ok(sizes[0] > 0.52 && sizes[0] < 0.55 && sizes[1] > 0.48 && sizes[1] < 0.57, sizes.join());
    assert.ok(value('angle("Sun", "Moon")', {date: '2030-06-01 12:00'}) < 0.4);
    assert.strictEqual(output('print(next_eclipse("2029-01-01"))'), '2030-06-01 12:02\n');
});

test('eclipses found by the mission are the real ones (Astronomy.SearchLocalSolarEclipse)', () => {
    const osh = new Astronomy.Observer(40.53, 72.80, 1000);
    const mission = data.missions.find((m) => m.id === '1-6');
    world.variants(mission).forEach((spec) => {
        const got = world.simulate(mission.solution, spec, {maxSteps: mission.steps});
        assert.strictEqual(got.error, null, got.error && got.error.message);
        const from = Astronomy.MakeTime(new Date(world.parseDate(spec.date)));
        const eclipse = Astronomy.SearchLocalSolarEclipse(from, osh);
        const peak = world.dateText(eclipse.peak.time.date.getTime());
        assert.strictEqual(got.output.slice(0, 10), peak.slice(0, 10), spec.date);
        assert.ok(eclipse.peak.altitude > 0);
    });
});

test('a launch is deterministic and follows the physics', () => {
    const t0 = world.parseDate('2027-01-01 00:00');
    const a = world.fly(t0, 10.8, 45, 400, null), b = world.fly(t0, 10.8, 45, 400, null);
    assert.deepStrictEqual(a, b);
    const circle = Math.sqrt(world.CONSTANTS.G * world.CONSTANTS.M_EARTH / (6371 + 400));
    const low = world.fly(t0, circle, 0, 400, null);
    assert.ok(!low.crashed && !low.escaped && low.orbits === 3, JSON.stringify(low.orbits));
    assert.ok(Math.abs(low.min_height - 400) < 2 && Math.abs(low.max_height - 400) < 2);
    assert.ok(Math.abs(low.period - 92.4) < 0.2);
    assert.ok(world.fly(t0, 7.0, 0, 400, null).crashed);
    assert.ok(world.fly(t0, 11.5, 0, 400, null).escaped);
    const result = run('s = launch(7.67)\nprint(s.orbits, s.crashed, s.escaped, s.returned)');
    assert.strictEqual(result.output, '3 False False False\n');
    const event = result.events.find((e) => e.type === 'launch');
    assert.ok(event.path.length > 10 && event.path.length <= 1501 && event.path[0].length === 3);
    assert.strictEqual(event.path.length, event.times.length);
    assert.strictEqual(event.path.length, event.moon.length);
});

test('own bodies move by gravity', () => {
    const code = 'add_body("Earth2", M_EARTH, 0, 0)\nadd_body("sat", 1000, 42164, 0, 0, 3.0746)\nsimulate(0.99727)\n' +
        's = body("sat")\nprint(round(s.x), round(s.y))';
    const result = run(code);
    const [x, y] = result.output.trim().split(' ').map(Number);
    assert.ok(Math.abs(x - 42164) < 60 && Math.abs(y) < 300, result.output);
    assert.strictEqual(result.events.find((e) => e.type === 'sim').bodies.length, 2);
});

test('events: drawings, camera and a cap on their number', () => {
    const result = run('point(1, 2, color="red")\nline(0, 0, 1, 1)\npath([(0, 0), (1, 2, 3)], color="синий")\n' +
                       'label(1, 1, "A")\nlook_at("Mars")\nzoom(2)\nhighlight("Sirius")\nobserver("Sirius")\n' +
                       'clear()\n' +
                       'for i in range(20000):\n    wait(0.01)\nprint("end")', null, {maxSteps: 100000});
    assert.strictEqual(result.error, null, result.error && result.error.message);
    const types = result.events.map((e) => e.type);
    ['point', 'line', 'path', 'label', 'look', 'zoom', 'highlight', 'observer', 'clear', 'wait', 'print']
        .forEach((t) => assert.ok(types.includes(t), t));
    assert.ok(result.events.length <= 4000);
    assert.ok(result.events.every((e) => typeof e.line === 'number'));
    const waits = result.events.filter((e) => e.type === 'wait');
    assert.ok(Math.abs(waits[waits.length - 1].to - world.parseDate('2027-01-01 00:00') - 200 * 86400000) < 1000);
    assert.strictEqual(result.events.find((e) => e.type === 'point').color, world.COLORS.red);
    assert.ok(run('point(0, 0, color="пурпур")').error);
});

test('every mission: the reference solution passes all its variants', () => {
    assert.strictEqual(data.missions.length, 37);
    const ids = data.missions.map((m) => m.id);
    assert.strictEqual(new Set(ids).size, 37);
    for (const mission of data.missions) {
        const started = Date.now();
        const result = world.check(mission, mission.solution, mission.solution);
        assert.ok(result.ok, mission.id + ': ' + JSON.stringify(result) + (result.error ? result.error.message : ''));
        assert.strictEqual(result.stars, 3, mission.id);
        assert.ok(Date.now() - started < 8000, mission.id + ' is too slow');
        assert.ok(mission.hints.length >= 1 && mission.hints.length <= 3, mission.id);
        ['ru', 'ky'].forEach((lang) => {
            assert.ok(mission.title[lang] && mission.goal[lang], mission.id + ' ' + lang);
        });
    }
});

test('variants of a mission give different answers, so a printed answer does not pass', () => {
    for (const mission of data.missions) {
        const specs = world.variants(mission);
        if (specs.length < 2) continue;
        const runs = specs.map((spec) => world.simulate(mission.solution, spec, {maxSteps: mission.steps}));
        const what = (got) => JSON.stringify([got.output, got.world.drawn, got.world.highlights, got.world.satellites]);
        assert.strictEqual(new Set(runs.map(what)).size, runs.length, mission.id);
    }
});

test('wrong programs fail', () => {
    const byId = (id) => data.missions.find((m) => m.id === id);
    const fails = (id, code, why) => {
        const result = world.check(byId(id), code, byId(id).solution);
        assert.strictEqual(result.ok, false, id + ': ' + code);
        if (why) assert.strictEqual(result.why, why, id);
    };
    fails('1-1', 'print(1.3)', 'numbers');
    fails('1-1', 'print(round(body("Moon").distance / C, 2)', 'error');
    fails('1-3', 'import math\nv = math.sqrt(G * M_EARTH / R_EARTH)\nprint(round(v, 2))\nlaunch(v, height=height)');
    fails('1-3', 'import math\nr = R_EARTH + height\nv = math.sqrt(G * M_EARTH / r)\nprint(round(v, 2))\nlaunch(v)');
    fails('1-6', 'print(next_eclipse(date()))', 'forbid');
    fails('1-7', 'launch(10.8, 45)', 'orbit');
    fails('2-3', 'for i in range(0, days, 10):\n    p = body(planet)\n    point(p.x, p.y, color="red")\n    wait(10)',
          'drawing');
    fails('2-3', 'for i in range(0, days, 5):\n    p = body(planet)\n    point(p.x, p.y)\n    wait(5)', 'drawing');
    fails('3-2', 'stars = sorted(bodies("star"), key=lambda s: s.distance)\nfor s in stars[:n]:\n' +
          '    print(s.name, s.distance)', 'highlight');
    fails('3-5', 'print(2.63, 60.8)\nobserver(star)\nhighlight("Sun")');
    fails('4-4', 'import random\nfor i in range(2000):\n' +
          '    point((random.random() - 0.5) * 80000, (random.random() - 0.5) * 80000, color="lightblue")', 'shape');
    fails('5-1', 'print(1)', 'output');
    fails('6-2', 'print(13.97)', 'numbers');
    fails('2-1', 'age = float(input())\nfor p in bodies("planet"):\n' +
          '    print(p.name, round(age * 365.25 / p.period, 1))', 'require');
});

test('the shape check accepts the same random galaxy with other random numbers', () => {
    const mission = data.missions.find((m) => m.id === '4-4');
    let state = 12345;
    const other = () => {
        state = (state * 1103515245 + 12345) % 2147483648;
        return state / 2147483648;
    };
    const a = world.simulate(mission.solution, {}, {maxSteps: mission.steps, random: other});
    const b = world.simulate(mission.solution, {}, {maxSteps: mission.steps});
    assert.ok(world.CHECKS.shape(a, b, mission));
});

test('PyLand still passes its own tests', () => {
    execFileSync(process.execPath, [path.join(__dirname, 'test_pyland.js')], {cwd: root, encoding: 'utf8'});
});
