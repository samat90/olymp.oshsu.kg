/* The student's test page: questions, saving answers, the timer, the live mode and the records of
   leaving the page, copying and screenshots (the site only records them, it does not block anything). */
(function () {
    'use strict';
    var C = window.EXAM;
    var T = window.EX_L || {};
    var S = C.settings || {};
    var Q = C.questions || [];
    var answers = C.answers || {};
    var live = !!C.live;
    var liveState = C.liveState || {status: 'lobby', index: 0};
    var current = Math.min(C.position || 0, Math.max(Q.length - 1, 0));
    var shownAt = Date.now();
    var spent = {};
    var trackers = {};   // how each written answer is entered (resources/answer_signals.js)
    var pending = {};
    var inflight = {};   // answers on their way to the server: sending waits for them too
    var timers = {};
    var leftSeconds = C.left;
    var deadlineAt = leftSeconds == null ? null : Date.now() + leftSeconds * 1000;
    var questionAt = C.questionLeft == null ? null : Date.now() + C.questionLeft * 1000;
    var questionFor = current;
    var submitting = false;
    var finished = false;
    var guarded = S.protection && S.protection !== 'off';
    var instant = !!S.instant_feedback && !live;
    var adaptive = !!S.adaptive && !live;
    var deferred = instant || adaptive;   // the answer goes when it is checked or the student moves on, not as typed
    var feedback = C.feedback || {};
    var total = adaptive ? Math.max(C.total || 0, Q.length) : Q.length;   // pages (sections are pages too)
    var shownCount = adaptive ? total : (C.total || Q.length);            // questions, without the sections
    var preview = !!C.preview;   // the teacher's look at the form: nothing is sent
    var plain = !!C.plain;       // a form that only collects answers: no numbering, sent without asking again
    var advanceFrom = null;
    var material = C.material || null;
    var materialRead = !!C.materialRead;
    var root = document.getElementById('ex-take');
    var box = document.getElementById('ex-questions');
    var foot = document.getElementById('ex-foot');
    var nav = document.getElementById('ex-nav');
    var savedLabel = document.getElementById('ex-saved');
    // All the questions on one page, or, when the form has sections, one section per page (as in Google Forms).
    var pages = (S.one_per_page || live || adaptive) ? null : splitPages();
    var page = 0;
    if (pages) pages.forEach(function (list, n) { if (list.indexOf(current) >= 0) page = n; });

    function splitPages() {
        var result = [[]];
        Q.forEach(function (q, i) {
            if (q.type === 'section' && result[result.length - 1].length) result.push([]);
            result[result.length - 1].push(i);
        });
        return result;
    }

    function fmt(text, values) {
        return String(text).replace(/%\((\w+)\)s/g, function (m, k) { return values[k] != null ? values[k] : m; });
    }

    function el(tag, attrs, children) {
        var node = document.createElement(tag);
        attrs = attrs || {};
        Object.keys(attrs).forEach(function (k) {
            var v = attrs[k];
            if (v == null || v === false) return;
            if (k === 'text') node.textContent = v;
            else if (k === 'html') node.innerHTML = v;
            else if (k === 'class') node.className = v;
            else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
            else if (v === true) node.setAttribute(k, '');
            else node.setAttribute(k, v);
        });
        (children || []).forEach(function (c) {
            if (c == null) return;
            node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
        });
        return node;
    }

    function post(url, body) {
        if (preview) return Promise.resolve({ok: true, index: body && body.index, events: 0});
        return fetch(url, {
            method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': C.csrf, 'X-Requested-With': 'fetch'},
            body: JSON.stringify(body || {})
        }).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (data) {
                if (!r.ok) {
                    var e = new Error(data.error || T.error);
                    e.status = r.status;
                    throw e;
                }
                return data;
            });
        });
    }

    var warnTimer = null;
    function warn(text) {
        var node = document.getElementById('ex-warn');
        if (!node) {
            node = el('div', {id: 'ex-warn', class: 'ex-warn', role: 'alert'});
            document.body.appendChild(node);
        }
        node.textContent = text;
        node.hidden = false;
        clearTimeout(warnTimer);
        warnTimer = setTimeout(function () { node.hidden = true; }, 3500);
    }

    function setSaved(state, text) {
        savedLabel.textContent = text || (state === 'ok' ? T.save_ok : state === 'busy' ? T.saving : T.save_bad);
        savedLabel.style.color = state === 'bad' ? '#b42318' : '';
    }

    // ------------------------------------------------------------ answers

    function isSection(q) { return q && q.type === 'section'; }

    function isAnswered(i) {
        var v = answers[String(i)];
        if (v == null || v === '') return false;
        if (Array.isArray(v)) return v.some(function (x) { return x !== null && x !== '' && !(Array.isArray(x) && !x.length); });
        return true;
    }

    function isRequired(q) { return !isSection(q) && q.type !== 'poll' && (q.required || S.required_all); }

    function trackTime() {
        var now = Date.now();
        spent[current] = (spent[current] || 0) + (now - shownAt);
        shownAt = now;
    }

    function setAnswer(i, value, delay) {
        answers[String(i)] = value;
        pending[i] = true;
        clearTimeout(timers[i]);
        if (!deferred) timers[i] = setTimeout(function () { send(i); }, delay || 0);
        if (isAnswered(i)) unmark(i);
        renderNav();
        renderProgress();
    }

    var missingNotes = {};
    // Required questions left empty: the card turns red with a line under it until it is answered.
    function markMissing(list) {
        list.forEach(function (q) {
            var node = document.getElementById('q' + (q.i + 1));
            if (!node || node.classList.contains('ex-missing')) return;
            node.classList.add('ex-missing');
            missingNotes[q.i] = node.appendChild(el('div', {class: 'ex-missing-note', role: 'alert'},
                [el('i', {class: 'fa fa-exclamation-circle', 'aria-hidden': 'true'}), T.required_one]));
        });
        var first = list.length && document.getElementById('q' + (list[0].i + 1));
        if (first) first.scrollIntoView({behavior: 'smooth', block: 'center'});
    }

    function unmark(i) {
        var node = document.getElementById('q' + (i + 1));
        if (!node || !node.classList.contains('ex-missing')) return;
        node.classList.remove('ex-missing');
        if (missingNotes[i]) { missingNotes[i].remove(); delete missingNotes[i]; }
    }

    function send(i) {
        if (finished) return Promise.resolve();
        if (!pending[i]) return Promise.resolve();
        trackTime();
        var value = answers[String(i)];
        pending[i] = false;
        setSaved('busy');
        var body = {index: i, value: value === undefined ? null : value, time_ms: spent[i] || 0};
        if (trackers[i]) body.signals = trackers[i].signals;
        var request = post(C.urls.answer, body)
            .then(function (data) {
                saved(i, data || {});
                if (!Object.keys(pending).some(function (k) { return pending[k]; })) setSaved('ok');
            }).catch(function (e) {
                if (e.status === 409) { finishedByServer(); return; }
                if (e.status === 400) { setSaved('bad', e.message); if (advanceFrom === i) advanceFrom = null; return; }
                pending[i] = true;
                setSaved('bad');
                clearTimeout(timers[i]);
                timers[i] = setTimeout(function () { send(i); }, 4000);
            });
        inflight[i] = request;
        request.then(function () { if (inflight[i] === request) delete inflight[i]; });
        return request;
    }

    function saved(i, data) {
        var again = false;
        if (data.feedback) { feedback[String(i)] = data.feedback; again = true; }
        if (data.next && data.next.i === Q.length) Q.push(data.next);
        if (advanceFrom === i) {
            advanceFrom = null;
            if (i + 1 < Q.length) { go(i + 1); return; }
        }
        if (again && !finished && (!S.one_per_page || i === current)) render();
    }

    function flush(again) {
        var waits = Object.keys(pending).filter(function (k) { return pending[k]; }).map(function (k) {
            clearTimeout(timers[k]);
            return send(Number(k));
        });
        Object.keys(inflight).forEach(function (k) { waits.push(inflight[k]); });
        return Promise.all(waits).then(function () {
            // an answer that failed is sent once more before the form goes
            if (!again && Object.keys(pending).some(function (k) { return pending[k]; })) return flush(true);
        });
    }

    // ------------------------------------------------------------ question widgets

    function optionContent(o) {
        var parts = [];
        if (o.image) parts.push(el('img', {src: o.image, alt: o.text || '', loading: 'lazy'}));
        if (o.text) parts.push(el('span', {text: o.text}));
        return parts;
    }

    function choiceWidget(q, multi) {
        var value = answers[String(q.i)];
        var chosen = multi ? (Array.isArray(value) ? value : []) : value;
        var name = 'q' + q.i;
        return el('div', {class: 'ex-opts', role: multi ? 'group' : 'radiogroup'}, q.options.map(function (o) {
            var input = el('input', {
                type: multi ? 'checkbox' : 'radio', name: name, value: o.id,
                checked: multi ? chosen.indexOf(o.id) >= 0 : chosen === o.id,
                onchange: function () {
                    if (multi) {
                        var ids = Array.prototype.slice.call(box.querySelectorAll('input[name="' + name + '"]:checked'))
                            .map(function (n) { return Number(n.value); });
                        setAnswer(q.i, ids.length ? ids : null);
                    } else {
                        setAnswer(q.i, o.id);
                    }
                }
            });
            return el('label', {class: 'ex-opt'}, [input].concat(optionContent(o)));
        }));
    }

    function orderWidget(q) {
        var byId = {};
        q.options.forEach(function (o) { byId[o.id] = o; });
        var saved = answers[String(q.i)];
        var ids = Array.isArray(saved) && saved.length === q.options.length ? saved.slice()
            : q.options.map(function (o) { return o.id; });
        var list = el('ol', {class: 'ex-order'});
        function draw() {
            list.innerHTML = '';
            ids.forEach(function (id, n) {
                var o = byId[id];
                list.appendChild(el('li', {}, [
                    el('b', {text: (n + 1) + '.'}),
                    el('span', {}, optionContent(o)),
                    el('button', {type: 'button', class: 'ex-btn ex-btn-sm', 'aria-label': T.up, disabled: n === 0,
                                  onclick: function () { move(n, -1); }}, [el('i', {class: 'fa fa-arrow-up'})]),
                    el('button', {type: 'button', class: 'ex-btn ex-btn-sm', 'aria-label': T.down,
                                  disabled: n === ids.length - 1, onclick: function () { move(n, 1); }},
                       [el('i', {class: 'fa fa-arrow-down'})])
                ]));
            });
        }
        function move(n, d) {
            var t = ids[n];
            ids[n] = ids[n + d];
            ids[n + d] = t;
            draw();
            setAnswer(q.i, ids.slice(), 400);
        }
        draw();
        return list;
    }

    function textWidget(q) {
        var value = answers[String(q.i)];
        var attrs = {class: 'ex-text-answer', 'aria-label': T.answer, placeholder: T.answer, maxlength: q.multiline ? 5000 : 300,
                     autocomplete: 'off', spellcheck: q.multiline ? 'true' : 'false',
                     oninput: function () { setAnswer(q.i, this.value.trim() ? this.value : null, 900); },
                     onblur: function () { if (pending[q.i] && !deferred) { clearTimeout(timers[q.i]); send(q.i); } }};
        var input = q.multiline ? el('textarea', Object.assign(attrs, {rows: 7})) : el('input', Object.assign(attrs, {type: 'text'}));
        input.value = value == null ? '' : value;
        if (window.AnswerSignals) {
            if (!trackers[q.i]) {
                trackers[q.i] = new window.AnswerSignals.Tracker({skipPaste: function () { return guarded && S.no_copy; }});
            }
            trackers[q.i].attach(input);
        }
        var parts = [];
        if (q.letters) {
            parts.push(el('div', {class: 'ex-muted ex-small', text: T.letters}));
            parts.push(el('div', {class: 'ex-letters'}, q.letters.map(function (l) { return el('span', {text: l}); })));
        }
        parts.push(input);
        return el('div', {style: 'margin-top:12px'}, parts);
    }

    function numberWidget(q) {
        var value = answers[String(q.i)];
        var input = el('input', {type: 'text', inputmode: 'decimal', 'aria-label': T.number, placeholder: T.number,
                                 autocomplete: 'off', style: 'max-width:220px',
                                 oninput: function () {
                                     var v = this.value.trim().replace(',', '.');
                                     setAnswer(q.i, v === '' ? null : v, 700);
                                 }});
        input.value = value == null ? '' : String(value);
        return el('div', {class: 'ex-inline', style: 'margin-top:12px'}, [input, q.unit ? el('b', {text: q.unit}) : null]);
    }

    function sliderWidget(q) {
        var s = q.slider;
        var value = answers[String(q.i)];
        var out = el('output', {text: value == null ? '—' : value + (s.unit ? ' ' + s.unit : '')});
        var input = el('input', {type: 'range', min: s.min, max: s.max, step: s.step, 'aria-label': T.answer,
                                 oninput: function () {
                                     out.textContent = this.value + (s.unit ? ' ' + s.unit : '');
                                     setAnswer(q.i, Number(this.value), 500);
                                 }});
        input.value = value == null ? (Number(s.min) + Number(s.max)) / 2 : value;
        return el('div', {class: 'ex-slider'}, [out, input]);
    }

    function pinWidget(q) {
        var value = answers[String(q.i)];
        var mark = el('b', {hidden: !value});
        var img = el('img', {src: q.image, alt: ''});
        function place(v) {
            mark.hidden = false;
            mark.style.left = v.x + '%';
            mark.style.top = v.y + '%';
        }
        if (value) place(value);
        var wrap = el('div', {class: 'ex-pin', onclick: function (e) {
            var r = img.getBoundingClientRect();
            var v = {x: Math.round(1000 * (e.clientX - r.left) / r.width) / 10,
                     y: Math.round(1000 * (e.clientY - r.top) / r.height) / 10};
            place(v);
            setAnswer(q.i, v);
        }}, [img, mark]);
        return el('div', {}, [el('div', {class: 'ex-muted ex-small', text: T.tap_pin}), wrap]);
    }

    function matchWidget(q) {
        var saved = answers[String(q.i)];
        var picks = Array.isArray(saved) && saved.length === q.match.left.length ? saved.slice()
            : q.match.left.map(function () { return null; });
        return el('div', {class: 'ex-match'}, q.match.left.map(function (left, n) {
            var select = el('select', {'aria-label': left, onchange: function () {
                picks[n] = this.value === '' ? null : Number(this.value);
                setAnswer(q.i, picks.some(function (p) { return p !== null; }) ? picks.slice() : null);
            }}, [el('option', {value: '', text: '— ' + T.choose + ' —'})].concat(q.match.right.map(function (r) {
                return el('option', {value: r.i, text: r.text, selected: picks[n] === r.i});
            })));
            return el('div', {class: 'ex-match-row'}, [el('span', {text: left}), el('i', {class: 'fa fa-long-arrow-right ex-muted'}), select]);
        }));
    }

    function fillWidget(q) {
        var blanks = q.fill.filter(function (p) { return p === null; }).length;
        var saved = answers[String(q.i)];
        var texts = Array.isArray(saved) && saved.length === blanks ? saved.slice() : new Array(blanks).fill('');
        var n = 0;
        return el('div', {class: 'ex-fill'}, q.fill.map(function (part) {
            if (part !== null) return document.createTextNode(part);
            var k = n++;
            var input = el('input', {type: 'text', autocomplete: 'off', 'aria-label': T.answer + ' ' + (k + 1), oninput: function () {
                texts[k] = this.value;
                setAnswer(q.i, texts.some(function (t) { return t.trim(); }) ? texts.slice() : null, 900);
            }});
            input.value = texts[k] || '';
            return input;
        }));
    }

    function dropdownWidget(q) {
        var value = answers[String(q.i)];
        var select = el('select', {class: 'ex-select', 'aria-label': T.choose, onchange: function () {
            setAnswer(q.i, this.value === '' ? null : Number(this.value));
        }}, [el('option', {value: '', text: '— ' + T.choose + ' —'})].concat(q.options.map(function (o) {
            return el('option', {value: o.id, text: o.text, selected: value === o.id});
        })));
        return el('div', {class: 'ex-dropdown'}, [select]);
    }

    function scaleWidget(q) {
        var value = answers[String(q.i)];
        var cells = [];
        for (var v = q.scale.min; v <= q.scale.max; v++) {
            (function (v) {
                cells.push(el('label', {class: 'ex-scale-cell'}, [
                    el('span', {text: String(v)}),
                    el('input', {type: 'radio', name: 'q' + q.i, value: v, checked: value === v, 'aria-label': String(v),
                                 onchange: function () { setAnswer(q.i, v); }})
                ]));
            })(v);
        }
        return el('div', {class: 'ex-scale', role: 'radiogroup'}, [
            q.scale.left ? el('span', {class: 'ex-scale-label', text: q.scale.left}) : null,
            el('div', {class: 'ex-scale-row'}, cells),
            q.scale.right ? el('span', {class: 'ex-scale-label', text: q.scale.right}) : null
        ]);
    }

    function gridWidget(q) {
        var rows = q.grid.rows, cols = q.grid.cols, multi = q.grid.multi;
        var saved = answers[String(q.i)];
        var value = Array.isArray(saved) && saved.length === rows.length ? saved.slice()
            : rows.map(function () { return multi ? [] : null; });
        function changed() {
            var any = value.some(function (c) { return c !== null && !(Array.isArray(c) && !c.length); });
            setAnswer(q.i, any ? value.map(function (c) { return Array.isArray(c) ? c.slice() : c; }) : null);
        }
        var head = el('tr', {}, [el('th')].concat(cols.map(function (c) { return el('th', {text: c, scope: 'col'}); })));
        var body = rows.map(function (r, ri) {
            return el('tr', {}, [el('th', {text: r, scope: 'row'})].concat(cols.map(function (c, ci) {
                var checked = multi ? (value[ri] || []).indexOf(ci) >= 0 : value[ri] === ci;
                return el('td', {}, [el('input', {
                    type: multi ? 'checkbox' : 'radio', name: 'q' + q.i + 'r' + ri, checked: checked, 'aria-label': r + ': ' + c,
                    onchange: function () {
                        if (multi) {
                            var cell = (value[ri] || []).filter(function (x) { return x !== ci; });
                            if (this.checked) cell.push(ci);
                            value[ri] = cell.sort(function (a, b) { return a - b; });
                        } else {
                            value[ri] = ci;
                        }
                        changed();
                    }})]);
            })));
        });
        return el('div', {class: 'ex-grid'}, [el('table', {}, [el('thead', {}, [head]), el('tbody', {}, body)])]);
    }

    function fieldWidget(q) {
        var value = answers[String(q.i)];
        var input = el('input', {type: q.field, class: 'ex-field-' + q.field, 'aria-label': T.answer, value: value || '',
            onchange: function () { setAnswer(q.i, this.value || null); }});
        return el('div', {class: 'ex-date'}, [input]);
    }

    function fileWidget(q) {
        var value = answers[String(q.i)];
        var box = el('div', {class: 'ex-file'});
        function draw() {
            box.innerHTML = '';
            var current = answers[String(q.i)];
            if (current && current.name) {
                box.appendChild(el('div', {class: 'ex-file-name'}, [el('i', {class: 'fa fa-paperclip'}), ' ' + current.name,
                    el('button', {type: 'button', class: 'ex-btn ex-btn-sm', text: T.file_remove, onclick: function () {
                        setAnswer(q.i, null);
                        draw();
                    }})]));
            }
            var picker = el('input', {type: 'file', accept: q.file.accept || '', 'aria-label': T.file_pick, hidden: true,
                onchange: function () {
                    var f = picker.files[0];
                    if (!f) return;
                    if (f.size > q.file.size * 1024 * 1024) { warn(fmt(T.file_big, {n: q.file.size})); return; }
                    upload(q, f, draw);
                }});
            box.appendChild(picker);
            box.appendChild(el('button', {type: 'button', class: 'ex-btn', onclick: function () { picker.click(); }},
                [el('i', {class: 'fa fa-upload'}), ' ' + (current && current.name ? T.file_change : T.file_pick)]));
            box.appendChild(el('span', {class: 'ex-muted ex-small', text: fmt(T.file_limit, {n: q.file.size})}));
        }
        draw();
        return box;
    }

    function upload(q, file, done) {
        if (preview) { answers[String(q.i)] = {name: file.name, size: file.size}; renderNav(); renderProgress(); done(); return; }
        var form = new FormData();
        form.append('index', q.i);
        form.append('file', file);
        form.append('time_ms', spent[q.i] || 0);
        setSaved('busy', T.uploading);
        fetch(C.urls.upload, {method: 'POST', credentials: 'same-origin', body: form,
                              headers: {'X-CSRFToken': C.csrf, 'X-Requested-With': 'fetch'}})
            .then(function (r) {
                return r.json().catch(function () { return {}; }).then(function (data) {
                    if (!r.ok) { var e = new Error(data.error || T.error); e.status = r.status; throw e; }
                    return data;
                });
            }).then(function (data) {
                answers[String(q.i)] = data.value;
                setSaved('ok');
                renderNav();
                renderProgress();
                done();
            }).catch(function (e) {
                if (e.status === 409) { finishedByServer(); return; }
                setSaved('bad', e.message);
            });
    }

    function widget(q) {
        if (q.type === 'dropdown') return dropdownWidget(q);
        if (q.scale) return scaleWidget(q);
        if (q.grid) return gridWidget(q);
        if (q.field) return fieldWidget(q);
        if (q.file) return fileWidget(q);
        if (q.match) return matchWidget(q);
        if (q.fill) return fillWidget(q);
        if (q.type === 'number') return numberWidget(q);
        if (q.slider) return sliderWidget(q);
        if (q.type === 'pin') return pinWidget(q);
        if (q.input || q.letters) return textWidget(q);
        if (q.type === 'order') return orderWidget(q);
        return choiceWidget(q, q.type === 'multi');
    }

    function sectionCard(q) {
        var body = [];
        if (q.title) body.push(el('h2', {class: 'ex-section-title', text: q.title}));
        if (q.text) body.push(el('div', {class: 'ex-question-text', html: q.text}));
        if (q.image) body.push(el('img', {class: 'ex-qimg', src: q.image, alt: '', loading: 'lazy'}));
        if (q.video) {
            body.push(el('div', {style: 'position:relative;padding-top:56.25%;margin-top:10px'}, [el('iframe', {
                src: 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(q.video.id) + '?start=' + (q.video.start || 0),
                style: 'position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:8px', allowfullscreen: true,
                title: 'video'
            })]));
        }
        return el('section', {class: 'ex-question ex-section', id: 'q' + (q.i + 1)}, body);
    }

    function questionCard(q) {
        if (isSection(q)) return sectionCard(q);
        if (plain) return plainCard(q);
        var head = [el('span', {text: fmt(T.question, {n: q.num || q.i + 1, t: shownCount})})];
        var right = [];
        if (isRequired(q)) right.push(el('span', {class: 'ex-badge ex-badge-warn', text: T.required}));
        if (q.scored && q.points) right.push(el('span', {class: 'ex-badge', text: fmt(T.points, {p: q.points})}));
        head.push(el('span', {class: 'ex-inline'}, right));
        var body = [el('div', {class: 'ex-question-head'}, head), el('div', {class: 'ex-question-text', html: q.text})];
        if (q.code) body.push(el('pre', {text: q.code}));
        if (q.image && q.type !== 'pin') body.push(el('img', {class: 'ex-qimg', src: q.image, alt: '', loading: 'lazy'}));
        if (q.video) {
            body.push(el('div', {style: 'position:relative;padding-top:56.25%;margin-top:10px'}, [el('iframe', {
                src: 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(q.video.id) + '?start=' + (q.video.start || 0),
                style: 'position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:8px', allowfullscreen: true,
                title: 'video'
            })]));
        }
        var fb = instant && feedback[String(q.i)];
        if (fb) {
            body.push(el('fieldset', {class: 'ex-locked', disabled: true}, [widget(q)]));
            body.push(feedbackBox(fb));
        } else {
            body.push(widget(q));
            if (instant && q.scored) {
                body.push(el('button', {type: 'button', class: 'ex-btn ex-check-btn', text: T.check, onclick: function () {
                    if (!isAnswered(q.i)) return;
                    trackTime();
                    pending[q.i] = true;
                    send(q.i);
                }}));
            }
        }
        return el('section', {class: 'ex-question', id: 'q' + (q.i + 1)}, body);
    }

    // A question of a form as in Google Forms: its text with a red star when it is required, then the answer.
    function plainCard(q) {
        var title = [el('div', {class: 'ex-question-text', html: q.text})];
        if (isRequired(q)) title.push(el('span', {class: 'ex-req-star', title: T.required, 'aria-label': T.required, text: '*'}));
        var body = [el('div', {class: 'ex-question-title'}, title)];
        if (q.code) body.push(el('pre', {text: q.code}));
        if (q.image && q.type !== 'pin') body.push(el('img', {class: 'ex-qimg', src: q.image, alt: '', loading: 'lazy'}));
        if (q.video) {
            body.push(el('div', {style: 'position:relative;padding-top:56.25%;margin-top:10px'}, [el('iframe', {
                src: 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(q.video.id) + '?start=' + (q.video.start || 0),
                style: 'position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:8px', allowfullscreen: true,
                title: 'video'
            })]));
        }
        body.push(widget(q));
        return el('section', {class: 'ex-question ex-plain', id: 'q' + (q.i + 1)}, body);
    }

    function feedbackBox(fb) {
        var title = fb.right ? T.fb_right : fb.partial ? T.fb_partial : T.fb_wrong;
        return el('div', {class: 'ex-feedback ' + (fb.right ? 'ex-feedback-good' : 'ex-feedback-bad'), role: 'status'}, [
            el('b', {text: title}),
            !fb.right && fb.correct ? el('div', {text: T.fb_correct + ' ' + fb.correct}) : null,
            fb.explanation ? el('div', {class: 'ex-feedback-text', html: fb.explanation}) : null
        ]);
    }

    function materialCard(open) {
        var parts = [];
        if (material.video) {
            parts.push(el('div', {style: 'position:relative;padding-top:56.25%;margin:10px 0'}, [el('iframe', {
                src: 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(material.video.id) + '?start=' + (material.video.start || 0),
                style: 'position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:8px', allowfullscreen: true,
                title: 'video'
            })]));
        }
        if (material.html) parts.push(el('div', {class: 'ex-material-text', html: material.html}));
        if (open) return el('section', {class: 'ex-card ex-material'}, parts);
        return el('details', {class: 'ex-card ex-material'}, [el('summary', {text: T.material})].concat(parts));
    }

    function renderMaterial() {
        box.appendChild(materialCard(true));
        foot.appendChild(el('span'));
        foot.appendChild(el('button', {type: 'button', class: 'ex-btn ex-btn-primary ex-btn-lg', text: T.to_questions, onclick: function () {
            this.disabled = true;
            var button = this;
            post(C.urls.event, {kind: 'read'}).then(function () {
                materialRead = true;
                shownAt = Date.now();
                render();
                window.scrollTo({top: 0, behavior: 'smooth'});
            }).catch(function (e) { button.disabled = false; setSaved('bad', e.message); });
        }}));
    }

    // ------------------------------------------------------------ pages

    function canGoTo(i) {
        if (live) return false;
        if (S.navigation === 'forward') return i >= current;
        return true;
    }

    function forward() {
        if (adaptive && current === Q.length - 1 && Q.length < total) {
            // The next question is chosen by the server from this answer.
            trackTime();
            if (!isAnswered(current)) answers[String(current)] = null;
            pending[current] = true;
            advanceFrom = current;
            clearTimeout(timers[current]);
            send(current);
            return;
        }
        go(current + 1);
    }

    function go(i) {
        if (i < 0 || i >= Q.length || !canGoTo(i)) return;
        trackTime();
        if (S.navigation === 'forward' && i > current && !isAnswered(current) && !pending[current]) {
            pending[current] = true;   // an empty answer: the server moves on too, the question stays unanswered
            answers[String(current)] = null;
        }
        if (pending[current]) { clearTimeout(timers[current]); send(current); }
        current = i;
        if (S.question_seconds && !live) {
            questionAt = Date.now() + S.question_seconds * 1000;
            questionFor = current;
        }
        render();
        window.scrollTo({top: 0, behavior: 'smooth'});
    }

    function renderNav() {
        if (live || !S.one_per_page || Q.length < 2) { nav.classList.add('ex-hidden'); return; }
        nav.classList.remove('ex-hidden');
        nav.innerHTML = '';
        Q.forEach(function (q) {
            nav.appendChild(el('button', {
                type: 'button', text: isSection(q) ? '§' : String(q.num || q.i + 1),
                class: (isAnswered(q.i) || isSection(q) ? 'ex-done' : '') + (q.i === current ? ' ex-cur' : ''),
                disabled: !canGoTo(q.i), 'aria-current': q.i === current ? 'step' : null,
                onclick: function () { go(q.i); }
            }));
        });
    }

    function renderProgress() {
        var bar = document.getElementById('ex-progress');
        if (!S.progress || live || (pages && pages.length < 2)) { bar.classList.add('ex-hidden'); return; }
        bar.classList.remove('ex-hidden');
        if (pages) { bar.firstChild.style.width = 100 * (page + 1) / pages.length + '%'; return; }
        var done = Q.filter(function (q) { return !isSection(q) && isAnswered(q.i); }).length;
        bar.firstChild.style.width = (shownCount ? 100 * done / shownCount : 0) + '%';
    }

    function submitButton() {
        return el('button', {type: 'button', class: 'ex-btn ex-btn-good ex-btn-lg', text: T.submit, onclick: function () { submit(false); }});
    }

    function render() {
        if (finished) return;
        box.innerHTML = '';
        foot.innerHTML = '';
        if (live) { renderLive(); return; }
        if (material && !materialRead) { renderMaterial(); return; }
        if (material) box.appendChild(materialCard(false));
        if (S.one_per_page) {
            box.appendChild(questionCard(Q[current]));
            var last = current === total - 1;
            foot.appendChild(el('div', {class: 'ex-actions'}, [
                S.navigation !== 'forward' && current > 0 ? el('button', {type: 'button', class: 'ex-btn ex-btn-lg', onclick: function () { go(current - 1); }},
                    [el('i', {class: 'fa fa-angle-left'}), ' ' + T.prev]) : null
            ]));
            foot.appendChild(last ? submitButton() : el('button', {type: 'button', class: 'ex-btn ex-btn-primary ex-btn-lg', onclick: forward},
                [T.next + ' ', el('i', {class: 'fa fa-angle-right'})]));
        } else if (pages && pages.length > 1) {
            pages[page].forEach(function (i) { box.appendChild(questionCard(Q[i])); });
            var lastPage = page === pages.length - 1;
            foot.appendChild(el('div', {class: 'ex-actions'}, [
                page > 0 ? el('button', {type: 'button', class: 'ex-btn ex-btn-lg', onclick: function () { turnPage(page - 1); }},
                    [el('i', {class: 'fa fa-angle-left'}), ' ' + T.prev]) : null,
                el('span', {class: 'ex-page-steps', text: fmt(T.page, {n: page + 1, t: pages.length})})
            ]));
            foot.appendChild(lastPage ? submitButton() : el('button', {type: 'button', class: 'ex-btn ex-btn-primary ex-btn-lg', onclick: nextPage},
                [T.next + ' ', el('i', {class: 'fa fa-angle-right'})]));
        } else {
            Q.forEach(function (q) { box.appendChild(questionCard(q)); });
            foot.appendChild(el('span'));
            foot.appendChild(submitButton());
        }
        var note = document.getElementById('ex-req-note');
        if (note) note.classList.toggle('ex-hidden', !Q.some(isRequired));
        shownAt = Date.now();
        renderNav();
        renderProgress();
    }

    function missingOn(list) {
        return list.map(function (i) { return Q[i]; }).filter(function (q) { return isRequired(q) && !isAnswered(q.i); });
    }

    function nextPage() {
        var missing = missingOn(pages[page]);
        if (missing.length) { markMissing(missing); return; }
        turnPage(page + 1);
    }

    function turnPage(n) {
        if (n < 0 || n >= pages.length) return;
        trackTime();
        flush();
        page = n;
        render();
        window.scrollTo({top: 0, behavior: 'smooth'});
    }

    // ------------------------------------------------------------ live mode

    function renderLive() {
        var st = liveState || {};
        if (st.status === 'finished') { finishedByServer(T.finished); return; }
        if (st.status !== 'question' || st.index >= Q.length) {
            box.appendChild(el('div', {class: 'ex-card ex-wait'}, [el('i', {class: 'fa fa-hourglass-half'}), el('p', {text: T.wait, style: 'margin-top:10px'})]));
            return;
        }
        current = st.index;
        box.appendChild(questionCard(Q[current]));
        shownAt = Date.now();
        if (isAnswered(current)) foot.appendChild(el('span', {class: 'ex-muted', text: T.wait_next}));
    }

    function pollLive() {
        if (finished) return;
        fetch(C.urls.state, {credentials: 'same-origin', cache: 'no-store'}).then(function (r) { return r.json(); }).then(function (data) {
            if (!data.active) { location.href = data.url || C.urls.start; return; }
            var st = data.live || {};
            var changed = st.status !== liveState.status || st.index !== liveState.index;
            liveState = st;
            if (S.question_seconds) {
                questionAt = data.question_left == null ? null : Date.now() + data.question_left * 1000;
                questionFor = st.index;
            }
            if (data.events != null) showEvents(data.events);
            if (changed) {
                if (pending[current]) send(current);
                render();
            }
        }).catch(function () {}).then(function () { setTimeout(pollLive, 2000); });
    }

    // ------------------------------------------------------------ timer and finishing

    function tick() {
        if (deadlineAt == null || finished) return;
        var left = Math.max(0, Math.round((deadlineAt - Date.now()) / 1000));
        var node = document.getElementById('ex-timer');
        node.classList.remove('ex-hidden');
        var h = Math.floor(left / 3600), m = Math.floor(left % 3600 / 60), s = left % 60;
        node.textContent = (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s).padStart(2, '0');
        node.classList.toggle('ex-late', left <= 60);
        if (left === 60) warn(T.left_min);
        if (left <= 0) {
            warn(T.time_up);
            submit(true);
            return;
        }
        setTimeout(tick, 1000);
    }

    function questionTick() {
        var node = document.getElementById('ex-qtimer');
        if (finished || !S.question_seconds || questionAt == null) {
            node.classList.add('ex-hidden');
        } else {
            var left = Math.max(0, Math.round((questionAt - Date.now()) / 1000));
            node.classList.remove('ex-hidden');
            node.textContent = fmt(T.q_left, {s: left});
            node.classList.toggle('ex-late', left <= 5);
            if (left <= 0 && questionFor === current) {
                questionAt = null;
                if (live) {
                    if (!isAnswered(current)) warn(T.closed);
                } else if (current < total - 1) {
                    warn(T.q_over);
                    forward();
                } else {
                    warn(T.time_up);
                    submit(true);
                }
            }
        }
        if (!finished) setTimeout(questionTick, 500);
    }

    function syncState() {
        if (finished || live) return;
        fetch(C.urls.state, {credentials: 'same-origin', cache: 'no-store'}).then(function (r) { return r.json(); }).then(function (data) {
            if (!data.active) { finishedByServer(); return; }
            if (data.left != null) deadlineAt = Date.now() + data.left * 1000;
            if (data.events != null) showEvents(data.events);
        }).catch(function () {}).then(function () { setTimeout(syncState, 30000); });
    }

    function finishedByServer(text) {
        if (finished) return;
        finished = true;
        box.innerHTML = '';
        foot.innerHTML = '';
        box.appendChild(el('div', {class: 'ex-card ex-wait'}, [el('i', {class: 'fa fa-check-circle'}), el('p', {text: text || T.sending, style: 'margin-top:10px'})]));
        fetch(C.urls.state, {credentials: 'same-origin', cache: 'no-store'}).then(function (r) { return r.json(); }).then(function (data) {
            location.href = data.url || C.urls.start;
        }).catch(function () { location.href = C.urls.start; });
    }

    function submit(byTimer) {
        if (submitting || finished) return;
        if (byTimer) return handIn(true);
        var required = Q.filter(function (q) { return isRequired(q) && !isAnswered(q.i); });
        if (required.length) {
            warn(fmt(T.required_left, {n: required.length}));
            if (S.one_per_page) go(required[0].i);
            else {
                if (pages && pages[page].indexOf(required[0].i) < 0) {
                    pages.forEach(function (list, n) { if (list.indexOf(required[0].i) >= 0) page = n; });
                    render();
                }
                markMissing(required.filter(function (q) { return document.getElementById('q' + (q.i + 1)); }));
            }
            return;
        }
        if (preview) { warn(T.preview_done); return; }
        if (plain) { handIn(false); return; }   // as in Google Forms: «Отправить» sends at once
        var missing = Q.filter(function (q) { return !isSection(q) && !isAnswered(q.i); }).length;
        var text = T.confirm + (missing ? '\n' + fmt(T.unanswered, {n: missing}) : '');
        var ask = window.OlympUI ? window.OlympUI.confirm(text, {danger: false}) : Promise.resolve(window.confirm(text));
        ask.then(function (yes) { if (yes) handIn(false); });
    }

    // The whole work goes to the server (one name per function: a second `send` would replace the one above).
    function handIn(byTimer) {
        if (submitting || finished) return;
        submitting = true;
        trackTime();
        setSaved('busy', T.sending);
        flush().then(function () {
            return post(C.urls.submit, {timer: !!byTimer});
        }).then(function (data) {
            finished = true;
            exitFullscreen();
            location.href = data.url;
        }).catch(function (e) {
            submitting = false;
            if (e.status === 409) { finishedByServer(); return; }
            setSaved('bad', e.message);
            if (byTimer) setTimeout(function () { submit(true); }, 3000);
            else window.alert(e.message);
        });
    }

    // ------------------------------------------------------------ honest work: records only

    function showEvents(n) {
        if (!S.show_violations) return;
        var node = document.getElementById('ex-events');
        node.classList.toggle('ex-hidden', !n);
        var icon = document.createElement('i');
        icon.className = 'fa fa-eye';
        icon.setAttribute('aria-hidden', 'true');
        node.textContent = ' ' + n;
        node.insertBefore(icon, node.firstChild);
        node.title = fmt(T.events, {n: n});
        node.setAttribute('aria-label', node.title);
    }

    var lastHidden = 0;
    function record(kind, detail, message) {
        if (finished || submitting) return;
        if (message) warn(message);
        post(C.urls.event, {kind: kind, detail: detail || ''}).then(function (data) {
            if (data.events != null) showEvents(data.events);
            if (data.limit) {
                if (data.active === false) finishedByServer(T.left_out);
                else warn(fmt(T.warn_leaves, {n: data.leaves, limit: data.limit}));
            }
        }).catch(function () {});
    }

    function exitFullscreen() {
        if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
    }

    function hideQuestions(hidden) {
        root.classList.toggle('ex-blurred', !!hidden);
    }

    function guard() {
        if (!guarded) return;
        if (S.no_copy) root.classList.add('ex-guarded');
        if (S.blur) {
            // Snipping tools take the focus first: the picture they make has no question on it.
            window.addEventListener('blur', function () {
                var active = document.activeElement;
                if (active && active.tagName === 'IFRAME') return;   // the video of the question took the focus
                hideQuestions(true);
            });
            window.addEventListener('focus', function () { hideQuestions(false); });
            document.addEventListener('visibilitychange', function () {
                hideQuestions(document.visibilityState === 'hidden');
            });
            if (!document.hasFocus()) hideQuestions(true);
            root.addEventListener('pointerdown', function () { hideQuestions(false); });
        }
        if (S.track_leave) {
            document.addEventListener('visibilitychange', function () {
                if (document.visibilityState === 'hidden') {
                    lastHidden = Date.now();
                    record('hidden');
                } else if (Date.now() - lastHidden > 300) {
                    warn(T.warn_leave);
                }
            });
            window.addEventListener('blur', function () {
                setTimeout(function () {
                    if (document.visibilityState === 'visible' && Date.now() - lastHidden > 1500 && !document.hasFocus()) {
                        record('blur', '', T.warn_leave);
                    }
                }, 250);
            });
        }
        if (S.no_copy) {
            ['copy', 'cut'].forEach(function (name) {
                document.addEventListener(name, function (e) {
                    e.preventDefault();
                    record('copy', '', T.warn_copy);
                });
            });
            document.addEventListener('paste', function (e) {
                e.preventDefault();
                record('paste', '', T.warn_copy);
            });
            document.addEventListener('contextmenu', function (e) {
                e.preventDefault();
                record('context');
            });
            document.addEventListener('dragstart', function (e) { e.preventDefault(); });
        }
        if (S.printscreen) {
            document.addEventListener('keyup', function (e) {
                if (e.key === 'PrintScreen') {
                    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText('').catch(function () {});
                    record('printscreen', '', T.warn_print);
                }
            });
            document.addEventListener('keydown', function (e) {
                var k = (e.key || '').toLowerCase();
                if ((e.metaKey && e.shiftKey && (k === '3' || k === '4' || k === '5' || k === 's')) || k === 'printscreen') {
                    record('printscreen', k, T.warn_print);
                }
            });
        }
        if (S.watermark && C.watermark) {
            var mark = el('div', {class: 'ex-watermark', 'aria-hidden': 'true'});
            for (var n = 0; n < 40; n++) mark.appendChild(el('span', {text: C.watermark}));
            document.body.appendChild(mark);
        }
        if (S.fullscreen && document.documentElement.requestFullscreen && !document.fullscreenElement) {
            var overlay = el('div', {class: 'ex-overlay'}, [el('div', {class: 'ex-card ex-center'}, [
                el('h2', {text: T.full_title}),
                el('button', {type: 'button', class: 'ex-btn ex-btn-primary ex-btn-lg', text: T.full_go, onclick: function () {
                    document.documentElement.requestFullscreen().catch(function () {});
                    overlay.remove();
                }})
            ])]);
            document.body.appendChild(overlay);
            document.addEventListener('fullscreenchange', function () {
                if (!document.fullscreenElement && !finished && !submitting) record('fullscreen', '', T.warn_full);
            });
        }
    }

    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'hidden' && trackers[current]) trackers[current].left();
    });

    function start() {
        if (!Q.length) { if (preview) { box.innerHTML = ''; return; } finishedByServer(); return; }
        if (preview) { render(); return; }
        guard();
        showEvents(C.events || 0);
        render();
        tick();
        questionTick();
        if (live) pollLive();
        else setTimeout(syncState, 30000);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
