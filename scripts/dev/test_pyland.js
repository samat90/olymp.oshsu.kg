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
game('turtle.js');
game('tk.js');
const examples = game('examples.js');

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
    assert.match(errorOf('with open("a") as f:\n    pass').message, /with/);
    assert.strictEqual(errorOf('print(1 / 0)').kind, 'ZeroDivisionError');
});

test('the hero obeys English commands, and the old names still work', () => {
    const spec = {map: ['S*.x..F']};
    const done = run('move()\ntake()\nmove()\njump()\nmove()\nturn_left()\nturn_right()\nmove()', spec);
    assert.strictEqual(done.error, null, done.error && done.error.message);
    assert.ok(done.world.atFlag() && done.world.collected === 1);
    assert.strictEqual(run('идти()\nвзять()\ngo()\nпрыгнуть()\nright(0)\nleft(0)\nидти()\nидти()', spec).world.atFlag(), true);
    assert.match(errorOf('color("пурпур")').message, /red/);
    assert.ok(run('while not at_flag():\n    if trap_ahead():\n        jump()\n    elif wall_ahead():\n' +
                  '        turn_right()\n    else:\n        move()', spec).world.atFlag());
    // A level renamed its variables; a solution saved with the first names still runs.
    assert.strictEqual(output('print(числа, numbers)', {vars: {numbers: [1]}, legacy: {'числа': 'numbers'}}),
                       '[1] [1]\n');
});

test('classes: __init__, methods, inheritance, super and special methods', () => {
    const code = [
        'class Animal:',
        '    count = 0',
        '    def __init__(self, name):',
        '        self.name = name',
        '        Animal.count += 1',
        '    def sound(self):',
        '        return "..."',
        '    def speak(self):',
        '        return f"{self.name}: {self.sound()}"',
        '    def __str__(self):',
        '        return "Animal " + self.name',
        'class Cat(Animal):',
        '    def __init__(self, name, lives=9):',
        '        super().__init__(name)',
        '        self.lives = lives',
        '    def sound(self):',
        '        return "мяу"',
        'c = Cat("Мурка")',
        'a = Animal("Ёж")',
        'c.lives -= 1',
        'print(c.speak(), a.speak(), c.lives, Animal.count)',
        'print(c, [str(a)], isinstance(c, Animal), isinstance(a, Cat), type(c) == Cat, type(c).__name__)'
    ].join('\n');
    assert.strictEqual(output(code), 'Мурка: мяу Ёж: ... 8 2\nAnimal Мурка [\'Animal Ёж\'] True False True Cat\n');
    const special = 'class P:\n    def __init__(self, x):\n        self.x = x\n    def __eq__(self, o):\n' +
        '        return self.x == o.x\n    def __lt__(self, o):\n        return self.x < o.x\n' +
        '    def __repr__(self):\n        return f"P({self.x})"\n    def __len__(self):\n        return self.x\n' +
        'print(P(1) == P(1), sorted([P(3), P(1)]), len(P(4)), P(2) in [P(2)])';
    assert.strictEqual(output(special), 'True [P(1), P(3)] 4 True\n');
    assert.match(errorOf('class A:\n    pass\nA().x').message, /нет «\.x»/);
    assert.match(errorOf('class A:\n    pass\nA(1)').message, /__init__/);
    assert.match(errorOf('print((1, 2).x)').message, /нет/);
    assert.ok(errorOf('class A(5):\n    pass'));
    // A method does not see the names of the class body directly.
    assert.match(errorOf('class A:\n    k = 1\n    def f(self):\n        return k\nA().f()').message, /k/);
});

