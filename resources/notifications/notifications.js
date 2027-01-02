/* The bell and the envelope in the header: counts, a quiet poll for news and pop-ups in the corner (with a sound).
 * Hidden tabs do not ask; a tab that comes back asks at once, also a page the browser brings back from its memory. A pop-up shown in one tab is not shown again in
 * another one. */
(function (window, document) {
    'use strict';

    var cfg = window.OLYMP_NOTICES;
    if (!cfg) return;

    var since = cfg.now;
    var interval = Math.max(5, cfg.interval || 60) * 1000;
    var timer = null;
    var busy = false;
    var SHOWN_KEY = 'olymp-notices-shown';
    var lastMessages = cfg.messages || 0;

    function setBadge(name, value) {
        var nodes = document.querySelectorAll('[data-badge="' + name + '"]');
        for (var i = 0; i < nodes.length; i++) {
            nodes[i].textContent = value > 9 ? '9+' : String(value);
            if (value > 0) nodes[i].removeAttribute('hidden'); else nodes[i].setAttribute('hidden', '');
        }
    }

    function setCounts(unread, messages) {
        setBadge('notices', unread);
        setBadge('messages', messages);
    }

    function shownBefore(id) {
        var list;
        try { list = JSON.parse(localStorage.getItem(SHOWN_KEY) || '[]'); } catch (e) { list = []; }
        if (list.indexOf(id) >= 0) return true;
        list.push(id);
        try { localStorage.setItem(SHOWN_KEY, JSON.stringify(list.slice(-50))); } catch (e) { /* ignore */ }
        return false;
    }

    function box() {
        var node = document.getElementById('nt-toasts');
        if (!node) {
            node = document.createElement('div');
            node.id = 'nt-toasts';
            node.setAttribute('aria-live', 'polite');
            document.body.appendChild(node);
        }
        return node;
    }

    function toast(item) {
        var node = document.createElement('div');
        node.className = 'nt-toast' + (item.kind === 'violation' ? ' nt-alert' : '');
        node.setAttribute('role', item.kind === 'violation' ? 'alert' : 'status');
        var icon = document.createElement('i');
        icon.className = 'fa ' + (item.icon || 'fa-bell') + ' nt-icon';
        icon.setAttribute('aria-hidden', 'true');
        var body = document.createElement('div');
        body.className = 'nt-body';
        var title = document.createElement('div');
        title.className = 'nt-title';
        title.textContent = item.title;
        var text = document.createElement('div');
        text.className = 'nt-text';
        text.textContent = item.text;
        body.appendChild(title);
        body.appendChild(text);
        var close = document.createElement('button');
        close.type = 'button';
        close.className = 'nt-close';
        close.setAttribute('aria-label', cfg.t.close);
        close.textContent = '×';
        node.appendChild(icon);
        node.appendChild(body);
        node.appendChild(close);
        function remove() { if (node.parentNode) node.parentNode.removeChild(node); }
        close.addEventListener('click', function (e) { e.stopPropagation(); remove(); });
        node.addEventListener('click', function () { window.location.href = item.url || cfg.page; });
        box().appendChild(node);
        setTimeout(remove, item.kind === 'violation' ? 60000 : 15000);
        if (window.OlympSound) window.OlympSound.play(item.kind === 'message' ? 'receive' : 'notice');
    }

    function schedule() {
        clearTimeout(timer);
        if (document.visibilityState === 'hidden') return;
        timer = setTimeout(poll, interval);
    }

    function poll() {
        if (busy || document.visibilityState === 'hidden') return;
        busy = true;
        fetch(cfg.url + '?since=' + encodeURIComponent(since), {credentials: 'same-origin'})
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data) return;
                if (data.interval) interval = Math.max(5, data.interval) * 1000;
                if (data.now) since = data.now;
                setCounts(data.unread || 0, data.messages || 0);
                // A new private message: one pop-up, not on the page of a dialog, which shows it by itself.
                if ((data.messages || 0) > lastMessages && !window.OLYMP_DIALOG && cfg.t.newMessage &&
                        !shownBefore('msg:' + data.messages + ':' + Math.floor((data.now || 0) / 600))) {
                    toast({kind: 'message', icon: 'fa-envelope', title: cfg.t.newMessage,
                           text: '', url: cfg.inbox});
                }
                lastMessages = data.messages || 0;
                (data.items || []).forEach(function (item) {
                    if (!shownBefore(item.id + ':' + item.time)) toast(item);
                });
            })
            .catch(function () { /* offline: try again later */ })
            .then(function () { busy = false; schedule(); });
    }

    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible') poll(); else clearTimeout(timer);
    });
    // Back to a page the browser kept (the back button, the app coming back): the counts of then are old.
    window.addEventListener('pageshow', function (e) { if (e.persisted) poll(); });
    window.addEventListener('focus', function () { poll(); });

    setCounts(cfg.unread || 0, cfg.messages || 0);
    schedule();

    window.OlympNotices = {poll: poll, setCounts: setCounts, toast: toast};
})(window, document);
