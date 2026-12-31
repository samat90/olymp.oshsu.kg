/* Fireworks over every page for a few minutes from midnight of January 1 (judge/utils/fireworks.py).
 * Time comes from the server: the page carries its clock, and a minute before midnight the Date header of a small
 * request corrects it. One canvas that never takes clicks; nothing when the reader asks for less motion.
 *
 *     node scripts/dev/test_fireworks.js
 */
(function (root, factory) {
    'use strict';
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.OlympFireworks = api;
        var script = root.document && root.document.currentScript;
        if (script) api.start(root.document, root, api.readScript(script, Date.now()));
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    var GRAVITY = 70;          // px per second squared
    var SYNC_BEFORE = 60000;   // ms before midnight
    var NEAR = 120000;         // closer than this the clock is looked at every second
    var LAST_LAUNCH = 4000;    // ms before the end no more rockets go up

    function readScript(script, clientNow) {
        var at = Number(script.getAttribute('data-at'));
        var now = Number(script.getAttribute('data-now'));
        var length = Number(script.getAttribute('data-length')) * 1000;
        if (!isFinite(at) || !isFinite(now) || !(length > 0)) return null;
        return {at: at, offset: now - clientNow, length: length};
    }

    // 'wait' before midnight, 'show' during the fireworks, 'done' after.
    function phase(serverNow, at, length) {
        if (serverNow < at) return 'wait';
        return serverNow < at + length ? 'show' : 'done';
    }

    // Server clock from the Date header: whole seconds, so the middle of that second, against the middle of the trip.
    function offsetFromDate(header, sent, received) {
        var server = Date.parse(header || '');
        if (!isFinite(server)) return null;
        return server + 500 - (sent + received) / 2;
    }

    // Most sparks at once: about 250 on a phone, 700 on a big screen.
    function budget(w, h) {
        return Math.max(160, Math.min(700, Math.round(w * h / 1500)));
    }

    function rocket(w, h, rnd) {
        var x = w * (0.12 + rnd() * 0.76);
        var top = h * (0.1 + rnd() * 0.32);
        var rise = h + 10 - top;
        return {
            x: x, y: h + 10,
            vx: (rnd() - 0.5) * 40,
            vy: -Math.sqrt(2 * GRAVITY * 2.2 * rise),
            top: top,
            hue: Math.floor(rnd() * 360)
        };
    }

    // A rocket rises, slowing down; true when it reached its height and bursts.
    function stepRocket(r, dt) {
        r.vy += GRAVITY * 2.2 * dt;
        r.x += r.vx * dt;
        r.y += r.vy * dt;
        return r.y <= r.top || r.vy >= 0;
    }

    function burst(x, y, hue, count, rnd) {
        var ring = rnd() < 0.3;
        var two = rnd() < 0.35;
        var speed = 110 + rnd() * 90;
        var sparks = [];
        for (var i = 0; i < count; i++) {
            var angle = ring ? (i / count) * Math.PI * 2 : rnd() * Math.PI * 2;
            var v = ring ? speed * (0.96 + rnd() * 0.08) : speed * Math.sqrt(rnd());
            var life = 1.1 + rnd() * 0.9;
            sparks.push({
                x: x, y: y,
                vx: Math.cos(angle) * v,
                vy: Math.sin(angle) * v,
                life: life, max: life,
                hue: (two && i % 2 ? hue + 40 : hue + (rnd() - 0.5) * 24 + 360) % 360,
                size: 1.4 + rnd() * 1.4,
                glitter: rnd() < 0.25
            });
        }
        return sparks;
    }

    // Move a spark by dt seconds; false when it went out.
    function stepSpark(s, dt) {
        var drag = Math.pow(0.35, dt);
        s.vx *= drag;
        s.vy = s.vy * drag + GRAVITY * dt;
        s.x += s.vx * dt;
        s.y += s.vy * dt;
        s.life -= dt;
        return s.life > 0;
    }

    function sparkCount(small, rnd) {
        return small ? 45 + Math.floor(rnd() * 25) : 80 + Math.floor(rnd() * 60);
    }

    function darkTheme(doc, win) {
        var t = doc.documentElement.getAttribute('data-theme');
        if (t === 'dark') return true;
        if (t === 'light') return false;
        return !!(win.matchMedia && win.matchMedia('(prefers-color-scheme: dark)').matches);
    }

    function show(doc, win, clock, at, length, rnd) {
        var canvas = doc.createElement('canvas');
        var ctx = canvas.getContext && canvas.getContext('2d');
        if (!ctx) return null;
        canvas.id = 'fireworks';
        canvas.setAttribute('aria-hidden', 'true');
        canvas.style.cssText = 'position:fixed;left:0;top:0;width:100%;height:100%;pointer-events:none;z-index:460';
        doc.body.appendChild(canvas);

        var w = 0, h = 0, small = false, limit = 0, light = 55;
        var rockets = [], sparks = [], raf = 0, last = 0, nextLaunch = 0, ended = false, resizeTimer = 0;

        function size() {
            w = win.innerWidth; h = win.innerHeight;
            small = w < 700;
            var ratio = Math.min(win.devicePixelRatio || 1, small ? 1 : 1.5);
            canvas.width = Math.round(w * ratio);
            canvas.height = Math.round(h * ratio);
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            limit = budget(w, h);
            light = darkTheme(doc, win) ? 62 : 50;
        }

        function launch(elapsed) {
            if (elapsed > length - LAST_LAUNCH || sparks.length > limit * 0.7) return;
            var volley = elapsed < 2500 ? 4 : (rnd() < 0.18 ? 3 : 1);
            for (var i = 0; i < volley; i++) rockets.push(rocket(w, h, rnd));
            nextLaunch = elapsed + (small ? 700 : 450) + rnd() * 800;
        }

        function finish() {
            ended = true;
            if (raf) win.cancelAnimationFrame(raf);
            raf = 0;
            win.removeEventListener('resize', onResize);
            doc.removeEventListener('visibilitychange', onVisibility);
            if (canvas.parentNode) canvas.parentNode.removeChild(canvas);
        }

        function frame(now) {
            raf = win.requestAnimationFrame(frame);
            var dt = last ? (now - last) / 1000 : 0;
            if (small && dt > 0 && dt < 1 / 31) return;  // about 30 frames a second on phones
            last = now;
            if (dt > 0.1) dt = 0.1;
            var elapsed = clock() - at;
            if (elapsed >= length + 2500 || (elapsed >= length && !rockets.length && !sparks.length)) {
                finish();
                return;
            }
            if (elapsed >= nextLaunch) launch(elapsed);

            // Old light fades away, leaving short trails.
            ctx.globalCompositeOperation = 'destination-out';
            ctx.fillStyle = 'rgba(0, 0, 0, ' + (1 - Math.pow(0.82, dt * 60)).toFixed(3) + ')';
            ctx.fillRect(0, 0, w, h);
            ctx.globalCompositeOperation = 'source-over';

            var i, keep = [];
            for (i = 0; i < rockets.length; i++) {
                var r = rockets[i];
                if (stepRocket(r, dt)) {
                    var count = Math.min(sparkCount(small, rnd), Math.max(0, limit - sparks.length));
                    var born = burst(r.x, r.y, r.hue, count, rnd);
                    for (var b = 0; b < born.length; b++) sparks.push(born[b]);
                } else {
                    ctx.fillStyle = 'hsl(' + r.hue + ', 90%, ' + (light + 15) + '%)';
                    ctx.fillRect(r.x - 1.2, r.y - 1.2, 2.4, 2.4);
                    keep.push(r);
                }
            }
            rockets = keep;

            keep = [];
            for (i = 0; i < sparks.length; i++) {
                var s = sparks[i];
                if (!stepSpark(s, dt)) continue;
                var alpha = Math.min(1, s.life / s.max * 1.6);
                if (s.glitter && s.life < s.max * 0.5 && rnd() < 0.4) alpha *= 0.2;
                ctx.fillStyle = 'hsla(' + Math.round(s.hue) + ', 100%, ' + light + '%, ' + alpha.toFixed(2) + ')';
                ctx.fillRect(s.x - s.size / 2, s.y - s.size / 2, s.size, s.size);
                keep.push(s);
            }
            sparks = keep;
        }

        function run() {
            if (!raf && !ended && !doc.hidden) { last = 0; raf = win.requestAnimationFrame(frame); }
        }

        function onResize() {
            win.clearTimeout(resizeTimer);
            resizeTimer = win.setTimeout(size, 150);
        }

        function onVisibility() {
            if (doc.hidden) {
                if (raf) win.cancelAnimationFrame(raf);
                raf = 0;
            } else if (clock() - at >= length) {
                finish();
            } else {
                run();
            }
        }

        size();
        nextLaunch = Math.max(0, clock() - at);
        win.addEventListener('resize', onResize);
        doc.addEventListener('visibilitychange', onVisibility);
        run();
        return {
            canvas: canvas,
            frame: frame,
            finish: finish,
            state: function () { return {rockets: rockets.length, sparks: sparks.length, ended: ended, limit: limit}; }
        };
    }

    function start(doc, win, plan, options) {
        if (!plan || !doc || !doc.documentElement) return null;
        options = options || {};
        var rnd = options.random || Math.random;
        var now = options.now || function () { return Date.now(); };
        var offset = plan.offset, at = plan.at, length = plan.length;
        var timer = 0, synced = false, playing = null;

        function clock() { return now() + offset; }

        var reduce = win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)');
        if (reduce && reduce.matches) return null;
        if (phase(clock(), at, length) === 'done') return null;

        function sync() {
            synced = true;
            if (!win.fetch) return;
            var sent = now();
            win.fetch('/robots.txt', {method: 'HEAD', cache: 'no-store', credentials: 'same-origin'}).then(function (r) {
                var fresh = offsetFromDate(r.headers.get('Date'), sent, now());
                if (fresh !== null && now() - sent < 3000) offset = fresh;
            }).catch(function () {});
        }

        function check() {
            win.clearTimeout(timer);
            timer = 0;
            var left = at - clock();
            if (!synced && left <= SYNC_BEFORE && left > 0) sync();
            var p = phase(clock(), at, length);
            if (p === 'done') { stop(); return; }
            if (p === 'show') {
                if (!playing && doc.body) playing = show(doc, win, clock, at, length, rnd);
                if (playing) stop();
                return;
            }
            timer = win.setTimeout(check, left > NEAR ? Math.min(left - NEAR, 2147483000) : 1000);
        }

        function stop() {
            win.clearTimeout(timer);
            timer = 0;
            doc.removeEventListener('visibilitychange', onVisibility);
        }

        function onVisibility() {
            if (!doc.hidden) check();
        }

        doc.addEventListener('visibilitychange', onVisibility);
        check();
        return {
            check: check,
            clock: clock,
            playing: function () { return playing; }
        };
    }

    return {
        readScript: readScript, phase: phase, offsetFromDate: offsetFromDate, budget: budget, rocket: rocket,
        stepRocket: stepRocket, burst: burst, stepSpark: stepSpark, start: start, show: show
    };
}));
