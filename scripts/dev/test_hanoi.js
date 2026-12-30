/* Tests of «Ханойская башня» (resources/games/hanoi/core.js): the rules of every variant, the fewest moves against a
 * full search, hints, the run and the check of Python programs, and the levels of judge/utils/hanoi.py.
 *
 *     node scripts/dev/test_hanoi.js
 */
'use strict';

const assert = require('assert');
const path = require('path');
const test = require('node:test');
const {execFileSync} = require('child_process');

const root = path.join(__dirname, '..', '..');
const core = require(path.join(root, 'resources', 'games', 'hanoi', 'core.js'));

function loadLevels() {
    const code = 'import sys, json; sys.path.insert(0, "judge/utils"); import hanoi; ' +
        'json.dump({"variants": hanoi.VARIANTS, "levels": hanoi.LEVELS}, sys.stdout)';
    const names = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];
    let failure = null;
    for (const python of [process.env.PYTHON, ...names].filter(Boolean)) {
        try {
            return JSON.parse(execFileSync(python, ['-B', '-c', code], {cwd: root, encoding: 'utf8'}));
        } catch (error) {
            failure = error;
        }
    }
    throw failure;
}

const {variants: VARIANTS, levels: LEVELS} = loadLevels();

const SOLUTIONS = {
classic: `def hanoi(k, a, b, c):
    if k == 0:
        return
    hanoi(k - 1, a, c, b)
    move(a, c)
    hanoi(k - 1, b, a, c)

hanoi(n, "A", "B", "C")
`,
adjacent: `def go(k, a, c):
    if k == 0:
        return
    go(k - 1, a, c)
    move(a, "B")
    go(k - 1, c, a)
    move("B", c)
    go(k - 1, a, c)

go(n, "A", "C")
`,
cyclic: `def nxt(r):
    return rods[(rods.index(r) + 1) % 3]

def one(k, a):
    if k == 0:
        return
    two(k - 1, a)
    move(a, nxt(a))
    two(k - 1, nxt(nxt(a)))

def two(k, a):
    if k == 0:
        return
    two(k - 1, a)
    move(a, nxt(a))
    one(k - 1, nxt(nxt(a)))
    move(nxt(a), nxt(nxt(a)))
    two(k - 1, a)

two(n, "A")
`,
four: `f = [0]
split = [0]
for k in range(1, n + 2):
    best, where = None, 0
    for m in range(k):
        cost = 2 * f[m] + 2 ** (k - m) - 1
        if best is None or cost < best:
            best, where = cost, m
    f.append(best)
    split.append(where)

def h3(k, a, b, c):
    if k == 0:
        return
    h3(k - 1, a, c, b)
    move(a, c)
    h3(k - 1, b, a, c)

def h4(k, a, b, c, d):
    if k == 0:
        return
    m = split[k]
    h4(m, a, c, d, b)
    h3(k - m, a, c, d)
    h4(m, b, a, c, d)

h4(n, "A", "B", "C", "D")
`,
shuffled: `def where(d):
    for r in rods:
        if d in tower(r):
            return r

def other(x, y):
    for r in rods:
        if r != x and r != y:
            return r

def hanoi(k, a, b, c):
    if k == 0:
        return
    hanoi(k - 1, a, c, b)
    move(a, c)
    hanoi(k - 1, b, a, c)

def gather(k, t):
    if k == 0:
        return
    a = where(k)
    if a == t:
        gather(k - 1, t)
        return
    o = other(a, t)
    gather(k - 1, o)
    move(a, t)
    hanoi(k - 1, o, a, t)

gather(n, "C")
`,
bicolor: `dest = {"red": "B", "blue": "C"}

def other(x, y):
    for r in rods:
        if r != x and r != y:
            return r

def dmove(k, x, y):
    if k == 0:
        return
    z = other(x, y)
    dmove(k - 1, x, z)
    move(x, y)
    move(x, y)
    dmove(k - 1, z, y)

def place(k, s):
    if k == 0:
        return
    c = colors(s)
    low = c[len(c) - 2 * k]
    up = c[len(c) - 2 * k + 1]
    t, u = dest[up], dest[low]
    if s == u:
        x = other(s, t)
        dmove(k - 1, s, x)
        move(s, t)
        place(k - 1, x)
    elif s == t:
        x = other(s, u)
        dmove(k - 1, s, u)
        move(s, x)
        dmove(k - 1, u, x)
        move(s, u)
        dmove(k - 1, x, u)
        move(x, s)
        place(k - 1, u)
    else:
        dmove(k - 1, s, u)
        move(s, t)
        dmove(k - 1, u, t)
        move(s, u)
        place(k - 1, t)

place(n, "A")
`};