test('try, except, else, finally, raise and assert', () => {
    const code = [
        'def check(n):',
        '    if n < 0:',
        '        raise ValueError("меньше нуля")',
        '    return n',
        'class Empty(Exception):',
        '    pass',
        'for x in ["5", "a", "-1"]:',
        '    try:',
        '        print(check(int(x)))',
        '    except ValueError as e:',
        '        print("ValueError:", e)',
        '    else:',
        '        print("ok")',
        '    finally:',
        '        print("·")',
        'try:',
        '    raise Empty',
        'except (KeyError, Empty):',
        '    print("пусто")',
        'try:',
        '    [1][3]',
        'except LookupError as e:',
        '    print(type(e).__name__)',
        'def f():',
        '    try:',
        '        return 1',
        '    finally:',
        '        print("finally")',
        'print(f())'
    ].join('\n');
    assert.strictEqual(output(code), '5\nok\n·\nValueError: Нельзя превратить \'a\' в число\n·\n' +
                       'ValueError: меньше нуля\n·\nпусто\nIndexError\nfinally\n1\n');
    assert.strictEqual(errorOf('raise KeyError("x")').message, 'KeyError: x');
    assert.match(errorOf('assert 1 > 2, "нет"').message, /нет/);
    assert.match(errorOf('try:\n    x = 1\nprint(x)').message, /except или finally/);
    // Limits cannot be caught: the program still stops.
    assert.match(errorOf('try:\n    while True:\n        pass\nexcept:\n    print("no")').message, /бесконечный/);
    assert.match(errorOf('try:\n    1 / 0\nexcept KeyError:\n    pass').message, /ноль/);
});

test('tuples, sets, dictionaries, strings, lambda and modules', () => {
    assert.strictEqual(output('s = {3, 1}\ns.add(2)\ns.discard(3)\nprint(s, len(s), 2 in s, set(), {1, 2} | {3}, ' +
                              '{1, 2} & {2}, {1, 2} - {1}, set([1, 1]) == {1})'),
                       '{1, 2} 2 True set() {1, 2, 3} {2} {2} True\n');
    assert.strictEqual(output('t = (1, 2, 2)\nprint(t.count(2), t.index(2), tuple("ab"), t + (3,), t[1:])'),
                       "2 1 ('a', 'b') (1, 2, 2, 3) (2, 2)\n");
    assert.match(errorOf('t = (1, 2)\nt[0] = 5').message, /Кортеж/);
    assert.strictEqual(output('d = dict(zip(["a", "b"], [1, 2]))\nd.update({"c": 3})\nprint(d.pop("a"), ' +
                              'd.setdefault("z", 0), d, d.get("q", -1))\ndel d["z"]\nprint(list(d.keys()))'),
                       "1 0 {'b': 2, 'c': 3, 'z': 0} -1\n['b', 'c']\n");
    assert.strictEqual(output('print(sorted(["bb", "a", "ccc"], key=len, reverse=True), max([3, -7], key=abs), ' +
                              'min([3, 1], key=abs))'), "['ccc', 'bb', 'a'] -7 1\n");
    assert.strictEqual(output('f = lambda x, y=2: x * y\nprint(f(3), list(map(lambda v: v + 1, [1, 2])), ' +
                              'list(filter(lambda v: v % 2, range(5))), any([0, 2]), all([1, 0]))'),
                       '6 [2, 3] [1, 3] True False\n');
    assert.strictEqual(output('print("{} + {} = {}".format(1, 2, 3), "{0}{0}".format("a"), "7".zfill(3), ' +
                              '"ab".center(6, "*"), " x ".rstrip(), chr(65), ord("A"), divmod(7, 2))'),
                       '1 + 2 = 3 aa 007 **ab**  x A 65 (3, 1)\n');
    assert.strictEqual(output('import math\nimport random as r\nfrom math import sqrt\n' +
                              'print(math.floor(2.7), sqrt(16), math.gcd(12, 18), r.randint(4, 4))'), '2 4.0 6 4\n');
    assert.strictEqual(output('print(type(1), type("") == str, isinstance(True, int), isinstance(2, (str, float)))'),
                       "<class 'int'> True True False\n");
    assert.strictEqual(output('x = 5\ndel x\na = [1, 2, 3]\ndel a[0]\nprint(a, 6 | 1, 6 & 3, 6 ^ 3)'),
                       '[2, 3] 7 2 5\n');
    assert.match(errorOf('import os').message, /random, math/);
});

