/* PyLand: the editor with two views of one program, blocks and text. */
(function (root) {
    'use strict';

    var blocks = root.PyLand.blocks;
    var palette = root.PyLand.palette;
    var HIGHLIGHT = /(#.*$)|("(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_Ѐ-ӿ][A-Za-z_Ѐ-ӿ0-9]*)/gm;
    var KEYWORDS = ('False None True and break continue def elif else for from global if import in is not or pass ' +
                    'return while').split(' ');
    var SYMBOLS = ['    ', '(', ')', ':', '"', '=', '[', ']', '+', '-', '*', '<', '>', '_'];

    function node(tag, className, parent, text) {
        var out = document.createElement(tag);
        if (className) out.className = className;
        if (text !== undefined) out.textContent = text;
        if (parent) parent.appendChild(out);
        return out;
    }

    function button(className, parent, text, title, onClick) {
        var out = node('button', className, parent, text);
        out.type = 'button';
        if (title) {
            out.title = title;
            out.setAttribute('aria-label', title);
        }
        out.addEventListener('click', onClick);
        return out;
    }

    function escapeHtml(text) {
        return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function highlight(code) {
        var out = '', last = 0, m;
        HIGHLIGHT.lastIndex = 0;
        while ((m = HIGHLIGHT.exec(code))) {
            var kind = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'n' : KEYWORDS.indexOf(m[4]) >= 0 ? 'k'
                : code[HIGHLIGHT.lastIndex] === '(' ? 'f' : '';
            out += escapeHtml(code.slice(last, m.index));
            out += kind ? '<span class="pl-t' + kind + '">' + escapeHtml(m[0]) + '</span>' : escapeHtml(m[0]);
            last = HIGHLIGHT.lastIndex;
        }
        return out + escapeHtml(code.slice(last)) + '\n';
    }

    /**
     * options: code, view ('blocks' | 'both' | 'code'), blocks (palette keys, or null for all groups),
     * strings, onChange(code).
     */
    function Editor(box, options) {
        this.box = box;
        this.options = options;
        this.s = options.strings;
        this.code = options.code || '';
        this.selected = null;
        this.current = 0;
        this.errorLine = 0;
        this.allowBlocks = options.view !== 'code';
        this.view = options.view === 'blocks' ? 'blocks' : 'code';
        this.build();
        this.setView(this.view);
    }

    Editor.prototype = {
        build: function () {
            var self = this, s = this.s;
            var bar = node('div', 'pl-views', this.box);
            this.tabs = {};
            ['blocks', 'code'].forEach(function (view) {
                self.tabs[view] = button('pl-view', bar, view === 'blocks' ? s.blocks : s.code, '', function () {
                    self.setView(view);
                });
            });
            if (!this.allowBlocks) this.tabs.blocks.hidden = true;
            node('span', 'pl-spacer', bar);
            this.tools = node('div', 'pl-tools', bar);
            [['up', '↑'], ['down', '↓'], ['out', '←'], ['in', '→']].forEach(function (item) {
                button('pl-tool', self.tools, item[1], s[item[0]], function () { self.change('move', item[0]); });
            });
            button('pl-tool pl-tool-del', self.tools, '✕', s.remove, function () { self.change('remove'); });

            this.palette = node('div', 'pl-palette', this.box);
            this.fillPalette();

            this.canvas = node('div', 'pl-program', this.box);
            this.canvas.addEventListener('click', function (e) {
                if (e.target === self.canvas) self.select(null);
            });

            this.textBox = node('div', 'pl-text', this.box);
            this.gutter = node('div', 'pl-gutter', this.textBox);
            var area = node('div', 'pl-area', this.textBox);
            this.mark = node('div', 'pl-mark', area);
            this.mark.hidden = true;
            this.shadow = node('pre', 'pl-shadow', area);
            this.input = node('textarea', 'pl-input', area);
            this.input.setAttribute('spellcheck', 'false');
            this.input.setAttribute('autocapitalize', 'off');
            this.input.setAttribute('autocomplete', 'off');
            this.input.setAttribute('autocorrect', 'off');
            this.input.setAttribute('wrap', 'off');
            this.input.setAttribute('aria-label', s.code);
            this.input.maxLength = 8000;
            this.input.addEventListener('input', function () { self.typed(); });
            this.input.addEventListener('keydown', function (e) { self.key(e); });
            this.input.addEventListener('scroll', function () { self.sync(); });

            this.symbols = node('div', 'pl-symbols', this.box);
            SYMBOLS.forEach(function (symbol) {
                button('pl-symbol', self.symbols, symbol === '    ' ? '⇥' : symbol, '', function () {
                    self.type(symbol);
                });
            });
        },

        fillPalette: function () {
            var self = this, keys = this.options.blocks;
            var groups = keys && keys.length ? [{key: '', blocks: keys}] : palette.GROUPS;
            groups.forEach(function (group) {
                var row = node('div', 'pl-group', self.palette);
                group.blocks.forEach(function (key) {
                    var snippet = palette.BLOCKS[key];
                    var kind = blocks.describe(snippet).kind;
                    button('pl-chip pl-k-' + kind, row, snippet, '', function () { self.add(snippet); });
                });
            });
        },

        add: function (snippet) {
            if (this.view === 'code') {
                this.insertLine(snippet);
                return;
            }
            var state = blocks.insert(this.code, this.selected, snippet);
            this.selected = state.path;
            this.set(state.code);
            this.render();
        },

        insertLine: function (snippet) {
            var input = this.input, value = input.value, at = input.selectionStart;
            var start = value.lastIndexOf('\n', at - 1) + 1;
            var end = value.indexOf('\n', at);
            if (end < 0) end = value.length;
            var line = value.slice(start, end);
            var indent = line.match(/^ */)[0];
            if (/:\s*$/.test(line)) indent += '    ';
            if (/^(elif|else)\b/.test(snippet)) {
                // "else" goes level with its "if", not with the lines inside it.
                var above = value.slice(0, end).split('\n').reverse();
                for (var i = 0; i < above.length; i++) {
                    var head = /^( *)(if|elif)\b/.exec(above[i]);
                    if (head && head[1].length <= indent.length) {
                        indent = head[1];
                        break;
                    }
                }
            }
            var text = line.trim() ? '\n' + indent + snippet : indent + snippet;
            var from = line.trim() ? end : start;
            input.value = value.slice(0, from) + text + value.slice(end);
            input.selectionStart = input.selectionEnd = from + text.length;
            this.typed();
        },

        type: function (text) {
            var input = this.input, start = input.selectionStart;
            input.value = input.value.slice(0, start) + text + input.value.slice(input.selectionEnd);
            input.selectionStart = input.selectionEnd = start + text.length;
            input.focus();
            this.typed();
        },

        key: function (e) {
            var input = this.input, value = input.value, at = input.selectionStart;
            var start = value.lastIndexOf('\n', at - 1) + 1;
            var before = value.slice(start, at);
            if (e.key === 'Tab' && !e.shiftKey) {
                e.preventDefault();
                this.type('    ');
            } else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
                e.preventDefault();
                var indent = before.match(/^ */)[0];
                if (/:\s*$/.test(before)) indent += '    ';
                this.type('\n' + indent);
            } else if (e.key === 'Backspace' && at === input.selectionEnd && before && /^ +$/.test(before)) {
                e.preventDefault();
                var cut = before.length % 4 || 4;
                input.selectionStart = at - cut;
                this.type('');
            } else if (e.key === 'Escape') {
                input.blur();
            }
        },

        typed: function () {
            this.errorLine = this.current = 0;
            this.set(this.input.value);
            this.paint();
        },

        set: function (code) {
            this.code = code;
            this.errorLine = this.current = 0;
            if (this.options.onChange) this.options.onChange(code);
        },

        setCode: function (code) {
            this.selected = null;
            this.set(code);
            this.setView(this.view);
        },

        getCode: function () { return this.code; },

        setView: function (view) {
            if (view === 'blocks' && !this.allowBlocks) view = 'code';
            this.view = view;
            var self = this;
            Object.keys(this.tabs).forEach(function (name) {
                self.tabs[name].classList.toggle('active', name === view);
            });
            this.canvas.hidden = view !== 'blocks';
            this.textBox.hidden = view !== 'code';
            this.symbols.hidden = view !== 'code';
            this.palette.hidden = !this.allowBlocks;
            if (view === 'blocks') this.render();
            else {
                this.tools.hidden = true;
                this.input.value = this.code;
                this.paint();
            }
        },

        paint: function () {
            var lines = this.input.value.split('\n').length;
            var numbers = '';
            for (var i = 1; i <= Math.max(lines, 8); i++) numbers += i + '\n';
            this.gutter.textContent = numbers;
            this.shadow.innerHTML = highlight(this.input.value);
            this.input.style.height = this.shadow.style.height = Math.max(lines + 1, 9) * 24 + 'px';
            this.sync();
            this.paintMark();
        },

        sync: function () {
            this.shadow.style.transform = 'translateX(' + -this.input.scrollLeft + 'px)';
        },

        paintMark: function () {
            var line = this.errorLine || this.current;
            this.mark.hidden = !line;
            this.mark.classList.toggle('pl-mark-error', !!this.errorLine);
            if (line) this.mark.style.top = (line - 1) * 24 + 8 + 'px';
        },

        /** Shows the line being executed (or the line of an error). */
        show: function (line, isError) {
            this.current = isError ? 0 : line;
            this.errorLine = isError ? line : 0;
            if (this.view === 'code') {
                this.paintMark();
                return;
            }
            var all = this.canvas.querySelectorAll('.pl-block');
            for (var i = 0; i < all.length; i++) {
                var mine = +all[i].dataset.line === line;
                all[i].classList.toggle('pl-run', mine && !isError);
                all[i].classList.toggle('pl-error', mine && !!isError);
            }
        },

        render: function () {
            var self = this;
            this.canvas.textContent = '';
            var tree = blocks.parse(this.code);
            (function walk(list, parent, path) {
                list.forEach(function (item, index) {
                    self.renderBlock(item, parent, path.concat(index), walk);
                });
            })(tree, this.canvas, []);
            if (!tree.length) node('p', 'pl-empty', this.canvas, this.s.empty);
            this.tools.hidden = !this.selected;
        },

        renderBlock: function (item, parent, path, walk) {
            var self = this, info = blocks.describe(item.text);
            // A statement over several lines is shown as it is: a one-line field would lose its lines.
            if (item.text.indexOf('\n') >= 0) info = {kind: 'other', parts: [item.text]};
            var wrap = node('div', 'pl-block pl-k-' + info.kind, parent);
            wrap.dataset.path = path.join('.');
            wrap.dataset.line = item.line;
            var head = node('div', 'pl-head', wrap);
            if (this.selected && this.selected.join('.') === wrap.dataset.path) wrap.classList.add('pl-selected');
            var grip = node('span', 'pl-grip', head, '⋮⋮');
            this.drag(grip, path);
            head.addEventListener('click', function (e) {
                if (e.target.tagName !== 'INPUT') self.select(path);
            });
            info.parts.forEach(function (part) {
                if (typeof part === 'string') {
                    node('span', 'pl-word', head, part);
                    return;
                }
                var input = node('input', 'pl-field', head);
                input.value = part.value;
                input.size = Math.max(2, part.value.length);
                input.maxLength = 200;
                input.setAttribute('spellcheck', 'false');
                input.setAttribute('autocapitalize', 'off');
                input.setAttribute('autocomplete', 'off');
                input.setAttribute('autocorrect', 'off');
                input.addEventListener('focus', function () { self.select(path, true); });
                input.addEventListener('input', function () {
                    part.value = input.value;
                    input.size = Math.max(2, input.value.length);
                    var text = blocks.compose(info.parts).trim();
                    if (text) self.set(blocks.edit(self.code, path, text));
                });
            });
            if (blocks.isContainer(item)) {
                var inside = node('div', 'pl-inside', wrap);
                walk(item.children, inside, path);
            }
        },

        select: function (path, keepFocus) {
            this.selected = path;
            var all = this.canvas.querySelectorAll('.pl-block');
            var wanted = path && path.join('.');
            for (var i = 0; i < all.length; i++) {
                all[i].classList.toggle('pl-selected', all[i].dataset.path === wanted);
            }
            this.tools.hidden = !path;
            if (!keepFocus && document.activeElement && this.canvas.contains(document.activeElement)) {
                document.activeElement.blur();
            }
        },

        change: function (what, direction) {
            if (!this.selected) return;
            var state = what === 'remove' ? blocks.remove(this.code, this.selected)
                : blocks.move(this.code, this.selected, direction);
            this.selected = state.path;
            this.set(state.code);
            this.render();
        },

        /** Dragging by the grip, with pointer events (the arrow buttons do the same without them). */
        drag: function (grip, path) {
            var self = this;
            if (!root.PointerEvent) return;
            grip.addEventListener('pointerdown', function (down) {
                down.preventDefault();
                var target = null, where = null, moved = false;
                function clear() {
                    var old = self.canvas.querySelector('.pl-drop');
                    if (old) old.classList.remove('pl-drop', 'pl-drop-before', 'pl-drop-after', 'pl-drop-inside');
                }
                function move(e) {
                    if (Math.abs(e.clientY - down.clientY) + Math.abs(e.clientX - down.clientX) > 6) moved = true;
                    clear();
                    var under = document.elementFromPoint(e.clientX, e.clientY);
                    var head = under && under.closest && under.closest('.pl-head');
                    target = head && self.canvas.contains(head) ? head.parentNode : null;
                    if (!target) return;
                    var rect = head.getBoundingClientRect(), y = (e.clientY - rect.top) / rect.height;
                    var container = !!target.querySelector('.pl-inside');
                    where = y < 0.35 ? 'before' : container ? 'inside' : 'after';
                    target.classList.add('pl-drop', 'pl-drop-' + where);
                }
                function up() {
                    document.removeEventListener('pointermove', move);
                    document.removeEventListener('pointerup', up);
                    document.removeEventListener('pointercancel', up);
                    clear();
                    if (!moved || !target) {
                        self.select(path);
                        return;
                    }
                    var state = blocks.drop(self.code, path, target.dataset.path.split('.').map(Number), where);
                    self.selected = state.path;
                    self.set(state.code);
                    self.render();
                }
                document.addEventListener('pointermove', move);
                document.addEventListener('pointerup', up);
                document.addEventListener('pointercancel', up);
            });
        }
    };

    root.PyLand.Editor = Editor;
})(this);
