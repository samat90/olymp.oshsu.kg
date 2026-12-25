/* PyLand: the blocks of the palette. Each block is a line of real Python. A level names the ones it offers;
 * the workshop and the «Код» view show them in groups.
 */
(function (root) {
    'use strict';

    var BLOCKS = {
        // the hero
        go: 'move(1)', back: 'back(1)', right: 'turn_right()', left: 'turn_left()', jump: 'jump()', take: 'take()',
        say: 'say("Салам!")', wait: 'wait(1)', hero: 'hero("camel")', background: 'background("space")',
        note: 'note("C")', drum: 'drum()',
        color: 'color("red")', width: 'width(8)', stamp: 'stamp("star")', penup: 'pen_up()',
        pendown: 'pen_down()', clear: 'clear()',
        // loops
        'for': 'for i in range(4):', forlist: 'for x in items:', forenum: 'for i, x in enumerate(items):',
        forzip: 'for a, b in zip(xs, ys):', whileflag: 'while not at_flag():', 'while': 'while n < 10:',
        whiletrue: 'while True:', 'break': 'break', 'continue': 'continue',
        // decisions
        'if': 'if n > 0:', ifcoin: 'if coin_here():', iftrap: 'if trap_ahead():',
        ifwall: 'if wall_ahead():', ifmod: 'if number % 2 == 0:', ifvalue: 'if light == "red":',
        ifmore: 'if score >= 87:', ifin: 'if x in items:', ifand: 'if n > 0 and n < 10:', elif: 'elif x > 0:',
        elifwall: 'elif wall_ahead():', 'else': 'else:',
        // variables, print and input
        print: 'print("Салам!")', fprint: 'print(f"x = {x}")', 'var': 'total = 0', inc: 'total += 1',
        swap: 'a, b = b, a', input: 'name = input("Имя: ")', inputint: 'n = int(input())',
        // lists
        list: 'items = [1, 2, 3]', append: 'items.append(4)', insert: 'items.insert(0, 5)', pop: 'last = items.pop()',
        remove: 'items.remove(2)', len: 'n = len(items)', item: 'first = items[0]', slice: 'part = items[1:3]',
        sort: 'items.sort()', sum: 'total = sum(items)', max: 'best = max(items)',
        comprehension: 'squares = [x * x for x in range(5)]',
        // tuples
        tuple: 'point = (3, 5)', unpack: 'x, y = point', titem: 'x = point[0]', pairs: 'pairs = [(1, 2), (3, 4)]',
        // dictionaries
        dict: 'ages = {"Айбек": 12, "Нурай": 13}', dset: 'ages["Эрлан"] = 11', dget: 'age = ages.get("Айбек", 0)',
        dfor: 'for name, age in ages.items():', din: 'if "Айбек" in ages:', ddel: 'del ages["Нурай"]',
        dkeys: 'names = list(ages.keys())',
        // sets
        set: 'colors = {"red", "green"}', sadd: 'colors.add("blue")', sdiscard: 'colors.discard("red")',
        union: 'both = a | b', common: 'common = a & b', unique: 'unique = set(items)',
        // strings
        str: 'word = "Python"', upper: 'big = word.upper()', split: 'words = text.split()',
        join: 'text = " ".join(words)', replace: 'text = text.replace("a", "o")', fstring: 'line = f"{name}: {score}"',
        reverse: 'back = word[::-1]', count: 'n = word.count("o")', strnum: 'n = int(text)',
        // functions
        def: 'def shape():', defarg: 'def square(side):', call: 'shape()', 'return': 'return n',
        lambda: 'double = lambda x: x * 2',
        // classes
        'class': 'class Hero:', init: 'def __init__(self, name):', attr: 'self.name = name',
        method: 'def hello(self):', strmethod: 'def __str__(self):', object: 'hero = Hero("Айбек")',
        callmethod: 'hero.hello()', inherit: 'class Cat(Animal):', 'super': 'super().__init__(name)',
        // errors
        'try': 'try:', except: 'except ValueError:', exceptas: 'except Exception as e:', 'finally': 'finally:',
        raise: 'raise ValueError("Ошибка")',
        // modules
        random: 'import random', randint: 'n = random.randint(1, 6)', choice: 'x = random.choice(items)',
        math: 'import math', sqrt: 'r = math.sqrt(16)', fromimport: 'from random import randint',
        // turtle and tkinter
        turtle: 'import turtle', tnew: 't = turtle.Turtle()', tfd: 't.forward(100)', tleft: 't.left(90)',
        tright: 't.right(90)', tcircle: 't.circle(50)', tcolor: 't.color("red", "yellow")',
        tbegin: 't.begin_fill()', tend: 't.end_fill()', tup: 't.penup()', tdown: 't.pendown()',
        tgoto: 't.goto(0, 0)', tspeed: 't.speed(5)', tsize: 't.pensize(3)', tshape: 't.shape("turtle")',
        tbg: 'turtle.bgcolor("lightblue")', tdone: 'turtle.done()',
        tk: 'import tkinter as tk', tkroot: 'root = tk.Tk()', tktitle: 'root.title("Окно")',
        tklabel: 'label = tk.Label(root, text="Салам!")', tklpack: 'label.pack()',
        tkbutton: 'button = tk.Button(root, text="Нажми", command=click)', tkbpack: 'button.pack()',
        tkentry: 'entry = tk.Entry(root)', tkepack: 'entry.pack()', tkget: 'name = entry.get()',
        tkconfig: 'label.config(text=name)',
        tkcanvas: 'canvas = tk.Canvas(root, width=300, height=200, bg="white")', tkcpack: 'canvas.pack()',
        tkoval: 'canvas.create_oval(50, 50, 150, 150, fill="red")',
        tkrect: 'canvas.create_rectangle(160, 60, 260, 160, fill="gold")',
        tkline: 'canvas.create_line(0, 190, 300, 190, width=3)', tkloop: 'root.mainloop()'
    };

    // In the «Код» view some blocks come as a whole piece of code.
    var TEMPLATES = {
        'class': 'class Hero:\n    def __init__(self, name):\n        self.name = name\n\n' +
                 '    def hello(self):\n        print("Салам,", self.name)\n',
        inherit: 'class Cat(Animal):\n    def __init__(self, name):\n        super().__init__(name)\n',
        'try': 'try:\n    n = int(text)\nexcept ValueError:\n    print("Не число")\n',
        def: 'def shape():\n    move(2)\n    turn_right()\n',
        defarg: 'def square(side):\n    for i in range(4):\n        move(side)\n        turn_right()\n'
    };

    // The groups of the workshop and of the «Код» view, in the order shown; the key is also the label.
    var GROUPS = [
        {key: 'hero', blocks: ['go', 'back', 'right', 'left', 'jump', 'take', 'say', 'wait', 'hero', 'background']},
        {key: 'pen', blocks: ['color', 'width', 'stamp', 'penup', 'pendown', 'clear', 'note', 'drum']},
        {key: 'print', blocks: ['print', 'fprint', 'var', 'inc', 'swap', 'input', 'inputint']},
        {key: 'for', blocks: ['for', 'forlist', 'forenum', 'forzip', 'while', 'whiletrue', 'whileflag', 'break',
                              'continue']},
        {key: 'if', blocks: ['if', 'elif', 'else', 'ifin', 'ifand', 'ifwall', 'ifcoin', 'iftrap']},
        {key: 'list', blocks: ['list', 'append', 'insert', 'pop', 'remove', 'len', 'item', 'slice', 'sort', 'sum',
                               'max', 'comprehension']},
        {key: 'tuple', blocks: ['tuple', 'unpack', 'titem', 'pairs']},
        {key: 'dict', blocks: ['dict', 'dset', 'dget', 'dfor', 'din', 'ddel', 'dkeys']},
        {key: 'set', blocks: ['set', 'sadd', 'sdiscard', 'union', 'common', 'unique']},
        {key: 'str', blocks: ['str', 'upper', 'split', 'join', 'replace', 'fstring', 'reverse', 'count', 'strnum']},
        {key: 'def', blocks: ['def', 'defarg', 'call', 'return', 'lambda']},
        {key: 'class', blocks: ['class', 'init', 'attr', 'method', 'strmethod', 'object', 'callmethod', 'inherit',
                                'super']},
        {key: 'try', blocks: ['try', 'except', 'exceptas', 'else', 'finally', 'raise']},
        {key: 'import', blocks: ['random', 'randint', 'choice', 'math', 'sqrt', 'fromimport']},
        {key: 'turtle', blocks: ['turtle', 'tnew', 'tfd', 'tleft', 'tright', 'tcircle', 'tcolor', 'tbegin', 'tend',
                                 'tup', 'tdown', 'tgoto', 'tspeed', 'tsize', 'tshape', 'tbg', 'tdone']},
        {key: 'tkinter', blocks: ['tk', 'tkroot', 'tktitle', 'tklabel', 'tklpack', 'tkbutton', 'tkbpack', 'tkentry',
                             'tkepack', 'tkget', 'tkconfig', 'tkcanvas', 'tkcpack', 'tkoval', 'tkrect', 'tkline',
                             'tkloop']}
    ];

    /** What a block puts into typed code. */
    function code(key) {
        return Object.prototype.hasOwnProperty.call(TEMPLATES, key) ? TEMPLATES[key] : BLOCKS[key];
    }

    var api = {BLOCKS: BLOCKS, TEMPLATES: TEMPLATES, GROUPS: GROUPS, code: code};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.palette = api;
    }
})(this);
