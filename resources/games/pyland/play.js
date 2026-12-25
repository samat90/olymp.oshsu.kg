/* PyLand: the page of a level and of the workshop. Runs the program step by step and checks the level. */
(function (root) {
    'use strict';

    var PyLand = root.PyLand;
    var page = root.PYLAND_PAGE;
    var s = page.strings;
    var level = page.level;
    var SPEEDS = [520, 240, 70];
    var LINES_PER_FRAME = 300;

    function $(id) { return document.getElementById(id); }

    // Libraries drawn on the field (turtle, tkinter): each has a view that plays its events.
    function views(fn) {
        var all = PyLand.views || {};
        return Object.keys(all).map(function (name) { return fn(all[name]); });
    }

    function store(key, value) {
        try {
            if (value === undefined) return root.localStorage.getItem(key);
            root.localStorage.setItem(key, value);
        } catch (e) { /* private mode or full: the page works without it */ }
        return null;
    }

    // The draft of a saved project belongs to that saved version: after saving elsewhere it is not brought back.
    var GUEST_DRAFT = 'pyland:guest-workshop';
    var draftKey = 'pyland:' + page.user + ':' + (level ? level.id : workshopDraft());
    var solution = level ? decode(level.solution) : '';
    var sound = PyLand.sound;
    var scene = new PyLand.Scene($('pl-scene'), sound);
    var output = $('pl-output');
    var message = $('pl-message');
    var run = null;
    // input(): the program waits for a line typed here.
    var ask = document.createElement('form');
    ask.className = 'pl-ask';
    ask.hidden = true;
    var answer = document.createElement('input');
    answer.setAttribute('autocomplete', 'off');
    answer.setAttribute('autocapitalize', 'off');
    answer.setAttribute('spellcheck', 'false');
    answer.setAttribute('enterkeyhint', 'send');
    answer.maxLength = 1000;
    answer.setAttribute('aria-label', 'input()');
    answer.placeholder = 'input()';
    ask.appendChild(answer);
    output.parentNode.insertBefore(ask, output.nextSibling);
    ask.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!run || !run.asking) return;
        run.asking = false;
        run.interpreter.answer = answer.value;
        answer.value = '';
        ask.hidden = true;
        advance(run);
    });

    function workshopDraft() {
        return 'ws:' + (page.project.key ? page.project.key + ':' + page.project.version : 'new');
    }

    /** Survives signing in within the same tab, and nothing else (school computers are shared). */
    function guestDraft(value) {
        try {
            if (value === undefined) return root.sessionStorage.getItem(GUEST_DRAFT);
            if (value === null) root.sessionStorage.removeItem(GUEST_DRAFT);
            else root.sessionStorage.setItem(GUEST_DRAFT, value);
        } catch (e) { /* private mode */ }
        return null;
    }

    function decode(text) {
        var raw = atob(text), bytes = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
        return new TextDecoder('utf-8').decode(bytes);
    }

    function spec(variant) {
        if (level) return PyLand.world.variants(level)[variant || 0];
        return {pen: true, width: 10, height: 7, hero: $('pl-hero').value, background: $('pl-background').value};
    }

    function initialCode() {
        var draft = store(draftKey);
        if (level) return draft !== null ? draft : (page.saved || level.start || '');
        if (page.project.key) return page.project.mine && draft !== null ? draft : page.project.code;
        if (draft !== null) return draft;
        var guest = page.signedIn ? guestDraft() : null;
        return guest !== null ? guest : s.starter;
    }

    var editor = new PyLand.Editor($('pl-editor'), {
        code: initialCode(),
        view: level ? level.view : 'blocks',
        blocks: level ? level.blocks : null,
        strings: s,
        onChange: function (code) {
            if (!page.readOnly) store(draftKey, code);
            if (!level && !page.signedIn && !page.project.key) guestDraft(code);
        }
    });

    function reset(variant) {
        stop();
        var world = new PyLand.world.World(spec(variant));
        var ghost = null;
        if (level && (level.check.indexOf('trail') >= 0 || level.check.indexOf('stamps') >= 0)) {
            ghost = PyLand.world.simulate(solution, spec(variant)).world;
        }
        scene.show(world, ghost);
        views(function (v) { v.reset($('pl-scene')); });
        output.textContent = '';
        output.hidden = true;
        ask.hidden = true;
        say('');
        editor.show(0);
    }

    function say(text, kind, actions) {
        message.textContent = '';
        message.hidden = !text;
        message.className = 'pl-message' + (kind ? ' pl-' + kind : '');
        if (!text) return;
        var span = document.createElement('span');
        span.textContent = text;
        message.appendChild(span);
        (actions || []).forEach(function (action) {
            var el = document.createElement(action.href ? 'a' : 'button');
            el.className = 'pl-btn' + (action.primary ? ' pl-btn-primary' : '');
            el.textContent = action.text;
            if (action.href) el.href = action.href;
            else {
                el.type = 'button';
                el.addEventListener('click', action.run);
            }
            message.appendChild(el);
        });
    }

    function running(on) {
        $('pl-run').hidden = on;
        $('pl-stop').hidden = !on;
        document.querySelector('.pl').classList.toggle('pl-running', on);
    }

    function stop() {
        if (run) run.dead = true;
        run = null;
        ask.hidden = true;
        scene.stop();
        views(function (v) { v.stop(); });
        running(false);
    }

    function failure(error) {
        editor.show(error.line, true);
        say((error.line ? s.line + ' ' + error.line + ': ' : '') + error.message, 'bad');
    }

    function print(text) {
        output.hidden = false;
        output.textContent += text;
        output.scrollTop = output.scrollHeight;
    }

    /** Starts a program; stepping runs one line at a time. */
    function start(variant, stepping) {
        sound.unlock();
        reset(variant);
        var code = editor.getCode(), tree;
        try {
            tree = PyLand.interp.parse(code);
        } catch (error) {
            if (error.name !== 'PyError') throw error;
            failure(error);
            return;
        }
        var program = PyLand.world.start(tree, spec(variant));
        run = {events: program.events, interpreter: program.interpreter, code: code, variant: variant,
               stepping: stepping, lines: 0, dead: false, waiting: false, asking: false, calls: [], idle: false};
        running(true);
        if (root.innerWidth < 860 && !fullScreen.on) $('pl-stage').scrollIntoView({block: 'start', behavior: 'smooth'});
        advance(run);
    }

    function advance(current) {
        var batch = 0;
        for (;;) {
            if (current.dead) return;
            var next;
            try {
                next = current.events.next();
            } catch (error) {
                running(false);
                run = null;
                views(function (v) { v.stop(); });
                if (error.name !== 'PyError') throw error;
                failure(error);
                return;
            }
            if (next.done) {
                finish(current);
                return;
            }
            var event = next.value;
            var step = SPEEDS[+$('pl-speed').value];
            if (event.type === 'line') {
                editor.show(event.line);
                if (current.stepping && current.lines++ > 0) {
                    current.waiting = true;
                    return;
                }
                if (++batch > LINES_PER_FRAME) {
                    setTimeout(advance, 0, current);
                    return;
                }
            } else if (event.type === 'tick') {
                setTimeout(advance, 0, current);
                return;
            } else if (event.type === 'print' || event.type === 'echo') {
                print(event.text);
            } else if (event.type === 'input') {
                current.asking = true;
                output.hidden = false;
                ask.hidden = false;
                answer.focus();
                // The phone keyboard must not cover the field.
                setTimeout(function () { ask.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }, 300);
                return;
            } else if (PyLand.views && PyLand.views[event.type]) {
                if (!PyLand.views[event.type].play($('pl-scene'), event, step, function () { advance(current); })) return;
            } else {
                scene.play(event, step, function () { advance(current); });
                return;
            }
        }
    }

    function step() {
        if (run && run.waiting) {
            run.waiting = false;
            advance(run);
        } else if (!run) {
            start(0, true);
        } else {
            run.stepping = true;
            run.lines = 1;
        }
    }

    /** A window or a key handler keeps the program alive after its end, as mainloop does: their calls run here. */
    function callNext(current) {
        var call = current.calls.shift();
        current.idle = false;
        current.stepping = false;
        current.events = current.interpreter.callback(call[0], call[1]);
        advance(current);
    }

    PyLand.gui = {
        call: function (func, args) {
            var current = run;
            if (!current || current.dead || !current.interpreter) return;
            if (current.calls.length < 50) current.calls.push([func, args || []]);
            if (current.idle) callNext(current);
        },
        /** A window was closed: with nothing left to wait for, the program ends. */
        check: function () {
            if (run && run.idle && !views(function (v) { return v.alive(); }).some(Boolean)) {
                run.idle = false;
                finish(run);
            }
        }
    };

    function finish(current) {
        if (!level && current.calls.length) {
            callNext(current);
            return;
        }
        if (!level && views(function (v) { return v.alive(); }).some(Boolean)) {
            current.idle = true;
            editor.show(0);
            return;
        }
        running(false);
        run = null;
        editor.show(0);
        if (!level) {
            say('');
            return;
        }
        var result = PyLand.world.check(level, current.code, solution);
        if (result.ok) {
            win(result.stars, current.code);
        } else if (result.variant > 0) {
            say(s.otherMap, 'bad', [{text: s.show, run: function () { start(result.variant, false); }}]);
        } else if (result.why === 'error') {
            failure(result.error);
        } else if (result.why === 'require') {
            say(s.require + ' ' + result.missing.join(', '), 'bad');
        } else if (result.why === 'forbid') {
            say(s.forbid + ' ' + result.missing.join(', '), 'bad');
        } else {
            say(s.why[result.why] || s.tryAgain, 'bad');
        }
    }

    function win(stars, code) {
        sound.effect('win');
        var best = Math.max(stars, page.stars || 0);
        page.stars = best;
        paintStars(best);
        var actions = [];
        if (page.next) actions.push({text: s.next, href: page.next, primary: true});
        else actions.push({text: s.map, href: page.mapUrl, primary: true});
        var text = s.win + ' ' + '★'.repeat(stars) + '☆'.repeat(3 - stars) + (stars < 3 ? '. ' + s.shorter : '');
        say(text, 'good', actions);
        confetti();
        save(stars, code);
    }

    function confetti() {
        var box = $('pl-scene');
        var colors = ['#e5484d', '#ffc53d', '#30a46c', '#3e63dd', '#e93d82'];
        for (var i = 0; i < 40; i++) {
            var piece = document.createElement('i');
            piece.className = 'pl-confetti';
            piece.style.left = Math.random() * 100 + '%';
            piece.style.background = colors[i % colors.length];
            piece.style.animationDelay = Math.random() * 0.4 + 's';
            box.appendChild(piece);
            setTimeout(function (el) { box.removeChild(el); }, 2200, piece);
        }
    }

    function paintStars(count) {
        var el = $('pl-stars');
        if (el) el.textContent = '★'.repeat(count) + '☆'.repeat(3 - count);
    }

    function send(url, body) {
        return root.fetch(url, {
            method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': page.csrf},
            body: JSON.stringify(body)
        }).then(function (response) {
            return response.json().then(function (data) {
                data.status = response.status;
                return data;
            });
        });
    }

    function save(stars, code, again) {
        if (!page.signedIn) {
            var all = JSON.parse(store('pyland:0:stars') || '{}');
            all[level.id] = Math.max(stars, all[level.id] || 0);
            store('pyland:0:stars', JSON.stringify(all));
            return;
        }
        if (!page.saveUrl) return;
        send(page.saveUrl, {level: level.id, stars: stars, code: code}).then(function (data) {
            if (data.status === 429 && !again) setTimeout(save, 2500, stars, code, true);
            else if (!data.ok) say(s.notSaved, 'bad');
        }).catch(function () { say(s.notSaved, 'bad'); });
    }

    // ---------- the field over the whole screen ----------
    var fullScreen = (function () {
        var stage = $('pl-stage'), toggle = $('pl-full'), state = {on: false, native: false};
        function nativeElement() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
        function paint() {
            stage.classList.toggle('pl-full', state.on);
            document.documentElement.classList.toggle('pl-full-page', state.on);
            toggle.setAttribute('aria-pressed', String(state.on));
            toggle.title = state.on ? s.exitFull : s.full;
            toggle.setAttribute('aria-label', toggle.title);
            toggle.classList.toggle('pl-on', state.on);
        }
        function enter() {
            state.on = true;
            paint();
            var request = stage.requestFullscreen || stage.webkitRequestFullscreen;
            if (!request) return; // iPhone: the layer alone covers the screen
            try {
                var done = request.call(stage);
                if (done && done.catch) done.catch(function () { /* refused: the layer stays */ });
            } catch (e) { /* the same */ }
        }
        function exit() {
            state.on = false;
            paint();
            if (nativeElement()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        }
        function changed() {
            if (nativeElement() === stage) state.native = true;
            else if (state.native) {
                // Esc or the system's own gesture left full screen.
                state.native = false;
                if (state.on) exit();
            }
        }
        toggle.addEventListener('click', function () { if (state.on) exit(); else enter(); });
        document.addEventListener('fullscreenchange', changed);
        document.addEventListener('webkitfullscreenchange', changed);
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && state.on && !nativeElement()) exit();
        });
        return state;
    })();

    // ---------- buttons ----------
    $('pl-run').addEventListener('click', function () { start(0, false); });
    $('pl-stop').addEventListener('click', function () { stop(); editor.show(0); });
    $('pl-step').addEventListener('click', function () { sound.unlock(); step(); });
    $('pl-reset').addEventListener('click', function () { reset(0); });
    var mute = $('pl-mute');
    function paintMute() {
        mute.textContent = sound.isMuted() ? '🔇' : '🔊';
        mute.setAttribute('aria-pressed', String(sound.isMuted()));
    }
    mute.addEventListener('click', function () { sound.toggle(); paintMute(); });
    paintMute();
    var speed = $('pl-speed');
    speed.value = store('pyland-speed') || '1';
    speed.addEventListener('change', function () { store('pyland-speed', speed.value); });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            start(0, false);
        }
    });

    if (level) {
        var hintButton = $('pl-hint');
        var shown = 0;
        hintButton.addEventListener('click', function () {
            var list = $('pl-hints');
            if (shown >= level.hints.length) {
                list.hidden = !list.hidden;
                return;
            }
            var item = document.createElement('li');
            item.textContent = level.hints[shown++];
            list.appendChild(item);
            list.hidden = false;
        });
        $('pl-clear').addEventListener('click', function () {
            var clear = function () {
                editor.setCode(level.start || '');
                reset(0);
            };
            if (!editor.getCode().trim()) return clear();
            var ask = root.OlympUI ? root.OlympUI.confirm(s.confirmClear) : Promise.resolve(root.confirm(s.confirmClear));
            ask.then(function (yes) { if (yes) clear(); });
        });
        if (!page.signedIn) {
            page.stars = JSON.parse(store('pyland:0:stars') || '{}')[level.id] || 0;
        }
        paintStars(page.stars || 0);
    } else {
        root.PYLAND_WORKSHOP({
            page: page, editor: editor, reset: function () { reset(0); }, send: send, say: say,
            saved: function (code) {
                try { root.localStorage.removeItem(draftKey); } catch (e) { /* private mode */ }
                guestDraft(null);
                draftKey = 'pyland:' + page.user + ':' + workshopDraft();
                // What was typed while the save was on its way stays a draft.
                if (editor.getCode() !== code) store(draftKey, editor.getCode());
            }
        });
    }

    reset(0);
})(this);