function searched(s, state) { return core.distances(s).get(core.key(state)); }

test('every variant of the server is known here, with the same rods', () => {
    assert.deepStrictEqual(VARIANTS.map((v) => v.key).sort(), Object.keys(core.VARIANTS).sort());
    VARIANTS.forEach((v) => assert.strictEqual(core.VARIANTS[v.key].rods, v.rods, v.key));
    assert.strictEqual(new Set(LEVELS.map((l) => l.id)).size, LEVELS.length);
});

test('the formulas give the same fewest moves as a full search', () => {
    const limits = {classic: 7, adjacent: 6, cyclic: 6, four: 7, shuffled: 6, bicolor: 4};
    Object.keys(limits).forEach((variant) => {
        for (let n = 1; n <= limits[variant]; n++) {
            const s = core.spec(variant, n);
            assert.strictEqual(core.optimal(s, core.tower(s)), searched(s, core.tower(s)), variant + ' ' + n);
        }
    });
    assert.deepStrictEqual([1, 2, 3, 4, 5, 6, 7, 8].map(core.frameStewart), [1, 3, 5, 9, 13, 17, 25, 33]);
    assert.deepStrictEqual([1, 2, 3, 4].map((n) => core.cyclic(n).q), [1, 5, 15, 43]);
    assert.deepStrictEqual([1, 2, 3, 4].map((n) => core.cyclic(n).r), [2, 7, 21, 59]);
    // Any scattering of three free rods: the short count is the search.
    const s = core.spec('shuffled', 6), rand = core.random(7);
    for (let i = 0; i < 40; i++) {
        const start = core.scattered(s, rand);
        assert.strictEqual(core.optimal(s, start), searched(s, start));
    }
});

test('the fewest moves of every level are the ones of the server', () => {
    LEVELS.forEach((level) => {
        const s = core.spec(level.variant, level.n);
        assert.strictEqual(level.rods, s.rods, level.id);
        assert.strictEqual(core.optimal(s, level.start), level.par, level.id);
        assert.ok(!core.solved(s, level.start), level.id);
        const disks = level.start.flat().sort((a, b) => a - b);
        assert.deepStrictEqual(disks, Array.from({length: s.disks}, (_, i) => i + 1), level.id);
        level.start.forEach((rod) => rod.forEach((d, i) => {
            if (i) assert.ok(core.size(s, rod[i - 1]) >= core.size(s, d), level.id + ' legal start');
        }));
        if (level.variant !== 'four' || level.n <= 7) assert.strictEqual(searched(s, level.start), level.par, level.id);
    });
});

