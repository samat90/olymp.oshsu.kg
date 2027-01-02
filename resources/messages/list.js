/* The list of dialogs (templates/messages/list.html), on the inbox page and at the left of a dialog on a computer:
 * the search over the names while typing, short times («14:05», «Вчера», «14.12.2026») and a fresh list from the
 * server every little while, so new messages and unread counts show without a reload.
 * Also the dates and times the dialog page draws (messages.js): window.OlympPm. */
(function (window, document) {
    'use strict';

    var cfg = window.OLYMP_PM || {};
    var T = cfg.t || {};
    var REFRESH = 20000;

    function pad(n) { return (n < 10 ? '0' : '') + n; }
    function clock(d) { return pad(d.getHours()) + ':' + pad(d.getMinutes()); }
    function dayKey(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function yesterdayOf(now) { return new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1); }

    function fill(template, parts) {
        return String(template || '{day} {month} {year}').replace(/\{(\w+)\}/g, function (all, key) {
            return parts.hasOwnProperty(key) ? parts[key] : all;
        }).trim();
    }

    /* «Сегодня», «Вчера», «14 декабря», «14 декабря 2025» over a day of the dialog. */
    function dayLabel(d, now) {
        now = now || new Date();
        if (dayKey(d) === dayKey(now)) return T.today || 'Today';
        if (dayKey(d) === dayKey(yesterdayOf(now))) return T.yesterday || 'Yesterday';
        var months = T.months || [];
        var parts = {day: d.getDate(), month: months[d.getMonth()] || pad(d.getMonth() + 1), year: d.getFullYear()};
        return fill(d.getFullYear() === now.getFullYear() ? T.day : T.day_year, parts);
    }

    /* Time of the last message in the list. */
    function when(d, now) {
        now = now || new Date();
        if (dayKey(d) === dayKey(now)) return clock(d);
        if (dayKey(d) === dayKey(yesterdayOf(now))) return T.yesterday || 'Yesterday';
        return pad(d.getDate()) + '.' + pad(d.getMonth() + 1) + '.' + d.getFullYear();
    }

    function matches(query, item) {
        if (!query) return true;
        var hay = ((item.getAttribute('data-user') || '') + ' ' + (item.getAttribute('data-name') || '')).toLowerCase();
        return query.toLowerCase().split(/\s+/).every(function (word) { return hay.indexOf(word) >= 0; });
    }

    var api = {clock: clock, dayKey: dayKey, dayLabel: dayLabel, when: when, matches: matches};
    window.OlympPm = api;

    var list = document.getElementById('pm-list');
    if (!list) return;
    var filter = document.getElementById('pm-filter');
    var nothing = document.getElementById('pm-nothing');
    var current = window.OLYMP_DIALOG ? window.OLYMP_DIALOG.other : null;

    function items() { return list.querySelectorAll('.pm-dialog'); }

    function stamp() {
        var times = list.querySelectorAll('.pm-when');
        var now = new Date();
        for (var i = 0; i < times.length; i++) {
            var d = new Date(times[i].getAttribute('datetime'));
            if (!isNaN(d)) times[i].textContent = when(d, now);
        }
    }

    function apply() {
        var query = filter ? filter.value.trim() : '';
        var all = items();
        var shown = 0;
        for (var i = 0; i < all.length; i++) {
            var ok = matches(query, all[i]);
            all[i].hidden = !ok;
            if (ok) shown++;
            if (current && all[i].getAttribute('data-user') === current) all[i].classList.add('pm-current');
        }
        if (nothing) nothing.hidden = !query || shown > 0 || !all.length;
        if (filter && filter.parentNode) filter.parentNode.hidden = !all.length;
    }

    var busy = false;
    function refresh() {
        // Not while it is hidden (a dialog on a phone) or somebody types in the search.
        if (busy || !cfg.list || !window.fetch || document.visibilityState === 'hidden' || !list.offsetParent) return;
        busy = true;
        fetch(cfg.list, {credentials: 'same-origin', headers: {'Accept': 'text/html'}})
            .then(function (r) { return r.ok ? r.text() : null; })
            .then(function (html) {
                if (html === null) return;
                var keep = list.scrollTop;
                list.innerHTML = html;
                list.scrollTop = keep;
                stamp();
                apply();
            })
            .catch(function () { /* offline: the old list stays */ })
            .then(function () { busy = false; });
    }
    api.refreshList = refresh;

    if (filter) filter.addEventListener('input', apply);
    stamp();
    apply();
    setInterval(refresh, REFRESH);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') refresh();
    });
    // Back from a dialog with the back button or gesture: the browser shows the list as it was, so it is asked again.
    window.addEventListener('pageshow', function (e) { if (e.persisted) { busy = false; refresh(); } });
})(window, document);
