/* PyLand: the program as blocks. The code text is the only source of truth: blocks are its lines arranged by
 * indentation, and every change of the blocks gives back code. No DOM here (tested with node).
 */
(function (root) {
    'use strict';

    var INDENT = '    ';
    var ID = '[A-Za-z_\\u0400-\\u04FF][A-Za-z_\\u0400-\\u04FF0-9]*';

    function pattern(text) { return new RegExp(text.replace(/ID/g, ID)); }

    // Each form: [expression, kind, parts]; a number in parts is an editable field taken from that group.
    var FORMS = [
        [/^#\s?(.*)$/, 'comment', ['# ', 1]],
        [pattern('^for (ID) in range\\((.*)\\):$'), 'loop', ['for ', 1, ' in range(', 2, '):']],
        [pattern('^for (ID(?:\\s*,\\s*ID)*) in (.*):$'), 'loop', ['for ', 1, ' in ', 2, ':']],
        [/^while (.*):$/, 'loop', ['while ', 1, ':']],
        [/^if (.*):$/, 'cond', ['if ', 1, ':']],
        [/^elif (.*):$/, 'cond', ['elif ', 1, ':']],
        [/^else:$/, 'cond', ['else:']],
        [pattern('^def (ID)\\((.*)\\):$'), 'def', ['def ', 1, '(', 2, '):']],
        [/^return (.*)$/, 'def', ['return ', 1]],
        [pattern('^class (ID)\\((.*)\\):$'), 'class', ['class ', 1, '(', 2, '):']],
        [pattern('^class (ID):$'), 'class', ['class ', 1, ':']],
        [/^try:$/, 'try', ['try:']],
        [/^except (.+) as (.+):$/, 'try', ['except ', 1, ' as ', 2, ':']],
        [/^except (.+):$/, 'try', ['except ', 1, ':']],
        [/^except:$/, 'try', ['except:']],
        [/^finally:$/, 'try', ['finally:']],
        [/^raise (.+)$/, 'try', ['raise ', 1]],
        [pattern('^import (ID)$'), 'import', ['import ', 1]],
        [pattern('^import (ID) as (ID)$'), 'import', ['import ', 1, ' as ', 2]],
        [pattern('^from (ID) import (.+)$'), 'import', ['from ', 1, ' import ', 2]],
        [/^(break|continue|pass)$/, 'loop', ['$1']],
        [/^print\((.*)\)$/, 'print', ['print(', 1, ')']],
        [/^del (.+)$/, 'var', ['del ', 1]],
        [/^global (.+)$/, 'var', ['global ', 1]],
        [pattern('^(ID(?:\\s*,\\s*ID)+)\\s*=(?!=)\\s*(.*)$'), 'var', [1, ' = ', 2]],
        [pattern('^(ID(?:\\.ID)*(?:\\[[^\\]]*\\])?)\\s*(=|\\+=|-=|\\*=|/=|//=|%=)(?!=)\\s*(.*)$'), 'var', [1, ' $2 ', 3]],
        [pattern('^((?:ID|super\\(\\))(?:\\.ID)+)\\((.*)\\)$'), 'var', ['$1(', 2, ')']],
        [pattern('^(ID)\\((.*)\\)$'), 'call', ['$1(', 2, ')']]
    ];

    var CALL_KINDS = {
        move: ['move', 'back', 'turn_right', 'turn_left', 'jump', 'take', 'go', 'right', 'left',
               'идти', 'назад', 'направо', 'налево', 'прыгнуть', 'взять'],
        look: ['say', 'hero', 'background', 'wait', 'сказать', 'герой', 'фон', 'ждать'],
        sound: ['note', 'drum', 'нота', 'барабан'],
        pen: ['color', 'width', 'pen_up', 'pen_down', 'stamp', 'clear',
              'цвет', 'толщина', 'перо_вверх', 'перо_вниз', 'штамп', 'очистить'],
        print: ['input']
    };

    function callKind(name) {
        var kinds = Object.keys(CALL_KINDS);
        for (var i = 0; i < kinds.length; i++) {
            if (CALL_KINDS[kinds[i]].indexOf(name) >= 0) return kinds[i];
        }
        return 'def';
    }

    /** Splits one line into fixed words and editable fields: {kind, parts: [string | {value, group}]}. */
    function describe(text) {
        for (var i = 0; i < FORMS.length; i++) {
            var m = FORMS[i][0].exec(text);
            if (!m) continue;
            var kind = FORMS[i][1];
            if (kind === 'call') {
                // "a(1) + b(2)" also looks like a call: only balanced brackets inside make it one.
                if (!balanced(m[2])) break;
                kind = callKind(m[1]);
            }
            var parts = FORMS[i][2].map(function (part) {
                if (typeof part === 'number') return {value: m[part], group: part};
                return part.replace(/\$(\d)/, function (all, n) { return m[Number(n)]; });
            });
            return {kind: kind, parts: parts};
        }
        return {kind: 'other', parts: [{value: text, group: 0}]};
    }

    function balanced(text) {
        var depth = 0, quote = null;
        for (var i = 0; i < text.length; i++) {
            var c = text[i];
            if (quote) {
                if (c === '\\') i++;
                else if (c === quote) quote = null;
            } else if (c === '"' || c === "'") quote = c;
            else if (c === '(') depth++;
            else if (c === ')' && --depth < 0) return false;
        }
        return depth === 0;
    }

    /** The line with a field changed. */
    function compose(parts) {
        return parts.map(function (p) { return typeof p === 'string' ? p : p.value; }).join('');
    }

    /**
     * Where a line leaves us: inside brackets or a triple-quoted string (the statement goes on), and the line
     * without its comment.
     */
    function scan(line, state) {
        var i = 0, end = line.length;
        while (i < line.length) {
            var c = line[i];
            if (state.quote) {
                if (c === '\\') i++;
                else if (line.substr(i, state.quote.length) === state.quote) {
                    i += state.quote.length - 1;
                    state.quote = '';
                }
            } else if (c === '#') {
                end = i;
                break;
            } else if (c === '"' || c === "'") {
                state.quote = line.substr(i, 3) === c + c + c ? c + c + c : c;
                i += state.quote.length - 1;
            } else if (c === '(' || c === '[' || c === '{') state.depth++;
            else if (c === ')' || c === ']' || c === '}') state.depth = Math.max(0, state.depth - 1);
            i++;
        }
        // An unclosed ordinary quote ends with its line; only triple quotes go on.
        if (state.quote.length === 1) state.quote = '';
        return line.slice(0, end);
    }

    function isContainer(node) {
        var state = {depth: 0, quote: ''};
        var code = node.text.split('\n').map(function (line) { return scan(line, state); }).join(' ');
        return /:\s*$/.test(code);
    }

    function node(text, line) { return {text: text, children: [], line: line}; }

    /** Physical lines joined into statements: [text, number of the first line]. */
    function statements(code) {
        var out = [], state = {depth: 0, quote: ''}, open = null;
        String(code).replace(/\r\n?/g, '\n').split('\n').forEach(function (raw, index) {
            if (open) open[0] += '\n' + raw;
            else if (raw.trim()) open = [raw, index + 1];
            else return;
            scan(raw, state);
            if (!state.depth && !state.quote) {
                out.push(open);
                open = null;
            }
        });
        if (open) out.push(open);
        return out;
    }

    /** Code -> list of {text, children, line}. Blank lines and lone "pass" placeholders are not shown. */
    function parse(code, keepPass) {
        var top = [], stack = [{width: -1, children: top}];
        statements(code).forEach(function (statement) {
            var raw = statement[0];
            var width = raw.match(/^[ \t]*/)[0].replace(/\t/g, INDENT).length;
            while (stack.length > 1 && width <= stack[stack.length - 1].width) stack.pop();
            var item = node(raw.trim(), statement[1]);
            stack[stack.length - 1].children.push(item);
            stack.push({width: width, children: item.children});
        });
        if (!keepPass) {
            (function strip(list) {
                for (var i = list.length - 1; i >= 0; i--) {
                    strip(list[i].children);
                    if (list[i].text === 'pass' && list.length === 1) list.splice(i, 1);
                }
            })(top);
        }
        return top;
    }

    function serialize(tree) {
        var out = [];
        (function walk(list, depth) {
            list.forEach(function (item) {
                var pad = INDENT.repeat(depth);
                out.push(pad + item.text);
                if (item.children.length) walk(item.children, depth + 1);
                // A block with nothing (or only comments) inside still has to be valid Python.
                if (isContainer(item) && item.children.every(function (c) { return c.text.charAt(0) === '#'; })) {
                    out.push(pad + INDENT + 'pass');
                }
            });
        })(tree, 0);
        return out.join('\n') + (out.length ? '\n' : '');
    }

    // A path is a list of indexes from the top: [2, 0] is the first line inside the third top line.
    function siblings(tree, path) {
        var list = tree;
        for (var i = 0; i < path.length - 1; i++) list = list[path[i]].children;
        return list;
    }

    function at(tree, path) { return siblings(tree, path)[path[path.length - 1]]; }

    // Lines that belong to the block above them: elif/else of an if, except/else/finally of a try.
    var BRANCH = /^(elif\b|else:|except\b|finally:)/;

    /** if + its elif/else (try + except/else/finally) move and disappear together. Returns [from, to). */
    function unit(list, index) {
        var from = index, to = index + 1, head = list[index].text;
        if (/^if\b/.test(head)) {
            while (to < list.length && /^(elif\b|else:)/.test(list[to].text)) to++;
        } else if (/^try:/.test(head)) {
            while (to < list.length && /^(except\b|else:|finally:)/.test(list[to].text)) to++;
        }
        return [from, to];
    }

    function pathOf(tree, item) {
        for (var i = 0; i < tree.length; i++) {
            if (tree[i] === item) return [i];
            var inner = pathOf(tree[i].children, item);
            if (inner) return [i].concat(inner);
        }
        return null;
    }

    /**
     * Adds snippet lines near the selected block: inside it when it is a container, after it otherwise.
     * Returns {code, path} with the path of the first added line.
     */
    function insert(code, selected, snippet) {
        var tree = parse(code), added = parse(snippet);
        if (!added.length) return {code: code, path: selected};
        var list = tree, index = tree.length;
        var current = selected && at(tree, selected);
        var isBranch = BRANCH.test(added[0].text);
        if (current && isBranch) {
            list = siblings(tree, selected);
            index = selected[selected.length - 1] + 1;
            var follows = /^except\b/.test(added[0].text) ? /^except\b/ : /^(elif|except)\b/;
            while (index < list.length && follows.test(list[index].text)) index++;
        } else if (current && isContainer(current)) {
            list = current.children;
            index = list.length;
        } else if (current) {
            list = siblings(tree, selected);
            index = selected[selected.length - 1] + 1;
        }
        Array.prototype.splice.apply(list, [index, 0].concat(added));
        return {code: serialize(tree), path: pathOf(tree, added[0])};
    }

    function remove(code, path) {
        var tree = parse(code), list = siblings(tree, path), range = unit(list, path[path.length - 1]);
        list.splice(range[0], range[1] - range[0]);
        var next = null;
        if (list.length) next = path.slice(0, -1).concat(Math.min(range[0], list.length - 1));
        else if (path.length > 1) next = path.slice(0, -1);
        return {code: serialize(tree), path: next};
    }

    /** direction: 'up' | 'down' | 'in' (into the block above) | 'out' (after the surrounding block). */
    function move(code, path, direction) {
        var tree = parse(code), list = siblings(tree, path), range = unit(list, path[path.length - 1]);
        var moving = list.slice(range[0], range[1]), item = moving[0];
        var same = {code: code, path: path};
        if (direction === 'up') {
            if (range[0] === 0) return same;
            var above = range[0] - 1;
            while (above > 0 && BRANCH.test(list[above].text)) above--;
            list.splice(range[0], moving.length);
            Array.prototype.splice.apply(list, [above, 0].concat(moving));
        } else if (direction === 'down') {
            if (range[1] >= list.length) return same;
            var below = unit(list, range[1]);
            var shift = below[1] - below[0];
            list.splice(range[0], moving.length);
            Array.prototype.splice.apply(list, [range[0] + shift, 0].concat(moving));
        } else if (direction === 'in') {
            var previous = list[range[0] - 1];
            if (!previous || !isContainer(previous)) return same;
            list.splice(range[0], moving.length);
            Array.prototype.push.apply(previous.children, moving);
        } else {
            if (path.length < 2) return same;
            var parentPath = path.slice(0, -1), outer = siblings(tree, parentPath);
            var after = unit(outer, parentPath[parentPath.length - 1])[1];
            list.splice(range[0], moving.length);
            Array.prototype.splice.apply(outer, [after, 0].concat(moving));
        }
        return {code: serialize(tree), path: pathOf(tree, item)};
    }

    // ---------- dragging, as in Scratch ----------
    // A slot is a place between blocks: {parent: path of the container ([] for the top), index}.

    /**
     * What a block takes with it when dragged: itself, what is inside it and everything below it in its list,
     * up to the next "def" (a function is a script of its own, and a dragged "def" takes only itself).
     */
    function stack(list, index) {
        var isDef = function (n) { return /^def\b/.test(n.text); };
        if (isDef(list[index])) return [index, index + 1];
        var to = index + 1;
        while (to < list.length && !isDef(list[to])) to++;
        return [index, to];
    }

    function slotList(tree, parent) {
        if (!parent || !parent.length) return tree;
        var owner = at(tree, parent);
        return owner && isContainer(owner) ? owner.children : null;
    }

    function inside(item, list) {
        return list.indexOf(item) >= 0 || list.some(function (m) { return !!pathOf(m.children, item); });
    }

    /** Moves the stack of the block at `from` to the slot (counted before the move). */
    function place(code, from, slot) {
        var tree = parse(code), list = siblings(tree, from), range = stack(list, from[from.length - 1]);
        var moving = list.slice(range[0], range[1]), same = {code: code, path: from};
        var target = slotList(tree, slot.parent);
        if (!target) return same;
        if (slot.parent.length && inside(at(tree, slot.parent), moving)) return same;
        var anchor = target[slot.index];
        // Into its own place: before itself, inside the moving part, or right after it.
        if (anchor && moving.indexOf(anchor) >= 0) return same;
        if (target === list && (slot.index === range[1] || (!anchor && range[1] === list.length))) return same;
        list.splice(range[0], moving.length);
        var index = anchor ? target.indexOf(anchor) : target.length;
        Array.prototype.splice.apply(target, [index, 0].concat(moving));
        return {code: serialize(tree), path: pathOf(tree, moving[0])};
    }

    /** Puts snippet lines into the slot (a block taken from the palette). */
    function insertAt(code, slot, snippet) {
        var tree = parse(code), added = parse(snippet), target = slotList(tree, slot.parent);
        if (!added.length || !target) return {code: code, path: null};
        var index = Math.max(0, Math.min(slot.index, target.length));
        Array.prototype.splice.apply(target, [index, 0].concat(added));
        return {code: serialize(tree), path: pathOf(tree, added[0])};
    }

    /** Removes the stack of the block at `from` (dropped back on the palette). */
    function removeStack(code, from) {
        var tree = parse(code), list = siblings(tree, from), range = stack(list, from[from.length - 1]);
        list.splice(range[0], range[1] - range[0]);
        return {code: serialize(tree), path: null};
    }

    /**
     * The slot nearest to the point where the dragged block's top-left corner is.
     * slots: [{x, y, parent, index}] in screen pixels. Returns null when none is within reach.
     */
    function nearest(slots, x, y, reach) {
        var best = null, bestDistance = reach || Infinity;
        slots.forEach(function (slot) {
            var dx = x - slot.x, dy = y - slot.y;
            // Being a little to the right of a slot is normal (the block is held by its middle): it costs less.
            var d = Math.sqrt((dx > 0 ? dx * 0.6 : dx) * (dx > 0 ? dx * 0.6 : dx) + dy * dy);
            if (d < bestDistance) {
                best = slot;
                bestDistance = d;
            }
        });
        return best;
    }

    function edit(code, path, text) {
        // A field being typed may read "pass" for a moment, so nothing is thrown away here.
        var tree = parse(code, true);
        at(tree, path).text = text;
        return serialize(tree);
    }

    var api = {
        parse: parse, serialize: serialize, describe: describe, compose: compose, insert: insert, remove: remove,
        move: move, edit: edit, isContainer: isContainer, stack: stack, place: place,
        insertAt: insertAt, removeStack: removeStack, nearest: nearest
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.blocks = api;
    }
})(this);