test('the rules of the moves', () => {
    const classic = core.spec('classic', 3);
    let state = core.tower(classic);
    assert.strictEqual(core.why(classic, state, 0, 0), 'same');
    assert.strictEqual(core.why(classic, state, 1, 2), 'empty');
    assert.strictEqual(core.why(classic, state, 0, 2), null);
    core.apply(state, 0, 2);
    assert.strictEqual(core.why(classic, state, 0, 2), 'size');
    const line = core.spec('adjacent', 2);
    state = core.tower(line);
    assert.strictEqual(core.why(line, state, 0, 2), 'link');
    assert.strictEqual(core.why(line, state, 0, 1), null);
    const ring = core.spec('cyclic', 2);
    state = core.tower(ring);
    assert.strictEqual(core.why(ring, state, 0, 2), 'link');
    assert.strictEqual(core.why(ring, core.apply(state, 0, 1), 1, 0), 'link');
    assert.strictEqual(core.why(ring, state, 1, 2), null);
    assert.ok(core.linked(ring, 2, 0));
    const two = core.spec('bicolor', 2);
    state = core.tower(two);
    assert.deepStrictEqual(state[0], [3, 4, 1, 2]);
    core.apply(state, 0, 1);
    core.apply(state, 0, 2);
    // Disks of one size may lie on each other.
    assert.strictEqual(core.why(two, state, 2, 1), null);
    assert.strictEqual(core.color(two, 3), 'red');
    assert.strictEqual(core.color(two, 4), 'blue');
    assert.deepStrictEqual(core.goalState(two), [[], [3, 1], [4, 2]]);
});

test('hints lead to the goal in the fewest moves from the start of every level and from the middle', () => {
    LEVELS.forEach((level) => {
        const s = core.spec(level.variant, level.n);
        let state = core.clone(level.start), count = 0;
        while (!core.solved(s, state)) {
            const move = core.hint(s, state);
            assert.ok(move, level.id);
            assert.strictEqual(core.why(s, state, move[0], move[1]), null, level.id);
            core.apply(state, move[0], move[1]);
            assert.ok(++count <= level.par, level.id);
        }
        assert.strictEqual(count, level.par, level.id);
        assert.strictEqual(core.hint(s, state), null);
    });
    // After some random legal moves the hint still finds the shortest way.
    const s = core.spec('cyclic', 4), rand = core.random(3);
    let state = core.tower(s);
    for (let i = 0; i < 25; i++) {
        const moves = core.neighbours(s, state, false);
        const m = moves[Math.floor(rand() * moves.length)];
        core.apply(state, m[0], m[1]);
    }
    let left = searched(s, state);
    while (left) {
        const m = core.hint(s, state);
        core.apply(state, m[0], m[1]);
        assert.strictEqual(searched(s, state), --left);
    }
});

test('a recursive program solves every level with every other start', () => {
    LEVELS.forEach((level) => {
        const result = core.check(level, SOLUTIONS[level.variant], 'ru');
        assert.ok(result.ok, level.id + ': ' + result.message);
        assert.strictEqual(result.stars, level.variant === 'bicolor' ? 2 : 3, level.id);
        assert.strictEqual(result.moves, result.run.events.filter((e) => e.type === 'move').length);
        if (level.variant !== 'bicolor') assert.strictEqual(result.moves, level.par, level.id);
    });
});

const classic3 = () => LEVELS.find((l) => l.id === 'classic-3');

test('programs that do not solve the level say why', () => {
    const level = classic3();
    const listed = 'for a, b in [("A","C"),("A","B"),("C","B"),("A","C"),("B","A"),("B","C"),("A","C")]:\n' +
        '    move(a, b)\n';
    let result = core.check(level, listed, 'ru');
    assert.strictEqual(result.run.solved, true);
    assert.strictEqual(result.ok, false);
    assert.strictEqual(result.message, 'С 2 дисками башня не собрана: На стержне A нет дисков');
    result = core.check(level, 'move("A", "C")\nmove("A", "C")\n', 'ru');
    assert.strictEqual(result.message, 'Нельзя класть больший диск на меньший');
    assert.strictEqual(result.run.error.line, 2);
    assert.strictEqual(result.run.events.length, 1);
    assert.strictEqual(core.check(level, 'move("A", "E")\n', 'ru').message, 'Нет стержня «E». Есть: A, B, C');
    assert.strictEqual(core.check(level, 'move("B", "C")\n', 'ru').message, 'На стержне B нет дисков');
    assert.strictEqual(core.check(level, 'move("A")\n', 'ru').message, 'move: нужны два стержня, например move("A", "C")');
    assert.strictEqual(core.check(level, 'move("A", "B")\n', 'ru').message, 'Башня не собрана');
    assert.strictEqual(core.check(level, 'move("a", "c ")\n', 'ky').message, 'Мунара чогултулган жок');
    result = core.check(level, 'while True:\n    move("A", "B")\n    move("B", "A")\n', 'ru');
    assert.strictEqual(result.message, 'Слишком много ходов');
    assert.strictEqual(result.run.moves, core.MAX_MOVES + 1);
    assert.match(core.check(level, 'while True:\n    pass\n', 'ru').message, /слишком долго/);
    assert.match(core.check(level, 'move("A", "C"\n', 'ru').message, /./);
    const ring = LEVELS.find((l) => l.id === 'cyclic-2');
    assert.strictEqual(core.check(ring, 'move("A", "C")\n', 'ky').message, 'Мындай жүрүүгө болбойт: A → C');
    const shuffled = LEVELS.find((l) => l.id === 'shuffled-4');
    assert.strictEqual(core.check(shuffled, SOLUTIONS.classic, 'ru').ok, false);
    assert.strictEqual(core.check(LEVELS.find((l) => l.id === 'classic-4'), 'print(colors("A"))\n', 'ru').run.error.line, 1);
});

