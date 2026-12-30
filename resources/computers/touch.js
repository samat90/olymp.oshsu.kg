/* Fingers on a phone or a tablet → the mouse of the pupil's computer (resources/computers/view.js).
 *
 * «Тачпад» (touchpad): one finger moves the cursor like on a laptop's touchpad, a tap clicks where the cursor is,
 * two taps double-click, a tap and then a drag holds the left button, a tap with two fingers is the right button,
 * two fingers moved together scroll, two fingers spread or pinched zoom the picture.
 * «Касание» (touch): a tap clicks where the finger is, a long press is the right button, a drag holds the left
 * button; two fingers scroll and zoom the same way.
 *
 * Pure logic: the page gives it touches in its own pixels and gets back input events for the computer (`emit`),
 * the cursor (`cursor`), the zoom (`zoom`) and, while only watching, the panning of a zoomed picture (`pan`).
 *
 *   var t = OlympPcTouch.create({mode, emit, cursor, zoom, pan, toRemote, scale, size, active, schedule, cancel});
 *   t.start(touches, ms); t.move(touches, ms); t.end(touches, ms);   touches: [{id, x, y}] still on the screen
 */
(function (root) {
    'use strict';

    var TAP_MOVE = 10;          // px a finger may move and still tap
    var TAP_TIME = 300;         // ms a tap may last
    var CLICK_WAIT = 250;       // ms after a tap before it clicks, waiting for a double tap or a drag
    var DOUBLE_DIST = 40;       // px between the two taps of a double tap
    var LONG_PRESS = 550;
    var SCROLL_STEP = 24;       // px of two fingers per wheel notch
    var PINCH_START = 0.12;     // how much the fingers must spread before it is a zoom

    function dist(a, b) {
        return Math.sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
    }

    function centre(list) {
        var x = 0, y = 0;
        list.forEach(function (t) { x += t.x; y += t.y; });
        return {x: x / list.length, y: y / list.length};
    }

    /* Faster moves go farther, like a laptop's touchpad. */
    function accel(d, ms) {
        var speed = Math.abs(d) / Math.max(1, ms);     // px per ms
        return d * (1 + Math.min(2, speed * 1.5));
    }

    function create(o) {
        var mode = o.mode || 'touchpad';
        var cur = {x: 0, y: 0};
        var g = null;                  // the gesture now: {kind, ...}
        var pendingTap = null;         // a tap waiting CLICK_WAIT: {timer, x, y, time}
        var held = false;              // the left button is down

        function active() { return o.active ? o.active() : true; }
        function emit(ev) { if (active()) o.emit(ev); }
        function moveCursor(x, y) {
            var size = o.size();
            cur.x = Math.max(0, Math.min(size.w - 1, Math.round(x)));
            cur.y = Math.max(0, Math.min(size.h - 1, Math.round(y)));
            if (o.cursor) o.cursor(cur.x, cur.y);
            emit({t: 'move', x: cur.x, y: cur.y});
        }
        function click(button) {
            emit({t: 'down', b: button});
            emit({t: 'up', b: button});
        }
        function clearPending() {
            if (pendingTap) { o.cancel(pendingTap.timer); pendingTap = null; }
        }
        function flushPending() {
            if (pendingTap) { clearPending(); click(0); }
        }

        function start(touches, now) {
            if (touches.length === 1 && (!g || g.kind === 'done')) {
                var t0 = touches[0];
                g = {kind: 'one', id: t0.id, x0: t0.x, y0: t0.y, x: t0.x, y: t0.y, t0: now, t: now, moved: false};
                if (mode === 'touchpad') {
                    g.afterTap = pendingTap && dist(pendingTap, t0) < DOUBLE_DIST * 2;
                    if (g.afterTap) o.cancel(pendingTap.timer);   // wait: a second tap or a drag
                } else {
                    g.lp = o.schedule(function () {
                        if (!g || g.kind !== 'one' || g.moved) return;
                        var p = o.toRemote(g.x, g.y);
                        moveCursor(p.x, p.y);
                        click(2);
                        g.kind = 'done';
                    }, LONG_PRESS);
                }
            } else if (touches.length >= 2) {
                if (g && g.lp) o.cancel(g.lp);
                if (held) { emit({t: 'up', b: 0}); held = false; }
                var a = touches[0], b = touches[1];
                g = {kind: 'two', c0: centre([a, b]), c: centre([a, b]), d0: dist(a, b), t0: now, mode: '', scrolled: 0,
                     scale0: 1};
            }
        }

        function move(touches, now) {
            if (!g) return;
            if (g.kind === 'one' && touches.length === 1) {
                var t = touches[0];
                var dx = t.x - g.x, dy = t.y - g.y, ms = now - g.t;
                g.x = t.x; g.y = t.y; g.t = now;
                if (!g.moved && dist({x: g.x0, y: g.y0}, t) > TAP_MOVE) {
                    g.moved = true;
                    if (g.lp) o.cancel(g.lp);
                    if (!active()) {
                        g.kind = 'pan';
                    } else if (mode === 'touchpad') {
                        if (g.afterTap) {
                            pendingTap = null;
                            emit({t: 'down', b: 0});
                            held = true;
                        }
                    } else {
                        var p0 = o.toRemote(g.x0, g.y0);
                        moveCursor(p0.x, p0.y);
                        emit({t: 'down', b: 0});
                        held = true;
                    }
                    dx = t.x - g.x0; dy = t.y - g.y0;
                    if (g.kind === 'pan') { if (o.pan) o.pan(dx, dy); return; }
                }
                if (!g.moved) return;
                if (mode === 'touchpad') {
                    var s = o.scale();
                    moveCursor(cur.x + accel(dx, ms) * s, cur.y + accel(dy, ms) * s);
                } else {
                    var p = o.toRemote(t.x, t.y);
                    moveCursor(p.x, p.y);
                }
            } else if (g.kind === 'pan' && touches.length === 1) {
                var u = touches[0];
                if (o.pan) o.pan(u.x - g.x, u.y - g.y);
                g.x = u.x; g.y = u.y;
            } else if (g.kind === 'two' && touches.length >= 2) {
                var c = centre([touches[0], touches[1]]);
                var d = dist(touches[0], touches[1]);
                var ratio = g.d0 ? d / g.d0 : 1;
                if (!g.mode) {
                    if (Math.abs(ratio - 1) > PINCH_START) g.mode = 'zoom';
                    else if (dist(c, g.c0) > TAP_MOVE) g.mode = 'scroll';
                }
                if (g.mode === 'zoom') {
                    if (o.zoom) o.zoom(ratio / g.scale0, c.x, c.y);
                    g.scale0 = ratio;
                } else if (g.mode === 'scroll') {
                    if (!active()) {
                        if (o.pan) o.pan(c.x - g.c.x, c.y - g.c.y);
                    } else {
                        // The fingers go up, the page goes down: like scrolling on the phone itself.
                        var total = c.y - g.c0.y;
                        var notches = Math.trunc(total / SCROLL_STEP) - g.scrolled;
                        for (var i = 0; i < Math.abs(notches); i++) emit({t: 'wheel', d: notches > 0 ? 120 : -120});
                        g.scrolled += notches;
                    }
                }
                g.c = c;
            }
        }

        function end(touches, now) {
            if (!g) return;
            if (g.kind === 'one' && !touches.length) {
                if (g.lp) o.cancel(g.lp);
                var tap = !g.moved && now - g.t0 < TAP_TIME;
                if (held) {
                    emit({t: 'up', b: 0});
                    held = false;
                } else if (tap && active()) {
                    if (mode === 'touchpad') {
                        if (g.afterTap) {
                            // The second tap: two clicks make the double click.
                            pendingTap = null;
                            click(0);
                            click(0);
                        } else {
                            var at = {x: g.x0, y: g.y0, time: now};
                            at.timer = o.schedule(function () { pendingTap = null; click(0); }, CLICK_WAIT);
                            pendingTap = at;
                        }
                    } else {
                        var p = o.toRemote(g.x0, g.y0);
                        moveCursor(p.x, p.y);
                        click(0);
                    }
                } else if (g.afterTap && pendingTap) {
                    // The second touch was not a tap: the first one still clicks.
                    flushPending();
                }
                g = null;
            } else if (g.kind === 'two') {
                if (touches.length === 0) {
                    if (!g.mode && now - g.t0 < TAP_TIME) click(2);
                    g = null;
                } else {
                    g = {kind: 'done'};
                }
            } else if (!touches.length) {
                g = null;
            }
        }

        return {
            start: start, move: move, end: end,
            setMode: function (m) { clearPending(); mode = m; g = null; },
            mode: function () { return mode; },
            setCursor: function (x, y) { cur.x = x; cur.y = y; },
            cursor: function () { return {x: cur.x, y: cur.y}; },
        };
    }

    root.OlympPcTouch = {create: create, accel: accel};
})(typeof window !== 'undefined' ? window : this);
