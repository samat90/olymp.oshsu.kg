/* Builder of a form (section «Формы») and of the question bank: one column of cards, as in Google Forms.
   The card being edited opens in place; the others show how the question looks. Every change is saved by itself
   through the quiz editor API (judge/views/quiz_editor.py), the title and the description of the form through
   judge.views.exam.meta_api. */
(function () {
    'use strict';
    var L = window.FB_L || function (s) { return s; };
    var C = window.FORM_BUILDER;
    if (!C) return;

    function ask(text) {
        return window.OlympUI ? window.OlympUI.confirm(text) : Promise.resolve(window.confirm(text));
    }
    function askIf(needed, text, then) {
        if (!needed) { then(); return; }
        ask(text).then(function (yes) { if (yes) then(); });
    }

    // The same limits as judge/utils/quiz_import.py (FORM_OPTION_LIMITS): a form has longer lists than a game.
    var OPTION_LIMITS = {single: [2, 30], truefalse: [2, 2], multi: [2, 30], order: [3, 12], code: [2, 4],
        poll: [2, 30], dropdown: [2, 50]};
    var NEW_OPTIONS = {single: 3, multi: 3, order: 4, poll: 3, code: 4, dropdown: 3};
    var DATA_DEFAULTS = {
        word: {word: ''}, text: {answers: [], tolerance: 0}, code: {input: false},
        slider: {min: 0, max: 100, step: 1, answer: 50, tolerance: 5, unit: ''}, pin: {x: 50, y: 50, r: 10},
        match: {pairs: [['', ''], ['', ''], ['', '']]}, fill: {template: ''}, number: {answer: 0, tolerance: 0, unit: ''},
        scale: {min: 1, max: 5, left: '', right: ''}, grid: {rows: ['', ''], cols: ['', '', ''], multi: false},
        file: {kind: 'any', size: 10}, section: {title: ''}
    };
    var MAX_PAIRS = 8, MAX_CRITERIA = 8, MAX_PARAMS = 6, MAX_GRID = 12;
    var SAVE_DELAY = 800;
    var TYPES = {};
    C.types.forEach(function (t) { TYPES[t.code] = t; });

    var questions = C.questions;
    var graded = !!C.graded;
    var currentId = null;
    var pending = 0;
    var failed = '';
    var $ = function (sel, root) { return (root || document).querySelector(sel); };
    var list = $('#fb-list');

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }

    function el(tag, attrs, children) {
        var node = document.createElement(tag);
        if (attrs) {
            Object.keys(attrs).forEach(function (k) {
                var v = attrs[k];
                if (v == null || v === false) return;
                if (k === 'class') node.className = v;
                else if (k === 'html') node.innerHTML = v;
                else if (k === 'text') node.textContent = v;
                else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
                else if (k in node && k !== 'list' && k !== 'type' && k !== 'spellcheck' && k.indexOf('-') < 0) node[k] = v;
                else node.setAttribute(k, v === true ? '' : v);
            });
        }
        (children || []).forEach(function (c) {
            if (c == null || c === false) return;
            node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
        });
        return node;
    }

    function icon(name) { return el('i', {'class': 'fa ' + name, 'aria-hidden': 'true'}); }

    function csrf() {
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : C.csrf;
    }

    /* ---------------- network ---------------- */

    function request(url, opts) {
        opts = opts || {};
        var init = {method: 'GET', credentials: 'same-origin', headers: {'X-CSRFToken': csrf()}};
        if (opts.json !== undefined) {
            init.method = 'POST';
            init.headers['Content-Type'] = 'application/json';
            init.body = JSON.stringify(opts.json);
        } else if (opts.form) {
            init.method = 'POST';
            init.body = opts.form;
        } else if (opts.post) {
            init.method = 'POST';
        }
        return fetch(url, init).then(function (r) {
            return r.json().catch(function () { return {error: L('Ошибка сервера') + ' (' + r.status + ')'}; }).then(function (data) {
                if (!r.ok || data.error) {
                    var err = new Error(data.error || L('Ошибка сервера') + ' (' + r.status + ')');
                    err.field = data.field || '';
                    throw err;
                }
                return data;
            });
        }, function () {
            throw new Error(L('Нет связи с сервером'));
        });
    }

    function api(path, opts) { return request(C.urls.api + path, opts); }

    function setStatus() {
        var box = $('#fb-status');
        box.className = 'fb-status';
        if (failed) {
            box.textContent = L('Ошибка: ') + failed;
            box.classList.add('fb-err');
        } else if (pending > 0) {
            box.textContent = L('Сохраняю…');
        } else {
            box.textContent = L('Сохранено');
            box.classList.add('fb-ok');
        }
    }

    function track(promise) {
        pending++;
        setStatus();
        return promise.then(function (v) {
            pending--;
            failed = '';
            setStatus();
            return v;
        }, function (e) {
            pending--;
            failed = e.message;
            setStatus();
            throw e;
        });
    }

    function alertError(e) {
        if (window.OlympUI && window.OlympUI.notify) window.OlympUI.notify(e.message, 'error');
        else window.alert(e.message);
    }

    function noop() {}

    /* ---------------- autosave ---------------- */

    var timers = {};
    var chains = {};

    function byId(id) {
        for (var i = 0; i < questions.length; i++) if (questions[i].id === id) return questions[i];
        return null;
    }

    function payload(q) {
        return {
            type: q.type, text: q.text, code: q.code, code_language: q.code_language, time_limit: q.time_limit,
            weight: q.weight, explanation: q.explanation, data: q.data, video: q.video || '',
            options: q.options.map(function (o) { return {id: o.id || null, text: o.text, is_correct: o.is_correct, image: o.image}; }),
            topic: q.topic || '', difficulty: q.difficulty || '', points: q.points, required: !!q.required,
            rubric: q.rubric || {}
        };
    }

    function changed(q, now) {
        clearTimeout(timers[q.id]);
        failed = '';
        pending += timers[q.id] ? 0 : 1;
        timers[q.id] = setTimeout(function () { flush(q).catch(noop); }, now ? 0 : SAVE_DELAY);
        setStatus();
    }

    function flush(q) {
        if (timers[q.id]) {
            clearTimeout(timers[q.id]);
            delete timers[q.id];
            pending--;
            var sent = q.options.slice();
            var body = payload(q);
            chains[q.id] = (chains[q.id] || Promise.resolve()).catch(function () {}).then(function () {
                return track(api('question/' + q.id + '/', {json: body})).then(function (data) {
                    var s = data.question;
                    sent.forEach(function (o, i) {
                        if (s.options[i]) { o.id = s.options[i].id; o.image = s.options[i].image; }
                    });
                    q.problems = s.problems;
                    drawProblems(q);
                    clearFieldError();
                }, function (e) {
                    if (q.id === currentId) markFieldError(e.field);
                    throw e;
                });
            });
        }
        return chains[q.id] || Promise.resolve();
    }

    function flushAll() {
        return Promise.all(questions.map(flush));
    }

    function markFieldError(field) {
        clearFieldError();
        var card = cardOf(currentId);
        var input = field && card && $('[data-field="' + field + '"]', card);
        if (input) input.classList.add('fb-field-error');
    }

    function clearFieldError() {
        Array.prototype.forEach.call(document.querySelectorAll('.fb-field-error'), function (n) {
            n.classList.remove('fb-field-error');
        });
    }

    window.addEventListener('beforeunload', function (e) {
        if (pending > 0 || Object.keys(timers).length) {
            questions.forEach(function (q) { flush(q).catch(noop); });
            e.preventDefault();
            e.returnValue = '';
        }
    });

    /* ---------------- the head of the form ---------------- */

    var metaTimer = null;

    function saveMeta(body, now) {
        if (!C.urls.meta) return Promise.resolve();
        clearTimeout(metaTimer);
        return new Promise(function (resolve) {
            metaTimer = setTimeout(function () {
                track(request(C.urls.meta, {json: body})).then(resolve, function () { resolve(); });
            }, now ? 0 : SAVE_DELAY);
        });
    }

    function grow(area) {
        area.style.height = 'auto';
        area.style.height = Math.min(area.scrollHeight + 2, 600) + 'px';
    }

    function autoGrow(area) {
        area.addEventListener('input', function () { grow(area); });
        requestAnimationFrame(function () { grow(area); });
        return area;
    }

    function initHead() {
        var title = $('#fb-title'), description = $('#fb-description'), mode = $('#fb-graded');
        if (title) {
            var heading = document.querySelector('.ex-head h1');
            title.addEventListener('input', function () {
                var value = title.value.trim();
                if (value) saveMeta({title: value});
                if (heading && value) heading.textContent = value;
            });
        }
        if (description) {
            autoGrow(description);
            description.addEventListener('input', function () { saveMeta({description: description.value}); });
        }
        if (mode) {
            mode.checked = graded;
            mode.addEventListener('change', function () {
                graded = mode.checked;
                document.body.classList.toggle('fb-graded', graded);
                flushAll().catch(noop).then(function () {
                    return saveMeta({graded: graded}, true);
                }).then(function () {
                    return api('');
                }).then(function (data) {
                    data.questions.forEach(function (s) {
                        var q = byId(s.id);
                        if (q) q.problems = s.problems;
                    });
                    renderAll();
                }).catch(alertError);
            });
        }
        document.body.classList.toggle('fb-graded', graded);
        /* A form just made from the page of forms: its name is ready to be typed over, as in Google Forms. */
        if (title && /[?&]new=1(&|$)/.test(location.search)) {
            title.focus();
            title.select();
            if (window.history && history.replaceState) {
                history.replaceState(null, '', location.pathname + location.search.replace(/([?&])new=1(&|$)/, '$1').replace(/[?&]$/, '') + location.hash);
            }
        }
    }

    /* ---------------- cards ---------------- */

    function cardOf(id) { return list.querySelector('.fb-card[data-id="' + id + '"]'); }

    function numberOf(q) {
        var n = 0;
        for (var i = 0; i < questions.length; i++) {
            if (questions[i].type !== 'section') n++;
            if (questions[i] === q) return n;
        }
        return n;
    }

    function excerpt(text) {
        return (text || '').replace(/^\s*(?:#{1,6}|>)\s*/gm, '').replace(/`+/g, '')
            .replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, '$1').trim();
    }

    function renderAll() {
        if (drag) endDrag(false);
        list.innerHTML = '';
        if (!questions.length) {
            list.appendChild(el('div', {'class': 'fb-card fb-empty'}, [
                el('p', {text: L('Вопросов нет')}),
                el('button', {type: 'button', 'class': 'ex-btn ex-btn-primary', onclick: function () { addQuestion('single'); }},
                    [icon('fa-plus'), ' ' + L('Вопрос')])
            ]));
        }
        questions.forEach(function (q) { list.appendChild(card(q)); });
        $('#fb-count').textContent = questions.filter(function (q) { return q.type !== 'section'; }).length + ' / ' + C.maxQuestions;
        placeTools();
    }

    function redraw(q) {
        var old = cardOf(q.id);
        if (!old) return;
        var fresh = card(q);
        old.parentNode.replaceChild(fresh, old);
        placeTools();
        return fresh;
    }

    function select(id, focus) {
        if (id === currentId) return;
        var old = byId(currentId);
        var was = cardOf(id);
        var anchor = was ? was.getBoundingClientRect().top : null;
        currentId = id;
        if (old) { flush(old).catch(noop); redraw(old); }
        var q = byId(id);
        if (!q) { placeTools(); return; }
        var node = redraw(q);
        if (!node) return;
        // the card that closed above may have been taller: the chosen card stays under the pointer
        var shift = anchor === null ? 0 : node.getBoundingClientRect().top - anchor;
        if (shift) window.scrollBy(0, shift);
        if (focus) {
            var first = node.querySelector('.fb-q-text, .fb-section-title');
            if (first) first.focus({preventScroll: true});
        }
        reveal(node);
    }

    /* Scrolls just enough to show the card: its top below the site menu, as much of it as the window holds. */
    function reveal(node, smooth) {
        var rect = node.getBoundingClientRect();
        var top = topEdge() + 12, bottom = bottomEdge() - 12;
        var by = 0;
        if (rect.top < top) by = rect.top - top;
        else if (rect.bottom > bottom) by = Math.min(rect.bottom - bottom, rect.top - top);
        if (by) window.scrollBy({top: by, behavior: smooth === false ? 'auto' : 'smooth'});
        placeTools();
    }

    function card(q) {
        var active = q.id === currentId;
        var isSection = q.type === 'section';
        var node = el('div', {
            'class': 'fb-card' + (active ? ' fb-active' : '') + (isSection ? ' fb-section' : ''),
            'data-id': q.id, tabindex: active ? null : '0',
            onclick: function (e) { if (!active && !e.target.closest('a, .fb-handle')) select(q.id, true); },
            onkeydown: function (e) { if (!active && (e.key === 'Enter' || e.key === ' ') && e.target === node) { e.preventDefault(); select(q.id, true); } }
        });
        node.appendChild(el('div', {'class': 'fb-handle', title: L('Перетащите'), 'aria-hidden': 'true', html: '&#8942;&#8942;',
            onpointerdown: function (e) { handleDown(e, node, q); }}));
        if (isSection) node.appendChild(active ? sectionForm(q) : sectionView(q));
        else node.appendChild(active ? questionForm(q) : questionView(q));
        return node;
    }

    /* ---------------- how a question looks (the cards not being edited) ---------------- */

    function sectionView(q) {
        var box = el('div', {'class': 'fb-view'});
        box.appendChild(el('div', {'class': 'fb-section-label', text: L('Раздел')}));
        box.appendChild(el('div', {'class': 'fb-view-title', text: q.data.title || L('Без названия')}));
        if (q.text) box.appendChild(el('div', {'class': 'fb-view-text', text: excerpt(q.text)}));
        if (q.image) box.appendChild(el('img', {'class': 'fb-view-img', src: q.image, alt: ''}));
        return box;
    }

    function questionView(q) {
        var t = TYPES[q.type] || {name: q.type, icon: 'fa-question'};
        var box = el('div', {'class': 'fb-view'});
        var title = el('div', {'class': 'fb-view-title'}, [
            el('span', {'class': 'fb-num', text: numberOf(q) + '.'}),
            el('span', {text: excerpt(q.text) || (q.image ? L('(картинка)') : q.code ? L('(код)') : L('Без текста'))}),
            q.required ? el('span', {'class': 'fb-req', title: L('Обязательный вопрос'), text: '*'}) : null
        ]);
        box.appendChild(title);
        if (q.code) box.appendChild(el('pre', {'class': 'fb-view-code', text: q.code}));
        if (q.image && q.type !== 'pin') box.appendChild(el('img', {'class': 'fb-view-img', src: q.image, alt: ''}));
        box.appendChild(answerView(q));
        var meta = el('div', {'class': 'fb-view-meta'}, [icon(t.icon), el('span', {text: t.name})]);
        if (graded && TYPES[q.type] && TYPES[q.type].scored) meta.appendChild(el('span', {'class': 'fb-points', text: fmtPoints(q.points)}));
        if (q.topic) meta.appendChild(el('span', {text: q.topic}));
        box.appendChild(meta);
        box.appendChild(problemsBox(q));
        return box;
    }

    function fmtPoints(p) {
        var n = Math.round((Number(p) || 0) * 100) / 100;
        return n + ' ' + L('б.');
    }

    function answerView(q) {
        var t = q.type;
        if (OPTION_LIMITS[t] && (t !== 'code' || !q.data.input)) {
            if (t === 'dropdown') {
                return el('ol', {'class': 'fb-view-list'}, q.options.map(function (o) {
                    return el('li', {'class': o.is_correct && graded ? 'fb-right' : '', text: o.text || '—'});
                }));
            }
            var mark = t === 'multi' ? 'fa-square-o' : t === 'order' ? 'fa-bars' : 'fa-circle-thin';
            return el('div', {'class': 'fb-view-options'}, q.options.map(function (o) {
                return el('div', {'class': 'fb-view-option' + (o.is_correct && graded && t !== 'poll' && t !== 'order' ? ' fb-right' : '')}, [
                    icon(mark), o.image ? el('img', {src: o.image, alt: ''}) : null, el('span', {text: o.text || ''})
                ]);
            }));
        }
        if (t === 'scale') {
            var cells = [];
            for (var v = q.data.min; v <= q.data.max; v++) cells.push(el('span', {text: String(v)}));
            return el('div', {'class': 'fb-view-scale'}, [
                el('small', {text: q.data.left || ''}), el('div', {}, cells), el('small', {text: q.data.right || ''})
            ]);
        }
        if (t === 'grid') {
            var rows = q.data.rows || [], cols = q.data.cols || [];
            return el('div', {'class': 'fb-view-grid'}, [el('table', {}, [
                el('tr', {}, [el('th')].concat(cols.map(function (c) { return el('th', {text: c}); }))),
            ].concat(rows.map(function (r) {
                return el('tr', {}, [el('td', {text: r})].concat(cols.map(function () {
                    return el('td', {}, [icon(q.data.multi ? 'fa-square-o' : 'fa-circle-thin')]);
                })));
            })))]);
        }
        var samples = {
            text: L('Короткий ответ'), open: L('Развёрнутый ответ'), date: L('дд.мм.гггг'), time: L('чч:мм'),
            number: L('Число'), cloud: L('Слово'), word: L('Слово из букв'), code: L('Ответ'),
            file: L('Файл до %s МБ').replace('%s', q.data.size || 10)
        };
        if (samples[t]) return el('div', {'class': 'fb-view-sample' + (t === 'open' ? ' fb-long' : ''), text: samples[t]});
        return el('div');
    }

    function problemsBox(q) {
        var box = el('div', {'class': 'fb-problems', 'data-problems': q.id});
        (q.problems || []).forEach(function (p) { box.appendChild(el('div', {text: p})); });
        box.hidden = !(q.problems && q.problems.length);
        return box;
    }

    function drawProblems(q) {
        var c = cardOf(q.id);
        var box = c && c.querySelector('[data-problems="' + q.id + '"]');
        if (!box) return;
        box.parentNode.replaceChild(problemsBox(q), box);
    }

    /* ---------------- editing a question ---------------- */

    function input(q, attrs, get, set) {
        attrs = Object.assign({type: 'text', value: get()}, attrs);
        attrs.oninput = function (e) { set(e.target.value); changed(q); };
        return el('input', attrs);
    }

    function textarea(q, attrs, key) {
        attrs = Object.assign({'data-field': key, rows: 1}, attrs);
        attrs.oninput = function (e) { q[key] = e.target.value; changed(q); };
        var node = el('textarea', attrs);
        node.value = q[key] || '';
        return autoGrow(node);
    }

    function field(label, control) {
        return el('label', {'class': 'fb-field'}, [el('span', {text: label}), control]);
    }

    /* The type of a question: a list with an icon at each type, as in Google Forms (a <select> shows no icons). */
    var openType = null;

    function closeType(focusButton) {
        if (!openType) return;
        var box = openType;
        openType = null;
        box.classList.remove('fb-type-open');
        var btn = box.querySelector('.fb-type-btn'), menu = box.querySelector('.fb-type-menu');
        btn.setAttribute('aria-expanded', 'false');
        if (menu) menu.parentNode.removeChild(menu);
        if (focusButton) btn.focus();
    }

    document.addEventListener('pointerdown', function (e) {
        if (openType && !openType.contains(e.target)) closeType(false);
    }, true);

    function typeOption(t, q) {
        return el('li', {role: 'option', 'class': 'fb-type-option', tabindex: '-1', 'data-type': t.code,
            'aria-selected': String(t.code === q.type)}, [icon(t.icon), el('span', {text: t.name})]);
    }

    function typeSelect(q) {
        var t = TYPES[q.type] || {name: q.type, icon: 'fa-question'};
        var box = el('div', {'class': 'fb-type'});
        var btn = el('button', {type: 'button', 'class': 'fb-type-btn', 'aria-haspopup': 'listbox', 'aria-expanded': 'false',
            'aria-label': L('Тип вопроса') + ': ' + t.name}, [icon(t.icon), el('span', {'class': 'fb-type-name', text: t.name}),
            icon('fa-caret-down fb-type-caret')]);
        box.appendChild(btn);

        function options() { return Array.prototype.slice.call(box.querySelectorAll('.fb-type-option')); }

        function pick(code) {
            closeType(true);
            if (code && code !== q.type) changeType(q, code);
        }

        function open() {
            closeType(false);
            var main = C.types.filter(function (x) { return x.main; });
            // The kinds of a test (build a word, code, a point on a picture…) come with points and correct answers.
            var more = C.types.filter(function (x) {
                return !x.main && x.code !== 'section' && (graded || C.bank || x.code === q.type);
            });
            var menu = el('ul', {'class': 'fb-type-menu', role: 'listbox', 'aria-label': L('Тип вопроса')});
            main.forEach(function (x) { menu.appendChild(typeOption(x, q)); });
            if (more.length) {
                menu.appendChild(el('li', {'class': 'fb-type-group', role: 'presentation', text: L('Ещё')}));
                more.forEach(function (x) { menu.appendChild(typeOption(x, q)); });
            }
            menu.addEventListener('click', function (e) {
                var li = e.target.closest('.fb-type-option');
                if (li) pick(li.getAttribute('data-type'));
            });
            menu.addEventListener('keydown', function (e) {
                var list = options(), at = list.indexOf(document.activeElement);
                if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    e.preventDefault();
                    var next = at + (e.key === 'ArrowDown' ? 1 : -1);
                    list[(next + list.length) % list.length].focus();
                } else if (e.key === 'Home' || e.key === 'End') {
                    e.preventDefault();
                    list[e.key === 'Home' ? 0 : list.length - 1].focus();
                } else if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    if (at >= 0) pick(list[at].getAttribute('data-type'));
                } else if (e.key === 'Escape' || e.key === 'Tab') {
                    if (e.key === 'Escape') e.preventDefault();
                    closeType(e.key === 'Escape');
                }
            });
            box.appendChild(menu);
            box.classList.add('fb-type-open');
            btn.setAttribute('aria-expanded', 'true');
            openType = box;
            /* Opens upwards when there is no room below. */
            var r = btn.getBoundingClientRect();
            menu.classList.toggle('fb-type-up', r.bottom + Math.min(menu.scrollHeight, 360) > window.innerHeight && r.top > window.innerHeight / 2);
            var chosen = menu.querySelector('[aria-selected="true"]') || options()[0];
            if (chosen) {
                chosen.focus({preventScroll: true});
                if (chosen.scrollIntoView) chosen.scrollIntoView({block: 'nearest'});
            }
        }

        btn.addEventListener('click', function () {
            if (openType === box) closeType(true);
            else open();
        });
        btn.addEventListener('keydown', function (e) {
            if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && openType !== box) {
                e.preventDefault();
                open();
            }
        });
        return box;
    }

    function questionForm(q) {
        var box = el('div', {'class': 'fb-form'});
        box.appendChild(el('div', {'class': 'fb-row fb-top'}, [
            textarea(q, {'class': 'fb-q-text', maxLength: 2000, placeholder: L('Вопрос'), 'aria-label': L('Вопрос')}, 'text'),
            typeSelect(q)
        ]));
        box.appendChild(mediaRow(q));
        if (q.code || q._showCode || q.type === 'code') box.appendChild(codeBlock(q));
        if (q.video || q._showVideo) box.appendChild(videoBlock(q));
        var answer = answerBlock(q);
        if (answer) box.appendChild(answer);
        box.appendChild(problemsBox(q));
        box.appendChild(gradeBlock(q));
        box.appendChild(footer(q));
        return box;
    }

    function sectionForm(q) {
        var box = el('div', {'class': 'fb-form'});
        box.appendChild(el('div', {'class': 'fb-section-label', text: L('Раздел')}));
        box.appendChild(input(q, {'class': 'fb-section-title', maxLength: 200, placeholder: L('Название раздела'),
            'aria-label': L('Название раздела'), 'data-field': 'title'},
            function () { return q.data.title || ''; }, function (v) { q.data.title = v; }));
        box.appendChild(textarea(q, {'class': 'fb-section-text', maxLength: 2000, placeholder: L('Описание'), 'aria-label': L('Описание')}, 'text'));
        box.appendChild(mediaRow(q, true));
        if (q.video || q._showVideo) box.appendChild(videoBlock(q));
        box.appendChild(footer(q, true));
        return box;
    }

    function mediaRow(q, section) {
        var row = el('div', {'class': 'fb-media'});
        if (q.image && q.type !== 'pin') {
            row.appendChild(el('span', {'class': 'fb-image'}, [
                el('img', {src: q.image, alt: ''}),
                el('button', {type: 'button', 'class': 'fb-x', title: L('Убрать картинку'), 'aria-label': L('Убрать картинку'), html: '&times;',
                    onclick: function () { askIf(true, L('Убрать картинку?'), function () { uploadImage(q, null, null, true); }); }})
            ]));
        }
        row.appendChild(el('button', {type: 'button', 'class': 'fb-icon', title: L('Картинка'), 'aria-label': L('Картинка'), onclick: function () {
            pickFile('image/jpeg,image/png,image/gif,image/webp', function (f) { uploadImage(q, null, f); });
        }}, [icon('fa-picture-o')]));
        row.appendChild(el('button', {type: 'button', 'class': 'fb-icon' + (q.video || q._showVideo ? ' fb-on' : ''), title: L('Видео с YouTube'),
            'aria-label': L('Видео с YouTube'), onclick: function () { q._showVideo = !q._showVideo || !!q.video; redraw(q); }}, [icon('fa-youtube-play')]));
        if (!section && q.type !== 'code') {
            row.appendChild(el('button', {type: 'button', 'class': 'fb-icon' + (q.code || q._showCode ? ' fb-on' : ''), title: L('Код'),
                'aria-label': L('Код'), onclick: function () { q._showCode = !q._showCode || !!q.code; redraw(q); }}, [icon('fa-code')]));
        }
        return row;
    }

    function footer(q, section) {
        var index = questions.indexOf(q);
        var foot = el('div', {'class': 'fb-foot'});
        foot.appendChild(el('button', {type: 'button', 'class': 'fb-icon', title: L('Выше'), 'aria-label': L('Выше'), disabled: index === 0,
            onclick: function () { move(index, index - 1); }}, [icon('fa-arrow-up')]));
        foot.appendChild(el('button', {type: 'button', 'class': 'fb-icon', title: L('Ниже'), 'aria-label': L('Ниже'),
            disabled: index === questions.length - 1, onclick: function () { move(index, index + 1); }}, [icon('fa-arrow-down')]));
        foot.appendChild(el('span', {'class': 'fb-spacer'}));
        foot.appendChild(el('button', {type: 'button', 'class': 'fb-icon', title: L('Копия'), 'aria-label': L('Копия'),
            onclick: function () { duplicateQuestion(q); }}, [icon('fa-files-o')]));
        foot.appendChild(el('button', {type: 'button', 'class': 'fb-icon fb-danger', title: L('Удалить'), 'aria-label': L('Удалить'),
            onclick: function () { deleteQuestion(q); }}, [icon('fa-trash-o')]));
        if (!section) {
            foot.appendChild(el('span', {'class': 'fb-sep'}));
            foot.appendChild(el('label', {'class': 'fb-switch'}, [
                el('span', {text: L('Обязательный')}),
                el('input', {type: 'checkbox', checked: !!q.required, onchange: function (e) { q.required = e.target.checked; changed(q); }}),
                el('i', {'aria-hidden': 'true'})
            ]));
        }
        return foot;
    }

    function gradeBlock(q) {
        var box = el('div', {'class': 'fb-grade'});
        var scored = TYPES[q.type] && TYPES[q.type].scored;
        var row = el('div', {'class': 'fb-row fb-wrap'});
        if (scored) {
            var fromCriteria = q.type === 'open' && q.rubric && (q.rubric.criteria || []).length;
            row.appendChild(field(L('Баллы'), input(q, {type: 'number', min: 0, max: 100, step: 'any', 'data-field': 'points',
                'class': 'fb-points-input', disabled: fromCriteria ? true : null},
                function () { return q.points; }, function (v) { q.points = v === '' ? 0 : Number(v); })));
        }
        var showTopic = C.bank || q.topic || q.difficulty;
        // Topic and difficulty serve the bank and tests: a form without marks keeps them out of sight.
        var extra = el('details', {'class': 'fb-more' + (showTopic ? '' : ' fb-only-graded'), open: showTopic ? true : null}, [
            el('summary', {text: L('Тема и сложность')}),
            el('div', {'class': 'fb-row fb-wrap'}, [
                field(L('Тема'), el('span', {}, [
                    input(q, {maxLength: 60, list: 'fb-topics', 'data-field': 'topic'}, function () { return q.topic || ''; }, function (v) { q.topic = v; })
                ])),
                field(L('Сложность'), el('select', {'data-field': 'difficulty', onchange: function (e) { q.difficulty = e.target.value; changed(q); }},
                    [el('option', {value: '', text: '—', selected: !q.difficulty})].concat(C.difficulties.map(function (d) {
                        return el('option', {value: d[0], text: d[1], selected: q.difficulty === d[0]});
                    }))))
            ])
        ]);
        if (scored) {
            box.appendChild(el('div', {'class': 'fb-only-graded'}, [row,
                textarea(q, {'class': 'fb-explain', maxLength: 2000, placeholder: L('Пояснение после ответа'),
                    'aria-label': L('Пояснение после ответа')}, 'explanation')]));
        }
        if (q.type !== 'section') box.appendChild(extra);
        return box;
    }

    function changeType(q, type) {
        var oldOptions = q.options.length ? q.options : (q._stash || []);
        q.type = type;
        var data = JSON.parse(JSON.stringify(DATA_DEFAULTS[type] || {}));
        if ((type === 'text' || type === 'code') && q.data.answers) {
            data.answers = q.data.answers.slice();
            data.tolerance = q.data.tolerance || 0;
        }
        q.data = data;
        if (!hasOptions(q)) {
            if (q.options.length) q._stash = q.options.map(function (o) { return {text: o.text, is_correct: o.is_correct}; });
            q.options = [];
        } else if (type === 'truefalse') {
            var correctFirst = !oldOptions.length || oldOptions[0].is_correct || !(oldOptions[1] && oldOptions[1].is_correct);
            q.options = [
                {id: q.options[0] && q.options[0].id, text: 'Верно', is_correct: correctFirst, image: ''},
                {id: q.options[1] && q.options[1].id, text: 'Неверно', is_correct: !correctFirst, image: ''}
            ];
        } else {
            var opts = oldOptions.map(function (o) { return {id: o.id || null, text: o.text, is_correct: o.is_correct, image: o.image || ''}; });
            if (oldOptions.length === 2 && oldOptions[0].text === 'Верно') opts.forEach(function (o) { o.text = ''; o.is_correct = false; });
            opts = opts.slice(0, OPTION_LIMITS[type][1]);
            while (opts.length < (NEW_OPTIONS[type] || 2)) opts.push({id: null, text: '', is_correct: false, image: ''});
            if (type === 'poll' || type === 'order') opts.forEach(function (o) { o.is_correct = false; });
            if (type === 'single' || type === 'code' || type === 'dropdown') {
                var seen = false;
                opts.forEach(function (o) { o.is_correct = o.is_correct && !seen; seen = seen || o.is_correct; });
            }
            q.options = opts;
            delete q._stash;
        }
        if (type === 'code' && !q.code_language) q.code_language = 'python';
        changed(q, true);
        redraw(q);
    }

    function hasOptions(q) {
        if (q.type === 'code') return !q.data.input;
        return !!OPTION_LIMITS[q.type];
    }

    function codeBlock(q) {
        var need = q.type === 'code';
        var lang = el('select', {'aria-label': L('Язык'), onchange: function (e) { q.code_language = e.target.value; changed(q); }},
            [el('option', {value: '', text: L('Язык')})].concat(C.languages.map(function (l) {
                return el('option', {value: l[0], text: l[1], selected: l[0] === q.code_language});
            })));
        var area = el('textarea', {rows: 5, maxLength: 4000, 'class': 'fb-code', spellcheck: 'false', 'data-field': 'code',
            placeholder: need ? L('Программа, вывод которой нужно угадать') : L('Код к вопросу'),
            oninput: function (e) { q.code = e.target.value; changed(q); }});
        area.value = q.code || '';
        area.addEventListener('keydown', function (e) {
            if (e.key === 'Tab' && !e.shiftKey) {
                e.preventDefault();
                var s = area.selectionStart;
                area.value = area.value.slice(0, s) + '    ' + area.value.slice(area.selectionEnd);
                area.selectionStart = area.selectionEnd = s + 4;
                q.code = area.value;
                changed(q);
            }
        });
        return el('div', {'class': 'fb-block'}, [
            el('div', {'class': 'fb-row'}, [lang, !need ? el('button', {type: 'button', 'class': 'fb-link fb-danger', text: L('Убрать код'), onclick: function () {
                askIf((q.code || '').trim(), L('Убрать код?'), function () { q.code = ''; q._showCode = false; changed(q); redraw(q); });
            }}) : null]),
            area
        ]);
    }

    function pickFile(accept, onFile) {
        var picker = $('#fb-file');
        picker.accept = accept;
        picker.value = '';
        picker.onchange = function () { if (picker.files[0]) onFile(picker.files[0]); };
        picker.click();
    }

    function uploadImage(q, optionIndex, file, remove) {
        var start = optionIndex == null ? flush(q) : flush(q).then(function () {
            if (!q.options[optionIndex].id) { changed(q, true); return flush(q); }
        });
        return start.then(function () {
            var form = new FormData();
            if (optionIndex != null) form.append('option', q.options[optionIndex].id);
            if (remove) form.append('remove', '1');
            else form.append('image', file);
            return track(api('question/' + q.id + '/image/', {form: form}));
        }).then(function (data) {
            var s = data.question;
            q.image = s.image;
            q.problems = s.problems;
            q.options.forEach(function (o) {
                s.options.forEach(function (so) { if (so.id === o.id) o.image = so.image; });
            });
            redraw(q);
        }).catch(alertError);
    }

    /* YouTube: the same rules as judge/utils/youtube.py (the server checks the link again). */
    var YT_HOSTS = ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtube-nocookie.com',
        'www.youtube-nocookie.com'];

    function parseVideo(link) {
        link = String(link || '').trim();
        if (!link || link.length > 500 || /\s/.test(link)) return null;
        var url;
        try { url = new URL(link.indexOf('://') < 0 ? 'https://' + link : link); } catch (e) { return null; }
        var path = url.pathname.split('/').filter(Boolean), id = '';
        if (url.hostname === 'youtu.be' || url.hostname === 'www.youtu.be') id = path[0] || '';
        else if (YT_HOSTS.indexOf(url.hostname) >= 0) {
            if (path.length === 1 && path[0] === 'watch') id = url.searchParams.get('v') || '';
            else if (path.length >= 2 && ['shorts', 'embed', 'live', 'v'].indexOf(path[0]) >= 0) id = path[1];
        }
        return /^[A-Za-z0-9_-]{11}$/.test(id) ? {id: id} : null;
    }

    function videoBlock(q) {
        var error = el('div', {'class': 'fb-error', hidden: true, text: L('Это не ссылка на видео YouTube')});
        var thumb = el('div', {'class': 'fb-video'});
        function draw() {
            var v = parseVideo(q.video);
            thumb.innerHTML = '';
            thumb.hidden = !v;
            if (v) thumb.appendChild(el('img', {src: 'https://i.ytimg.com/vi/' + v.id + '/hqdefault.jpg', alt: '', referrerpolicy: 'no-referrer'}));
        }
        var entry = el('input', {type: 'text', inputMode: 'url', value: q.video || '', maxLength: 500, 'data-field': 'video',
            placeholder: L('Ссылка на YouTube'), 'aria-label': L('Ссылка на YouTube'),
            oninput: function (e) {
                var value = e.target.value.trim();
                if (!value || parseVideo(value)) {
                    error.hidden = true;
                    if (value !== (q.video || '')) { q.video = value; changed(q); }
                    draw();
                }
            },
            onchange: function (e) { var v = e.target.value.trim(); error.hidden = !v || !!parseVideo(v); }});
        draw();
        return el('div', {'class': 'fb-block'}, [entry, error, thumb]);
    }

    /* ---------------- answers by type ---------------- */

    function answerBlock(q) {
        var t = q.type;
        var box = el('div', {'class': 'fb-answer'});
        if (t === 'code') {
            box.appendChild(el('div', {'class': 'fb-seg'}, [
                el('button', {type: 'button', 'class': q.data.input ? '' : 'fb-on', text: L('Варианты ответа'),
                    onclick: function () { if (q.data.input) switchCodeMode(q, false); }}),
                el('button', {type: 'button', 'class': q.data.input ? 'fb-on' : '', text: L('Ввод ответа'),
                    onclick: function () { if (!q.data.input) switchCodeMode(q, true); }})
            ]));
            if (q.data.input) { box.appendChild(answersEditor(q)); return box; }
        }
        if (hasOptions(q)) { box.appendChild(optionsEditor(q)); return box; }
        if (t === 'text') {
            box.appendChild(el('div', {'class': 'fb-sample', text: L('Короткий ответ')}));
            box.appendChild(el('div', {'class': 'fb-only-graded'}, [answersEditor(q)]));
            return box;
        }
        if (t === 'open') {
            box.appendChild(el('div', {'class': 'fb-sample fb-long', text: L('Развёрнутый ответ')}));
            box.appendChild(el('div', {'class': 'fb-only-graded'}, [rubricEditor(q)]));
            return box;
        }
        if (t === 'word') {
            box.appendChild(input(q, {maxLength: 24, 'data-field': 'word', 'class': 'fb-word', placeholder: L('Слово')},
                function () { return q.data.word || ''; }, function (v) { q.data.word = v; }));
            return box;
        }
        if (t === 'scale') return scaleEditor(q, box);
        if (t === 'grid') return gridEditor(q, box);
        if (t === 'file') return fileEditor(q, box);
        if (t === 'date' || t === 'time') {
            box.appendChild(el('div', {'class': 'fb-sample', html: '<i class="fa ' + (t === 'date' ? 'fa-calendar' : 'fa-clock-o') + '"></i> ' +
                esc(t === 'date' ? L('дд.мм.гггг') : L('чч:мм'))}));
            return box;
        }
        if (t === 'slider') return sliderEditor(q, box);
        if (t === 'pin') return pinEditor(q, box);
        if (t === 'match') return matchEditor(q, box);
        if (t === 'fill') return fillEditor(q, box);
        if (t === 'number') return numberEditor(q, box);
        if (t === 'cloud') {
            box.appendChild(el('div', {'class': 'fb-sample', text: L('Слово')}));
            return box;
        }
        return null;
    }

    function optionsEditor(q) {
        var t = q.type;
        var limits = OPTION_LIMITS[t];
        var box = el('div', {'class': 'fb-options', 'data-field': 'options'});
        q.options.forEach(function (o, i) { box.appendChild(optionRow(q, o, i)); });
        if (t !== 'truefalse' && q.options.length < limits[1]) {
            box.appendChild(el('div', {'class': 'fb-option fb-add-option'}, [
                optionMark(q, q.options.length),
                el('button', {type: 'button', 'class': 'fb-link', text: t === 'order' ? L('Добавить пункт') : L('Добавить вариант'), onclick: function () {
                    q.options.push({id: null, text: '', is_correct: false, image: ''});
                    changed(q);
                    var node = redraw(q);
                    var inputs = node.querySelectorAll('.fb-option input[type=text]');
                    if (inputs.length) inputs[inputs.length - 1].focus();
                }})
            ]));
        }
        return box;
    }

    function optionMark(q, i) {
        var t = q.type;
        if (t === 'order' || t === 'dropdown') return el('span', {'class': 'fb-mark', text: (i + 1) + '.'});
        return el('span', {'class': 'fb-mark'}, [icon(t === 'multi' ? 'fa-square-o' : 'fa-circle-thin')]);
    }

    function optionRow(q, o, i) {
        var t = q.type;
        var canBeRight = t !== 'order' && t !== 'poll';
        var row = el('div', {'class': 'fb-option' + (o.is_correct && canBeRight ? ' fb-right' : '')});
        row.appendChild(optionMark(q, i));
        if (t === 'truefalse') {
            row.appendChild(el('span', {'class': 'fb-tf', text: o.text === 'Верно' ? L('Верно') : L('Неверно')}));
        } else {
            var entry = input(q, {maxLength: 300, placeholder: (t === 'order' ? L('Пункт') : L('Вариант')) + ' ' + (i + 1),
                'aria-label': L('Вариант') + ' ' + (i + 1)}, function () { return o.text; }, function (v) { o.text = v; });
            entry.addEventListener('keydown', function (e) { optionKey(e, q, o); });
            entry.addEventListener('paste', function (e) { optionPaste(e, q, o); });
            row.appendChild(entry);
            if (o.image) {
                row.appendChild(el('span', {'class': 'fb-image fb-small'}, [
                    el('img', {src: o.image, alt: ''}),
                    el('button', {type: 'button', 'class': 'fb-x', title: L('Убрать картинку'), 'aria-label': L('Убрать картинку'), html: '&times;',
                        onclick: function () { askIf(true, L('Убрать картинку?'), function () { uploadImage(q, i, null, true); }); }})
                ]));
            } else if (t !== 'dropdown') {
                row.appendChild(el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Картинка'), 'aria-label': L('Картинка'),
                    onclick: function () { pickFile('image/jpeg,image/png,image/gif,image/webp', function (f) { uploadImage(q, i, f); }); }},
                    [icon('fa-picture-o')]));
            }
        }
        if (canBeRight) {
            row.appendChild(el('button', {type: 'button', 'class': 'fb-icon fb-correct fb-only-graded' + (o.is_correct ? ' fb-on' : ''),
                title: L('Верный ответ'), 'aria-label': L('Верный ответ'), 'aria-pressed': o.is_correct ? 'true' : 'false',
                onclick: function () {
                    if (t === 'multi') o.is_correct = !o.is_correct;
                    else q.options.forEach(function (x) { x.is_correct = x === o ? !o.is_correct || t === 'truefalse' : false; });
                    changed(q);
                    redraw(q);
                }}, [icon('fa-check')]));
        }
        if (t !== 'truefalse' && q.options.length > OPTION_LIMITS[t][0]) {
            row.appendChild(el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Удалить вариант'), 'aria-label': L('Удалить вариант'),
                onclick: function () {
                    askIf((o.text || '').trim() || o.image, L('Удалить вариант?'), function () {
                        q.options.splice(q.options.indexOf(o), 1);
                        changed(q);
                        redraw(q);
                    });
                }}, [icon('fa-times')]));
        }
        return row;
    }

    function focusOption(node, i, atEnd) {
        var inputs = node ? node.querySelectorAll('.fb-option input[type=text]') : [];
        var entry = inputs[Math.max(Math.min(i, inputs.length - 1), 0)];
        if (!entry) return;
        entry.focus();
        if (atEnd) entry.selectionStart = entry.selectionEnd = entry.value.length;
    }

    /* As in Google Forms: Enter adds a choice below, Backspace in an empty choice takes it away. */
    function optionKey(e, q, o) {
        var limits = OPTION_LIMITS[q.type];
        var i = q.options.indexOf(o);
        if (e.key === 'Enter' && !e.isComposing) {
            e.preventDefault();
            if (q.options.length < limits[1]) {
                q.options.splice(i + 1, 0, {id: null, text: '', is_correct: false, image: ''});
                changed(q);
                focusOption(redraw(q), i + 1);
            } else {
                focusOption(cardOf(q.id), i + 1);
            }
        } else if (e.key === 'Backspace' && !e.target.value && !o.image && q.options.length > limits[0]) {
            e.preventDefault();
            q.options.splice(i, 1);
            changed(q);
            focusOption(redraw(q), i - 1, true);
        }
    }

    /* Lines pasted into a choice become choices of their own, as many as the question takes. */
    function optionPaste(e, q, o) {
        var data = e.clipboardData || window.clipboardData;
        var text = data ? data.getData('text') : '';
        var lines = String(text || '').split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
        if (lines.length < 2) return;
        e.preventDefault();
        var entry = e.target, i = q.options.indexOf(o);
        var value = entry.value.slice(0, entry.selectionStart) + lines[0] + entry.value.slice(entry.selectionEnd);
        o.text = value.slice(0, 300);
        var room = OPTION_LIMITS[q.type][1] - q.options.length;
        var added = lines.slice(1, 1 + Math.max(room, 0)).map(function (l) {
            return {id: null, text: l.slice(0, 300), is_correct: false, image: ''};
        });
        Array.prototype.splice.apply(q.options, [i + 1, 0].concat(added));
        changed(q);
        focusOption(redraw(q), i + added.length, true);
    }

    function switchCodeMode(q, typed) {
        if (typed) {
            q._stash = q.options.map(function (o) { return {text: o.text, is_correct: o.is_correct}; });
            q.options = [];
            q.data = {input: true, answers: q.data.answers || [], tolerance: q.data.tolerance || 0};
        } else {
            q.data = {input: false};
            q.options = (q._stash && q._stash.length ? q._stash : [{}, {}, {}, {}]).slice(0, 4).map(function (o) {
                return {id: null, text: o.text || '', is_correct: !!o.is_correct, image: ''};
            });
        }
        changed(q, true);
        redraw(q);
    }

    function answersEditor(q) {
        var box = el('div', {'class': 'fb-block'});
        var chips = el('div', {'class': 'fb-chips'});
        function draw() {
            chips.innerHTML = '';
            (q.data.answers || []).forEach(function (a, i) {
                chips.appendChild(el('button', {type: 'button', 'class': 'fb-chip', title: L('Убрать'), onclick: function () {
                    q.data.answers.splice(i, 1);
                    changed(q);
                    draw();
                }}, [a + ' ', el('span', {html: '&times;', 'aria-hidden': 'true'})]));
            });
        }
        draw();
        var entry = el('input', {type: 'text', maxLength: 100, 'data-field': 'answers', placeholder: L('Верный ответ и Enter'),
            'aria-label': L('Верный ответ')});
        function add() {
            var v = entry.value.trim();
            if (!v) return;
            q.data.answers = q.data.answers || [];
            if (q.data.answers.indexOf(v) < 0 && q.data.answers.length < 20) q.data.answers.push(v);
            entry.value = '';
            changed(q);
            draw();
            entry.focus();
        }
        entry.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); add(); } });
        entry.addEventListener('blur', add);
        box.appendChild(chips);
        box.appendChild(entry);
        box.appendChild(el('div', {'class': 'fb-row'}, [field(L('Допуск для чисел'), numberField(q, 'tolerance', {min: 0}))]));
        return box;
    }

    function numberField(q, key, attrs) {
        return input(q, Object.assign({type: 'number', step: 'any', 'data-field': key}, attrs || {}),
            function () { return q.data[key]; }, function (v) { q.data[key] = v === '' ? '' : Number(v); });
    }

    function rubricEditor(q) {
        q.rubric = q.rubric || {};
        q.rubric.criteria = q.rubric.criteria || [];
        var box = el('div', {'class': 'fb-block'});
        var ref = el('textarea', {rows: 2, maxLength: 2000, 'data-field': 'rubric', placeholder: L('Эталонный ответ'),
            'aria-label': L('Эталонный ответ'), oninput: function (e) { q.rubric.reference = e.target.value; changed(q); }});
        ref.value = q.rubric.reference || '';
        box.appendChild(autoGrow(ref));
        var rows = el('div', {'class': 'fb-criteria'});
        function total() { return q.rubric.criteria.reduce(function (s, c) { return s + (Number(c.points) || 0); }, 0); }
        q.rubric.criteria.forEach(function (c) {
            rows.appendChild(el('div', {'class': 'fb-row'}, [
                el('input', {type: 'text', maxLength: 300, value: c.text, placeholder: L('Критерий'), 'aria-label': L('Критерий'),
                    oninput: function (e) { c.text = e.target.value; changed(q); }}),
                el('input', {type: 'number', min: 0, max: 100, step: 'any', value: c.points, 'class': 'fb-points-input', 'aria-label': L('Баллы'),
                    oninput: function (e) { c.points = e.target.value === '' ? 0 : Number(e.target.value); q.points = total(); changed(q); }}),
                el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Убрать'), 'aria-label': L('Убрать'), onclick: function () {
                    askIf((c.text || '').trim(), L('Удалить критерий?'), function () {
                        q.rubric.criteria.splice(q.rubric.criteria.indexOf(c), 1);
                        if (q.rubric.criteria.length) q.points = total();
                        changed(q);
                        redraw(q);
                    });
                }}, [icon('fa-times')])
            ]));
        });
        box.appendChild(rows);
        if (q.rubric.criteria.length < MAX_CRITERIA) {
            box.appendChild(el('button', {type: 'button', 'class': 'fb-link', text: L('Добавить критерий'), onclick: function () {
                q.rubric.criteria.push({text: '', points: 1});
                q.points = total();
                changed(q);
                redraw(q);
            }}));
        }
        return box;
    }

    function scaleEditor(q, box) {
        function select(key, values) {
            return el('select', {'data-field': key, 'aria-label': key === 'min' ? L('От') : L('До'), onchange: function (e) {
                q.data[key] = Number(e.target.value);
                changed(q);
            }}, values.map(function (v) { return el('option', {value: v, text: String(v), selected: Number(q.data[key]) === v}); }));
        }
        box.appendChild(el('div', {'class': 'fb-row'}, [select('min', [0, 1]), el('span', {text: '—'}), select('max', [2, 3, 4, 5, 6, 7, 8, 9, 10])]));
        box.appendChild(el('div', {'class': 'fb-row fb-wrap'}, [
            input(q, {maxLength: 60, placeholder: L('Подпись слева'), 'aria-label': L('Подпись слева'), 'data-field': 'left'},
                function () { return q.data.left || ''; }, function (v) { q.data.left = v; }),
            input(q, {maxLength: 60, placeholder: L('Подпись справа'), 'aria-label': L('Подпись справа'), 'data-field': 'right'},
                function () { return q.data.right || ''; }, function (v) { q.data.right = v; })
        ]));
        return box;
    }

    function linesEditor(q, key, label, more) {
        var box = el('div', {'class': 'fb-lines', 'data-field': key});
        box.appendChild(el('div', {'class': 'fb-lines-head', text: label}));
        q.data[key] = q.data[key] || [];
        q.data[key].forEach(function (text, i) {
            box.appendChild(el('div', {'class': 'fb-option'}, [
                el('span', {'class': 'fb-mark', text: (i + 1) + '.'}),
                el('input', {type: 'text', maxLength: 120, value: text, placeholder: label + ' ' + (i + 1), 'aria-label': label + ' ' + (i + 1),
                    oninput: function (e) { q.data[key][i] = e.target.value; changed(q); }}),
                q.data[key].length > 1 ? el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Убрать'), 'aria-label': L('Убрать'),
                    onclick: function () { q.data[key].splice(i, 1); changed(q); redraw(q); }}, [icon('fa-times')]) : null
            ]));
        });
        if (q.data[key].length < MAX_GRID) {
            box.appendChild(el('button', {type: 'button', 'class': 'fb-link', text: more, onclick: function () {
                q.data[key].push('');
                changed(q);
                var node = redraw(q);
                var inputs = node.querySelectorAll('[data-field="' + key + '"] input');
                if (inputs.length) inputs[inputs.length - 1].focus();
            }}));
        }
        return box;
    }

    function gridEditor(q, box) {
        box.appendChild(el('div', {'class': 'fb-grid-edit'}, [
            linesEditor(q, 'rows', L('Строка'), L('Добавить строку')),
            linesEditor(q, 'cols', L('Столбец'), L('Добавить столбец'))
        ]));
        box.appendChild(el('label', {'class': 'fb-check'}, [
            el('input', {type: 'checkbox', checked: !!q.data.multi, onchange: function (e) { q.data.multi = e.target.checked; changed(q); }}),
            el('span', {text: L('Несколько ответов в строке')})
        ]));
        return box;
    }

    function fileEditor(q, box) {
        var kinds = [['any', L('Любой файл')], ['image', L('Картинка')], ['pdf', 'PDF'], ['document', L('Документ')], ['archive', L('Архив')]];
        box.appendChild(el('div', {'class': 'fb-row fb-wrap'}, [
            el('select', {'aria-label': L('Тип файла'), 'data-field': 'kind', onchange: function (e) { q.data.kind = e.target.value; changed(q); }},
                kinds.map(function (k) { return el('option', {value: k[0], text: k[1], selected: q.data.kind === k[0]}); })),
            el('select', {'aria-label': L('Размер'), 'data-field': 'size', onchange: function (e) { q.data.size = Number(e.target.value); changed(q); }},
                [1, 5, 10].map(function (s) { return el('option', {value: s, text: L('до %s МБ').replace('%s', s), selected: Number(q.data.size) === s}); }))
        ]));
        return box;
    }

    function sliderEditor(q, box) {
        box.appendChild(el('div', {'class': 'fb-row fb-wrap'}, [
            field(L('Минимум'), numberField(q, 'min')), field(L('Максимум'), numberField(q, 'max')),
            field(L('Шаг'), numberField(q, 'step', {min: 0})), field(L('Верный ответ'), numberField(q, 'answer')),
            field(L('Допуск'), numberField(q, 'tolerance', {min: 0})),
            field(L('Единица'), input(q, {maxLength: 12, 'data-field': 'unit'}, function () { return q.data.unit || ''; }, function (v) { q.data.unit = v; }))
        ]));
        return box;
    }

    function pinEditor(q, box) {
        if (!q.image) {
            box.appendChild(el('div', {'class': 'fb-sample', text: L('Загрузите картинку')}));
            return box;
        }
        var area = el('div', {'class': 'fb-pin-area'});
        var img = el('img', {src: q.image, alt: '', draggable: 'false'});
        var wrap = el('div', {'class': 'fb-pin'}, [img, area]);
        function draw() {
            area.style.left = q.data.x + '%';
            area.style.top = q.data.y + '%';
            area.style.width = area.style.height = (2 * q.data.r) + '%';
        }
        wrap.addEventListener('click', function (e) {
            var rect = img.getBoundingClientRect();
            q.data.x = Math.round(Math.min(Math.max((e.clientX - rect.left) / rect.width * 100, 0), 100) * 10) / 10;
            q.data.y = Math.round(Math.min(Math.max((e.clientY - rect.top) / rect.height * 100, 0), 100) * 10) / 10;
            draw();
            changed(q);
        });
        draw();
        box.appendChild(wrap);
        box.appendChild(el('input', {type: 'range', min: 1, max: 50, step: 1, value: q.data.r, 'data-field': 'r', 'aria-label': L('Размер области'),
            oninput: function (e) { q.data.r = Number(e.target.value); draw(); changed(q); }}));
        return box;
    }

    function matchEditor(q, box) {
        var rows = el('div', {'class': 'fb-pairs', 'data-field': 'pairs'});
        q.data.pairs = q.data.pairs || [];
        q.data.pairs.forEach(function (pair, i) {
            rows.appendChild(el('div', {'class': 'fb-row'}, [
                el('input', {type: 'text', maxLength: 200, value: pair[0], placeholder: L('Левая часть'), 'aria-label': L('Левая часть'),
                    oninput: function (e) { pair[0] = e.target.value; changed(q); }}),
                el('span', {html: '&harr;', 'aria-hidden': 'true'}),
                el('input', {type: 'text', maxLength: 200, value: pair[1], placeholder: L('Правая часть'), 'aria-label': L('Правая часть'),
                    oninput: function (e) { pair[1] = e.target.value; changed(q); }}),
                q.data.pairs.length > 2 ? el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Убрать'), 'aria-label': L('Убрать'),
                    onclick: function () { q.data.pairs.splice(i, 1); changed(q); redraw(q); }}, [icon('fa-times')]) : null
            ]));
        });
        box.appendChild(rows);
        if (q.data.pairs.length < MAX_PAIRS) {
            box.appendChild(el('button', {type: 'button', 'class': 'fb-link', text: L('Добавить пару'), onclick: function () {
                q.data.pairs.push(['', '']); changed(q); redraw(q);
            }}));
        }
        return box;
    }

    function fillEditor(q, box) {
        var area = el('textarea', {rows: 3, maxLength: 2000, 'data-field': 'template',
            placeholder: L('Столица Кыргызстана — [[Бишкек]]'), 'aria-label': L('Текст с пропусками'),
            oninput: function (e) { q.data.template = e.target.value; changed(q); }});
        area.value = q.data.template || '';
        box.appendChild(autoGrow(area));
        box.appendChild(el('div', {'class': 'fb-hint', text: L('Пропуск: [[ответ]], варианты через |: [[пять|5]]')}));
        return box;
    }

    function numberEditor(q, box) {
        q.data.params = q.data.params || {};
        box.appendChild(el('div', {'class': 'fb-row fb-wrap'}, [
            field(L('Верный ответ'), numberField(q, 'answer')), field(L('Допуск'), numberField(q, 'tolerance', {min: 0})),
            field(L('Единица'), input(q, {maxLength: 12, 'data-field': 'unit'}, function () { return q.data.unit || ''; }, function (v) { q.data.unit = v; }))
        ]));
        var params = el('div', {'class': 'fb-params'});
        Object.keys(q.data.params).forEach(function (name) {
            var spec = q.data.params[name];
            function num(i, label) {
                return el('input', {type: 'number', step: 'any', value: spec[i], 'aria-label': label, title: label,
                    oninput: function (e) { spec[i] = e.target.value === '' ? 0 : Number(e.target.value); changed(q); }});
            }
            params.appendChild(el('div', {'class': 'fb-row'}, [
                el('b', {text: '{' + name + '}'}), num(0, L('от')), num(1, L('до')), num(2, L('шаг')),
                el('button', {type: 'button', 'class': 'fb-icon fb-quiet', title: L('Убрать'), 'aria-label': L('Убрать'),
                    onclick: function () { delete q.data.params[name]; changed(q); redraw(q); }}, [icon('fa-times')])
            ]));
        });
        var details = el('details', {'class': 'fb-more', open: Object.keys(q.data.params).length ? true : null}, [
            el('summary', {text: L('Свои числа каждому ученику')}), params,
            Object.keys(q.data.params).length < MAX_PARAMS ? el('button', {type: 'button', 'class': 'fb-link', text: L('Добавить параметр'), onclick: function () {
                var name = 'abcdefghkmnpxyz'.split('').filter(function (l) { return !(l in q.data.params); })[0];
                if (!name) return;
                q.data.params[name] = [1, 10, 1];
                changed(q);
                redraw(q);
            }}) : null,
            input(q, {maxLength: 300, 'data-field': 'formula', placeholder: L('Формула ответа, например a * b'), 'aria-label': L('Формула ответа')},
                function () { return q.data.formula || ''; }, function (v) { q.data.formula = v; })
        ]);
        box.appendChild(details);
        return box;
    }

    /* ---------------- adding, moving, copying, deleting ---------------- */

    function count() { return questions.filter(function (q) { return q.type !== 'section'; }).length; }

    function addQuestion(type) {
        if (type !== 'section' && count() >= C.maxQuestions) {
            alertError(new Error(L('Не больше %s вопросов').replace('%s', C.maxQuestions)));
            return;
        }
        var after = currentId;
        var cur = byId(currentId);
        (cur ? flush(cur) : Promise.resolve()).catch(noop).then(function () {
            return track(api('question/', {json: {type: type, after: after}}));
        }).then(function (data) {
            questions.push(data.question);
            applyOrder(data.order);
            currentId = data.question.id;
            renderAll();
            var node = cardOf(currentId);
            if (node) {
                var first = node.querySelector('.fb-q-text, .fb-section-title');
                if (first) first.focus({preventScroll: true});
                reveal(node);
            }
        }).catch(alertError);
    }

    function applyOrder(ids) {
        questions.sort(function (a, b) { return ids.indexOf(a.id) - ids.indexOf(b.id); });
    }

    function move(from, to, dropped) {
        if (from < 0 || to < 0 || to >= questions.length || from === to) return;
        var q = questions.splice(from, 1)[0];
        questions.splice(to, 0, q);
        renderAll();
        var node = cardOf(q.id);
        if (node && !dropped) reveal(node);
        if (node && q.id === currentId && !dropped) {
            // the arrow that was pressed keeps the focus, or the other one at the end of the list
            var arrows = node.querySelectorAll('.fb-foot .fb-icon');
            var arrow = arrows[from > to ? 0 : 1];
            if (arrow && arrow.disabled) arrow = arrows[from > to ? 1 : 0];
            if (arrow) arrow.focus({preventScroll: true});
        }
        track(api('reorder/', {json: {ids: questions.map(function (x) { return x.id; })}})).catch(alertError);
    }

    function duplicateQuestion(q) {
        flush(q).then(function () {
            return track(api('question/' + q.id + '/duplicate/', {post: true}));
        }).then(function (data) {
            questions.push(data.question);
            applyOrder(data.order);
            currentId = data.question.id;
            renderAll();
            var node = cardOf(currentId);
            if (node) reveal(node);
        }).catch(alertError);
    }

    function deleteQuestion(q) {
        ask(q.type === 'section' ? L('Удалить раздел?') : L('Удалить вопрос?')).then(function (yes) {
            if (!yes) return;
            if (timers[q.id]) { clearTimeout(timers[q.id]); delete timers[q.id]; pending--; }
            var index = questions.indexOf(q);
            (chains[q.id] || Promise.resolve()).catch(noop).then(function () {
                return track(api('question/' + q.id + '/delete/', {post: true}));
            }).then(function (data) {
                questions.splice(questions.indexOf(q), 1);
                applyOrder(data.order);
                var next = questions[Math.min(index, questions.length - 1)];
                currentId = next ? next.id : null;
                renderAll();
            }).catch(alertError);
        });
    }

    /* ---------------- dragging a card by its handle: mouse, pen or finger ---------------- */

    var DRAG_START = 5;    // the pointer moves this far before the card lifts, so a tap on the handle stays a tap
    var LIFT_MAX = 240;    // a tall card is lifted cut to this height
    var EDGE = 60;         // near the top or the bottom of the window the page scrolls by itself
    var drag = null;

    function topEdge() {
        var nav = document.getElementById('navigation');
        var bottom = nav && window.getComputedStyle(nav).position === 'fixed' ? nav.getBoundingClientRect().bottom : 0;
        return Math.max(bottom, 0);
    }

    function bottomEdge() {
        var h = window.innerHeight;
        [document.getElementById('bottom-nav'), phoneTools() ? tools() : null].forEach(function (bar) {
            if (bar && bar.offsetHeight) h = Math.min(h, bar.getBoundingClientRect().top);
        });
        return h;
    }

    function handleDown(e, node, q) {
        if (drag || e.button > 0 || questions.length < 2) return;
        e.preventDefault();
        e.stopPropagation();
        var handle = e.currentTarget;
        try { handle.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is gone already */ }
        drag = {handle: handle, node: node, q: q, pointer: e.pointerId, x: e.clientX, y: e.clientY, startY: e.clientY, lifted: false};
        handle.addEventListener('pointermove', dragMove);
        handle.addEventListener('pointerup', dragUp);
        handle.addEventListener('pointercancel', dragCancel);
        document.addEventListener('keydown', dragKey, true);
    }

    function lift() {
        var node = drag.node;
        var active = document.activeElement;
        if (active && node.contains(active) && active.blur) active.blur();
        var rect = node.getBoundingClientRect();
        var height = Math.min(rect.height, LIFT_MAX);
        var holder = el('div', {'class': 'fb-placeholder', 'aria-hidden': 'true'});
        holder.style.height = height + 'px';
        node.parentNode.insertBefore(holder, node);
        drag.holder = holder;
        drag.offset = Math.min(Math.max(drag.startY - rect.top, 0), height);
        drag.height = height;
        drag.lifted = true;
        node.classList.add('fb-lifted');
        node.style.left = rect.left + 'px';
        node.style.width = rect.width + 'px';
        node.style.height = height + 'px';
        document.body.classList.add('fb-dragging');
        place();
        drag.frame = requestAnimationFrame(autoScroll);
    }

    function others() {
        return Array.prototype.filter.call(list.children, function (n) {
            return n !== drag.node && n.classList.contains('fb-card');
        });
    }

    /* Where a card stands with no slide going on: offsetTop does not count the transform of a slide. */
    function restTop(n) { return n.offsetTop + n.offsetHeight / 2; }

    function place() {
        var top = drag.y - drag.offset;
        drag.node.style.top = top + 'px';
        var holder = drag.holder;
        var base = holder.offsetTop - holder.getBoundingClientRect().top;
        var middle = top + drag.height / 2 + base;
        var cards = others(), before = null;
        for (var i = 0; i < cards.length; i++) {
            if (middle < restTop(cards[i])) { before = cards[i]; break; }
        }
        if (nextCard(holder) === before) return;
        slide(cards, function () { list.insertBefore(holder, before); });
    }

    function nextCard(n) {
        for (n = n.nextSibling; n; n = n.nextSibling) if (n !== drag.node && n.classList && n.classList.contains('fb-card')) return n;
        return null;
    }

    /* The cards that make room glide to their new places. */
    function slide(cards, change) {
        var tops = cards.map(function (n) { return n.getBoundingClientRect().top; });
        change();
        cards.forEach(function (n, i) {
            var shift = tops[i] - n.getBoundingClientRect().top;
            if (!shift) return;
            n.style.transition = 'none';
            n.style.transform = 'translateY(' + shift + 'px)';
            void n.offsetHeight;
            n.style.transition = '';
            n.style.transform = '';
        });
    }

    function autoScroll() {
        if (!drag || !drag.lifted) return;
        var top = topEdge(), bottom = bottomEdge(), step = 0;
        if (drag.y < top + EDGE) step = -Math.ceil((top + EDGE - drag.y) / EDGE * 16);
        else if (drag.y > bottom - EDGE) step = Math.ceil((drag.y - bottom + EDGE) / EDGE * 16);
        if (step) {
            var was = window.pageYOffset;
            window.scrollBy(0, Math.max(Math.min(step, 24), -24));
            if (window.pageYOffset !== was) place();
        }
        drag.frame = requestAnimationFrame(autoScroll);
    }

    function dragMove(e) {
        if (!drag || e.pointerId !== drag.pointer) return;
        drag.x = e.clientX;
        drag.y = e.clientY;
        if (!drag.lifted) {
            if (Math.abs(drag.y - drag.startY) < DRAG_START) return;
            lift();
        }
        e.preventDefault();
        place();
    }

    function dragUp(e) {
        if (!drag || e.pointerId !== drag.pointer) return;
        endDrag(true);
    }

    function dragCancel() { if (drag) endDrag(false); }

    function dragKey(e) {
        if (e.key !== 'Escape' || !drag) return;
        e.preventDefault();
        e.stopPropagation();
        endDrag(false);
    }

    function endDrag(drop) {
        var d = drag;
        drag = null;
        cancelAnimationFrame(d.frame);
        d.handle.removeEventListener('pointermove', dragMove);
        d.handle.removeEventListener('pointerup', dragUp);
        d.handle.removeEventListener('pointercancel', dragCancel);
        document.removeEventListener('keydown', dragKey, true);
        try { d.handle.releasePointerCapture(d.pointer); } catch (err) { /* released already */ }
        if (!d.lifted) return;
        var to = 0;
        for (var n = list.firstChild; n && n !== d.holder; n = n.nextSibling) {
            if (n !== d.node && n.classList && n.classList.contains('fb-card')) to++;
        }
        if (d.holder.parentNode) d.holder.parentNode.removeChild(d.holder);
        d.node.classList.remove('fb-lifted');
        ['left', 'top', 'width', 'height'].forEach(function (k) { d.node.style[k] = ''; });
        Array.prototype.forEach.call(list.children, function (c) { c.style.transform = ''; c.style.transition = ''; });
        document.body.classList.remove('fb-dragging');
        var from = questions.indexOf(d.q);
        if (drop && from >= 0 && to !== from) move(from, to, true);
        else placeTools();
    }

    /* ---------------- import from Excel ---------------- */

    function initImport() {
        var panel = $('#fb-import');
        Array.prototype.forEach.call(document.querySelectorAll('[data-fb="import"]'), function (b) {
            b.addEventListener('click', function () {
                panel.hidden = !panel.hidden;
                if (!panel.hidden) panel.scrollIntoView({block: 'nearest'});
                placeTools();
            });
        });
        $('#fb-import-file').addEventListener('click', function () {
            pickFile('.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', function (f) {
                var result = $('#fb-import-result');
                result.textContent = L('Загружаю…');
                var form = new FormData();
                form.append('file', f);
                flushAll().catch(noop).then(function () {
                    return track(api('import/', {form: form}));
                }).then(function (data) {
                    questions = data.questions;
                    renderAll();
                    result.innerHTML = '';
                    result.appendChild(el('b', {text: L('Добавлено вопросов: ') + data.added}));
                    if (data.errors.length) {
                        result.appendChild(el('ul', {}, data.errors.map(function (e) {
                            return el('li', {text: L('Строка ') + e.row + ': ' + e.error});
                        })));
                    }
                }).catch(function (e) {
                    result.innerHTML = '';
                    result.appendChild(el('span', {'class': 'fb-error', text: e.message}));
                });
            });
        });
    }

    function initTools() {
        Array.prototype.forEach.call(document.querySelectorAll('[data-fb-add]'), function (b) {
            b.addEventListener('click', function () { addQuestion(b.getAttribute('data-fb-add')); });
        });
        document.addEventListener('click', function (e) {
            if (!currentId || e.target.closest('.fb-card, .fb-tools, .fb-head, .qz-ai, [role=dialog], .ui-dialog')) return;
            if (!document.body.contains(e.target)) return;
            var old = byId(currentId);
            currentId = null;
            if (old) { flush(old).catch(noop); redraw(old); }
            placeTools();
        });
    }

    /* ---------------- the tools beside the chosen card ----------------
       On a wide screen the column of tools stands level with the top of the chosen card, never above the site menu
       or below the window and never outside the builder; with no card chosen it keeps to the top of the window.
       On a phone it is a bar at the bottom of the window (builder.css). */

    var phoneQuery = window.matchMedia ? window.matchMedia('(max-width: 760px)') : null;
    var toolsFrame = 0, scrollTimer = null;

    function tools() { return $('.fb-tools'); }

    function phoneTools() { return !!(phoneQuery && phoneQuery.matches); }

    function placeTools() {
        if (toolsFrame) return;
        toolsFrame = requestAnimationFrame(function () {
            toolsFrame = 0;
            moveTools();
        });
    }

    function moveTools() {
        var bar = tools(), box = $('#fb');
        if (!bar || !box) return;
        if (phoneTools()) { bar.style.transform = ''; return; }
        var frame = box.getBoundingClientRect();
        var height = bar.offsetHeight;
        var node = currentId !== null && cardOf(currentId);
        var low = topEdge() + 12, high = bottomEdge() - height - 12;
        var want = node ? node.getBoundingClientRect().top : low;
        want = Math.max(Math.min(want, high), low);
        var shift = Math.max(Math.min(want - frame.top, frame.height - height), 0);
        bar.style.transform = shift ? 'translateY(' + Math.round(shift) + 'px)' : '';
    }

    function initFollow() {
        var bar = tools();
        if (!bar) return;
        window.addEventListener('scroll', function () {
            // while the page scrolls the tools keep up at once; they glide only when another card is chosen
            bar.classList.add('fb-tools-now');
            clearTimeout(scrollTimer);
            scrollTimer = setTimeout(function () { bar.classList.remove('fb-tools-now'); }, 150);
            placeTools();
        }, {passive: true});
        window.addEventListener('resize', placeTools);
        if (phoneQuery && phoneQuery.addEventListener) phoneQuery.addEventListener('change', placeTools);
        // a card grows as its text is typed, a picture loads: the tools stay level with it
        var box = $('#fb');
        box.addEventListener('input', placeTools);
        box.addEventListener('load', placeTools, true);
        box.addEventListener('toggle', placeTools, true);
    }

    function start() {
        initHead();
        initImport();
        initTools();
        initFollow();
        renderAll();
        $('#fb-status').textContent = '';
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