test('a longer solution gets fewer stars, prints come in order with the moves', () => {
    const level = classic3();
    const slow = 'move("A", "B")\nmove("B", "C")\nmove("C", "A")\n' + SOLUTIONS.classic;
    const longer = core.check(level, 'if n == 3:\n' + slow.split('\n').slice(0, 3).map((l) => '    ' + l).join('\n') +
                              '\n' + SOLUTIONS.classic, 'ru');
    assert.strictEqual(longer.ok, true);
    assert.strictEqual(longer.moves, 10);
    assert.strictEqual(longer.stars, 2);
    assert.strictEqual(core.starsFor(7, 7), 3);
    assert.strictEqual(core.starsFor(11, 7), 2);
    assert.strictEqual(core.starsFor(12, 7), 1);
    assert.strictEqual(core.starsFor(2, 1), 2);
    const shown = core.run(core.spec('classic', 1), [[1], [], []], 'print(tower("A"))\nmove("A", "C")\nprint(tower("C"), n, rods)\n', 'ru');
    assert.deepStrictEqual(shown.events.map((e) => e.type), ['print', 'move', 'print']);
    assert.strictEqual(shown.events[2].text, '[1] 1 [\'A\', \'B\', \'C\']\n');
    assert.strictEqual(shown.solved, true);
});

test('the other starts of a level are fixed, and none is solved already', () => {
    LEVELS.forEach((level) => {
        const a = core.variantsOf(level), b = core.variantsOf(level);
        assert.deepStrictEqual(a.map((v) => v.start), b.map((v) => v.start), level.id);
        a.forEach((v) => assert.ok(!core.solved(v.spec, v.start), level.id));
        assert.ok(a.length >= 1, level.id);
    });
});

test('the board fits the disks, and the better of two results is kept', () => {
    LEVELS.forEach((level) => {
        const s = core.spec(level.variant, level.n), g = core.geometry(s);
        for (let d = 1; d <= s.disks; d++) assert.ok(g.w(d) <= g.col - 10 && g.w(d) >= 30);
        assert.ok(g.y(s.disks - 1) > g.lift + 20, level.id);
        for (let r = 0; r < s.rods; r++) assert.strictEqual(g.rodAt(g.x(r)), r);
        assert.strictEqual(g.rodAt(-50), 0);
        assert.strictEqual(g.rodAt(g.width + 50), s.rods - 1);
    });
    const a = {level: 'x', stars: 2, moves: 10, code: 'move()'}, b = {level: 'x', stars: 3, moves: 7, code: ''};
    assert.deepStrictEqual(core.better(a, b), {level: 'x', stars: 3, moves: 7, code: 'move()'});
    assert.deepStrictEqual(core.better(b, {level: 'x', stars: 3, moves: 9, code: 'z'}), {level: 'x', stars: 3, moves: 7, code: 'z'});
    assert.deepStrictEqual(core.better(undefined, a), a);
});
