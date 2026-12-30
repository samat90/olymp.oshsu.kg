/* PyLand: draws a world and plays the events of a running program. One SVG, animated with requestAnimationFrame. */
(function (root) {
    'use strict';

    var art = root.PyLand.art;
    var CELL = art.CELL;
    var NS = 'http://www.w3.org/2000/svg';

    function px(v) { return Math.round((v + 0.5) * CELL * 10) / 10; }

    function el(name, attrs, parent) {
        var node = document.createElementNS(NS, name);
        Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
        if (parent) parent.appendChild(node);
        return node;
    }

    function Scene(box, sound) {
        this.box = box;
        this.sound = sound;
        this.frame = 0;
        this.timer = 0;
        this.svg = el('svg', {'class': 'pl-svg', role: 'img'});
        box.appendChild(this.svg);
        this.bubble = document.createElement('div');
        this.bubble.className = 'pl-bubble';
        this.bubble.hidden = true;
        box.appendChild(this.bubble);
    }

    Scene.prototype = {
        /** Draws a fresh world; ghost is the world the reference solution leaves, shown as a faint hint. */
        show: function (world, ghost) {
            this.stop();
            this.world = {width: world.width, height: world.height};
            var w = world.width * CELL, h = world.height * CELL, svg = this.svg;
            svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
            this.box.style.setProperty('--pl-ratio', w / h);
            while (svg.firstChild) svg.removeChild(svg.firstChild);
            this.layers = {};
            var self = this;
            ['back', 'grid', 'ghost', 'trail', 'items', 'stamps', 'hero', 'fx'].forEach(function (name) {
                self.layers[name] = el('g', {'class': 'pl-layer-' + name}, svg);
            });
            this.setBackground(world.background);
            this.bubble.hidden = true;
            this.coins = {};
            var key;
            for (key in world.walls) this.item('wall', key);
            for (key in world.traps) this.item('trap', key);
            for (key in world.coins) this.coins[key] = this.item('coin', key);
            if (world.flag) this.item('flag', world.flag.join(','));
            if (ghost) this.drawGhost(ghost);
            this.pos = [world.x, world.y];
            this.angle = world.angle;
            var hero = el('g', {}, this.layers.hero);
            this.heroGroup = hero;
            this.arrow = el('path', {d: 'M25-5l8 5-8 5z', 'class': 'pl-arrow'}, hero);
            this.body = el('g', {'class': 'pl-body'}, hero);
            this.setHero(world.hero);
            this.place();
        },

        setBackground: function (name) {
            this.layers.back.innerHTML = art.background(name, this.world.width * CELL, this.world.height * CELL);
            var grid = this.layers.grid;
            while (grid.firstChild) grid.removeChild(grid.firstChild);
            var dark = art.DARK[name];
            for (var y = 0; y < this.world.height; y++) {
                for (var x = 0; x < this.world.width; x++) {
                    el('circle', {cx: px(x), cy: px(y), r: 2.2, fill: dark ? '#fff' : '#1f2430', opacity: 0.22}, grid);
                }
            }
        },

        setHero: function (name) {
            this.body.innerHTML = art.HEROES[name] || art.HEROES.cat;
        },

        item: function (name, key) {
            var cell = key.split(',');
            var g = el('g', {transform: 'translate(' + px(+cell[0]) + ' ' + px(+cell[1]) + ')'}, this.layers.items);
            var inner = el('g', {'class': 'pl-item-' + name}, g);
            inner.innerHTML = art.ITEMS[name];
            return g;
        },

        drawGhost: function (ghost) {
            var layer = this.layers.ghost;
            ghost.segments.forEach(function (s) {
                el('line', {x1: px(s[0]), y1: px(s[1]), x2: px(s[2]), y2: px(s[3]), 'class': 'pl-ghost'}, layer);
            });
            ghost.stamps.forEach(function (s) {
                el('circle', {cx: px(s[0]), cy: px(s[1]), r: 18, 'class': 'pl-ghost'}, layer);
            });
        },

        place: function (lift) {
            var west = Math.cos(this.angle * Math.PI / 180) < -0.01;
            var at = 'translate(' + px(this.pos[0]) + ' ' + (px(this.pos[1]) - (lift || 0)) + ')';
            this.heroGroup.setAttribute('transform', at);
            this.body.setAttribute('transform', west ? 'scale(-1 1)' : '');
            this.arrow.setAttribute('transform', 'rotate(' + this.angle + ')');
        },

        tween: function (ms, step, done) {
            var self = this, began = null;
            if (ms < 30) {
                step(1);
                this.timer = setTimeout(done, ms);
                return;
            }
            function tick(now) {
                if (began === null) began = now;
                var t = Math.min(1, (now - began) / ms);
                step(t);
                if (t < 1) self.frame = requestAnimationFrame(tick);
                else done();
            }
            this.frame = requestAnimationFrame(tick);
        },

        later: function (ms, done) {
            this.timer = setTimeout(done, ms);
        },

        stop: function () {
            if (this.frame) cancelAnimationFrame(this.frame);
            clearTimeout(this.timer);
            this.frame = 0;
        },

        float: function (symbol, color) {
            var t = el('text', {x: px(this.pos[0]) + 14, y: px(this.pos[1]) - 24, 'class': 'pl-float', fill: color},
                       this.layers.fx);
            t.textContent = symbol;
            setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 900);
        },

        say: function (text) {
            var bubble = this.bubble;
            bubble.textContent = text;
            bubble.hidden = false;
            var x = (this.pos[0] + 0.5) / this.world.width * 100;
            var y = (this.pos[1] + 0.5) / this.world.height * 100;
            bubble.style.left = Math.min(Math.max(x, 22), 78) + '%';
            if (y > 35) {
                bubble.style.top = '';
                bubble.style.bottom = (100 - y + 100 / this.world.height * 0.55) + '%';
            } else {
                bubble.style.bottom = '';
                bubble.style.top = (y + 100 / this.world.height * 0.55) + '%';
            }
        },

        /** Plays one event; step is the length of one step in milliseconds. */
        play: function (event, step, done) {
            var self = this, from = event.from, to = event.to;
            if (event.type === 'move' || event.type === 'jump') {
                this.bubble.hidden = true;
                var line = null;
                if (event.pen) {
                    line = el('line', {x1: px(from[0]), y1: px(from[1]), x2: px(from[0]), y2: px(from[1]),
                                       stroke: event.color, 'stroke-width': event.width,
                                       'stroke-linecap': 'round'}, this.layers.trail);
                }
                if (event.type === 'jump') this.sound.effect('jump');
                this.tween(event.type === 'jump' ? step * 1.5 : step, function (t) {
                    self.pos = [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t];
                    self.place(event.type === 'jump' ? Math.sin(Math.PI * t) * CELL * 0.6 : 0);
                    if (line) {
                        line.setAttribute('x2', px(self.pos[0]));
                        line.setAttribute('y2', px(self.pos[1]));
                    }
                }, done);
            } else if (event.type === 'turn') {
                this.angle = event.angle;
                this.place();
                this.later(step * 0.5, done);
            } else if (event.type === 'take') {
                var coin = this.coins[event.cell];
                if (coin) coin.parentNode.removeChild(coin);
                delete this.coins[event.cell];
                this.sound.effect('coin');
                this.float('+1', '#c98a0c');
                this.later(step, done);
            } else if (event.type === 'say') {
                this.say(event.text);
                this.later(Math.max(step * 2.5, 450), done);
            } else if (event.type === 'note') {
                this.sound.note(event.pitch, event.seconds);
                this.float('♪', '#8e4ec6');
                this.later(event.seconds * 1000, done);
            } else if (event.type === 'drum') {
                this.sound.effect('drum');
                this.float('♫', '#d9822b');
                this.later(200, done);
            } else if (event.type === 'stamp') {
                var g = el('g', {transform: 'translate(' + px(event.at[0]) + ' ' + px(event.at[1]) + ')'},
                           this.layers.stamps);
                var inner = el('g', {'class': 'pl-pop'}, g);
                inner.innerHTML = art.stamp(event.shape, event.color);
                this.later(step * 0.6, done);
            } else if (event.type === 'wait') {
                this.later(event.seconds * 1000, done);
            } else if (event.type === 'hero') {
                this.setHero(event.hero);
                this.later(step * 0.5, done);
            } else if (event.type === 'background') {
                this.setBackground(event.background);
                this.later(step * 0.5, done);
            } else if (event.type === 'clear') {
                this.layers.trail.innerHTML = '';
                this.layers.stamps.innerHTML = '';
                this.later(step * 0.5, done);
            } else if (event.type === 'bump') {
                this.sound.effect('bump');
                var base = this.pos;
                this.tween(350, function (t) {
                    self.pos = [base[0] + Math.sin(t * Math.PI * 6) * 0.08 * (1 - t), base[1]];
                    self.place();
                }, done);
            } else {
                done();
            }
        }
    };

    root.PyLand.Scene = Scene;
})(this);
