/* Live search: lists follow the search box while it is typed in, without pressing a button.
 *
 * A list form: <form method="get" data-live="#results, #pages" [data-live-keep="order,subject"]>
 *   - text and search boxes reload the list after a short pause in typing, lists and boxes to tick at once;
 *   - the parts named in data-live are taken from the page of the new address and put in place of the old
 *     ones, the address bar follows (the list can be shared and the back button keeps working);
 *   - data-live-skip keeps a field out of the address, data-live-manual leaves its changes to the page script;
 *   - data-live-keep names parameters of the current address that the form does not hold (the sorting);
 *   - Enter does the same at once, without leaving the page; without JavaScript the form works as before.
 *
 * A people search: <div class="us-box"><input type="search" data-user-search data-url="…/user_search"
 *     data-href="/user/__username__" data-empty="Не найдено"></div>
 *   - a list of people opens under the box while typing; a tap on a person opens the page of data-href;
 *   - arrows move in the list, Enter opens the chosen person, the exact name or the only one found. */
(function () {
    'use strict';
    var doc = window.document;
    if (!window.fetch || !window.DOMParser || !doc.querySelector) return;

    var TYPE_DELAY = 300;
    var USER_DELAY = 180;

    function trim(s) { return String(s == null ? '' : s).replace(/^\s+|\s+$/g, ''); }

    function isText(el) {
        if (el.tagName === 'TEXTAREA') return true;
        if (el.tagName !== 'INPUT') return false;
        var t = (el.getAttribute('type') || 'text').toLowerCase();
        return t === 'text' || t === 'search' || t === 'number' || t === 'email' || t === 'url' || t === 'tel';
    }

    /* The address of the list for the form as it is now: empty fields are left out. */
    function formUrl(form, base) {
        var action = form.getAttribute('action');
        var url = new URL(action ? action : base.pathname, base.href);
        var out = new URLSearchParams();
        var names = {};
        Array.prototype.forEach.call(form.elements, function (el) {
            if (!el.name || el.disabled || el.hasAttribute('data-live-skip')) return;
            var type = (el.type || '').toLowerCase();
            if (type === 'submit' || type === 'button' || type === 'reset' || type === 'file') return;
            names[el.name] = true;
            if ((type === 'checkbox' || type === 'radio') && !el.checked) return;
            if (el.tagName === 'SELECT' && el.multiple) {
                Array.prototype.forEach.call(el.options, function (o) { if (o.selected && o.value !== '') out.append(el.name, o.value); });
                return;
            }
            var value = el.value;
            if (trim(value) === '') return;
            out.append(el.name, isText(el) ? trim(value) : value);
        });
        var keep = trim(form.getAttribute('data-live-keep'));
        if (keep) keep.split(/\s*,\s*/).forEach(function (name) {
            if (!name || names[name]) return;
            base.searchParams.getAll(name).forEach(function (v) { out.append(name, v); });
        });
        url.search = out.toString();
        url.hash = '';
        return url.href;
    }

    function targets(form) {
        return trim(form.getAttribute('data-live')).split(/\s*,\s*/).filter(Boolean);
    }

    /* After new rows are in place: times, pictures that load when seen, the next pages of a long list. */
    function refreshed(node) {
        var $ = window.jQuery;
        if ($) {
            var $n = $(node);
            if (window.register_time) window.register_time($n.find('.time-with-rel'));
            if ($.fn.unveil) $n.find('img.unveil').unveil(200);
        }
        if (window.infinite_scan) window.infinite_scan(node);
    }

    function LiveForm(form) {
        var timer = 0;
        var seq = 0;
        var ctrl = null;
        var last = formUrl(form, new URL(window.location.href));

        function setBusy(on) {
            targets(form).forEach(function (sel) {
                var el = doc.querySelector(sel);
                if (el) el.classList.toggle('live-busy', on);
            });
            form.classList.toggle('live-loading', on);
            if (on) form.setAttribute('aria-busy', 'true'); else form.removeAttribute('aria-busy');
        }

        function apply(html, url) {
            var page = new DOMParser().parseFromString(html, 'text/html');
            var missing = false;
            targets(form).forEach(function (sel) {
                var old = doc.querySelector(sel);
                var fresh = page.querySelector(sel);
                if (!old || !fresh) { missing = missing || !!old !== !!fresh; return; }
                fresh = doc.importNode(fresh, true);
                old.parentNode.replaceChild(fresh, old);
                refreshed(fresh);
            });
            // The page has changed its shape (an error page, a sign-in page): open it as a whole.
            if (missing) { window.location.href = url; return; }
            try { window.history.replaceState(window.history.state, '', url); } catch (e) {}
            form.dispatchEvent(new CustomEvent('live:update', {bubbles: true, detail: {url: url}}));
        }

        function run(force) {
            clearTimeout(timer);
            var url = formUrl(form, new URL(window.location.href));
            if (!force && url === last) return;
            last = url;
            var mine = ++seq;
            if (ctrl) ctrl.abort();
            ctrl = window.AbortController ? new AbortController() : null;
            setBusy(true);
            fetch(url, {
                credentials: 'same-origin',
                headers: {'X-Requested-With': 'XMLHttpRequest'},
                signal: ctrl ? ctrl.signal : undefined,
            }).then(function (r) {
                if (!r.ok) throw new Error(String(r.status));
                return r.text();
            }).then(function (html) {
                if (mine !== seq) return;
                setBusy(false);
                apply(html, url);
            }).catch(function (e) {
                if (mine !== seq || (e && e.name === 'AbortError')) return;
                setBusy(false);
                window.location.href = url;  // the plain way still works
            });
        }

        function manual(el) { return el.hasAttribute('data-live-skip') || el.hasAttribute('data-live-manual'); }

        form.addEventListener('input', function (e) {
            if (!e.target || !isText(e.target) || manual(e.target)) return;
            clearTimeout(timer);
            timer = setTimeout(run, TYPE_DELAY);
        });
        form.addEventListener('change', function (e) {
            if (!e.target || isText(e.target) || manual(e.target)) return;
            run();
        });
        form.addEventListener('submit', function (e) {
            if (form.hasAttribute('data-live-submit')) return;  // a form that also leaves the page on purpose
            e.preventDefault();
            run(true);
        });
        // Other scripts of the page (a slider, a reset link) ask for the list again with this event.
        form.addEventListener('live:refresh', function () { run(true); });
        form.live_run = run;
    }

    /* ---------- the people search ---------- */
    function UserSearch(input) {
        var box = input.parentNode;
        var url = input.getAttribute('data-url');
        var href = input.getAttribute('data-href') || '/user/__username__';
        var empty = input.getAttribute('data-empty') || '';
        var list = doc.createElement('ul');
        var listId = (input.id || 'us') + '-list';
        var timer = 0;
        var seq = 0;
        var items = [];
        var active = -1;
        var shown = '';

        list.className = 'us-list';
        list.id = listId;
        list.hidden = true;
        list.setAttribute('role', 'listbox');
        box.appendChild(list);
        input.setAttribute('role', 'combobox');
        input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-controls', listId);
        input.setAttribute('aria-expanded', 'false');
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('autocapitalize', 'off');
        input.setAttribute('spellcheck', 'false');

        function link(user) {
            return href.replace('__username__', encodeURIComponent(user.id));
        }

        function open() { list.hidden = false; input.setAttribute('aria-expanded', 'true'); }
        function close() {
            list.hidden = true;
            input.setAttribute('aria-expanded', 'false');
            active = -1;
            input.removeAttribute('aria-activedescendant');
        }

        function mark(i) {
            var lis = list.children;
            for (var k = 0; k < lis.length; k++) lis[k].classList.toggle('on', k === i);
            active = i;
            if (i >= 0 && lis[i]) {
                input.setAttribute('aria-activedescendant', lis[i].id);
                if (lis[i].scrollIntoView) lis[i].scrollIntoView({block: 'nearest'});
            } else {
                input.removeAttribute('aria-activedescendant');
            }
        }

        function render(results, term) {
            items = results;
            active = -1;
            shown = term;
            list.textContent = '';
            if (!results.length) {
                var none = doc.createElement('li');
                none.className = 'us-none';
                none.textContent = empty;
                list.appendChild(none);
            }
            results.forEach(function (user, i) {
                var li = doc.createElement('li');
                li.id = listId + '-' + i;
                li.setAttribute('role', 'option');
                var a = doc.createElement('a');
                a.href = link(user);
                if (user.gravatar_url) {
                    var img = doc.createElement('img');
                    img.src = user.gravatar_url;
                    img.alt = '';
                    img.width = 28;
                    img.height = 28;
                    img.loading = 'lazy';
                    a.appendChild(img);
                }
                var name = doc.createElement('span');
                if (user.display_rank) name.className = user.display_rank;
                name.textContent = user.text;
                a.appendChild(name);
                li.appendChild(a);
                list.appendChild(li);
            });
            open();
        }

        function search(then) {
            var term = trim(input.value);
            if (!term) { seq++; items = []; shown = ''; close(); return; }
            var mine = ++seq;
            var q = new URL(url, window.location.href);
            q.searchParams.set('term', term);
            fetch(q.href, {credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
                .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
                .then(function (data) {
                    if (mine !== seq) return;
                    render((data && data.results) || [], term);
                    if (then) then();
                }).catch(function () {});
        }

        /* The person Enter opens: the chosen one, the exact name, or the only one found. */
        function pick() {
            if (active >= 0 && items[active]) return items[active];
            var term = trim(input.value).toLowerCase();
            if (!term || shown.toLowerCase() !== term) return null;
            for (var i = 0; i < items.length; i++) {
                if (String(items[i].id).toLowerCase() === term || String(items[i].text).toLowerCase() === term) return items[i];
            }
            return items.length === 1 ? items[0] : null;
        }

        function enter() {
            var go = function () {
                var user = pick();
                if (user) window.location.href = link(user);
                else if (!list.hidden && items.length) mark(0);
            };
            if (trim(input.value) && shown !== trim(input.value)) { clearTimeout(timer); search(go); } else go();
        }

        input.addEventListener('input', function () {
            clearTimeout(timer);
            if (!trim(input.value)) { search(); return; }
            timer = setTimeout(search, USER_DELAY);
        });
        input.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                if (list.hidden || !items.length) return;
                e.preventDefault();
                var n = items.length;
                mark(e.key === 'ArrowDown' ? (active + 1) % n : (active <= 0 ? n - 1 : active - 1));
            } else if (e.key === 'Enter') {
                e.preventDefault();
                enter();
            } else if (e.key === 'Escape') {
                if (!list.hidden) { e.preventDefault(); close(); }
            }
        });
        input.addEventListener('focus', function () {
            if (items.length || (shown && trim(input.value) === shown)) open();
            // Phones: the box goes up under the header so that the list fits above the keyboard.
            if (window.matchMedia && window.matchMedia('(max-width: 799px)').matches) {
                var top = input.getBoundingClientRect().top;
                if (top > 140) window.scrollBy({top: top - 80, behavior: 'smooth'});
            }
        });
        input.addEventListener('blur', function () { setTimeout(close, 150); });
        // A tap in the list must not take the focus away before the link opens.
        list.addEventListener('mousedown', function (e) { e.preventDefault(); });
        var form = input.form;
        if (form) form.addEventListener('submit', function (e) {
            e.preventDefault();
            enter();
        });
        input.user_search = {search: search, pick: pick, close: close};
    }

    function init(root) {
        root = root || doc;
        Array.prototype.forEach.call(root.querySelectorAll('form[data-live]'), function (form) {
            if (!form.live_run) LiveForm(form);
        });
        Array.prototype.forEach.call(root.querySelectorAll('input[data-user-search]'), function (input) {
            if (!input.user_search) UserSearch(input);
        });
    }
    window.live_search_init = init;

    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', function () { init(); });
    else init();
})();
