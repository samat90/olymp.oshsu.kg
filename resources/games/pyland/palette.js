/* PyLand: the blocks of the palette. A level names the ones it offers; the workshop shows the groups. */
(function (root) {
    'use strict';

    var BLOCKS = {
        go: 'идти(1)', back: 'назад(1)', right: 'направо()', left: 'налево()', jump: 'прыгнуть()', take: 'взять()',
        say: 'сказать("Салам!")', wait: 'ждать(1)', hero: 'герой("верблюд")', background: 'фон("космос")',
        note: 'нота("до")', drum: 'барабан()',
        color: 'цвет("красный")', width: 'толщина(8)', stamp: 'штамп("звезда")', penup: 'перо_вверх()',
        pendown: 'перо_вниз()', clear: 'очистить()',
        'for': 'for i in range(4):', forlist: 'for x in список:', whileflag: 'while not у_флага():',
        'while': 'while n < 10:',
        'if': 'if n > 0:', ifcoin: 'if монета_здесь():', iftrap: 'if ловушка_впереди():',
        ifwall: 'if стена_впереди():', ifmod: 'if число % 2 == 0:', ifvalue: 'if свет == "красный":',
        ifmore: 'if балл >= 87:', elif: 'elif x > 0:', elifwall: 'elif стена_впереди():', 'else': 'else:',
        print: 'print("Салам!")', 'var': 'всего = 0', inc: 'всего += 1', list: 'список = [1, 2, 3]',
        def: 'def фигура():', defarg: 'def квадрат(сторона):', call: 'фигура()', 'return': 'return n'
    };

    // The workshop palette, in the order shown.
    var GROUPS = [
        {key: 'move', blocks: ['go', 'back', 'right', 'left', 'jump']},
        {key: 'look', blocks: ['say', 'wait', 'hero', 'background']},
        {key: 'pen', blocks: ['color', 'width', 'stamp', 'penup', 'pendown', 'clear']},
        {key: 'sound', blocks: ['note', 'drum']},
        {key: 'loop', blocks: ['for', 'forlist', 'while']},
        {key: 'cond', blocks: ['if', 'elif', 'else', 'ifwall']},
        {key: 'data', blocks: ['print', 'var', 'inc', 'list']},
        {key: 'def', blocks: ['def', 'defarg', 'call', 'return']}
    ];

    var api = {BLOCKS: BLOCKS, GROUPS: GROUPS};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.palette = api;
    }
})(this);
