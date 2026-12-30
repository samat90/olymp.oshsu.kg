/* PyLand: a small tkinter for the browser: windows, labels, buttons, entries and a canvas. The module gives events;
 * the view (below, only in a browser) builds the window on the field. Buttons call the program's functions back.
 */
(function (root) {
    'use strict';

    var node = typeof module !== 'undefined' && module.exports;
    var interp = node ? require('./interp.js') : root.PyLand.interp;
    var kit = interp.kit, fail = kit.fail, PyBuiltin = kit.PyBuiltin, PyModule = kit.PyModule;

    var MAX_ACTIONS = 8000;
    var MAX_WIDGETS = 300;
    var CONSTANTS = {
        END: 'end', LEFT: 'left', RIGHT: 'right', TOP: 'top', BOTTOM: 'bottom', BOTH: 'both', X: 'x', Y: 'y',
        CENTER: 'center', N: 'n', S: 's', E: 'e', W: 'w', NW: 'nw', NE: 'ne', SW: 'sw', SE: 'se',
        NORMAL: 'normal', DISABLED: 'disabled', HORIZONTAL: 'horizontal', VERTICAL: 'vertical'
    };
    var OPTIONS = ['text', 'bg', 'background', 'fg', 'foreground', 'font', 'width', 'height', 'command',
                   'textvariable', 'state', 'padx', 'pady', 'justify', 'anchor', 'relief', 'bd', 'cursor',
                   'activebackground', 'activeforeground', 'borderwidth', 'highlightthickness', 'show', 'wraplength'];
    var ITEM_OPTIONS = ['fill', 'outline', 'width', 'text', 'font', 'anchor', 'dash', 'tags', 'arrow', 'smooth',
                        'justify'];

    function num(v, name, line) {
        if (!kit.isNumber(v)) fail(name + ': нужно число', line);
        return kit.toNum(v);
    }

    function members(table) {
        var out = {};
        Object.keys(table).forEach(function (name) { out[name] = new PyBuiltin(name, table[name]); });
        return out;
    }

    /** Options as plain values for the view: strings, numbers, a font as "bold 14px Arial"; functions stay. */
    function plainOptions(kw, allowed, line, name) {
        var out = {};
        Object.keys(kw).forEach(function (key) {
            if (allowed.indexOf(key) < 0) fail(name + ': нет параметра «' + key + '»', line);
            var v = kw[key];
            if (key === 'background') key = 'bg';
            if (key === 'foreground') key = 'fg';
            if (key === 'font') out.font = font(v, line);
            else if (key === 'command' || key === 'textvariable') out[key] = v;
            else if (v === null) out[key] = '';
            else if (kit.isNumber(v)) out[key] = kit.toNum(v);
            else if (typeof v === 'string') out[key] = v;
            else out[key] = kit.str(v);
        });
        return out;
    }

    function font(v, line) {
        var parts = typeof v === 'string' ? v.split(/\s+/) : kit.toList(v, line).map(kit.str);
        var family = parts[0] || 'Arial', size = parseFloat(parts[1]) || 10, style = parts.slice(2).join(' ');
        return (/bold/.test(style) ? 'bold ' : '') + (/italic/.test(style) ? 'italic ' : '') +
            Math.max(6, Math.min(80, Math.abs(size) * 1.33)).toFixed(0) + 'px "' + family.replace(/"/g, '') +
            '", sans-serif';
    }

    function coords(args, name, line) {
        var list = [];
        args.forEach(function (a) {
            if (kit.isNumber(a)) list.push(kit.toNum(a));
            else kit.toList(a, line).forEach(function (b) {
                if (kit.isNumber(b)) list.push(kit.toNum(b));
                else kit.toList(b, line).forEach(function (c) { list.push(num(c, name, line)); });
            });
        });
        if (list.length % 2) fail(name + ': координаты идут парами x, y', line);
        return list;
    }

    /** Everything one program built: windows, widgets, variables. */
    function App(interpreter) {
        this.interp = interpreter;
        this.actions = 0;
        this.next = 0;
        this.widgets = 0;
    }

    App.prototype.emit = function (event, line) {
        if (++this.actions > MAX_ACTIONS) fail('Окно получило слишком много команд', line);
        event.type = 'tk';
        this.interp.emit(event);
    };

    App.prototype.variable = function (kind, args, kw, line) {
        var app = this;
        args = args.filter(function (x) { return !(x && x.widgetId); });
        var value = args.length ? args[0] : kw.value !== undefined ? kw.value : kind === 'str' ? '' : 0;
        var v = new PyModule(kind === 'str' ? 'StringVar' : kind === 'int' ? 'IntVar' : 'DoubleVar', null);
        v.watchers = [];
        v.members = members({
            get: function () { return v.value; },
            set: function (a, k, at) {
                if (a.length !== 1) fail('set: нужно одно значение', at);
                v.value = kind === 'str' ? kit.str(a[0]) : a[0];
                v.watchers.forEach(function (w) {
                    if (w.name === 'Entry') {
                        w.value = kit.str(v.value);
                        app.emit({op: 'value', w: w.widgetId, value: w.value}, at);
                    } else app.emit({op: 'config', w: w.widgetId, opts: {text: kit.str(v.value)}}, at);
                });
                return null;
            }
        });
        v.value = kind === 'str' ? kit.str(value) : value;
        return v;
    };

    App.prototype.widget = function (kind, args, kw, line) {
        var app = this;
        if (++this.widgets > MAX_WIDGETS) fail('Слишком много элементов окна', line);
        var parent = null;
        if (kind !== 'Tk') {
            parent = args[0];
            if (!parent || !parent.widgetId) fail(kind + ': первым напиши окно, например ' + kind + '(окно)', line);
        }
        var id = ++this.next;
        var w = new PyModule(kind, null);
        w.widgetId = id;
        w.value = '';
        w.items = 0;
        var opts = plainOptions(kw, kind === 'Tk' ? ['bg', 'background'] : OPTIONS, line, kind);
        if (opts.textvariable && opts.textvariable.watchers) {
            opts.textvariable.watchers.push(w);
            w.variable = opts.textvariable;
            opts.text = kit.str(opts.textvariable.value);
            if (kind === 'Entry') w.value = opts.text;
        }
        delete opts.textvariable;
        if (kind === 'Tk') this.emit({op: 'window', w: id, opts: opts}, line);
        else this.emit({op: 'widget', w: id, parent: parent.widgetId, kind: kind, opts: opts, model: w}, line);

        function layout(how, allowed) {
            return function (a, k, at) {
                app.emit({op: 'layout', w: id, how: how, opts: plainOptions(k, allowed, at, how)}, at);
                return null;
            };
        }

        function config(a, k, at) {
            var o = plainOptions(k, kind === 'Tk' ? ['bg', 'background'] : OPTIONS, at, 'config');
            delete o.textvariable;
            if (o.text !== undefined) w.text = o.text;
            app.emit({op: 'config', w: id, opts: o}, at);
            return null;
        }

        var table = {
            config: config,
            configure: config,
            destroy: function (a, k, at) { app.emit({op: 'destroy', w: id}, at); return null; },
            after: function (a, k, at) {
                if (a.length < 2) fail('after: нужно время в мс и функция', at);
                app.emit({op: 'after', ms: Math.max(10, num(a[0], 'after', at)), func: a[1], args: a.slice(2)}, at);
                return null;
            },
            mainloop: function () { return null; },
            update: function () { return null; },
            pack: layout('pack', ['side', 'fill', 'expand', 'padx', 'pady', 'anchor', 'ipadx', 'ipady']),
            grid: layout('grid', ['row', 'column', 'padx', 'pady', 'columnspan', 'rowspan', 'sticky', 'ipadx', 'ipady']),
            place: layout('place', ['x', 'y', 'width', 'height', 'anchor', 'relx', 'rely'])
        };
        if (kind === 'Tk') {
            table.title = function (a, k, at) {
                app.emit({op: 'title', w: id, text: a.length ? kit.str(a[0]).slice(0, 80) : 'tk'}, at);
                return null;
            };
            table.geometry = function (a, k, at) {
                var m = /^(\d+)x(\d+)/.exec(a.length ? kit.str(a[0]) : '');
                if (m) app.emit({op: 'geometry', w: id, width: Math.min(2000, +m[1]), height: Math.min(2000, +m[2])}, at);
                return null;
            };
            ['resizable', 'minsize', 'maxsize', 'iconbitmap', 'attributes'].forEach(function (name) {
                table[name] = function () { return null; };
            });
            table.quit = table.destroy;
        }
        if (kind === 'Entry') {
            table.get = function () { return w.value; };
            table.insert = function (a, k, at) {
                if (a.length !== 2) fail('insert: нужно место и текст', at);
                var at0 = a[0] === 'end' ? w.value.length : Math.max(0, Math.min(w.value.length, num(a[0], 'insert', at)));
                w.value = w.value.slice(0, at0) + kit.str(a[1]) + w.value.slice(at0);
                app.emit({op: 'value', w: id, value: w.value}, at);
                return null;
            };
            table['delete'] = function (a, k, at) {
                if (!a.length) fail('delete: нужно место', at);
                var from = a[0] === 'end' ? w.value.length : num(a[0], 'delete', at);
                var to = a.length > 1 ? (a[1] === 'end' ? w.value.length : num(a[1], 'delete', at)) : from + 1;
                w.value = w.value.slice(0, from) + w.value.slice(Math.max(from, to));
                app.emit({op: 'value', w: id, value: w.value}, at);
                return null;
            };
        }
        if (kind === 'Label' || kind === 'Button') {
            table.cget = function (a, k, at) {
                if (a.length === 1 && kit.str(a[0]) === 'text') return w.text || '';
                return null;
            };
        }
        if (kind === 'Canvas') {
            var shape = function (name, minimum) {
                return function (a, k, at) {
                    var c = coords(name === 'text' ? a.slice(0, 2) : a, 'create_' + name, at);
                    if (c.length < minimum) fail('create_' + name + ': мало координат', at);
                    var item = ++w.items;
                    app.emit({op: 'item', w: id, item: item, shape: name, coords: c,
                              opts: plainOptions(k, ITEM_OPTIONS, at, 'create_' + name)}, at);
                    return item;
                };
            };
            table.create_line = shape('line', 4);
            table.create_rectangle = shape('rectangle', 4);
            table.create_oval = shape('oval', 4);
            table.create_polygon = shape('polygon', 6);
            table.create_text = shape('text', 2);
            table['delete'] = function (a, k, at) {
                a.forEach(function (item) {
                    app.emit({op: 'itemdel', w: id, item: item === 'all' ? 'all' : num(item, 'delete', at)}, at);
                });
                return null;
            };
            table.move = function (a, k, at) {
                if (a.length !== 3) fail('move: нужно что, dx и dy', at);
                app.emit({op: 'itemmove', w: id, item: num(a[0], 'move', at), dx: num(a[1], 'move', at),
                          dy: num(a[2], 'move', at)}, at);
                return null;
            };
            table.coords = function (a, k, at) {
                if (a.length < 2) return null;
                app.emit({op: 'itemcoords', w: id, item: num(a[0], 'coords', at), coords: coords(a.slice(1), 'coords', at)}, at);
                return null;
            };
            table.itemconfig = function (a, k, at) {
                if (a.length !== 1) fail('itemconfig: нужен номер фигуры', at);
                app.emit({op: 'itemconfig', w: id, item: num(a[0], 'itemconfig', at),
                          opts: plainOptions(k, ITEM_OPTIONS, at, 'itemconfig')}, at);
                return null;
            };
            table.itemconfigure = table.itemconfig;
        }
        w.members = members(table);
        w.text = opts.text;
        return w;
    };

    function moduleMembers(interpreter) {
        var app = interpreter.tkApp || (interpreter.tkApp = new App(interpreter));
        var out = {};
        ['Tk', 'Frame', 'Label', 'Button', 'Entry', 'Canvas'].forEach(function (kind) {
            out[kind] = new PyBuiltin(kind, function (args, kw, line) { return app.widget(kind, args, kw, line); });
        });
        out.StringVar = new PyBuiltin('StringVar', function (a, k, line) { return app.variable('str', a, k, line); });
        out.IntVar = new PyBuiltin('IntVar', function (a, k, line) { return app.variable('int', a, k, line); });
        out.DoubleVar = new PyBuiltin('DoubleVar', function (a, k, line) { return app.variable('float', a, k, line); });
        function message(kind) {
            return new PyBuiltin(kind, function (a, k, line) {
                var title = a.length > 1 ? kit.str(a[0]) : k.title !== undefined ? kit.str(k.title) : '';
                var text = a.length > 1 ? kit.str(a[1]) : a.length ? kit.str(a[0]) : k.message !== undefined ? kit.str(k.message) : '';
                app.emit({op: 'message', kind: kind, title: title.slice(0, 80), text: text.slice(0, 500)}, line);
                return 'ok';
            });
        }
        out.messagebox = new PyModule('messagebox', {
            showinfo: message('showinfo'), showwarning: message('showwarning'), showerror: message('showerror')
        });
        Object.keys(CONSTANTS).forEach(function (name) { out[name] = CONSTANTS[name]; });
        return out;
    }

    interp.modules.tkinter = moduleMembers;

    var api = {};
    if (node) {
        module.exports = api;
        return;
    }

    // ---------------------------------------------------------------- the view

    var NS = 'http://www.w3.org/2000/svg';

    function div(cls, parent) {
        var n = document.createElement('div');
        n.className = cls;
        if (parent) parent.appendChild(n);
        return n;
    }

    function svgEl(name, attrs, parent) {
        var n = document.createElementNS(NS, name);
        Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
        if (parent) parent.appendChild(n);
        return n;
    }

    function setItem(n, shape, c, o) {
        if (shape === 'line' || shape === 'polygon') {
            var pts = [];
            for (var i = 0; i < c.length; i += 2) pts.push(c[i] + ',' + c[i + 1]);
            n.setAttribute('points', pts.join(' '));
        } else if (shape === 'rectangle') {
            n.setAttribute('x', Math.min(c[0], c[2]));
            n.setAttribute('y', Math.min(c[1], c[3]));
            n.setAttribute('width', Math.abs(c[2] - c[0]));
            n.setAttribute('height', Math.abs(c[3] - c[1]));
        } else if (shape === 'oval') {
            n.setAttribute('cx', (c[0] + c[2]) / 2);
            n.setAttribute('cy', (c[1] + c[3]) / 2);
            n.setAttribute('rx', Math.abs(c[2] - c[0]) / 2);
            n.setAttribute('ry', Math.abs(c[3] - c[1]) / 2);
        } else if (shape === 'text') {
            n.setAttribute('x', c[0]);
            n.setAttribute('y', c[1]);
        }
        if (!o) return;
        var line = shape === 'line';
        if (o.fill !== undefined) n.setAttribute(line ? 'stroke' : 'fill', o.fill || 'none');
        if (o.outline !== undefined) n.setAttribute('stroke', o.outline || 'none');
        if (o.width !== undefined) n.setAttribute('stroke-width', o.width);
        if (o.dash !== undefined) n.setAttribute('stroke-dasharray', String(o.dash).replace(/[()]/g, ''));
        if (shape === 'text') {
            if (o.text !== undefined) n.textContent = o.text;
            if (o.font) n.style.font = o.font;
            if (o.anchor !== undefined) {
                n.setAttribute('text-anchor', /w$/.test(o.anchor) ? 'start' : /e$/.test(o.anchor) ? 'end' : 'middle');
            }
        }
    }

    var view = {
        layer: null, nodes: {}, timers: [],

        reset: function (box) {
            this.stop();
            if (this.layer && this.layer.parentNode) this.layer.parentNode.removeChild(this.layer);
            this.layer = null;
            this.nodes = {};
        },

        stop: function () {
            this.timers.forEach(clearTimeout);
            this.timers = [];
            this.live = false;
            if (this.layer) this.layer.classList.add('pl-tk-off');
        },

        alive: function () {
            var self = this;
            return this.timers.length > 0 || Object.keys(this.nodes).some(function (id) {
                return self.nodes[id].window && self.nodes[id].el.parentNode;
            });
        },

        ensure: function (box) {
            if (this.layer) return;
            this.layer = div('pl-tk', box);
            this.live = true;
        },

        apply: function (n, o) {
            var el = n.el, target = n.body || el;
            if (o.text !== undefined && n.kind !== 'Entry') {
                if (n.kind === 'Canvas' || n.kind === 'Frame' || n.window) { /* no text */ } else el.textContent = o.text;
            }
            if (o.bg !== undefined) target.style.setProperty('background', o.bg, 'important');
            if (o.fg !== undefined) el.style.setProperty('color', o.fg, 'important');
            if (o.font) el.style.font = o.font;
            if (o.state !== undefined && (n.kind === 'Button' || n.kind === 'Entry')) el.disabled = o.state === 'disabled';
            if (o.command !== undefined) n.command = o.command;
            if (o.show !== undefined && n.kind === 'Entry') el.type = o.show ? 'password' : 'text';
            if (o.padx !== undefined) el.style.paddingLeft = el.style.paddingRight = o.padx + 'px';
            if (o.pady !== undefined) el.style.paddingTop = el.style.paddingBottom = o.pady + 'px';
            if (n.kind === 'Canvas') {
                if (o.width !== undefined) n.w = o.width;
                if (o.height !== undefined) n.h = o.height;
                el.setAttribute('viewBox', '0 0 ' + n.w + ' ' + n.h);
                el.style.width = n.w + 'px';
                el.style.aspectRatio = n.w + ' / ' + n.h;
            } else if (n.kind !== 'Frame' && !n.window) {
                if (o.width !== undefined && o.width) el.style.width = (o.width + (n.kind === 'Entry' ? 1 : 2)) + 'ch';
                if (o.height !== undefined && o.height && n.kind !== 'Entry') el.style.minHeight = (o.height * 1.6) + 'em';
            } else if (n.kind === 'Frame') {
                if (o.width) el.style.minWidth = o.width + 'px';
                if (o.height) el.style.minHeight = o.height + 'px';
            }
        },

        play: function (box, e) {
            this.ensure(box);
            var self = this, n = this.nodes[e.w];
            switch (e.op) {
            case 'window':
                var win = div('pl-tk-win', this.layer);
                var bar = div('pl-tk-bar', win);
                var title = document.createElement('span');
                title.textContent = 'tk';
                bar.appendChild(title);
                var close = document.createElement('button');
                close.type = 'button';
                close.className = 'pl-tk-x';
                close.textContent = '✕';
                close.setAttribute('aria-label', '✕');
                close.addEventListener('click', function () {
                    if (win.parentNode) win.parentNode.removeChild(win);
                    root.PyLand.gui.check();
                });
                bar.appendChild(close);
                var body = div('pl-tk-body', win);
                n = this.nodes[e.w] = {el: win, body: body, title: title, window: true, kind: 'Tk'};
                this.apply(n, e.opts);
                return true;
            case 'title':
                if (n) n.title.textContent = e.text;
                return true;
            case 'geometry':
                if (n) {
                    n.body.style.width = e.width + 'px';
                    n.body.style.height = e.height + 'px';
                }
                return true;
            case 'widget':
                var parent = this.nodes[e.parent];
                if (!parent) return true;
                n = this.nodes[e.w] = {kind: e.kind, parent: parent, model: e.model};
                if (e.kind === 'Button') {
                    n.el = document.createElement('button');
                    n.el.type = 'button';
                    n.el.addEventListener('click', function () {
                        if (n.command && self.live) root.PyLand.gui.call(n.command, []);
                    });
                } else if (e.kind === 'Entry') {
                    n.el = document.createElement('input');
                    n.el.type = 'text';
                    n.el.value = e.model.value;
                    n.el.addEventListener('input', function () {
                        e.model.value = n.el.value;
                        if (e.model.variable) e.model.variable.value = n.el.value;
                    });
                } else if (e.kind === 'Canvas') {
                    n.el = svgEl('svg', {}, null);
                    n.w = 300;
                    n.h = 200;
                    n.items = {};
                } else {
                    n.el = document.createElement(e.kind === 'Label' ? 'span' : 'div');
                }
                n.el.classList.add('pl-tk-' + e.kind.toLowerCase());
                this.apply(n, e.opts);
                return true;
            case 'layout':
                if (!n || !n.parent) return true;
                this.layout(n, e.how, e.opts);
                return true;
            case 'config':
                if (n) this.apply(n, e.opts);
                return true;
            case 'value':
                if (n) n.el.value = e.value;
                return true;
            case 'destroy':
                if (n && n.el.parentNode) n.el.parentNode.removeChild(n.el);
                return true;
            case 'item':
                if (!n) return true;
                var tag = {line: 'polyline', polygon: 'polygon', rectangle: 'rect', oval: 'ellipse', text: 'text'}[e.shape];
                var item = svgEl(tag, {}, n.el);
                var defaults = e.shape === 'line' ? {fill: 'black'} : e.shape === 'text' ? {fill: 'black', anchor: 'center'}
                    : {fill: '', outline: 'black'};
                if (e.shape === 'text') {
                    item.setAttribute('dominant-baseline', 'middle');
                    item.style.font = '13px Arial, sans-serif';
                }
                if (e.shape === 'line') item.setAttribute('fill', 'none');
                setItem(item, e.shape, e.coords, Object.assign(defaults, e.opts));
                n.items[e.item] = {el: item, shape: e.shape, coords: e.coords};
                return true;
            case 'itemdel':
                if (!n) return true;
                Object.keys(n.items).forEach(function (key) {
                    if (e.item === 'all' || +key === e.item) {
                        n.el.removeChild(n.items[key].el);
                        delete n.items[key];
                    }
                });
                return true;
            case 'itemmove':
                var it = n && n.items[e.item];
                if (it) {
                    it.coords = it.coords.map(function (v, i) { return v + (i % 2 ? e.dy : e.dx); });
                    setItem(it.el, it.shape, it.coords, null);
                }
                return true;
            case 'itemcoords':
                it = n && n.items[e.item];
                if (it) {
                    it.coords = e.coords;
                    setItem(it.el, it.shape, it.coords, null);
                }
                return true;
            case 'itemconfig':
                it = n && n.items[e.item];
                if (it) setItem(it.el, it.shape, it.coords, e.opts);
                return true;
            case 'after':
                var timer = setTimeout(function () {
                    self.timers = self.timers.filter(function (x) { return x !== timer; });
                    if (self.live) root.PyLand.gui.call(e.func, e.args);
                }, e.ms);
                this.timers.push(timer);
                return true;
            case 'message':
                var box2 = div('pl-tk-msg pl-tk-' + e.kind, this.layer);
                var card = div('pl-tk-card', box2);
                if (e.title) div('pl-tk-msg-title', card).textContent = e.title;
                div('pl-tk-msg-text', card).textContent = e.text;
                var ok = document.createElement('button');
                ok.type = 'button';
                ok.textContent = 'OK';
                ok.addEventListener('click', function () { box2.parentNode.removeChild(box2); });
                card.appendChild(ok);
                return true;
            default:
                return true;
            }
        },

        layout: function (n, how, o) {
            var host = n.parent.body || n.parent.el, el = n.el;
            if (el.parentNode) el.parentNode.removeChild(el);
            var pad = function (v) { return typeof v === 'number' ? v : parseFloat(String(v).split(/[ ,]/)[0]) || 0; };
            el.style.margin = (o.pady !== undefined ? pad(o.pady) : 0) + 'px ' + (o.padx !== undefined ? pad(o.padx) : 0) + 'px';
            if (how === 'grid') {
                host.classList.add('pl-tk-grid');
                el.style.gridRow = ((o.row || 0) + 1) + (o.rowspan ? ' / span ' + o.rowspan : '');
                el.style.gridColumn = ((o.column || 0) + 1) + (o.columnspan ? ' / span ' + o.columnspan : '');
                if (o.sticky) el.style.justifySelf = /e/.test(o.sticky) && /w/.test(o.sticky) ? 'stretch'
                    : /w/.test(o.sticky) ? 'start' : /e/.test(o.sticky) ? 'end' : 'center';
                host.appendChild(el);
            } else if (how === 'place') {
                host.classList.add('pl-tk-place');
                el.style.position = 'absolute';
                el.style.left = o.relx !== undefined ? (o.relx * 100) + '%' : (o.x || 0) + 'px';
                el.style.top = o.rely !== undefined ? (o.rely * 100) + '%' : (o.y || 0) + 'px';
                if (o.width) el.style.width = o.width + 'px';
                if (o.height) el.style.height = o.height + 'px';
                host.appendChild(el);
            } else {
                var side = o.side || 'top', row = side === 'left' || side === 'right';
                var target = host;
                if (row) {
                    var last = host.lastElementChild;
                    if (!last || !last.classList.contains('pl-tk-row')) last = div('pl-tk-row', host);
                    target = last;
                }
                if (o.fill === 'x' || o.fill === 'both') el.style.alignSelf = 'stretch';
                if (o.expand) el.style.flex = '1 1 auto';
                if (side === 'right') el.style.marginLeft = 'auto';
                if (side === 'bottom') el.style.marginTop = 'auto';
                target.appendChild(el);
            }
        }
    };

    root.PyLand.views = root.PyLand.views || {};
    root.PyLand.views.tk = view;
})(this);
