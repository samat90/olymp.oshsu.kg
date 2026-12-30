/* «Новый проект» and «База для приложения»: the repository picker with live search (arrows, Enter, Esc), its
 * branches, the stack guessed from the files (until the user picks one), the address suggested from the name and
 * checked as typed. The form is sent in the background; a refusal shows as the site's notice. */
(function (root) {
    'use strict';
    var H = root.OlympHosting, cfg = root.OLYMP_HOSTING_NEW;
    if (!H || !cfg) return;
    var doc = root.document;
    var $ = function (id) { return doc.getElementById(id); };
    var form = $('hs-form');
    if (!form) return;
    var t = cfg.t || {};
    var nameInput = $('hs-name'), slugInput = $('hs-slug'), slugState = $('hs-slug-state'), submit = $('hs-submit');
    var repoInput = $('hs-repo'), list = $('hs-repo-list'), branch = $('hs-branch'), stack = $('hs-stack');
    var rootInput = $('hs-root');
    var web = cfg.kind === 'web';
    var slugTouched = !!(slugInput && slugInput.value), stackTouched = false;
    var found = [], active = -1, chosen = null, slugOk = null;

    H.keepInView(doc, root);

    function el(tag, cls, text) {
        var node = doc.createElement(tag);
        if (cls) node.className = cls;
        if (text != null) node.textContent = text;
        return node;
    }

    function setState(text, bad) {
        slugState.textContent = text || '';
        slugState.className = 'hs-hint st-small' + (bad ? ' st-bad' : text ? ' st-ok' : '');
    }

    // ---- the address

    var checker = H.slugCheck({
        fetch: function (slug) { return H.get(cfg.check, {slug: slug}); },
        onResult: function (j) {
            slugOk = !!j.ok;
            if (j.empty) setState('');
            else setState(j.ok ? j.host : j.error, !j.ok);
        },
    });

    var suggest = H.debounce(function (name) {
        if (slugTouched) return;
        if (!name) { slugInput.value = ''; setState(''); return; }
        H.get(cfg.check, {name: name}).then(function (j) {
            if (slugTouched || nameInput.value.trim() !== name) return;
            slugInput.value = j.slug || '';
            slugOk = !!j.slug;
            setState(j.host || '');
        }, function () {});
    }, 300);

    nameInput.addEventListener('input', function () { suggest(nameInput.value.trim()); });
    slugInput.addEventListener('input', function () {
        slugTouched = slugInput.value !== '';
        var clean = H.normalizeSlug(slugInput.value);
        if (clean !== slugInput.value) slugInput.value = clean;
        slugOk = null;
        if (!slugTouched) { suggest(nameInput.value.trim()); return; }
        checker.input(clean);
    });

    // ---- the repository, its branch and stack

    function closeList() {
        if (!list) return;
        list.hidden = true;
        repoInput.setAttribute('aria-expanded', 'false');
        active = -1;
    }

    function mark(i) {
        var items = list.querySelectorAll('[role="option"]');
        active = items.length ? (i + items.length) % items.length : -1;
        Array.prototype.forEach.call(items, function (item, k) {
            var on = k === active;
            item.classList[on ? 'add' : 'remove']('hs-option-on');
            item.setAttribute('aria-selected', on ? 'true' : 'false');
            if (on && item.scrollIntoView) item.scrollIntoView({block: 'nearest'});
        });
    }

    function renderList(repos) {
        found = repos;
        list.textContent = '';
        if (!repos.length) {
            list.appendChild(el('li', 'hs-option-empty st-muted', t.nothing));
        }
        repos.forEach(function (repo, i) {
            var item = el('li', 'hs-option');
            item.setAttribute('role', 'option');
            item.id = 'hs-repo-' + i;
            item.appendChild(el('span', 'hs-option-name', repo.full_name));
            if (repo.private) item.appendChild(el('i', 'fa fa-lock st-muted'));
            item.addEventListener('mousedown', function (e) { e.preventDefault(); choose(repo); });
            list.appendChild(item);
        });
        list.hidden = false;
        repoInput.setAttribute('aria-expanded', 'true');
        mark(repos.length ? 0 : -1);
    }

    var search = web ? H.repoSearch({
        fetch: function (q) { return H.get(cfg.repos, {q: q}); },
        onResults: function (j) { if (doc.activeElement === repoInput) renderList(j.repos || []); },
        onError: function (e) { H.toast(e && e.error, 'error'); },
    }) : null;

    function loadBranches(repo) {
        branch.disabled = true;
        branch.textContent = '';
        branch.appendChild(el('option', '', t.branch));
        branch.options[0].value = '';
        return H.get(cfg.branches, {repo: repo.full_name}).then(function (j) {
            branch.textContent = '';
            (j.branches || []).forEach(function (name) {
                var option = el('option', '', name);
                option.value = name;
                if (name === repo.default_branch) option.selected = true;
                branch.appendChild(option);
            });
            branch.disabled = !(j.branches || []).length;
            if (!branch.value && j.branches && j.branches.length) branch.value = j.branches[0];
            detect();
        }, function (e) { H.toast(e && e.error, 'error'); });
    }

    var detect = H.debounce(function () {
        if (!chosen || !branch.value) return;
        var repo = chosen.full_name, br = branch.value;
        H.get(cfg.detect, {repo: repo, branch: br, root: rootInput.value.trim()}).then(function (j) {
            if (!chosen || chosen.full_name !== repo || branch.value !== br) return;
            if (!stackTouched && j.stack && cfg.stacks[j.stack]) stack.value = j.stack;
            stack.title = j.label ? t.detected + ' ' + j.label : '';
        }, function () {});
    }, 400);

    function choose(repo) {
        chosen = repo;
        repoInput.value = repo.full_name;
        closeList();
        if (!nameInput.value.trim()) {
            nameInput.value = repo.name;
            suggest(repo.name);
        }
        loadBranches(repo);
    }

    if (web) {
        repoInput.addEventListener('input', function () {
            chosen = null;
            search.input(repoInput.value.trim());
        });
        repoInput.addEventListener('focus', function () { search.input(repoInput.value.trim()); });
        repoInput.addEventListener('blur', function () { root.setTimeout(closeList, 150); });
        repoInput.addEventListener('keydown', function (e) {
            if (list.hidden) {
                if (e.key === 'ArrowDown') { search.input(repoInput.value.trim()); search.flush(); e.preventDefault(); }
                return;
            }
            if (e.key === 'ArrowDown') { e.preventDefault(); mark(active + 1); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); mark(active - 1); }
            else if (e.key === 'Enter') {
                if (active >= 0 && found[active]) { e.preventDefault(); choose(found[active]); }
            } else if (e.key === 'Escape') { e.preventDefault(); closeList(); }
        });
        branch.addEventListener('change', detect);
        rootInput.addEventListener('input', function () { detect(); });
        stack.addEventListener('change', function () { stackTouched = true; });
    }

    // ---- sending

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!nameInput.value.trim()) { nameInput.focus(); H.toast(t.needName, 'error'); return; }
        if (web && !repoInput.value.trim()) { repoInput.focus(); H.toast(t.needRepo, 'error'); return; }
        if (slugOk === false) { slugInput.focus(); H.toast(slugState.textContent || t.badSlug, 'error'); return; }
        submit.disabled = true;
        root.fetch(cfg.create, {
            method: 'POST', credentials: 'same-origin', body: new root.FormData(form),
            headers: {'Accept': 'application/json', 'X-CSRFToken': cfg.csrf},
        }).then(function (r) {
            return r.json().then(function (j) { if (!r.ok) throw j; return j; });
        }).then(function (j) {
            root.location.href = j.redirect;
        }, function (error) {
            submit.disabled = false;
            H.toast((error && error.error) || t.error, 'error');
        });
    });

    root.OlympHostingNew = {choose: choose, renderList: renderList, state: function () {
        return {chosen: chosen, slugOk: slugOk, slugTouched: slugTouched, stackTouched: stackTouched, active: active};
    }};
})(window);
