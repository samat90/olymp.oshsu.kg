/* PyLand: the turtle module of Python, drawn on the field. The module gives events; the view (below, only in a
 * browser) plays them. The numbers follow the real turtle: (0, 0) in the middle, y up, heading 0 is east.
 */
(function (root) {
    'use strict';

    var node = typeof module !== 'undefined' && module.exports;
    var interp = node ? require('./interp.js') : root.PyLand.interp;
    var kit = interp.kit, fail = kit.fail, PyBuiltin = kit.PyBuiltin, PyModule = kit.PyModule;
    var PyFloat = kit.PyFloat, PyTuple = kit.PyTuple;

    var MAX_ACTIONS = 8000;
    var WIDTH = 680, HEIGHT = 480;
    var SHAPES = ['classic', 'arrow', 'turtle', 'circle', 'square', 'triangle'];
    var RU_COLORS = {
        'красный': 'red', 'оранжевый': 'orange', 'жёлтый': 'gold', 'желтый': 'gold', 'зелёный': 'green',
        'зеленый': 'green', 'голубой': 'deepskyblue', 'синий': 'blue', 'фиолетовый': 'purple', 'розовый': 'hotpink',
        'чёрный': 'black', 'черный': 'black', 'белый': 'white', 'коричневый': 'brown', 'серый': 'gray'
    };

    function num(v, name, line) {
        if (!kit.isNumber(v)) fail(name + ': нужно число', line);
        var n = kit.toNum(v);
        if (!isFinite(n)) fail(name + ': слишком большое число', line);
        return n;
    }

    function flt(v) { return new PyFloat(Math.abs(v) < 1e-9 ? 0 : Math.round(v * 1e9) / 1e9); }

    function count(args, name, min, max, line) {
        if (args.length < min || args.length > max) {
            fail(name + ': нужно ' + (min === max ? min : 'от ' + min + ' до ' + max) + ' значений', line);
        }
    }

    function hex(n) { return ('0' + Math.max(0, Math.min(255, Math.round(n))).toString(16)).slice(-2); }

    /** A color of turtle: a name, "#rrggbb", three numbers or a tuple of them. */
    function color(args, state, name, line) {
        var v = args.length === 3 ? args : args[0];
        if (typeof v === 'string') {
            var text = v.trim().toLowerCase();
            if (RU_COLORS[text]) return RU_COLORS[text];
            if (/^#([0-9a-f]{3}|[0-9a-f]{6})$/.test(text) || /^[a-z][a-z0-9 ]{1,30}$/.test(text)) {
                return text.replace(/ /g, '');
            }
            return fail(name + ': не знаю цвет «' + v + '»', line);
        }
        var parts = Array.isArray(v) ? v : v instanceof PyTuple ? v.items : null;
        if (!parts || parts.length !== 3) return fail(name + ': цвет пишут словом, например "red"', line);
        var scale = state.colormode === 255 ? 1 : 255;
        return '#' + parts.map(function (p) {
            var n = num(p, name, line);
            if (n < 0 || n > state.colormode) fail(name + ': числа цвета от 0 до ' + state.colormode, line);
            return hex(n * scale);
        }).join('');
    }

    function members(table) {
        var out = {};
        Object.keys(table).forEach(function (name) { out[name] = new PyBuiltin(name, table[name]); });
        return out;
    }

    /** The drawing of one program: the screen, the turtles and the counted actions. */
    function Drawing(interpreter) {
        this.interp = interpreter;
        this.actions = 0;
        this.turtles = 0;
        this.colormode = 1;
        this.tracer = 1;
        this.anonymous = null;
        this.screen = null;
    }

    Drawing.prototype = {
        emit: function (event, line) {
            if (++this.actions > MAX_ACTIONS) fail('Черепаха сделала слишком много действий', line);
            event.type = 'turtle';
            this.interp.emit(event);
        },
        main: function (line) {
            if (!this.anonymous) this.anonymous = this.turtle(line);
            return this.anonymous;
        }
    };

    Drawing.prototype.turtle = function (line) {
        var d = this;
        var t = {id: ++d.turtles, x: 0, y: 0, heading: 0, pen: true, pencolor: 'black', fillcolor: 'black',
                 width: 1, speed: 3, visible: true, shape: 'classic', filling: null};
        d.screenObject(line);
        d.emit({op: 'new', t: t.id, shape: t.shape, pencolor: t.pencolor, fillcolor: t.fillcolor}, line);

        function fast() { return d.tracer === 0 || t.speed === 0; }

        function look(line) {
            d.emit({op: 'look', t: t.id, shape: t.shape, pencolor: t.pencolor, fillcolor: t.fillcolor,
                    visible: t.visible}, line);
        }

        function moveAlong(points, line) {
            if (t.filling) Array.prototype.push.apply(t.filling, points.slice(1).map(function (p) { return [p[0], p[1]]; }));
            var last = points[points.length - 1];
            t.x = last[0];
            t.y = last[1];
            t.heading = last[2];
            d.emit({op: 'move', t: t.id, path: points, pen: t.pen, color: t.pencolor, width: t.width,
                    speed: fast() ? 0 : t.speed}, line);
        }

        function goTo(x, y, line) {
            moveAlong([[t.x, t.y, t.heading], [x, y, t.heading]], line);
        }

        function forward(distance, line) {
            var a = t.heading * Math.PI / 180;
            goTo(t.x + distance * Math.cos(a), t.y + distance * Math.sin(a), line);
        }

        function turn(degrees, line) {
            var from = t.heading;
            t.heading = ((from + degrees) % 360 + 360) % 360;
            d.emit({op: 'turn', t: t.id, from: from, to: from + degrees, speed: fast() ? 0 : t.speed}, line);
        }

        function point(args, name, line) {
            if (args.length === 1) {
                var p = kit.toList(args[0], line);
                if (p.length !== 2) fail(name + ': нужны x и y', line);
                return [num(p[0], name, line), num(p[1], name, line)];
            }
            count(args, name, 2, 2, line);
            return [num(args[0], name, line), num(args[1], name, line)];
        }

        function circle(args, kwargs, line) {
            count(args, 'circle', 1, 3, line);
            var radius = num(args[0], 'circle', line);
            var extent = args.length > 1 && args[1] !== null ? num(args[1], 'circle', line)
                : kwargs.extent !== undefined ? num(kwargs.extent, 'circle', line) : 360;
            var steps = args.length > 2 ? num(args[2], 'circle', line)
                : kwargs.steps !== undefined ? num(kwargs.steps, 'circle', line) : 0;
            var frac = Math.abs(extent) / 360;
            if (!steps) steps = 1 + Math.floor(Math.min(11 + Math.abs(radius) / 6, 59) * frac);
            steps = Math.max(1, Math.min(360, Math.round(steps)));
            var w = extent / steps, w2 = w / 2, l = 2 * radius * Math.sin(w * Math.PI / 360);
            if (radius < 0) { l = -l; w = -w; w2 = -w2; }
            var h = t.heading + w2, x = t.x, y = t.y, points = [[x, y, t.heading]];
            for (var i = 0; i < steps; i++) {
                x += l * Math.cos(h * Math.PI / 180);
                y += l * Math.sin(h * Math.PI / 180);
                points.push([x, y, h]);
                h += w;
            }
            h -= w2;
            points[points.length - 1][2] = ((h % 360) + 360) % 360;
            moveAlong(points, line);
            return null;
        }

        var self = new PyModule('Turtle', null);
        self.members = members({
            forward: function (args, kw, line) { count(args, 'forward', 1, 1, line); forward(num(args[0], 'forward', line), line); return null; },
            back: function (args, kw, line) { count(args, 'back', 1, 1, line); forward(-num(args[0], 'back', line), line); return null; },
            left: function (args, kw, line) { count(args, 'left', 1, 1, line); turn(num(args[0], 'left', line), line); return null; },
            right: function (args, kw, line) { count(args, 'right', 1, 1, line); turn(-num(args[0], 'right', line), line); return null; },
            goto: function (args, kw, line) { var p = point(args, 'goto', line); goTo(p[0], p[1], line); return null; },
            setx: function (args, kw, line) { count(args, 'setx', 1, 1, line); goTo(num(args[0], 'setx', line), t.y, line); return null; },
            sety: function (args, kw, line) { count(args, 'sety', 1, 1, line); goTo(t.x, num(args[0], 'sety', line), line); return null; },
            setheading: function (args, kw, line) {
                count(args, 'setheading', 1, 1, line);
                var to = num(args[0], 'setheading', line), diff = ((to - t.heading) % 360 + 540) % 360 - 180;
                turn(diff, line);
                return null;
            },
            home: function (args, kw, line) {
                goTo(0, 0, line);
                turn(((0 - t.heading) % 360 + 540) % 360 - 180, line);
                return null;
            },
            circle: circle,
            dot: function (args, kw, line) {
                count(args, 'dot', 0, 4, line);
                var size = args.length && args[0] !== null && kit.isNumber(args[0]) ? num(args[0], 'dot', line)
                    : Math.max(t.width + 4, t.width * 2);
                var rest = args.length && kit.isNumber(args[0]) ? args.slice(1) : args.slice(args[0] === null ? 1 : 0);
                d.emit({op: 'dot', x: t.x, y: t.y, size: size,
                        color: rest.length ? color(rest, d, 'dot', line) : t.pencolor}, line);
                return null;
            },
            write: function (args, kw, line) {
                count(args, 'write', 1, 4, line);
                var align = kw.align !== undefined ? kit.str(kw.align) : args.length > 2 ? kit.str(args[2]) : 'left';
                var font = kw.font !== undefined ? kw.font : args.length > 3 ? args[3] : null;
                var parts = font ? kit.toList(font, line) : [];
                d.emit({op: 'write', x: t.x, y: t.y, text: kit.str(args[0]).slice(0, 500), align: align,
                        family: parts.length ? kit.str(parts[0]) : 'Arial',
                        size: parts.length > 1 ? num(parts[1], 'write', line) : 8,
                        style: parts.length > 2 ? kit.str(parts[2]) : 'normal', color: t.pencolor}, line);
                return null;
            },
            penup: function () { t.pen = false; return null; },
            pendown: function () { t.pen = true; return null; },
            isdown: function () { return t.pen; },
            pensize: function (args, kw, line) {
                if (!args.length) return t.width;
                t.width = Math.max(0, Math.min(200, num(args[0], 'pensize', line)));
                return null;
            },
            pencolor: function (args, kw, line) {
                if (!args.length) return t.pencolor;
                t.pencolor = color(args, d, 'pencolor', line);
                look(line);
                return null;
            },
            fillcolor: function (args, kw, line) {
                if (!args.length) return t.fillcolor;
                t.fillcolor = color(args, d, 'fillcolor', line);
                look(line);
                return null;
            },
            color: function (args, kw, line) {
                if (!args.length) return new PyTuple([t.pencolor, t.fillcolor]);
                if (args.length === 2) {
                    t.pencolor = color([args[0]], d, 'color', line);
                    t.fillcolor = color([args[1]], d, 'color', line);
                } else t.pencolor = t.fillcolor = color(args, d, 'color', line);
                look(line);
                return null;
            },
            begin_fill: function (args, kw, line) {
                t.filling = [[t.x, t.y]];
                d.emit({op: 'fillstart', t: t.id}, line);
                return null;
            },
            end_fill: function (args, kw, line) {
                if (t.filling && t.filling.length > 2) {
                    d.emit({op: 'fill', t: t.id, points: t.filling, color: t.fillcolor}, line);
                }
                t.filling = null;
                return null;
            },
            filling: function () { return !!t.filling; },
            speed: function (args, kw, line) {
                if (!args.length) return t.speed;
                var names = {fastest: 0, fast: 10, normal: 6, slow: 3, slowest: 1};
                var s = typeof args[0] === 'string' && names.hasOwnProperty(args[0]) ? names[args[0]]
                    : num(args[0], 'speed', line);
                t.speed = s > 10 || s < 0.5 ? 0 : Math.round(s);
                return null;
            },
            shape: function (args, kw, line) {
                if (!args.length) return t.shape;
                var name = kit.str(args[0]);
                if (SHAPES.indexOf(name) < 0) fail('shape: есть ' + SHAPES.join(', '), line);
                t.shape = name;
                look(line);
                return null;
            },
            hideturtle: function (args, kw, line) { t.visible = false; look(line); return null; },
            showturtle: function (args, kw, line) { t.visible = true; look(line); return null; },
            isvisible: function () { return t.visible; },
            position: function () { return new PyTuple([flt(t.x), flt(t.y)]); },
            xcor: function () { return flt(t.x); },
            ycor: function () { return flt(t.y); },
            heading: function () { return flt(t.heading); },
            distance: function (args, kw, line) {
                var p = point(args, 'distance', line);
                return flt(Math.sqrt((p[0] - t.x) * (p[0] - t.x) + (p[1] - t.y) * (p[1] - t.y)));
            },
            towards: function (args, kw, line) {
                var p = point(args, 'towards', line);
                return flt(((Math.atan2(p[1] - t.y, p[0] - t.x) * 180 / Math.PI) + 360) % 360);
            },
            clear: function (args, kw, line) { d.emit({op: 'clear', t: t.id}, line); return null; },
            reset: function (args, kw, line) {
                t.x = t.y = t.heading = 0;
                t.pen = true;
                t.pencolor = t.fillcolor = 'black';
                t.width = 1;
                t.filling = null;
                d.emit({op: 'clear', t: t.id}, line);
                d.emit({op: 'move', t: t.id, path: [[0, 0, 0]], pen: false, speed: 0}, line);
                look(line);
                return null;
            },
            onclick: function (args, kw, line) {
                count(args, 'onclick', 1, 3, line);
                d.emit({op: 'onclick', t: t.id, func: args[0]}, line);
                return null;
            }
        });
        var m = self.members;
        [['fd', 'forward'], ['bk', 'back'], ['backward', 'back'], ['lt', 'left'], ['rt', 'right'],
         ['setpos', 'goto'], ['setposition', 'goto'], ['seth', 'setheading'], ['pu', 'penup'], ['up', 'penup'],
         ['pd', 'pendown'], ['down', 'pendown'], ['width', 'pensize'], ['ht', 'hideturtle'],
         ['st', 'showturtle'], ['pos', 'position']].forEach(function (pair) { m[pair[0]] = m[pair[1]]; });
        return self;
    };

    Drawing.prototype.screenObject = function (line) {
        var d = this;
        if (this.screen) return this.screen;
        d.emit({op: 'screen', width: WIDTH, height: HEIGHT}, line);
        function handler(name, keyArg) {
            return function (args, kw, line) {
                count(args, name, 1, 3, line);
                var event = {op: keyArg ? 'onkey' : 'onclick', func: args[0]};
                if (keyArg) {
                    if (args.length < 2) fail(name + ': нужна функция и клавиша', line);
                    event.key = kit.str(args[1]);
                }
                d.emit(event, line);
                return null;
            };
        }
        var screen = new PyModule('Screen', members({
            bgcolor: function (args, kw, line) {
                d.emit({op: 'bg', color: color(args, d, 'bgcolor', line)}, line);
                return null;
            },
            title: function () { return null; },
            setup: function (args, kw, line) {
                var w = args.length ? args[0] : kw.width, h = args.length > 1 ? args[1] : kw.height;
                if (kit.isNumber(w) && kit.isNumber(h) && kit.toNum(w) > 1 && kit.toNum(h) > 1) {
                    d.emit({op: 'screen', width: Math.min(4000, kit.toNum(w)),
                            height: Math.min(4000, kit.toNum(h))}, line);
                }
                return null;
            },
            screensize: function () { return null; },
            tracer: function (args, kw, line) {
                if (!args.length) return d.tracer;
                d.tracer = num(args[0], 'tracer', line) ? 1 : 0;
                return null;
            },
            update: function () { return null; },
            colormode: function (args, kw, line) {
                if (!args.length) return d.colormode === 255 ? 255 : new PyFloat(1);
                var n = num(args[0], 'colormode', line);
                if (n !== 1 && n !== 255) fail('colormode: только 1.0 или 255', line);
                d.colormode = n;
                return null;
            },
            window_width: function () { return WIDTH; },
            window_height: function () { return HEIGHT; },
            onscreenclick: handler('onscreenclick'),
            onclick: handler('onclick'),
            onkey: handler('onkey', true),
            onkeypress: handler('onkeypress', true),
            ontimer: function (args, kw, line) {
                count(args, 'ontimer', 1, 2, line);
                var ms = args.length > 1 ? num(args[1], 'ontimer', line) : 0;
                d.emit({op: 'ontimer', func: args[0], ms: Math.max(10, ms)}, line);
                return null;
            },
            clearscreen: function (args, kw, line) { d.emit({op: 'clearscreen'}, line); return null; },
            listen: function () { return null; },
            mainloop: function () { return null; },
            done: function () { return null; },
            exitonclick: function () { return null; },
            bye: function () { return null; }
        }));
        var sm = screen.members;
        sm.clear = sm.clearscreen;
        sm.resetscreen = sm.clearscreen;
        this.screen = screen;
        return screen;
    };

    function moduleMembers(interpreter, line) {
        var d = interpreter.turtleDrawing || (interpreter.turtleDrawing = new Drawing(interpreter));
        var out = {
            Turtle: new PyBuiltin('Turtle', function (args, kw, at) { return d.turtle(at); }),
            Screen: new PyBuiltin('Screen', function (args, kw, at) { return d.screenObject(at); })
        };
        out.Pen = out.Turtle;
        // The functions of the module act on one turtle of their own, made on first use.
        var probe = new Drawing({emit: function () { /* names only */ }});
        var turtleNames = Object.keys(probe.turtle(0).members);
        var screenNames = Object.keys(probe.screen.members);
        turtleNames.forEach(function (name) {
            out[name] = new PyBuiltin(name, function (args, kw, at) {
                return d.main(at).members[name].fn(args, kw, at);
            });
        });
        screenNames.forEach(function (name) {
            if (out[name]) return;
            out[name] = new PyBuiltin(name, function (args, kw, at) {
                return d.screenObject(at).members[name].fn(args, kw, at);
            });
        });
        return out;
    }

    interp.modules.turtle = moduleMembers;

    var api = {WIDTH: WIDTH, HEIGHT: HEIGHT};
    if (node) {
        module.exports = api;
        return;
    }

    // ---------------------------------------------------------------- the view

    var NS = 'http://www.w3.org/2000/svg';
    var PATHS = {
        classic: 'M9 0L-7-6-4 0-7 6z',
        arrow: 'M10 0L-6-9V9z',
        triangle: 'M10 0L-6-9V9z',
        circle: 'M-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0z',
        square: 'M-9-9h18v18h-18z',
        turtle: 'M15 0c0-3-2-4-4-4l-2 1c-1-3-5-5-9-5s-8 2-9 5l-3-1v2l2 1-1 1 1 1-2 1v2l3-1c1 3 5 5 9 5s8-2 9-5l2 1' +
            'c2 0 4-1 4-4zM-6-8l-3-4 2-1 3 4zM-6 8l-3 4 2 1 3-4zM5-8l3-4-2-1-3 4zM5 8l3 4-2 1-3-4z'
    };

    function el(name, attrs, parent, before) {
        var n = document.createElementNS(NS, name);
        Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
        if (parent) parent.insertBefore(n, before || null);
        return n;
    }

    function r1(v) { return Math.round(v * 10) / 10; }

    var view = {
        svg: null, frame: 0, timers: [], keys: {}, clicks: [],

        reset: function (box) {
            this.stop();
            if (this.svg && this.svg.parentNode) this.svg.parentNode.removeChild(this.svg);
            this.svg = null;
            this.box = box;
        },

        stop: function () {
            if (this.frame) cancelAnimationFrame(this.frame);
            this.frame = 0;
            this.timers.forEach(clearTimeout);
            this.timers = [];
            this.keys = {};
            this.clicks = [];
            if (this.keyListener) document.removeEventListener('keydown', this.keyListener);
            this.keyListener = null;
        },

        alive: function () {
            return this.timers.length > 0 || this.clicks.length > 0 || Object.keys(this.keys).length > 0;
        },

        ensure: function (box) {
            if (this.svg) return;
            this.box = box;
            var svg = this.svg = el('svg', {'class': 'pl-turtle', role: 'img'}, null);
            this.bg = el('rect', {x: -20000, y: -20000, width: 40000, height: 40000, fill: '#fff'}, svg);
            this.ink = el('g', {'stroke-linecap': 'round', 'stroke-linejoin': 'round'}, svg);
            this.sprites = el('g', {}, svg);
            this.turtles = {};
            this.size(WIDTH, HEIGHT);
            var self = this;
            svg.addEventListener('click', function (e) {
                if (!self.clicks.length) return;
                var p = svg.createSVGPoint();
                p.x = e.clientX;
                p.y = e.clientY;
                var at = p.matrixTransform(svg.getScreenCTM().inverse());
                self.clicks.forEach(function (c) {
                    if (c.t) {
                        var tt = self.turtles[c.t];
                        if (!tt || Math.hypot(at.x - tt.x, -at.y - tt.y) > 18) return;
                    }
                    root.PyLand.gui.call(c.func, [new PyFloat(r1(at.x)), new PyFloat(r1(-at.y))]);
                });
            });
            box.appendChild(svg);
        },

        size: function (w, h) {
            this.svg.setAttribute('viewBox', [-w / 2, -h / 2, w, h].join(' '));
        },

        place: function (t) {
            t.g.setAttribute('transform', 'translate(' + r1(t.x) + ' ' + r1(-t.y) + ') rotate(' + r1(-t.heading) + ')');
        },

        paint: function (t) {
            t.shape.setAttribute('d', PATHS[t.look.shape] || PATHS.classic);
            t.shape.setAttribute('fill', t.look.fillcolor);
            t.shape.setAttribute('stroke', t.look.pencolor);
            t.g.style.display = t.look.visible === false ? 'none' : '';
        },

        tween: function (ms, step, done) {
            var self = this, began = null;
            function tick(now) {
                if (began === null) began = now;
                var k = Math.min(1, (now - began) / ms);
                step(k);
                if (k < 1) self.frame = requestAnimationFrame(tick);
                else {
                    self.frame = 0;
                    done();
                }
            }
            this.frame = requestAnimationFrame(tick);
        },

        /** Plays an event; true when it is already over (done is then not called). */
        play: function (box, e, step, done) {
            this.ensure(box);
            var self = this, t = this.turtles[e.t], factor = step / 240;
            switch (e.op) {
            case 'screen':
                this.size(e.width, e.height);
                return true;
            case 'bg':
                this.bg.setAttribute('fill', e.color);
                return true;
            case 'new':
                t = this.turtles[e.t] = {x: 0, y: 0, heading: 0, look: e, items: []};
                t.g = el('g', {}, this.sprites);
                t.shape = el('path', {'stroke-width': 1.2}, t.g);
                this.paint(t);
                this.place(t);
                return true;
            case 'look':
                t.look = e;
                this.paint(t);
                return true;
            case 'turn':
                var ms = e.speed ? Math.min(800, Math.abs(e.to - e.from) / (e.speed * 0.5) * factor) : 0;
                if (ms < 16) {
                    t.heading = e.to;
                    this.place(t);
                    return true;
                }
                this.tween(ms, function (k) {
                    t.heading = e.from + (e.to - e.from) * k;
                    self.place(t);
                }, done);
                return false;
            case 'move':
                return this.move(t, e, factor, done);
            case 'dot':
                this.ink.appendChild(this.mark(el('circle', {cx: r1(e.x), cy: r1(-e.y), r: e.size / 2, fill: e.color}), t));
                return true;
            case 'write':
                var text = el('text', {x: r1(e.x), y: r1(-e.y), fill: e.color, 'font-family': e.family,
                                       'font-size': Math.max(4, e.size * 1.33),
                                       'text-anchor': e.align === 'center' ? 'middle' : e.align === 'right' ? 'end' : 'start'});
                if (/bold/.test(e.style)) text.setAttribute('font-weight', 'bold');
                if (/italic/.test(e.style)) text.setAttribute('font-style', 'italic');
                text.textContent = e.text;
                this.ink.appendChild(text);
                return true;
            case 'fillstart':
                t.fillAt = el('g', {}, this.ink);
                return true;
            case 'fill':
                var points = e.points.map(function (p) { return r1(p[0]) + ',' + r1(-p[1]); }).join(' ');
                this.ink.insertBefore(this.mark(el('polygon', {points: points, fill: e.color, stroke: 'none'}), t),
                                      t.fillAt || this.ink.firstChild);
                return true;
            case 'clear':
                t.items.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
                t.items = [];
                return true;
            case 'clearscreen':
                while (this.ink.firstChild) this.ink.removeChild(this.ink.firstChild);
                this.bg.setAttribute('fill', '#fff');
                return true;
            case 'onclick':
                this.clicks.push({func: e.func, t: e.t || 0});
                return true;
            case 'onkey':
                this.listenKeys();
                this.keys[e.key] = e.func;
                return true;
            case 'ontimer':
                var timer = setTimeout(function () {
                    self.timers = self.timers.filter(function (x) { return x !== timer; });
                    root.PyLand.gui.call(e.func, []);
                }, e.ms);
                this.timers.push(timer);
                return true;
            default:
                return true;
            }
        },

        mark: function (n, t) {
            if (t) t.items.push(n);
            return n;
        },

        move: function (t, e, factor, done) {
            var self = this, path = e.path, line = null;
            if (e.pen && path.length > 1 && e.width > 0) {
                line = this.mark(el('polyline', {fill: 'none', stroke: e.color, 'stroke-width': e.width}), t);
                this.ink.appendChild(line);
            }
            var lengths = [0];
            for (var i = 1; i < path.length; i++) {
                lengths.push(lengths[i - 1] + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
            }
            var total = lengths[lengths.length - 1];
            function draw(k) {
                var reach = total * k, pts = [], j;
                for (j = 0; j < path.length && lengths[j] <= reach; j++) pts.push(path[j]);
                var end = pts[pts.length - 1];
                if (j < path.length && j > 0) {
                    var part = (reach - lengths[j - 1]) / (lengths[j] - lengths[j - 1] || 1);
                    end = [path[j - 1][0] + (path[j][0] - path[j - 1][0]) * part,
                           path[j - 1][1] + (path[j][1] - path[j - 1][1]) * part, path[j - 1][2]];
                    pts.push(end);
                }
                if (line) line.setAttribute('points', pts.map(function (p) { return r1(p[0]) + ',' + r1(-p[1]); }).join(' '));
                t.x = end[0];
                t.y = end[1];
                t.heading = end[2];
                self.place(t);
            }
            var ms = e.speed ? Math.min(4000, total / (e.speed * 0.07) * factor) : 0;
            if (ms < 16) {
                draw(1);
                return true;
            }
            this.tween(ms, draw, done);
            return false;
        },

        listenKeys: function () {
            if (this.keyListener) return;
            var self = this, NAMES = {ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right',
                                      ' ': 'space', Enter: 'Return', Escape: 'Escape', Backspace: 'BackSpace'};
            this.keyListener = function (e) {
                var target = e.target;
                if (target && (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || target.isContentEditable)) return;
                var name = NAMES[e.key] || e.key, func = self.keys[name] || self.keys[name.toLowerCase()];
                if (!func) return;
                e.preventDefault();
                root.PyLand.gui.call(func, []);
            };
            document.addEventListener('keydown', this.keyListener);
        }
    };

    root.PyLand.views = root.PyLand.views || {};
    root.PyLand.views.turtle = view;
    root.PyLand.turtle = api;
})(this);
