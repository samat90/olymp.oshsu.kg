/* Editing code with the fingers on phones and tablets, the way the phone's own text fields work.
 *
 * Monaco draws the code itself and turns off the browser's text selection, so on a touch screen
 * nothing can be selected, copied or cut. Here a transparent text field lies over the code: the
 * phone selects in it with its own handles and shows its own menu (copy, cut, paste, select all),
 * while the editor under it keeps drawing the code with its colours. Every change in the field
 * goes into the editor, and every change of the editor (a file opened, code reset) goes back.
 *
 * node scripts/dev/test_touch_edit.js
 */
(function (root, factory) {
    if (typeof module === 'object' && module.exports) module.exports = factory();
    else root.OlympTouchEdit = factory();
})(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    var LF = 1; // Monaco's EndOfLinePreference.LF

    function isTouchDevice(win) {
        win = win || (typeof window !== 'undefined' ? window : null);
        if (!win) return false;
        if (win.matchMedia) return win.matchMedia('(pointer: coarse)').matches;
        return 'ontouchstart' in win;
    }

    /* The smallest change that turns `a` into `b`: text from `start` to `end` of `a` becomes `text`. */
    function diff(a, b) {
        var max = Math.min(a.length, b.length);
        var start = 0;
        while (start < max && a.charCodeAt(start) === b.charCodeAt(start)) start++;
        // Never split a letter made of two code units (emoji and the like).
        if (start > 0 && isHigh(a.charCodeAt(start - 1))) start--;
        var tail = 0;
        while (tail < max - start && a.charCodeAt(a.length - 1 - tail) === b.charCodeAt(b.length - 1 - tail)) tail++;
        if (tail > 0 && isLow(a.charCodeAt(a.length - tail))) tail--;
        return {start: start, end: a.length - tail, text: b.substring(start, b.length - tail)};
    }

    function isHigh(c) { return c >= 0xD800 && c <= 0xDBFF; }
    function isLow(c) { return c >= 0xDC00 && c <= 0xDFFF; }

    /* Line and column (from 1) of an offset in text with \n line ends. */
    function posAt(text, offset) {
        var line = 1, from = 0, i;
        while ((i = text.indexOf('\n', from)) !== -1 && i < offset) {
            line++;
            from = i + 1;
        }
        return {lineNumber: line, column: offset - from + 1};
    }

    /* What a new line after `line` starts with: the same indent, one step more after an opening
     * bracket or a colon (Python). */
    function indentAfter(line, unit) {
        var indent = /^[ \t]*/.exec(line)[0];
        if (/[{([:]\s*$/.test(line)) indent += unit;
        return indent;
    }

    /* Puts the text field over the code of a Monaco editor. opts: readOnly, onPaste(text, undo),
     * onRun, onSubmit, onSave, options (monaco.editor.EditorOption), label. */
    function attach(editor, opts) {
        opts = opts || {};
        var doc = typeof document !== 'undefined' ? document : null;
        if (!doc || !editor.getDomNode) return null;

        var area = doc.createElement('textarea');
        area.className = 'ote-area';
        area.setAttribute('wrap', 'off');
        area.setAttribute('spellcheck', 'false');
        area.setAttribute('autocomplete', 'off');
        area.setAttribute('autocorrect', 'off');
        area.setAttribute('autocapitalize', 'off');
        area.setAttribute('translate', 'no');
        if (opts.label) area.setAttribute('aria-label', opts.label);
        area.readOnly = !!opts.readOnly;

        /* Monaco builds the code's view anew each time a file is opened (setModel) and rewrites
         * the view's class list on focus, layout and theme changes. So the field goes back into
         * each new view, and the mark that hides Monaco's own cursor and selection is one of the
         * editor's options, which every view takes over. */
        var mark = 'ote-on';
        if (editor.updateOptions) {
            var extra = String(option('extraEditorClassName') || '');
            if ((' ' + extra + ' ').indexOf(' ' + mark + ' ') < 0) {
                editor.updateOptions({extraEditorClassName: (extra + ' ' + mark).trim()});
            }
        }

        function mount() {
            var dom = editor.getDomNode();
            if (!dom) return false;
            if (area.parentNode !== dom) dom.appendChild(area);
            if (dom.classList) dom.classList.add(mark);
            return true;
        }
        mount();

        var last = '';       // the editor's text as the field last saw it
        var applying = false;
        var pasting = false;

        function model() { return editor.getModel(); }

        function option(name) {
            var ids = opts.options;
            if (!ids || ids[name] === undefined || !editor.getOption) return null;
            try { return editor.getOption(ids[name]); } catch (e) { return null; }
        }

        /* The field takes the place, the font and the lines of the code. */
        function style() {
            var info = editor.getLayoutInfo ? editor.getLayoutInfo() : null;
            var s = area.style;
            if (info) {
                s.left = info.contentLeft + 'px';
                s.width = Math.max(0, info.width - info.contentLeft) + 'px';
                s.height = info.height + 'px';
            }
            var font = option('fontInfo');
            if (font) {
                s.fontFamily = font.fontFamily;
                s.fontSize = font.fontSize + 'px';
                s.fontWeight = font.fontWeight;
                s.lineHeight = font.lineHeight + 'px';
                s.letterSpacing = (font.letterSpacing || 0) + 'px';
                if (font.fontFeatureSettings) s.fontFeatureSettings = font.fontFeatureSettings;
            }
            var padding = option('padding');
            s.paddingTop = (padding && padding.top || 0) + 'px';
            s.paddingBottom = (padding && padding.bottom || 0) + 'px';
            var m = model();
            if (m && m.getOptions) s.tabSize = String(m.getOptions().tabSize || 4);
        }

        /* The editor's text into the field (a file was opened, the code was reset). */
        function refresh() {
            var m = model();
            if (!m) {
                area.hidden = true;
                last = '';
                return;
            }
            area.hidden = false;
            var text = m.getValue(LF);
            if (text !== area.value) {
                var focused = doc.activeElement === area;
                var a = area.selectionStart, b = area.selectionEnd;
                area.value = text;
                if (focused) area.setSelectionRange(Math.min(a, text.length), Math.min(b, text.length));
            }
            last = text;
            style();
            scrollFromEditor();
        }

        /* What was typed, deleted or pasted in the field goes into the editor as one edit. */
        function apply(inputType) {
            var m = model();
            if (!m || applying) return;
            var text = area.value;
            var d = diff(last, text);
            if (d.start === d.end && !d.text) return;
            var a = posAt(last, d.start), b = posAt(last, d.end);
            var paste = pasting || inputType === 'insertFromPaste' || inputType === 'insertFromDrop';
            pasting = false;
            applying = true;
            try {
                // A paste is its own step of undo, so the contest check can take back exactly it.
                if (paste) editor.pushUndoStop();
                editor.executeEdits(paste ? 'touch-paste' : 'touch', [{
                    range: {startLineNumber: a.lineNumber, startColumn: a.column, endLineNumber: b.lineNumber, endColumn: b.column},
                    text: d.text,
                    forceMoveMarkers: true
                }]);
                if (paste) editor.pushUndoStop();
            } finally {
                applying = false;
            }
            last = m.getValue(LF);
            if (last !== area.value) refresh();
            selectionToEditor();
            if (paste && d.text && opts.onPaste) {
                opts.onPaste(d.text, function undo() { editor.trigger('anticheat', 'undo'); });
            }
        }

        /* The cursor and the selection follow into the editor, for whatever reads them there. */
        function selectionToEditor() {
            var m = model();
            if (!m || doc.activeElement !== area) return;
            var text = area.value;
            var a = posAt(text, area.selectionStart), b = posAt(text, area.selectionEnd);
            var forward = area.selectionDirection !== 'backward';
            var from = forward ? a : b, to = forward ? b : a;
            editor.setSelection({
                selectionStartLineNumber: from.lineNumber, selectionStartColumn: from.column,
                positionLineNumber: to.lineNumber, positionColumn: to.column
            });
        }

        function insert(text) {
            area.focus();
            var done = false;
            try { done = doc.execCommand && doc.execCommand('insertText', false, text); } catch (e) { done = false; }
            if (!done) {
                area.setRangeText(text, area.selectionStart, area.selectionEnd, 'end');
                apply('insertText');
            }
        }

        function shortcut(e, run) {
            if (!run) return false;
            e.preventDefault();
            e.stopPropagation();
            run();
            return true;
        }

        area.addEventListener('input', function (e) { apply(e && e.inputType); });
        area.addEventListener('paste', function () {
            pasting = true;
            setTimeout(function () { pasting = false; }, 0);
        });
        area.addEventListener('keydown', function (e) {
            if (e.isComposing || e.keyCode === 229) return;
            var mod = e.ctrlKey || e.metaKey;
            if (e.key === 'Enter' && mod) {
                if (e.shiftKey) shortcut(e, opts.onSubmit);
                else shortcut(e, opts.onRun);
                return;
            }
            if (mod && (e.key === 's' || e.key === 'S')) { shortcut(e, opts.onSave); return; }
            if (area.readOnly || mod || e.altKey) return;
            var unit = new Array((Number(area.style.tabSize) || 4) + 1).join(' ');
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                var before = area.value.substring(0, area.selectionStart);
                insert('\n' + indentAfter(before.substring(before.lastIndexOf('\n') + 1), unit));
            } else if (e.key === 'Tab' && !e.shiftKey) {
                e.preventDefault();
                insert(unit);
            }
        });
        doc.addEventListener('selectionchange', selectionToEditor);
        area.addEventListener('select', selectionToEditor);

        /* One scroll for both: the field scrolls, the code under it follows, and back. */
        function scrollFromEditor() {
            var top = editor.getScrollTop(), left = editor.getScrollLeft();
            if (Math.abs(area.scrollTop - top) > 1) area.scrollTop = top;
            if (Math.abs(area.scrollLeft - left) > 1) area.scrollLeft = left;
        }

        area.addEventListener('scroll', function () {
            if (Math.abs(area.scrollTop - editor.getScrollTop()) > 1 ||
                Math.abs(area.scrollLeft - editor.getScrollLeft()) > 1) {
                editor.setScrollPosition({scrollTop: area.scrollTop, scrollLeft: area.scrollLeft});
            }
        }, {passive: true});
        editor.onDidScrollChange(scrollFromEditor);
        editor.onDidChangeModelContent(function () { if (!applying) refresh(); });
        editor.onDidChangeModel(function () { mount(); refresh(); });
        if (editor.onDidLayoutChange) editor.onDidLayoutChange(style);
        if (editor.onDidChangeConfiguration) editor.onDidChangeConfiguration(style);
        refresh();

        return {
            area: area,
            focus: function () { area.focus(); },
            refresh: refresh
        };
    }

    return {attach: attach, isTouchDevice: isTouchDevice, diff: diff, posAt: posAt, indentAfter: indentAfter};
});