test('input() reads the lines of a level, or waits for the page', () => {
    assert.strictEqual(output('n = int(input("n: "))\nprint(n * 2, input())', {input: ['21', 'да']}), 'n: 42 да\n');
    assert.match(errorOf('input()').message, /данных больше нет/);
    // Without lines (the workshop) the program asks the page and goes on with the answer.
    const program = world.start(interp.parse('name = input("Имя: ")\nprint("Салам,", name)'), {});
    const seen = [];
    let event;
    do {
        event = program.events.next().value;
        if (event.type !== 'line') seen.push(event.type + ':' + (event.text || ''));
    } while (event.type !== 'input');
    // The question is printed before the program waits.
    assert.deepStrictEqual(seen, ['print:Имя: ', 'input:']);
    program.interpreter.answer = 'Айбек';
    while (!program.events.next().done) { /* to the end */ }
    assert.strictEqual(program.interpreter.output, 'Имя: Салам, Айбек\n');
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
});

test('blocks are dragged as in Scratch', () => {
    const code = 'идти(1)\nfor i in range(3):\n    направо()\n    идти(2)\nсказать("а")\nпрыгнуть()\n';
    // A block takes everything below it in its list.
    assert.deepStrictEqual(blocks.place(code, [2], {parent: [1], index: 1}),
        {code: 'идти(1)\nfor i in range(3):\n    направо()\n    сказать("а")\n    прыгнуть()\n    идти(2)\n',
         path: [1, 1]});
    // From inside a loop to the top: the loop is left with "pass".
    assert.strictEqual(blocks.place(code, [1, 0], {parent: [], index: 0}).code,
        'направо()\nидти(2)\nидти(1)\nfor i in range(3):\n    pass\nсказать("а")\nпрыгнуть()\n');
    // Into an empty loop, then into its own place nothing changes.
    const empty = 'for i in range(2):\n    pass\nидти(1)\n';
    assert.strictEqual(blocks.place(empty, [1], {parent: [0], index: 0}).code, 'for i in range(2):\n    идти(1)\n');
    for (const index of [2, 3, 4]) assert.strictEqual(blocks.place(code, [2], {parent: [], index}).code, code);
    assert.strictEqual(blocks.place(code, [1], {parent: [1], index: 0}).code, code); // into itself
    assert.strictEqual(blocks.place(code, [1], {parent: [0], index: 0}).code, code); // not a container
    // "if" goes with its "else"; a "def" is a script of its own and stops the stack.
    const branches = 'if a:\n    b()\nelse:\n    c()\nd()\n';
    assert.strictEqual(blocks.place(branches, [2], {parent: [], index: 0}).code, 'd()\nif a:\n    b()\nelse:\n    c()\n');
    const defs = 'идти(1)\nнаправо()\ndef f():\n    идти(2)\nf()\n';
    assert.deepStrictEqual(blocks.stack(blocks.parse(defs), 0), [0, 2]);
    assert.deepStrictEqual(blocks.stack(blocks.parse(defs), 2), [2, 3]);
    assert.strictEqual(blocks.place(defs, [2], {parent: [], index: 0}).code,
        'def f():\n    идти(2)\nидти(1)\nнаправо()\nf()\n');
    assert.strictEqual(blocks.place(defs, [0], {parent: [], index: 4}).code, 'def f():\n    идти(2)\nf()\nидти(1)\nнаправо()\n');
    // From the palette and back to it.
    assert.deepStrictEqual(blocks.insertAt(code, {parent: [1], index: 2}, 'for j in range(2):'),
        {code: 'идти(1)\nfor i in range(3):\n    направо()\n    идти(2)\n    for j in range(2):\n        pass\n' +
               'сказать("а")\nпрыгнуть()\n', path: [1, 2]});
    assert.strictEqual(blocks.insertAt('', {parent: [], index: 0}, 'идти(1)').code, 'идти(1)\n');
    assert.strictEqual(blocks.removeStack(code, [1, 1]).code,
        'идти(1)\nfor i in range(3):\n    направо()\nсказать("а")\nпрыгнуть()\n');
    assert.strictEqual(blocks.removeStack(code, [0]).code, '');
    // The nearest place to the dragged corner; to the right of a place counts less than to the left.
    const slots = [{x: 0, y: 0, id: 'a'}, {x: 30, y: 40, id: 'b'}, {x: 0, y: 44, id: 'c'}];
    assert.strictEqual(blocks.nearest(slots, 2, 5).id, 'a');
    assert.strictEqual(blocks.nearest(slots, 34, 42).id, 'b');
    assert.strictEqual(blocks.nearest(slots, 10, 44).id, 'c');
    assert.strictEqual(blocks.nearest(slots, 500, 500, 100), null);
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
    for (const code of ['print(min([3, 1], key=sum))', 'a = [1]\na.sort(key=len)', 'print("a".upper(1))']) {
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

test('every palette block and template is valid Python', () => {
    const wrap = (code) => /^(elif|else)/.test(code) ? 'if True:\n    pass\n' + code
        : /^(except|finally)/.test(code) ? 'try:\n    pass\n' + code
        : /^(return|break|continue)/.test(code) ? 'def f():\n    while True:\n        ' + code
        : /^try/.test(code) ? code + 'except Exception:\n    pass\n' : code;
    for (const key of Object.keys(palette.BLOCKS)) {
        const code = blocks.insert('', null, palette.BLOCKS[key]).code;
        assert.doesNotThrow(() => interp.parse(wrap(code)), key + ': ' + code);
        assert.notStrictEqual(blocks.describe(palette.BLOCKS[key]).kind, 'other', key);
        assert.ok(!/[а-яё]+\(/i.test(palette.BLOCKS[key]), key + ': English names');
    }
    for (const key of Object.keys(palette.TEMPLATES)) {
        assert.ok(palette.BLOCKS[key], key);
        assert.doesNotThrow(() => interp.parse(palette.code(key)), key);
    }
    const grouped = new Set(palette.GROUPS.flatMap((g) => g.blocks));
    for (const key of grouped) assert.ok(palette.BLOCKS[key], key);
});

test('blocks of classes and of try keep their parts together', () => {
    const code = 'try:\n    move()\nexcept ValueError:\n    say("a")\nfinally:\n    take()\njump()\n';
    assert.strictEqual(blocks.serialize(blocks.parse(code)), code);
    assert.strictEqual(blocks.move(code, [0], 'down').code, 'jump()\n' + code.replace('jump()\n', ''));
    assert.strictEqual(blocks.insert('try:\n    move()\nexcept ValueError:\n    pass\n', [0], 'except KeyError:').code,
                       'try:\n    move()\nexcept ValueError:\n    pass\nexcept KeyError:\n    pass\n');
    let state = blocks.insert('', null, 'class Hero:');
    state = blocks.insert(state.code, state.path, 'def __init__(self, name):');
    state = blocks.insert(state.code, state.path, 'self.name = name');
    assert.strictEqual(state.code, 'class Hero:\n    def __init__(self, name):\n        self.name = name\n');
    assert.strictEqual(interp.parse(state.code).length, 1);
});

test('there are seven worlds of ten levels', () => {
    assert.strictEqual(data.worlds.length, 7);
    assert.strictEqual(data.levels.length, 70);
    assert.strictEqual(new Set(data.levels.map((l) => l.id)).size, 70);
    for (const level of data.levels) {
        assert.ok(/^[1-7]-\d{1,2}$/.test(level.id), level.id);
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

// ---------------------------------------------------------------- turtle and tkinter

function library(code, type) {
    const program = world.start(interp.parse(code), {});
    const events = [];
    for (const event of program.events) if (event.type === type) events.push(event);
    return {events, output: program.interpreter.output, program};
}

function drain(generator, type) {
    const events = [];
    for (const event of generator) if (!type || event.type === type) events.push(event);
    return events;
}

test('turtle moves, turns and fills as in Python', () => {
    const star = library('import turtle\nt = turtle.Turtle()\nt.color("red", "yellow")\nt.begin_fill()\n' +
        'for i in range(5):\n    t.forward(100)\n    t.right(144)\nt.end_fill()\n' +
        'print(round(t.xcor()), round(t.ycor()), round(t.heading()))\nturtle.done()', 'turtle');
    assert.strictEqual(star.output, '0 0 0\n');
    const ops = star.events.map((e) => e.op);
    assert.deepStrictEqual(ops.slice(0, 4), ['screen', 'new', 'look', 'fillstart']);
    assert.strictEqual(ops.filter((op) => op === 'move').length, 5);
    const fill = star.events.find((e) => e.op === 'fill');
    assert.strictEqual(fill.color, 'yellow');
    assert.strictEqual(fill.points.length, 6);
    assert.deepStrictEqual(star.events.find((e) => e.op === 'move').path.map((p) => p.map(Math.round)),
                           [[0, 0, 0], [100, 0, 0]]);

    assert.strictEqual(output('import turtle as t\nt.left(90)\nt.forward(50)\nprint(t.pos(), t.heading())'),
                       '(0.0, 50.0) 90.0\n');
    assert.strictEqual(output('from turtle import *\ncircle(50)\nprint(pos(), heading())'), '(0.0, 0.0) 0.0\n');
    assert.strictEqual(output('from turtle import forward as fd, heading\nfd(10)\nprint(heading())'), '0.0\n');
    assert.strictEqual(output('import turtle\nturtle.goto(3, 4)\nprint(turtle.distance(0, 0), turtle.isdown())'),
                       '5.0 True\n');
    const circle = library('import turtle\nturtle.circle(100, 180)', 'turtle').events.find((e) => e.op === 'move');
    const end = circle.path[circle.path.length - 1];
    assert.ok(Math.abs(end[0]) < 1e-6 && Math.abs(end[1] - 200) < 1e-6 && Math.abs(end[2] - 180) < 1e-6);
});

test('turtle colors, speed and errors', () => {
    assert.strictEqual(output('import turtle\nturtle.pencolor((1, 0.5, 0))\nturtle.colormode(255)\n' +
                              'turtle.fillcolor(0, 128, 255)\nprint(turtle.color())'), "('#ff8000', '#0080ff')\n");
    assert.strictEqual(output('import turtle\nturtle.color("Light Blue")\nturtle.pencolor("красный")\nprint(turtle.pencolor())'),
                       'red\n');
    const fast = library('import turtle\nturtle.speed(0)\nturtle.forward(10)', 'turtle').events;
    assert.strictEqual(fast.find((e) => e.op === 'move').speed, 0);
    const slow = library('import turtle\nturtle.speed("slowest")\nturtle.forward(10)', 'turtle').events;
    assert.strictEqual(slow.find((e) => e.op === 'move').speed, 1);
    assert.match(errorOf('import turtle\nturtle.color("#12")').message, /не знаю цвет/);
    assert.match(errorOf('import turtle\nturtle.shape("dragon")').message, /shape: есть/);
    assert.match(errorOf('import turtle\nturtle.forward("a")').message, /forward: нужно число/);
    assert.match(errorOf('import os').message, /модули: random, math, turtle, tkinter/);
    assert.match(errorOf('import turtle\nwhile True:\n    turtle.left(1)').message, /слишком/);
    const lines = errorOf('import turtle\n\nturtle.goto(1)');
    assert.strictEqual(lines.line, 3);
});

test('turtle handlers are called back after the program', () => {
    const run = library('import turtle\nn = 0\ndef up():\n    global n\n    n += 1\n    turtle.forward(n)\n' +
                        'turtle.Screen().onkey(up, "Up")\nturtle.onscreenclick(turtle.goto)\nturtle.done()', 'turtle');
    const key = run.events.find((e) => e.op === 'onkey');
    assert.strictEqual(key.key, 'Up');
    const interpreter = run.program.interpreter;
    drain(interpreter.callback(key.func, []));
    const moves = drain(interpreter.callback(key.func, []), 'turtle').filter((e) => e.op === 'move');
    assert.strictEqual(Math.round(moves[0].path[1][0]), 3);
    const click = run.events.find((e) => e.op === 'onclick');
    const jump = drain(interpreter.callback(click.func, [new interp.kit.PyFloat(10), new interp.kit.PyFloat(-5)]), 'turtle');
    assert.deepStrictEqual(jump[0].path[1].slice(0, 2), [10, -5]);
    const broken = library('import turtle\ndef f():\n    turtle.forward(x)\nturtle.onkey(f, "a")', 'turtle');
    const handler = broken.events.find((e) => e.op === 'onkey').func;
    assert.throws(() => drain(broken.program.interpreter.callback(handler, [])), (e) => e.line === 3);
});

test('tkinter builds a window and calls buttons back', () => {
    const run = library('import tkinter as tk\ncount = 0\ndef click():\n    global count\n    count += 1\n' +
        '    label.config(text=f"{count}: {entry.get()}")\nroot = tk.Tk()\nroot.title("Окно")\nroot.geometry("300x200")\n' +
        'label = tk.Label(root, text="0", font=("Arial", 16), bg="white")\nlabel.pack(pady=10)\n' +
        'entry = tk.Entry(root)\nentry.pack()\nentry.insert(0, "Ali")\n' +
        'button = tk.Button(root, text="OK", command=click)\nbutton.grid(row=1, column=0)\nroot.mainloop()', 'tk');
    const ops = run.events.map((e) => e.op);
    assert.deepStrictEqual(ops, ['window', 'title', 'geometry', 'widget', 'layout', 'widget', 'layout', 'value',
                                 'widget', 'layout']);
    assert.strictEqual(run.events[3].opts.font, '21px "Arial", sans-serif');
    const button = run.events.find((e) => e.kind === 'Button');
    const entry = run.events.find((e) => e.kind === 'Entry');
    entry.model.value = 'Aya';
    const after = drain(run.program.interpreter.callback(button.opts.command, []), 'tk');
    assert.deepStrictEqual(after.map((e) => [e.op, e.opts.text]), [['config', '1: Aya']]);
    assert.strictEqual(run.events[9].how, 'grid');
});

test('a tkinter window written as a class calls its methods back', () => {
    const run = library('import tkinter as tk\nclass App:\n    def __init__(self, root):\n        self.n = 0\n' +
        '        self.label = tk.Label(root, text="0")\n        self.label.pack()\n' +
        '        tk.Button(root, text="+", command=self.add).pack()\n    def add(self):\n        self.n += 1\n' +
        '        self.label.config(text=str(self.n))\nroot = tk.Tk()\napp = App(root)\nroot.mainloop()', 'tk');
    const button = run.events.find((e) => e.kind === 'Button');
    const interpreter = run.program.interpreter;
    drain(interpreter.callback(button.opts.command, []));
    const after = drain(interpreter.callback(button.opts.command, []), 'tk');
    assert.deepStrictEqual(after.map((e) => [e.op, e.opts.text]), [['config', '2']]);
});

test('tkinter canvas, variables, messages and errors', () => {
    const run = library('from tkinter import *\nfrom tkinter import messagebox\nroot = Tk()\nv = StringVar(root, "a")\n' +
        'l = Label(root, textvariable=v)\nl.pack(side=LEFT)\nv.set("b")\nc = Canvas(root, width=200, height=100)\n' +
        'c.pack()\nr = c.create_rectangle(10, 10, 50, 50, fill="red")\no = c.create_oval((60, 10), (90, 40))\n' +
        'c.move(r, 5, 0)\nc.delete(o)\nprint(r, o, v.get())\nmessagebox.showinfo("Привет", "Салам")', 'tk');
    assert.strictEqual(run.output, '1 2 b\n');
    const label = run.events.find((e) => e.kind === 'Label');
    assert.strictEqual(label.opts.text, 'a');
    assert.ok(run.events.some((e) => e.op === 'config' && e.opts.text === 'b'));
    const items = run.events.filter((e) => e.op === 'item');
    assert.deepStrictEqual(items.map((e) => e.coords), [[10, 10, 50, 50], [60, 10, 90, 40]]);
    assert.ok(run.events.some((e) => e.op === 'message' && e.text === 'Салам'));
    assert.match(errorOf('import tkinter as tk\ntk.Label(text="a")').message, /первым напиши окно/);
    assert.match(errorOf('import tkinter as tk\nr = tk.Tk()\ntk.Label(r, txt="a")').message, /нет параметра «txt»/);
    assert.match(errorOf('import tkinter as tk\nr = tk.Tk()\nc = tk.Canvas(r)\nc.create_line(1, 2, 3)').message,
                 /парами/);
});

test('the workshop examples run', () => {
    assert.ok(examples.EXAMPLES.length >= 6);
    for (const example of examples.EXAMPLES) {
        const result = run(example.code);
        assert.strictEqual(result.error, null, example.title + ': ' + (result.error && result.error.message));
    }
});
