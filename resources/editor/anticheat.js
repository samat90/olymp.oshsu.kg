/* Contest integrity, soft mode. Nothing here blocks or punishes a participant:
 * a long absence from the contest page and a big paste are only noted for the organizers,
 * who decide by hand. Short switches, copying inside the site and working in another
 * tab of this site (the Compiler) are never reported. In a training (cfg.remind) nothing is sent at all:
 * the same moments only bring up a reminder of the rules of a real olympiad. */
(function (window, document) {
    'use strict';

    var cfg = window.OLYMP_ANTICHEAT;
    if (!cfg) return;

    // Being away shorter than this is normal life: a message, a call, a dictionary.
    var MIN_AWAY_MS = 30000;
    var queueKey = 'anticheat-queue:' + cfg.contest + ':' + (cfg.user || 0);

    function readQueue() {
        try { return JSON.parse(localStorage.getItem(queueKey) || '[]'); } catch (e) { return []; }
    }
    function writeQueue(q) {
        try { localStorage.setItem(queueKey, JSON.stringify(q.slice(-20))); } catch (e) { /* ignore */ }
    }

    function send(event) {
        return fetch(cfg.url, {
            method: 'POST',
            credentials: 'same-origin',
            keepalive: true,
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf},
            body: JSON.stringify(event)
        }).then(function (r) { return r.json(); });
    }

    function flushQueue() {
        if (cfg.remind) return;
        var q = readQueue();
        if (!q.length) return;
        writeQueue([]);
        q.reduce(function (p, ev) {
            return p.then(function () { return send(ev); });
        }, Promise.resolve()).catch(function () { writeQueue(readQueue().concat(q)); });
    }

    // The participant sees at once that the record was made and that the jury sees it.
    var notice = null;
    function showNotice(kind) {
        var t = cfg.t || {};
        var title = cfg.remind ? (kind === 'paste' ? t.remindPaste : t.remindLeave)
            : (kind === 'paste' ? t.recordedPaste : t.recordedLeave);
        if (!title) return;
        if (!notice) {
            notice = document.createElement('div');
            notice.className = 'ac-backdrop';
            notice.setAttribute('role', 'alertdialog');
            notice.setAttribute('aria-live', 'assertive');
            notice.innerHTML = '<div class="ac-modal ac-danger"><div class="ac-icon">!</div>' +
                '<div class="ac-title"></div><div class="ac-text"></div>' +
                '<button type="button" class="ac-btn"></button></div>';
            notice.querySelector('.ac-btn').addEventListener('click', function () {
                if (notice && notice.parentNode) notice.parentNode.removeChild(notice);
                notice = null;
            });
            document.body.appendChild(notice);
        }
        notice.querySelector('.ac-title').textContent = title;
        notice.querySelector('.ac-text').textContent = (cfg.remind ? t.remindNote : t.juryNote) || '';
        var ok = notice.querySelector('.ac-btn');
        ok.textContent = t.understood || 'OK';
        try { ok.focus(); } catch (e) { /* ignore */ }
    }

    function report(kind, detail) {
        if (cfg.remind) { showNotice(kind); return; }
        var event = {kind: kind, detail: detail || ''};
        send(event).then(function (res) {
            if (res && res.tracking && res.recorded) showNotice(kind);
        }).catch(function () { writeQueue(readQueue().concat([event])); });
    }

    // Another tab of this site (the Compiler, the problem list) announces itself in localStorage.
    function anotherSiteTabActive() {
        try {
            var mark = JSON.parse(localStorage.getItem('olymp-active-tab') || 'null');
            return !!mark && mark.id !== window.OLYMP_TAB_ID && Date.now() - mark.t < 3500;
        } catch (e) {
            return false;
        }
    }

    // Leaving to another page of the site hides this one for a moment; that is not an absence.
    var leaving = false;
    var leavingTimer = null;
    function markLeaving() {
        leaving = true;
        clearTimeout(leavingTimer);
        leavingTimer = setTimeout(function () { leaving = false; }, 3000);
    }
    window.addEventListener('beforeunload', markLeaving);
    window.addEventListener('pagehide', markLeaving);
    window.addEventListener('pageshow', function () { leaving = false; });

    function present() {
        if (document.visibilityState === 'hidden') return false;
        if (document.hasFocus()) return true;
        var active = document.activeElement;
        // Focus inside an iframe of our own page (the editor) still counts as being here.
        return !!(active && active.tagName === 'IFRAME');
    }

    var awayStart = 0;
    var excused = false;
    var kind = 'hidden';
    var poll = null;

    function check() {
        if (leaving) { stopAway(); return; }
        if (present()) { backAgain(); return; }
        if (anotherSiteTabActive()) excused = true;
        if (!awayStart) {
            awayStart = Date.now();
            excused = anotherSiteTabActive();
            kind = document.visibilityState === 'hidden' ? 'hidden' : 'blur';
        }
        if (!poll) poll = setInterval(check, 1000);
    }

    function stopAway() {
        awayStart = 0;
        excused = false;
        if (poll) { clearInterval(poll); poll = null; }
    }

    function backAgain() {
        var away = awayStart ? Date.now() - awayStart : 0;
        var skip = excused;
        stopAway();
        if (away >= MIN_AWAY_MS && !skip) {
            report(kind, 'отсутствовал ' + Math.round(away / 1000) + ' с');
        }
    }

    document.addEventListener('visibilitychange', function () { setTimeout(check, 300); });
    window.addEventListener('blur', function () { setTimeout(check, 400); });
    window.addEventListener('focus', function () { setTimeout(check, 100); });

    window.addEventListener('online', flushQueue);
    flushQueue();

    window.OlympAnticheat = {
        // A big paste from outside is only noted. The code stays in the editor.
        onPaste: function (text) {
            report('paste', 'вставлено ' + text.length + ' символов');
        },
        warnings: function () { return cfg.warnings; },
        showNotice: showNotice
    };
})(window, document);
