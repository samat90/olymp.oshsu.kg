/* PyLand: a small interpreter of a Python subset, for pupils. Runs only in the browser.
 *
 * Nothing here uses eval or Function: the program is parsed into a tree and walked. Execution is a generator,
 * so the page can animate it step by step and a program without an end cannot freeze the tab.
 * No DOM here: the same file is tested with node (scripts/dev/test_pyland.js).
 */
(function (root) {
    'use strict';

    var MAX_STEPS = 20000;
    var MAX_DEPTH = 100;
    var MAX_LEN = 10000;
    var MAX_RANGE = 100000;
    var MAX_PRINTS = 500;
    var MAX_NESTING = 60;
    var TICK_EVERY = 200;
    // Elements created or compared in one run. Steps alone do not bound them: one line can build or compare millions.
    var MAX_WORK = 3000000;

    var ID_START = 'A-Za-z_\\u0400-\\u04FF';
    var ID_RE = new RegExp('^[' + ID_START + '][' + ID_START + '0-9]*');
    var KEYWORDS = {};
    ('False None True and as assert async await break class continue def del elif else except finally for from ' +
     'global if import in is lambda nonlocal not or pass raise return try while with yield').split(' ')
        .forEach(function (w) { KEYWORDS[w] = true; });
    var UNSUPPORTED = {
        'with': 'with', 'yield': 'yield', 'async': 'async', 'await': 'await', 'nonlocal': 'nonlocal'
    };

    /**
     * kind: the Python exception class of an error the program may catch with try/except (ValueError ...).
     * Errors without a kind (syntax, limits of steps and size) cannot be caught.
     */
    function PyError(message, line, kind) {
        this.name = 'PyError';
        this.message = message;
        this.line = line || 0;
        this.kind = kind || '';
        this.value = null;
    }
    PyError.prototype = Object.create(Error.prototype);

    function fail(message, line, kind) { throw new PyError(message, line, kind); }

    var meter = null;  // the interpreter that is running now

    function charge(n) {
        if (meter && (meter.work += n) > MAX_WORK) {
            fail('Программа обрабатывает слишком много данных', meter.line);
        }
    }

    // ---------------------------------------------------------------- tokens

    var OPERATORS = ['**=', '//=', '==', '!=', '<=', '>=', '+=', '-=', '*=', '/=', '%=', '|=', '&=', '^=', '**', '//',
                     '->', '+', '-', '*', '/', '%', '<', '>', '=', '(', ')', '[', ']', '{', '}', ',', ':', '.', ';',
                     '|', '&', '^'];

    function readString(src, pos, line) {
        var quote = src[pos], triple = src.substr(pos, 3) === quote + quote + quote;
        var end = triple ? quote + quote + quote : quote;
        var i = pos + end.length, out = '', escapes = {n: '\n', t: '\t', '\\': '\\', "'": "'", '"': '"'};
        while (i < src.length) {
            if (src.substr(i, end.length) === end) return {value: out, next: i + end.length};
            var c = src[i];
            if (c === '\n' && !triple) break;
            if (c === '\\' && i + 1 < src.length) {
                var e = src[i + 1];
                out += escapes.hasOwnProperty(e) ? escapes[e] : '\\' + e;
                i += 2;
                continue;
            }
            out += c;
            i++;
        }
        return fail('Строка не закрыта: не хватает кавычки ' + quote, line);
    }

    function tokenize(src) {
        src = String(src).replace(/\r\n?/g, '\n').replace(/ /g, ' ');
        var tokens = [], indents = [0], depth = 0, line = 1, i = 0, atStart = true;

        function push(type, value) { tokens.push({type: type, value: value, line: line}); }

        while (i < src.length) {
            if (atStart && depth === 0) {
                var width = 0;
                while (src[i] === ' ' || src[i] === '\t') { width += src[i] === '\t' ? 4 : 1; i++; }
                if (src[i] === '\n') { i++; line++; continue; }
                if (src[i] === '#') { while (i < src.length && src[i] !== '\n') i++; continue; }
                if (i >= src.length) break;
                if (width > indents[indents.length - 1]) {
                    indents.push(width);
                    push('indent');
                } else {
                    while (width < indents[indents.length - 1]) { indents.pop(); push('dedent'); }
                    if (width !== indents[indents.length - 1]) {
                        fail('Неровный отступ. Строки одного блока должны начинаться одинаково', line);
                    }
                }
                atStart = false;
            }
            var c = src[i];
            if (c === ' ' || c === '\t') { i++; continue; }
            if (c === '#') { while (i < src.length && src[i] !== '\n') i++; continue; }
            if (c === '\\' && src[i + 1] === '\n') { i += 2; line++; continue; }
            if (c === '\n') {
                if (depth === 0) { push('newline'); atStart = true; }
                i++;
                line++;
                continue;
            }
            if (c === '"' || c === "'") {
                var s = readString(src, i, line);
                push('str', s.value);
                line += src.slice(i, s.next).split('\n').length - 1;
                i = s.next;
                continue;
            }
            if ((c === 'f' || c === 'F') && (src[i + 1] === '"' || src[i + 1] === "'")) {
                var f = readString(src, i + 1, line);
                push('fstr', f.value);
                line += src.slice(i, f.next).split('\n').length - 1;
                i = f.next;
                continue;
            }
            var num = /^(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?/.exec(src.slice(i, i + 40));
            if (num) {
                push('num', {value: Number(num[0]), float: /[.eE]/.test(num[0])});
                i += num[0].length;
                if (ID_RE.test(src.slice(i, i + 1))) fail('Имя не может начинаться с цифры', line);
                continue;
            }
            var id = ID_RE.exec(src.slice(i, i + 80));
            if (id) {
                push(KEYWORDS.hasOwnProperty(id[0]) ? 'kw' : 'name', id[0]);
                i += id[0].length;
                continue;
            }
            var op = null;
            for (var k = 0; k < OPERATORS.length; k++) {
                if (src.substr(i, OPERATORS[k].length) === OPERATORS[k]) { op = OPERATORS[k]; break; }
            }
            if (op) {
                if (op === '(' || op === '[' || op === '{') depth++;
                if (op === ')' || op === ']' || op === '}') depth = Math.max(0, depth - 1);
                push('op', op);
                i += op.length;
                continue;
            }
            if ('«»“”‘’„'.indexOf(c) >= 0) fail('Нужны обычные кавычки: " или \'', line);
            fail('Непонятный знак «' + c + '»', line);
        }
        if (depth > 0) fail('Не закрыта скобка', line);
        if (tokens.length && tokens[tokens.length - 1].type !== 'newline') push('newline');
        while (indents.length > 1) { indents.pop(); push('dedent'); }
        push('eof');
        return tokens;
    }

    // ---------------------------------------------------------------- parser

    function Parser(tokens) {
        this.tokens = tokens;
        this.pos = 0;
        this.nesting = 0;
        this.loops = 0;
        this.defs = 0;
    }

    Parser.prototype = {
        peek: function (offset) { return this.tokens[Math.min(this.pos + (offset || 0), this.tokens.length - 1)]; },
        next: function () { return this.tokens[this.pos++]; },
        is: function (type, value) {
            var t = this.peek();
            return t.type === type && (value === undefined || t.value === value);
        },
        op: function (value) { return this.is('op', value); },
        kw: function (value) { return this.is('kw', value); },
        take: function (type, value) {
            if (this.is(type, value)) return this.next();
            return null;
        },
        expectOp: function (value, message) {
            if (!this.op(value)) fail(message || 'Здесь нужен знак «' + value + '»', this.peek().line);
            return this.next();
        },
        enter: function () {
            if (++this.nesting > MAX_NESTING) fail('Слишком сложное выражение', this.peek().line);
        },

        program: function () {
            var body = [];
            while (!this.is('eof')) {
                if (this.take('newline')) continue;
                if (this.is('indent')) fail('Лишний отступ в начале строки', this.peek().line);
                this.statement(body);
            }
            return body;
        },

        statement: function (out) {
            var t = this.peek();
            if (t.type === 'kw') {
                if (t.value === 'if') { out.push(this.ifStatement()); return; }
                if (t.value === 'while') { out.push(this.whileStatement()); return; }
                if (t.value === 'for') { out.push(this.forStatement()); return; }
                if (t.value === 'def') { out.push(this.defStatement()); return; }
                if (t.value === 'class') { out.push(this.classStatement()); return; }
                if (t.value === 'try') { out.push(this.tryStatement()); return; }
                if (t.value === 'elif' || t.value === 'else') {
                    fail('«' + t.value + '» должно стоять сразу после блока if, с тем же отступом', t.line);
                }
                if (t.value === 'except' || t.value === 'finally') {
                    fail('«' + t.value + '» должно стоять сразу после блока try, с тем же отступом', t.line);
                }
                if (UNSUPPORTED[t.value]) fail(UNSUPPORTED[t.value] + ' в ПитонЛенде пока нет', t.line);
            }
            this.simpleLine(out);
        },

        simpleLine: function (out) {
            do {
                out.push(this.simpleStatement());
            } while (this.take('op', ';') && !this.is('newline'));
            if (!this.take('newline')) {
                var t = this.peek();
                if (t.type === 'str' || t.type === 'name' || t.type === 'num') {
                    fail('Не хватает знака между словами: скобки, запятой или кавычек', t.line);
                }
                fail('Лишнее в конце строки: «' + (t.value === undefined ? '' : t.value) + '»', t.line);
            }
        },

        simpleStatement: function () {
            var t = this.peek(), line = t.line;
            if (this.take('kw', 'pass')) return {t: 'Pass', line: line};
            if (this.take('kw', 'break') || this.take('kw', 'continue')) {
                if (!this.loops) fail('«' + t.value + '» можно писать только внутри цикла', line);
                return {t: t.value === 'break' ? 'Break' : 'Continue', line: line};
            }
            if (this.take('kw', 'return')) {
                if (!this.defs) fail('«return» можно писать только внутри функции (def)', line);
                var value = this.is('newline') || this.op(';') ? null : this.expressionList();
                return {t: 'Return', value: value, line: line};
            }
            if (this.take('kw', 'global')) {
                var names = [this.name('Напиши имя переменной после global')];
                while (this.take('op', ',')) names.push(this.name('Напиши имя переменной'));
                return {t: 'Global', names: names, line: line};
            }
            if (this.take('kw', 'raise')) {
                var error = this.is('newline') || this.op(';') ? null : this.expression();
                return {t: 'Raise', value: error, line: line};
            }
            if (this.take('kw', 'del')) {
                var targets = [this.postfix()];
                while (this.take('op', ',')) targets.push(this.postfix());
                targets.forEach(function (target) {
                    if (!/^(Name|Index|Attr)$/.test(target.t)) fail('После del пишут имя или элемент: del a[0]', line);
                });
                return {t: 'Del', targets: targets, line: line};
            }
            if (this.take('kw', 'assert')) {
                var test = this.expression(), message = this.take('op', ',') ? this.expression() : null;
                return {t: 'Assert', test: test, message: message, line: line};
            }
            if (this.take('kw', 'import')) {
                var imported = this.name('Напиши имя модуля');
                var alias = this.take('kw', 'as') ? this.name('Напиши имя после as') : null;
                return {t: 'Import', module: imported, alias: alias, names: null, line: line};
            }
            if (this.take('kw', 'from')) {
                var module = this.name('Напиши имя модуля');
                if (!this.take('kw', 'import')) fail('После имени модуля нужно слово import', line);
                if (this.take('op', '*')) return {t: 'Import', module: module, names: ['*'], line: line};
                var list = [], aliases = [];
                do {
                    list.push(this.name('Что взять из модуля?'));
                    aliases.push(this.take('kw', 'as') ? this.name('Напиши имя после as') : null);
                } while (this.take('op', ','));
                return {t: 'Import', module: module, names: list, aliases: aliases, line: line};
            }
            var expr = this.expressionList();
            var aug = this.peek();
            if (aug.type === 'op' && /^(\+|-|\*|\/|\/\/|%|\*\*|\||&|\^)=$/.test(aug.value)) {
                this.next();
                this.checkTarget(expr, line, true);
                return {t: 'AugAssign', target: expr, op: aug.value.slice(0, -1), value: this.expressionList(),
                        line: line};
            }
            if (this.op('=')) {
                var targets = [], result = expr;
                while (this.take('op', '=')) {
                    this.checkTarget(result, line);
                    targets.push(result);
                    result = this.expressionList();
                }
                return {t: 'Assign', targets: targets, value: result, line: line};
            }
            return {t: 'Expr', value: expr, line: line};
        },

        checkTarget: function (node, line, single) {
            if (node.t === 'Name' || node.t === 'Index' || node.t === 'Attr') return;
            if (!single && (node.t === 'Tuple' || node.t === 'List')) {
                var self = this;
                node.items.forEach(function (item) { self.checkTarget(item, line); });
                return;
            }
            fail('Слева от «=» должно быть имя переменной', line);
        },

        name: function (message) {
            if (!this.is('name')) fail(message, this.peek().line);
            return this.next().value;
        },

        block: function (after) {
            var line = this.tokens[this.pos - 1].line;
            if (!this.take('op', ':')) {
                if (this.op('=')) fail('Для сравнения нужно «==», а не «=»', this.peek().line);
                fail('Не хватает двоеточия «:» в конце строки с «' + after + '»', line);
            }
            if (!this.take('newline')) {
                var inline = [];
                this.simpleLine(inline);
                return inline;
            }
            if (!this.take('indent')) {
                fail('После «:» следующая строка должна начинаться с отступа (4 пробела)', this.peek().line);
            }
            this.enter();
            var body = [];
            while (!this.take('dedent') && !this.is('eof')) {
                if (this.take('newline')) continue;
                if (this.is('indent')) fail('Лишний отступ в начале строки', this.peek().line);
                this.statement(body);
            }
            this.nesting--;
            return body;
        },

        ifStatement: function () {
            var line = this.next().line;
            var node = {t: 'If', test: this.expression(), body: null, orelse: [], line: line};
            node.body = this.block('if');
            var current = node;
            while (this.kw('elif')) {
                var at = this.next().line;
                var branch = {t: 'If', test: this.expression(), body: null, orelse: [], line: at, elif: true};
                branch.body = this.block('elif');
                current.orelse = [branch];
                current = branch;
            }
            if (this.take('kw', 'else')) current.orelse = this.block('else');
            return node;
        },

        loopBody: function (after) {
            this.loops++;
            var body = this.block(after);
            this.loops--;
            if (this.kw('else')) fail('else после цикла в ПитонЛенде не нужен', this.peek().line);
            return body;
        },

        whileStatement: function () {
            var line = this.next().line, test = this.expression();
            return {t: 'While', test: test, body: this.loopBody('while'), line: line};
        },

        forStatement: function () {
            var line = this.next().line, target = this.targetList();
            if (!this.take('kw', 'in')) fail('В цикле for нужно слово in. Например: for i in range(4):', line);
            var iter = this.expressionList();
            return {t: 'For', target: target, iter: iter, body: this.loopBody('for'), line: line};
        },

        targetList: function () {
            var line = this.peek().line, items = [];
            var paren = this.take('op', '(');
            do {
                if (!this.is('name')) fail('После for нужно имя переменной', line);
                items.push({t: 'Name', id: this.next().value, line: line});
            } while (this.take('op', ',') && !this.kw('in'));
            if (paren) this.expectOp(')');
            return items.length === 1 ? items[0] : {t: 'Tuple', items: items, line: line};
        },

        defStatement: function () {
            var line = this.next().line;
            var name = this.name('Напиши имя функции после def');
            this.expectOp('(', 'После имени функции нужны скобки: def ' + name + '():');
            var params = [], seen = {};
            while (!this.op(')')) {
                var param = this.name('В скобках должны быть имена параметров');
                if (seen.hasOwnProperty(param)) fail('Параметр «' + param + '» повторяется', line);
                seen[param] = true;
                var fallback = null;
                if (this.take('op', '=')) fallback = this.expression();
                else if (params.length && params[params.length - 1].fallback) {
                    fail('Параметры со значением по умолчанию пишут в конце', line);
                }
                params.push({name: param, fallback: fallback});
                if (!this.take('op', ',')) break;
            }
            this.expectOp(')', 'Не закрыта скобка после параметров');
            var loops = this.loops;
            this.loops = 0;
            this.defs++;
            var body = this.block('def');
            this.defs--;
            this.loops = loops;
            return {t: 'Def', name: name, params: params, body: body, line: line};
        },

        classStatement: function () {
            var line = this.next().line;
            var name = this.name('Напиши имя класса после class');
            var bases = [];
            if (this.take('op', '(')) {
                while (!this.op(')')) {
                    bases.push(this.expression());
                    if (!this.take('op', ',')) break;
                }
                this.expectOp(')', 'Не закрыта скобка после имени класса');
            }
            var loops = this.loops, defs = this.defs;
            this.loops = 0;
            this.defs = 0;
            var body = this.block('class');
            this.loops = loops;
            this.defs = defs;
            return {t: 'Class', name: name, bases: bases, body: body, line: line};
        },

        tryStatement: function () {
            var line = this.next().line;
            var node = {t: 'Try', body: this.block('try'), handlers: [], orelse: [], finalbody: [], line: line};
            while (this.kw('except')) {
                var at = this.next().line, type = null, name = null;
                if (!this.op(':')) {
                    type = this.expression();
                    if (this.take('kw', 'as')) name = this.name('Напиши имя после as');
                }
                node.handlers.push({type: type, name: name, body: this.block('except'), line: at});
            }
            if (node.handlers.length && this.take('kw', 'else')) node.orelse = this.block('else');
            if (this.take('kw', 'finally')) node.finalbody = this.block('finally');
            if (!node.handlers.length && !node.finalbody.length) {
                fail('После блока try нужен except или finally', line);
            }
            return node;
        },

        expressionList: function () {
            var first = this.expression();
            if (!this.op(',')) return first;
            var items = [first];
            while (this.take('op', ',')) {
                if (this.is('newline') || this.op('=') || this.op(')') || this.op(':')) break;
                items.push(this.expression());
            }
            return {t: 'Tuple', items: items, line: first.line};
        },

        expression: function () {
            if (this.kw('lambda')) return this.lambda();
            this.enter();
            var value = this.orExpr();
            if (this.take('kw', 'if')) {
                var test = this.orExpr();
                if (!this.take('kw', 'else')) fail('В записи «a if условие else b» не хватает else', value.line);
                value = {t: 'Ternary', test: test, body: value, orelse: this.expression(), line: value.line};
            }
            this.nesting--;
            return value;
        },

        lambda: function () {
            var line = this.next().line, params = [];
            while (!this.op(':')) {
                var name = this.name('После lambda пишут имена параметров: lambda x: x * 2');
                var fallback = this.take('op', '=') ? this.expression() : null;
                params.push({name: name, fallback: fallback});
                if (!this.take('op', ',')) break;
            }
            this.expectOp(':', 'В lambda после параметров нужно двоеточие');
            this.enter();
            var body = this.expression();
            this.nesting--;
            return {t: 'Lambda', params: params, body: body, line: line};
        },

        orExpr: function () {
            var left = this.andExpr();
            while (this.kw('or')) {
                var line = this.next().line;
                left = {t: 'Bool', op: 'or', left: left, right: this.andExpr(), line: line};
            }
            return left;
        },

        andExpr: function () {
            var left = this.notExpr();
            while (this.kw('and')) {
                var line = this.next().line;
                left = {t: 'Bool', op: 'and', left: left, right: this.notExpr(), line: line};
            }
            return left;
        },

        notExpr: function () {
            if (this.kw('not')) {
                var line = this.next().line;
                this.enter();
                var operand = this.notExpr();
                this.nesting--;
                return {t: 'Not', operand: operand, line: line};
            }
            return this.comparison();
        },

        comparisonOp: function () {
            var t = this.peek();
            if (t.type === 'op' && /^(==|!=|<|>|<=|>=)$/.test(t.value)) { this.next(); return t.value; }
            if (this.take('kw', 'in')) return 'in';
            if (this.kw('not') && this.peek(1).type === 'kw' && this.peek(1).value === 'in') {
                this.pos += 2;
                return 'not in';
            }
            if (this.take('kw', 'is')) return this.take('kw', 'not') ? 'is not' : 'is';
            return null;
        },

        comparison: function () {
            var left = this.bitOr(), ops = [], rights = [], line = left.line, op;
            while ((op = this.comparisonOp())) {
                ops.push(op);
                rights.push(this.bitOr());
            }
            return ops.length ? {t: 'Compare', left: left, ops: ops, rights: rights, line: line} : left;
        },

        binary: function (operators, operand) {
            var left = operand.call(this), count = 0;
            while (this.peek().type === 'op' && operators.indexOf(this.peek().value) >= 0) {
                var t = this.next();
                if (++count > 200) fail('Слишком длинное выражение', t.line);
                left = {t: 'Binary', op: t.value, left: left, right: operand.call(this), line: t.line};
            }
            return left;
        },

        bitOr: function () { return this.binary(['|'], this.bitXor); },
        bitXor: function () { return this.binary(['^'], this.bitAnd); },
        bitAnd: function () { return this.binary(['&'], this.arith); },
        arith: function () { return this.binary(['+', '-'], this.term); },
        term: function () { return this.binary(['*', '/', '//', '%'], this.factor); },

        factor: function () {
            if (this.op('-') || this.op('+')) {
                var t = this.next();
                this.enter();
                var operand = this.factor();
                this.nesting--;
                return {t: 'Unary', op: t.value, operand: operand, line: t.line};
            }
            var base = this.postfix();
            if (this.op('**')) {
                var line = this.next().line;
                this.enter();
                var exponent = this.factor();
                this.nesting--;
                return {t: 'Binary', op: '**', left: base, right: exponent, line: line};
            }
            return base;
        },

        postfix: function () {
            var node = this.atom(), count = 0;
            for (;;) {
                if (++count > 200) fail('Слишком длинное выражение', node.line);
                if (this.op('(')) node = this.call(node);
                else if (this.op('[')) node = this.index(node);
                else if (this.op('.')) {
                    this.next();
                    var line = this.peek().line;
                    node = {t: 'Attr', value: node, name: this.name('После точки нужно имя'), line: line};
                } else return node;
            }
        },

        call: function (func) {
            var line = this.next().line, args = [], keywords = [];
            while (!this.op(')')) {
                if (this.is('name') && this.peek(1).type === 'op' && this.peek(1).value === '=') {
                    var key = this.next().value;
                    this.next();
                    keywords.push({name: key, value: this.expression()});
                } else {
                    var arg = this.expression();
                    if (this.kw('for')) arg = this.comprehension(arg);
                    args.push(arg);
                }
                if (!this.take('op', ',')) break;
            }
            if (!this.take('op', ')')) {
                if (this.is('str') || this.is('name') || this.is('num')) fail('Не хватает запятой между значениями', line);
                fail('Не закрыта скобка )', line);
            }
            return {t: 'Call', func: func, args: args, keywords: keywords, line: line};
        },

        index: function (value) {
            var line = this.next().line, start = null, stop = null, step = null;
            if (!this.op(':')) start = this.expression();
            if (!this.op(':')) {
                this.expectOp(']', 'Не закрыта скобка ]');
                return {t: 'Index', value: value, index: start, line: line};
            }
            this.next();
            if (!this.op(':') && !this.op(']')) stop = this.expression();
            if (this.take('op', ':') && !this.op(']')) step = this.expression();
            this.expectOp(']', 'Не закрыта скобка ]');
            return {t: 'Slice', value: value, start: start, stop: stop, step: step, line: line};
        },

        comprehension: function (element) {
            this.next();
            var line = element.line, target = this.targetList();
            if (!this.take('kw', 'in')) fail('Не хватает слова in', line);
            var iter = this.orExpr(), test = null;
            if (this.take('kw', 'if')) test = this.orExpr();
            return {t: 'Comprehension', element: element, target: target, iter: iter, test: test, line: line};
        },

        atom: function () {
            var t = this.next(), line = t.line;
            if (t.type === 'num') return {t: 'Num', value: t.value.value, float: t.value.float, line: line};
            if (t.type === 'str' || t.type === 'fstr') {
                var parts = [t];
                while (this.is('str') || this.is('fstr')) parts.push(this.next());
                return this.stringNode(parts, line);
            }
            if (t.type === 'name') return {t: 'Name', id: t.value, line: line};
            if (t.type === 'kw') {
                if (t.value === 'True') return {t: 'Const', value: true, line: line};
                if (t.value === 'False') return {t: 'Const', value: false, line: line};
                if (t.value === 'None') return {t: 'Const', value: null, line: line};
            }
            if (t.type === 'op' && t.value === '(') {
                if (this.take('op', ')')) return {t: 'Tuple', items: [], line: line};
                var inner = this.expression();
                if (this.kw('for')) inner = this.comprehension(inner);
                else if (this.op(',')) {
                    var items = [inner];
                    while (this.take('op', ',') && !this.op(')')) items.push(this.expression());
                    inner = {t: 'Tuple', items: items, line: line};
                }
                this.expectOp(')', 'Не закрыта скобка )');
                return inner;
            }
            if (t.type === 'op' && t.value === '[') return this.listDisplay(line);
            if (t.type === 'op' && t.value === '{') return this.dictDisplay(line);
            if (t.type === 'newline' || t.type === 'eof') return fail('Строка не закончена', line);
            return fail('Здесь не должно быть «' + t.value + '»', line);
        },

        listDisplay: function (line) {
            var items = [];
            if (!this.op(']')) {
                var first = this.expression();
                if (this.kw('for')) {
                    var comp = this.comprehension(first);
                    this.expectOp(']', 'Не закрыта скобка ]');
                    return comp;
                }
                items.push(first);
                while (this.take('op', ',') && !this.op(']')) items.push(this.expression());
            }
            this.expectOp(']', 'Не хватает запятой или скобки ]');
            return {t: 'List', items: items, line: line};
        },

        dictDisplay: function (line) {
            var keys = [], values = [];
            if (!this.op('}')) {
                var first = this.expression();
                if (!this.op(':')) {
                    var items = [first];
                    while (this.take('op', ',') && !this.op('}')) items.push(this.expression());
                    this.expectOp('}', 'Не закрыта скобка }');
                    return {t: 'Set', items: items, line: line};
                }
                this.next();
                keys.push(first);
                values.push(this.expression());
                if (!this.take('op', ',')) {
                    this.expectOp('}', 'Не закрыта скобка }');
                    return {t: 'Dict', keys: keys, values: values, line: line};
                }
            }
            while (!this.op('}')) {
                keys.push(this.expression());
                this.expectOp(':', 'В словаре пишут «ключ: значение»');
                values.push(this.expression());
                if (!this.take('op', ',')) break;
            }
            this.expectOp('}', 'Не закрыта скобка }');
            return {t: 'Dict', keys: keys, values: values, line: line};
        },

        stringNode: function (parts, line) {
            var pieces = [], self = this;
            parts.forEach(function (part) {
                if (part.type === 'str') pieces.push(part.value);
                else self.fstring(part.value, line, pieces);
            });
            if (pieces.every(function (p) { return typeof p === 'string'; })) {
                return {t: 'Str', value: pieces.join(''), line: line};
            }
            return {t: 'FString', pieces: pieces, line: line};
        },

        fstring: function (text, line, pieces) {
            var plain = '', i = 0;
            while (i < text.length) {
                var c = text[i];
                if ((c === '{' || c === '}') && text[i + 1] === c) { plain += c; i += 2; continue; }
                if (c === '}') fail('В f-строке лишняя скобка }', line);
                if (c !== '{') { plain += c; i++; continue; }
                var depth = 1, j = i + 1, quote = null;
                for (; j < text.length; j++) {
                    var d = text[j];
                    if (quote) { if (d === quote) quote = null; continue; }
                    if (d === '"' || d === "'") quote = d;
                    else if (d === '{' || d === '[' || d === '(') depth++;
                    else if (d === '}' || d === ']' || d === ')') { depth--; if (!depth) break; }
                }
                if (depth) fail('В f-строке не закрыта скобка {', line);
                var inner = text.slice(i + 1, j), spec = '';
                var found = /:([<>^]?\d*,?(\.\d+)?[fdeg%]?)$/.exec(inner);
                if (found) { spec = found[1]; inner = inner.slice(0, found.index); }
                if (!inner.trim()) fail('В f-строке пустые скобки {}', line);
                var sub = new Parser(tokenize(inner.trim()));
                sub.nesting = this.nesting + 1;
                var expr = sub.expression();
                if (!sub.is('newline') && !sub.is('eof')) fail('Ошибка внутри {} в f-строке', line);
                setLine(expr, line);
                pieces.push(plain);
                pieces.push({expr: expr, spec: spec});
                plain = '';
                i = j + 1;
            }
            pieces.push(plain);
        }
    };

    function setLine(node, line) {
        if (!node || typeof node !== 'object') return;
        if (Array.isArray(node)) { node.forEach(function (n) { setLine(n, line); }); return; }
        if (node.t) node.line = line;
        Object.keys(node).forEach(function (key) { if (key !== 'value' || node.t) setLine(node[key], line); });
    }

    function parse(source) {
        return new Parser(tokenize(source)).program();
    }

    /** Number of statements (for the stars) and the constructs used (for level rules). */
    function analyze(tree) {
        var size = 0, uses = {}, calls = {};
        function walk(node) {
            if (!node || typeof node !== 'object') return;
            if (Array.isArray(node)) { node.forEach(walk); return; }
            if (node.t === 'Call' && node.func.t === 'Name') {
                calls[node.func.id] = true;
                if (/^(tuple|dict|set|input)$/.test(node.func.id)) uses[node.func.id] = true;
            }
            if (node.t === 'Call' && node.func.t === 'Attr') calls[node.func.name] = true;
            if (node.t === 'For') uses['for'] = true;
            if (node.t === 'While') uses['while'] = true;
            if (node.t === 'If') { uses['if'] = true; if (node.orelse.length) uses['else'] = true; }
            if (node.t === 'Def') uses.def = true;
            if (node.t === 'Return') uses['return'] = true;
            if (node.t === 'List' || node.t === 'Comprehension') uses.list = true;
            if (node.t === 'Comprehension') uses.comprehension = true;
            if (node.t === 'Index' || node.t === 'Slice') uses.index = true;
            if (node.t === 'FString') uses.fstring = true;
            if (node.t === 'Assign') uses.variable = true;
            if (node.t === 'Class') {
                uses['class'] = true;
                if (node.bases.length) uses.inherit = true;
            }
            if (node.t === 'Try') uses['try'] = true;
            if (node.t === 'Raise') uses.raise = true;
            if (node.t === 'Lambda') uses.lambda = true;
            if (node.t === 'Dict') uses.dict = true;
            if (node.t === 'Set') uses.set = true;
            if (node.t === 'Tuple' && node.items.length) uses.tuple = true;
            if (/^(Expr|Assign|AugAssign|If|While|For|Def|Return|Break|Continue|Global|Import|Class|Try|Raise|Del|Assert)$/
                    .test(node.t)) size++;
            Object.keys(node).forEach(function (key) {
                if (typeof node[key] === 'object') walk(node[key]);
            });
        }
        walk(tree);
        return {size: size, uses: uses, calls: calls};
    }

    // ---------------------------------------------------------------- values

    function PyFloat(v) { this.v = v; }
    function PyTuple(items) { this.items = items; }
    function PyRange(start, stop, step) { this.start = start; this.stop = stop; this.step = step; }
    PyRange.prototype.length = function () {
        return Math.max(0, Math.ceil((this.stop - this.start) / this.step));
    };
    function PyDict() { this.map = new Map(); }
    function PySet() { this.map = new Map(); }
    function PyFunc(node, defaults, locals) {
        this.node = node;
        this.defaults = defaults;
        this.locals = locals;
        this.owner = null;  // the class of a method, for super()
    }
    /** gen: fn is a generator function (it may wait for the page, as input() does). */
    function PyBuiltin(name, fn, gen) { this.name = name; this.fn = fn; this.gen = !!gen; }
    function PyModule(name, members) { this.name = name; this.members = members; }
    var objects = 0;
    function PyClass(name, bases, attrs, builtin) {
        this.name = name;
        this.bases = bases;
        this.attrs = attrs || new Map();
        this.builtin = !!builtin;
        this.id = ++objects;
    }
    function PyInstance(cls) { this.cls = cls; this.attrs = new Map(); this.id = ++objects; }
    function PyBound(func, self) { this.func = func; this.self = self; }
    function PySuper(cls, self) { this.cls = cls; this.self = self; }

    /** Method resolution order: the class, then its bases depth first, each class once. */
    function mro(cls) {
        var out = [];
        (function walk(c, depth) {
            if (depth > 30 || out.indexOf(c) >= 0) return;
            out.push(c);
            c.bases.forEach(function (b) { walk(b, depth + 1); });
        })(cls, 0);
        return out;
    }

    function findAttr(cls, name, after) {
        var order = mro(cls);
        for (var i = after ? order.indexOf(after) + 1 : 0; i < order.length; i++) {
            if (order[i].attrs.has(name)) return order[i].attrs.get(name);
        }
        return undefined;
    }

    function isSubclass(cls, parent) { return mro(cls).indexOf(parent) >= 0; }

    /** A user method of an instance (__str__, __eq__ ...), or null. */
    function special(v, name) {
        if (!(v instanceof PyInstance)) return null;
        var method = findAttr(v.cls, name);
        return method instanceof PyFunc ? method : null;
    }

    function typeName(v) {
        if (v === null) return 'None';
        if (typeof v === 'boolean') return 'bool';
        if (typeof v === 'number') return 'число';
        if (v instanceof PyFloat) return 'число';
        if (typeof v === 'string') return 'строка';
        if (Array.isArray(v)) return 'список';
        if (v instanceof PyTuple) return 'кортеж';
        if (v instanceof PyDict) return 'словарь';
        if (v instanceof PySet) return 'множество';
        if (v instanceof PyRange) return 'range';
        if (v instanceof PyModule) return 'модуль';
        if (v instanceof PyInstance) return v.cls.name;
        if (v instanceof PyClass) return 'класс';
        return 'функция';
    }

    function isNumber(v) { return typeof v === 'number' || typeof v === 'boolean' || v instanceof PyFloat; }
    function toNum(v) { return v instanceof PyFloat ? v.v : Number(v); }

    function makeNum(value, isFloat, line) {
        if (!isFinite(value)) fail('Слишком большое число', line);
        if (isFloat) return new PyFloat(value);
        if (Math.abs(value) > Number.MAX_SAFE_INTEGER) fail('Слишком большое число', line);
        return value === 0 ? 0 : value;
    }

    function floatText(v) {
        if (Math.abs(v) >= 1e16) return v.toExponential();
        if (Number.isInteger(v)) return v.toFixed(1);
        return String(v);
    }

    function quote(text) {
        var q = text.indexOf("'") >= 0 && text.indexOf('"') < 0 ? '"' : "'";
        return q + text.replace(/\\/g, '\\\\').replace(/\n/g, '\\n').split(q).join('\\' + q) + q;
    }

    // Both walk nested containers, so the output is cut off at MAX_LEN and cycles at a fixed depth.
    function repr(v, depth) {
        depth = depth || 0;
        if (typeof v === 'string') return quote(v);
        if (v === null) return 'None';
        if (v === true) return 'True';
        if (v === false) return 'False';
        if (typeof v === 'number') return String(v);
        if (v instanceof PyFloat) return floatText(v.v);
        if (v instanceof PyRange) {
            return 'range(' + v.start + ', ' + v.stop + (v.step === 1 ? '' : ', ' + v.step) + ')';
        }
        if (v instanceof PyModule) return "<module '" + v.name + "'>";
        if (v instanceof PyFunc) return '<function ' + v.node.name + '>';
        if (v instanceof PyBuiltin) return TYPES[v.name] ? "<class '" + v.name + "'>" : '<function ' + v.name + '>';
        if (v instanceof PyClass) return "<class '" + v.name + "'>";
        if (v instanceof PyBound) return '<method ' + v.func.node.name + '>';
        if (v instanceof PySuper) return '<super>';
        if (v instanceof PyInstance) return instanceText(v, false);
        var open, close, parts = [], size = 0, items;
        if (depth > 8) return '...';
        if (v instanceof PySet && !v.map.size) return 'set()';
        if (v instanceof PyDict) {
            open = '{'; close = '}';
            items = Array.from(v.map.values());
        } else if (v instanceof PySet) {
            open = '{'; close = '}';
            items = Array.from(v.map.values());
        } else {
            open = v instanceof PyTuple ? '(' : '[';
            close = v instanceof PyTuple ? ')' : ']';
            items = v instanceof PyTuple ? v.items : v;
        }
        for (var i = 0; i < items.length && size < MAX_LEN; i++) {
            charge(1);
            var text = v instanceof PyDict ? repr(items[i][0], depth + 1) + ': ' + repr(items[i][1], depth + 1)
                : repr(items[i], depth + 1);
            size += text.length + 2;
            parts.push(text);
        }
        if (i < items.length) parts.push('...');
        if (v instanceof PyTuple && items.length === 1) close = ',)';
        return open + parts.join(', ') + close;
    }

    function str(v) {
        if (typeof v === 'string') return v;
        if (v instanceof PyInstance) return instanceText(v, true);
        return repr(v);
    }

    // Built-in types: type(x) gives these functions, and isinstance() takes them.
    var TYPES = {int: 1, float: 1, str: 1, bool: 1, list: 1, tuple: 1, dict: 1, set: 1, range: 1, NoneType: 1};

    function typeOf(v) {
        if (v === null) return 'NoneType';
        if (typeof v === 'boolean') return 'bool';
        if (typeof v === 'number') return 'int';
        if (v instanceof PyFloat) return 'float';
        if (typeof v === 'string') return 'str';
        if (Array.isArray(v)) return 'list';
        if (v instanceof PyTuple) return 'tuple';
        if (v instanceof PyDict) return 'dict';
        if (v instanceof PySet) return 'set';
        if (v instanceof PyRange) return 'range';
        return null;
    }

    /** print() and str() of an object: __str__, then __repr__; an exception shows its message. */
    function instanceText(v, asStr) {
        var method = (asStr && special(v, '__str__')) || special(v, '__repr__');
        if (method && meter) {
            var text = meter.callSync(method, [v], meter.line);
            if (typeof text !== 'string') fail('__str__ должен вернуть строку', meter.line, 'TypeError');
            return text;
        }
        var args = v.attrs.get('args');
        if (meter && isSubclass(v.cls, meter.exceptions.Exception) && args instanceof PyTuple) {
            if (!asStr) return v.cls.name + repr(args);
            return args.items.length === 1 ? str(args.items[0]) : args.items.length ? repr(args) : '';
        }
        if (v.text) return v.text();
        return '<' + v.cls.name + ' object>';
    }

    function truthy(v) {
        if (v === null || v === false) return false;
        if (typeof v === 'number') return v !== 0;
        if (v instanceof PyFloat) return v.v !== 0;
        if (typeof v === 'string' || Array.isArray(v)) return v.length > 0;
        if (v instanceof PyTuple) return v.items.length > 0;
        if (v instanceof PyDict || v instanceof PySet) return v.map.size > 0;
        if (v instanceof PyRange) return v.length() > 0;
        var length = special(v, '__len__');
        if (length && meter) return truthy(meter.callSync(length, [v], meter.line));
        return true;
    }

    function equals(a, b, depth) {
        depth = depth || 0;
        if (a === b || depth > 20) return a === b;
        if (isNumber(a) && isNumber(b)) return toNum(a) === toNum(b);
        if (Array.isArray(a) && Array.isArray(b)) return sameItems(a, b, depth);
        if (a instanceof PyTuple && b instanceof PyTuple) return sameItems(a.items, b.items, depth);
        if (a instanceof PyDict && b instanceof PyDict) {
            if (a.map.size !== b.map.size) return false;
            return Array.from(a.map.entries()).every(function (e) {
                return b.map.has(e[0]) && equals(e[1][1], b.map.get(e[0])[1], depth + 1);
            });
        }
        if (a instanceof PySet && b instanceof PySet) {
            return a.map.size === b.map.size && Array.from(a.map.keys()).every(function (k) { return b.map.has(k); });
        }
        var eq = special(a, '__eq__');
        if (eq && meter) return truthy(meter.callSync(eq, [a, b], meter.line));
        return a === b;
    }

    function sameItems(a, b, depth) {
        return a.length === b.length && a.every(function (x, i) {
            charge(1);
            return equals(x, b[i], depth + 1);
        });
    }

    function compare(a, b, line, depth) {
        if (isNumber(a) && isNumber(b)) return toNum(a) - toNum(b);
        if (typeof a === 'string' && typeof b === 'string') return a < b ? -1 : a > b ? 1 : 0;
        var x = a instanceof PyTuple ? a.items : a, y = b instanceof PyTuple ? b.items : b;
        if (Array.isArray(x) && Array.isArray(y) && (depth || 0) < 20) {
            for (var i = 0; i < Math.min(x.length, y.length); i++) {
                charge(1);
                if (!equals(x[i], y[i])) return compare(x[i], y[i], line, (depth || 0) + 1);
            }
            return x.length - y.length;
        }
        var less = special(a, '__lt__');
        if (less && meter) {
            if (truthy(meter.callSync(less, [a, b], line))) return -1;
            var back = special(b, '__lt__');
            return back && truthy(meter.callSync(back, [b, a], line)) ? 1 : 0;
        }
        return fail('Нельзя сравнить: ' + typeName(a) + ' и ' + typeName(b), line, 'TypeError');
    }

    function dictKey(v, line) {
        if (typeof v === 'string') return 's' + v;
        if (isNumber(v)) return 'n' + toNum(v);
        if (v === null) return 'none';
        if (v instanceof PyTuple) {
            // Length-prefixed parts: escaping would double the key at every level of nesting.
            var key = 't';
            for (var i = 0; i < v.items.length; i++) {
                charge(1);
                var part = dictKey(v.items[i], line);
                key += part.length + ':' + part;
                checkLength(key.length, line);
            }
            return key;
        }
        if (v instanceof PyInstance || v instanceof PyClass) return 'o' + v.id;
        return fail(typeName(v) + ' не может быть ключом словаря или элементом множества', line, 'TypeError');
    }

    /** Items of anything a for loop can walk; ranges stay lazy. */
    function iterator(v, line) {
        if (v instanceof PyRange) {
            var i = 0, count = v.length();
            if (count > MAX_RANGE) fail('range слишком большой (больше ' + MAX_RANGE + ')', line);
            return function () { return i < count ? {value: v.start + v.step * i++} : null; };
        }
        var items = null;
        if (typeof v === 'string') items = Array.from(v);
        else if (Array.isArray(v)) items = v;
        else if (v instanceof PyTuple) items = v.items;
        else if (v instanceof PyDict) items = Array.from(v.map.values()).map(function (e) { return e[0]; });
        else if (v instanceof PySet) items = Array.from(v.map.values());
        else if (isNumber(v)) fail('Число нельзя перебирать. Нужно range(' + repr(v) + ')', line, 'TypeError');
        else fail('Это нельзя перебирать: ' + typeName(v), line, 'TypeError');
        var k = 0;
        return function () { return k < items.length ? {value: items[k++]} : null; };
    }

    function toList(v, line) {
        if (Array.isArray(v)) {
            charge(v.length);
            return v.slice();
        }
        var next = iterator(v, line), out = [], item;
        while ((item = next())) {
            out.push(item.value);
            if (out.length > MAX_LEN) fail('Список слишком большой', line);
        }
        charge(out.length);
        return out;
    }

    function checkLength(n, line) {
        if (n > MAX_LEN) fail('Слишком длинное значение (больше ' + MAX_LEN + ')', line);
    }

    function asInt(v, what, line) {
        if (typeof v === 'number' || typeof v === 'boolean') return Number(v);
        return fail(what + ': нужно целое число, а здесь ' + typeName(v) +
                    (v instanceof PyFloat ? ' с точкой' : ''), line, 'TypeError');
    }

    function position(index, length, line) {
        var i = asInt(index, 'Номер элемента', line);
        if (i < 0) i += length;
        if (i < 0 || i >= length) {
            fail('Нет элемента с номером ' + asInt(index, 'Номер', line) + ': всего ' + length +
                 ', номера начинаются с 0', line, 'IndexError');
        }
        return i;
    }

    function addValues(a, b, line) {
        if (isNumber(a) && isNumber(b)) {
            return makeNum(toNum(a) + toNum(b), a instanceof PyFloat || b instanceof PyFloat, line);
        }
        if (typeof a === 'string' && typeof b === 'string') {
            checkLength(a.length + b.length, line);
            charge((a.length + b.length) >> 4);
            return a + b;
        }
        if (Array.isArray(a) && Array.isArray(b)) {
            checkLength(a.length + b.length, line);
            charge(a.length + b.length);
            return a.concat(b);
        }
        if (a instanceof PyTuple && b instanceof PyTuple) {
            checkLength(a.items.length + b.items.length, line);
            charge(a.items.length + b.items.length);
            return new PyTuple(a.items.concat(b.items));
        }
        if (typeof a === 'string' || typeof b === 'string') {
            return fail('Нельзя сложить ' + typeName(a) + ' и ' + typeName(b) + '. Число в строку: str(...)', line,
                        'TypeError');
        }
        return fail('Нельзя сложить ' + typeName(a) + ' и ' + typeName(b), line, 'TypeError');
    }

    function repeat(seq, times, line) {
        var n = Math.max(0, asInt(times, 'Повторить', line));
        var items = seq instanceof PyTuple ? seq.items : seq;
        checkLength(items.length * n, line);
        charge(typeof seq === 'string' ? (items.length * n) >> 4 : items.length * n);
        if (typeof seq === 'string') return seq.repeat(n);
        var out = [];
        for (var i = 0; i < n && items.length; i++) {
            for (var k = 0; k < items.length; k++) out.push(items[k]);
        }
        return seq instanceof PyTuple ? new PyTuple(out) : out;
    }

    function setOperation(op, a, b, line) {
        var out = new PySet();
        charge(a.map.size + b.map.size);
        a.map.forEach(function (value, key) {
            var inB = b.map.has(key);
            if (op === '|' || (op === '&' && inB) || ((op === '-' || op === '^') && !inB)) out.map.set(key, value);
        });
        if (op === '|' || op === '^') {
            b.map.forEach(function (value, key) { if (!a.map.has(key)) out.map.set(key, value); });
        }
        checkLength(out.map.size, line);
        return out;
    }

    function arithmetic(op, a, b, line) {
        if (a instanceof PySet && b instanceof PySet && /^[|&^-]$/.test(op)) return setOperation(op, a, b, line);
        if (op === '|' || op === '&' || op === '^') {
            if ((typeof a !== 'number' && typeof a !== 'boolean') || (typeof b !== 'number' && typeof b !== 'boolean')) {
                return fail('Действие «' + op + '» работает с целыми числами и множествами', line, 'TypeError');
            }
            var bits = op === '|' ? Number(a) | Number(b) : op === '&' ? Number(a) & Number(b) : Number(a) ^ Number(b);
            return typeof a === 'boolean' && typeof b === 'boolean' ? !!bits : bits;
        }
        if (op === '+') return addValues(a, b, line);
        if (op === '*') {
            if (typeof a === 'string' || Array.isArray(a) || a instanceof PyTuple) return repeat(a, b, line);
            if (typeof b === 'string' || Array.isArray(b) || b instanceof PyTuple) return repeat(b, a, line);
        }
        if (!isNumber(a) || !isNumber(b)) {
            return fail('Действие «' + op + '» не работает с: ' + typeName(a) + ' и ' + typeName(b), line, 'TypeError');
        }
        var x = toNum(a), y = toNum(b), isFloat = a instanceof PyFloat || b instanceof PyFloat;
        if ((op === '/' || op === '//' || op === '%') && y === 0) fail('На ноль делить нельзя', line, 'ZeroDivisionError');
        if (op === '-') return makeNum(x - y, isFloat, line);
        if (op === '*') return makeNum(x * y, isFloat, line);
        if (op === '/') return makeNum(x / y, true, line);
        if (op === '//') return makeNum(Math.floor(x / y), isFloat, line);
        if (op === '%') return makeNum(((x % y) + y) % y, isFloat, line);
        var power = Math.pow(x, y);
        if (isNaN(power)) fail('Такую степень посчитать нельзя', line);
        return makeNum(power, isFloat || y < 0, line);
    }

    function contains(needle, hay, line) {
        if (typeof hay === 'string') {
            if (typeof needle !== 'string') fail('В строке можно искать только строку', line);
            return hay.indexOf(needle) >= 0;
        }
        if (hay instanceof PyDict || hay instanceof PySet) return hay.map.has(dictKey(needle, line));
        if (hay instanceof PyRange) {
            if (!isNumber(needle)) return false;
            var n = toNum(needle), step = (n - hay.start) / hay.step;
            return Number.isInteger(step) && step >= 0 && step < hay.length();
        }
        var next = iterator(hay, line), item;
        while ((item = next())) {
            charge(1);
            if (equals(item.value, needle)) return true;
        }
        return false;
    }

    function sliceValue(value, start, stop, step, line) {
        var items = value instanceof PyTuple ? value.items : value;
        if (typeof items !== 'string' && !Array.isArray(items)) fail('Срез можно брать у строки и списка', line);
        if (typeof items === 'string') items = Array.from(items);
        var s = step === null ? 1 : asInt(step, 'Шаг', line);
        if (s === 0) fail('Шаг среза не может быть 0', line);
        var n = items.length;
        function bound(v, fallback) {
            if (v === null) return fallback;
            var i = asInt(v, 'Граница среза', line);
            if (i < 0) i += n;
            return Math.min(Math.max(i, s < 0 ? -1 : 0), s < 0 ? n - 1 : n);
        }
        charge(n);
        var from = bound(start, s < 0 ? n - 1 : 0), to = bound(stop, s < 0 ? -1 : n), out = [];
        for (var i = from; s > 0 ? i < to : i > to; i += s) out.push(items[i]);
        if (typeof value === 'string') return out.join('');
        return value instanceof PyTuple ? new PyTuple(out) : out;
    }

    /** Python's exponent has at least two digits: 1.5e+07. */
    function exponent(text) { return text.replace(/e([+-])(\d)$/, 'e$10$2'); }

    /** The "g" format: fixed or exponent by the size of the number, without trailing zeros. */
    function general(x, digits) {
        if (x === 0) return '0';
        var p = Math.max(digits, 1), power = Math.floor(Math.log10(Math.abs(Number(x.toPrecision(p)))));
        var text = power >= -4 && power < p ? x.toFixed(Math.max(p - 1 - power, 0)) : x.toExponential(p - 1);
        var parts = text.split('e');
        if (parts[0].indexOf('.') >= 0) parts[0] = parts[0].replace(/\.?0+$/, '');
        return exponent(parts.join('e'));
    }

    function groups(text) {
        var parts = text.split('.');
        parts[0] = parts[0].replace(/\B(?=(\d{3})+$)/g, ',');
        return parts.join('.');
    }

    function formatValue(value, spec, line) {
        if (!spec) return str(value);
        var m = /^([<>^]?)(\d*)(,?)(\.(\d+))?([fdeg%]?)$/.exec(spec);
        if (!m) fail('Не знаю формат «' + spec + '»', line, 'ValueError');
        var text, kind = m[6], digits = m[5] === undefined ? 6 : Math.min(Number(m[5]), 20);
        if (kind === 'd') {
            if (!isNumber(value) || value instanceof PyFloat) fail('Формат «d» только для целых чисел', line);
            text = String(toNum(value));
        } else if (kind === 'e' || kind === 'g' || kind === '%') {
            if (!isNumber(value)) fail('Формат «' + spec + '» только для чисел', line);
            var x = toNum(value);
            text = kind === 'e' ? exponent(x.toExponential(digits)) : kind === 'g' ? general(x, digits)
                : (x * 100).toFixed(digits) + '%';
        } else if (m[4] !== undefined || kind) {
            if (!isNumber(value)) fail('Формат «' + spec + '» только для чисел', line);
            text = toNum(value).toFixed(digits);
        } else text = str(value);
        if (m[3]) {
            if (!isNumber(value)) fail('Формат «,» только для чисел', line);
            if (!/e/.test(text)) text = groups(text);
        }
        var width = Math.min(Number(m[2] || 0), 100), pad = width - text.length;
        if (pad <= 0) return text;
        if (!m[1] && m[2].charAt(0) === '0' && isNumber(value)) {
            var sign = text.charAt(0) === '-' ? '-' : '';
            return sign + '0'.repeat(pad) + text.slice(sign.length);
        }
        var align = m[1] || (isNumber(value) ? '>' : '<');
        if (align === '<') return text + ' '.repeat(pad);
        if (align === '>') return ' '.repeat(pad) + text;
        return ' '.repeat(Math.floor(pad / 2)) + text + ' '.repeat(Math.ceil(pad / 2));
    }

    // ---------------------------------------------------------------- methods

    function count(args, name, min, max, line) {
        if (args.length < min || args.length > max) {
            fail(name + ': неверное количество значений в скобках', line);
        }
    }

    function checkKeywords(name, kwargs, allowed, line) {
        Object.keys(kwargs).forEach(function (key) {
            if (!allowed || allowed.indexOf(key) < 0) fail(name + ': «' + key + '=» в ПитонЛенде не поддерживается', line);
        });
    }

    var NO_ARGUMENTS = ['upper', 'lower', 'capitalize', 'title', 'isdigit', 'isalpha', 'isupper', 'islower',
                        'isalnum', 'isspace', 'swapcase', 'keys', 'values', 'items', 'reverse', 'clear', 'copy'];

    function needString(v, name, line) {
        if (typeof v !== 'string') fail(name + ': нужна строка', line);
        return v;
    }

    var STRING_METHODS = {
        upper: function (s) { return s.toUpperCase(); },
        lower: function (s) { return s.toLowerCase(); },
        capitalize: function (s) { return s.charAt(0).toUpperCase() + s.slice(1).toLowerCase(); },
        title: function (s) {
            return s.toLowerCase().replace(/(^|\s|-)(\S)/g, function (m, a, b) { return a + b.toUpperCase(); });
        },
        strip: function (s, args, line) {
            count(args, 'strip', 0, 1, line);
            if (!args.length) return s.trim();
            var chars = needString(args[0], 'strip', line), from = 0, to = s.length;
            while (from < to && chars.indexOf(s[from]) >= 0) from++;
            while (to > from && chars.indexOf(s[to - 1]) >= 0) to--;
            return s.slice(from, to);
        },
        isdigit: function (s) { return /^\d+$/.test(s); },
        isalpha: function (s) { return /^[A-Za-zЀ-ӿ]+$/.test(s); },
        isupper: function (s) { return s !== s.toLowerCase() && s === s.toUpperCase(); },
        islower: function (s) { return s !== s.toUpperCase() && s === s.toLowerCase(); },
        split: function (s, args, line) {
            count(args, 'split', 0, 1, line);
            if (!args.length) return s.split(/\s+/).filter(Boolean);
            if (!needString(args[0], 'split', line)) fail('split: разделитель не может быть пустым', line);
            return s.split(args[0]);
        },
        join: function (s, args, line) {
            count(args, 'join', 1, 1, line);
            var items = toList(args[0], line);
            items.forEach(function (x) { needString(x, 'join', line); });
            var total = items.reduce(function (n, x) { return n + x.length + s.length; }, 0);
            checkLength(total - s.length, line);
            return items.join(s);
        },
        replace: function (s, args, line) {
            count(args, 'replace', 2, 2, line);
            var parts = s.split(needString(args[0], 'replace', line));
            var value = needString(args[1], 'replace', line);
            checkLength(parts.reduce(function (n, p) { return n + p.length; }, 0) +
                        value.length * (parts.length - 1), line);
            return parts.join(value);
        },
        count: function (s, args, line) {
            count(args, 'count', 1, 1, line);
            var sub = needString(args[0], 'count', line);
            return sub ? s.split(sub).length - 1 : s.length + 1;
        },
        find: function (s, args, line) {
            count(args, 'find', 1, 1, line);
            return s.indexOf(needString(args[0], 'find', line));
        },
        startswith: function (s, args, line) {
            count(args, 'startswith', 1, 1, line);
            return s.indexOf(needString(args[0], 'startswith', line)) === 0;
        },
        endswith: function (s, args, line) {
            count(args, 'endswith', 1, 1, line);
            return s.slice(s.length - needString(args[0], 'endswith', line).length) === args[0];
        },
        lstrip: function (s, args, line) {
            count(args, 'lstrip', 0, 1, line);
            var chars = args.length ? needString(args[0], 'lstrip', line) : ' \t\n', from = 0;
            while (from < s.length && chars.indexOf(s[from]) >= 0) from++;
            return s.slice(from);
        },
        rstrip: function (s, args, line) {
            count(args, 'rstrip', 0, 1, line);
            var chars = args.length ? needString(args[0], 'rstrip', line) : ' \t\n', to = s.length;
            while (to > 0 && chars.indexOf(s[to - 1]) >= 0) to--;
            return s.slice(0, to);
        },
        index: function (s, args, line) {
            count(args, 'index', 1, 1, line);
            var i = s.indexOf(needString(args[0], 'index', line));
            if (i < 0) fail('index: в строке нет ' + quote(args[0]), line, 'ValueError');
            return i;
        },
        isalnum: function (s) { return /^[A-Za-zЀ-ӿ0-9]+$/.test(s); },
        isspace: function (s) { return /^\s+$/.test(s); },
        swapcase: function (s) {
            return Array.from(s).map(function (c) {
                return c === c.toUpperCase() ? c.toLowerCase() : c.toUpperCase();
            }).join('');
        },
        center: function (s, args, line) { return pad(s, args, line, 'center'); },
        ljust: function (s, args, line) { return pad(s, args, line, 'ljust'); },
        rjust: function (s, args, line) { return pad(s, args, line, 'rjust'); },
        zfill: function (s, args, line) {
            count(args, 'zfill', 1, 1, line);
            var width = Math.min(asInt(args[0], 'zfill', line), MAX_LEN), sign = /^[+-]/.test(s) ? s[0] : '';
            var body = s.slice(sign.length);
            return sign + '0'.repeat(Math.max(0, width - s.length)) + body;
        },
        format: function (s, args, line, kwargs) {
            var next = 0;
            var out = s.replace(/\{\{|\}\}|\{([^{}:]*)(?::([^{}]*))?\}/g, function (all, name, spec) {
                if (all === '{{') return '{';
                if (all === '}}') return '}';
                if (name === '') {
                    if (next >= args.length) fail('format: не хватает значений', line, 'IndexError');
                    return formatValue(args[next++], spec, line);
                }
                if (/^\d+$/.test(name)) {
                    if (Number(name) >= args.length) fail('format: нет значения номер ' + name, line, 'IndexError');
                    return formatValue(args[Number(name)], spec, line);
                }
                if (!Object.prototype.hasOwnProperty.call(kwargs, name)) {
                    fail('format: нет значения «' + name + '»', line, 'KeyError');
                }
                return formatValue(kwargs[name], spec, line);
            });
            checkLength(out.length, line);
            return out;
        }
    };

    function pad(s, args, line, how) {
        count(args, how, 1, 2, line);
        var width = Math.min(asInt(args[0], how, line), MAX_LEN);
        var fill = args.length > 1 ? needString(args[1], how, line) : ' ';
        if (fill.length !== 1) fail(how + ': заполнитель должен быть одним знаком', line, 'TypeError');
        var extra = Math.max(0, width - s.length);
        if (how === 'ljust') return s + fill.repeat(extra);
        if (how === 'rjust') return fill.repeat(extra) + s;
        var left = Math.floor(extra / 2);
        return fill.repeat(left) + s + fill.repeat(extra - left);
    }

    function indexOfValue(list, value) {
        for (var i = 0; i < list.length; i++) {
            charge(1);
            if (equals(list[i], value)) return i;
        }
        return -1;
    }

    /** key: a function (key=...) or null; the order of equal items is kept, as in Python. */
    function sortList(list, reverse, line, key) {
        charge(list.length * 8);
        var pairs = list.map(function (x, i) { return [key ? callKey(key, x, line) : x, i, x]; });
        pairs.sort(function (a, b) { return compare(a[0], b[0], line) * (reverse ? -1 : 1) || a[1] - b[1]; });
        for (var i = 0; i < pairs.length; i++) list[i] = pairs[i][2];
        return list;
    }

    function callKey(key, value, line) {
        if (!meter) fail('key: функция недоступна', line);
        return meter.callSync(key, [value], line);
    }

    var LIST_METHODS = {
        append: function (list, args, line) {
            count(args, 'append', 1, 1, line);
            checkLength(list.length + 1, line);
            list.push(args[0]);
            return null;
        },
        extend: function (list, args, line) {
            count(args, 'extend', 1, 1, line);
            var extra = toList(args[0], line);
            checkLength(list.length + extra.length, line);
            Array.prototype.push.apply(list, extra);
            return null;
        },
        insert: function (list, args, line) {
            count(args, 'insert', 2, 2, line);
            checkLength(list.length + 1, line);
            list.splice(asInt(args[0], 'insert', line), 0, args[1]);
            return null;
        },
        pop: function (list, args, line) {
            count(args, 'pop', 0, 1, line);
            if (!list.length) fail('pop: список пуст', line, 'IndexError');
            var i = args.length ? position(args[0], list.length, line) : list.length - 1;
            return list.splice(i, 1)[0];
        },
        remove: function (list, args, line) {
            count(args, 'remove', 1, 1, line);
            var i = indexOfValue(list, args[0]);
            if (i < 0) fail('remove: в списке нет ' + repr(args[0]), line, 'ValueError');
            list.splice(i, 1);
            return null;
        },
        index: function (list, args, line) {
            count(args, 'index', 1, 1, line);
            var i = indexOfValue(list, args[0]);
            if (i < 0) fail('index: в списке нет ' + repr(args[0]), line, 'ValueError');
            return i;
        },
        count: function (list, args, line) {
            count(args, 'count', 1, 1, line);
            charge(list.length);
            return list.filter(function (x) { return equals(x, args[0]); }).length;
        },
        sort: function (list, args, line, kwargs) {
            count(args, 'sort', 0, 0, line);
            sortList(list, truthy(kwargs.reverse || false), line, kwargs.key || null);
            return null;
        },
        reverse: function (list) { list.reverse(); return null; },
        clear: function (list) { list.length = 0; return null; },
        copy: function (list) { return list.slice(); }
    };

    var DICT_METHODS = {
        get: function (d, args, line) {
            count(args, 'get', 1, 2, line);
            var entry = d.map.get(dictKey(args[0], line));
            return entry ? entry[1] : args.length > 1 ? args[1] : null;
        },
        keys: function (d) { return Array.from(d.map.values()).map(function (e) { return e[0]; }); },
        values: function (d) { return Array.from(d.map.values()).map(function (e) { return e[1]; }); },
        items: function (d) {
            return Array.from(d.map.values()).map(function (e) { return new PyTuple([e[0], e[1]]); });
        },
        pop: function (d, args, line) {
            count(args, 'pop', 1, 2, line);
            var key = dictKey(args[0], line), entry = d.map.get(key);
            if (!entry) {
                if (args.length > 1) return args[1];
                fail('pop: в словаре нет ключа ' + repr(args[0]), line, 'KeyError');
            }
            d.map.delete(key);
            return entry[1];
        },
        setdefault: function (d, args, line) {
            count(args, 'setdefault', 1, 2, line);
            var key = dictKey(args[0], line);
            if (!d.map.has(key)) {
                checkLength(d.map.size + 1, line);
                d.map.set(key, [args[0], args.length > 1 ? args[1] : null]);
            }
            return d.map.get(key)[1];
        },
        update: function (d, args, line) {
            count(args, 'update', 1, 1, line);
            dictPairs(args[0], line).forEach(function (pair) {
                checkLength(d.map.size + 1, line);
                d.map.set(dictKey(pair[0], line), pair);
            });
            return null;
        },
        clear: function (d) { d.map.clear(); return null; },
        copy: function (d) {
            var out = new PyDict();
            d.map.forEach(function (entry, key) { out.map.set(key, [entry[0], entry[1]]); });
            return out;
        }
    };

    /** [key, value] pairs of a dictionary or of a list of pairs. */
    function dictPairs(v, line) {
        if (v instanceof PyDict) return Array.from(v.map.values());
        return toList(v, line).map(function (pair) {
            var two = toList(pair, line);
            if (two.length !== 2) fail('Для словаря нужны пары (ключ, значение)', line, 'ValueError');
            return two;
        });
    }

    var TUPLE_METHODS = {
        count: function (t, args, line) { return LIST_METHODS.count(t.items, args, line); },
        index: function (t, args, line) { return LIST_METHODS.index(t.items, args, line); }
    };

    function setOf(v, line) {
        var out = new PySet();
        toList(v, line).forEach(function (x) { out.map.set(dictKey(x, line), x); });
        return out;
    }

    var SET_METHODS = {
        add: function (set, args, line) {
            count(args, 'add', 1, 1, line);
            checkLength(set.map.size + 1, line);
            set.map.set(dictKey(args[0], line), args[0]);
            return null;
        },
        remove: function (set, args, line) {
            count(args, 'remove', 1, 1, line);
            if (!set.map.delete(dictKey(args[0], line))) {
                fail('remove: в множестве нет ' + repr(args[0]), line, 'KeyError');
            }
            return null;
        },
        discard: function (set, args, line) {
            count(args, 'discard', 1, 1, line);
            set.map.delete(dictKey(args[0], line));
            return null;
        },
        pop: function (set, args, line) {
            count(args, 'pop', 0, 0, line);
            if (!set.map.size) fail('pop: множество пусто', line, 'KeyError');
            var first = set.map.entries().next().value;
            set.map.delete(first[0]);
            return first[1];
        },
        union: function (set, args, line) {
            count(args, 'union', 1, 1, line);
            return setOperation('|', set, setOf(args[0], line), line);
        },
        intersection: function (set, args, line) {
            count(args, 'intersection', 1, 1, line);
            return setOperation('&', set, setOf(args[0], line), line);
        },
        difference: function (set, args, line) {
            count(args, 'difference', 1, 1, line);
            return setOperation('-', set, setOf(args[0], line), line);
        },
        issubset: function (set, args, line) {
            count(args, 'issubset', 1, 1, line);
            var other = setOf(args[0], line);
            return Array.from(set.map.keys()).every(function (k) { return other.map.has(k); });
        },
        clear: function (set) { set.map.clear(); return null; },
        copy: function (set) { return setOperation('|', set, new PySet(), 0); }
    };

    // ---------------------------------------------------------------- builtins

    function numberFrom(v, isInt, line) {
        if (isNumber(v)) return isInt ? makeNum(Math.trunc(toNum(v)), false, line) : makeNum(toNum(v), true, line);
        if (typeof v === 'string') {
            var text = v.trim();
            if (isInt ? /^[+-]?\d+$/.test(text) : /^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(text)) {
                return makeNum(Number(text), !isInt, line);
            }
            return fail('Нельзя превратить ' + quote(v) + ' в число', line, 'ValueError');
        }
        return fail('Нельзя превратить в число: ' + typeName(v), line, 'TypeError');
    }

    function extreme(args, name, sign, line, key) {
        var items = args.length === 1 ? toList(args[0], line) : args;
        if (!items.length) fail(name + ': нечего сравнивать', line, 'ValueError');
        var best = items[0], bestKey = key ? callKey(key, best, line) : best;
        for (var i = 1; i < items.length; i++) {
            var k = key ? callKey(key, items[i], line) : items[i];
            if (compare(k, bestKey, line) * sign > 0) {
                best = items[i];
                bestKey = k;
            }
        }
        return best;
    }

    function makeRange(args, line) {
        count(args, 'range', 1, 3, line);
        var n = args.map(function (a) { return asInt(a, 'range', line); });
        var range = n.length === 1 ? new PyRange(0, n[0], 1) : new PyRange(n[0], n[1], n.length > 2 ? n[2] : 1);
        if (!range.step) fail('range: шаг не может быть 0', line);
        return range;
    }

    function randomMembers(interp) {
        function randint(args, kwargs, line) {
            count(args, 'randint', 2, 2, line);
            var a = asInt(args[0], 'randint', line), b = asInt(args[1], 'randint', line);
            if (b < a) fail('randint: первое число должно быть не больше второго', line);
            return a + Math.floor(interp.random() * (b - a + 1));
        }
        function choice(args, kwargs, line) {
            count(args, 'choice', 1, 1, line);
            var items = toList(args[0], line);
            if (!items.length) fail('choice: список пуст', line);
            return items[Math.floor(interp.random() * items.length)];
        }
        function shuffle(args, kwargs, line) {
            count(args, 'shuffle', 1, 1, line);
            if (!Array.isArray(args[0])) fail('shuffle: нужен список', line, 'TypeError');
            var list = args[0];
            charge(list.length);
            for (var i = list.length - 1; i > 0; i--) {
                var j = Math.floor(interp.random() * (i + 1)), t = list[i];
                list[i] = list[j];
                list[j] = t;
            }
            return null;
        }
        return {randint: new PyBuiltin('randint', randint), choice: new PyBuiltin('choice', choice),
                shuffle: new PyBuiltin('shuffle', shuffle),
                'random': new PyBuiltin('random', function () { return new PyFloat(interp.random()); })};
    }

    function mathMembers() {
        function number(v, name, line) {
            if (!isNumber(v)) fail(name + ': нужно число', line, 'TypeError');
            return toNum(v);
        }
        function real(name, fn, min, max) {
            return new PyBuiltin(name, function (args, kwargs, line) {
                count(args, name, min || 1, max || 1, line);
                var result = fn.apply(null, args.map(function (a) { return number(a, name, line); }));
                if (isNaN(result)) fail(name + ': такое значение посчитать нельзя', line, 'ValueError');
                return makeNum(result, true, line);
            });
        }
        function whole(name, fn) {
            return new PyBuiltin(name, function (args, kwargs, line) {
                count(args, name, 1, 2, line);
                return makeNum(fn.apply(null, args.map(function (a) { return number(a, name, line); })), false, line);
            });
        }
        return {
            pi: new PyFloat(Math.PI), e: new PyFloat(Math.E),
            sqrt: real('sqrt', function (x) { return x < 0 ? NaN : Math.sqrt(x); }),
            sin: real('sin', Math.sin), cos: real('cos', Math.cos), tan: real('tan', Math.tan),
            pow: real('pow', Math.pow, 2, 2), hypot: real('hypot', Math.hypot, 2, 2), fabs: real('fabs', Math.abs),
            asin: real('asin', Math.asin), acos: real('acos', Math.acos), atan: real('atan', Math.atan),
            atan2: real('atan2', Math.atan2, 2, 2), exp: real('exp', Math.exp),
            log: real('log', function (x, base) {
                if (x <= 0 || (base !== undefined && (base <= 0 || base === 1))) return NaN;
                return base === undefined ? Math.log(x) : Math.log(x) / Math.log(base);
            }, 1, 2),
            log10: real('log10', function (x) { return x > 0 ? Math.log10(x) : NaN; }),
            radians: real('radians', function (x) { return x * Math.PI / 180; }),
            degrees: real('degrees', function (x) { return x * 180 / Math.PI; }),
            floor: whole('floor', Math.floor), ceil: whole('ceil', Math.ceil),
            gcd: whole('gcd', function (a, b) {
                a = Math.abs(Math.trunc(a));
                b = Math.abs(Math.trunc(b || 0));
                while (b) { var t = a % b; a = b; b = t; }
                return a;
            }),
            factorial: whole('factorial', function (n) {
                if (n < 0 || n > 20 || !Number.isInteger(n)) fail('factorial: нужно целое от 0 до 20', 0, 'ValueError');
                for (var r = 1, i = 2; i <= n; i++) r *= i;
                return r;
            })
        };
    }

    /** The built-in exception classes: Exception and its subclasses. */
    function exceptionClasses() {
        var out = {};
        function make(name, base) { out[name] = new PyClass(name, base ? [out[base]] : [], null, true); }
        make('Exception');
        [['ArithmeticError', 'Exception'], ['ZeroDivisionError', 'ArithmeticError'], ['LookupError', 'Exception'],
         ['IndexError', 'LookupError'], ['KeyError', 'LookupError'], ['ValueError', 'Exception'],
         ['TypeError', 'Exception'], ['NameError', 'Exception'], ['AttributeError', 'Exception'],
         ['AssertionError', 'Exception'], ['RuntimeError', 'Exception'], ['EOFError', 'Exception']]
            .forEach(function (pair) { make(pair[0], pair[1]); });
        return out;
    }

    function builtinTable(interp) {
        var table = new Map();
        var KEYWORD_ARGS = {print: ['sep', 'end'], sorted: ['reverse', 'key'], min: ['key'], max: ['key']};
        function add(name, min, max, fn) {
            table.set(name, new PyBuiltin(name, function (args, kwargs, line) {
                checkKeywords(name, kwargs, KEYWORD_ARGS[name], line);
                count(args, name, min, max, line);
                return fn(args, line, kwargs);
            }));
        }
        add('print', 0, 100, function (args, line, kwargs) {
            var sep = kwargs.sep === undefined || kwargs.sep === null ? ' ' : needString(kwargs.sep, 'sep', line);
            var end = kwargs.end === undefined || kwargs.end === null ? '\n' : needString(kwargs.end, 'end', line);
            var text = args.map(str).join(sep) + end;
            checkLength(text.length, line);
            if (++interp.prints > MAX_PRINTS) fail('Слишком много print (больше ' + MAX_PRINTS + ')', line);
            interp.write(text);
            return null;
        });
        add('range', 1, 3, function (args, line) { return makeRange(args, line); });
        add('len', 1, 1, function (args, line) {
            var v = args[0];
            if (typeof v === 'string') return Array.from(v).length;
            if (Array.isArray(v)) return v.length;
            if (v instanceof PyTuple) return v.items.length;
            if (v instanceof PyDict || v instanceof PySet) return v.map.size;
            if (v instanceof PyRange) return v.length();
            var length = special(v, '__len__');
            if (length) return interp.callSync(length, [v], line);
            return fail('len: у значения «' + typeName(v) + '» нет длины', line, 'TypeError');
        });
        add('str', 0, 1, function (args) { return args.length ? str(args[0]) : ''; });
        add('repr', 1, 1, function (args) { return repr(args[0]); });
        add('int', 0, 1, function (args, line) { return args.length ? numberFrom(args[0], true, line) : 0; });
        add('float', 0, 1, function (args, line) {
            return args.length ? numberFrom(args[0], false, line) : new PyFloat(0);
        });
        add('bool', 0, 1, function (args) { return args.length ? truthy(args[0]) : false; });
        add('abs', 1, 1, function (args, line) {
            if (!isNumber(args[0])) fail('abs: нужно число', line);
            return makeNum(Math.abs(toNum(args[0])), args[0] instanceof PyFloat, line);
        });
        add('round', 1, 2, function (args, line) {
            if (!isNumber(args[0])) fail('round: нужно число', line);
            var digits = args.length > 1 ? asInt(args[1], 'round', line) : 0;
            var scale = Math.pow(10, digits), x = toNum(args[0]) * scale, low = Math.floor(x);
            var rounded = x - low > 0.5 ? low + 1 : x - low < 0.5 ? low : low % 2 === 0 ? low : low + 1;
            return makeNum(rounded / scale, args.length > 1 && args[0] instanceof PyFloat, line);
        });
        add('min', 1, 100, function (args, line, kwargs) { return extreme(args, 'min', -1, line, kwargs.key); });
        add('max', 1, 100, function (args, line, kwargs) { return extreme(args, 'max', 1, line, kwargs.key); });
        add('sum', 1, 2, function (args, line) {
            return toList(args[0], line).reduce(function (total, x) {
                if (typeof x === 'string') fail('sum складывает только числа', line);
                return addValues(total, x, line);
            }, args.length > 1 ? args[1] : 0);
        });
        add('sorted', 1, 1, function (args, line, kwargs) {
            return sortList(toList(args[0], line), truthy(kwargs.reverse || false), line, kwargs.key || null);
        });
        add('reversed', 1, 1, function (args, line) { return toList(args[0], line).reverse(); });
        add('list', 0, 1, function (args, line) { return args.length ? toList(args[0], line) : []; });
        add('enumerate', 1, 2, function (args, line) {
            var from = args.length > 1 ? asInt(args[1], 'enumerate', line) : 0;
            return toList(args[0], line).map(function (x, i) { return new PyTuple([i + from, x]); });
        });
        add('zip', 1, 5, function (args, line) {
            var lists = args.map(function (a) { return toList(a, line); });
            var n = Math.min.apply(null, lists.map(function (l) { return l.length; })), out = [];
            for (var i = 0; i < n; i++) out.push(new PyTuple(lists.map(function (l) { return l[i]; })));
            return out;
        });
        add('tuple', 0, 1, function (args, line) { return new PyTuple(args.length ? toList(args[0], line) : []); });
        add('set', 0, 1, function (args, line) { return args.length ? setOf(args[0], line) : new PySet(); });
        add('dict', 0, 1, function (args, line) {
            var out = new PyDict();
            if (args.length) {
                dictPairs(args[0], line).forEach(function (pair) {
                    out.map.set(dictKey(pair[0], line), [pair[0], pair[1]]);
                });
            }
            return out;
        });
        add('any', 1, 1, function (args, line) { return toList(args[0], line).some(truthy); });
        add('all', 1, 1, function (args, line) { return toList(args[0], line).every(truthy); });
        add('chr', 1, 1, function (args, line) {
            var code = asInt(args[0], 'chr', line);
            if (code < 0 || code > 0x10ffff) fail('chr: нет такого кода', line, 'ValueError');
            return String.fromCodePoint(code);
        });
        add('ord', 1, 1, function (args, line) {
            var letters = Array.from(needString(args[0], 'ord', line));
            if (letters.length !== 1) fail('ord: нужна одна буква', line, 'TypeError');
            return letters[0].codePointAt(0);
        });
        add('divmod', 2, 2, function (args, line) {
            return new PyTuple([arithmetic('//', args[0], args[1], line), arithmetic('%', args[0], args[1], line)]);
        });
        add('pow', 2, 2, function (args, line) { return arithmetic('**', args[0], args[1], line); });
        add('map', 2, 2, function (args, line) {
            return toList(args[1], line).map(function (x) { return callKey(args[0], x, line); });
        });
        add('filter', 2, 2, function (args, line) {
            return toList(args[1], line).filter(function (x) {
                return args[0] === null ? truthy(x) : truthy(callKey(args[0], x, line));
            });
        });
        add('type', 1, 1, function (args) {
            var v = args[0];
            if (v instanceof PyInstance) return v.cls;
            var name = typeOf(v);
            if (name === 'NoneType') return interp.noneType;
            return name ? table.get(name) : table.get('type');
        });
        add('isinstance', 2, 2, function (args, line) {
            var kinds = args[1] instanceof PyTuple ? args[1].items : [args[1]], v = args[0];
            return kinds.some(function (kind) {
                if (kind instanceof PyClass) return v instanceof PyInstance && isSubclass(v.cls, kind);
                if (kind instanceof PyBuiltin && TYPES[kind.name]) {
                    var own = typeOf(v);
                    return own === kind.name || (kind.name === 'int' && own === 'bool');
                }
                return fail('isinstance: вторым нужен тип или класс', line, 'TypeError');
            });
        });
        add('hasattr', 2, 2, function (args, line) {
            var v = args[0], name = needString(args[1], 'hasattr', line);
            return (v instanceof PyInstance && (v.attrs.has(name) || findAttr(v.cls, name) !== undefined)) ||
                (v instanceof PyClass && findAttr(v, name) !== undefined);
        });
        add('super', 0, 0, function (args, line) { return interp.superOf(line); });
        table.set('input', new PyBuiltin('input', function* (args, kwargs, line) {
            checkKeywords('input', kwargs, null, line);
            count(args, 'input', 0, 1, line);
            if (args.length) {
                interp.write(str(args[0]));
                yield* interp.flush();  // the question is shown before the program waits
            }
            var answer;
            if (interp.inputs) {
                if (!interp.inputs.length) fail('input(): данных больше нет', line, 'EOFError');
                answer = str(interp.inputs.shift());
            } else {
                interp.answer = null;
                yield {type: 'input', prompt: args.length ? str(args[0]) : ''};
                if (typeof interp.answer !== 'string') fail('input(): ответ не введён', line, 'EOFError');
                answer = interp.answer;
            }
            answer = answer.slice(0, 1000);
            yield {type: 'echo', text: answer + '\n'};
            return answer;
        }, true));
        var object = new PyClass('object', [], null, true);
        table.set('object', object);
        interp.exceptions = exceptionClasses();
        Object.keys(interp.exceptions).forEach(function (name) { table.set(name, interp.exceptions[name]); });
        interp.noneType = new PyBuiltin('NoneType', function (args, kwargs, line) {
            return fail('NoneType нельзя вызвать', line, 'TypeError');
        });
        return table;
    }

    // ---------------------------------------------------------------- evaluator

    /**
     * options.commands: {name: fn(args, interp) -> value} - the commands of the scene.
     * options.rawCommands: {name: fn(args, kwargs, line, interp) -> value} - commands that take and give Python
     * values as they are (kwargs: {name: value}); kit.makeObject builds objects for them.
     * options.globals: {name: value} - variables given by a level (plain JSON values).
     * options.random: replacement of Math.random (tests).
     * options.input: the lines input() reads; without it input() waits for the page (an 'input' event, then
     * the answer is put into interpreter.answer).
     */
    function Interpreter(options) {
        options = options || {};
        this.maxSteps = options.maxSteps || MAX_STEPS;
        this.random = options.random || Math.random;
        this.globals = new Map();
        this.queue = [];
        this.steps = 0;
        this.work = 0;
        this.depth = 0;
        this.prints = 0;
        this.output = '';
        this.line = 0;
        this.frames = [];
        this.handling = [];
        this.inputs = options.input ? options.input.slice() : null;
        this.answer = null;
        this.builtins = builtinTable(this);
        var self = this;
        Object.keys(options.commands || {}).forEach(function (name) {
            var fn = options.commands[name];
            self.builtins.set(name, new PyBuiltin(name, function (args, kwargs, line) {
                if (Object.keys(kwargs).length) fail(name + ': пиши значения без имён', line);
                var result = fn(args.map(function (a) { return plain(a); }), line);
                return result === undefined ? null : fromPlain(result);
            }));
        });
        Object.keys(options.rawCommands || {}).forEach(function (name) {
            var fn = options.rawCommands[name];
            self.builtins.set(name, new PyBuiltin(name, function (args, kwargs, line) {
                var result = fn(args, kwargs, line, self);
                return result === undefined ? null : result;
            }));
        });
        Object.keys(options.globals || {}).forEach(function (name) {
            self.globals.set(name, fromPlain(options.globals[name]));
        });
    }

    var objectTypes = {};

    /**
     * An object of the scene (a planet, a satellite): attributes are read and set with a dot, methods are
     * {name: fn(args, kwargs, line)}, text() gives what print() shows. Objects of one typeName share a type.
     */
    function makeObject(typeName, attrs, methods, text) {
        var cls = objectTypes[typeName] || (objectTypes[typeName] = new PyClass(typeName, [], null, true));
        var object = new PyInstance(cls);
        Object.keys(attrs || {}).forEach(function (name) { object.attrs.set(name, attrs[name]); });
        Object.keys(methods || {}).forEach(function (name) {
            object.attrs.set(name, new PyBuiltin(name, methods[name]));
        });
        if (text) object.text = text;
        return object;
    }

    /** Values for the scene: numbers and strings stay, the rest becomes its text. */
    function plain(v) {
        if (v instanceof PyFloat) return v.v;
        if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean' || v === null) return v;
        return repr(v);
    }

    function fromPlain(v) {
        if (Array.isArray(v)) return v.map(fromPlain);
        if (typeof v === 'number') return Number.isInteger(v) ? v : new PyFloat(v);
        if (v && typeof v === 'object') {
            var d = new PyDict();
            Object.keys(v).forEach(function (key) { d.map.set('s' + key, [key, fromPlain(v[key])]); });
            return d;
        }
        return v;
    }

    function distance(a, b) {
        var rows = [], i, j;
        for (i = 0; i <= a.length; i++) rows[i] = [i];
        for (j = 0; j <= b.length; j++) rows[0][j] = j;
        for (i = 1; i <= a.length; i++) {
            for (j = 1; j <= b.length; j++) {
                rows[i][j] = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1,
                                      rows[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
            }
        }
        return rows[a.length][b.length];
    }

    Interpreter.prototype = {
        emit: function (event) { this.queue.push(event); },

        write: function (text) {
            this.output += text;
            checkLength(this.output.length / 5, this.line);
            this.emit({type: 'print', text: text});
        },

        unknownName: function (name, line) {
            var lower = name.toLowerCase();
            if (KEYWORDS.hasOwnProperty(lower) && lower !== name) {
                return fail('Python различает буквы: напиши «' + lower + '» с маленькой', line);
            }
            if (this.builtins.has(lower) && lower !== name) {
                return fail('Python различает буквы: напиши «' + lower + '»', line);
            }
            var best = null, score = 3;
            var names = Array.from(this.builtins.keys()).concat(Array.from(this.globals.keys()));
            names.forEach(function (candidate) {
                var d = distance(lower, candidate.toLowerCase());
                if (d < score && d < name.length / 2 + 0.5) { best = candidate; score = d; }
            });
            return fail('Не знаю слово «' + name + '».' +
                        (best ? ' Может быть, «' + best + '»?' : ' Строки пишут в кавычках.'), line, 'NameError');
        },

        lookup: function (name, scope, line) {
            if (scope.locals) {
                if (scope.locals.has(name)) return scope.locals.get(name);
                if (scope.assigned.has(name)) {
                    fail('Переменная «' + name + '» внутри функции ещё не получила значение (или нужно global ' +
                         name + ')', line, 'NameError');
                }
                for (var outer = scope.parent; outer; outer = outer.parent) {
                    if (outer.locals && outer.locals.has(name)) return outer.locals.get(name);
                }
            }
            if (this.globals.has(name)) return this.globals.get(name);
            if (this.builtins.has(name)) return this.builtins.get(name);
            return this.unknownName(name, line);
        },

        store: function (name, value, scope) {
            if (scope.locals && !scope.globalNames.has(name)) scope.locals.set(name, value);
            else this.globals.set(name, value);
        },

        step: function (line) {
            this.line = line;
            if (++this.steps > this.maxSteps) {
                fail('Программа работает слишком долго. Похоже на бесконечный цикл', line);
            }
        },

        flush: function* () {
            while (this.queue.length) yield this.queue.shift();
        },

        /** The whole run: yields events {type: 'line' | 'print' | 'tick' | scene events}. */
        run: function* (tree) {
            var scope = {locals: null};
            try {
                yield* this.block(tree, scope);
            } catch (error) {
                yield* this.flush();
                if (error instanceof PyError) {
                    if (!error.line) error.line = this.line;
                    throw error;
                }
                if (error instanceof RangeError) fail('Слишком много вложенных вызовов', this.line);
                throw error;
            }
        },

        block: function* (statements, scope) {
            for (var i = 0; i < statements.length; i++) {
                var signal = yield* this.exec(statements[i], scope);
                if (signal) return signal;
            }
            return null;
        },

        exec: function* (node, scope) {
            meter = this;
            this.step(node.line);
            if (node.t !== 'Def') yield {type: 'line', line: node.line};
            if (this.steps % TICK_EVERY === 0) yield {type: 'tick'};
            var value;
            switch (node.t) {
            case 'Expr':
                yield* this.eval(node.value, scope);
                return null;
            case 'Assign':
                value = yield* this.eval(node.value, scope);
                for (var i = 0; i < node.targets.length; i++) yield* this.assign(node.targets[i], value, scope);
                return null;
            case 'AugAssign':
                yield* this.augment(node, scope);
                return null;
            case 'If':
                value = yield* this.eval(node.test, scope);
                return yield* this.block(truthy(value) ? node.body : node.orelse, scope);
            case 'While':
                for (;;) {
                    if (!truthy(yield* this.eval(node.test, scope))) return null;
                    var inner = yield* this.block(node.body, scope);
                    if (inner && inner.k === 'break') return null;
                    if (inner && inner.k === 'return') return inner;
                    this.step(node.line);
                    if (this.steps % TICK_EVERY === 0) yield {type: 'tick'};
                }
            case 'For':
                var next = iterator(yield* this.eval(node.iter, scope), node.line), item, first = true;
                while ((item = next())) {
                    if (!first) {
                        this.step(node.line);
                        yield {type: 'line', line: node.line};
                    }
                    first = false;
                    yield* this.assign(node.target, item.value, scope);
                    var signal = yield* this.block(node.body, scope);
                    if (signal && signal.k === 'break') return null;
                    if (signal && signal.k === 'return') return signal;
                }
                return null;
            case 'Def':
                yield* this.define(node, scope);
                return null;
            case 'Return':
                value = node.value ? yield* this.eval(node.value, scope) : null;
                return {k: 'return', value: value};
            case 'Break':
                return {k: 'break'};
            case 'Continue':
                return {k: 'continue'};
            case 'Global':
                if (scope.locals) node.names.forEach(function (n) { scope.globalNames.add(n); });
                return null;
            case 'Import':
                this.importModule(node, scope);
                return null;
            case 'Class':
                yield* this.defineClass(node, scope);
                return null;
            case 'Try':
                return yield* this.tryBlock(node, scope);
            case 'Raise':
                yield* this.raise(node, scope);
                return null;
            case 'Del':
                for (var d = 0; d < node.targets.length; d++) yield* this.remove(node.targets[d], scope);
                return null;
            case 'Assert':
                if (!truthy(yield* this.eval(node.test, scope))) {
                    var note = node.message ? str(yield* this.eval(node.message, scope)) : '';
                    fail('assert: условие не выполнено' + (note ? ': ' + note : ''), node.line, 'AssertionError');
                }
                return null;
            default:
                return null;
            }
        },

        defineClass: function* (node, scope) {
            var bases = [];
            for (var i = 0; i < node.bases.length; i++) {
                var base = yield* this.eval(node.bases[i], scope);
                if (!(base instanceof PyClass)) fail('В скобках после имени класса пишут другой класс', node.line, 'TypeError');
                bases.push(base);
            }
            if (!node.assigned) {
                node.assigned = new Set();
                node.globalNames = new Set();
                collectAssigned(node.body, node.assigned, node.globalNames);
            }
            var inner = {locals: new Map(), assigned: node.assigned, globalNames: node.globalNames,
                         parent: scope.locals ? scope : null, isClass: true};
            yield* this.block(node.body, inner);
            var cls = new PyClass(node.name, bases, inner.locals);
            inner.locals.forEach(function (value) {
                if (value instanceof PyFunc && !value.owner) value.owner = cls;
            });
            this.store(node.name, cls, scope);
        },

        /** The exception object of an error caught by except. */
        exceptionOf: function (error) {
            if (!error.value) {
                var cls = this.exceptions[error.kind] || this.exceptions.Exception;
                error.value = new PyInstance(cls);
                error.value.attrs.set('args', new PyTuple([error.message]));
            }
            return error.value;
        },

        tryBlock: function* (node, scope) {
            var signal = null, failure = null;
            try {
                var caught = null;
                try {
                    signal = yield* this.block(node.body, scope);
                } catch (error) {
                    if (!(error instanceof PyError) || !error.kind) throw error;
                    caught = error;
                }
                if (caught) {
                    var value = this.exceptionOf(caught), handler = null;
                    for (var i = 0; i < node.handlers.length && !handler; i++) {
                        var type = node.handlers[i].type ? yield* this.eval(node.handlers[i].type, scope) : null;
                        if (!type || this.matches(value, type, node.handlers[i].line)) handler = node.handlers[i];
                    }
                    if (!handler) throw caught;
                    if (handler.name) this.store(handler.name, value, scope);
                    this.handling.push(caught);
                    try {
                        signal = yield* this.block(handler.body, scope);
                    } finally {
                        this.handling.pop();
                    }
                } else if (node.orelse.length && !signal) {
                    signal = yield* this.block(node.orelse, scope);
                }
            } catch (error) {
                if (!(error instanceof PyError)) throw error;
                failure = error;
            }
            if (node.finalbody.length) {
                var last = yield* this.block(node.finalbody, scope);
                if (last) return last;
            }
            if (failure) throw failure;
            return signal;
        },

        matches: function (value, type, line) {
            var kinds = type instanceof PyTuple ? type.items : [type];
            return kinds.some(function (kind) {
                if (!(kind instanceof PyClass)) fail('После except пишут класс ошибки, например ValueError', line, 'TypeError');
                return isSubclass(value.cls, kind);
            });
        },

        raise: function* (node, scope) {
            if (!node.value) {
                if (!this.handling.length) fail('raise без ошибки пишут только внутри except', node.line, 'RuntimeError');
                throw this.handling[this.handling.length - 1];
            }
            var value = yield* this.eval(node.value, scope);
            if (value instanceof PyClass) value = yield* this.instantiate(value, [], {}, node.line);
            if (!(value instanceof PyInstance) || !isSubclass(value.cls, this.exceptions.Exception)) {
                fail('raise: нужна ошибка, например raise ValueError("текст")', node.line, 'TypeError');
            }
            var text = str(value);
            var error = new PyError(value.cls.name + (text ? ': ' + text : ''), node.line, value.cls.name);
            error.value = value;
            throw error;
        },

        remove: function* (target, scope) {
            if (target.t === 'Name') {
                var own = scope.locals && !scope.globalNames.has(target.id) ? scope.locals : this.globals;
                if (!own.delete(target.id)) fail('Нет переменной «' + target.id + '»', target.line, 'NameError');
                return;
            }
            var box = yield* this.eval(target.value, scope);
            if (target.t === 'Attr') {
                if (!(box instanceof PyInstance) || !box.attrs.delete(target.name)) {
                    fail('Нет атрибута «' + target.name + '»', target.line, 'AttributeError');
                }
                return;
            }
            var index = yield* this.eval(target.index, scope);
            if (Array.isArray(box)) box.splice(position(index, box.length, target.line), 1);
            else if (box instanceof PyDict) {
                if (!box.map.delete(dictKey(index, target.line))) {
                    fail('В словаре нет ключа ' + repr(index), target.line, 'KeyError');
                }
            } else fail('Здесь нельзя удалять элементы: ' + typeName(box), target.line, 'TypeError');
        },

        importModule: function (node, scope) {
            var make = Object.prototype.hasOwnProperty.call(MODULES, node.module) ? MODULES[node.module] : null;
            if (!make) fail('В ПитонЛенде есть модули: ' + Object.keys(MODULES).join(', '), node.line);
            var members = make(this, node.line), self = this;
            if (!node.names) {
                this.store(node.alias || node.module, new PyModule(node.module, members), scope);
                return;
            }
            if (node.names[0] === '*') {
                Object.keys(members).forEach(function (name) { self.store(name, members[name], scope); });
                return;
            }
            node.names.forEach(function (name, i) {
                if (!Object.prototype.hasOwnProperty.call(members, name)) {
                    fail('В ' + node.module + ' нет «' + name + '»', node.line);
                }
                self.store((node.aliases && node.aliases[i]) || name, members[name], scope);
            });
        },

        /** Calls a function given to a library (a button's command, a key handler) after the program has ended. */
        callback: function* (func, args) {
            this.steps = 0;
            this.work = 0;
            this.depth = 0;
            meter = this;
            try {
                if (func instanceof PyBuiltin) {
                    if (func.gen) yield* func.fn(args, {}, this.line);
                    else func.fn(args, {}, this.line);
                    yield* this.flush();
                } else if (func instanceof PyFunc) {
                    yield* this.invoke(func, args.slice(0, func.node.params.length), {}, func.node.line);
                } else if (func instanceof PyBound) {
                    // A method as a button's command: command=self.click
                    var all = [func.self].concat(args).slice(0, func.func.node.params.length);
                    yield* this.invoke(func.func, all, {}, func.func.node.line);
                } else {
                    fail('Здесь нужна функция', this.line);
                }
            } catch (error) {
                yield* this.flush();
                if (error instanceof PyError) {
                    if (!error.line) error.line = this.line;
                    throw error;
                }
                if (error instanceof RangeError) fail('Слишком много вложенных вызовов', this.line);
                throw error;
            }
        },

        define: function* (node, scope) {
            var defaults = [];
            for (var i = 0; i < node.params.length; i++) {
                var fallback = node.params[i].fallback;
                defaults.push(fallback ? {value: yield* this.eval(fallback, scope)} : null);
            }
            if (!node.assigned) {
                node.assigned = new Set(node.params.map(function (p) { return p.name; }));
                node.globalNames = new Set();
                collectAssigned(node.body, node.assigned, node.globalNames);
                node.globalNames.forEach(function (n) { node.assigned.delete(n); });
            }
            // A method sees the names around its class, not the names inside the class body.
            var closure = scope.isClass ? scope.parent : scope.locals ? scope : null;
            this.store(node.name, new PyFunc(node, defaults, closure), scope);
        },

        assign: function* (target, value, scope) {
            if (target.t === 'Name') {
                this.store(target.id, value, scope);
                return;
            }
            if (target.t === 'Index') {
                var box = yield* this.eval(target.value, scope);
                var index = yield* this.eval(target.index, scope);
                this.setItem(box, index, value, target.line);
                return;
            }
            if (target.t === 'Attr') {
                this.setAttr(yield* this.eval(target.value, scope), target.name, value, target.line);
                return;
            }
            var items = toList(value, target.line);
            if (items.length !== target.items.length) {
                fail('Слева ' + target.items.length + ' переменных, а значений ' + items.length, target.line);
            }
            for (var i = 0; i < items.length; i++) yield* this.assign(target.items[i], items[i], scope);
        },

        setAttr: function (obj, name, value, line) {
            var attrs = obj instanceof PyInstance ? obj.attrs : obj instanceof PyClass && !obj.builtin ? obj.attrs : null;
            if (!attrs) fail('У значения «' + typeName(obj) + '» нельзя задать «.' + name + '»', line, 'AttributeError');
            if (!attrs.has(name)) checkLength(attrs.size + 1, line);
            attrs.set(name, value);
        },

        setItem: function (box, index, value, line) {
            if (Array.isArray(box)) box[position(index, box.length, line)] = value;
            else if (box instanceof PyDict) {
                checkLength(box.map.size + 1, line);
                box.map.set(dictKey(index, line), [index, value]);
            } else if (typeof box === 'string') {
                fail('Букву в строке изменить нельзя. Составь новую строку', line, 'TypeError');
            } else if (box instanceof PyTuple) {
                fail('Кортеж изменить нельзя. Нужно менять: возьми список', line, 'TypeError');
            } else fail('Здесь нельзя менять элементы: ' + typeName(box), line, 'TypeError');
        },

        getItem: function (box, index, line) {
            if (box instanceof PyDict) {
                var entry = box.map.get(dictKey(index, line));
                if (!entry) fail('В словаре нет ключа ' + repr(index), line, 'KeyError');
                return entry[1];
            }
            if (typeof box === 'string') {
                var letters = Array.from(box);
                return letters[position(index, letters.length, line)];
            }
            if (Array.isArray(box)) return box[position(index, box.length, line)];
            if (box instanceof PyTuple) return box.items[position(index, box.items.length, line)];
            if (box instanceof PyRange) return box.start + box.step * position(index, box.length(), line);
            return fail('У значения «' + typeName(box) + '» нет элементов', line, 'TypeError');
        },

        augment: function* (node, scope) {
            var target = node.target, box, index, old;
            if (target.t === 'Name') old = this.lookup(target.id, scope, node.line);
            else if (target.t === 'Attr') {
                box = yield* this.eval(target.value, scope);
                old = this.attribute(box, target.name, node.line);
            } else {
                box = yield* this.eval(target.value, scope);
                index = yield* this.eval(target.index, scope);
                old = this.getItem(box, index, node.line);
            }
            var value = yield* this.eval(node.value, scope);
            var result;
            if (node.op === '+' && Array.isArray(old)) {
                LIST_METHODS.extend(old, [value], node.line);
                result = old;
            } else result = arithmetic(node.op, old, value, node.line);
            if (target.t === 'Name') this.store(target.id, result, scope);
            else if (target.t === 'Attr') this.setAttr(box, target.name, result, node.line);
            else this.setItem(box, index, result, node.line);
        },

        eval: function* (node, scope) {
            var i, items, value;
            switch (node.t) {
            case 'Num':
                return node.float ? new PyFloat(node.value) : node.value;
            case 'Str':
            case 'Const':
                return node.value;
            case 'Name':
                return this.lookup(node.id, scope, node.line);
            case 'FString':
                var text = '';
                for (i = 0; i < node.pieces.length; i++) {
                    var piece = node.pieces[i];
                    if (typeof piece === 'string') text += piece;
                    else text += formatValue(yield* this.eval(piece.expr, scope), piece.spec, node.line);
                    checkLength(text.length, node.line);
                }
                return text;
            case 'List':
            case 'Tuple':
                items = [];
                for (i = 0; i < node.items.length; i++) items.push(yield* this.eval(node.items[i], scope));
                return node.t === 'List' ? items : new PyTuple(items);
            case 'Dict':
                var dict = new PyDict();
                for (i = 0; i < node.keys.length; i++) {
                    var key = yield* this.eval(node.keys[i], scope);
                    dict.map.set(dictKey(key, node.line), [key, yield* this.eval(node.values[i], scope)]);
                }
                return dict;
            case 'Set':
                var set = new PySet();
                for (i = 0; i < node.items.length; i++) {
                    value = yield* this.eval(node.items[i], scope);
                    set.map.set(dictKey(value, node.line), value);
                }
                return set;
            case 'Lambda':
                return yield* this.lambda(node, scope);
            case 'Binary':
                var left = yield* this.eval(node.left, scope);
                var right = yield* this.eval(node.right, scope);
                return arithmetic(node.op, left, right, node.line);
            case 'Unary':
                value = yield* this.eval(node.operand, scope);
                if (!isNumber(value)) fail('Знак «' + node.op + '» только для чисел', node.line, 'TypeError');
                return makeNum(node.op === '-' ? -toNum(value) : toNum(value), value instanceof PyFloat, node.line);
            case 'Not':
                return !truthy(yield* this.eval(node.operand, scope));
            case 'Bool':
                value = yield* this.eval(node.left, scope);
                if (node.op === 'or' ? truthy(value) : !truthy(value)) return value;
                return yield* this.eval(node.right, scope);
            case 'Compare':
                var a = yield* this.eval(node.left, scope);
                for (i = 0; i < node.ops.length; i++) {
                    var b = yield* this.eval(node.rights[i], scope);
                    if (!this.test(node.ops[i], a, b, node.line)) return false;
                    a = b;
                }
                return true;
            case 'Ternary':
                value = yield* this.eval(node.test, scope);
                return yield* this.eval(truthy(value) ? node.body : node.orelse, scope);
            case 'Index':
                value = yield* this.eval(node.value, scope);
                return this.getItem(value, yield* this.eval(node.index, scope), node.line);
            case 'Slice':
                value = yield* this.eval(node.value, scope);
                var bounds = [];
                for (var parts = [node.start, node.stop, node.step], k = 0; k < 3; k++) {
                    bounds.push(parts[k] ? yield* this.eval(parts[k], scope) : null);
                }
                return sliceValue(value, bounds[0], bounds[1], bounds[2], node.line);
            case 'Comprehension':
                return yield* this.comprehension(node, scope);
            case 'Attr':
                value = yield* this.eval(node.value, scope);
                return this.attribute(value, node.name, node.line);
            case 'Call':
                return yield* this.call(node, scope);
            default:
                return fail('Это пока не поддерживается', node.line);
            }
        },

        test: function (op, a, b, line) {
            if (op === '==') return equals(a, b);
            if (op === '!=') return !equals(a, b);
            if (op === 'in') return contains(a, b, line);
            if (op === 'not in') return !contains(a, b, line);
            if (op === 'is') return a === b;
            if (op === 'is not') return a !== b;
            var diff = compare(a, b, line);
            return op === '<' ? diff < 0 : op === '>' ? diff > 0 : op === '<=' ? diff <= 0 : diff >= 0;
        },

        comprehension: function* (node, scope) {
            var next = iterator(yield* this.eval(node.iter, scope), node.line), item, out = [];
            var inner = {locals: new Map(), assigned: new Set(), globalNames: new Set(),
                         parent: scope.locals ? scope : null};
            while ((item = next())) {
                meter = this;
                this.step(node.line);
                charge(1);
                if (this.steps % TICK_EVERY === 0) yield {type: 'tick'};
                yield* this.assign(node.target, item.value, inner);
                if (node.test && !truthy(yield* this.eval(node.test, inner))) continue;
                out.push(yield* this.eval(node.element, inner));
                checkLength(out.length, node.line);
            }
            return out;
        },

        lambda: function* (node, scope) {
            if (!node.def) {
                node.def = {name: '<lambda>', params: node.params, line: node.line,
                            body: [{t: 'Return', value: node.body, line: node.line}],
                            assigned: new Set(node.params.map(function (p) { return p.name; })), globalNames: new Set()};
            }
            var defaults = [];
            for (var i = 0; i < node.params.length; i++) {
                var fallback = node.params[i].fallback;
                defaults.push(fallback ? {value: yield* this.eval(fallback, scope)} : null);
            }
            return new PyFunc(node.def, defaults, scope.isClass ? scope.parent : scope.locals ? scope : null);
        },

        attribute: function (value, name, line) {
            if (value instanceof PyModule) {
                if (Object.prototype.hasOwnProperty.call(value.members, name)) return value.members[name];
                return fail('В ' + value.name + ' нет «' + name + '»', line, 'AttributeError');
            }
            var found;
            if (value instanceof PyInstance) {
                if (value.attrs.has(name)) return value.attrs.get(name);
                found = findAttr(value.cls, name);
                if (found !== undefined) return found instanceof PyFunc ? new PyBound(found, value) : found;
                if (name === '__class__') return value.cls;
                return fail('У объекта «' + value.cls.name + '» нет «.' + name + '»', line, 'AttributeError');
            }
            if (value instanceof PyClass) {
                found = findAttr(value, name);
                if (found !== undefined) return found;
                if (name === '__name__') return value.name;
                return fail('У класса «' + value.name + '» нет «.' + name + '»', line, 'AttributeError');
            }
            if (value instanceof PySuper) {
                found = findAttr(value.self.cls, name, value.cls);
                if (found === undefined && name === '__init__') {
                    var self = value.self, isError = isSubclass(self.cls, this.exceptions.Exception);
                    return new PyBuiltin('__init__', function (args) {
                        if (isError) self.attrs.set('args', new PyTuple(args.slice()));
                        return null;
                    });
                }
                if (found === undefined) return fail('super(): нет «' + name + '»', line, 'AttributeError');
                return found instanceof PyFunc ? new PyBound(found, value.self) : found;
            }
            if (name === '__name__' && (value instanceof PyFunc || value instanceof PyBuiltin)) {
                return value instanceof PyFunc ? value.node.name : value.name;
            }
            var table = typeof value === 'string' ? STRING_METHODS : Array.isArray(value) ? LIST_METHODS
                : value instanceof PyDict ? DICT_METHODS : value instanceof PySet ? SET_METHODS
                : value instanceof PyTuple ? TUPLE_METHODS : null;
            if (!table || !Object.prototype.hasOwnProperty.call(table, name)) {
                return fail('У значения «' + typeName(value) + '» нет «.' + name + '»', line, 'AttributeError');
            }
            return new PyBuiltin(name, function (args, kwargs, at) {
                checkKeywords(name, kwargs, name === 'sort' ? ['reverse', 'key'] : name === 'format' ? Object.keys(kwargs)
                    : null, at);
                if (NO_ARGUMENTS.indexOf(name) >= 0) count(args, name, 0, 0, at);
                return table[name](value, args, at, kwargs);
            });
        },

        call: function* (node, scope) {
            var func = yield* this.eval(node.func, scope);
            var args = [], kwargs = {}, i;
            for (i = 0; i < node.args.length; i++) args.push(yield* this.eval(node.args[i], scope));
            for (i = 0; i < node.keywords.length; i++) {
                kwargs['$' + node.keywords[i].name] = yield* this.eval(node.keywords[i].value, scope);
            }
            return yield* this.callValue(func, args, kwargs, node.line);
        },

        /** Calls anything callable; kwargs keys start with "$" (a plain object must not hold "__proto__"). */
        callValue: function* (func, args, kwargs, line) {
            if (func instanceof PyBuiltin) {
                var named = Object.create(null);
                Object.keys(kwargs).forEach(function (key) { named[key.slice(1)] = kwargs[key]; });
                this.line = line;
                var result;
                try {
                    result = func.gen ? yield* func.fn(args, named, line) : func.fn(args, named, line);
                } catch (error) {
                    if (error instanceof PyError && !error.line) error.line = line;
                    throw error;
                }
                yield* this.flush();
                return result;
            }
            if (func instanceof PyBound) return yield* this.invoke(func.func, [func.self].concat(args), kwargs, line);
            if (func instanceof PyClass) return yield* this.instantiate(func, args, kwargs, line);
            if (!(func instanceof PyFunc)) {
                return fail('Это не функция, скобки () не нужны', line, 'TypeError');
            }
            return yield* this.invoke(func, args, kwargs, line);
        },

        /**
         * A call from inside a built-in (key=, map(), __str__ ...): runs to the end at once. Lines are not shown;
         * the events of the scene wait in the queue and are played after the built-in.
         */
        callSync: function (func, args, line) {
            var run = this.callValue(func, args, {}, line), held = [], next;
            while (!(next = run.next()).done) {
                if (next.value.type !== 'line' && next.value.type !== 'tick') held.push(next.value);
            }
            meter = this;
            Array.prototype.push.apply(this.queue, held);
            return next.value;
        },

        instantiate: function* (cls, args, kwargs, line) {
            if (cls.name === 'object' && cls.builtin) return new PyInstance(cls);
            var obj = new PyInstance(cls);
            var isError = isSubclass(cls, this.exceptions.Exception);
            if (isError) obj.attrs.set('args', new PyTuple(args.slice()));
            var init = findAttr(cls, '__init__');
            if (init instanceof PyFunc) {
                var result = yield* this.invoke(init, [obj].concat(args), kwargs, line);
                if (result !== null) fail('__init__ ничего не возвращает (return без значения)', line, 'TypeError');
            } else if (!isError && (args.length || Object.keys(kwargs).length)) {
                fail(cls.name + '(): у класса нет __init__, значения в скобках не нужны', line, 'TypeError');
            }
            return obj;
        },

        /** super() inside a method: the next class after the method's own class. */
        superOf: function (line) {
            for (var i = this.frames.length - 1; i >= 0; i--) {
                var frame = this.frames[i];
                if (frame.func.owner && frame.self instanceof PyInstance) return new PySuper(frame.func.owner, frame.self);
            }
            return fail('super() пишут внутри метода класса', line, 'RuntimeError');
        },

        invoke: function* (func, args, kwargs, line) {
            var node = func.node, params = node.params;
            if (args.length > params.length) {
                fail(node.name + ': слишком много значений (нужно ' + params.length + ')', line, 'TypeError');
            }
            var scope = {locals: new Map(), assigned: node.assigned, globalNames: node.globalNames,
                         parent: func.locals};
            var used = 0;
            for (var i = 0; i < params.length; i++) {
                var name = params[i].name;
                var named = Object.prototype.hasOwnProperty.call(kwargs, '$' + name);
                if (named) used++;
                if (named && i < args.length) fail(node.name + ': «' + name + '» задано дважды', line, 'TypeError');
                if (i < args.length) scope.locals.set(name, args[i]);
                else if (named) scope.locals.set(name, kwargs['$' + name]);
                else if (func.defaults[i]) scope.locals.set(name, func.defaults[i].value);
                else fail(node.name + ': не хватает значения для «' + name + '»', line, 'TypeError');
            }
            if (used !== Object.keys(kwargs).length) fail(node.name + ': нет такого параметра', line, 'TypeError');
            if (++this.depth > MAX_DEPTH) {
                fail('Функция вызывает себя слишком много раз', line);
            }
            this.frames.push({func: func, self: args[0]});
            var signal;
            try {
                signal = yield* this.block(node.body, scope);
            } finally {
                this.frames.pop();
                this.depth--;
            }
            return signal && signal.k === 'return' ? signal.value : null;
        }
    };

    function collectAssigned(statements, assigned, globalNames) {
        function target(node) {
            if (node.t === 'Name') assigned.add(node.id);
            else if (node.t === 'Tuple' || node.t === 'List') node.items.forEach(target);
        }
        statements.forEach(function (node) {
            if (node.t === 'Assign') node.targets.forEach(target);
            if (node.t === 'AugAssign' || node.t === 'For') target(node.target);
            if (node.t === 'Def' || node.t === 'Class') assigned.add(node.name);
            if (node.t === 'Try') {
                collectAssigned(node.finalbody, assigned, globalNames);
                node.handlers.forEach(function (h) {
                    if (h.name) assigned.add(h.name);
                    collectAssigned(h.body, assigned, globalNames);
                });
            }
            if (node.t === 'Global') node.names.forEach(function (n) { globalNames.add(n); });
            if (node.t === 'Import') {
                (node.names ? node.names.map(function (n, i) { return (node.aliases && node.aliases[i]) || n; })
                    : [node.alias || node.module]).forEach(function (n) { assigned.add(n); });
            }
            if (node.t !== 'Def' && node.t !== 'Class') {
                if (node.body) collectAssigned(node.body, assigned, globalNames);
                if (node.orelse) collectAssigned(node.orelse, assigned, globalNames);
            }
        });
    }

    // Modules for import: name -> function (interpreter, line) giving the members. Libraries add theirs.
    var MODULES = {
        random: function (interp) { return randomMembers(interp); },
        math: function () { return mathMembers(); }
    };

    var api = {parse: parse, analyze: analyze, Interpreter: Interpreter, PyError: PyError, str: str, repr: repr,
               modules: MODULES,
               kit: {PyBuiltin: PyBuiltin, PyModule: PyModule, PyFloat: PyFloat, PyTuple: PyTuple, PyFunc: PyFunc,
                     PyDict: PyDict, PySet: PySet, PyInstance: PyInstance, fail: fail, str: str, repr: repr,
                     toNum: toNum, isNumber: isNumber, truthy: truthy, toList: toList, typeName: typeName,
                     makeObject: makeObject, fromPlain: fromPlain, plain: plain, checkKeywords: checkKeywords,
                     float: function (v) { return new PyFloat(v); }}};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.interp = api;
    }
})(this);
