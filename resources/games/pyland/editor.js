/* PyLand: the editor with two views of one program, blocks and text. */
(function (root) {
    'use strict';

    var blocks = root.PyLand.blocks;
    var palette = root.PyLand.palette;
    var HIGHLIGHT = /(#.*$)|("(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_Ѐ-ӿ][A-Za-z_Ѐ-ӿ0-9]*)/gm;
    var KEYWORDS = ('False None True and as assert break class continue def del elif else except finally for from ' +
                    'global if import in is lambda not or pass raise return try while self').split(' ');
    var SYMBOLS = ['    ', '(', ')', ':', '"', '=', '[', ']', '{', '}', ',', '.', '+', '-', '*', '<', '>', '_'];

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
            out += kind ? '<span class="pl-hl-' + kind + '">' + escapeHtml(m[0]) + '</span>' : escapeHtml(m[0]);
            last = HIGHLIGHT.lastIndex;
        }
        return out + escapeHtml(code.slice(last)) + '\n';
    }

    /**
     * options: code, view ('blocks' | 'both' | 'code'), blocks (palette keys, or null for all groups),
     * groups (the palette's groups, palette.GROUPS when absent), strings, onChange(code).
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
        this.history = [];
        this.dragEnded = 0;
        this.view = options.view === 'blocks' ? 'blocks' : 'code';
        this.group = 0;
        this.cursorKnown = false;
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
            this.undoButton = button('pl-tool', bar, '↶', s.undo, function () { self.undo(); });
            this.undoButton.hidden = true;
            this.tools = node('div', 'pl-tools', bar);
            [['up', '↑'], ['down', '↓'], ['out', '←'], ['in', '→']].forEach(function (item) {
                button('pl-tool', self.tools, item[1], s[item[0]], function () { self.change('move', item[0]); });
            });
            button('pl-tool pl-tool-del', self.tools, '✕', s.remove, function () { self.change('remove'); });

            this.palette = node('div', 'pl-palette', this.box);

            this.canvas = node('div', 'pl-program', this.box);
            this.canvas.addEventListener('click', function (e) {
                if (e.target === self.canvas) self.select(null);
            });
            // A long press on a phone lifts the block, not the browser's menu.
            this.canvas.addEventListener('contextmenu', function (e) {
                if (e.target.closest && e.target.closest('.pl-head') && e.target.tagName !== 'INPUT') e.preventDefault();
            });
            document.addEventListener('keydown', function (e) {
                var field = document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
                if (e.code === 'KeyZ' && (e.ctrlKey || e.metaKey) && !e.shiftKey && self.view === 'blocks' && !field &&
                        self.history.length) {
                    e.preventDefault();
                    self.undo();
                }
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
            this.input.addEventListener('focus', function () { self.cursorKnown = true; });

            this.symbols = node('div', 'pl-symbols', this.box);
            SYMBOLS.forEach(function (symbol) {
                button('pl-symbol', self.symbols, symbol === '    ' ? '⇥' : symbol, '', function () {
                    self.type(symbol);
                });
            });
        },

        /**
         * The blocks of a level, or the groups (hero, for, list, class ...) with the blocks of the chosen one.
         * In the «Код» view the groups are always shown and a block puts its code at the cursor.
         */
        fillPalette: function () {
            var self = this, keys = this.options.blocks, typing = this.view === 'code';
            this.palette.textContent = '';
            var fixed = keys && keys.length && !typing;
            this.palette.classList.toggle('pl-palette-groups', !fixed);
            var keep = function (el) {
                // Typing goes on: a tap on the panel must not take the cursor (and the phone keyboard) away.
                el.addEventListener('pointerdown', function (e) { if (self.view === 'code') e.preventDefault(); });
            };
            var row = null;
            var fill = function (list) {
                row.textContent = '';
                row.scrollLeft = 0;
                list.forEach(function (key) {
                    var snippet = palette.BLOCKS[key];
                    var kind = blocks.describe(snippet).kind;
                    var chip = button('pl-chip pl-k-' + kind, row, snippet, '', function () {
                        if (Date.now() - self.dragEnded > 400) self.add(key);
                    });
                    keep(chip);
                    self.grab(chip, {snippet: snippet, kind: kind});
                });
            };
            // A page may give its own groups (options.groups); PyLand uses the groups of palette.js.
            var groups = this.options.groups || palette.GROUPS;
            if (!fixed) {
                var tabs = node('div', 'pl-tabs', this.palette);
                groups.forEach(function (group, index) {
                    var tab = button('pl-tab' + (index === self.group ? ' active' : ''), tabs, group.key, '', function () {
                        self.group = index;
                        Array.prototype.forEach.call(tabs.children, function (t) { t.classList.toggle('active', t === tab); });
                        fill(group.blocks);
                    });
                    keep(tab);
                });
            }
            row = node('div', 'pl-group', this.palette);
            fill(fixed ? keys : groups[Math.min(this.group, groups.length - 1)].blocks);
        },

        add: function (key) {
            if (this.view === 'code') {
                this.insertLine(palette.code(key));
                return;
            }
            this.apply(blocks.insert(this.code, this.selected, palette.BLOCKS[key]));
        },

        /** A change of the blocks that can be undone. */
        apply: function (state) {
            if (state.code === this.code) return;
            this.remember();
            this.selected = state.path;
            this.set(state.code);
            this.render();
        },

        remember: function () {
            if (this.history[this.history.length - 1] !== this.code) this.history.push(this.code);
            if (this.history.length > 50) this.history.shift();
        },

        undo: function () {
            if (!this.history.length) return;
            this.selected = null;
            this.set(this.history.pop());
            this.render();
        },

        /**
         * Puts a block's code on a new line after the cursor's line, with the right indent. A line ending with ":"
         * gets "pass" inside, selected, so that typing replaces it.
         */
        insertLine: function (snippet) {
            var input = this.input, value = input.value;
            var focused = document.activeElement === input;
            var at = this.cursorKnown ? input.selectionStart : value.length;
            var start = value.lastIndexOf('\n', at - 1) + 1;
            var end = value.indexOf('\n', at);
            if (end < 0) end = value.length;
            var line = value.slice(start, end);
            var indent = line.match(/^ */)[0];
            if (/:\s*$/.test(line)) indent += '    ';
            var lines = snippet.replace(/\n+$/, '').split('\n');
            var branch = /^(elif|else|except|finally)\b/.exec(lines[0]);
            if (branch) {
                // "else" goes level with its "if" (or "try"), not with the lines inside it.
                var heads = branch[1] === 'elif' ? /^( *)(if|elif)\b/ : branch[1] === 'else' ? /^( *)(if|elif|try|except)\b/
                    : /^( *)(try|except)\b/;
                var above = value.slice(0, end).split('\n').reverse();
                for (var i = 0; i < above.length; i++) {
                    var head = heads.exec(above[i]);
                    if (head && head[1].length <= indent.length) {
                        indent = head[1];
                        break;
                    }
                }
            }
            var body = lines.map(function (l) { return l ? indent + l : ''; }).join('\n');
            var placeholder = lines.length === 1 && /:$/.test(lines[0]) ? indent + '    pass' : '';
            if (placeholder) body += '\n' + placeholder;
            // After a whole piece the cursor waits on an empty line under it, level with its first line.
            else if (lines.length > 1) body += '\n' + indent;
            var text = line.trim() ? '\n' + body : body;
            var from = line.trim() ? end : start;
            input.value = value.slice(0, from) + text + value.slice(end);
            var after = from + text.length;
            input.selectionStart = placeholder ? after - 4 : after;
            input.selectionEnd = after;
            this.cursorKnown = true;
            this.typed();
            if (focused) input.focus();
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
            this.history = [];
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
            this.history = [];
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
            this.fillPalette();
            if (view === 'blocks') this.render();
            else {
                this.tools.hidden = true;
                this.undoButton.hidden = true;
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
            this.undoButton.hidden = !this.history.length;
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
            node('span', 'pl-grip', head, '⋮⋮');
            this.grab(head, {path: path});
            head.addEventListener('click', function (e) {
                if (e.target.tagName !== 'INPUT' && Date.now() - self.dragEnded > 400) self.select(path);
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
                var before = null;
                input.addEventListener('focus', function () {
                    before = self.code;
                    self.select(path, true);
                });
                input.addEventListener('input', function () {
                    if (before !== null) {
                        self.history.push(before);
                        before = null;
                        self.undoButton.hidden = false;
                    }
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
            this.apply(what === 'remove' ? blocks.remove(this.code, this.selected)
                : blocks.move(this.code, this.selected, direction));
        },

        /**
         * Dragging as in Scratch: a block from the palette, or a placed block with what is inside and below it,
         * snaps into the nearest place between blocks; dropped on the palette it is removed. The mouse drags at
         * once; a finger pulls a block out of the palette row at once and a placed block by its grip at once or
         * anywhere after a short press, so that the page still scrolls under the finger.
         */
        grab: function (el, what) {
            var self = this;
            if (!root.PointerEvent) return;
            el.addEventListener('pointerdown', function (down) {
                if (down.button > 0 || self.view !== 'blocks' || down.target.tagName === 'INPUT') return;
                var touch = down.pointerType === 'touch';
                var grip = !!(down.target.closest && down.target.closest('.pl-grip'));
                if (!touch || grip) down.preventDefault();
                self.pull(down, el, what, !touch || grip || !!what.snippet);
            });
        },

        pull: function (down, el, what, atOnce) {
            var self = this, drag = null, timer = 0, frame = 0, last = down;
            var rect = el.getBoundingClientRect();
            var offsetX = down.clientX - rect.left, offsetY = down.clientY - rect.top;
            var sideways = down.pointerType === 'touch' && !!what.snippet;

            function begin() {
                timer = 0;
                drag = self.lift(what, el);
                if (!atOnce && root.navigator.vibrate) root.navigator.vibrate(12);
                follow(last);
                frame = root.requestAnimationFrame(scroll);
            }
            function follow(e) {
                last = e;
                if (!drag) {
                    var dx = Math.abs(e.clientX - down.clientX), dy = Math.abs(e.clientY - down.clientY);
                    if (dx + dy <= 6) return;
                    // A finger moving before the press was long scrolls the page; sideways it scrolls the palette.
                    if (!atOnce || (sideways && dx > dy)) finish(false);
                    else begin();
                    return;
                }
                self.hover(drag, e.clientX - offsetX, e.clientY - offsetY, e.clientX, e.clientY);
            }
            function scroll() {
                frame = root.requestAnimationFrame(scroll);
                var y = last.clientY, area = self.canvas.getBoundingClientRect(), before = self.canvas.scrollTop;
                var across = last.clientX >= area.left && last.clientX <= area.right;
                if (across && y > area.top - 20 && y < area.top + 30) self.canvas.scrollTop -= 8;
                else if (across && y < area.bottom + 20 && y > area.bottom - 30) self.canvas.scrollTop += 8;
                if (self.canvas.scrollTop === before) {
                    if (y < 70) root.scrollBy(0, -10);
                    else if (y > root.innerHeight - 50) root.scrollBy(0, 10);
                    else return;
                }
                follow(last);
            }
            function stopTouch(e) {
                if (drag) e.preventDefault();
            }
            function finish(dropped) {
                clearTimeout(timer);
                root.cancelAnimationFrame(frame);
                document.removeEventListener('pointermove', follow);
                document.removeEventListener('pointerup', up);
                document.removeEventListener('pointercancel', cancel);
                document.removeEventListener('touchmove', stopTouch, {passive: false});
                if (!drag) return;
                self.dragEnded = Date.now();
                self.land(drag, dropped);
            }
            function up() { finish(true); }
            function cancel() { finish(false); }

            if (!atOnce) timer = setTimeout(begin, 280);
            document.addEventListener('pointermove', follow);
            document.addEventListener('pointerup', up);
            document.addEventListener('pointercancel', cancel);
            document.addEventListener('touchmove', stopTouch, {passive: false});
        },

        /** The block (or the stack) leaves its place: a copy follows the pointer, the original stays pale. */
        lift: function (what, el) {
            var drag = {what: what, slot: null, trash: false, lifted: []};
            // On the body: a moved or transformed parent would carry a fixed layer with it.
            var ghost = node('div', 'pl pl-drag', document.body);
            if (what.snippet) {
                var wrap = node('div', 'pl-block pl-k-' + what.kind, ghost);
                node('span', 'pl-word', node('div', 'pl-head', wrap), what.snippet);
                if (blocks.isContainer({text: what.snippet})) node('div', 'pl-inside', wrap);
            } else {
                var tree = blocks.parse(this.code), path = what.path, list = tree;
                for (var i = 0; i < path.length - 1; i++) list = list[path[i]].children;
                drag.range = blocks.stack(list, path[path.length - 1]);
                var mine = el.parentNode, all = mine.parentNode.children, own = [];
                for (var j = 0; j < all.length; j++) {
                    if (all[j].classList.contains('pl-block')) own.push(all[j]);
                }
                drag.lifted = own.slice(drag.range[0], drag.range[1]);
                ghost.style.width = mine.getBoundingClientRect().width + 'px';
                drag.lifted.forEach(function (block) {
                    ghost.appendChild(block.cloneNode(true));
                    block.classList.add('pl-lifted');
                });
            }
            drag.ghost = ghost;
            drag.kind = /pl-k-\w+/.exec(ghost.firstChild.className)[0];
            drag.width = ghost.firstChild.firstChild.getBoundingClientRect().width;
            drag.mark = node('div', 'pl-slot ' + drag.kind, document.body);
            drag.mark.hidden = true;
            this.box.classList.add('pl-dragging');
            return drag;
        },

        hover: function (drag, x, y, pointerX, pointerY) {
            drag.ghost.style.transform = 'translate(' + x + 'px, ' + y + 'px)';
            var under = document.elementFromPoint(pointerX, pointerY);
            drag.trash = !drag.what.snippet && !!under && this.palette.contains(under);
            this.palette.classList.toggle('pl-trash', drag.trash);
            drag.ghost.classList.toggle('pl-drag-trash', drag.trash);
            var area = this.canvas.getBoundingClientRect();
            var over = !drag.trash && pointerX > area.left - 30 && pointerX < area.right + 30 &&
                pointerY > area.top - 30 && pointerY < area.bottom + 40;
            var slot = over ? this.slotAt(x, y) : null;
            if (slot && drag.range && slot.parent.join('.') === drag.what.path.slice(0, -1).join('.') &&
                    slot.index >= drag.range[0] && slot.index <= drag.range[1]) {
                slot = null; // its own place
            }
            drag.slot = slot;
            drag.mark.hidden = !slot;
            if (slot) {
                drag.mark.style.transform = 'translate(' + slot.x + 'px, ' + (slot.y - 3) + 'px)';
                drag.mark.style.width = Math.max(48, Math.min(drag.width, area.right - slot.x - 4)) + 'px';
            }
        },

        /** Places between the blocks on the screen; the nearest one to the dragged block's corner wins. */
        slotAt: function (x, y) {
            var slots = [], all = this.canvas.querySelectorAll('.pl-block');
            for (var i = 0; i < all.length; i++) {
                var block = all[i];
                if (block.closest('.pl-lifted')) continue;
                var path = block.dataset.path.split('.').map(Number), parent = path.slice(0, -1);
                var index = path[path.length - 1], box = block.getBoundingClientRect();
                var head = block.firstChild.getBoundingClientRect();
                slots.push({parent: parent, index: index, x: box.left, y: box.top});
                slots.push({parent: parent, index: index + 1, x: box.left, y: box.bottom});
                var inside = block.lastChild;
                if (inside.classList.contains('pl-inside')) {
                    slots.push({parent: path, index: 0, x: inside.getBoundingClientRect().left + 8, y: head.bottom});
                }
            }
            if (!slots.length) {
                var area = this.canvas.getBoundingClientRect();
                return {parent: [], index: 0, x: area.left + 4, y: area.top + 8};
            }
            return blocks.nearest(slots, x, y);
        },

        land: function (drag, dropped) {
            drag.ghost.parentNode.removeChild(drag.ghost);
            drag.mark.parentNode.removeChild(drag.mark);
            this.palette.classList.remove('pl-trash');
            this.box.classList.remove('pl-dragging');
            drag.lifted.forEach(function (block) { block.classList.remove('pl-lifted'); });
            if (!dropped) return;
            if (drag.trash) this.apply(blocks.removeStack(this.code, drag.what.path));
            else if (drag.slot && drag.what.snippet) this.apply(blocks.insertAt(this.code, drag.slot, drag.what.snippet));
            else if (drag.slot) this.apply(blocks.place(this.code, drag.what.path, drag.slot));
        }
    };

    root.PyLand.Editor = Editor;
})(this);
