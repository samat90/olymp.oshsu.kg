/* Selecting code with the fingers in the code editor (Monaco), on phones and tablets.
 *
 * Monaco draws the code itself and turns off the browser's own text selection, and on a touch
 * screen it only moves the cursor and scrolls. So here: hold a finger on the code to select a word,
 * drag the two handles to widen or narrow the selection, and use the bar above it to copy, cut,
 * paste, delete or select everything. A paste goes through the editor's own paste, so the contest
 * check of big pastes still sees it, and copied text is remembered as copied inside the site.
 *
 *     node scripts/dev/test_touch_select.js
 */
(function (root, factory) {
    if (typeof module === 'object' && module.exports) module.exports = factory();
    else root.OlympTouchSelect = factory();
})(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    var HOLD_MS = 450;      // how long a finger has to stay still to select
    var MOVE_PX = 10;       // a finger that moved further is scrolling
    var KEEP_MS = 400;
    var TAP_MS = 700;       // a selection made this soon after a touch was made with a finger      // after the finger is lifted the editor may still move the cursor there

    var LABELS = {
        tsCopy: 'Копировать', tsCut: 'Вырезать', tsPaste: 'Вставить', tsDelete: 'Удалить',
        tsSelectAll: 'Выделить всё', tsCopied: 'Скопировано',
        tsPasteHint: 'Браузер не дал прочитать буфер обмена. Вставьте текст кнопкой буфера на клавиатуре.'
    };

    function isEmpty(sel) {
        return !sel || (sel.startLineNumber === sel.endLineNumber && sel.startColumn === sel.endColumn);
    }

    function comparePos(a, b) {
        return a.lineNumber - b.lineNumber || a.column - b.column;
    }

    /* The word under the finger; on punctuation the run of non-space characters around it;
     * on spaces nothing (the cursor goes there). */
    function wordSelection(model, pos) {
        var line = pos.lineNumber;
        var word = model.getWordAtPosition(pos);
        if (word) return range(line, word.startColumn, line, word.endColumn);
        var text = model.getLineContent(line);
        var i = pos.column - 1;
        if (i >= text.length || /\s/.test(text.charAt(i))) {
            if (i > 0 && i - 1 < text.length && !/\s/.test(text.charAt(i - 1))) i -= 1;
            else return range(line, pos.column, line, pos.column);
        }
        var a = i, b = i + 1;
        while (a > 0 && !/\s/.test(text.charAt(a - 1))) a--;
        while (b < text.length && !/\s/.test(text.charAt(b))) b++;
        return range(line, a + 1, line, b + 1);
    }

    function range(l1, c1, l2, c2) {
        return {startLineNumber: l1, startColumn: c1, endLineNumber: l2, endColumn: c2};
    }

    /* A selection from the fixed end to the end that follows the finger. */
    function selectionBetween(fixed, moving) {
        return {
            selectionStartLineNumber: fixed.lineNumber, selectionStartColumn: fixed.column,
            positionLineNumber: moving.lineNumber, positionColumn: moving.column
        };
    }

    /* Where the bar goes: above the selection, or under it when there is no room above;
     * always inside the editor. */
    function barPosition(start, end, bar, box) {
        var gap = 8;
        var top = start.top - bar.height - gap;
        if (top < 0) top = end.top + end.height + 28;
        top = Math.max(0, Math.min(top, box.height - bar.height));
        var left = Math.max(0, Math.min(start.left, box.width - bar.width));
        return {top: Math.round(top), left: Math.round(left)};
    }

    /* Clipboard: the async API where the browser allows it, else the old copy command. */
    function writeClipboard(text, env) {
        env = env || (typeof window !== 'undefined' ? window : {});
        var nav = env.navigator;
        if (nav && nav.clipboard && nav.clipboard.writeText) {
            return nav.clipboard.writeText(text).catch(function () { return legacyCopy(text, env); });
        }
        return legacyCopy(text, env);
    }

    function legacyCopy(text, env) {
        var doc = env.document;
        if (!doc || !doc.execCommand) return Promise.reject(new Error('no clipboard'));
        var area = doc.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        doc.body.appendChild(area);
        area.select();
        var ok = false;
        try { ok = doc.execCommand('copy'); } catch (e) { ok = false; }
        area.remove();
        return ok ? Promise.resolve() : Promise.reject(new Error('copy refused'));
    }

    function readClipboard(env) {
        env = env || (typeof window !== 'undefined' ? window : {});
        var nav = env.navigator;
        if (nav && nav.clipboard && nav.clipboard.readText) return nav.clipboard.readText();
        return Promise.reject(new Error('no clipboard'));
    }

    /* What the bar's buttons do. `opts.remember(text)` notes text copied inside the site. */
    function actions(editor, opts) {
        opts = opts || {};
        var env = opts.env;

        function selected() {
            var sel = editor.getSelection();
            return isEmpty(sel) ? '' : editor.getModel().getValueInRange(sel);
        }

        function replaceSelection(text, source) {
            var sel = editor.getSelection();
            editor.pushUndoStop();
            editor.executeEdits(source, [{range: sel, text: text, forceMoveMarkers: true}]);
            editor.pushUndoStop();
        }

        return {
            copy: function () {
                var text = selected();
                if (!text) return Promise.resolve(false);
                if (opts.remember) opts.remember(text);
                return writeClipboard(text, env).then(function () { return true; });
            },
            cut: function () {
                var text = selected();
                if (!text) return Promise.resolve(false);
                if (opts.remember) opts.remember(text);
                return writeClipboard(text, env).then(function () {
                    replaceSelection('', 'touch-cut');
                    return true;
                });
            },
            remove: function () {
                if (isEmpty(editor.getSelection())) return false;
                replaceSelection('', 'touch-delete');
                return true;
            },
            paste: function () {
                return readClipboard(env).then(function (text) {
                    editor.focus();
                    // The editor's own paste: undo, indentation and the contest paste check work as usual.
                    editor.trigger('touch', 'paste', {text: String(text), pasteOnNewLine: false, multicursorText: null, mode: null});
                    return true;
                });
            },
            selectAll: function () {
                editor.setSelection(editor.getModel().getFullModelRange());
            }
        };
    }

    function isTouchDevice(win) {
        win = win || (typeof window !== 'undefined' ? window : null);
        if (!win) return false;
        if (win.matchMedia) return win.matchMedia('(pointer: coarse)').matches;
        return 'ontouchstart' in win;
    }

    /* Adds the selection handles and the bar to a Monaco editor. */
    function attach(editor, opts) {
        opts = opts || {};
        var doc = typeof document !== 'undefined' ? document : null;
        var dom = editor.getDomNode && editor.getDomNode();
        if (!doc || !dom) return null;
        var T = Object.assign({}, LABELS, opts.strings || {});
        var act = actions(editor, opts);
        var readOnly = !!opts.readOnly;

        var layer = doc.createElement('div');
        layer.className = 'ots-layer';
        var startHandle = handle('ots-start');
        var endHandle = handle('ots-end');
        var bar = doc.createElement('div');
        bar.className = 'ots-bar';
        bar.setAttribute('role', 'toolbar');
        bar.hidden = true;
        layer.appendChild(startHandle);
        layer.appendChild(endHandle);
        layer.appendChild(bar);
        dom.appendChild(layer);

        var touchMode = false;   // the selection was made with a finger: show the handles
        var barOpen = false;
        var hold = null;         // {x, y, timer, fired}
        var keep = null;         // {sel, until}: the selection to keep while the finger is lifted
        var dragging = false;
        var lastTouch = 0;       // a selection that appears right after a touch (a double tap) gets the handles

        function handle(cls) {
            var h = doc.createElement('div');
            h.className = 'ots-handle ' + cls;
            h.hidden = true;
            return h;
        }

        function button(key, run) {
            var b = doc.createElement('button');
            b.type = 'button';
            b.tabIndex = -1;
            b.className = 'ots-btn ots-' + key;
            b.textContent = T['ts' + key.charAt(0).toUpperCase() + key.slice(1)];
            // Keep the focus (and the keyboard) where it is.
            b.addEventListener('mousedown', function (e) { e.preventDefault(); });
            b.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                run();
            });
            return b;
        }

        function note(text) {
            bar.innerHTML = '';
            var span = doc.createElement('span');
            span.className = 'ots-note';
            span.textContent = text;
            bar.appendChild(span);
            place();
            setTimeout(function () { if (bar.firstChild === span) closeBar(); }, 2500);
        }

        function fillBar() {
            bar.innerHTML = '';
            var has = !isEmpty(editor.getSelection());
            if (has) bar.appendChild(button('copy', function () {
                act.copy().then(function () { note(T.tsCopied); }, function () { closeBar(); });
            }));
            if (has && !readOnly) bar.appendChild(button('cut', function () {
                act.cut().then(function () { finish(); }, function () { closeBar(); });
            }));
            if (!readOnly) bar.appendChild(button('paste', function () {
                act.paste().then(function () { finish(); }, function () {
                    editor.focus();
                    note(T.tsPasteHint);
                });
            }));
            if (has && !readOnly) bar.appendChild(button('delete', function () {
                act.remove();
                finish();
            }));
            bar.appendChild(button('selectAll', function () {
                touchMode = true;
                act.selectAll();
                openBar();
            }));
        }

        function openBar() {
            barOpen = true;
            fillBar();
            bar.hidden = false;
            render();
        }

        function closeBar() {
            barOpen = false;
            bar.hidden = true;
        }

        function finish() {
            closeBar();
            touchMode = false;
            render();
        }

        function visible(p) {
            var h = dom.clientHeight;
            return p && p.top + p.height > 0 && p.top < h;
        }

        function place() {
            if (bar.hidden) return;
            var sel = editor.getSelection();
            if (!sel) return;
            var s = editor.getScrolledVisiblePosition({lineNumber: sel.startLineNumber, column: sel.startColumn});
            var e = editor.getScrolledVisiblePosition({lineNumber: sel.endLineNumber, column: sel.endColumn});
            if (!s || !visible(s)) s = e && visible(e) ? e : {top: 0, left: 0, height: 0};
            if (!e || !visible(e)) e = s;
            var p = barPosition(s, e, {width: bar.offsetWidth, height: bar.offsetHeight},
                {width: dom.clientWidth, height: dom.clientHeight});
            bar.style.top = p.top + 'px';
            bar.style.left = p.left + 'px';
        }

        function putHandle(h, pos) {
            var p = editor.getScrolledVisiblePosition(pos);
            if (!p || !visible(p)) { h.hidden = true; return; }
            h.hidden = false;
            h.style.top = Math.round(p.top + p.height) + 'px';
            h.style.left = Math.round(p.left) + 'px';
        }

        function render() {
            var sel = editor.getSelection();
            if (touchMode && !isEmpty(sel)) {
                putHandle(startHandle, {lineNumber: sel.startLineNumber, column: sel.startColumn});
                putHandle(endHandle, {lineNumber: sel.endLineNumber, column: sel.endColumn});
            } else {
                startHandle.hidden = true;
                endHandle.hidden = true;
            }
            place();
        }

        function inside(el) {
            return el && (layer === el || layer.contains(el));
        }

        function cancelHold() {
            if (hold && hold.timer) clearTimeout(hold.timer);
            if (hold) hold.timer = null;
        }

        // ---- holding a finger on the code ----
        dom.addEventListener('touchstart', function (e) {
            if (inside(e.target)) return;
            cancelHold();
            if (barOpen) closeBar();
            lastTouch = Date.now();
            if (e.touches.length !== 1) { hold = null; return; }
            var t = e.touches[0];
            hold = {x: t.clientX, y: t.clientY, fired: false, timer: null};
            hold.timer = setTimeout(function () {
                if (!hold) return;
                hold.timer = null;
                var target = editor.getTargetAtClientPoint(hold.x, hold.y);
                if (!target || !target.position) return;
                hold.fired = true;
                var sel = wordSelection(editor.getModel(), target.position);
                touchMode = !isEmpty(sel);
                editor.setSelection(sel);
                keep = {sel: editor.getSelection(), until: 0};
                openBar();
            }, HOLD_MS);
        }, {capture: true, passive: true});

        dom.addEventListener('touchmove', function (e) {
            if (!hold || hold.fired || inside(e.target)) return;
            var t = e.touches[0];
            if (Math.abs(t.clientX - hold.x) > MOVE_PX || Math.abs(t.clientY - hold.y) > MOVE_PX) {
                cancelHold();
                hold = null;
            }
        }, {capture: true, passive: true});

        function touchEnd() {
            cancelHold();
            if (hold && hold.fired && keep) {
                // The editor treats the lifted finger as a tap and moves the cursor: put the selection back.
                keep.until = Date.now() + KEEP_MS;
                var sel = keep.sel;
                setTimeout(function () {
                    if (!isEmpty(sel) && isEmpty(editor.getSelection())) {
                        touchMode = true;
                        editor.setSelection(sel);
                    }
                    keep = null;
                    openBar();
                }, 0);
            }
            hold = null;
        }

        dom.addEventListener('touchend', function (e) { if (!inside(e.target)) touchEnd(); }, {capture: true, passive: true});
        dom.addEventListener('touchcancel', function (e) { if (!inside(e.target)) touchEnd(); }, {capture: true, passive: true});

        // No browser or editor menu over our bar after a long press (the editor sends its own
        // '-monaco-gesturecontextmenu' for a finger held for 0.7 s).
        function noMenu(e) {
            if (hold || touchMode || barOpen) {
                e.preventDefault();
                e.stopPropagation();
            }
        }
        dom.addEventListener('contextmenu', noMenu, true);
        dom.addEventListener('-monaco-gesturecontextmenu', noMenu, true);

        // ---- dragging a handle ----
        function dragHandle(h, isStart) {
            var offset = null;
            var fixed = null;
            h.addEventListener('touchstart', function (e) {
                e.preventDefault();
                e.stopPropagation();
                var sel = editor.getSelection();
                if (isEmpty(sel)) return;
                var mine = isStart ? {lineNumber: sel.startLineNumber, column: sel.startColumn}
                    : {lineNumber: sel.endLineNumber, column: sel.endColumn};
                fixed = isStart ? {lineNumber: sel.endLineNumber, column: sel.endColumn}
                    : {lineNumber: sel.startLineNumber, column: sel.startColumn};
                var p = editor.getScrolledVisiblePosition(mine);
                var box = dom.getBoundingClientRect();
                var t = e.touches[0];
                offset = p ? {x: t.clientX - (box.left + p.left), y: t.clientY - (box.top + p.top + p.height / 2)} : {x: 0, y: 30};
                dragging = true;
                closeBar();
            }, {passive: false});
            h.addEventListener('touchmove', function (e) {
                e.preventDefault();
                e.stopPropagation();
                if (!offset || !fixed) return;
                var t = e.touches[0];
                var box = dom.getBoundingClientRect();
                var x = t.clientX - offset.x;
                var y = t.clientY - offset.y;
                // Near the top or the bottom edge the code scrolls.
                if (y < box.top + 4) editor.setScrollTop(editor.getScrollTop() - 18);
                else if (y > box.bottom - 4) editor.setScrollTop(editor.getScrollTop() + 18);
                y = Math.max(box.top + 2, Math.min(y, box.bottom - 2));
                var target = editor.getTargetAtClientPoint(x, y);
                if (!target || !target.position) return;
                if (comparePos(target.position, fixed) === 0) return;
                editor.setSelection(selectionBetween(fixed, target.position));
                render();
            }, {passive: false});
            function end(e) {
                e.stopPropagation();
                if (!dragging) return;
                dragging = false;
                offset = null;
                fixed = null;
                openBar();
            }
            h.addEventListener('touchend', end);
            h.addEventListener('touchcancel', end);
        }

        dragHandle(startHandle, true);
        dragHandle(endHandle, false);
        bar.addEventListener('touchstart', function (e) { e.stopPropagation(); }, {passive: true});

        editor.onDidChangeCursorSelection(function () {
            var sel = editor.getSelection();
            if (keep && !isEmpty(keep.sel) && isEmpty(sel) && Date.now() < keep.until) {
                var back = keep.sel;
                keep = null;
                editor.setSelection(back);
                return;
            }
            if (isEmpty(sel) && !dragging) {
                touchMode = false;
                if (barOpen && hold === null) closeBar();
            } else if (!isEmpty(sel) && !touchMode && Date.now() - lastTouch < TAP_MS) {
                // The editor selects a word on a double tap: offer the handles and the bar for it too.
                touchMode = true;
                openBar();
                return;
            }
            render();
        });
        editor.onDidScrollChange(render);
        if (editor.onDidLayoutChange) editor.onDidLayoutChange(render);

        return {
            selectWordAt: function (x, y) {
                var target = editor.getTargetAtClientPoint(x, y);
                if (!target || !target.position) return false;
                var sel = wordSelection(editor.getModel(), target.position);
                touchMode = !isEmpty(sel);
                editor.setSelection(sel);
                openBar();
                return true;
            },
            close: finish,
            actions: act
        };
    }

    return {
        attach: attach,
        actions: actions,
        wordSelection: wordSelection,
        selectionBetween: selectionBetween,
        barPosition: barPosition,
        isTouchDevice: isTouchDevice,
        writeClipboard: writeClipboard,
        LABELS: LABELS,
        HOLD_MS: HOLD_MS
    };
});
