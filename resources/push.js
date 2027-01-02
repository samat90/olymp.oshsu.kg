/* Push notifications and sounds (templates/base.html, for a signed-in person; server: judge.views.push).
 *
 * - The service worker (/sw.js) is registered on every page. A browser that allowed notifications is subscribed
 *   and the subscription is told to the server (again once a day, and when the person or the key changes).
 * - Asking: first the site's own window, then the browser's. «Не сейчас» waits a week. Not during an olympiad, on
 *   the solve page or in a dialog. iPhone gets push only in the site added to the home screen: in Safari it gets a
 *   hint how to add it, once in two weeks.
 * - A push that reaches an open window (sw.js) updates the counts, the list of dialogs and the open dialog at once;
 *   the sound comes with the pop-up or the message that then shows.
 * - Sounds (OlympSound): sent and received messages, notifications. Made by the browser itself, no files.
 * - Settings in the profile: push on this device, sounds (#push-toggle, #sound-toggle).
 */
(function (window, document) {
    'use strict';

    var cfg = window.OLYMP_PUSH || {};
    var T = cfg.t || {};
    var ASK_KEY = 'olymp-push-ask';
    var IOS_KEY = 'olymp-push-ios';
    var SYNC_KEY = 'olymp-push-sync';
    var WEEK = 7 * 24 * 3600 * 1000;
    var DAY = 24 * 3600 * 1000;

    function store(key, value) {
        try {
            if (value === undefined) return window.localStorage.getItem(key);
            if (value === null) window.localStorage.removeItem(key); else window.localStorage.setItem(key, value);
        } catch (e) { /* private mode */ }
        return null;
    }

    /* ---------- sounds ---------- */

    var ctx = null;
    var TUNES = {
        // [frequency Hz, start s, length s, volume]
        send: [[880, 0, 0.07, 0.05], [1320, 0.05, 0.08, 0.04]],
        receive: [[660, 0, 0.09, 0.06], [990, 0.09, 0.14, 0.05]],
        notice: [[784, 0, 0.12, 0.05], [1047, 0.11, 0.12, 0.045], [1319, 0.22, 0.2, 0.04]]
    };

    function audio() {
        if (ctx) return ctx;
        var Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return null;
        try { ctx = new Ctx(); } catch (e) { ctx = null; }
        return ctx;
    }

    // Phones let a page make sounds only after a touch: the first touch or key wakes the sound up.
    function unlock() {
        var c = audio();
        if (c && c.state === 'suspended' && c.resume) c.resume();
        document.removeEventListener('pointerdown', unlock, true);
        document.removeEventListener('keydown', unlock, true);
    }
    document.addEventListener('pointerdown', unlock, true);
    document.addEventListener('keydown', unlock, true);

    var lastPlay = {};
    function play(name) {
        if (!cfg.sounds || !TUNES[name]) return false;
        var now = Date.now();
        if (lastPlay[name] && now - lastPlay[name] < 700) return false;   // one sound for a burst
        var c = audio();
        if (!c || c.state !== 'running') return false;
        lastPlay[name] = now;
        var t0 = c.currentTime + 0.01;
        TUNES[name].forEach(function (n) {
            var osc = c.createOscillator();
            var gain = c.createGain();
            osc.type = 'sine';
            osc.frequency.value = n[0];
            gain.gain.setValueAtTime(0.0001, t0 + n[1]);
            gain.gain.exponentialRampToValueAtTime(n[3], t0 + n[1] + 0.012);
            gain.gain.exponentialRampToValueAtTime(0.0001, t0 + n[1] + n[2]);
            osc.connect(gain);
            gain.connect(c.destination);
            osc.start(t0 + n[1]);
            osc.stop(t0 + n[1] + n[2] + 0.02);
        });
        return true;
    }

    window.OlympSound = {play: play, enabled: function () { return !!cfg.sounds; },
                         set: function (on) { cfg.sounds = !!on; }};

    /* ---------- what the device can do ---------- */

    function ua() { return (window.navigator && window.navigator.userAgent) || ''; }
    function isIos() {
        return /iPad|iPhone|iPod/.test(ua()) || (/Macintosh/.test(ua()) && window.navigator.maxTouchPoints > 1);
    }
    function installed() {
        return !!(window.navigator.standalone ||
                  (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches));
    }
    function supported() {
        return !!(cfg.key && 'serviceWorker' in window.navigator && 'PushManager' in window && 'Notification' in window);
    }
    function permission() { return 'Notification' in window ? window.Notification.permission : 'denied'; }

    /* A page where a window would get in the way. */
    function busyPage() {
        var body = document.body;
        return !!(window.OLYMP_ANTICHEAT || window.OLYMP_DIALOG || window.OLYMP_TOUR ||
                  document.documentElement.classList.contains('ui-modal-open') ||
                  (body && /\b(oe-fullpage|gdb-page|pl-page|cz-page|qz-game-page|pc-view-page|pc-bare)\b/.test(body.className)));
    }

    /* ---------- subscription ---------- */

    function keyBytes(text) {
        var b64 = (text + '==='.slice((text.length + 3) % 4)).replace(/-/g, '+').replace(/_/g, '/');
        var raw = window.atob(b64);
        var out = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
        return out;
    }

    function b64u(buffer) {
        var bytes = new Uint8Array(buffer);
        var s = '';
        for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
        return window.btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    }

    function post(url, fields) {
        var body = new FormData();
        body.append('csrfmiddlewaretoken', cfg.csrf);
        Object.keys(fields).forEach(function (k) { body.append(k, fields[k]); });
        return window.fetch(url, {method: 'POST', credentials: 'same-origin', body: body})
            .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
    }

    function sameKey(sub) {
        var key = sub.options && sub.options.applicationServerKey;
        return !key || b64u(key) === cfg.key;
    }

    var registration = null;
    function ready() {
        if (registration) return Promise.resolve(registration);
        return window.navigator.serviceWorker.register('/sw.js', {scope: '/'}).then(function (reg) {
            registration = reg;
            return window.navigator.serviceWorker.ready;
        });
    }

    function tell(sub) {
        var json = sub.toJSON();
        return post(cfg.subscribe, {endpoint: json.endpoint, p256dh: json.keys.p256dh, auth: json.keys.auth})
            .then(function () { store(SYNC_KEY, cfg.user + '|' + cfg.key + '|' + Date.now()); });
    }

    function subscribe() {
        return ready().then(function (reg) {
            return reg.pushManager.getSubscription().then(function (sub) {
                if (sub && !sameKey(sub)) return sub.unsubscribe().then(function () { return null; });
                return sub;
            }).then(function (sub) {
                return sub || reg.pushManager.subscribe({userVisibleOnly: true,
                                                         applicationServerKey: keyBytes(cfg.key)});
            });
        }).then(function (sub) { return tell(sub).then(function () { return sub; }); });
    }

    function unsubscribe() {
        return ready().then(function (reg) { return reg.pushManager.getSubscription(); }).then(function (sub) {
            if (!sub) return null;
            var endpoint = sub.endpoint;
            return sub.unsubscribe().then(function () { return post(cfg.unsubscribe, {endpoint: endpoint}); });
        }).then(function () { store(SYNC_KEY, null); });
    }

    /* The server hears about the subscription once a day, for another person or key at once. */
    function needSync(now) {
        var saved = String(store(SYNC_KEY) || '').split('|');
        return saved[0] !== String(cfg.user) || saved[1] !== cfg.key || !(now - (+saved[2] || 0) < DAY);
    }

    function sync() {
        if (permission() !== 'granted') return Promise.resolve(null);
        return ready().then(function (reg) { return reg.pushManager.getSubscription(); }).then(function (sub) {
            if (!sub || !sameKey(sub)) return subscribe();
            if (needSync(Date.now())) return tell(sub);
            return null;
        }).catch(function () { /* the push service is unreachable: next time */ });
    }

    /* Asks with the site's window first: the browser's own question then comes from the person's tap. */
    function ask() {
        var UI = window.OlympUI;
        if (!UI) return;
        store(ASK_KEY, String(Date.now()));
        UI.confirm(T.ask, {yes: T.on, no: T.later, danger: false}).then(function (yes) {
            if (!yes) return;
            var asked = window.Notification.requestPermission(function () { /* old Safari */ });
            Promise.resolve(asked).then(function (answer) {
                if ((answer || permission()) === 'granted') return subscribe().then(toggles);
                return toggles();
            }).catch(function () { toggles(); });
        });
    }

    function iosHint() {
        var UI = window.OlympUI;
        if (!UI) return;
        store(IOS_KEY, String(Date.now()));
        UI.confirm(T.ios, {yes: T.ok, alone: true, danger: false});
    }

    /* When to offer: {ask: the site's window, ios: the hint, null: nothing}. */
    function offer(now) {
        if (busyPage()) return null;
        if (supported() && permission() === 'default') {
            return now - (+store(ASK_KEY) || 0) > WEEK ? 'ask' : null;
        }
        if (isIos() && !installed() && !('PushManager' in window)) {
            return now - (+store(IOS_KEY) || 0) > 2 * WEEK ? 'ios' : null;
        }
        return null;
    }

    window.OlympPush = {supported: supported, subscribe: subscribe, unsubscribe: unsubscribe, sync: sync,
                        offer: offer, needSync: needSync, keyBytes: keyBytes, b64u: b64u, play: play};

    /* ---------- a push reaching an open window ---------- */

    function onPush(data) {
        var dialog = window.OLYMP_DIALOG;
        var inDialog = dialog && data.kind === 'message' && data.url === '/messages/' + dialog.other + '/';
        if (window.OlympNotices && window.OlympNotices.poll) window.OlympNotices.poll();
        if (window.OlympPm && window.OlympPm.refreshList) window.OlympPm.refreshList();
        // The sound comes with what shows: the message in the open dialog, a pop-up in the corner.
        if (inDialog && window.OlympPmDialog && window.OlympPmDialog.poll) window.OlympPmDialog.poll();
        // In another dialog no pop-up shows: the sound alone says that somebody else wrote.
        else if (dialog && data.kind === 'message' && !data.silent) play('receive');
    }

    if ('serviceWorker' in window.navigator) {
        window.navigator.serviceWorker.addEventListener('message', function (e) {
            if (e.data && e.data.olympPush) onPush(e.data.olympPush);
        });
    }

    /* Notifications of what is on the screen go away: the open dialog, the notifications page. */
    function closeSeen() {
        var sw = window.navigator.serviceWorker;
        if (!sw || !sw.controller) return;
        if (window.OLYMP_DIALOG) sw.controller.postMessage({closeTag: 'pm-' + window.OLYMP_DIALOG.other});
        if (cfg.noticesPage) sw.controller.postMessage({closeKind: 'nt-'});
    }

    /* ---------- settings in the profile ---------- */

    function toggles() {
        var row = document.getElementById('push-row');
        var box = document.getElementById('push-toggle');
        var iosNote = document.getElementById('push-ios');
        var blocked = document.getElementById('push-blocked');
        if (!row || !box) return Promise.resolve();
        if (!supported()) {
            row.hidden = true;
            if (iosNote) iosNote.hidden = !isIos();
            return Promise.resolve();
        }
        row.hidden = false;
        if (iosNote) iosNote.hidden = true;
        if (blocked) blocked.hidden = permission() !== 'denied';
        box.disabled = permission() === 'denied';
        return ready().then(function (reg) { return reg.pushManager.getSubscription(); })
            .then(function (sub) { box.checked = !!sub && permission() === 'granted'; })
            .catch(function () { box.checked = false; });
    }

    function bindToggles() {
        var box = document.getElementById('push-toggle');
        if (box) {
            box.addEventListener('change', function () {
                box.disabled = true;
                var job;
                if (box.checked) {
                    job = Promise.resolve(permission() === 'granted' ? 'granted'
                        : window.Notification.requestPermission()).then(function (answer) {
                        if (answer === 'granted') return subscribe();
                        return null;
                    });
                } else {
                    job = unsubscribe();
                }
                job.catch(function () {
                    if (window.OlympUI) window.OlympUI.toast(T.failed, 'error');
                }).then(function () { box.disabled = false; return toggles(); });
            });
        }
        var sound = document.getElementById('sound-toggle');
        if (sound) {
            sound.addEventListener('change', function () {
                var on = sound.checked;
                cfg.sounds = on;
                if (on) { unlock(); play('receive'); }
                post(cfg.sounds_url, {on: on ? '1' : '0'}).catch(function () {
                    sound.checked = !on;
                    cfg.sounds = !on;
                    if (window.OlympUI) window.OlympUI.toast(T.failed, 'error');
                });
            });
        }
    }

    /* ---------- start ---------- */

    function start() {
        bindToggles();
        if (!('serviceWorker' in window.navigator) || !cfg.key) return;
        ready().then(function () { closeSeen(); }).catch(function () { /* no service worker here */ });
        sync();
        toggles();
        setTimeout(function () {
            var what = offer(Date.now());
            if (what === 'ask') ask(); else if (what === 'ios') iosHint();
        }, 4000);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
    window.addEventListener('pageshow', function (e) { if (e.persisted) { closeSeen(); sync(); } });
})(window, document);
