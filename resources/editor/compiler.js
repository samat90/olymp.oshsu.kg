/* The Compiler section: files and folders, tabs, Monaco, and a console. */

// The site scales narrow screens to 480px (common.js); the compiler is laid out for the real phone width.
(function () {
    var vp = document.getElementById('viewport');
    if (vp) {
        vp.removeAttribute('id');
        vp.setAttribute('content', 'width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content');
    }
})();

document.addEventListener('DOMContentLoaded', function () {
    'use strict';

    var W = window.OLYMP_WORKSPACE;
    var E = window.OlympEditor;
    var S = E.T;
    var cfg = window.OLYMP_EDITOR;
    var $ = function (sel) { return document.querySelector(sel); };
    var api = W.api;   // .../api/files/

    var HELLO = {
        C: '#include <stdio.h>\n\nint main() {\n    printf("Hello, World!\\n");\n    return 0;\n}\n',
        CPP17: '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello, World!" << endl;\n    return 0;\n}\n',
        CPP20: '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello, World!" << endl;\n    return 0;\n}\n',
        CPP14: '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello, World!" << endl;\n    return 0;\n}\n',
        PY3: 'print("Hello, World!")\n',
        JAVA8: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, World!");\n    }\n}\n',
        JAVA: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, World!");\n    }\n}\n',
        CSHARP: 'using System;\n\nclass Program {\n    static void Main() {\n        Console.WriteLine("Hello, World!");\n    }\n}\n',
        MONOCS: 'using System;\n\nclass Program {\n    static void Main() {\n        Console.WriteLine("Hello, World!");\n    }\n}\n',
        NODEJS: 'console.log("Hello, World!");\n',
        GO: 'package main\n\nimport "fmt"\n\nfunc main() {\n\tfmt.Println("Hello, World!")\n}\n',
        KOTLIN: 'fun main() {\n    println("Hello, World!")\n}\n',
        FSHARP: 'printfn "Hello, World!"\n',
        RUST: 'fn main() {\n    println!("Hello, World!");\n}\n',
        SWIFT: 'print("Hello, World!")\n',
        PAS: 'program Hello;\nbegin\n  writeln(\'Hello, World!\');\nend.\n'
    };
    // The bare programs stay recognisable as templates in files created before the welcome.
    var PLAIN_HELLO = Object.keys(HELLO).map(function (k) { return HELLO[k].trim(); });
    // Files made earlier start with a welcome comment above Hello World; they still count as templates.
    var OLD_WELCOME = ['Добро пожаловать в компилятор olymp.oshsu.kg!',
                       'Напишите программу, нажмите «Запустить» — результат появится в консоли.'];
    Object.keys(HELLO).forEach(function (k) {
        var mark = k === 'PY3' ? '# ' : '// ';
        PLAIN_HELLO.push((OLD_WELCOME.map(function (line) { return mark + line + '\n'; }).join('') + '\n' + HELLO[k]).trim());
    });
    HELLO.SB3 = E.SCRATCH_HELLO;
    var MAIN_NAME = {JAVA8: 'Main.java', JAVA: 'Main.java'};

    var files = {};          // id -> file
    var models = {};         // id -> monaco model
    var tabs = [];           // open file ids, in order
    var active = null;
    var editor = null;
    var expanded = loadJSON('ws-expanded', {});
    var saveTimers = {};
    var dirty = {};
    var runner = W.runnerEnabled ? new E.Runner({}) : null;
    var selected = null;     // the folder new files go to (highlighted); null = the top level
    var langByKey = {};
    W.languages.forEach(function (l) { langByKey[l.key] = l; });
    // Scratch programs are project files (.sb3), kept as base64 text: no code editor for them.
    function isProject(langKey) { return !!(langByKey[langKey] && langByKey[langKey].file); }
    var pane = null;

    function storageGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
    function storageSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } }
    function loadJSON(k, d) { try { return JSON.parse(storageGet(k) || 'null') || d; } catch (e) { return d; } }

    function request(url, body, keepalive) {
        if (W.guest) return guestRequest(url, body);
        var opts = {credentials: 'same-origin', headers: {'X-CSRFToken': cfg.csrf}};
        if (body !== undefined) {
            opts.method = 'POST';
            opts.headers['Content-Type'] = 'application/json';
            opts.body = JSON.stringify(body);
            // A save sent while the page closes must outlive the page (the browser caps it at 64 KB).
            if (keepalive && opts.body.length < 60000) opts.keepalive = true;
        }
        return fetch(url, opts).catch(function () {
            throw new Error(S.offline);
        }).then(function (r) {
            // A signed-out user gets the login page (or a CSRF refusal) instead of JSON.
            var loginPage = r.redirected && r.url.indexOf(W.loginUrl.split('?')[0]) >= 0;
            return r.json().catch(function () {
                var error = loginPage || r.status === 403 ? S.sessionExpired : S.serverError + ' (' + r.status + ')';
                return {ok: false, error: error};
            });
        }).then(function (data) {
            if (!data.ok) throw new Error(data.error || S.error);
            return data;
        });
    }

    /* ---- guests: files live in this browser only; keeping them needs an account ---- */

    var GUEST_KEY = 'cc-guest-files';
    var GUEST_IMPORT_AGE = 3 * 3600 * 1000;

    function guestStore() {
        var data = loadJSON(GUEST_KEY, null);
        if (!data || !data.files) data = {next: 1, files: {}};
        return data;
    }

    function guestRequest(url, body) {
        var data = guestStore();
        var rest = url.slice(api.length);
        var m = /^(\d+)\/(?:(save|rename|delete|move|share)\/)?$/.exec(rest);
        var ext = function (name) { return name.split('.').pop(); };
        var langOf = function (name) {
            var lang = W.languages.filter(function (l) { return l.ext === ext(name); })[0];
            return lang ? lang.key : '';
        };
        var out;
        if (rest === '') {
            out = {ok: true, files: Object.keys(data.files).map(function (id) {
                var f = Object.assign({}, data.files[id]);
                delete f.content;
                return f;
            })};
        } else if (rest === 'new/') {
            var id = data.next++;
            data.files[id] = {id: id, name: body.name, parent: body.parent || null, folder: !!body.folder,
                              language: body.language || (body.folder ? '' : langOf(body.name)),
                              content: body.content || '', stdin: ''};
            out = {ok: true, file: data.files[id]};
        } else if (m && data.files[m[1]]) {
            var f = data.files[m[1]];
            if (!m[2]) out = {ok: true, file: f};
            else if (m[2] === 'save') {
                ['content', 'stdin', 'language'].forEach(function (k) { if (k in body) f[k] = body[k]; });
                out = {ok: true, file: f};
            } else if (m[2] === 'rename') {
                f.name = body.name;
                f.language = langOf(body.name) || f.language;
                out = {ok: true, file: f};
            } else if (m[2] === 'delete') {
                (function drop(id) {
                    Object.keys(data.files).forEach(function (k) { if (data.files[k].parent === id) drop(Number(k)); });
                    delete data.files[id];
                })(f.id);
                out = {ok: true};
            } else if (m[2] === 'move') {
                f.parent = body.parent || null;
                out = {ok: true, file: f};
            }
        }
        if (!out) {
            needAccount();
            return Promise.reject(new Error(S.needAccount));
        }
        data.t = Date.now();
        storageSet(GUEST_KEY, JSON.stringify(data));
        return Promise.resolve(JSON.parse(JSON.stringify(out)));
    }

    function needAccount() {
        var m = modal(S.logIn, '<p class="cc-guest-text"></p><div class="oe-modal-foot"><a class="oe-btn" href="' +
            W.registerUrl + '"></a><a class="oe-btn oe-primary" href="' + W.loginUrl + '"></a></div>');
        m.box.querySelector('.cc-guest-text').textContent = S.needAccount;
        m.box.querySelector('.oe-btn:not(.oe-primary)').textContent = S.register;
        m.box.querySelector('.oe-primary').textContent = S.logIn;
    }

    if (W.guest) {
        // Keeping, sharing and organising files is for signed-in users; writing and running is for everyone.
        document.addEventListener('click', function (e) {
            var hit = e.target.closest('#cc-save, #ws-new-file, #tb-new, #ws-new-folder, #ws-upload, #ws-zip, ' +
                                       '#pj-new, #cc-share');
            if (!hit) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            needAccount();
        }, true);
    }

    // Translated strings come with the gap as %s or, after the template's formatting, as {}.
    function fill(text, value) { return text.replace(/%s|\{\}/, value); }
    // The site's confirmation window; a plain one where the page has none.
    function ask(text, opts) {
        return window.OlympUI ? window.OlympUI.confirm(text, opts) : Promise.resolve(window.confirm(text));
    }

    var statusTimer = null;
    function setStatus(text, sticky) {
        $('#cc-status').textContent = text || '';
        clearTimeout(statusTimer);
        if (text && !sticky) statusTimer = setTimeout(function () { $('#cc-status').textContent = ''; }, 3000);
    }
    function fail(err) {
        setStatus('');
        if (window.OlympUI) window.OlympUI.toast(String(err.message || err), 'error');
        else alert(err.message || err);
    }

    /* ======================= file tree ======================= */

    function children(parentId) {
        return Object.keys(files).map(function (id) { return files[id]; }).filter(function (f) {
            return (f.parent || null) === (parentId || null);
        }).sort(function (a, b) {
            if (a.folder !== b.folder) return a.folder ? -1 : 1;
            return a.name.localeCompare(b.name, 'ru', {numeric: true});
        });
    }

    // A top-level folder is a project; deeper folders are plain folders.
    function icon(file) {
        if (file.folder && !file.parent) return 'fa-cube';
        if (file.folder) return expanded[file.id] ? 'fa-folder-open-o' : 'fa-folder-o';
        return 'fa-file-code-o';
    }

    var tree = $('#ws-tree');

    function render() {
        tree.innerHTML = '';
        var count = Object.keys(files).length;
        if (selected && !files[selected]) selected = null;
        if (!count) tree.innerHTML = '<div class="ws-empty">' + E.escape(S.noFiles) + '</div>';
        (function walk(parentId, depth) {
            children(parentId).forEach(function (f) {
                var row = document.createElement('div');
                row.className = 'ws-item' + (f.id === active ? ' ws-current' : '') +
                    (f.folder && !f.parent ? ' ws-project' : '') + (f.id === selected ? ' ws-sel' : '') +
                    (f.folder && expanded[f.id] ? ' ws-open' : '');
                row.style.paddingLeft = (12 + depth * 14) + 'px';
                row.dataset.id = f.id;
                row.draggable = true;
                row.setAttribute('role', 'treeitem');
                row.innerHTML = '<i class="fa ' + icon(f) + '"></i><span class="ws-name"></span>' +
                    '<button type="button" class="ws-act ws-more"><i class="fa fa-ellipsis-h"></i></button>' +
                    '<button type="button" class="ws-act ws-del"><i class="fa fa-trash-o"></i></button>';
                row.querySelector('.ws-name').textContent = f.name;
                // Touch screens have no right click or reliable double click: the actions get a button.
                row.querySelector('.ws-more').title = S.more;
                row.querySelector('.ws-del').title = S.delete;
                tree.appendChild(row);
                if (f.folder && expanded[f.id]) walk(f.id, depth + 1);
            });
        })(null, 0);
        $('#ws-foot').textContent = S.files + ': ' + count + ' / ' + W.maxFiles;
        renderTabs();
    }

    tree.addEventListener('click', function (e) {
        var row = e.target.closest('.ws-item');
        if (!row || row.querySelector('input')) return;
        var f = files[row.dataset.id];
        if (e.target.closest('.ws-del')) { e.stopPropagation(); remove(f); return; }
        var more = e.target.closest('.ws-more');
        if (more) {
            e.stopPropagation();
            var box = more.getBoundingClientRect();
            showMenu(box.left, box.bottom + 2, f);
            return;
        }
        if (f.folder) {
            // Clicking an open folder that is already highlighted folds it.
            if (selected === f.id || !expanded[f.id]) expanded[f.id] = !expanded[f.id];
            selected = f.id;
            storageSet('ws-expanded', JSON.stringify(expanded));
            render();
        } else {
            openFile(f.id);
        }
    });
    tree.addEventListener('dblclick', function (e) {
        var row = e.target.closest('.ws-item');
        if (e.target.closest('.ws-act')) return;
        if (row) startRename(files[row.dataset.id]);
    });
    tree.addEventListener('contextmenu', function (e) {
        var row = e.target.closest('.ws-item');
        e.preventDefault();
        showMenu(e.clientX, e.clientY, row ? files[row.dataset.id] : null);
    });

    var dragged = null;
    tree.addEventListener('dragstart', function (e) {
        var row = e.target.closest('.ws-item');
        dragged = row ? files[row.dataset.id] : null;
    });
    tree.addEventListener('dragover', function (e) {
        e.preventDefault();
        tree.querySelectorAll('.ws-drop').forEach(function (r) { r.classList.remove('ws-drop'); });
        var row = e.target.closest('.ws-item');
        if (row && files[row.dataset.id].folder) row.classList.add('ws-drop');
    });
    tree.addEventListener('drop', function (e) {
        e.preventDefault();
        tree.querySelectorAll('.ws-drop').forEach(function (r) { r.classList.remove('ws-drop'); });
        var row = e.target.closest('.ws-item');
        var target = row ? files[row.dataset.id] : null;
        var parent = target ? (target.folder ? target.id : target.parent) : null;
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length && !dragged) {
            upload(e.dataTransfer.files, parent);
            return;
        }
        var item = dragged;
        dragged = null;
        if (!item || (item.parent || null) === (parent || null) || item.id === parent) return;
        request(api + item.id + '/move/', {parent: parent}).then(function (data) {
            files[item.id] = Object.assign(files[item.id], data.file);
            if (parent) expanded[parent] = true;
            render();
        }).catch(fail);
    });

    function closeMenu() {
        document.querySelectorAll('.ws-menu').forEach(function (m) { m.remove(); });
    }
    document.addEventListener('click', closeMenu);

    function popup(x, y, items) {
        closeMenu();
        var menu = document.createElement('div');
        menu.className = 'ws-menu';
        items.forEach(function (it) {
            var b = document.createElement('button');
            b.type = 'button';
            b.textContent = it[0];
            if (it[2]) b.className = it[2];
            b.addEventListener('click', function (e) { e.stopPropagation(); closeMenu(); it[1](); });
            menu.appendChild(b);
        });
        document.body.appendChild(menu);
        var rect = menu.getBoundingClientRect();
        menu.style.left = Math.min(x, window.innerWidth - rect.width - 8) + 'px';
        menu.style.top = Math.min(y, window.innerHeight - rect.height - 8) + 'px';
    }

    function showMenu(x, y, file) {
        var folderId = file ? (file.folder ? file.id : file.parent) : null;
        var items = [
            [S.newFile, function () { startCreate(folderId, false); }],
            [S.newFolder, function () { startCreate(folderId, true); }],
            [S.uploadHere, function () { uploadTarget = folderId; $('#ws-upload-input').click(); }]
        ];
        if (file) {
            items.push([S.rename, function () { startRename(file); }]);
            if (file.folder) {
                items.push([S.downloadZip, function () { location.href = W.downloadUrl + '?folder=' + file.id; }]);
            } else {
                items.push([S.download, function () { downloadFile(file.id); }]);
            }
            if (file.parent) items.push([S.moveToRoot, function () {
                request(api + file.id + '/move/', {parent: null}).then(function (d) {
                    files[file.id] = Object.assign(files[file.id], d.file); render();
                }).catch(fail);
            }]);
            items.push([S.delete, function () { remove(file); }, 'ws-danger']);
        }
        popup(x, y, items);
    }

    function nameInput(row, value, onDone) {
        var span = row.querySelector('.ws-name');
        var input = document.createElement('input');
        input.value = value;
        input.className = 'ws-name-input';
        span.replaceWith(input);
        input.focus();
        var dot = value.lastIndexOf('.');
        input.setSelectionRange(0, dot > 0 ? dot : value.length);
        var finished = false;
        function finish(ok) {
            if (finished) return;
            finished = true;
            onDone(ok ? input.value.trim() : null);
        }
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); finish(true); }
            if (e.key === 'Escape') { e.preventDefault(); finish(false); }
            e.stopPropagation();
        });
        input.addEventListener('blur', function () { finish(true); });
        input.addEventListener('click', function (e) { e.stopPropagation(); });
    }

    function currentLanguage() {
        return langSelect.value || storageGet('ws-last-lang') || 'CPP17';
    }

    function mainName(langKey) {
        var lang = langByKey[langKey] || W.languages[0];
        return MAIN_NAME[lang.key] || ('main.' + (lang ? lang.ext : 'txt'));
    }

    function uniqueName(parentId, name, except) {
        var taken = {};
        children(parentId).forEach(function (f) { if (f.id !== except) taken[f.name] = true; });
        if (!taken[name]) return name;
        var dot = name.lastIndexOf('.');
        var base = dot > 0 ? name.slice(0, dot) : name;
        var ext = dot > 0 ? name.slice(dot) : '';
        for (var i = 2; i < 1000; i++) {
            if (!taken[base + i + ext]) return base + i + ext;
        }
        return name;
    }

    function createFile(parentId, name, content, langKey, imported) {
        var body = {parent: parentId, name: name, folder: false};
        if (imported) body.import = true;
        if (langKey) body.language = langKey;
        if (typeof content === 'string') body.content = content;
        return request(api + 'new/', body).then(function (data) {
            files[data.file.id] = data.file;
            if (parentId) expanded[parentId] = true;
            render();
            return data.file;
        });
    }

    function createMain(langKey) {
        var folder = currentFolder();
        return createFile(folder, uniqueName(folder, mainName(langKey)), HELLO[langKey] || '', langKey).then(function (f) {
            return openFile(f.id, f);
        });
    }

    function startCreate(parentId, folder) {
        if (parentId) { expanded[parentId] = true; storageSet('ws-expanded', JSON.stringify(expanded)); }
        render();
        var row = document.createElement('div');
        row.className = 'ws-item';
        var depth = 0;
        for (var p = parentId; p; p = files[p] && files[p].parent) depth++;
        row.style.paddingLeft = (12 + depth * 14) + 'px';
        row.innerHTML = '<i class="fa ' + (folder ? 'fa-folder-o' : 'fa-file-code-o') + '"></i><span class="ws-name"></span>';
        var anchor = parentId ? tree.querySelector('.ws-item[data-id="' + parentId + '"]') : null;
        if (anchor) anchor.after(row); else tree.prepend(row);
        var empty = tree.querySelector('.ws-empty');
        if (empty) empty.remove();
        nameInput(row, uniqueName(parentId, folder ? S.newFolder : mainName(currentLanguage())), function (name) {
            if (!name) { render(); return; }
            if (folder) {
                request(api + 'new/', {parent: parentId, name: name, folder: true}).then(function (data) {
                    files[data.file.id] = data.file;
                    expanded[data.file.id] = true;
                    render();
                }).catch(function (err) { render(); fail(err); });
                return;
            }
            var ext = name.split('.').pop();
            var lang = W.languages.filter(function (l) { return l.ext === ext; })[0];
            var key = lang ? (langByKey[currentLanguage()] && langByKey[currentLanguage()].ext === ext ? currentLanguage() : lang.key) : null;
            createFile(parentId, name, key ? (HELLO[key] || '') : '', key).then(function (f) {
                openFile(f.id, f);
            }).catch(function (err) { render(); fail(err); });
        });
    }

    function applyRename(file, data) {
        files[file.id] = Object.assign(files[file.id], data.file);
        if (models[file.id]) {
            var lang = langByKey[data.file.language];
            window.monaco.editor.setModelLanguage(models[file.id], E.monacoLanguage(lang ? lang.ace : 'text'));
        }
        render();
        if (active === file.id) showFileInfo();
    }

    function startRename(file) {
        var row = tree.querySelector('.ws-item[data-id="' + file.id + '"]');
        if (!row) return;
        nameInput(row, file.name, function (name) {
            if (!name || name === file.name) { render(); return; }
            request(api + file.id + '/rename/', {name: name}).then(function (data) {
                applyRename(file, data);
            }).catch(function (err) { render(); fail(err); });
        });
    }

    function countInside(id) {
        return children(id).reduce(function (n, c) { return n + 1 + countInside(c.id); }, 0);
    }

    function remove(file, done) {
        // A folder takes its contents with it: say how much that is before asking.
        var inside = file.folder ? countInside(file.id) : 0;
        var question = fill(S.deleteConfirm, file.name) + (inside ? '\n' + S.deleteInside + ' ' + inside : '');
        ask(question).then(function (yes) {
            if (yes) drop();
        });
        function drop() {
        request(api + file.id + '/delete/', {}).then(function () {
            var gone = {};
            (function mark(id) {
                gone[id] = true;
                children(id).forEach(function (c) { mark(c.id); });
            })(file.id);
            Object.keys(gone).forEach(function (id) {
                delete files[id];
                if (models[id]) { models[id].dispose(); delete models[id]; }
                var i = tabs.indexOf(Number(id));
                if (i >= 0) tabs.splice(i, 1);
            });
            if (active && gone[active]) activate(tabs.length ? tabs[tabs.length - 1] : null);
            render();
            if (done) done();
        }).catch(fail);
        }
    }

    function currentFolder() {
        return selected && files[selected] ? selected : null;
    }

    $('#ws-new-file').addEventListener('click', function () { startCreate(currentFolder(), false); });
    $('#tb-new').addEventListener('click', function () { startCreate(currentFolder(), false); });
    $('#ws-new-folder').addEventListener('click', function () { startCreate(currentFolder(), true); });
    $('#ws-zip').addEventListener('click', function () {
        location.href = W.downloadUrl + (selected && files[selected] ? '?folder=' + selected : '');
    });

    /* ======================= new project ======================= */

    function modal(title, body) {
        var box = document.createElement('div');
        box.className = 'oe-modal-backdrop';
        box.innerHTML = '<div class="oe-modal" role="dialog"><div class="oe-modal-title"><span></span>' +
            '<button type="button" class="oe-close">×</button></div>' + body + '</div>';
        box.querySelector('.oe-modal-title span').textContent = title;
        box.querySelector('.oe-close').title = S.close;
        function onKey(e) { if (e.key === 'Escape') close(); }
        function close() { box.remove(); document.removeEventListener('keydown', onKey); }
        box.querySelector('.oe-close').onclick = close;
        box.addEventListener('click', function (e) { if (e.target === box) close(); });
        document.addEventListener('keydown', onKey);
        document.body.appendChild(box);
        return {box: box, close: close};
    }

    $('#pj-new').addEventListener('click', function () {
        var n = children(null).filter(function (f) { return f.folder; }).length + 1;
        var m = modal(S.newProject,
            '<label class="oe-row"><span>' + E.escape(S.projectName) + '</span></label>' +
            '<input type="text" class="pj-input" id="pj-title" maxlength="100">' +
            '<label class="oe-row"><span>' + E.escape(S.language) + '</span></label>' +
            '<select class="pj-input" id="pj-lang"></select>' +
            '<div class="oe-modal-foot"><span></span><button type="button" class="oe-btn oe-primary" id="pj-create">' +
            E.escape(S.create) + '</button></div>');
        var title = m.box.querySelector('#pj-title');
        var lang = m.box.querySelector('#pj-lang');
        title.value = uniqueName(null, S.project + ' ' + n);
        W.languages.forEach(function (l) {
            var o = document.createElement('option');
            o.value = l.key;
            o.textContent = l.name;
            lang.appendChild(o);
        });
        lang.value = currentLanguage();
        title.focus();
        title.select();
        function create() {
            var name = title.value.trim();
            if (!name) { title.focus(); return; }
            var key = lang.value;
            storageSet('ws-last-lang', key);
            langSelect.value = key;
            m.box.querySelector('#pj-create').disabled = true;
            request(api + 'new/', {parent: null, name: name, folder: true}).then(function (data) {
                files[data.file.id] = data.file;
                expanded[data.file.id] = true;
                selected = data.file.id;
                storageSet('ws-expanded', JSON.stringify(expanded));
                return createMain(key);
            }).then(function () { m.close(); }).catch(function (err) {
                m.box.querySelector('#pj-create').disabled = false;
                fail(err);
            });
        }
        m.box.querySelector('#pj-create').onclick = create;
        title.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); create(); } });
    });

    /* ---- upload / download ---- */

    var uploadTarget = null;
    $('#ws-upload').addEventListener('click', function () { uploadTarget = currentFolder(); $('#ws-upload-input').click(); });
    $('#ws-upload-input').addEventListener('change', function () {
        upload(this.files, uploadTarget);
        this.value = '';
    });

    function upload(list, parentId) {
        var chain = Promise.resolve();
        var last = null;
        Array.prototype.forEach.call(list, function (file) {
            chain = chain.then(function () {
                if (/\.sb3$/i.test(file.name)) {
                    return E.readProject(file).then(function (data) {
                        return createFile(parentId, uniqueName(parentId, file.name), data, 'SB3');
                    }).then(function (f) { last = f; });
                }
                if (file.size > 65536) {
                    setStatus(fill(S.tooBig, file.name), true);
                    return;
                }
                return file.text().then(function (text) {
                    return createFile(parentId, uniqueName(parentId, file.name), text);
                }).then(function (f) { last = f; });
            });
        });
        chain.then(function () {
            setStatus(S.uploaded);
            if (last && last.language) openFile(last.id, last);
        }).catch(fail);
    }

    function downloadFile(id) {
        var f = files[id];
        var text = models[id] ? models[id].getValue() : f.content;
        var send = function (content) {
            if (isProject(f.language)) { E.downloadProject(f.name, content); return; }
            var a = document.createElement('a');
            a.href = URL.createObjectURL(new Blob([content], {type: 'text/plain;charset=utf-8'}));
            a.download = f.name;
            document.body.appendChild(a);
            a.click();
            setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
        };
        if (typeof text === 'string') send(text);
        else request(api + id + '/').then(function (d) { send(d.file.content); }).catch(fail);
    }
    $('#cc-download').addEventListener('click', function () { if (active) downloadFile(active); });

    /* ======================= tabs and editor ======================= */

    var langSelect = $('#cc-language');
    W.languages.forEach(function (l) {
        var o = document.createElement('option');
        o.value = l.key;
        o.textContent = l.name;
        langSelect.appendChild(o);
    });
    var lastLang = storageGet('ws-last-lang');
    if (lastLang && langByKey[lastLang]) langSelect.value = lastLang;
    else if (langByKey.CPP17) langSelect.value = 'CPP17';

    function path(f) {
        var parts = [f.name];
        for (var p = f.parent; p && files[p]; p = files[p].parent) parts.unshift(files[p].name);
        return parts.join('/');
    }

    function renderTabs() {
        var bar = $('#cc-tabs');
        bar.innerHTML = '';
        tabs.forEach(function (id) {
            var f = files[id];
            if (!f) return;
            var tab = document.createElement('div');
            tab.className = 'gdb-tab' + (id === active ? ' gdb-tab-active' : '');
            tab.dataset.id = id;
            tab.innerHTML = '<span class="gdb-tab-name"></span><span class="gdb-tab-dirty"></span>' +
                '<button type="button" class="gdb-tab-close">×</button>';
            // Two tabs with one name (main.cpp in two projects) show their folder.
            var twin = tabs.some(function (o) { return o !== id && files[o] && files[o].name === f.name; });
            tab.querySelector('.gdb-tab-name').textContent = f.name + (twin && f.parent && files[f.parent] ? ' · ' + files[f.parent].name : '');
            tab.title = path(f);
            tab.querySelector('.gdb-tab-close').title = S.close;
            if (dirty[id]) tab.querySelector('.gdb-tab-dirty').textContent = '●';
            bar.appendChild(tab);
        });
    }

    $('#cc-tabs').addEventListener('click', function (e) {
        var tab = e.target.closest('.gdb-tab');
        if (!tab) return;
        var id = Number(tab.dataset.id);
        if (e.target.classList.contains('gdb-tab-close')) {
            flush(id);
            var i = tabs.indexOf(id);
            tabs.splice(i, 1);
            if (active === id) activate(tabs[Math.min(i, tabs.length - 1)] || null);
            renderTabs();
            storageSet('cc-tabs', JSON.stringify(tabs));
            return;
        }
        activate(id);
    });

    function ensureEditor() {
        if (editor) return Promise.resolve(editor);
        var holder = $('#ws-editor');
        holder.innerHTML = '';
        return E.create(holder, {value: '', onRun: run, onSave: function () { save(); }}).then(function (ed) {
            editor = ed;
            // Code hints exist on this page only.
            ed.editor.updateOptions({tabCompletion: 'on', snippetSuggestions: 'top'});
            if (window.OlympHints) window.OlympHints.register(window.monaco, {neighbours: neighbourTexts});
            pane = new E.ScratchPane(holder, {
                onLoad: function (data) {
                    if (!active || !models[active]) return;
                    models[active].setValue(data);
                    flush(active).then(function () { setStatus(S.uploaded); }).catch(function () {});
                },
                onError: function (message) { setStatus(message, true); }
            });
            return ed;
        });
    }

    // Texts of the other open files of the same folder, for the identifier hints.
    function neighbourTexts(model) {
        var out = [];
        Object.keys(models).forEach(function (id) {
            var f = files[id];
            var cur = files[active];
            if (models[id] !== model && f && cur && (f.parent || null) === (cur.parent || null)) out.push(models[id].getValue());
        });
        return out;
    }

    function attachModel(id, file) {
        var lang = langByKey[file.language];
        var model = window.monaco.editor.createModel(file.content || '', E.monacoLanguage(lang ? lang.ace : 'text'));
        model.onDidChangeContent(function () {
            dirty[id] = true;
            backupSet(id, model.getValue());
            renderTabs();
            clearTimeout(saveTimers[id]);
            saveTimers[id] = setTimeout(function () { flush(id); }, 900);
        });
        models[id] = model;
    }

    function openFile(id, preloaded) {
        id = Number(id);
        if (tabs.indexOf(id) < 0) tabs.push(id);
        storageSet('cc-tabs', JSON.stringify(tabs));
        if (models[id]) { activate(id); return Promise.resolve(); }
        var load = preloaded && 'content' in preloaded ? Promise.resolve({file: preloaded}) : request(api + id + '/');
        return Promise.all([load, ensureEditor()]).then(function (res) {
            files[id] = Object.assign(files[id] || {}, res[0].file);
            if (!models[id]) {
                attachModel(id, files[id]);
                restoreBackup(id);
            }
            activate(id);
        }).catch(fail);
    }

    // Text that never reached the server goes back into the editor and is saved now,
    // unless the file has changed on the server since (then the server copy wins).
    function restoreBackup(id) {
        var b = backupGet(id);
        if (!b || typeof b.text !== 'string') return;
        var server = files[id].content || '';
        if (b.text === server || b.base !== server) { backupDrop(id); return; }
        models[id].setValue(b.text);
        flush(id).then(function () { setStatus(S.restored); }).catch(function () {});
    }

    var fileButtons = ['#cc-run', '#cc-format', '#cc-share', '#cc-download', '#cc-save'];

    function activate(id) {
        active = id;
        storageSet('ws-open', id || '');
        if (id && files[id]) {
            selected = files[id].parent || null;
            // The path to the open file is unfolded.
            for (var p = files[id].parent; p && files[p]; p = files[p].parent) expanded[p] = true;
        }
        if (!editor) { render(); return; }
        if (!id) {
            pane.hide();
            editor.editor.setModel(null);
            fileButtons.forEach(function (s) { if ($(s)) $(s).disabled = true; });
            $('#ws-stdin').disabled = true;
            render();
            return;
        }
        editor.editor.setModel(models[id]);
        if (isProject(files[id].language)) pane.show(models[id].getValue(), files[id].name);
        else { pane.hide(); editor.focus(); }
        fileButtons.forEach(function (s) { if ($(s)) $(s).disabled = !W.runnerEnabled && (s === '#cc-run' || s === '#cc-format'); });
        langSelect.disabled = false;
        $('#ws-stdin').disabled = false;
        $('#ws-stdin').value = files[id].stdin || '';
        showFileInfo();
        render();
    }

    function showFileInfo() {
        var f = files[active];
        if (!f) return;
        if (f.language) langSelect.value = f.language;
        $('#cc-args').value = storageGet('cc-args:' + active) || '';
    }

    /* Unsaved text is also kept in this browser until the server has it, so that a lost
     * connection, an expired login or a closed tab does not lose the code. */
    var BACKUP = 'cc-unsaved:' + (W.guest ? 'guest' : W.user) + ':';
    function backupSet(id, text) {
        if (W.guest || isProject(files[id] && files[id].language)) return;
        // base: what the server should hold now; if it holds something else later, it changed elsewhere.
        var base = id in sent ? sent[id] : (files[id] && files[id].content) || '';
        storageSet(BACKUP + id, JSON.stringify({text: text, base: base}));
    }
    function backupGet(id) { return W.guest ? null : loadJSON(BACKUP + id, null); }
    function backupDrop(id) { try { localStorage.removeItem(BACKUP + id); } catch (e) { /* ignore */ } }

    var saving = {};         // id -> the save in flight; saves of one file go one after another
    var sent = {};           // id -> the text of the last save sent
    var retryTimers = {};

    function flush(id, keepalive) {
        clearTimeout(saveTimers[id]);
        clearTimeout(retryTimers[id]);
        if (!id || !dirty[id] || !models[id]) return saving[id] || Promise.resolve();
        var content = models[id].getValue();
        dirty[id] = false;
        renderTabs();
        sent[id] = content;
        var previous = saving[id] || Promise.resolve();
        var send = function () { return request(api + id + '/save/', {content: content}, keepalive); };
        // When the page is closing there is no time to wait for the previous save.
        var done = (keepalive ? send() : previous.catch(function () {}).then(send)).then(function () {
            if (files[id]) files[id].content = content;
            if (!models[id] || models[id].getValue() === content) backupDrop(id);
            if ($('#cc-status').textContent.indexOf(S.notSaved) === 0) setStatus('');
        }).catch(function (err) {
            if (sent[id] === content) sent[id] = (files[id] && files[id].content) || '';
            if (models[id]) {
                dirty[id] = models[id].getValue() !== (files[id] && files[id].content);
                if (dirty[id]) backupSet(id, models[id].getValue());
            }
            renderTabs();
            setStatus(S.notSaved + ': ' + err.message, true);
            // Try again later; meanwhile the text is safe in the browser.
            if (dirty[id] && err.message !== S.sessionExpired) {
                retryTimers[id] = setTimeout(function () { flush(id).catch(function () {}); }, 15000);
            }
            throw err;
        });
        saving[id] = done;
        done.catch(function () {}).then(function () { if (saving[id] === done) delete saving[id]; });
        return done;
    }

    function flushAll() {
        return Promise.all(tabs.map(function (id) { return flush(id).catch(function () {}); }));
    }

    function save() {
        if (W.guest) { needAccount(); return; }
        if (!active) return;
        flush(active).then(function () { setStatus(S.saved); }).catch(function () {});
    }
    $('#cc-save').addEventListener('click', save);

    function isTemplate(text) {
        var t = (text || '').trim();
        if (!t) return true;
        return PLAIN_HELLO.indexOf(t) >= 0 ||
            Object.keys(HELLO).some(function (k) { return HELLO[k].trim() === t; });
    }

    /* Switching the language: an untouched Hello World becomes Hello World in the new
     * language (and main.cpp becomes main.py), otherwise only the highlighting changes. */
    langSelect.addEventListener('change', function () {
        var key = langSelect.value;
        storageSet('ws-last-lang', key);
        if (!active) { createMain(key).catch(fail); return; }
        var id = active;
        var file = files[id];
        var lang = langByKey[key];
        var model = models[id];
        // Code does not turn into a Scratch project or back: a new main file is made instead.
        if ((isProject(key) || isProject(file.language)) && model && !isTemplate(model.getValue())) {
            createMain(key).catch(fail);
            return;
        }
        // Run right after the switch already uses the new language, without waiting for the save.
        file.language = key;
        if (model && isTemplate(model.getValue())) {
            model.setValue(HELLO[key] || '');
            var name = uniqueName(file.parent, mainName(key), id);
            if (name !== file.name) {
                flush(id).then(function () {
                    return request(api + id + '/rename/', {name: name});
                }).then(function (data) {
                    applyRename(file, data);
                    return request(api + id + '/save/', {language: key});
                }).then(function (d) {
                    files[id].language = d.file.language;
                    if (active === id) activate(id);
                }).catch(fail);
                return;
            }
        }
        if (model && lang) window.monaco.editor.setModelLanguage(model, E.monacoLanguage(lang.ace));
        request(api + id + '/save/', {language: key}).then(function (d) {
            files[id].language = d.file.language;
            if (active === id) activate(id);
        }).catch(fail);
    });

    $('#cc-args').addEventListener('input', function () { if (active) storageSet('cc-args:' + active, this.value); });

    var stdinTimer = null;
    $('#ws-stdin').addEventListener('input', function () {
        if (!active) return;
        var id = active;
        var value = $('#ws-stdin').value;
        clearTimeout(stdinTimer);
        stdinTimer = setTimeout(function () {
            request(api + id + '/save/', {stdin: value}).then(function () { files[id].stdin = value; }).catch(fail);
        }, 900);
    });

    $('#cc-settings').addEventListener('click', E.openSettings);

    /* ---- beautify ---- */

    $('#cc-format').addEventListener('click', function () {
        if (!active || !runner) return;
        var f = files[active];
        var model = models[active];
        runner.getToken().then(function (token) {
            return fetch(runner.url + '/format', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({token: token, language: f.language, source: model.getValue(),
                                      indent: model.getOptions().tabSize})
            }).then(function (r) { return r.json(); });
        }).then(function (res) {
            if (res.status === 'ok') {
                editor.editor.pushUndoStop();
                editor.editor.executeEdits('format', [{range: model.getFullModelRange(), text: res.source}]);
                editor.editor.pushUndoStop();
                setStatus(S.formatted);
            } else if (res.status === 'unsupported') {
                var action = editor.editor.getAction('editor.action.formatDocument');
                if (action && action.isSupported()) action.run();
                else setStatus(S.noFormat);
            } else {
                setStatus(res.message || S.error);
            }
        }).catch(fail);
    });

    /* ---- share ---- */

    if ($('#cc-share')) $('#cc-share').addEventListener('click', function () {
        if (!active) return;
        var file = files[active];
        flush(active).then(function () {
            return request(api + file.id + '/share/', {on: true});
        }).then(function (d) {
            files[file.id] = Object.assign(files[file.id], d.file);
            var link = W.shareBase + d.file.share_key + '/';
            if (navigator.clipboard) navigator.clipboard.writeText(link).catch(function () {});
            // The link in the site's window, selected: copied already, and easy to copy by hand.
            if (window.OlympUI) window.OlympUI.ask(S.shareCopied, {value: link, readonly: true});
        }).catch(fail);
    });

    /* ======================= console ======================= */

    var term = null;
    var fit = null;
    function termTheme() { return E.terminalTheme(); }
    function refit() { if (fit) setTimeout(function () { try { fit.fit(); } catch (e) { /* hidden */ } }, 0); }
    if (window.Terminal) {
        term = new window.Terminal({
            fontFamily: "'JetBrains Mono', Consolas, 'Courier New', monospace",
            fontSize: 14, convertEol: true, cursorBlink: true, scrollback: 5000, theme: termTheme()
        });
        fit = new window.FitAddon.FitAddon();
        term.loadAddon(fit);
        term.open($('#cc-terminal'));
        refit();
        window.addEventListener('resize', refit);
        var paint = function () { $('.gdb-console-body').style.background = termTheme().background; };
        paint();
        document.addEventListener('olymp-terminal-theme', function () { term.options.theme = termTheme(); paint(); });
    }

    var session = null;     // {socket, line}

    function termPrint(text, style) {
        if (!term) return;
        var codes = {dim: '\x1b[2m', red: '\x1b[31m', green: '\x1b[32m', yellow: '\x1b[33m', bold: '\x1b[1m'};
        term.write((style ? codes[style] : '') + text + (style ? '\x1b[0m' : ''));
    }
    function nl(text) { return String(text || '').replace(/\r?\n/g, '\r\n'); }

    if (term) term.onData(function (data) {
        if (!session || !session.running) return;
        for (var i = 0; i < data.length; i++) {
            var ch = data[i];
            if (ch === '\r' || ch === '\n') {
                term.write('\r\n');
                sendInput(session.line + '\n');
                session.line = '';
            } else if (ch === '\x7f' || ch === '\b') {
                if (session.line.length) {
                    session.line = Array.from(session.line).slice(0, -1).join('');
                    term.write('\b \b');
                }
            } else if (ch === '\x03') {
                term.write('^C\r\n');
                stop();
                return;
            } else if (ch === '\x04') {
                if (session.line) { sendInput(session.line); session.line = ''; }
                send({type: 'eof'});
            } else if (ch === '\x1b') {
                // Arrow keys and other escape sequences are ignored.
                var m = /^\x1b\[[0-9;]*[A-Za-z~]/.exec(data.slice(i));
                if (m) i += m[0].length - 1;
            } else if (ch >= ' ' || ch === '\t') {
                session.line += ch;
                term.write(ch);
            }
        }
    });

    function send(message) {
        if (session && session.socket.readyState === 1) session.socket.send(JSON.stringify(message));
    }
    function sendInput(text) { send({type: 'in', data: text}); }

    function setRunning(on) {
        $('#cc-run').disabled = on || !active;
        $('#cc-stop').disabled = !on;
    }

    function javaClassFile(source) {
        var code = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/"(?:\\.|[^"\\\n])*"/g, '""')
            .replace(/\/\/[^\n]*/g, '');
        var m = /\bpublic\s+(?:(?:abstract|final|strictfp)\s+)*class\s+([\w$]+)/.exec(code);
        return m ? m[1] + '.java' : null;
    }

    var ENTRY = [[/^(CPP|C$)/, /\bmain\s*\(/], [/^JAVA/, /\bstatic\s+void\s+main\s*\(/],
                 [/^(CSHARP|MONOCS)/, /\bstatic\s+(?:void|int|async\s+Task)\s+Main\s*\(/],
                 [/^GO/, /^func\s+main\s*\(/m], [/^KOTLIN/, /\bfun\s+main\s*\(/], [/^RUST/, /\bfn\s+main\s*\(/]];
    function hasEntry(text, language) {
        var hit = ENTRY.filter(function (e) { return e[0].test(language || ''); })[0];
        return !!hit && hit[1].test(text || '');
    }

    function siblingFiles() {
        var main = files[active];
        if (isProject(main.language)) return Promise.resolve({});
        // Java saves the program as <its public class>.java; a neighbour with that name would replace it.
        var javaMain = /^JAVA/.test(main.language || '') && javaClassFile(models[active].getValue());
        var others = children(main.parent).filter(function (f) {
            return !f.folder && f.id !== main.id && f.name !== javaMain && !isProject(f.language);
        });
        return Promise.all(others.map(function (f) {
            if (models[f.id]) return Promise.resolve([f.name, models[f.id].getValue()]);
            if (typeof f.content === 'string') return Promise.resolve([f.name, f.content]);
            return request(api + f.id + '/').then(function (d) {
                files[f.id] = Object.assign(files[f.id], d.file);
                return [f.name, d.file.content];
            });
        })).then(function (pairs) {
            var out = {};
            // A second program in the folder (its own main) is not part of this one: two mains do not link.
            var mine = hasEntry(models[active].getValue(), main.language);
            pairs.forEach(function (p, i) {
                if (mine && others[i].language === main.language && hasEntry(p[1], main.language)) return;
                out[p[0]] = p[1];
            });
            return out;
        });
    }

    function parseArgs(text) {
        var out = [];
        var re = /"([^"]*)"|'([^']*)'|(\S+)/g;
        var m;
        while ((m = re.exec(text))) out.push(m[1] !== undefined ? m[1] : m[2] !== undefined ? m[2] : m[3]);
        return out;
    }

    function mode() {
        return document.querySelector('input[name=cc-mode]:checked').value;
    }

    function run() {
        if (!runner || !active || (session && session.running)) return;
        var file = files[active];
        if (!file.language) { alert(S.pickLanguage); return; }
        var source = models[active].getValue();
        if (isProject(file.language) && !source) { setStatus(E.T.scratchEmpty, true); return; }
        var args = parseArgs($('#cc-args').value);
        flushAll();
        openConsole();
        if (term) { term.reset(); }
        siblingFiles().then(function (extra) {
            // What goes to the runner besides the open file: the other files of its folder.
            var names = Object.keys(extra);
            if (names.length) termPrint(file.name + ' + ' + names.join(', ') + '\r\n', 'dim');
            if (mode() === 'text') return runPrepared(file, source, extra, args);
            return runInteractive(file, source, extra, args);
        }).catch(fail);
    }

    function verdictText(verdict, wall) {
        return {TLE: wall ? S.tleWait : S.tle, MLE: S.mle, OLE: S.ole, RTE: S.rte}[verdict] || verdict;
    }

    function printExit(verdict, code, time, memory, wall) {
        var tail = ' (' + (time || 0).toFixed(2) + ' ' + S.sec + ', ' + Math.round((memory || 0) / 1024) + ' ' + S.mb + ')';
        if (verdict && verdict !== 'OK' && !(verdict === 'RTE' && code)) {
            termPrint('\r\n...' + verdictText(verdict, wall) + '\r\n', 'red');
        }
        termPrint('\r\n...' + S.finished + ' ' + (code || 0), code ? 'red' : 'green');
        termPrint(tail + '\r\n', 'dim');
    }

    function runPrepared(file, source, extra, args) {
        setRunning(true);
        termPrint(S.running + '\r\n', 'dim');
        runner.run(file.language, source, $('#ws-stdin').value, function () {
            termPrint(S.queued + '\r\n', 'dim');
        }, {main: file.name, files: extra, args: args}).then(function (r) {
            if (term) term.reset();
            if (r.status === 'compile_error') {
                termPrint(S.compileError + '\r\n', 'red');
                termPrint(nl(r.compile_output));
            } else if (r.status !== 'ok') {
                termPrint(nl(r.message || S.error) + '\r\n', 'red');
            } else {
                termPrint(nl(r.stdout));
                if (r.stderr) termPrint(nl(r.stderr), 'red');
                printExit(r.verdict, r.exit_code, r.time, r.memory, false);
            }
        }).catch(function (err) {
            termPrint(nl(err.message || S.network) + '\r\n', 'red');
        }).then(function () { setRunning(false); });
    }

    function runInteractive(file, source, extra, args) {
        refit();
        setRunning(true);
        runner.getToken().then(function (token) {
            var socket = new E.TerminalSocket(runner);
            session = {socket: socket, line: '', running: true, started: Date.now()};
            var current = session;
            socket.onopen = function () {
                socket.send(JSON.stringify({token: token, language: file.language, source: source,
                                            main: file.name, files: extra, args: args}));
            };
            socket.onmessage = function (event) {
                var m = JSON.parse(event.data);
                if (m.type === 'status') {
                    termPrint((m.text === 'queued' ? S.queued : S.compiling) + '\r\n', 'dim');
                } else if (m.type === 'compile_error') {
                    termPrint(S.compileError + '\r\n', 'red');
                    termPrint(nl(m.output));
                } else if (m.type === 'started') {
                    if (term) term.reset();
                    var warning = E.compileWarning(m.warning);
                    if (warning.trim()) termPrint(nl(warning), 'yellow');
                    if (term) term.focus();
                } else if (m.type === 'out') termPrint(m.data);
                else if (m.type === 'err') termPrint(m.data, 'red');
                else if (m.type === 'exit') printExit(m.verdict, m.exit_code, m.time, m.memory, m.wall);
            };
            socket.onerror = function () { termPrint('\r\n' + S.network + '\r\n', 'red'); };
            socket.onclose = function () {
                current.running = false;
                if (session === current) session = null;
                setRunning(false);
            };
        }).catch(function (err) {
            termPrint('\r\n' + nl(err.message || S.network) + '\r\n', 'red');
            setRunning(false);
        });
    }

    function stop() {
        if (!session) return;
        send({type: 'kill'});
        var s = session;
        setTimeout(function () { try { s.socket.close(); } catch (e) { /* ignore */ } }, 500);
    }

    $('#cc-run').addEventListener('click', run);
    $('#cc-stop').addEventListener('click', stop);
    $('#cc-clear').addEventListener('click', function () { if (term) term.reset(); });

    function setMode(value) {
        // The interactive console is for signed-in users; guests type the input in advance.
        var forced = W.guest && value !== 'text';
        if (forced) value = 'text';
        var radio = document.querySelector('input[name=cc-mode][value="' + value + '"]');
        if (radio) radio.checked = true;
        if (!forced) storageSet('cc-mode', value);
        $('#ws-stdin').hidden = value !== 'text';
        refit();
    }
    document.querySelectorAll('input[name=cc-mode]').forEach(function (r) {
        r.addEventListener('change', function () { setMode(mode()); });
    });
    setMode(storageGet('cc-mode') || 'terminal');

    $('#cc-run-menu').addEventListener('click', function (e) {
        e.stopPropagation();
        var rect = this.getBoundingClientRect();
        popup(rect.left, rect.bottom + 4, [
            [S.runInteractive, function () { if (W.guest) { needAccount(); return; } setMode('terminal'); run(); }],
            [S.runText, function () { setMode('text'); run(); }]
        ]);
    });

    /* ---- sidebar: hide and show ---- */

    function setNav(hidden) {
        $('#cc').classList.toggle('gdb-nav-hidden', hidden);
        $('#gdb-collapse i').className = 'fa ' + (hidden ? 'fa-chevron-right' : 'fa-chevron-left');
        $('#gdb-collapse').title = hidden ? S.expand : S.collapse;
        storageSet('cc-nav-hidden', hidden ? '1' : '');
        refit();
        if (editor) editor.editor.layout();
    }
    $('#gdb-collapse').addEventListener('click', function () { setNav(!$('#cc').classList.contains('gdb-nav-hidden')); });
    setNav(storageGet('cc-nav-hidden') === '1');

    /* ---- console panel: resize, collapse, expand ---- */

    var panel = $('#ws-panel');
    var main = document.querySelector('.gdb-main');
    var h = storageGet('ws-panel-h');
    if (h) panel.style.flexBasis = h + 'px';

    function openConsole() {
        if (panel.classList.contains('gdb-collapsed')) toggleCollapse();
    }
    function toggleCollapse() {
        var collapsed = panel.classList.toggle('gdb-collapsed');
        main.classList.remove('gdb-console-max');
        $('#cc-toggle').title = collapsed ? S.expand : S.collapse;
        $('#cc-toggle i').className = 'fa ' + (collapsed ? 'fa-chevron-up' : 'fa-chevron-down');
        refit();
    }
    $('#cc-toggle').title = S.collapse;
    $('#cc-toggle').addEventListener('click', toggleCollapse);
    $('#cc-maximize').addEventListener('click', function () {
        panel.classList.remove('gdb-collapsed');
        var max = main.classList.toggle('gdb-console-max');
        $('#cc-maximize i').className = 'fa ' + (max ? 'fa-compress' : 'fa-expand');
        $('#cc-maximize').title = max ? S.collapse : S.expand;
        refit();
    });
    $('#cc-maximize').title = S.expand;

    $('#ws-hsplit').addEventListener('pointerdown', function (e) {
        e.preventDefault();
        var handle = e.target;
        handle.classList.add('gdb-dragging');
        panel.classList.remove('gdb-collapsed');
        main.classList.remove('gdb-console-max');
        function move(ev) {
            var work = main.getBoundingClientRect();
            var height = Math.min(Math.max(work.bottom - ev.clientY, 90), work.height - 160);
            panel.style.flexBasis = height + 'px';
            storageSet('ws-panel-h', Math.round(height));
            refit();
        }
        function up() {
            handle.classList.remove('gdb-dragging');
            document.removeEventListener('pointermove', move);
            document.removeEventListener('pointerup', up);
        }
        document.addEventListener('pointermove', move);
        document.addEventListener('pointerup', up);
    });

    /* ---- phones: side drawer and the overflow menu of the toolbar ---- */

    var cc = $('#cc');
    function closeMobile() { cc.classList.remove('gdb-drawer', 'gdb-more-open'); }
    $('#gdb-menu').addEventListener('click', function () {
        cc.classList.remove('gdb-more-open');
        cc.classList.toggle('gdb-drawer');
    });
    $('#gdb-more-btn').addEventListener('click', function (e) {
        e.stopPropagation();
        cc.classList.remove('gdb-drawer');
        cc.classList.toggle('gdb-more-open');
    });
    document.addEventListener('click', function (e) {
        if (!e.target.closest('#gdb-more')) cc.classList.remove('gdb-more-open');
    });
    $('#gdb-backdrop').addEventListener('click', closeMobile);
    $('#gdb-more').addEventListener('click', function (e) {
        if (e.target.closest('button')) cc.classList.remove('gdb-more-open');
    });
    // Opening a file or a project dialog from the drawer hides the drawer.
    document.querySelector('.gdb-nav').addEventListener('click', function (e) {
        if (e.target.closest('.gdb-links button') || (e.target.closest('.ws-item') && !e.target.closest('.ws-del, input'))) {
            var item = e.target.closest('.ws-item');
            if (item && files[item.dataset.id] && files[item.dataset.id].folder) return;
            cc.classList.remove('gdb-drawer');
        }
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeMobile(); });

    // Interface language: save the files, switch, and reload the page.
    $('.gdb-lang').addEventListener('submit', function (e) {
        e.preventDefault();
        var form = this;
        var data = new FormData(form);
        if (e.submitter) data.append('language', e.submitter.value);
        flushAll().then(function () {
            return fetch(form.action, {method: 'POST', body: data, credentials: 'same-origin'});
        }).then(function () { location.reload(); });
    });

    // Closing or leaving the page: the saves are sent so that they outlive it. Phones often
    // close a hidden tab without beforeunload, so a hidden page saves too.
    function flushNow() {
        Object.keys(dirty).forEach(function (id) {
            if (dirty[id]) flush(Number(id), true).catch(function () {});
        });
    }
    window.addEventListener('beforeunload', function (e) {
        var pending = Object.keys(dirty).some(function (k) { return dirty[k]; });
        if (pending) { flushNow(); e.preventDefault(); e.returnValue = ''; }
    });
    window.addEventListener('pagehide', flushNow);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'hidden') flushNow();
    });

    document.addEventListener('keydown', function (e) {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !(editor && editor.editor.hasTextFocus())) {
            e.preventDefault();
            run();
        }
        if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) {
            e.preventDefault();
            save();
        }
    });

    /* ---- start: reopen the last tabs, or make main.cpp on the first visit ---- */

    /* Code written before signing in lives in this browser; after signing in it is offered
     * for the account, and the browser copy is removed once it is saved there. */
    function importGuestFiles() {
        if (W.guest) return Promise.resolve();
        var store = loadJSON(GUEST_KEY, null);
        var list = store && store.files ? Object.keys(store.files).map(function (k) { return store.files[k]; }) : [];
        list = list.filter(function (f) { return !f.folder && !isTemplate(f.content); });
        var drop = function () { try { localStorage.removeItem(GUEST_KEY); } catch (e) { /* ignore */ } };
        // Only code written in the last hours is offered: on a shared computer older code is
        // most likely someone else's.
        if (store && !(store.t > Date.now() - GUEST_IMPORT_AGE)) list = [];
        if (!list.length) { if (store) drop(); return Promise.resolve(); }
        var names = list.map(function (f) { return f.name; }).join(', ');
        // Taken out of the browser before saving, so that a reload in the middle does not save twice;
        // put back if the saving fails.
        return ask(fill(S.guestImport, names), {danger: false}).then(function (yes) {
        drop();
        if (!yes) return;
        var restore = function () { storageSet(GUEST_KEY, JSON.stringify(store)); };
        var made = [];
        var chain = Promise.resolve();
        list.forEach(function (f) {
            chain = chain.then(function () {
                return createFile(null, uniqueName(null, f.name), f.content || '', f.language || null, true);
            }).then(function (file) {
                made.push(file.id);
                if (f.stdin) return request(api + file.id + '/save/', {stdin: f.stdin});
            });
        });
        return chain.then(function () {
            storageSet('cc-tabs', JSON.stringify(made));
            storageSet('ws-open', made[made.length - 1] || '');
            setStatus(S.guestImported);
        }).catch(function (err) {
            // What is already in the account is not offered again.
            made.forEach(function () { list.shift(); });
            store.files = {};
            list.forEach(function (f) { store.files[f.id] = f; });
            restore();
            fail(err);
        });
        });
    }

    request(api).then(function (data) {
        data.files.forEach(function (f) { files[f.id] = f; });
        render();
        return importGuestFiles();
    }).then(function () {
        render();
        var saved = loadJSON('cc-tabs', []).filter(function (id) { return files[id] && !files[id].folder; });
        var last = Number(storageGet('ws-open'));
        if (!saved.length && last && files[last] && !files[last].folder) saved = [last];
        if (!saved.length) {
            var first = children(null).filter(function (f) { return !f.folder; })[0];
            if (first) saved = [first.id];
        }
        if (!saved.length) return createMain(currentLanguage());
        var chain = Promise.resolve();
        saved.forEach(function (id) { chain = chain.then(function () { return openFile(id); }); });
        return chain.then(function () { if (last && models[last]) activate(last); });
    }).catch(fail);
});
