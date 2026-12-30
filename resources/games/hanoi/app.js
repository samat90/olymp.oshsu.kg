/* «Ханойская башня»: the page of a level. The board is SVG; disks are moved by a tap on two rods, by dragging, by
 * the keys 1-4 (A-D), or by a Python program. The rules and the check are in core.js. */
(function () {
    'use strict';

    var page = window.HANOI_PAGE, s = page.strings, core = window.Hanoi.core, P = window.PyLand;
    var level = page.level, spec = core.spec(level.variant, level.n), g = core.geometry(spec);
    var SVG = 'http://www.w3.org/2000/svg';
    var SPEEDS = [420, 150, 28];
    var STARTERS = {four: 'move("A", "D")\n', bicolor: 'move("A", "B")\n', cyclic: 'move("A", "B")\n',
                    adjacent: 'move("A", "B")\n'};
    var PALETTE = {
        h_move: 'move("A", "C")', h_n: 'print(n)', h_tower: 'disks = tower("A")', h_rods: 'for r in rods:',
        h_len: 'k = len(tower("B"))', h_colors: 'c = colors("A")'
    };

    var app = document.getElementById('hn-app');
    var board = document.getElementById('hn-board');
    var movesBox = document.getElementById('hn-moves');
    var message = document.getElementById('hn-message');
    var output = document.getElementById('hn-output');
    var starsBox = document.getElementById('hn-stars');
    var $ = function (id) { return document.getElementById(id); };

    var state = core.clone(level.start);
    var history = [];
    var hinted = false;
    var finished = false;
    var selected = null;      // the rod whose top disk is lifted
    var drag = null;
    var moving = 0;           // animations running
    var mode = 'hand';
    var playback = null;      // the run of a program being shown
    var editor = null;
    var svg, diskEls = {}, rodEls = [];

    // ---------------------------------------------------------------- saving

    var user = page.user || 0;
    var STARS_KEY = 'hanoi:stars:' + user, PENDING_KEY = 'hanoi:pending:' + user;
    var CODE_KEY = 'hanoi:code:' + user + ':' + level.id;

    function read(name) {
        try { return JSON.parse(window.localStorage.getItem(name) || 'null') || {}; } catch (e) { return {}; }
    }

    function write(name, value) {
        try { window.localStorage.setItem(name, JSON.stringify(value)); } catch (e) { /* private mode, full */ }
    }

    function bestStars() { return Math.max(page.stars || 0, read(STARS_KEY)[level.id] || 0); }

    function showStars(pop) {
        var n = bestStars();
        starsBox.textContent = '★'.repeat(n) + '☆'.repeat(3 - n);
        if (pop) {
            starsBox.classList.remove('pl-pop');
            void starsBox.offsetWidth;
            starsBox.classList.add('pl-pop');
        }
    }

    function flush() {
        if (!page.saveUrl || page.busy) return;
        var pending = read(PENDING_KEY), ids = Object.keys(pending);
        if (!ids.length) return;
        var items = ids.slice(0, 40).map(function (id) { return pending[id]; });
        fetch(page.saveUrl, {
            method: 'POST', credentials: 'same-origin', body: JSON.stringify({items: items}),
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': page.csrf}
        }).then(function (response) {
            if (response.status === 503) {
                page.busy = true;
                return null;
            }
            return response.json().catch(function () { return null; }).then(function (data) {
                if (!response.ok && response.status !== 400) return;
                var left = read(PENDING_KEY);
                var done = (data && data.saved) || [];
                if (data && data.rejected) data.rejected.forEach(function (i) { if (items[i]) done.push(items[i].level); });
                if (response.status === 400 && !(data && data.saved)) done = ids.slice(0, 40);
                done.forEach(function (id) { delete left[id]; });
                write(PENDING_KEY, left);
            });
        }).catch(function () { /* offline: sent next time */ });
    }

    function remember(result) {
        var stars = read(STARS_KEY);
        stars[level.id] = Math.max(stars[level.id] || 0, result.stars);
        write(STARS_KEY, stars);
        if (page.signedIn) {
            var pending = read(PENDING_KEY);
            pending[level.id] = core.better(pending[level.id], result);
            write(PENDING_KEY, pending);
            flush();
        }
        showStars(true);
    }

    // ---------------------------------------------------------------- the board

    function el(tag, attrs, parent, textValue) {
        var out = document.createElementNS(SVG, tag);
        Object.keys(attrs || {}).forEach(function (name) { out.setAttribute(name, attrs[name]); });
        if (textValue !== undefined) out.textContent = textValue;
        if (parent) parent.appendChild(out);
        return out;
    }

    function diskFill(d) {
        if (spec.bicolor) return core.color(spec, d) === 'red' ? '#e5484d' : '#3e7bfa';
        var hue = (210 + 300 * (core.size(spec, d) - 1) / Math.max(1, spec.n - 1)) % 360;
        return 'hsl(' + hue + ', 72%, 56%)';
    }

    function labelClass(rod) {
        if (spec.bicolor) return rod === 1 ? ' hn-goal hn-red' : rod === 2 ? ' hn-goal hn-blue' : '';
        return rod === spec.goal ? ' hn-goal' : '';
    }

    function build() {
        svg = el('svg', {viewBox: '0 0 ' + g.width + ' ' + g.height, class: 'hn-svg', role: 'img',
                         'aria-label': s.tower});
        var top = g.base - g.rodHeight;
        for (var r = 0; r < spec.rods; r++) {
            var x = g.x(r), group = el('g', {class: 'hn-rod', 'data-rod': r}, svg);
            el('rect', {class: 'hn-col', x: x - g.col / 2, y: 0, width: g.col, height: g.base + 34}, group);
            el('rect', {class: 'hn-pole', x: x - 4, y: top, width: 8, height: g.rodHeight, rx: 4}, group);
            el('text', {class: 'hn-label' + labelClass(r), x: x, y: g.base + 27}, group, core.NAMES[r]);
            rodEls.push(group);
        }
        el('rect', {class: 'hn-base', x: 6, y: g.base, width: g.width - 12, height: 8, rx: 4}, svg);
        if (spec.links === 'line') {
            for (var i = 0; i + 1 < spec.rods; i++) {
                el('text', {class: 'hn-link', x: (g.x(i) + g.x(i + 1)) / 2, y: g.base + 27}, svg, '↔');
            }
        }
        if (spec.links === 'ring') {
            for (var j = 0; j + 1 < spec.rods; j++) {
                el('text', {class: 'hn-link', x: (g.x(j) + g.x(j + 1)) / 2, y: g.base + 27}, svg, '→');
            }
            var y = g.base + 38, last = g.x(spec.rods - 1), first = g.x(0);
            el('path', {class: 'hn-ring', d: 'M' + last + ' ' + y + ' C' + last + ' ' + (y + 22) + ' ' + first + ' ' +
                        (y + 22) + ' ' + first + ' ' + (y + 4)}, svg);
            el('path', {class: 'hn-ring-head', d: 'M' + (first - 6) + ' ' + (y + 12) + ' L' + first + ' ' + (y + 2) +
                        ' L' + (first + 6) + ' ' + (y + 12)}, svg);
        }
        for (var d = 1; d <= spec.disks; d++) {
            var w = g.w(d);
            diskEls[d] = el('rect', {class: 'hn-disk', width: w, height: g.disk - 3, rx: Math.min(9, g.disk / 2),
                                     fill: diskFill(d), 'data-w': w}, svg);
        }
        board.appendChild(svg);
        board.style.setProperty('--hn-ratio', (g.width / g.height).toFixed(3));
    }

    function place(d, x, y) {
        var rect = diskEls[d], w = +rect.getAttribute('data-w');
        rect.setAttribute('x', (x - w / 2).toFixed(1));
        rect.setAttribute('y', y.toFixed(1));
    }

    /** Every disk at its place on the rods. */
    function layout() {
        state.forEach(function (rod, r) {
            rod.forEach(function (d, i) { place(d, g.x(r), restY(r, i)); });
        });
    }

    /** The counter, the buttons and the lifted rod; the disks stay where they are. */
    function draw() {
        movesBox.textContent = history.length;
        $('hn-undo').disabled = !history.length || finished;
        rodEls.forEach(function (group, r) { group.classList.toggle('hn-picked', r === selected); });
    }

    function ease(t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; }

    /** Moves a disk along a path of points, the time shared by the lengths of the parts. */
    function fly(d, points, ms) {
        if (!ms || window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            var end = points[points.length - 1];
            place(d, end[0], end[1]);
            return Promise.resolve();
        }
        var lengths = [], total = 0;
        for (var i = 1; i < points.length; i++) {
            var len = Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
            lengths.push(len);
            total += len;
        }
        if (!total) return Promise.resolve();
        moving++;
        return new Promise(function (resolve) {
            var started = null;
            function frame(now) {
                if (started === null) started = now;
                var t = Math.min(1, (now - started) / ms), at = ease(t) * total, k = 0;
                while (k < lengths.length - 1 && at > lengths[k]) { at -= lengths[k]; k++; }
                var f = lengths[k] ? Math.min(1, at / lengths[k]) : 1, a = points[k], b = points[k + 1];
                place(d, a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f);
                if (t < 1) window.requestAnimationFrame(frame);
                else {
                    moving--;
                    resolve();
                }
            }
            window.requestAnimationFrame(frame);
        });
    }

    function current(d) {
        var rect = diskEls[d];
        return [+rect.getAttribute('x') + +rect.getAttribute('data-w') / 2, +rect.getAttribute('y')];
    }

    function restY(rod, index) { return g.y(index) + 1.5; }

    /** The animation of a move already applied to the state: up, across, down. */
    function flyMove(from, to, ms) {
        var d = state[to][state[to].length - 1], start = current(d);
        var points = [start, [start[0], g.lift], [g.x(to), g.lift], [g.x(to), restY(to, state[to].length - 1)]];
        return fly(d, points, ms);
    }

    function lift(rod) {
        var d = state[rod][state[rod].length - 1];
        return fly(d, [current(d), [g.x(rod), g.lift]], 110);
    }

    function lower(rod) {
        var d = state[rod][state[rod].length - 1], here = current(d);
        return fly(d, [here, [g.x(rod), g.lift], [g.x(rod), restY(rod, state[rod].length - 1)]], 140);
    }

    function shake(rod) {
        var group = rodEls[rod];
        group.classList.remove('hn-shake');
        void group.getBoundingClientRect();
        group.classList.add('hn-shake');
    }

    // ---------------------------------------------------------------- messages

    function say(textValue, kind, actions) {
        message.textContent = '';
        message.className = 'pl-message' + (kind ? ' pl-' + kind : '');
        message.hidden = !textValue;
        if (!textValue) return;
        var span = document.createElement('span');
        span.textContent = textValue;
        message.appendChild(span);
        (actions || []).forEach(function (item) {
            var b = item.href ? document.createElement('a') : document.createElement('button');
            b.className = 'pl-btn' + (item.primary ? ' pl-btn-primary' : '');
            b.textContent = item.label;
            if (item.href) b.href = item.href;
            else {
                b.type = 'button';
                b.addEventListener('click', item.onClick);
            }
            message.appendChild(b);
        });
    }

    var noteTimer = 0;

    function note(textValue) {
        clearTimeout(noteTimer);
        say(textValue, 'bad');
        noteTimer = setTimeout(function () { if (!finished) say(''); }, 2200);
    }

    function printOut(textValue, append) {
        output.textContent = append ? output.textContent + textValue : textValue;
        output.hidden = !output.textContent;
        output.scrollTop = output.scrollHeight;
    }

    function win(stars, moves, code) {
        finished = true;
        var line = s.win + ' ' + '★'.repeat(stars) + '☆'.repeat(3 - stars) + (stars < 3 ? ' ' + s.faster : '');
        if (page.signedIn && page.busy) line += ' ' + s.later;
        var actions = [{label: s.again, onClick: restart}];
        if (page.next) actions.push({label: s.next, href: page.next, primary: true});
        say(line, 'good', actions);
        remember({level: level.id, stars: stars, moves: moves, code: code || ''});
        draw();
    }

    // ---------------------------------------------------------------- playing by hand

    function restart() {
        stopPlayback();
        clearTimeout(noteTimer);
        state = core.clone(level.start);
        history = [];
        hinted = false;
        finished = false;
        selected = null;
        drag = null;
        say('');
        clearHint();
        layout();
        draw();
    }

    function tryMove(from, to) {
        var reason = core.why(spec, state, from, to);
        selected = null;
        if (reason) {
            if (reason !== 'same') {
                shake(to);
                note(s.why[reason] || '');
            }
            draw();
            return lower(from);
        }
        clearHint();
        core.apply(state, from, to);
        history.push([from, to]);
        draw();
        return flyMove(from, to, 170).then(function () {
            if (core.solved(spec, state)) {
                var stars = core.starsFor(history.length, level.par);
                win(hinted ? Math.min(stars, 2) : stars, history.length, '');
            }
        });
    }

    function tapRod(rod) {
        if (mode !== 'hand' || finished || moving || playback) return;
        if (selected !== null) {
            if (rod === selected) {
                selected = null;
                draw();
                lower(rod);
            } else {
                tryMove(selected, rod);
            }
            return;
        }
        if (!state[rod].length) return;
        selected = rod;
        draw();
        lift(rod);
    }

    function undo() {
        if (!history.length || finished || moving || playback) return;
        if (selected !== null) {
            selected = null;
            layout();
        }
        var last = history.pop();
        core.apply(state, last[1], last[0]);
        draw();
        flyMove(last[1], last[0], 150);
    }

    function point(e) {
        var box = svg.getBoundingClientRect();
        return [(e.clientX - box.left) * g.width / box.width, (e.clientY - box.top) * g.height / box.height];
    }

    function bindHand() {
        svg.addEventListener('pointerdown', function (e) {
            if (e.button > 0 || mode !== 'hand' || finished || moving || playback) return;
            var at = point(e), rod = g.rodAt(at[0]);
            if (selected === null && state[rod].length) {
                drag = {rod: rod, x: at[0], y: at[1], moved: false, id: e.pointerId};
                try { svg.setPointerCapture(e.pointerId); } catch (err) { /* old browsers */ }
            }
            e.preventDefault();
            tapRod(rod);
        });
        svg.addEventListener('pointermove', function (e) {
            if (!drag || e.pointerId !== drag.id || moving) return;
            var at = point(e);
            if (!drag.moved && Math.hypot(at[0] - drag.x, at[1] - drag.y) < 8) return;
            drag.moved = true;
            var d = state[drag.rod][state[drag.rod].length - 1];
            place(d, at[0], Math.max(2, Math.min(g.base - g.disk, at[1] - g.disk / 2)));
            rodEls.forEach(function (group, r) { group.classList.toggle('hn-over', r === g.rodAt(at[0])); });
        });
        var end = function (e) {
            if (!drag || e.pointerId !== drag.id) return;
            var was = drag;
            drag = null;
            rodEls.forEach(function (group) { group.classList.remove('hn-over'); });
            if (!was.moved || selected !== was.rod) return;
            var target = g.rodAt(point(e)[0]);
            if (target === was.rod || e.type === 'pointercancel') {
                selected = null;
                draw();
                lower(was.rod);
            } else {
                tryMove(was.rod, target);
            }
        };
        svg.addEventListener('pointerup', end);
        svg.addEventListener('pointercancel', end);
        document.addEventListener('keydown', function (e) {
            var field = document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
            if (field || mode !== 'hand' || e.altKey || e.metaKey) return;
            if ((e.ctrlKey && e.code === 'KeyZ') || e.key === 'Backspace') {
                e.preventDefault();
                undo();
                return;
            }
            if (e.ctrlKey) return;
            if (e.key === 'Escape' && selected !== null) {
                var picked = selected;
                selected = null;
                draw();
                lower(picked);
                return;
            }
            var index = '1234'.indexOf(e.key);
            if (index < 0) index = 'abcd'.indexOf(e.key.toLowerCase());
            if (index >= 0 && index < spec.rods) {
                e.preventDefault();
                tapRod(index);
            }
        });
    }

    var hintTimer = 0;

    function clearHint() {
        clearTimeout(hintTimer);
        if (!svg) return;
        Array.prototype.forEach.call(svg.querySelectorAll('.hn-hint'), function (item) {
            item.classList.remove('hn-hint');
        });
    }

    function showHint() {
        if (mode !== 'hand' || finished || moving || playback) return;
        if (selected !== null) {
            var picked = selected;
            selected = null;
            draw();
            lower(picked);
        }
        var button = $('hn-hint');
        button.disabled = true;
        // The first search of a big board takes a moment: let the button show it.
        setTimeout(function () {
            var move = core.hint(spec, state);
            button.disabled = false;
            if (!move) return;
            hinted = true;
            clearHint();
            diskEls[state[move[0]][state[move[0]].length - 1]].classList.add('hn-hint');
            rodEls[move[1]].classList.add('hn-hint');
            hintTimer = setTimeout(clearHint, 2600);
        }, 30);
    }

    // ---------------------------------------------------------------- playing with code

    function buildEditor() {
        Object.keys(PALETTE).forEach(function (k) { P.palette.BLOCKS[k] = PALETTE[k]; });
        var mine = Object.keys(PALETTE).filter(function (k) { return k !== 'h_colors' || spec.bicolor; });
        var keep = ['print', 'for', 'if', 'list', 'def'];
        var groups = [{key: s.tower, blocks: mine}]
            .concat(P.palette.GROUPS.filter(function (group) { return keep.indexOf(group.key) >= 0; }));
        var code = null;
        try { code = window.localStorage.getItem(CODE_KEY); } catch (e) { /* private mode */ }
        if (code === null) code = page.saved || STARTERS[level.variant] || 'move("A", "C")\n';
        editor = new P.Editor($('hn-editor'), {
            code: code, view: 'code', blocks: null, strings: s.editor, groups: groups,
            onChange: function (textValue) {
                playback = playback && playback.running ? playback : null;
                try { window.localStorage.setItem(CODE_KEY, textValue); } catch (e) { /* full */ }
            }
        });
    }

    function setRunning(on) {
        $('hn-run').hidden = on;
        $('hn-stop').hidden = !on;
        $('hn-step').disabled = on;
    }

    function stopPlayback() {
        if (playback) playback.stopped = true;
        playback = null;
        setRunning(false);
    }

    function prepare() {
        restart();
        printOut('');
        if (editor) editor.show(0);
        var result = core.check(level, editor.getCode(), page.lang);
        playback = {result: result, events: result.run.events, index: 0, running: false, stopped: false};
        return playback;
    }

    /** Plays the next event; resolves false at the end of the run. */
    function playNext(run, ms) {
        while (run.index < run.events.length && run.events[run.index].type === 'print') {
            printOut(run.events[run.index++].text, true);
        }
        if (run.index >= run.events.length) return Promise.resolve(false);
        var event = run.events[run.index++];
        if (editor && event.line) editor.show(event.line);
        core.apply(state, event.from, event.to);
        history.push([event.from, event.to]);
        draw();
        return flyMove(event.from, event.to, ms).then(function () { return true; });
    }

    function finish(run) {
        var result = run.result;
        playback = null;
        setRunning(false);
        if (editor) editor.show(0);
        if (result.run.error) {
            if (editor && result.run.error.line) editor.show(result.run.error.line, true);
            say(result.run.error.message, 'bad');
            return;
        }
        if (!result.ok) {
            say(result.message, 'bad');
            return;
        }
        win(result.stars, result.moves, editor.getCode());
    }

    function runCode() {
        if (moving) return;
        var run = prepare();
        run.running = true;
        setRunning(true);
        var speed = +$('hn-speed').value;
        // A long program at the top speed draws several moves per frame.
        var ms = run.events.length > 120 && speed === 2 ? 0 : SPEEDS[speed];
        var loop = function () {
            if (run.stopped) return;
            playNext(run, ms).then(function (more) {
                if (run.stopped) return;
                if (more) {
                    if (ms) loop();
                    else window.requestAnimationFrame(function () { batch(); });
                } else finish(run);
            });
        };
        var batch = function () {
            var steps = 0;
            var go = function () {
                if (run.stopped) return;
                playNext(run, 0).then(function (more) {
                    if (!more) return finish(run);
                    if (++steps < 4) go();
                    else window.requestAnimationFrame(batch);
                });
            };
            go();
        };
        loop();
    }

    function stepCode() {
        if (moving) return;
        var run = playback && !playback.running ? playback : prepare();
        playNext(run, SPEEDS[0] / 2).then(function (more) {
            if (!more) finish(run);
            else if (run.index >= run.events.length) finish(run);
        });
    }

    function resetCode() {
        restart();
        printOut('');
        if (editor) editor.show(0);
    }

    function setMode(next) {
        if (next === mode) return;
        mode = next;
        app.classList.toggle('hn-hand', mode === 'hand');
        app.classList.toggle('hn-code', mode === 'code');
        $('hn-mode-hand').classList.toggle('active', mode === 'hand');
        $('hn-mode-code').classList.toggle('active', mode === 'code');
        $('hn-mode-hand').setAttribute('aria-selected', String(mode === 'hand'));
        $('hn-mode-code').setAttribute('aria-selected', String(mode === 'code'));
        if (mode === 'code' && !editor) buildEditor();
        restart();
        printOut('');
        try { window.localStorage.setItem('hanoi:mode', mode); } catch (e) { /* private mode */ }
    }

    // ---------------------------------------------------------------- start

    build();
    layout();
    draw();
    showStars(false);
    bindHand();
    $('hn-undo').addEventListener('click', undo);
    $('hn-restart').addEventListener('click', restart);
    $('hn-hint').addEventListener('click', showHint);
    $('hn-run').addEventListener('click', runCode);
    $('hn-stop').addEventListener('click', function () {
        stopPlayback();
        if (editor) editor.show(0);
    });
    $('hn-step').addEventListener('click', stepCode);
    $('hn-reset').addEventListener('click', resetCode);
    $('hn-mode-hand').addEventListener('click', function () { setMode('hand'); });
    $('hn-mode-code').addEventListener('click', function () { setMode('code'); });
    var savedMode = null;
    try { savedMode = window.localStorage.getItem('hanoi:mode'); } catch (e) { /* private mode */ }
    if (savedMode === 'code' || (page.saved && savedMode !== 'hand')) setMode('code');
    flush();
})();
