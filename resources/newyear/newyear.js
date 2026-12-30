/* New Year decorations (judge/utils/new_year.py decides the dates and the quiet pages).
 * Light snow on one canvas that never takes clicks; the menu button turns it off, remembered in the browser.
 *
 *     node scripts/dev/test_new_year.js
 */
(function (root, factory) {
    'use strict';
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.OlympNewYear = api;
        api.start(root.document, root);
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    var KEY = 'oshsu-ny';

    // Few flakes: about 10 on a phone, at most 45 on a big screen.
    function flakeCount(w, h) {
        return Math.max(8, Math.min(45, Math.round(w * h / 26000)));
    }

    function makeFlake(w, h, rnd, anywhere) {
        var r = 1 + rnd() * 2.2;
        return {
            x: rnd() * w,
            y: anywhere ? rnd() * h : -10 - rnd() * 40,
            r: r,
            speed: 18 + r * 12 + rnd() * 10,  // px per second
            sway: 8 + rnd() * 14,
            phase: rnd() * Math.PI * 2,
            alpha: 0.35 + rnd() * 0.45
        };
    }

    // Move one flake by dt seconds; a flake that left the screen starts again at the top.
    function step(f, dt, w, h, rnd) {
        f.phase += dt * 0.9;
        f.y += f.speed * dt;
        f.x += Math.sin(f.phase) * f.sway * dt;
        if (f.y > h + 10 || f.x < -20 || f.x > w + 20) {
            var n = makeFlake(w, h, rnd, false);
            for (var k in n) f[k] = n[k];
        }
        return f;
    }

    function readOff(win) {
        try { return win.localStorage.getItem(KEY) === 'off'; } catch (e) { return false; }
    }

    function saveOff(win, off) {
        try {
            if (off) win.localStorage.setItem(KEY, 'off');
            else win.localStorage.removeItem(KEY);
        } catch (e) {}
    }

    function snow(doc, win) {
        var canvas = null, ctx = null, flakes = [], raf = 0, last = 0, w = 0, h = 0, ratio = 1, color = '';
        var colorAt = 0, small = false, resizeTimer = 0;

        function size() {
            w = win.innerWidth; h = win.innerHeight;
            small = w < 700;
            ratio = Math.min(win.devicePixelRatio || 1, 1.5);
            canvas.width = Math.round(w * ratio);
            canvas.height = Math.round(h * ratio);
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            var want = flakeCount(w, h);
            while (flakes.length < want) flakes.push(makeFlake(w, h, Math.random, true));
            flakes.length = want;
        }

        function draw(now) {
            raf = win.requestAnimationFrame(draw);
            var dt = last ? (now - last) / 1000 : 0;
            if (small && dt > 0 && dt < 1 / 31) return;  // about 30 frames a second on phones
            last = now;
            if (dt > 0.1) dt = 0.1;
            if (now - colorAt > 1000) {
                colorAt = now;
                color = win.getComputedStyle(doc.documentElement).getPropertyValue('--ny-snow').trim() || '150, 185, 220';
            }
            ctx.clearRect(0, 0, w, h);
            for (var i = 0; i < flakes.length; i++) {
                var f = step(flakes[i], dt, w, h, Math.random);
                ctx.globalAlpha = f.alpha;
                if (f.r > 2.4) {
                    ctx.strokeStyle = 'rgb(' + color + ')';
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    for (var a = 0; a < 3; a++) {
                        var dx = Math.cos(a * Math.PI / 3 + f.phase * 0.2) * f.r * 1.6;
                        var dy = Math.sin(a * Math.PI / 3 + f.phase * 0.2) * f.r * 1.6;
                        ctx.moveTo(f.x - dx, f.y - dy);
                        ctx.lineTo(f.x + dx, f.y + dy);
                    }
                    ctx.stroke();
                } else {
                    ctx.fillStyle = 'rgb(' + color + ')';
                    ctx.beginPath();
                    ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
                    ctx.fill();
                }
            }
            ctx.globalAlpha = 1;
        }

        function run() {
            if (!raf && !doc.hidden) { last = 0; raf = win.requestAnimationFrame(draw); }
        }

        function halt() {
            if (raf) { win.cancelAnimationFrame(raf); raf = 0; }
        }

        function onResize() {
            win.clearTimeout(resizeTimer);
            resizeTimer = win.setTimeout(size, 150);
        }

        function onVisibility() {
            if (doc.hidden) halt(); else run();
        }

        return {
            on: function () {
                if (!canvas) {
                    canvas = doc.createElement('canvas');
                    canvas.id = 'ny-snow';
                    canvas.setAttribute('aria-hidden', 'true');
                    ctx = canvas.getContext('2d');
                    if (!ctx) { canvas = null; return; }
                    doc.body.appendChild(canvas);
                    size();
                    win.addEventListener('resize', onResize);
                    doc.addEventListener('visibilitychange', onVisibility);
                }
                canvas.hidden = false;
                run();
            },
            off: function () {
                halt();
                if (canvas) { canvas.hidden = true; ctx.clearRect(0, 0, w, h); }
            }
        };
    }

    function start(doc, win) {
        var html = doc && doc.documentElement;
        if (!html || !html.classList.contains('ny')) return;

        var reduce = win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)');
        var quiet = html.classList.contains('ny-quiet');
        var flakes = (quiet || !doc.body) ? null : snow(doc, win);

        function apply() {
            var off = readOff(win);
            html.classList.toggle('ny-off', off);
            var btn = doc.getElementById('ny-toggle');
            if (btn) btn.setAttribute('aria-pressed', String(!off));
            if (!flakes) return;
            if (off || (reduce && reduce.matches)) flakes.off(); else flakes.on();
        }

        var btn = doc.getElementById('ny-toggle');
        if (btn) {
            btn.addEventListener('click', function () {
                saveOff(win, !readOff(win));
                apply();
            });
        }
        if (reduce && reduce.addEventListener) reduce.addEventListener('change', apply);
        win.addEventListener('storage', function (e) { if (e.key === KEY) apply(); });
        apply();
    }

    return {flakeCount: flakeCount, makeFlake: makeFlake, step: step, start: start, KEY: KEY};
}));
