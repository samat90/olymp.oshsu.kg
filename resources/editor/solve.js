/* Problem "solve" page: statement on the left, editor and run panel on the right. */
document.addEventListener('DOMContentLoaded', function () {
    'use strict';

    var data = window.OLYMP_SOLVE;
    var E = window.OlympEditor;
    var $ = function (sel) { return document.querySelector(sel); };
    var languages = {};
    data.languages.forEach(function (lang) { languages[String(lang.id)] = lang; });

    var select = $('#id_language');
    var status = $('#oe-status');
    var form = $('#problem_submit');
    var runner = data.runnerEnabled ? new E.Runner({problem: data.problem}) : null;
    var editor = null;
    var currentLang = select ? select.value : null;

    function storageGet(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
    function storageSet(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* ignore */ } }

    // Drafts belong to one account: on a shared computer the next user must not see them.
    function draftKey(langId) {
        var lang = languages[String(langId)];
        return 'draft:' + (data.user || 0) + ':' + data.problem + ':' + (lang ? lang.key : langId);
    }
    // Drafts of earlier versions (draft:<problem>:<language>) did not say whose they were.
    try {
        Object.keys(localStorage).forEach(function (k) {
            if (/^draft:[^:]+:[^:]+$/.test(k)) localStorage.removeItem(k);
        });
    } catch (e) { /* ignore */ }

    // The editor starts empty: the student writes the solution. Drafts that are only the old
    // ready-made language template (saved by earlier versions) count as empty too.
    function sourceFor(langId) {
        var saved = storageGet(draftKey(langId));
        var lang = languages[String(langId)];
        if (saved === null || (lang && lang.template && saved === lang.template)) return '';
        return saved;
    }

    /* How the code got into the editor, for course problems (judge/utils/solution_checks.py): characters typed,
     * characters pasted from outside the page, own code the editor started with, time since the first change.
     * Kept with the draft so that a reload does not lose it. */
    var typing = window.OlympTyping.create(function (langId) { return 'typing:' + draftKey(langId); });

    var statusTimer = null;
    function setStatus(text) {
        if (!status) return;
        status.textContent = text || '';
        clearTimeout(statusTimer);
        if (text) statusTimer = setTimeout(function () { status.textContent = ''; }, 3000);
    }

    /* ---- running: the program works in the console below the editor ---- */
    var terminal = $('#oe-terminal');
    var cons = runner && terminal && window.Terminal ? new window.OlympConsole(terminal, runner) : null;
    var runBtn = $('#oe-run-btn');
    var stopBtn = $('#oe-stop-btn');
    if (cons) cons.onState = function (on) {
        if (runBtn) runBtn.disabled = on;
        if (stopBtn) stopBtn.disabled = !on;
    };

    function language() {
        var lang = languages[String(select.value)];
        return lang ? lang.key : null;
    }

    // Scratch programs are project files: they are uploaded, not typed.
    function isFile(langId) {
        var lang = languages[String(langId)];
        return !!(lang && lang.file);
    }

    var pane = new E.ScratchPane($('#oe-editor'), {
        onLoad: function (data) { storageSet(draftKey(currentLang), data); setStatus(E.T.uploaded); }
    });

    function source() {
        if (select && isFile(select.value)) return pane.data || '';
        return editor ? editor.getValue() : null;
    }

    /* ---- phones: Statement / Code / Console tabs ---- */
    var solveEl = $('#oe-solve');
    var phone = window.matchMedia('(max-width: 900px)');
    function setPane(name) {
        if (!solveEl) return;
        solveEl.className = solveEl.className.replace(/oe-pane-\w+/g, '').trim() + ' oe-pane-' + name;
        document.querySelectorAll('.oe-mtab').forEach(function (b) {
            b.classList.toggle('oe-active', b.getAttribute('data-pane') === name);
        });
        setTimeout(function () {
            if (editor && editor.layout) editor.layout();
            if (cons) cons.refit();
            window.scrollTo(0, 0);
        }, 30);
    }
    document.querySelectorAll('.oe-mtab').forEach(function (b) {
        b.addEventListener('click', function () { setPane(b.getAttribute('data-pane')); });
    });
    if (location.hash === '#code') setPane('code');

    function run() {
        if (phone.matches) setPane('result');
        var code = source();
        if (!cons || code === null || cons.running()) return;
        if (!code) { setStatus(E.T.scratchEmpty); return; }
        cons.run(language(), code);
    }

    if (runBtn) runBtn.addEventListener('click', run);
    if (stopBtn) stopBtn.addEventListener('click', function () { if (cons) cons.stop(); });

    /* ---- submit ---- */
    var submitting = false;
    form.addEventListener('submit', function (e) {
        var code = source();
        var file = select && isFile(select.value);
        if (code === null) { e.preventDefault(); return; }
        if (!code.trim()) {
            e.preventDefault();
            setStatus(file ? E.T.scratchEmpty : E.T.emptyCode);
            return;
        }
        if (code.length > (file ? E.MAX_PROJECT : 65536)) {
            e.preventDefault();
            alert(file ? E.T.scratchTooBig : E.T.tooLong);
            return;
        }
        if (submitting) { e.preventDefault(); return; }
        submitting = true;
        $('#id_source').value = code;
        var signals = $('#id_signals');
        if (signals) signals.value = JSON.stringify(file ? {file: 1} : typing.signals(currentLang, code));
        var btn = $('#oe-submit-btn');
        if (btn) btn.disabled = true;
    });

    /* ---- editor ---- */
    var initial = data.initialSource !== null ? data.initialSource : (select ? sourceFor(select.value) : '');
    if (currentLang) typing.start(currentLang, initial, data.initialSource !== null);
    var lang0 = select ? languages[String(select.value)] : null;
    if (lang0 && lang0.file) {
        pane.show(initial);
        initial = '';
    }

    E.create($('#oe-editor'), {
        value: initial,
        ace: lang0 ? lang0.ace : 'text',
        onRun: run,
        onSubmit: function () { if (form.requestSubmit) form.requestSubmit(); else form.submit(); },
        onSave: function () { storageSet(draftKey(currentLang), editor.getValue()); setStatus(E.T.saved); },
        onChange: function (value) { if (currentLang) storageSet(draftKey(currentLang), value); },
        onEdit: function (e) { if (currentLang) typing.edit(currentLang, e, editor ? editor.getValue() : ''); },
        onExternalPaste: function (text, undo) {
            if (currentLang) typing.paste(currentLang, text);
            if (window.OlympAnticheat) window.OlympAnticheat.onPaste(text, undo);
        }
    }).then(function (ed) {
        editor = ed;
        var loading = document.querySelector('.oe-editor-loading');
        if (loading) loading.remove();
        if (!(lang0 && lang0.file)) ed.focus();
    }).catch(function () {
        $('#oe-editor').innerHTML = '<div class="oe-editor-loading">' + E.escape(E.T.editorFailed) + '</div>';
    });

    if (select) {
        select.addEventListener('change', function () {
            var lang = languages[String(select.value)];
            var oldLang = languages[String(currentLang)];
            var oldId = currentLang;
            if (lang && lang.file) {
                currentLang = select.value;
                pane.show(sourceFor(select.value));
                return;
            }
            pane.hide();
            if (!editor) return;
            var old = editor.getValue();
            // Keep the code when the user only switches between versions of one language (C++14 -> C++17).
            var keep = oldLang && !oldLang.file && lang && oldLang.ace === lang.ace && old.trim();
            currentLang = select.value;
            editor.setLanguage(lang ? lang.ace : 'text');
            if (keep) typing.carry(oldId, currentLang);
            else {
                var next = sourceFor(select.value);
                typing.start(currentLang, next, false);
                editor.setValue(next);
            }
            storageSet(draftKey(currentLang), editor.getValue());
        });
    }

    /* ---- resizable split ---- */
    function dragger(handle, onMove) {
        if (!handle) return;
        handle.addEventListener('mousedown', function (e) {
            e.preventDefault();
            handle.classList.add('oe-dragging');
            function move(ev) { onMove(ev); }
            function up() {
                handle.classList.remove('oe-dragging');
                document.removeEventListener('mousemove', move);
                document.removeEventListener('mouseup', up);
            }
            document.addEventListener('mousemove', move);
            document.addEventListener('mouseup', up);
        });
    }

    var solve = $('#oe-solve');
    var split = storageGet('oe-split');
    if (split) solve.style.gridTemplateColumns = split + 'fr 6px 1fr';
    dragger($('#oe-splitter'), function (ev) {
        var rect = solve.getBoundingClientRect();
        var x = Math.min(Math.max(ev.clientX - rect.left, 260), rect.width - 320);
        var ratio = (x / (rect.width - x - 6)).toFixed(3);
        solve.style.gridTemplateColumns = ratio + 'fr 6px 1fr';
        storageSet('oe-split', ratio);
        if (cons) cons.refit();
    });

    var panel = $('#oe-panel');
    var panelHeight = storageGet('oe-panel-h');
    if (panel && panelHeight) panel.style.flexBasis = panelHeight + 'px';
    dragger($('#oe-hsplit'), function (ev) {
        var work = panel.parentNode.getBoundingClientRect();
        var h = Math.min(Math.max(work.bottom - ev.clientY, 90), work.height - 160);
        panel.style.flexBasis = h + 'px';
        storageSet('oe-panel-h', Math.round(h));
        if (cons) cons.refit();
    });
});
