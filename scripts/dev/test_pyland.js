/* Tests of the PyLand game: the interpreter, the world, the blocks and every level.
 *
 *     node scripts/dev/test_pyland.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');
const {execFileSync} = require('child_process');

const root = path.join(__dirname, '..', '..');
const game = (name) => require(path.join(root, 'resources', 'games', 'pyland', name));
const interp = game('interp.js');
const world = game('world.js');
const blocks = game('blocks.js');
const palette = game('palette.js');

function loadLevels() {
    const code = 'import sys, json; sys.path.insert(0, "judge/utils"); import pyland; ' +
        'json.dump({"worlds": pyland.WORLDS, "levels": pyland.LEVELS}, sys.stdout)';
    // On Windows "python3" is only a stub that opens the store, so "python" is tried there first.
    const names = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];
    let failure = null;
    for (const python of [process.env.PYTHON, ...names].filter(Boolean)) {
        try {
            return JSON.parse(execFileSync(python, ['-B', '-c', code], {cwd: root, encoding: 'utf8'}));
        } catch (error) {
            failure = failure || error;
        }
    }
    throw failure;
}

function run(code, spec) {
    return world.simulate(code, spec || {});
}

function output(code, spec) {
    const result = run(code, spec);
    assert.strictEqual(result.error, null, result.error && result.error.message);
    return result.output;
}

function errorOf(code, spec) {
    const result = run(code, spec);
    assert.ok(result.error, 'an error was expected: ' + code);
    return result.error;
}

test('arithmetic follows Python', () => {
    assert.strictEqual(output('print(7 / 2, 7 // 2, 7 % 2, -7 // 2, -7 % 3, 2 ** 10)'),
                       '3.5 3 1 -4 2 1024\n');
    assert.strictEqual(output('print(4 / 2, 2.0 * 3, 1 + 2.5, int("12") + 1, float("2"), round(2.5), round(7.456, 1))'),
                       '2.0 6.0 3.5 13 2.0 2 7.5\n');
    assert.strictEqual(output('x = 5\nx += 3\nx *= 2\nprint(x, x > 3 and x < 20, 1 < x < 100, not x)'),
                       '16 True True False\n');
});

test('strings, lists, dictionaries and f-strings', () => {
    assert.strictEqual(output('s = "олимпиада"\nprint(s[0], s[-1], s[1:4], s[::-1], len(s), s.upper())'),
                       'о а лим адаипмило 9 ОЛИМПИАДА\n');
    assert.strictEqual(output('a = [3, 1, 2]\na.append(0)\na.sort()\nprint(a, sum(a), max(a), a.pop(), a)'),
                       '[0, 1, 2] 6 3 3 [0, 1, 2]\n');
    assert.strictEqual(output('n = 3\nprint(f"n={n}, {n * n:.2f}, {{}}")'), 'n=3, 9.00, {}\n');
    assert.strictEqual(output('d = {}\nd["a"] = 1\nd["a"] += 1\nfor k, v in d.items():\n    print(k, v, d)'),
                       'a 2 {\'a\': 2}\n');
    assert.strictEqual(output('print([x * x for x in range(5) if x % 2], "-".join(["a", "b"]), "x y".split())'),
                       "[1, 9] a-b ['x', 'y']\n");
    assert.strictEqual(output('print(1, 2, sep="+", end="=")\nprint(3)'), '1+2=3\n');
});

test('loops, branches and functions', () => {
    assert.strictEqual(output('for i in range(10):\n    if i == 2:\n        continue\n    if i == 4:\n' +
                              '        break\n    print(i)'), '0\n1\n3\n');
    assert.strictEqual(output('def f(a, b=2):\n    return a * b\nprint(f(3), f(3, 3), f(b=5, a=1))'), '6 9 5\n');
    assert.strictEqual(output('def fact(n):\n    if n < 2:\n        return 1\n    return n * fact(n - 1)\n' +
                              'print(fact(6))'), '720\n');
    assert.strictEqual(output('count = 0\ndef add():\n    global count\n    count += 1\nadd()\nadd()\nprint(count)'),
                       '2\n');
    assert.strictEqual(output('a, b = 1, 2\na, b = b, a\nprint(a, b)\nif a > 5: print("no")\nelif a == 2: print("yes")'),
                       '2 1\nyes\n');
    assert.strictEqual(output('import random\nfrom random import randint\nx = randint(2, 2)\n' +
                              'print(x, random.choice([7]))'), '2 7\n');
});

test('errors are told in Russian with the line', () => {
    assert.match(errorOf('идит(3)').message, /Может быть, «идти»/);
    assert.match(errorOf('x = 1\nif x = 1:\n    print(x)').message, /==/);
    assert.match(errorOf('for i in range(3)\n    print(i)').message, /двоеточия/);
    assert.match(errorOf('for i in range(3):\nprint(i)').message, /отступ/);
    assert.match(errorOf('print("привет)').message, /кавычки/);
    assert.match(errorOf('print("a" + 1)').message, /str\(/);
    assert.match(errorOf('For i in range(3):\n    идти()').message, /./);
    assert.match(errorOf('print(«да»)').message, /кавычки/);
    assert.strictEqual(errorOf('a = [1]\n\nprint(a[5])').line, 3);
    assert.match(errorOf('print(1 / 0)').message, /ноль/);
    assert.match(errorOf('class A:\n    pass').message, /Классы/);
});

test('endless programs and heavy values stop', () => {
    assert.match(errorOf('while True:\n    pass').message, /бесконечный/);
    assert.match(errorOf('while True:\n    идти()\n    назад()').message, /долго|действий/);
    assert.match(errorOf('def f():\n    f()\nf()').message, /слишком много/);
    assert.ok(errorOf('s = "a"\nwhile True:\n    s = s + s'));
    assert.ok(errorOf('a = [0] * 100000000'));
    assert.ok(errorOf('for i in range(1000000000):\n    pass'));
    assert.ok(errorOf('x = 10\nwhile True:\n    x = x * x'));
    assert.ok(errorOf('x = ' + '('.repeat(500) + '1' + ')'.repeat(500)));
    const started = Date.now();
    output('a = []\na.append(a)\nprint(a)\nprint(a == a)');
    assert.ok(Date.now() - started < 2000);
});

test('the program cannot reach JavaScript', () => {
    // These are PyLand programs, not JavaScript: each must be refused by the interpreter.
    for (const code of ['print(constructor)', 'print(__proto__)', 'print("".constructor)', 'x = [].__proto__',
                        'print({}.__class__)', 'import os', 'eval("1")', 'print(toString)', 'print(window)',
                        'd = {}\nd.__proto__()']) {
        assert.ok(errorOf(code), code);
    }
    assert.strictEqual(output('d = {"__proto__": 1}\nprint(d["__proto__"], len(d))'), '1 1\n');
    assert.strictEqual(output('constructor = 5\nprint(constructor)'), '5\n');
});

test('the world: walking, coins, walls, traps and drawing', () => {
    const spec = {map: ['S*x.#']};
    assert.match(errorOf('идти(2)', spec).message, /Ловушка/);
    assert.match(errorOf('идти()\nпрыгнуть()\nидти()', spec).message, /камень/);
    const done = run('go(1)\ntake()\njump()', spec);
    assert.strictEqual(done.error, null);
    assert.strictEqual(done.world.collected, 1);
    const drawn = run('for i in range(4):\n    идти(2)\n    направо()', {pen: true, start: [1, 1]}).world;
    assert.strictEqual(drawn.segments.length, 8);
    assert.ok(Math.abs(drawn.x - 1) < 0.01 && Math.abs(drawn.y - 1) < 0.01);
});

test('blocks give back the same program', () => {
    const code = 'for i in range(4):\n    идти(2)\n    if монета_здесь():\n        взять()\n    else:\n' +
        '        направо()\nprint("всё")\n';
    assert.strictEqual(blocks.serialize(blocks.parse(code)), code);
    assert.strictEqual(blocks.serialize(blocks.parse('for i in range(2):\n    pass\n')),
                       'for i in range(2):\n    pass\n');
    for (const line of ['for i in range(4):', 'идти(2)', 'if x % 2 == 0:', 'def f(a, b):', 'сумма += x',
                        'print("a", 1)', 'a = [1, 2]', 'нота("до")', '# заметка', 'a(1) + b(2)']) {
        assert.strictEqual(blocks.compose(blocks.describe(line).parts), line);
    }
});

test('blocks can be added, moved and removed', () => {
    let state = blocks.insert('', null, 'for i in range(3):');
    assert.strictEqual(state.code, 'for i in range(3):\n    pass\n');
    state = blocks.insert(state.code, state.path, 'идти()');
    assert.strictEqual(state.code, 'for i in range(3):\n    идти()\n');
    state = blocks.insert(state.code, state.path, 'направо()');
    assert.strictEqual(state.code, 'for i in range(3):\n    идти()\n    направо()\n');
    state = blocks.move(state.code, state.path, 'up');
    assert.strictEqual(state.code, 'for i in range(3):\n    направо()\n    идти()\n');
    state = blocks.move(state.code, state.path, 'out');
    assert.strictEqual(state.code, 'for i in range(3):\n    идти()\nнаправо()\n');
    state = blocks.move(state.code, state.path, 'in');
    assert.strictEqual(state.code, 'for i in range(3):\n    идти()\n    направо()\n');
    state = blocks.remove(state.code, [0]);
    assert.strictEqual(state.code, '');
    const branches = 'if a:\n    b()\nelse:\n    c()\nd()\n';
    assert.strictEqual(blocks.move(branches, [0], 'down').code, 'd()\nif a:\n    b()\nelse:\n    c()\n');
    assert.strictEqual(blocks.drop(branches, [2], [0], 'before').code, 'd()\nif a:\n    b()\nelse:\n    c()\n');
    assert.strictEqual(blocks.drop(branches, [0], [0, 0], 'after').code, branches);
});

test('one line cannot hang the tab', () => {
    const bombs = [
        't = (1,) * 10000\nfor i in range(30):\n    t = t + t',
        't = (1,)\nfor i in range(40):\n    t = (t, t)\nd = {}\nd[t] = 1',
        'a = [[0] * 100] * 10000\nb = [[0] * 100] * 10000\nfor i in range(100):\n    x = a == b',
        'a = [[0] * 10000 for i in range(10000)]',
        'a = [0] * 10000\nfor i in range(5000):\n    b = a[:]'
    ];
    for (const code of bombs) {
        const started = Date.now();
        assert.ok(errorOf(code), code);
        assert.ok(Date.now() - started < 5000, code);
    }
    assert.strictEqual(output('a = []\nfor i in range(3000):\n    a.append(i)\nprint(len(a), sum(a), 7 in a)'),
                       '3000 4498500 True\n');
});

test('what is not supported is refused, small differences follow Python', () => {
    for (const code of ['print(min([3, 1], key=abs))', 'a = [1]\na.sort(key=len)', 'print("a".upper(1))']) {
        assert.ok(errorOf(code), code);
    }
    assert.strictEqual(output('print(", a, ".strip(", "), f"{7:02}", f"{-7:03d}", 10.0 ** 20, 2.0)'),
                       'a 07 -07 1e+20 2.0\n');
    assert.strictEqual(errorOf('x = f"""a\nb\nc"""\nprint(y)').line, 4);
});

test('blocks keep comments, long strings and brackets as they are', () => {
    for (const code of ['идти(1)  # важно:\nидти(2)\n', 'print("a:  #")\n', 's = """a\n  b:\n\nc"""\nprint(s)\n',
                        'a = [1,\n     2]\nfor x in a:  # по списку\n    print(x)\n']) {
        assert.strictEqual(blocks.serialize(blocks.parse(code)), code);
    }
    assert.strictEqual(blocks.parse('a = 1\n\nb = 2')[1].line, 3);
    assert.strictEqual(blocks.edit(blocks.edit('x = 1\n', [0], 'pass'), [0], 'passw = 1'), 'passw = 1\n');
});

const data = loadLevels();

test('every palette block is valid Python', () => {
    for (const key of Object.keys(palette.BLOCKS)) {
        const code = blocks.insert('', null, palette.BLOCKS[key]).code;
        const probe = /^(elif|else)/.test(code) ? 'if True:\n    pass\n' + code
            : /^return/.test(code) ? 'def f():\n    ' + code : code;
        assert.doesNotThrow(() => interp.parse(probe), key + ': ' + probe);
    }
});

test('there are six worlds of ten levels', () => {
    assert.strictEqual(data.worlds.length, 6);
    assert.strictEqual(data.levels.length, 60);
    assert.strictEqual(new Set(data.levels.map((l) => l.id)).size, 60);
    for (const level of data.levels) {
        assert.ok(/^[1-6]-\d{1,2}$/.test(level.id), level.id);
        assert.ok(level.hints.length >= 1 && level.hints.length <= 2, level.id + ': hints');
        for (const pair of [level.title, level.goal].concat(level.hints)) assert.ok(pair.ru && pair.ky, level.id);
        for (const name of level.check) assert.ok(world.CHECKS[name], level.id + ': check ' + name);
        for (const name of level.blocks) assert.ok(palette.BLOCKS[name], level.id + ': block ' + name);
        for (const spec of world.variants(level)) {
            if (spec.map) assert.ok(spec.map.every((r) => r.length === spec.map[0].length), level.id + ': map');
        }
    }
});

for (const level of data.levels) {
    test('level ' + level.id + ' can be solved and is not solved by doing nothing', () => {
        const solved = world.check(level, level.solution, level.solution);
        assert.ok(solved.ok, level.id + ': ' + JSON.stringify({why: solved.why, variant: solved.variant,
                                                              error: solved.error && solved.error.message}));
        assert.strictEqual(solved.stars, 3);
        assert.ok(!world.check(level, '', level.solution).ok, level.id + ': empty program passes');
        if (level.start) assert.ok(!world.check(level, level.start, level.solution).ok, level.id + ': start passes');
    });
}
