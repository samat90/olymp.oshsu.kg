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
        [/^(break|continue|pass)$/, 'loop', ['$1']],
        [/^print\((.*)\)$/, 'print', ['print(', 1, ')']],
        [pattern('^(ID(?:\\[[^\\]]*\\])?)\\s*(=|\\+=|-=|\\*=|/=|//=|%=)(?!=)\\s*(.*)$'), 'var', [1, ' $2 ', 3]],
        [pattern('^(ID\\.ID)\\((.*)\\)$'), 'var', ['$1(', 2, ')']],
        [pattern('^(ID)\\((.*)\\)$'), 'call', ['$1(', 2, ')']]
    ];

    var CALL_KINDS = {
        move: ['идти', 'назад', 'направо', 'налево', 'прыгнуть', 'взять', 'go', 'back', 'right', 'left', 'jump',
               'take'],
        look: ['сказать', 'герой', 'фон', 'ждать', 'say', 'hero', 'background', 'wait'],
        sound: ['нота', 'барабан', 'note', 'drum'],
        pen: ['цвет', 'толщина', 'перо_вверх', 'перо_вниз', 'штамп', 'очистить', 'color', 'width', 'pen_up',
              'pen_down', 'stamp', 'clear']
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

    /** if + its elif/else move and disappear together. Returns [from, to) in the sibling list. */
    function unit(list, index) {
        var isBranch = function (n) { return /^(elif\b|else:)/.test(n.text); };
        var from = index, to = index + 1;
        if (/^if\b/.test(list[index].text)) {
            while (to < list.length && isBranch(list[to])) to++;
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
        var isBranch = /^(elif\b|else:)/.test(added[0].text);
        if (current && isBranch) {
            list = siblings(tree, selected);
            index = selected[selected.length - 1] + 1;
            while (index < list.length && /^elif\b/.test(list[index].text)) index++;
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
            while (above > 0 && /^(elif\b|else:)/.test(list[above].text)) above--;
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

    /** Drag and drop: where is 'before', 'after' or 'inside' the target. */
    function drop(code, from, to, where) {
        var tree = parse(code), list = siblings(tree, from), range = unit(list, from[from.length - 1]);
        var moving = list.slice(range[0], range[1]), target = at(tree, to);
        var same = {code: code, path: from};
        if (!target || moving.indexOf(target) >= 0 || moving.some(function (m) { return pathOf(m.children, target); })) {
            return same;
        }
        list.splice(range[0], moving.length);
        var targetPath = pathOf(tree, target);
        if (where === 'inside' && isContainer(target)) {
            Array.prototype.splice.apply(target.children, [0, 0].concat(moving));
        } else {
            var targetList = siblings(tree, targetPath), i = targetPath[targetPath.length - 1];
            if (where === 'after') i = unit(targetList, i)[1];
            Array.prototype.splice.apply(targetList, [i, 0].concat(moving));
        }
        return {code: serialize(tree), path: pathOf(tree, moving[0])};
    }

    function edit(code, path, text) {
        // A field being typed may read "pass" for a moment, so nothing is thrown away here.
        var tree = parse(code, true);
        at(tree, path).text = text;
        return serialize(tree);
    }

    var api = {
        parse: parse, serialize: serialize, describe: describe, compose: compose, insert: insert, remove: remove,
        move: move, drop: drop, edit: edit, isContainer: isContainer
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.blocks = api;
    }
})(this);
