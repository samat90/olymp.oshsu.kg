/* PyLand: saving, sharing and publishing of the projects of the workshop. */
(function (root) {
    'use strict';

    function $(id) { return document.getElementById(id); }

    root.PYLAND_WORKSHOP = function (api) {
        var page = api.page, s = page.strings, project = page.project;
        var hero = $('pl-hero'), background = $('pl-background');
        hero.value = project.hero;
        background.value = project.background;
        hero.addEventListener('change', api.reset);
        background.addEventListener('change', api.reset);

        var example = $('pl-example');
        if (example && root.PyLand.examples) {
            root.PyLand.examples.EXAMPLES.forEach(function (item, i) {
                var option = document.createElement('option');
                option.value = String(i);
                option.textContent = item.title;
                example.appendChild(option);
            });
            example.addEventListener('change', function () {
                var item = root.PyLand.examples.EXAMPLES[+example.value];
                example.value = '';
                if (!item) return;
                var code = api.editor.getCode().trim();
                var ask = !code || code === s.starter.trim() ? Promise.resolve(true)
                    : root.OlympUI ? root.OlympUI.confirm(s.confirmExample) : Promise.resolve(root.confirm(s.confirmExample));
                ask.then(function (yes) {
                    if (!yes) return;
                    api.editor.setCode(item.code);
                    api.reset();
                });
            });
        }

        function link() {
            return location.origin + page.projectUrl.replace('KEY', project.key);
        }

        function copy() {
            var input = $('pl-link');
            input.value = link();
            input.hidden = false;
            input.select();
            var done = function () { api.say(s.copied, 'good'); };
            if (navigator.clipboard && root.isSecureContext) {
                navigator.clipboard.writeText(input.value).then(done, function () { /* the field stays selected */ });
            } else if (document.execCommand('copy')) {
                done();
            }
        }

        var share = $('pl-share');
        if (share) {
            share.hidden = !project.key;
            share.addEventListener('click', copy);
        }

        var save = $('pl-save');
        if (save) {
            save.addEventListener('click', function () {
                save.disabled = true;
                var code = api.editor.getCode();
                api.send(page.saveUrl, {
                    key: project.mine ? project.key : '', title: $('pl-title').value, code: code,
                    hero: hero.value, background: background.value, public: $('pl-public').checked
                }).then(function (data) {
                    save.disabled = false;
                    if (!data.ok) {
                        api.say(data.error || s.notSaved, 'bad');
                        return;
                    }
                    var created = !project.mine || !project.key;
                    project.key = data.key;
                    project.mine = true;
                    project.version = data.version;
                    page.readOnly = false;
                    api.saved(code);
                    if (created && root.history.replaceState) {
                        root.history.replaceState(null, '', page.projectUrl.replace('KEY', data.key));
                    }
                    if (share) share.hidden = false;
                    api.say(s.saved, 'good');
                }).catch(function () {
                    save.disabled = false;
                    api.say(s.notSaved, 'bad');
                });
            });
        }

        var hide = $('pl-moderate');
        if (hide) {
            hide.addEventListener('click', function () {
                api.send(page.moderateUrl, {hidden: !project.hidden}).then(function (data) {
                    if (data.ok) location.reload();
                });
            });
        }
        var remove = $('pl-delete');
        if (remove) {
            remove.addEventListener('click', function () {
                var ask = root.OlympUI ? root.OlympUI.confirm(s.confirmDelete) : Promise.resolve(root.confirm(s.confirmDelete));
                ask.then(function (yes) {
                    if (!yes) return;
                    api.send(page.deleteUrl, {}).then(function (data) {
                        if (data.ok) location.href = page.myUrl;
                    });
                });
            });
        }
    };
})(this);
