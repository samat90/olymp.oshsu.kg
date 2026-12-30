/* One computer: its screen drawn from tiles (klass/PROTOCOL.md) and, with «Управлять» on, the mouse and the keyboard
 * sent to it. View only by default, so a stray click does not touch the pupil's work.
 *
 * The screen goes straight over the school's network when it can: the page offers a WebRTC data channel, the site
 * passes the offer to the computer and its answer back, and nothing else goes through the site. When that does not
 * open in a few seconds, the screen comes through the site (frame requests) until a direct one opens.
 * On a phone or a tablet the fingers work as a touchpad or as touches (resources/computers/touch.js). */
(function () {
    'use strict';
    var cfg = window.OLYMP_PC_VIEW;
    if (!cfg) return;
    var t = cfg.t;
    var $ = function (id) { return document.getElementById(id); };
    var canvas = $('pcv-canvas'), ctx = canvas.getContext('2d');
    var screen = $('pcv-screen'), wait = $('pcv-wait'), link = $('pcv-link');
    var control = $('pcv-control'), lockButton = $('pcv-lock');
    var width = 0, height = 0, locked = cfg.locked, stopped = false;
    var queue = [], lastMove = null;
    var path = '';               // 'direct' | 'site' | ''

    function readTiles(buffer, offset) {
        var view = new DataView(buffer), tiles = [];
        offset = offset || 0;
        while (offset + 12 <= buffer.byteLength) {
            var x = view.getUint16(offset, true), y = view.getUint16(offset + 2, true);
            var w = view.getUint16(offset + 4, true), h = view.getUint16(offset + 6, true);
            var length = view.getUint32(offset + 8, true);
            offset += 12;
            if (offset + length > buffer.byteLength) break;
            tiles.push({x: x, y: y, w: w, h: h, data: buffer.slice(offset, offset + length)});
            offset += length;
        }
        return tiles;
    }
    window.OLYMP_PC_READ_TILES = readTiles;   // for the tests

    function resize(w, h) {
        if (!w || (w === width && h === height)) return false;
        width = canvas.width = w;
        height = canvas.height = h;
        layout();
        return true;
    }

    function draw(tile) {
        var blob = new Blob([tile.data], {type: 'image/jpeg'});
        if (window.createImageBitmap) {
            return createImageBitmap(blob).then(function (image) { ctx.drawImage(image, tile.x, tile.y, tile.w, tile.h); });
        }
        return new Promise(function (resolve) {
            var img = new Image(), url = URL.createObjectURL(blob);
            img.onload = function () { ctx.drawImage(img, tile.x, tile.y, tile.w, tile.h); URL.revokeObjectURL(url); resolve(); };
            img.onerror = resolve;
            img.src = url;
        });
    }

    function showPath(kind, online) {
        path = kind;
        link.textContent = online === false ? t.offline : kind === 'direct' ? t.direct : t.site;
    }

    // ---- through the site: frame requests, input posted ----

    var relayOn = false, relayTimer = null;

    function frame() {
        if (stopped || !relayOn) return;
        fetch(cfg.frame + '?since=' + relaySeq + '&owner=' + encodeURIComponent(cfg.owner),
              {credentials: 'same-origin', cache: 'no-store'})
            .then(function (r) {
                if (!relayOn) return null;
                showPath('site', r.headers.get('X-Online') === '1');
                var size = (r.headers.get('X-Screen') || '0x0').split('x').map(Number);
                resize(size[0], size[1]);
                var next = Number(r.headers.get('X-Seq') || 0);
                if (next < relaySeq) relaySeq = 0; else relaySeq = next;
                if (r.status === 204) return null;
                return r.arrayBuffer();
            })
            .then(function (buffer) {
                if (!buffer || !relayOn) return;
                wait.hidden = true;
                return Promise.all(readTiles(buffer).map(draw));
            })
            .catch(function () {})
            .then(function () { if (relayOn) relayTimer = setTimeout(frame, 150); });
    }
    var relaySeq = 0;

    function startRelay() {
        if (relayOn || stopped || direct.open) return;
        relayOn = true;
        relaySeq = 0;
        frame();
    }

    function stopRelay() {
        if (!relayOn) return;
        relayOn = false;
        clearTimeout(relayTimer);
        if (cfg.stop) post(cfg.stop, {}).catch(function () {});
    }

    // ---- straight over the school's network ----

    var direct = {pc: null, dc: null, open: false, tries: 0, ping: null, alive: null};

    function waitGathering(pc) {
        return new Promise(function (resolve) {
            if (pc.iceGatheringState === 'complete') return resolve();
            var done = function () { if (pc.iceGatheringState === 'complete') resolve(); };
            pc.addEventListener('icegatheringstatechange', done);
            setTimeout(resolve, 1500);
        });
    }

    function askAnswer(id, until) {
        return fetch(cfg.rtc + '?id=' + encodeURIComponent(id),
                     {credentials: 'same-origin', cache: 'no-store'})
            .then(function (r) {
                if (r.status === 204) {
                    if (Date.now() > until || stopped) throw new Error('timeout');
                    return new Promise(function (resolve) { setTimeout(resolve, 300); })
                        .then(function () { return askAnswer(id, until); });
                }
                if (!r.ok) throw new Error('gone');
                return r.json().then(function (j) {
                    if (!j.sdp) throw new Error(j.error || 'no answer');
                    return j.sdp;
                });
            });
    }

    function onDirectMessage(e) {
        if (typeof e.data === 'string') {
            var msg;
            try { msg = JSON.parse(e.data); } catch (err) { return; }
            if (msg.t === 'hello' && resize(msg.w, msg.h)) sendDirect({t: 'key'});
            return;
        }
        var buffer = e.data;
        if (!buffer || !buffer.byteLength) return;
        var view = new DataView(buffer);
        if (view.getUint8(0) !== 1 || buffer.byteLength < 5) return;
        if (resize(view.getUint16(1, true), view.getUint16(3, true))) {
            sendDirect({t: 'key'});      // a new size: the whole screen again
            return;
        }
        wait.hidden = true;
        readTiles(buffer, 5).forEach(draw);
    }

    function sendDirect(msg) {
        if (!direct.open) return false;
        try {
            direct.dc.send(JSON.stringify(msg));
            return true;
        } catch (e) {
            return false;
        }
    }

    function directClosed() {
        var was = direct.open;
        direct.open = false;
        clearInterval(direct.ping);
        clearInterval(direct.alive);
        try { if (direct.pc) direct.pc.close(); } catch (e) {}
        direct.pc = direct.dc = null;
        if (stopped) return;
        startRelay();
        // One more try later: the computer may have been asleep, restarting or slow to ask the site.
        if (direct.tries < 3) setTimeout(tryDirect, was ? 10000 : 20000);
    }

    function tryDirect() {
        if (stopped || direct.pc || !cfg.rtc || !window.RTCPeerConnection) return;
        direct.tries += 1;
        var pc, dc;
        try {
            pc = new window.RTCPeerConnection({iceServers: []});
            dc = pc.createDataChannel('pc');
        } catch (e) {
            startRelay();
            return;
        }
        dc.binaryType = 'arraybuffer';
        direct.pc = pc;
        direct.dc = dc;
        dc.onmessage = onDirectMessage;
        dc.onopen = function () {
            direct.open = true;
            stopRelay();
            showPath('direct');
            sendDirect({t: 'live', on: true, fps: 15});
            sendDirect({t: 'key'});
            direct.ping = setInterval(function () { sendDirect({t: 'ping'}); }, 10000);
            var alive = function () { post(cfg.rtc, {alive: true}).catch(function () {}); };
            alive();
            direct.alive = setInterval(alive, 15000);
        };
        dc.onclose = directClosed;
        pc.onconnectionstatechange = function () {
            if (pc.connectionState === 'failed' || pc.connectionState === 'closed') directClosed();
        };
        var started = Date.now();
        // Through the site meanwhile, unless the direct link opens quickly.
        setTimeout(function () { if (!direct.open) startRelay(); }, 3000);
        pc.createOffer()
            .then(function (offer) { return pc.setLocalDescription(offer); })
            .then(function () { return waitGathering(pc); })
            .then(function () { return post(cfg.rtc, {sdp: pc.localDescription.sdp, kind: 'live'}); })
            .then(function (j) { return askAnswer(j.id, started + 15000); })
            .then(function (sdp) { return pc.setRemoteDescription({type: 'answer', sdp: sdp}); })
            .then(function () {
                setTimeout(function () { if (!direct.open && direct.pc === pc) directClosed(); }, 8000);
            })
            .catch(function () { if (direct.pc === pc) directClosed(); });
    }

    // ---- input ----

    function send() {
        if (lastMove) { queue.push(lastMove); lastMove = null; }
        if (!queue.length) return;
        var events = queue.splice(0, queue.length);
        if (direct.open && sendDirect({t: 'input', events: events})) return;
        fetch(cfg.input + '?owner=' + encodeURIComponent(cfg.owner), {
            method: 'POST', credentials: 'same-origin',
            headers: {'X-CSRFToken': cfg.csrf, 'Content-Type': 'application/json'},
            body: JSON.stringify({events: events})
        }).catch(function () {});
    }
    setInterval(function () { if (!direct.open) send(); }, 80);
    setInterval(function () { if (direct.open) send(); }, 25);

    function point(e) {
        var r = canvas.getBoundingClientRect();
        return {x: Math.round((e.clientX - r.left) * width / r.width), y: Math.round((e.clientY - r.top) * height / r.height)};
    }
    function on() { return control.checked && width > 0; }

    canvas.addEventListener('mousemove', function (e) {
        if (!on()) return;
        var p = point(e);
        lastMove = {t: 'move', x: p.x, y: p.y};
    });
    canvas.addEventListener('mousedown', function (e) {
        if (!on()) return;
        e.preventDefault();
        canvas.focus();
        var p = point(e);
        queue.push({t: 'move', x: p.x, y: p.y}, {t: 'down', b: e.button});
    });
    canvas.addEventListener('mouseup', function (e) {
        if (!on()) return;
        e.preventDefault();
        queue.push({t: 'up', b: e.button});
    });
    canvas.addEventListener('contextmenu', function (e) { if (on() || touchUsed) e.preventDefault(); });
    canvas.addEventListener('wheel', function (e) {
        if (!on()) return;
        e.preventDefault();
        queue.push({t: 'wheel', d: e.deltaY > 0 ? -120 : 120});
    }, {passive: false});
    function key(e, down) {
        if (!on() || document.activeElement !== canvas || !e.code) return;
        e.preventDefault();
        queue.push({t: 'key', k: e.code, d: down});
    }
    canvas.addEventListener('keydown', function (e) { key(e, true); });
    canvas.addEventListener('keyup', function (e) { key(e, false); });
    control.onchange = function () {
        if (control.checked && !touchUsed) canvas.focus();
        showControl();
    };

    $('pcv-cad').onclick = function () { queue.push({t: 'cad'}); send(); };

    function post(url, body) {
        return fetch(url, {
            method: 'POST', credentials: 'same-origin',
            headers: {'X-CSRFToken': cfg.csrf, 'Content-Type': 'application/json'},
            body: JSON.stringify(body)
        }).then(function (r) { if (!r.ok) throw r; return r.json(); });
    }
    function showLock() { lockButton.textContent = locked ? t.unlock : t.lock; }
    showLock();
    lockButton.onclick = function () {
        post(cfg.action, {action: locked ? 'unlock' : 'lock', ids: [cfg.id], owner: cfg.owner})
            .then(function () { locked = !locked; showLock(); }, function () { window.OlympUI.toast(t.error, 'error'); });
    };
    $('pcv-clip').onclick = function () {
        window.OlympUI.ask('', {placeholder: t.clipboard, multiline: true, yes: t.send, max: 2000}).then(function (value) {
            if (value && value.trim()) {
                post(cfg.action, {action: 'clipboard', ids: [cfg.id], owner: cfg.owner, text: value})
                    .then(function () { window.OlympUI.toast(t.sent); }, function () { window.OlympUI.toast(t.error, 'error'); });
            }
        });
    };
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && !on() && !document.querySelector('.ui-backdrop')) location.href = cfg.back;
    });

    // ---- the picture's size and zoom ----

    var zoom = 1, ox = 0, oy = 0, base = {w: 0, h: 0};

    function layout() {
        if (!width) return;
        var cw = screen.clientWidth || 1, ch = screen.clientHeight || 1;
        var s = Math.min(cw / width, ch / height);
        base = {w: width * s, h: height * s};
        canvas.style.width = base.w + 'px';
        canvas.style.height = base.h + 'px';
        place();
    }

    function place() {
        var cw = screen.clientWidth || 1, ch = screen.clientHeight || 1;
        var w = base.w * zoom, h = base.h * zoom;
        // The canvas is laid out in the middle (left, top); the zoomed picture covers the screen area and
        // never leaves a gap at an edge, and stays in the middle while it is smaller than the area.
        var left = (cw - base.w) / 2, top = (ch - base.h) / 2;
        ox = w <= cw ? (cw - w) / 2 - left : Math.max(cw - w - left, Math.min(-left, ox));
        oy = h <= ch ? (ch - h) / 2 - top : Math.max(ch - h - top, Math.min(-top, oy));
        canvas.style.transform = zoom === 1 ? '' : 'translate(' + ox + 'px,' + oy + 'px) scale(' + zoom + ')';
        drawCursor();
    }

    function zoomBy(factor, cx, cy) {
        var r = screen.getBoundingClientRect();
        var next = Math.max(1, Math.min(5, zoom * factor));
        if (next === zoom) return;
        // The point under the fingers stays under them.
        var left = (screen.clientWidth - base.w) / 2, top = (screen.clientHeight - base.h) / 2;
        var px = cx - r.left - left, py = cy - r.top - top;
        ox = px - (px - ox) * next / zoom;
        oy = py - (py - oy) * next / zoom;
        zoom = next;
        place();
    }

    function panBy(dx, dy) {
        ox += dx;
        oy += dy;
        place();
    }

    window.addEventListener('resize', layout);
    window.addEventListener('orientationchange', function () { setTimeout(layout, 200); });

    // ---- fingers ----

    var touchUsed = false;
    var cursorMark = $('pcv-cursor'), mode = 'touchpad';
    try { mode = localStorage.getItem('pc-touch-mode') || 'touchpad'; } catch (e) {}

    function drawCursor() {
        if (!cursorMark || !touchUsed || !width) return;
        var c = touch.cursor();
        var r = canvas.getBoundingClientRect(), s = screen.getBoundingClientRect();
        cursorMark.hidden = !on();
        cursorMark.style.left = (r.left - s.left + c.x * r.width / width) + 'px';
        cursorMark.style.top = (r.top - s.top + c.y * r.height / height) + 'px';
    }

    function follow(x, y) {
        if (zoom === 1) return;
        // Zoomed in: the picture follows the cursor when it nears the edge.
        var r = canvas.getBoundingClientRect(), s = screen.getBoundingClientRect();
        var sx = r.left + x * r.width / width, sy = r.top + y * r.height / height, m = 40;
        var dx = sx < s.left + m ? s.left + m - sx : sx > s.right - m ? s.right - m - sx : 0;
        var dy = sy < s.top + m ? s.top + m - sy : sy > s.bottom - m ? s.bottom - m - sy : 0;
        if (dx || dy) panBy(dx, dy);
    }

    var touch = window.OlympPcTouch.create({
        mode: mode,
        emit: function (ev) {
            if (ev.t === 'move') lastMove = ev;
            else { if (lastMove) { queue.push(lastMove); lastMove = null; } queue.push(ev); }
        },
        cursor: function (x, y) { follow(x, y); drawCursor(); },
        zoom: zoomBy,
        pan: panBy,
        toRemote: function (x, y) {
            var r = canvas.getBoundingClientRect();
            return {x: (x - r.left) * width / r.width, y: (y - r.top) * height / r.height};
        },
        scale: function () { return width / (canvas.getBoundingClientRect().width || 1); },
        size: function () { return {w: width || 1, h: height || 1}; },
        active: on,
        schedule: function (fn, ms) { return setTimeout(fn, ms); },
        cancel: function (id) { clearTimeout(id); },
    });

    function touches(e) {
        return Array.prototype.map.call(e.touches, function (x) { return {id: x.identifier, x: x.clientX, y: x.clientY}; });
    }
    function firstTouch() {
        if (touchUsed) return;
        touchUsed = true;
        document.body.classList.add('pcv-touch');
        touch.setCursor(Math.round(width / 2), Math.round(height / 2));
        layout();
    }
    screen.addEventListener('touchstart', function (e) {
        e.preventDefault();
        firstTouch();
        touch.start(touches(e), Date.now());
    }, {passive: false});
    screen.addEventListener('touchmove', function (e) {
        e.preventDefault();
        touch.move(touches(e), Date.now());
    }, {passive: false});
    var touchEnd = function (e) {
        e.preventDefault();
        touch.end(touches(e), Date.now());
    };
    screen.addEventListener('touchend', touchEnd, {passive: false});
    screen.addEventListener('touchcancel', touchEnd, {passive: false});
    // Safari zooms the page on a pinch whatever the viewport says.
    document.addEventListener('gesturestart', function (e) { e.preventDefault(); });

    // ---- the panel of a phone: keyboard, keys, modes ----

    var mods = {};
    var modButtons = {};

    function pressKey(code) {
        var held = Object.keys(mods).filter(function (k) { return mods[k]; });
        held.forEach(function (k) { queue.push({t: 'key', k: k, d: true}); });
        queue.push({t: 'key', k: code, d: true}, {t: 'key', k: code, d: false});
        held.reverse().forEach(function (k) { queue.push({t: 'key', k: k, d: false}); });
        clearMods();
    }
    function clearMods() {
        mods = {};
        Object.keys(modButtons).forEach(function (k) { modButtons[k].classList.remove('pcv-key-on'); });
    }
    function typeText(text) {
        var held = Object.keys(mods).some(function (k) { return mods[k]; });
        if (held && text.length === 1 && /[a-z0-9]/i.test(text)) {
            pressKey((/\d/.test(text) ? 'Digit' : 'Key') + text.toUpperCase());
        } else {
            queue.push({t: 'text', s: text});
            clearMods();
        }
    }

    var panel = $('pcv-panel');
    if (panel) {
        panel.addEventListener('click', function (e) {
            var b = e.target.closest && e.target.closest('button');
            if (!b || !panel.contains(b)) return;
            var code = b.getAttribute('data-key'), mod = b.getAttribute('data-mod');
            if (mod) {
                mods[mod] = !mods[mod];
                modButtons[mod] = b;
                b.classList.toggle('pcv-key-on', mods[mod]);
            } else if (code) {
                if (on()) pressKey(code);
            }
        });
    }

    var kbd = $('pcv-kbd'), kbdButton = $('pcv-kbd-open');
    var SENTINEL = ' ';
    if (kbd && kbdButton) {
        kbd.value = SENTINEL;
        kbdButton.onclick = function () {
            if (!control.checked) { control.checked = true; showControl(); }
            kbd.value = SENTINEL;
            kbd.focus();
        };
        // The phone's keyboard gives what was typed through the field: a shorter value is a Backspace.
        kbd.addEventListener('input', function () {
            var value = kbd.value;
            if (on()) {
                if (value.length < SENTINEL.length) pressKey('Backspace');
                else if (value.length > SENTINEL.length) typeText(value.slice(SENTINEL.length));
            }
            kbd.value = SENTINEL;
        });
        kbd.addEventListener('keydown', function (e) {
            if (!on()) return;
            if (e.key === 'Enter') { e.preventDefault(); pressKey('Enter'); }
            else if (e.key === 'Backspace' && kbd.value === SENTINEL) { e.preventDefault(); pressKey('Backspace'); }
        });
    }

    var modeButton = $('pcv-mode'), controlButton = $('pcv-control-touch');
    function showMode() {
        if (modeButton) modeButton.textContent = mode === 'touchpad' ? t.touchpad : t.touch;
    }
    function showControl() {
        if (controlButton) controlButton.textContent = control.checked ? t.controlling : t.watching;
        drawCursor();
    }
    if (modeButton) modeButton.onclick = function () {
        mode = mode === 'touchpad' ? 'touch' : 'touchpad';
        try { localStorage.setItem('pc-touch-mode', mode); } catch (e) {}
        touch.setMode(mode);
        showMode();
    };
    if (controlButton) controlButton.onclick = function () {
        control.checked = !control.checked;
        showControl();
    };
    showMode();
    showControl();

    // No page zoom on this screen: the fingers zoom the picture instead.
    var meta = $('viewport');
    if (meta && /Mobi|Android|iPad|iPhone/.test(navigator.userAgent || '')) {
        meta.setAttribute('content', 'width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover');
    }

    window.addEventListener('pagehide', function () {
        stopped = true;
        sendDirect({t: 'bye'});
        if (direct.pc) try { direct.pc.close(); } catch (e) {}
    });

    if (cfg.rtc && window.RTCPeerConnection) tryDirect();
    else startRelay();
})();
